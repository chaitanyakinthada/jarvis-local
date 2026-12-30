import asyncio
import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import httpx

from app import database
from app import long_term_memory as memory
from app import main
from app.services import outlook as outlook_module
from app.tools import desktop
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
    def setUp(self):
        super().setUp()
        self.original_client = main.httpx.AsyncClient
        self.FakeClient = StreamingApiTests.FakeClient

    def tearDown(self):
        main.httpx.AsyncClient = self.original_client
        super().tearDown()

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
        self.assertEqual(created.json()["importance"], 3)
        self.assertEqual(created.json()["confidence"], 1.0)

        updated = self.request(
            "PUT",
            f"/api/memories/{memory_id}",
            json={
                "category": "preference",
                "memory_key": "favorite language",
                "value": "Python",
                "importance": 5,
                "confidence": 0.8,
            },
        )
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.json()["value"], "Python")
        self.assertEqual(updated.json()["importance"], 5)
        self.assertEqual(updated.json()["confidence"], 0.8)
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

    def test_broad_memory_question_retrieves_high_importance_items(self):
        database.upsert_memory(
            "goal",
            "career goal",
            memory.normalize_memory_key("goal", "career goal"),
            "Become a staff engineer",
            importance=5,
            confidence=0.9,
        )
        database.upsert_memory(
            "note",
            "temporary note",
            memory.normalize_memory_key("note", "temporary note"),
            "Buy coffee",
            importance=1,
        )
        request = main.ChatRequest(message="What do you remember about me?")

        payload = main.ollama_payload(request, stream=True)
        prompt = payload["messages"][0]["content"]

        self.assertLess(
            prompt.index("career goal: Become a staff engineer"),
            prompt.index("temporary note: Buy coffee"),
        )
        self.assertIn("summarize only the saved memory context", prompt)

    def test_implicit_conflict_waits_for_confirmation_then_updates_source(self):
        created = self.request(
            "POST",
            "/api/memories",
            json={
                "category": "preference",
                "memory_key": "favorite language",
                "value": "Rust",
                "importance": 4,
                "confidence": 0.9,
            },
        )
        conversation = self.request(
            "POST",
            "/api/conversations",
            json={"title": "Confirm memory update"},
        ).json()
        self.FakeClient.lines = [
            json.dumps({"message": {"content": "I won't change that without confirmation."}, "done": True})
        ]
        main.httpx.AsyncClient = self.FakeClient

        self.stream_request(
            "POST",
            "/api/chat/stream",
            json={
                "conversation_id": conversation["id"],
                "message": "My favorite language is Python.",
            },
        )
        saved = database.get_memory(created.json()["id"])
        pending = database.list_pending_memory_updates(conversation["id"])
        self.assertEqual(saved["value"], "Rust")
        self.assertEqual(saved["importance"], 4)
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0]["value"], "Python")
        self.assertIn(
            "Do not change the stored value yet",
            self.FakeClient.last_payload["messages"][0]["content"],
        )

        self.stream_request(
            "POST",
            "/api/chat/stream",
            json={"conversation_id": conversation["id"], "message": "yes"},
        )
        updated = database.get_memory(created.json()["id"])
        self.assertEqual(updated["value"], "Python")
        self.assertEqual(updated["importance"], 4)
        self.assertEqual(database.list_pending_memory_updates(conversation["id"]), [])
        self.assertEqual(updated["source_conversation_id"], conversation["id"])
        self.assertEqual(updated["source_message_id"], database.get_messages(conversation["id"])[-2]["id"])

    def test_rejecting_implicit_conflict_keeps_existing_value(self):
        created = self.request(
            "POST",
            "/api/memories",
            json={"category": "fact", "memory_key": "timezone", "value": "PST"},
        )
        conversation = self.request(
            "POST",
            "/api/conversations",
            json={"title": "Reject memory update"},
        ).json()
        self.FakeClient.lines = [
            json.dumps({"message": {"content": "I can ask first."}, "done": True})
        ]
        main.httpx.AsyncClient = self.FakeClient
        self.stream_request(
            "POST",
            "/api/chat/stream",
            json={
                "conversation_id": conversation["id"],
                "message": "My timezone is EST.",
            },
        )
        self.stream_request(
            "POST",
            "/api/chat/stream",
            json={"conversation_id": conversation["id"], "message": "no"},
        )

        self.assertEqual(database.get_memory(created.json()["id"])["value"], "PST")
        self.assertEqual(database.list_pending_memory_updates(conversation["id"]), [])

    def test_explicit_remember_authorizes_replacing_conflicting_value(self):
        database.upsert_memory(
            "preference",
            "favorite language",
            memory.normalize_memory_key("preference", "favorite language"),
            "Rust",
        )
        instruction = memory.capture_explicit_memory(
            "Remember that my favorite language is Python."
        )

        self.assertEqual(instruction.action, "remembered")
        self.assertEqual(database.list_memories()[0]["value"], "Python")

    def test_memory_schema_migrates_existing_database_additively(self):
        with tempfile.TemporaryDirectory() as directory:
            legacy_path = Path(directory) / "legacy.db"
            connection = sqlite3.connect(legacy_path)
            connection.executescript(
                """
                CREATE TABLE conversations (
                    id TEXT PRIMARY KEY, title TEXT NOT NULL,
                    created_at TEXT NOT NULL, updated_at TEXT NOT NULL
                );
                CREATE TABLE messages (
                    id TEXT PRIMARY KEY, conversation_id TEXT NOT NULL,
                    role TEXT NOT NULL, content TEXT NOT NULL, created_at TEXT NOT NULL
                );
                CREATE TABLE memories (
                    id TEXT PRIMARY KEY, category TEXT NOT NULL, memory_key TEXT NOT NULL,
                    normalized_key TEXT NOT NULL UNIQUE, value TEXT NOT NULL,
                    source_conversation_id TEXT, source_message_id TEXT,
                    created_at TEXT NOT NULL, updated_at TEXT NOT NULL
                );
                INSERT INTO memories VALUES (
                    'existing', 'fact', 'timezone', 'fact:timezone', 'PST',
                    NULL, NULL, 'created', 'updated'
                );
                """
            )
            connection.close()

            original_path = database.DATABASE_PATH
            try:
                database.DATABASE_PATH = legacy_path
                database.init_db()
                existing = database.get_memory("existing")
                connection = database.get_connection()
                try:
                    tables = {
                        row["name"]
                        for row in connection.execute(
                            "SELECT name FROM sqlite_master WHERE type = 'table'"
                        ).fetchall()
                    }
                finally:
                    connection.close()
            finally:
                database.DATABASE_PATH = original_path

        self.assertEqual(existing["importance"], 3)
        self.assertEqual(existing["confidence"], 1.0)
        self.assertIn("pending_memory_updates", tables)


