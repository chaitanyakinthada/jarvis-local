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

                CREATE TABLE IF NOT EXISTS memories (
                    id TEXT PRIMARY KEY,
                    category TEXT NOT NULL CHECK (
                        category IN ('fact', 'preference', 'goal', 'project', 'note')
                    ),
                    memory_key TEXT NOT NULL,
                    normalized_key TEXT NOT NULL UNIQUE,
                    value TEXT NOT NULL,
                    importance INTEGER NOT NULL DEFAULT 3 CHECK (
                        importance BETWEEN 1 AND 5
                    ),
                    confidence REAL NOT NULL DEFAULT 1.0 CHECK (
                        confidence BETWEEN 0.0 AND 1.0
                    ),
                    source_conversation_id TEXT,
                    source_message_id TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (source_conversation_id) REFERENCES conversations(id)
                        ON DELETE SET NULL,
                    FOREIGN KEY (source_message_id) REFERENCES messages(id)
                        ON DELETE SET NULL
                );
                CREATE INDEX IF NOT EXISTS idx_memories_updated
                    ON memories(updated_at DESC);
                """
            )
            memory_columns = {
                row["name"]
                for row in connection.execute("PRAGMA table_info(memories)").fetchall()
            }
            if "importance" not in memory_columns:
                connection.execute(
                    "ALTER TABLE memories ADD COLUMN importance INTEGER NOT NULL DEFAULT 3"
                )
            if "confidence" not in memory_columns:
                connection.execute(
                    "ALTER TABLE memories ADD COLUMN confidence REAL NOT NULL DEFAULT 1.0"
                )
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS pending_memory_updates (
                    id TEXT PRIMARY KEY,
                    conversation_id TEXT NOT NULL,
                    memory_id TEXT NOT NULL,
                    category TEXT NOT NULL,
                    memory_key TEXT NOT NULL,
                    normalized_key TEXT NOT NULL,
                    value TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    UNIQUE (conversation_id, memory_id),
                    FOREIGN KEY (conversation_id) REFERENCES conversations(id)
                        ON DELETE CASCADE,
                    FOREIGN KEY (memory_id) REFERENCES memories(id)
                        ON DELETE CASCADE
                );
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


def list_memories() -> list[dict[str, Any]]:
    with closing(get_connection()) as connection:
        rows = connection.execute(
            """
            SELECT id, category, memory_key, value, importance, confidence,
                   source_conversation_id, source_message_id, created_at, updated_at
            FROM memories
            ORDER BY updated_at DESC
            """
        ).fetchall()
    return [dict(row) for row in rows]


def get_memory(memory_id: str) -> dict[str, Any] | None:
    with closing(get_connection()) as connection:
        row = connection.execute(
            """
            SELECT id, category, memory_key, value, importance, confidence,
                   source_conversation_id, source_message_id, created_at, updated_at
            FROM memories
            WHERE id = ?
            """,
            (memory_id,),
        ).fetchone()
    return dict(row) if row else None


def upsert_memory(
    category: str,
    memory_key: str,
    normalized_key: str,
    value: str,
    source_conversation_id: str | None = None,
    source_message_id: str | None = None,
    importance: int = 3,
    confidence: float = 1.0,
) -> dict[str, Any]:
    memory_id = str(uuid4())
    timestamp = utc_now()
    with closing(get_connection()) as connection:
        with connection:
            connection.execute(
                """
                INSERT INTO memories (
                    id, category, memory_key, normalized_key, value, importance, confidence,
                    source_conversation_id, source_message_id, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(normalized_key) DO UPDATE SET
                    category = excluded.category,
                    memory_key = excluded.memory_key,
                    value = excluded.value,
                    importance = excluded.importance,
                    confidence = excluded.confidence,
                    source_conversation_id = excluded.source_conversation_id,
                    source_message_id = excluded.source_message_id,
                    updated_at = excluded.updated_at
                """,
                (
                    memory_id,
                    category,
                    memory_key,
                    normalized_key,
                    value,
                    importance,
                    confidence,
                    source_conversation_id,
                    source_message_id,
                    timestamp,
                    timestamp,
                ),
            )
            row = connection.execute(
                "SELECT id FROM memories WHERE normalized_key = ?",
                (normalized_key,),
            ).fetchone()
            connection.execute(
                "DELETE FROM pending_memory_updates WHERE memory_id = ?",
                (row["id"],),
            )
    result = get_memory(row["id"])
    if result is None:
        raise RuntimeError("Memory was saved but could not be retrieved")
    return result


def update_memory(
    memory_id: str,
    category: str,
    memory_key: str,
    normalized_key: str,
    value: str,
    importance: int = 3,
    confidence: float = 1.0,
) -> dict[str, Any] | None:
    timestamp = utc_now()
    with closing(get_connection()) as connection:
        with connection:
            connection.execute(
                """
                UPDATE memories
                SET category = ?, memory_key = ?, normalized_key = ?, value = ?,
                    importance = ?, confidence = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    category,
                    memory_key,
                    normalized_key,
                    value,
                    importance,
                    confidence,
                    timestamp,
                    memory_id,
                ),
            )
            connection.execute(
                "DELETE FROM pending_memory_updates WHERE memory_id = ?",
                (memory_id,),
            )
    return get_memory(memory_id)


