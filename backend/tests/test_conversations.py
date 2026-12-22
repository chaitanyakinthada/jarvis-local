import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx

from app import database
from app import long_term_memory as memory
from app import main
from app import voice
from app.main import app


class ConversationApiTests(unittest.TestCase):
    def setUp(self):
        self.temp_directory = tempfile.TemporaryDirectory()
        database.DATABASE_PATH = Path(self.temp_directory.name) / "test.db"
        database.init_db()

    def tearDown(self):
        self.temp_directory.cleanup()

    def request(self, method: str, path: str, **kwargs) -> httpx.Response:
        async def make_request():
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(
                transport=transport,
                base_url="http://testserver",
            ) as client:
                return await client.request(method, path, **kwargs)

        return asyncio.run(make_request())

    def stream_request(self, method: str, path: str, **kwargs) -> httpx.Response:
        async def make_request():
            transport = httpx.ASGITransport(app=app)
            async with self.original_client(
                transport=transport,
                base_url="http://testserver",
            ) as client:
                return await client.request(method, path, **kwargs)

        return asyncio.run(make_request())

    def test_conversation_lifecycle_persists_messages(self):
        created = self.request(
            "POST",
            "/api/conversations",
            json={"title": "Persistence test"},
        )
        self.assertEqual(created.status_code, 201)
        conversation = created.json()
        conversation_id = conversation["id"]

        saved = self.request(
            "POST",
            f"/api/conversations/{conversation_id}/messages",
            json={"role": "user", "content": "Remember this locally."},
        )
        self.assertEqual(saved.status_code, 201)

        messages = self.request(
            "GET",
            f"/api/conversations/{conversation_id}/messages",
        )
        self.assertEqual(messages.status_code, 200)
        self.assertEqual(messages.json()[0]["content"], "Remember this locally.")

        conversations = self.request("GET", "/api/conversations")
        self.assertEqual(conversations.status_code, 200)
        self.assertEqual(conversations.json()[0]["id"], conversation_id)

    def test_delete_conversation_cascades_messages(self):
        created = self.request("POST", "/api/conversations", json={"title": "Delete test"})
        conversation_id = created.json()["id"]
        self.request(
            "POST",
            f"/api/conversations/{conversation_id}/messages",
            json={"role": "assistant", "content": "Goodbye."},
        )

        deleted = self.request("DELETE", f"/api/conversations/{conversation_id}")
        self.assertEqual(deleted.status_code, 204)
        self.assertEqual(
            self.request("GET", f"/api/conversations/{conversation_id}/messages").status_code,
            404,
        )

    def test_unknown_conversation_is_rejected(self):
        response = self.request(
            "POST",
            "/api/conversations/not-found/messages",
            json={"role": "user", "content": "Hello"},
        )
        self.assertEqual(response.status_code, 404)

    def test_exchange_is_saved_atomically(self):
        created = self.request("POST", "/api/conversations", json={"title": "Atomic test"})
        conversation_id = created.json()["id"]

        user_message, assistant_message = database.add_exchange(
            conversation_id,
            "Hello",
            "Hello from JARVIS",
        )

        self.assertEqual(user_message["role"], "user")
        self.assertEqual(assistant_message["role"], "assistant")
        self.assertEqual(len(database.get_messages(conversation_id)), 2)


