
import asyncio
import json
import logging
import sqlite3
import time
from collections.abc import AsyncIterator

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from typing import Literal
import httpx
from dotenv import load_dotenv
from starlette.responses import StreamingResponse

from . import database
from .database import (
    add_message,
    add_exchange,
    create_conversation,
    delete_conversation,
    get_conversation,
    get_messages,
    init_db,
    list_conversations,
)
from .long_term_memory import (
    MemoryCandidate,
    MemoryInstruction,
    capture_clear_fact,
    capture_explicit_memory,
    normalize_memory_key,
    pending_memory_conflict,
    process_pending_confirmation,
    process_forget_instruction,
    relevant_memory_context,
)
from .services.outlook import (
    OutlookConfigurationError,
    OutlookMessageNotFoundError,
    OutlookNotConnectedError,
    OutlookProfileError,
    outlook_service,
)
from .tools import desktop
from .voice import (
    synthesize_speech,
    transcribe_audio,
    warmup_speech,
    warmup_transcription,
)

app = FastAPI(
    title="JARVIS Local AI",
    description="Personal AI Operating Assistant",
    version="0.1.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

OLLAMA_URL = "http://localhost:11434/api/chat"
OLLAMA_MODEL = "qwen2.5:3b"
logger = logging.getLogger(__name__)

load_dotenv()


class ConversationMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1)


class ChatRequest(BaseModel):
    message: str
    messages: list[ConversationMessage] | None = Field(default=None, min_length=1)


class StreamChatRequest(ChatRequest):
    conversation_id: str


class ConversationCreateRequest(BaseModel):
    title: str = Field(default="New conversation", min_length=1, max_length=120)


class MessageCreateRequest(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=100_000)


class SpeechSynthesisRequest(BaseModel):
    text: str = Field(min_length=1, max_length=4_000)


class MemoryWriteRequest(BaseModel):
    category: Literal["fact", "preference", "goal", "project", "note"]
    memory_key: str = Field(min_length=1, max_length=120)
    value: str = Field(min_length=1, max_length=2_000)
    importance: int = Field(default=3, ge=1, le=5)
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)


init_db()


@app.get("/api/health")
async def health():
    return {
        "application": "JARVIS",
        "status": "online",
        "ai_engine": "Ollama",
        "model": OLLAMA_MODEL
    }


@app.post("/api/conversations", status_code=201)
async def create_conversation_endpoint(request: ConversationCreateRequest):
    return create_conversation(request.title)


@app.get("/api/conversations")
async def list_conversations_endpoint():
    return list_conversations()


@app.get("/api/conversations/{conversation_id}/messages")
async def get_conversation_messages(conversation_id: str):
    if get_conversation(conversation_id) is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return get_messages(conversation_id)


@app.post("/api/conversations/{conversation_id}/messages", status_code=201)
async def save_conversation_message(
    conversation_id: str,
    request: MessageCreateRequest,
):
    if not request.content.strip():
        raise HTTPException(status_code=400, detail="Message content cannot be empty")
    if get_conversation(conversation_id) is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return add_message(conversation_id, request.role, request.content)


@app.delete("/api/conversations/{conversation_id}", status_code=204)
async def delete_conversation_endpoint(conversation_id: str):
    if not delete_conversation(conversation_id):
        raise HTTPException(status_code=404, detail="Conversation not found")


@app.get("/api/memories")
async def list_memories_endpoint():
    return database.list_memories()


@app.post("/api/memories", status_code=201)
async def create_memory_endpoint(request: MemoryWriteRequest):
    memory_key = request.memory_key.strip()
    value = request.value.strip()
    if not memory_key or not value:
        raise HTTPException(status_code=400, detail="Memory key and value cannot be empty")
    normalized_key = normalize_memory_key(request.category, memory_key)
    return database.upsert_memory(
        request.category,
        memory_key,
        normalized_key,
        value,
        importance=request.importance,
        confidence=request.confidence,
    )


@app.put("/api/memories/{memory_id}")
async def update_memory_endpoint(memory_id: str, request: MemoryWriteRequest):
    if database.get_memory(memory_id) is None:
        raise HTTPException(status_code=404, detail="Memory not found")
    memory_key = request.memory_key.strip()
    value = request.value.strip()
    if not memory_key or not value:
        raise HTTPException(status_code=400, detail="Memory key and value cannot be empty")
    try:
        memory = database.update_memory(
            memory_id,
            request.category,
            memory_key,
            normalize_memory_key(request.category, memory_key),
            value,
            importance=request.importance,
            confidence=request.confidence,
        )
    except sqlite3.IntegrityError as error:
        raise HTTPException(
            status_code=409,
            detail="A memory with this category and key already exists",
        ) from error
    if memory is None:
        raise HTTPException(status_code=404, detail="Memory not found")
    return memory