def delete_memory(memory_id: str) -> bool:
    with closing(get_connection()) as connection:
        with connection:
            cursor = connection.execute(
                "DELETE FROM memories WHERE id = ?",
                (memory_id,),
            )
    return cursor.rowcount > 0


def find_memory_by_normalized_key(normalized_key: str) -> dict[str, Any] | None:
    with closing(get_connection()) as connection:
        row = connection.execute(
            "SELECT id FROM memories WHERE normalized_key = ?",
            (normalized_key,),
        ).fetchone()
    return get_memory(row["id"]) if row else None


def list_pending_memory_updates(conversation_id: str) -> list[dict[str, Any]]:
    with closing(get_connection()) as connection:
        rows = connection.execute(
            """
            SELECT id, conversation_id, memory_id, category, memory_key,
                   normalized_key, value, created_at
            FROM pending_memory_updates
            WHERE conversation_id = ?
            ORDER BY created_at DESC
            """,
            (conversation_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def save_pending_memory_update(
    conversation_id: str,
    memory: dict[str, Any],
    category: str,
    memory_key: str,
    normalized_key: str,
    value: str,
) -> None:
    with closing(get_connection()) as connection:
        with connection:
            connection.execute(
                """
                INSERT INTO pending_memory_updates (
                    id, conversation_id, memory_id, category, memory_key,
                    normalized_key, value, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(conversation_id, memory_id) DO UPDATE SET
                    category = excluded.category,
                    memory_key = excluded.memory_key,
                    normalized_key = excluded.normalized_key,
                    value = excluded.value,
                    created_at = excluded.created_at
                """,
                (
                    str(uuid4()),
                    conversation_id,
                    memory["id"],
                    category,
                    memory_key,
                    normalized_key,
                    value,
                    utc_now(),
                ),
            )


def delete_pending_memory_update(pending_id: str) -> None:
    with closing(get_connection()) as connection:
        with connection:
            connection.execute(
                "DELETE FROM pending_memory_updates WHERE id = ?",
                (pending_id,),
            )


def find_memories_forget_match(query: str) -> dict[str, Any] | None:
    terms = {term for term in query.casefold().split() if len(term) > 2}
    if not terms:
        return None

    memories = list_memories()
    scored: list[tuple[int, dict[str, Any]]] = []
    for memory in memories:
        searchable = f"{memory['memory_key']} {memory['value']}".casefold()
        score = sum(1 for term in terms if term in searchable)
        if score:
            scored.append((score, memory))
    scored.sort(key=lambda item: (item[0], item[1]["updated_at"]), reverse=True)
    if not scored or (len(scored) > 1 and scored[0][0] == scored[1][0]):
        return None
    return scored[0][1]


def retrieve_memories(query: str, limit: int = 6) -> list[dict[str, Any]]:
    import re

    stop_words = {
        "about", "after", "again", "also", "and", "are", "can", "could",
        "did", "does", "for", "from", "have", "help", "how", "into", "jarvis",
        "know", "like", "me", "my", "please", "remember", "should", "tell",
        "that", "the", "this", "what", "when", "where", "which", "who",
        "will", "with", "would", "you", "your",
    }
    terms = {
        token for token in re.findall(r"[a-z0-9]+", query.casefold())
        if len(token) > 2 and token not in stop_words
    }
    memories = list_memories()
    if not memories:
        return []
    if not terms:
        memories.sort(
            key=lambda memory: (
                memory["importance"],
                memory["confidence"],
                memory["updated_at"],
            ),
            reverse=True,
        )
        return memories[:limit]

    scored: list[tuple[int, dict[str, Any]]] = []
    for memory in memories:
        key_terms = set(re.findall(r"[a-z0-9]+", memory["memory_key"].casefold()))
        value_terms = set(re.findall(r"[a-z0-9]+", memory["value"].casefold()))
        category_terms = set(re.findall(r"[a-z0-9]+", memory["category"].casefold()))
        score = (
            3 * len(terms & key_terms)
            + len(terms & value_terms)
            + len(terms & category_terms)
        )
        if score:
            scored.append((score, memory))
    scored.sort(
        key=lambda item: (
            item[0],
            item[1]["importance"],
            item[1]["confidence"],
            item[1]["updated_at"],
        ),
        reverse=True,
    )
    return [memory for _, memory in scored[:limit]]


def link_memory_source(
    normalized_key: str,
    conversation_id: str,
    message_id: str,
) -> None:
    with closing(get_connection()) as connection:
        with connection:
            connection.execute(
                """
                UPDATE memories
                SET source_conversation_id = ?, source_message_id = ?
                WHERE normalized_key = ?
                """,
                (conversation_id, message_id, normalized_key),
            )
