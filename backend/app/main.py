
import asyncio
import json
from collections.abc import AsyncIterator

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from typing import Literal
import httpx
from starlette.responses import StreamingResponse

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
from .voice import synthesize_speech, transcribe_audio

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


@app.post("/api/voice/transcribe")
async def transcribe_voice(request: Request):
    audio = await request.body()
    if not audio:
        raise HTTPException(status_code=400, detail="Audio recording is empty")

    try:
        transcript = await asyncio.to_thread(
            transcribe_audio,
            audio,
            ".webm" if "webm" in request.headers.get("content-type", "") else ".audio",
        )
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except Exception as error:
        raise HTTPException(status_code=502, detail=f"Transcription failed: {error}") from error

    if not transcript:
        raise HTTPException(status_code=422, detail="No speech was detected")
    return {"text": transcript, "model": "faster-whisper"}


@app.post("/api/voice/synthesize")
async def synthesize_voice(request: SpeechSynthesisRequest):
    try:
        audio = await asyncio.to_thread(synthesize_speech, request.text.strip())
    except FileNotFoundError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    except Exception as error:
        raise HTTPException(status_code=502, detail=f"Speech synthesis failed: {error}") from error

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

    conversation = request.messages or [
        ConversationMessage(role="user", content=request.message)
    ]
    payload = {
        "model": OLLAMA_MODEL,
        "messages": [
            {
                "role": "system",
                "content": (
                    "You are JARVIS, a helpful personal AI assistant. "
                    "Be intelligent, precise and conversational. "
                    "Do not claim to have executed actions unless "
                    "they have actually been performed."
                )
            },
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


def ollama_payload(request: ChatRequest, stream: bool) -> dict:
    conversation = request.messages or [
        ConversationMessage(role="user", content=request.message)
    ]
    return {
        "model": OLLAMA_MODEL,
        "messages": [
            {
                "role": "system",
                "content": (
                    "You are JARVIS, a helpful personal AI assistant. "
                    "Be intelligent, precise and conversational. "
                    "Do not claim to have executed actions unless "
                    "they have actually been performed."
                )
            },
            *[message.model_dump() for message in conversation],
        ],
        "stream": stream,
    }


def stream_event(event: dict) -> bytes:
    return f"{json.dumps(event)}\n".encode("utf-8")


async def ollama_stream(request: StreamChatRequest) -> AsyncIterator[bytes]:
    assistant_parts: list[str] = []
    try:
        async with httpx.AsyncClient(timeout=180) as client:
            async with client.stream(
                "POST",
                OLLAMA_URL,
                json=ollama_payload(request, stream=True),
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
                            add_exchange(
                                request.conversation_id,
                                request.message.strip(),
                                assistant_reply,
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

    return StreamingResponse(
        ollama_stream(request),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