@app.delete("/api/memories/{memory_id}", status_code=204)
async def delete_memory_endpoint(memory_id: str):
    if not database.delete_memory(memory_id):
        raise HTTPException(status_code=404, detail="Memory not found")


@app.get("/api/desktop/apps")
async def list_desktop_apps_endpoint():
    if not desktop.IS_WINDOWS:
        raise HTTPException(
            status_code=501,
            detail="Desktop app launching is only available on Windows.",
        )
    return desktop.list_apps()


@app.post("/api/desktop/apps/{app_id}/launch")
async def launch_desktop_app_endpoint(app_id: str):
    try:
        return desktop.launch_app(app_id)
    except desktop.UnknownDesktopAppError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except desktop.DesktopUnavailableError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    except OSError as error:
        logger.exception("desktop_app_launch_failed app_id=%s", app_id)
        raise HTTPException(status_code=503, detail="Windows could not open this application.") from error


@app.get("/api/outlook/status")
async def outlook_status_endpoint():
    try:
        return await outlook_service.status()
    except OutlookConfigurationError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error


@app.post("/api/outlook/connect")
async def outlook_connect_endpoint():
    try:
        return await outlook_service.connect()
    except OutlookConfigurationError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    except OutlookProfileError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error


@app.get("/api/outlook/connect/status")
async def outlook_connect_status_endpoint():
    try:
        return await outlook_service.status()
    except OutlookConfigurationError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error


@app.delete("/api/outlook/connect")
async def outlook_disconnect_endpoint():
    await outlook_service.disconnect()
    return {"status": "disconnected"}


@app.get("/api/outlook/messages")
async def outlook_messages_endpoint(
    search: str = Query(default="", max_length=120),
    top: int = Query(default=30, ge=1, le=50),
):
    try:
        return await outlook_service.list_messages(search=search, top=top)
    except OutlookConfigurationError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    except OutlookNotConnectedError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except OutlookProfileError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error


@app.get("/api/outlook/messages/{message_id}")
async def outlook_message_endpoint(message_id: str):
    try:
        return await outlook_service.get_message(message_id)
    except OutlookConfigurationError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    except OutlookNotConnectedError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except OutlookMessageNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except OutlookProfileError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error


@app.post("/api/voice/transcribe")
async def transcribe_voice(request: Request):
    started_at = time.perf_counter()
    audio = await request.body()
    if not audio:
        raise HTTPException(status_code=400, detail="Audio recording is empty")

    try:
        logger.info("voice_transcription_started audio_bytes=%d", len(audio))
        transcript = await asyncio.to_thread(
            transcribe_audio,
            audio,
            ".webm" if "webm" in request.headers.get("content-type", "") else ".audio",
        )
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except Exception as error:
        logger.exception("voice_transcription_failed")
        raise HTTPException(status_code=502, detail=f"Transcription failed: {error}") from error

    if not transcript:
        logger.info(
            "voice_transcription_empty duration_ms=%.1f",
            (time.perf_counter() - started_at) * 1000,
        )
        raise HTTPException(status_code=422, detail="No speech was detected")
    logger.info(
        "voice_transcription_request_completed duration_ms=%.1f",
        (time.perf_counter() - started_at) * 1000,
    )
    return {"text": transcript, "model": "faster-whisper"}


@app.post("/api/voice/warmup")
async def warmup_voice():
    started_at = time.perf_counter()
    try:
        await asyncio.gather(
            asyncio.to_thread(warmup_speech),
            asyncio.to_thread(warmup_transcription),
        )
    except Exception as error:
        logger.exception("voice_warmup_failed")
        raise HTTPException(status_code=503, detail=f"Voice initialization failed: {error}") from error
    duration_ms = (time.perf_counter() - started_at) * 1000
    logger.info("voice_warmup_completed duration_ms=%.1f", duration_ms)
    return {"status": "ready", "duration_ms": round(duration_ms, 1)}


@app.post("/api/voice/warmup/transcription")
async def warmup_transcription_endpoint():
    started_at = time.perf_counter()
    try:
        await asyncio.to_thread(warmup_transcription)
    except Exception as error:
        logger.exception("voice_transcription_warmup_failed")
        raise HTTPException(
            status_code=503,
            detail=f"Transcription initialization failed: {error}",
        ) from error
    duration_ms = (time.perf_counter() - started_at) * 1000
    logger.info("voice_transcription_warmup_completed duration_ms=%.1f", duration_ms)
    return {"status": "ready", "duration_ms": round(duration_ms, 1)}