class DesktopApiTests(ConversationApiTests):
    def test_desktop_apps_are_not_exposed_off_windows(self):
        with patch.object(desktop, "IS_WINDOWS", False):
            response = self.request("GET", "/api/desktop/apps")

        self.assertEqual(response.status_code, 501)

    def test_launch_rejects_unknown_application_without_spawning_process(self):
        with (
            patch.object(desktop, "IS_WINDOWS", True),
            patch.object(desktop.subprocess, "Popen") as process,
        ):
            response = self.request("POST", "/api/desktop/apps/powershell/launch")

        self.assertEqual(response.status_code, 404)
        process.assert_not_called()

    def test_launches_only_allowlisted_application_without_shell(self):
        with (
            patch.object(desktop, "IS_WINDOWS", True),
            patch.object(desktop.shutil, "which", return_value="C:\\Windows\\System32\\notepad.exe"),
            patch.object(desktop.subprocess, "Popen") as process,
        ):
            response = self.request("POST", "/api/desktop/apps/notepad/launch")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"id": "notepad", "name": "Notepad"})
        process.assert_called_once_with(
            ["notepad.exe"],
            shell=False,
            close_fds=True,
        )

    def test_launch_reports_unsupported_platform(self):
        with patch.object(desktop, "IS_WINDOWS", False):
            response = self.request("POST", "/api/desktop/apps/notepad/launch")

        self.assertEqual(response.status_code, 503)


