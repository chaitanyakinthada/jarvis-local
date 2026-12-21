import asyncio
import json
import tempfile
import unittest
from pathlib import Path

import httpx

from app import database
from app import main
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

        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, traceback):
            return None

        def stream(self, *args, **kwargs):
            if self.stream_error is not None:
                raise self.stream_error
            return StreamingApiTests.FakeResponse(self.lines)

    def setUp(self):
        super().setUp()
        self.FakeClient.stream_error = None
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


class VoiceApiTests(ConversationApiTests):
    def setUp(self):
        super().setUp()
        self.original_transcribe = main.transcribe_audio
        self.original_synthesize = main.synthesize_speech

    def tearDown(self):
        main.transcribe_audio = self.original_transcribe
        main.synthesize_speech = self.original_synthesize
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


if __name__ == "__main__":
    unittest.main()
