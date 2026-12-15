
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from typing import Literal
import httpx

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


@app.get("/api/health")
async def health():
    return {
        "application": "JARVIS",
        "status": "online",
        "ai_engine": "Ollama",
        "model": OLLAMA_MODEL
    }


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