class StreamingApiTests(ConversationApiTests):
    class FakeResponse:
        def __init__(self, lines):
            self.lines = lines

        def raise_for_status(self):
            return None

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, traceback):
            return None

        async def aiter_lines(self):
            for line in self.lines:
                yield line

    class FakeClient:
        lines = []
        stream_error = None
        last_payload = None

        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, traceback):
            return None

        def stream(self, *args, **kwargs):
            type(self).last_payload = kwargs.get("json")
            if self.stream_error is not None:
                raise self.stream_error
            return StreamingApiTests.FakeResponse(self.lines)

    def setUp(self):
        super().setUp()
        self.FakeClient.stream_error = None
        self.FakeClient.last_payload = None
        self.original_client = main.httpx.AsyncClient

    def tearDown(self):
        main.httpx.AsyncClient = self.original_client
        super().tearDown()

    def test_streaming_response_persists_only_after_completion(self):
        created = self.request("POST", "/api/conversations", json={"title": "Stream test"})
        conversation_id = created.json()["id"]
        self.FakeClient.lines = [
            json.dumps({"message": {"content": "Hello "}, "done": False}),
            json.dumps({"message": {"content": "stream."}, "done": True}),
        ]
        main.httpx.AsyncClient = self.FakeClient

        response = self.stream_request(
            "POST",
            "/api/chat/stream",
            json={
                "conversation_id": conversation_id,
                "message": "Say hello",
                "messages": [{"role": "user", "content": "Say hello"}],
            },
        )

        self.assertEqual(response.status_code, 200)
        events = [json.loads(line) for line in response.text.splitlines()]
        self.assertEqual(
            [event["content"] for event in events if event["type"] == "token"],
            ["Hello ", "stream."],
        )
        self.assertEqual(events[-1]["type"], "done")
        saved_messages = database.get_messages(conversation_id)
        self.assertEqual([message["content"] for message in saved_messages], ["Say hello", "Hello stream."])

    def test_streaming_failure_does_not_save_partial_exchange(self):
        created = self.request("POST", "/api/conversations", json={"title": "Failure test"})
        conversation_id = created.json()["id"]
        self.FakeClient.lines = [
            json.dumps({"message": {"content": "partial"}, "done": False}),
            json.dumps({"error": "Ollama disconnected"}),
        ]
        main.httpx.AsyncClient = self.FakeClient

        response = self.stream_request(
            "POST",
            "/api/chat/stream",
            json={
                "conversation_id": conversation_id,
                "message": "This should not persist",
            },
        )

        events = [json.loads(line) for line in response.text.splitlines()]
        self.assertEqual(events[-1], {"type": "error", "detail": "Ollama disconnected"})
        self.assertEqual(database.get_messages(conversation_id), [])

    def test_streaming_connection_failure_does_not_save_exchange(self):
        created = self.request("POST", "/api/conversations", json={"title": "Connection test"})
        conversation_id = created.json()["id"]
        self.FakeClient.stream_error = httpx.ConnectError("Ollama unavailable")
        main.httpx.AsyncClient = self.FakeClient

        response = self.stream_request(
            "POST",
            "/api/chat/stream",
            json={
                "conversation_id": conversation_id,
                "message": "This should fail safely",
            },
        )

        events = [json.loads(line) for line in response.text.splitlines()]
        self.assertEqual(events[-1], {"type": "error", "detail": "Ollama is unavailable"})
        self.assertEqual(database.get_messages(conversation_id), [])

    def test_memory_crosses_conversations_updates_and_deletes_from_context(self):
        first_conversation = self.request(
            "POST",
            "/api/conversations",
            json={"title": "First memory chat"},
        ).json()
        second_conversation = self.request(
            "POST",
            "/api/conversations",
            json={"title": "New conversation"},
        ).json()
        main.httpx.AsyncClient = self.FakeClient
        self.FakeClient.lines = [
            json.dumps({"message": {"content": "I will remember that."}, "done": True})
        ]
        response = self.stream_request(
            "POST",
            "/api/chat/stream",
            json={
                "conversation_id": first_conversation["id"],
                "message": "My favorite language is Rust.",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(database.list_memories()), 1)

        self.stream_request(
            "POST",
            "/api/chat/stream",
            json={
                "conversation_id": second_conversation["id"],
                "message": "What is my favorite language?",
            },
        )
        prompt = self.FakeClient.last_payload["messages"][0]["content"]
        self.assertIn("favorite language: Rust", prompt)

        saved = database.list_memories()[0]
        self.stream_request(
            "PUT",
            f"/api/memories/{saved['id']}",
            json={
                "category": "preference",
                "memory_key": "favorite language",
                "value": "Python",
            },
        )
        self.stream_request(
            "POST",
            "/api/chat/stream",
            json={
                "conversation_id": second_conversation["id"],
                "message": "What is my favorite language?",
            },
        )
        prompt = self.FakeClient.last_payload["messages"][0]["content"]
        self.assertIn("favorite language: Python", prompt)
        self.assertNotIn("favorite language: Rust", prompt)

        self.stream_request("DELETE", f"/api/memories/{saved['id']}")
        self.stream_request(
            "POST",
            "/api/chat/stream",
            json={
                "conversation_id": second_conversation["id"],
                "message": "What is my favorite language?",
            },
        )
        prompt = self.FakeClient.last_payload["messages"][0]["content"]
        self.assertNotIn("favorite language: Python", prompt)


class VoiceApiTests(ConversationApiTests):
    def setUp(self):
        super().setUp()
        self.original_transcribe = main.transcribe_audio
        self.original_synthesize = main.synthesize_speech
        self.original_warmup = main.warmup_speech
        self.original_transcription_warmup = main.warmup_transcription

    def tearDown(self):
        main.transcribe_audio = self.original_transcribe
        main.synthesize_speech = self.original_synthesize
        main.warmup_speech = self.original_warmup
        main.warmup_transcription = self.original_transcription_warmup
        super().tearDown()

    def test_transcription_endpoint_returns_local_transcript(self):
        main.transcribe_audio = lambda audio, suffix: "hello from voice"

        response = self.request(
            "POST",
            "/api/voice/transcribe",
            content=b"fake-audio",
            headers={"content-type": "audio/webm"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["text"], "hello from voice")

    def test_transcription_endpoint_rejects_empty_audio(self):
        response = self.request("POST", "/api/voice/transcribe", content=b"")

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["detail"], "Audio recording is empty")

    def test_synthesis_endpoint_returns_wav_audio(self):
        main.synthesize_speech = lambda text: b"RIFF-fake-wav"

        response = self.request(
            "POST",
            "/api/voice/synthesize",
            json={"text": "Hello"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["content-type"], "audio/wav")
        self.assertEqual(response.content, b"RIFF-fake-wav")

    def test_synthesis_endpoint_reports_missing_voice_model(self):
        main.synthesize_speech = lambda text: (_ for _ in ()).throw(
            FileNotFoundError("Piper voice model is not configured")
        )

        response = self.request(
            "POST",
            "/api/voice/synthesize",
            json={"text": "Hello"},
        )

        self.assertEqual(response.status_code, 503)
        self.assertIn("Piper voice model", response.json()["detail"])

    def test_voice_warmup_endpoint_returns_ready(self):
        main.warmup_speech = lambda: None
        main.warmup_transcription = lambda: None

        response = self.request("POST", "/api/voice/warmup")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "ready")

    def test_transcription_warmup_endpoint_returns_ready(self):
        main.warmup_transcription = lambda: None

        response = self.request("POST", "/api/voice/warmup/transcription")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "ready")

    def test_whisper_model_is_reused_between_recordings(self):
        class FakeSegment:
            text = " local transcript "

        class FakeModel:
            def __init__(self):
                self.calls = []

            def transcribe(self, audio, **kwargs):
                self.calls.append(kwargs)
                return iter([FakeSegment()]), None

        model = FakeModel()
        with (
            patch.object(voice, "_whisper_model", model),
            patch.object(voice, "_decode_audio", return_value=[0.0] * 16),
        ):
            first = voice.transcribe_audio(b"recording one", ".wav")
            second = voice.transcribe_audio(b"recording two", ".wav")

        self.assertEqual(first, "local transcript")
        self.assertEqual(second, "local transcript")
        self.assertEqual(len(model.calls), 2)
        self.assertTrue(model.calls[0]["vad_filter"])
        self.assertEqual(model.calls[0]["beam_size"], 1)


