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

export type Conversation = {
  id: string
  title: string
  created_at: string
  updated_at: string
}

export type StoredMessage = ChatMessage & {
  id: string
  conversation_id: string
  created_at: string
}

export type ChatResponse = {
  assistant: string
  model: string
  reply: string
}

export type StreamEvent =
  | { type: 'token'; content: string }
  | { type: 'done'; assistant: string; model: string }
  | { type: 'error'; detail: string }

export type TranscriptionResponse = {
  text: string
  model: string
}

export type MemoryCategory = 'fact' | 'preference' | 'goal' | 'project' | 'note'

export type MemoryRecord = {
  id: string
  category: MemoryCategory
  memory_key: string
  value: string
  importance: number
  confidence: number
  source_conversation_id: string | null
  source_message_id: string | null
  created_at: string
  updated_at: string
}

export type MemoryWrite = Pick<
  MemoryRecord,
  'category' | 'memory_key' | 'value' | 'importance' | 'confidence'
>

export type DesktopApp = {
  id: string
  name: string
  description: string
  available: boolean
}

export type OutlookStatus = {
  configured: boolean
  connected: boolean
  status: 'disconnected' | 'connected'
  account: string | null
  error: string | null
}

export type OutlookMessage = {
  id: string
  subject: string
  sender: string
  sender_address: string
  received_at: string
  preview: string
  is_read: boolean
  body?: string
}

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? 'http://127.0.0.1:8081'

export function logVoiceTiming(label: string, durationMs: number) {
  console.info(`[JARVIS timing] ${label}: ${durationMs.toFixed(1)} ms`)
}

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

export async function streamChat(
  conversationId: string,
  message: string,
  messages: ChatMessage[],
  signal: AbortSignal,
  onEvent: (event: StreamEvent) => void,
): Promise<void> {
  const response = await fetch(`${API_BASE_URL}/api/chat/stream`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    signal,
    body: JSON.stringify({
      conversation_id: conversationId,
      message,
      messages: messages.map(({ role, content }) => ({ role, content })),
    }),
  })

  if (!response.ok) {
    const payload = (await response.json().catch(() => null)) as
      | { detail?: string }
      | null
    throw new Error(
      payload?.detail ?? `Streaming request failed with status ${response.status}`,
    )
  }

  if (!response.body) {
    throw new Error('The browser did not provide a streaming response body.')
  }

  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  let completed = false

  while (true) {
    const { value, done } = await reader.read()
    buffer += decoder.decode(value ?? new Uint8Array(), { stream: !done })
    const lines = buffer.split('\n')
    buffer = lines.pop() ?? ''

    for (const line of lines) {
      if (!line.trim()) {
        continue
      }
      const event = JSON.parse(line) as StreamEvent
      onEvent(event)
      if (event.type === 'error') {
        throw new Error(event.detail)
      }
      completed = event.type === 'done' || completed
    }

    if (done) {
      if (buffer.trim()) {
        const event = JSON.parse(buffer) as StreamEvent
        onEvent(event)
        if (event.type === 'error') {
          throw new Error(event.detail)
        }
        completed = event.type === 'done' || completed
      }
      if (!completed) {
        throw new Error('The streaming response ended unexpectedly.')
      }
      return
    }
  }

}

export async function transcribeAudio(
  audio: Blob,
  signal?: AbortSignal,
): Promise<TranscriptionResponse> {
  const startedAt = performance.now()
  const response = await fetch(`${API_BASE_URL}/api/voice/transcribe`, {
    method: 'POST',
    headers: { 'Content-Type': audio.type || 'audio/webm' },
    body: audio,
    signal,
  })
  const payload = (await response.json().catch(() => null)) as
    | TranscriptionResponse
    | { detail?: string }
    | null

  if (!response.ok) {
    throw new Error(
      payload && 'detail' in payload && payload.detail
        ? payload.detail
        : `Transcription failed with status ${response.status}`,
    )
  }
  if (!payload || !('text' in payload) || typeof payload.text !== 'string') {
    throw new Error('The backend returned an unexpected transcription response.')
  }
  logVoiceTiming('transcription started -> completed (browser)', performance.now() - startedAt)
  return payload as TranscriptionResponse
}

export async function warmVoice(): Promise<void> {
  const response = await fetch(`${API_BASE_URL}/api/voice/warmup`, { method: 'POST' })
  if (!response.ok) {
    const payload = (await response.json().catch(() => null)) as { detail?: string } | null
    throw new Error(payload?.detail ?? `Voice initialization failed with status ${response.status}`)
  }
}