@app.post("/api/voice/synthesize")
async def synthesize_voice(request: SpeechSynthesisRequest):
    started_at = time.perf_counter()
    try:
        logger.info("voice_synthesis_started chars=%d", len(request.text))
        audio = await asyncio.to_thread(synthesize_speech, request.text.strip())
    except FileNotFoundError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    except Exception as error:
        logger.exception("voice_synthesis_failed")
        raise HTTPException(status_code=502, detail=f"Speech synthesis failed: {error}") from error

    logger.info(
        "voice_synthesis_request_completed duration_ms=%.1f audio_bytes=%d",
        (time.perf_counter() - started_at) * 1000,
        len(audio),
    )
    return StreamingResponse(
        iter([audio]),
        media_type="audio/wav",
        headers={"Cache-Control": "no-store"},
    )


@app.post("/api/chat")
async def chat(request: ChatRequest):

    if not request.message.strip():
        raise HTTPException(
            status_code=400,
            detail="Message cannot be empty"
        )

    instruction = capture_explicit_memory(request.message)
    instruction = instruction or process_forget_instruction(request.message)
    conversation = request.messages or [
        ConversationMessage(role="user", content=request.message)
    ]
    system_prompt = build_system_prompt(
        request.message,
        instruction.result if instruction else "",
    )
    payload = {
        "model": OLLAMA_MODEL,
        "messages": [
            {"role": "system", "content": system_prompt},
            *[message.model_dump() for message in conversation],
        ],
        "stream": False
    }

    try:
        async with httpx.AsyncClient(timeout=180) as client:
            response = await client.post(
                OLLAMA_URL,
                json=payload
            )
            response.raise_for_status()

        result = response.json()
        reply = result.get("message", {}).get("content")
        if not isinstance(reply, str) or not reply.strip():
            raise HTTPException(
                status_code=502,
                detail="Ollama returned an unexpected response"
            )

        return {
            "assistant": "JARVIS",
            "model": OLLAMA_MODEL,
            "reply": reply
        }

    except httpx.ConnectError:
        raise HTTPException(
            status_code=503,
            detail="Ollama is unavailable"
        )

    except httpx.TimeoutException:
        raise HTTPException(
            status_code=504,
            detail="Ollama did not respond before the timeout"
        )

    except httpx.HTTPError as error:
        raise HTTPException(
            status_code=502,
            detail=str(error)
        )


def build_system_prompt(message: str, memory_instruction: str = "") -> str:
    prompt = (
        "You are JARVIS, a helpful personal AI assistant. "
        "Be intelligent, precise and conversational. "
        "Do not claim to have executed actions unless they have actually been performed."
    )
    memory_context = relevant_memory_context(message)
    if memory_context:
        prompt += f"\n\n{memory_context}"
    if memory_instruction:
        prompt += (
            "\n\nMemory action result: "
            f"{memory_instruction} Acknowledge this accurately and briefly."
        )
    prompt += (
        "\n\nMemory policy: Save personal information only when the user explicitly "
        "asks you to remember it or clearly states a durable fact, preference, goal, "
        "or project. Do not claim to remember information that was not saved. "
        "When asked what you remember about the user, summarize only the saved memory "
        "context provided above; if none is provided, say that no saved memories are available."
    )
    return prompt


def ollama_payload(
    request: ChatRequest,
    stream: bool,
    memory_instruction: str = "",
) -> dict:
    conversation = request.messages or [
        ConversationMessage(role="user", content=request.message)
    ]
    return {
        "model": OLLAMA_MODEL,
        "messages": [
            {
                "role": "system",
                "content": build_system_prompt(request.message, memory_instruction)
            },
            *[message.model_dump() for message in conversation],
        ],
        "stream": stream,
    }


def stream_event(event: dict) -> bytes:
    return f"{json.dumps(event)}\n".encode("utf-8")


