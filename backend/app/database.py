import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4
from contextlib import closing


DEFAULT_DATABASE_PATH = Path(__file__).resolve().parents[2] / "data" / "jarvis.db"
DATABASE_PATH = Path(os.getenv("JARVIS_DATABASE_PATH", str(DEFAULT_DATABASE_PATH)))


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_connection() -> sqlite3.Connection:
    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DATABASE_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def init_db() -> None:
    with closing(get_connection()) as connection:
        with connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS conversations (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS messages (
                    id TEXT PRIMARY KEY,
                    conversation_id TEXT NOT NULL,
                    role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
                    content TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (conversation_id) REFERENCES conversations(id)
                        ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_messages_conversation
                    ON messages(conversation_id, created_at);
                CREATE INDEX IF NOT EXISTS idx_conversations_updated
                    ON conversations(updated_at DESC);
                """
            )


def create_conversation(title: str = "New conversation") -> dict[str, Any]:
    conversation_id = str(uuid4())
    timestamp = utc_now()
    with closing(get_connection()) as connection:
        with connection:
            connection.execute(
                """
                INSERT INTO conversations (id, title, created_at, updated_at)
                VALUES (?, ?, ?, ?)
                """,
                (conversation_id, title.strip() or "New conversation", timestamp, timestamp),
            )
    return get_conversation(conversation_id)


def list_conversations() -> list[dict[str, Any]]:
    with closing(get_connection()) as connection:
        rows = connection.execute(
            """
            SELECT id, title, created_at, updated_at
            FROM conversations
            ORDER BY updated_at DESC
            """
        ).fetchall()
    return [dict(row) for row in rows]


def get_conversation(conversation_id: str) -> dict[str, Any] | None:
    with closing(get_connection()) as connection:
        row = connection.execute(
            """
            SELECT id, title, created_at, updated_at
            FROM conversations
            WHERE id = ?
            """,
            (conversation_id,),
        ).fetchone()
    return dict(row) if row else None


def get_messages(conversation_id: str) -> list[dict[str, Any]]:
    with closing(get_connection()) as connection:
        rows = connection.execute(
            """
            SELECT id, conversation_id, role, content, created_at
            FROM messages
            WHERE conversation_id = ?
            ORDER BY created_at ASC
            """,
            (conversation_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def add_message(conversation_id: str, role: str, content: str) -> dict[str, Any]:
    message_id = str(uuid4())
    timestamp = utc_now()
    with closing(get_connection()) as connection:
        with connection:
            conversation = connection.execute(
                "SELECT id FROM conversations WHERE id = ?",
                (conversation_id,),
            ).fetchone()
            if conversation is None:
                raise KeyError(conversation_id)

            connection.execute(
                """
                INSERT INTO messages (id, conversation_id, role, content, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (message_id, conversation_id, role, content, timestamp),
            )
            connection.execute(
                "UPDATE conversations SET updated_at = ? WHERE id = ?",
                (timestamp, conversation_id),
            )
    return {
        "id": message_id,
        "conversation_id": conversation_id,
        "role": role,
        "content": content,
        "created_at": timestamp,
    }


def add_exchange(
    conversation_id: str,
    user_content: str,
    assistant_content: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    user_id = str(uuid4())
    assistant_id = str(uuid4())
    user_timestamp = utc_now()
    assistant_timestamp = utc_now()

    with closing(get_connection()) as connection:
        with connection:
            conversation = connection.execute(
                "SELECT id FROM conversations WHERE id = ?",
                (conversation_id,),
            ).fetchone()
            if conversation is None:
                raise KeyError(conversation_id)

            connection.executemany(
                """
                INSERT INTO messages (id, conversation_id, role, content, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                [
                    (user_id, conversation_id, "user", user_content, user_timestamp),
                    (
                        assistant_id,
                        conversation_id,
                        "assistant",
                        assistant_content,
                        assistant_timestamp,
                    ),
                ],
            )
            connection.execute(
                "UPDATE conversations SET updated_at = ? WHERE id = ?",
                (assistant_timestamp, conversation_id),
            )

    return (
        {
            "id": user_id,
            "conversation_id": conversation_id,
            "role": "user",
            "content": user_content,
            "created_at": user_timestamp,
        },
        {
            "id": assistant_id,
            "conversation_id": conversation_id,
            "role": "assistant",
            "content": assistant_content,
            "created_at": assistant_timestamp,
        },
    )


def delete_conversation(conversation_id: str) -> bool:
    with closing(get_connection()) as connection:
        with connection:
            cursor = connection.execute(
                "DELETE FROM conversations WHERE id = ?",
                (conversation_id,),
            )
    return cursor.rowcount > 0
