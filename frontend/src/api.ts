export type HealthResponse = {
  application: string
  status: string
  ai_engine: string
  model: string
}

export type ChatRole = 'user' | 'assistant'

export type ChatMessage = {
  role: ChatRole
  content: string
  timestamp?: string
}

export type ChatResponse = {
  assistant: string
  model: string
  reply: string
}

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? 'http://127.0.0.1:8081'

export async function fetchHealth(): Promise<HealthResponse> {
  const response = await fetch(`${API_BASE_URL}/api/health`)

  if (!response.ok) {
    throw new Error(`Health check failed with status ${response.status}`)
  }

  return response.json() as Promise<HealthResponse>
}

export async function sendChat(
  message: string,
  messages?: ChatMessage[],
): Promise<ChatResponse> {
  const response = await fetch(`${API_BASE_URL}/api/chat`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      message,
      messages: messages?.map(({ role, content }) => ({ role, content })),
    }),
  })

  const payload = (await response.json().catch(() => null)) as
    | ChatResponse
    | { detail?: string }
    | null

  if (!response.ok) {
    const detail =
      payload && 'detail' in payload && payload.detail
        ? payload.detail
        : `Chat request failed with status ${response.status}`
    throw new Error(detail)
  }

  if (
    !payload ||
    !('reply' in payload) ||
    typeof payload.reply !== 'string' ||
    typeof payload.model !== 'string'
  ) {
    throw new Error('The backend returned an unexpected chat response.')
  }

  return payload as ChatResponse
}