async def ollama_stream(
    request: StreamChatRequest,
    memory_instruction: str = "",
    pending_change: tuple[dict, MemoryCandidate] | None = None,
    memory_source_key: str | None = None,
) -> AsyncIterator[bytes]:
    assistant_parts: list[str] = []
    started_at = time.perf_counter()
    first_token_logged = False
    try:
        async with httpx.AsyncClient(timeout=180) as client:
            async with client.stream(
                "POST",
                OLLAMA_URL,
                json=ollama_payload(request, stream=True, memory_instruction=memory_instruction),
            ) as response:
                response.raise_for_status()
                async for line in response.aiter_lines():
                    if not line:
                        continue
                    try:
                        chunk = json.loads(line)
                    except json.JSONDecodeError:
                        yield stream_event(
                            {"type": "error", "detail": "Ollama returned invalid streaming data"}
                        )
                        return

                    if chunk.get("error"):
                        yield stream_event({"type": "error", "detail": str(chunk["error"])})
                        return

                    content = chunk.get("message", {}).get("content", "")
                    if isinstance(content, str) and content:
                        if not first_token_logged:
                            logger.info(
                                "chat_first_token model=%s duration_ms=%.1f",
                                OLLAMA_MODEL,
                                (time.perf_counter() - started_at) * 1000,
                            )
                            first_token_logged = True
                        assistant_parts.append(content)
                        yield stream_event({"type": "token", "content": content})

                    if chunk.get("done"):
                        assistant_reply = "".join(assistant_parts).strip()
                        if not assistant_reply:
                            yield stream_event(
                                {"type": "error", "detail": "Ollama returned an empty response"}
                            )
                            return
                        try:
                            user_message, _ = add_exchange(
                                request.conversation_id,
                                request.message.strip(),
                                assistant_reply,
                            )
                            if memory_source_key:
                                database.link_memory_source(
                                    memory_source_key,
                                    request.conversation_id,
                                    user_message["id"],
                                )
                            if pending_change:
                                existing, candidate = pending_change
                                database.save_pending_memory_update(
                                    request.conversation_id,
                                    existing,
                                    candidate.category,
                                    candidate.memory_key,
                                    candidate.normalized_key,
                                    candidate.value,
                                )
                            elif not memory_instruction:
                                normalized_key = capture_clear_fact(
                                    request.message,
                                    request.conversation_id,
                                    user_message["id"],
                                )
                                if normalized_key:
                                    database.link_memory_source(
                                        normalized_key,
                                        request.conversation_id,
                                        user_message["id"],
                                    )
                        except KeyError:
                            yield stream_event(
                                {"type": "error", "detail": "Conversation not found"}
                            )
                            return
                        yield stream_event(
                            {
                                "type": "done",
                                "assistant": "JARVIS",
                                "model": OLLAMA_MODEL,
                            }
                        )
                        return
    except httpx.ConnectError:
        yield stream_event({"type": "error", "detail": "Ollama is unavailable"})
    except httpx.TimeoutException:
        yield stream_event(
            {"type": "error", "detail": "Ollama did not respond before the timeout"}
        )
    except httpx.HTTPError as error:
        yield stream_event({"type": "error", "detail": str(error)})
    except asyncio.CancelledError:
        raise


@app.post("/api/chat/stream")
async def stream_chat(request: StreamChatRequest):
    if not request.message.strip():
        raise HTTPException(status_code=400, detail="Message cannot be empty")
    if get_conversation(request.conversation_id) is None:
        raise HTTPException(status_code=404, detail="Conversation not found")

    instruction = capture_explicit_memory(
        request.message,
        request.conversation_id,
    )
    instruction = instruction or process_forget_instruction(request.message)
    instruction = instruction or process_pending_confirmation(
        request.message,
        request.conversation_id,
    )
    pending_change = None
    unresolved_changes = database.list_pending_memory_updates(request.conversation_id)
    if instruction is None and unresolved_changes:
        instruction = MemoryInstruction(
            action="confirmation_pending",
            result=(
                f"The user still has a proposed change to '{unresolved_changes[0]['memory_key']}' "
                "awaiting a clear yes or no. Do not overwrite any memory. Remind the user to confirm "
                "or reject that specific change first."
            ),
        )
    elif instruction is None:
        pending_change = pending_memory_conflict(request.message)
        if pending_change:
            existing, candidate = pending_change
            instruction = MemoryInstruction(
                action="confirmation_required",
                result=(
                    f"The saved '{candidate.memory_key}' value is '{existing['value']}', while the "
                    f"user now stated '{candidate.value}'. Do not change the stored value yet. Ask "
                    "whether to replace it; only apply the proposed value after a clear yes in this "
                    "same conversation, or leave it unchanged after a no."
                ),
            )
    return StreamingResponse(
        ollama_stream(
            request,
            instruction.result if instruction else "",
            pending_change,
            (
                instruction.normalized_key
                if instruction and instruction.action in {"updated", "remembered"}
                else None
            ),
        ),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