class MemoryApiTests(ConversationApiTests):
    def test_memory_crud_and_contradiction_update(self):
        created = self.request(
            "POST",
            "/api/memories",
            json={
                "category": "preference",
                "memory_key": "favorite language",
                "value": "Rust",
            },
        )
        self.assertEqual(created.status_code, 201)
        memory_id = created.json()["id"]

        updated = self.request(
            "PUT",
            f"/api/memories/{memory_id}",
            json={
                "category": "preference",
                "memory_key": "favorite language",
                "value": "Python",
            },
        )
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.json()["value"], "Python")
        self.assertEqual(len(self.request("GET", "/api/memories").json()), 1)

        deleted = self.request("DELETE", f"/api/memories/{memory_id}")
        self.assertEqual(deleted.status_code, 204)
        self.assertEqual(self.request("GET", "/api/memories").json(), [])

    def test_duplicate_memory_key_updates_existing_record(self):
        first = self.request(
            "POST",
            "/api/memories",
            json={"category": "fact", "memory_key": "timezone", "value": "PST"},
        )
        second = self.request(
            "POST",
            "/api/memories",
            json={"category": "fact", "memory_key": "Timezone", "value": "EST"},
        )

        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 201)
        self.assertEqual(first.json()["id"], second.json()["id"])
        self.assertEqual(second.json()["value"], "EST")
        self.assertEqual(len(self.request("GET", "/api/memories").json()), 1)

    def test_explicit_remember_and_forget_commands(self):
        remembered = memory.capture_explicit_memory(
            "Remember that my favorite language is Rust."
        )
        self.assertIsNotNone(remembered)
        self.assertEqual(remembered.action, "remembered")

        matching = database.retrieve_memories("What language do I prefer?")
        self.assertEqual(matching[0]["value"], "Rust")

        forgotten = memory.process_forget_instruction("Forget my favorite language")
        self.assertIsNotNone(forgotten)
        self.assertEqual(forgotten.action, "forgotten")
        self.assertEqual(database.retrieve_memories("What language do I prefer?"), [])

    def test_clear_personal_fact_is_captured_with_source_reference(self):
        conversation = database.create_conversation("Fact capture")
        user_message, _ = database.add_exchange(
            conversation["id"],
            "My favorite language is Rust.",
            "Understood.",
        )

        normalized_key = memory.capture_clear_fact(
            "My favorite language is Rust.",
            conversation["id"],
            user_message["id"],
        )
        self.assertIsNotNone(normalized_key)
        database.link_memory_source(
            normalized_key,
            conversation["id"],
            user_message["id"],
        )
        saved = database.find_memory_by_normalized_key(normalized_key)
        self.assertEqual(saved["value"], "Rust")
        self.assertEqual(saved["source_conversation_id"], conversation["id"])
        self.assertEqual(saved["source_message_id"], user_message["id"])

    def test_memory_context_is_injected_into_existing_ollama_prompt(self):
        self.request(
            "POST",
            "/api/memories",
            json={
                "category": "preference",
                "memory_key": "favorite language",
                "value": "Rust",
            },
        )
        request = main.ChatRequest(message="What is my favorite language?")

        payload = main.ollama_payload(request, stream=True)

        self.assertIn("favorite language: Rust", payload["messages"][0]["content"])
        self.assertTrue(payload["stream"])


if __name__ == "__main__":
    unittest.main()