class OutlookServiceTests(unittest.TestCase):
    class FakeMailItem:
        Class = 43

        def __init__(self, entry_id, subject, body, unread=False):
            self.EntryID = entry_id
            self.Subject = subject
            self.Body = body
            self.SenderName = "Professor"
            self.SenderEmailAddress = "professor@example.edu"
            self.ReceivedTime = "2026-12-29T10:00:00"
            self.UnRead = unread
            self.Parent = type("InboxParent", (), {"EntryID": "inbox-entry"})()

    class FakeItems:
        def __init__(self, items):
            self.items = items
            self.sort_arguments = []

        @property
        def Count(self):
            return len(self.items)

        def Sort(self, field, descending):
            self.sort_arguments.append((field, descending))

        def Item(self, index):
            return self.items[index - 1]

    class FakeNamespace:
        CurrentUser = type("CurrentUser", (), {"Name": "University Outlook"})()

        def __init__(self):
            self.inbox_items = OutlookServiceTests.FakeItems([
                OutlookServiceTests.FakeMailItem(
                    "inbox-message-1",
                    "Exam update",
                    "Final is Friday.",
                    unread=True,
                ),
                OutlookServiceTests.FakeMailItem(
                    "inbox-message-2",
                    "Department news",
                    "Welcome to the semester.",
                ),
            ])
            self.inbox = type(
                "Inbox",
                (),
                {
                    "EntryID": "inbox-entry",
                    "StoreID": "mailbox-store",
                    "Items": self.inbox_items,
                },
            )()
            self.requested_folder = None
            self.requested_item = None

        def GetDefaultFolder(self, folder_type):
            self.requested_folder = folder_type
            return self.inbox

        def GetItemFromID(self, entry_id, store_id):
            self.requested_item = (entry_id, store_id)
            return next(item for item in self.inbox_items.items if item.EntryID == entry_id)

    def test_connect_uses_current_classic_outlook_profile(self):
        service = outlook_module.OutlookService()
        namespace = self.FakeNamespace()

        with (
            patch.object(outlook_module, "is_classic_outlook_available", return_value=True),
            patch.object(
                outlook_module,
                "_with_outlook_namespace",
                side_effect=lambda callback: callback(namespace),
            ),
        ):
            status = asyncio.run(service.connect())

        self.assertTrue(status["connected"])
        self.assertEqual(status["status"], "connected")
        self.assertEqual(namespace.CurrentUser.Name, "University Outlook")

    def test_inbox_and_message_body_are_read_only_and_limited_to_loaded_inbox(self):
        service = outlook_module.OutlookService()
        service._connected = True
        namespace = self.FakeNamespace()
        run_with_namespace = lambda callback: callback(namespace)

        with patch.object(
            outlook_module,
            "_with_outlook_namespace",
            side_effect=run_with_namespace,
        ):
            messages = asyncio.run(service.list_messages(search="exam", top=30))
            detail = asyncio.run(service.get_message("inbox-message-1"))
            with self.assertRaises(outlook_module.OutlookMessageNotFoundError):
                asyncio.run(service.get_message("not-listed"))

        self.assertEqual(len(messages), 1)
        self.assertEqual(messages[0]["subject"], "Exam update")
        self.assertTrue(messages[0]["is_read"] is False)
        self.assertEqual(detail["body"], "Final is Friday.")
        self.assertEqual(namespace.requested_folder, outlook_module.OUTLOOK_INBOX_FOLDER)
        self.assertEqual(namespace.inbox_items.sort_arguments, [("[ReceivedTime]", True)])
        self.assertEqual(namespace.requested_item, ("inbox-message-1", "mailbox-store"))
        self.assertTrue(all(not hasattr(item, "Send") for item in namespace.inbox_items.items))

    def test_html_body_parser_excludes_script_and_style_content(self):
        body = outlook_module._body_as_text(
            "<html><head>hidden head</head><body><p>Visible</p>"
            "<script>hidden script</script><style>hidden style</style></body></html>"
        )

        self.assertIn("Visible", body)
        self.assertNotIn("hidden", body)

    def test_routes_report_missing_classic_outlook_and_require_explicit_connection(self):
        with (
            patch.object(outlook_module, "is_classic_outlook_available", return_value=False),
            patch.object(outlook_module.outlook_service, "_connected", False),
        ):
            status = self.request("GET", "/api/outlook/status")
            messages = self.request("GET", "/api/outlook/messages")
            connect = self.request("POST", "/api/outlook/connect")

        self.assertEqual(status.status_code, 200)
        self.assertFalse(status.json()["configured"])
        self.assertEqual(messages.status_code, 409)
        self.assertEqual(connect.status_code, 503)
        self.assertIn("Classic Outlook", connect.json()["detail"])

    def request(self, method, path, **kwargs):
        async def make_request():
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(
                transport=transport,
                base_url="http://testserver",
            ) as client:
                return await client.request(method, path, **kwargs)

        return asyncio.run(make_request())

    def test_disconnect_clears_local_session_and_known_message_ids(self):
        service = outlook_module.OutlookService()
        service._connected = True
        service._known_message_ids = {"inbox-message-1"}

        asyncio.run(service.disconnect())

        self.assertFalse(service._connected)
        self.assertEqual(service._known_message_ids, set())


if __name__ == "__main__":
    unittest.main()