export async function warmTranscription(): Promise<void> {
  const response = await fetch(`${API_BASE_URL}/api/voice/warmup/transcription`, {
    method: 'POST',
  })
  if (!response.ok) {
    const payload = (await response.json().catch(() => null)) as { detail?: string } | null
    throw new Error(
      payload?.detail ?? `Transcription initialization failed with status ${response.status}`,
    )
  }
}

export async function synthesizeSpeech(
  text: string,
  signal?: AbortSignal,
): Promise<Blob> {
  const startedAt = performance.now()
  const response = await fetch(`${API_BASE_URL}/api/voice/synthesize`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ text }),
    signal,
  })
  if (!response.ok) {
    const payload = (await response.json().catch(() => null)) as { detail?: string } | null
    throw new Error(
      payload?.detail ?? `Speech synthesis failed with status ${response.status}`,
    )
  }
  const audio = await response.blob()
  logVoiceTiming('TTS request started -> audio ready (browser)', performance.now() - startedAt)
  return audio
}

async function requestJson<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE_URL}${path}`, options)
  const payload = (await response.json().catch(() => null)) as
    | T
    | { detail?: string }
    | null

  if (!response.ok) {
    const detail =
      payload && typeof payload === 'object' && 'detail' in payload && payload.detail
        ? payload.detail
        : `Request failed with status ${response.status}`
    throw new Error(detail)
  }

  return payload as T
}

export async function createConversation(title: string): Promise<Conversation> {
  return requestJson<Conversation>('/api/conversations', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ title }),
  })
}

export async function fetchConversations(): Promise<Conversation[]> {
  return requestJson<Conversation[]>('/api/conversations')
}

export async function fetchConversationMessages(
  conversationId: string,
): Promise<StoredMessage[]> {
  return requestJson<StoredMessage[]>(
    `/api/conversations/${conversationId}/messages`,
  )
}

export async function saveConversationMessage(
  conversationId: string,
  message: Pick<ChatMessage, 'role' | 'content'>,
): Promise<StoredMessage> {
  return requestJson<StoredMessage>(
    `/api/conversations/${conversationId}/messages`,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(message),
    },
  )
}

export async function deleteConversation(conversationId: string): Promise<void> {
  const response = await fetch(
    `${API_BASE_URL}/api/conversations/${conversationId}`,
    { method: 'DELETE' },
  )

  if (!response.ok) {
    const payload = (await response.json().catch(() => null)) as
      | { detail?: string }
      | null
    throw new Error(
      payload?.detail ?? `Delete failed with status ${response.status}`,
    )
  }
}

export async function fetchMemories(): Promise<MemoryRecord[]> {
  return requestJson<MemoryRecord[]>('/api/memories')
}

export async function saveMemory(memory: MemoryWrite): Promise<MemoryRecord> {
  return requestJson<MemoryRecord>('/api/memories', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(memory),
  })
}

export async function updateMemory(
  memoryId: string,
  memory: MemoryWrite,
): Promise<MemoryRecord> {
  return requestJson<MemoryRecord>(`/api/memories/${memoryId}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(memory),
  })
}

export async function deleteMemory(memoryId: string): Promise<void> {
  const response = await fetch(`${API_BASE_URL}/api/memories/${memoryId}`, {
    method: 'DELETE',
  })
  if (!response.ok) {
    const payload = (await response.json().catch(() => null)) as
      | { detail?: string }
      | null
    throw new Error(payload?.detail ?? `Memory deletion failed with status ${response.status}`)
  }
}

export async function fetchDesktopApps(): Promise<DesktopApp[]> {
  return requestJson<DesktopApp[]>('/api/desktop/apps')
}

export async function launchDesktopApp(appId: string): Promise<Pick<DesktopApp, 'id' | 'name'>> {
  return requestJson<Pick<DesktopApp, 'id' | 'name'>>(
    `/api/desktop/apps/${encodeURIComponent(appId)}/launch`,
    { method: 'POST' },
  )
}

export async function fetchOutlookStatus(): Promise<OutlookStatus> {
  return requestJson<OutlookStatus>('/api/outlook/status')
}

export async function connectOutlook(): Promise<OutlookStatus> {
  return requestJson<OutlookStatus>('/api/outlook/connect', { method: 'POST' })
}

export async function disconnectOutlook(): Promise<void> {
  await requestJson<{ status: string }>('/api/outlook/connect', { method: 'DELETE' })
}

export async function fetchOutlookMessages(
  search = '',
  top = 30,
): Promise<OutlookMessage[]> {
  const query = new URLSearchParams({ search, top: String(top) })
  return requestJson<OutlookMessage[]>(`/api/outlook/messages?${query}`)
}

export async function fetchOutlookMessage(messageId: string): Promise<OutlookMessage> {
  return requestJson<OutlookMessage>(
    `/api/outlook/messages/${encodeURIComponent(messageId)}`,
  )
}
