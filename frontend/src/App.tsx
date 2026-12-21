import { useEffect, useRef, useState } from 'react'
import {
  AlertCircle,
  Activity,
  ArrowUpRight,
  Bot,
  BriefcaseBusiness,
  CheckCircle2,
  ChevronRight,
  CircleHelp,
  Code2,
  Cpu,
  FileSearch,
  FolderKanban,
  Gauge,
  LayoutDashboard,
  Menu,
  Mic,
  MicOff,
  MessageSquareText,
  Network,
  PanelLeftClose,
  PanelLeftOpen,
  Search,
  Send,
  Settings,
  ShieldCheck,
  Square,
  Sparkles,
  TestTube2,
  Trash2,
  UserRound,
  Volume2,
  VolumeX,
  X,
} from 'lucide-react'
import { NavLink, Route, Routes, useLocation, useNavigate, useParams } from 'react-router-dom'
import {
  createConversation,
  deleteConversation,
  fetchConversationMessages,
  fetchConversations,
  fetchHealth,
  synthesizeSpeech,
  streamChat,
  transcribeAudio,
  type ChatMessage,
  type Conversation,
  type HealthResponse,
} from './api'
import './App.css'

const navigation = [
  { label: 'Overview', path: '/', icon: LayoutDashboard },
  { label: 'JARVIS Chat', path: '/chat', icon: MessageSquareText },
  { label: 'Career Intelligence', path: '/career', icon: BriefcaseBusiness },
  { label: 'Developer', path: '/developer', icon: Code2 },
  { label: 'QA Engineer', path: '/qa', icon: TestTube2 },
  { label: 'DevOps / SRE', path: '/devops', icon: Network },
  { label: 'Research', path: '/research', icon: FileSearch },
  { label: 'Desktop Assistant', path: '/desktop', icon: Cpu },
  { label: 'Memory', path: '/memory', icon: FolderKanban },
  { label: 'Automation', path: '/automation', icon: Activity },
]

const capabilityCards = [
  {
    title: 'Career Intelligence',
    description: 'Resume analysis, job matching, and interview preparation.',
    path: '/career',
    icon: BriefcaseBusiness,
    accent: 'cyan',
  },
  {
    title: 'Developer Workspace',
    description: 'Understand codebases, debug issues, and plan changes.',
    path: '/developer',
    icon: Code2,
    accent: 'blue',
  },
  {
    title: 'QA Engineering',
    description: 'Design test coverage and make quality visible.',
    path: '/qa',
    icon: TestTube2,
    accent: 'violet',
  },
  {
    title: 'Research Desk',
    description: 'Gather, compare, and organize trusted findings.',
    path: '/research',
    icon: FileSearch,
    accent: 'teal',
  },
]

function App() {
  const [sidebarOpen, setSidebarOpen] = useState(true)
  const [mobileNavOpen, setMobileNavOpen] = useState(false)
  const [health, setHealth] = useState<HealthResponse | null>(null)
  const [healthError, setHealthError] = useState(false)

  useEffect(() => {
    let active = true

    fetchHealth()
      .then((response) => {
        if (active) {
          setHealth(response)
          setHealthError(false)
        }
      })
      .catch(() => {
        if (active) {
          setHealthError(true)
        }
      })

    return () => {
      active = false
    }
  }, [])

  return (
    <div className={`app-shell ${sidebarOpen ? '' : 'sidebar-collapsed'}`}>
      <Sidebar
        open={sidebarOpen}
        mobileOpen={mobileNavOpen}
        onCloseMobile={() => setMobileNavOpen(false)}
      />
      {mobileNavOpen && (
        <button
          className="mobile-backdrop"
          type="button"
          aria-label="Close navigation"
          onClick={() => setMobileNavOpen(false)}
        />
      )}
      <main className="main-content">
        <header className="topbar">
          <button
            className="icon-button mobile-menu-button"
            type="button"
            aria-label="Open navigation"
            onClick={() => setMobileNavOpen(true)}
          >
            <Menu size={20} />
          </button>
          <div className="breadcrumb">
            <span className="breadcrumb-muted">Workspace</span>
            <ChevronRight size={14} />
            <BreadcrumbTitle />
          </div>
          <div className="topbar-actions">
            <div className="connection-pill">
              <span className={`status-dot ${health && !healthError ? 'online' : ''}`} />
              {healthError ? 'Backend offline' : health ? 'Systems online' : 'Checking systems'}
            </div>
            <button className="icon-button" type="button" aria-label="Search">
              <Search size={18} />
            </button>
            <button className="profile-button" type="button" aria-label="Open profile">
              CK
            </button>
          </div>
        </header>

        <div className="content-wrap">
          <Routes>
            <Route
              path="/"
              element={<Overview health={health} healthError={healthError} onNavigate={() => undefined} />}
            />
            <Route
              path="/chat"
              element={<ChatPage />}
            />
            <Route
              path="/chat/:conversationId"
              element={<ChatPage />}
            />
            <Route path="*" element={<ModulePage />} />
          </Routes>
        </div>
      </main>
      <button
        className="sidebar-toggle icon-button"
        type="button"
        aria-label={sidebarOpen ? 'Collapse sidebar' : 'Expand sidebar'}
        onClick={() => setSidebarOpen((open) => !open)}
      >
        {sidebarOpen ? <PanelLeftClose size={18} /> : <PanelLeftOpen size={18} />}
      </button>
    </div>
  )
}

function ChatPage() {
  const { conversationId: routeConversationId } = useParams<{ conversationId: string }>()
  const navigate = useNavigate()
  const [conversations, setConversations] = useState<Conversation[]>([])
  const [selectedConversationId, setSelectedConversationId] = useState<string | null>(
    routeConversationId ?? null,
  )
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [draft, setDraft] = useState('')
  const [isSending, setIsSending] = useState(false)
  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [voiceEnabled, setVoiceEnabled] = useState(false)
  const [voiceMuted, setVoiceMuted] = useState(false)
  const [isRecording, setIsRecording] = useState(false)
  const [isSpeaking, setIsSpeaking] = useState(false)
  const abortControllerRef = useRef<AbortController | null>(null)
  const mediaRecorderRef = useRef<MediaRecorder | null>(null)
  const audioChunksRef = useRef<Blob[]>([])
  const speechQueueRef = useRef<string[]>([])
  const speechBufferRef = useRef('')
  const speechProcessingRef = useRef(false)
  const audioRef = useRef<HTMLAudioElement | null>(null)
  const messagesEndRef = useRef<HTMLDivElement>(null)
  const textareaRef = useRef<HTMLTextAreaElement>(null)

  useEffect(() => {
    let active = true
    fetchConversations()
      .then((storedConversations) => {
        if (!active) {
          return
        }

        setConversations(storedConversations)
        const storedConversationId = localStorage.getItem('jarvis.activeConversationId')
        const requestedConversationId = routeConversationId ?? storedConversationId
        const requestedConversation = storedConversations.find(
          ({ id }) => id === requestedConversationId,
        )

        if (requestedConversation) {
          setSelectedConversationId(requestedConversation.id)
          localStorage.setItem('jarvis.activeConversationId', requestedConversation.id)
          if (!routeConversationId) {
            navigate(`/chat/${requestedConversation.id}`, { replace: true })
          }
          return
        }

        if (routeConversationId) {
          navigate('/chat', { replace: true })
        }
        localStorage.removeItem('jarvis.activeConversationId')
        setSelectedConversationId(null)
        setMessages([])
      })
      .catch((requestError) => {
        if (active) {
          setError(getErrorMessage(requestError))
        }
      })
      .finally(() => {
        if (active) {
          setIsLoading(false)
        }
      })

    return () => {
      active = false
    }
  }, [navigate, routeConversationId])

  useEffect(() => {
    if (!selectedConversationId) {
      return
    }

    let active = true
    fetchConversationMessages(selectedConversationId)
      .then((storedMessages) => {
        if (active) {
          setMessages(storedMessages.map(toChatMessage))
        }
      })
      .catch((requestError) => {
        if (active) {
          localStorage.removeItem('jarvis.activeConversationId')
          setError(getErrorMessage(requestError))
          setSelectedConversationId(null)
          navigate('/chat', { replace: true })
        }
      })
      .finally(() => {
        if (active) {
          setIsLoading(false)
        }
      })

    return () => {
      active = false
    }
  }, [navigate, selectedConversationId])

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, isSending])

  useEffect(() => {
    textareaRef.current?.focus()
  }, [])

  async function sendMessage(content: string) {
    if (!content || isSending) {
      return
    }

    let conversationId = selectedConversationId
    try {
      if (!conversationId) {
        const conversation = await createConversation(createConversationTitle(content))
        conversationId = conversation.id
        setConversations([conversation, ...conversations])
        setSelectedConversationId(conversation.id)
        localStorage.setItem('jarvis.activeConversationId', conversation.id)
        navigate(`/chat/${conversation.id}`, { replace: true })
      }
    } catch (requestError) {
      setError(getErrorMessage(requestError))
      return
    }
    if (!conversationId) {
      setError('A conversation could not be selected.')
      return
    }

    const userMessage: ChatMessage = {
      role: 'user',
      content,
      timestamp: new Date().toISOString(),
    }
    const nextMessages = [...messages, userMessage]
    setMessages(nextMessages)
    setDraft('')
    setError(null)
    setIsSending(true)

    try {
      const assistantMessage: ChatMessage = {
        role: 'assistant',
        content: '',
        timestamp: new Date().toISOString(),
      }
      const controller = new AbortController()
      abortControllerRef.current = controller
      let completed = false
      await streamChat(
        conversationId,
        content,
        nextMessages,
        controller.signal,
        (event) => {
          if (event.type === 'token') {
            assistantMessage.content += event.content
            setMessages([...nextMessages, { ...assistantMessage }])
            if (voiceEnabled && !voiceMuted) {
              enqueueSpeech(event.content)
            }
          } else if (event.type === 'done') {
            completed = true
            flushSpeechBuffer()
          }
        },
      )
      if (!completed) {
        throw new Error('The streaming response ended unexpectedly.')
      }
      setConversations(await fetchConversations())
    } catch (requestError) {
      setMessages(messages)
      setError(
        abortControllerRef.current?.signal.aborted
          ? 'Generation stopped. Nothing was saved.'
          : getErrorMessage(requestError),
      )
    } finally {
      abortControllerRef.current = null
      setIsSending(false)
      textareaRef.current?.focus()
    }
  }

  async function handleSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    await sendMessage(draft.trim())
  }

  function enqueueSpeech(content: string) {
    speechBufferRef.current += content
    const chunks = speechBufferRef.current.split(/(?<=[.!?])\s+|\n+/)
    speechBufferRef.current = chunks.pop() ?? ''
    for (const chunk of chunks) {
      if (chunk.trim()) {
        speechQueueRef.current.push(chunk.trim())
      }
    }
    void processSpeechQueue()
  }

  function flushSpeechBuffer() {
    if (speechBufferRef.current.trim()) {
      speechQueueRef.current.push(speechBufferRef.current.trim())
      speechBufferRef.current = ''
      void processSpeechQueue()
    }
  }

  async function processSpeechQueue() {
    if (speechProcessingRef.current || voiceMuted || !voiceEnabled) {
      return
    }
    speechProcessingRef.current = true
    setIsSpeaking(true)
    try {
      while (speechQueueRef.current.length > 0 && voiceEnabled && !voiceMuted) {
        const text = speechQueueRef.current.shift()
        if (!text) {
          continue
        }
        const audioBlob = await synthesizeSpeech(text)
        const audioUrl = URL.createObjectURL(audioBlob)
        const audio = new Audio(audioUrl)
        audio.volume = voiceMuted ? 0 : 1
        audioRef.current = audio
        await new Promise<void>((resolve, reject) => {
          audio.onended = () => resolve()
          audio.onerror = () => reject(new Error('JARVIS audio playback failed.'))
          void audio.play().catch(reject)
        })
        URL.revokeObjectURL(audioUrl)
      }
    } catch (requestError) {
      setError(getErrorMessage(requestError))
    } finally {
      audioRef.current = null
      speechProcessingRef.current = false
      setIsSpeaking(false)
    }
  }

  function stopSpeaking() {
    speechQueueRef.current = []
    speechBufferRef.current = ''
    audioRef.current?.pause()
    audioRef.current = null
    setIsSpeaking(false)
  }

  async function toggleRecording() {
    if (isRecording) {
      mediaRecorderRef.current?.stop()
      return
    }
    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === 'undefined') {
      setError('This browser does not support local microphone recording.')
      return
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      const recorder = new MediaRecorder(stream)
      audioChunksRef.current = []
      recorder.ondataavailable = (event) => {
        if (event.data.size > 0) {
          audioChunksRef.current.push(event.data)
        }
      }
      recorder.onstop = async () => {
        stream.getTracks().forEach((track) => track.stop())
        setIsRecording(false)
        try {
          const transcript = await transcribeAudio(
            new Blob(audioChunksRef.current, { type: recorder.mimeType || 'audio/webm' }),
          )
          setDraft(transcript.text)
          await sendMessage(transcript.text)
        } catch (requestError) {
          setError(getErrorMessage(requestError))
        }
      }
      recorder.start()
      mediaRecorderRef.current = recorder
      setIsRecording(true)
      setError(null)
    } catch {
      setError('Microphone permission was denied or no microphone is available.')
    }
  }

  function handleDraftKeyDown(event: React.KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault()
      event.currentTarget.form?.requestSubmit()
    }
  }

  function clearConversation() {
    if (isSending) {
      return
    }
    setSelectedConversationId(null)
    setMessages([])
    localStorage.removeItem('jarvis.activeConversationId')
    navigate('/chat')
    setError(null)
    setDraft('')
    textareaRef.current?.focus()
  }

  function stopGeneration() {
    abortControllerRef.current?.abort()
  }

  async function selectConversation(conversationId: string) {
    if (isSending || conversationId === selectedConversationId) {
      return
    }
    setIsLoading(true)
    setError(null)
    try {
      const storedMessages = await fetchConversationMessages(conversationId)
      setSelectedConversationId(conversationId)
      setMessages(storedMessages.map(toChatMessage))
      localStorage.setItem('jarvis.activeConversationId', conversationId)
      navigate(`/chat/${conversationId}`)
    } catch (requestError) {
      setError(getErrorMessage(requestError))
    } finally {
      setIsLoading(false)
    }
  }

  async function handleDeleteConversation(conversationId: string) {
    if (isSending) {
      return
    }
    try {
      await deleteConversation(conversationId)
      const remaining = conversations.filter(({ id }) => id !== conversationId)
      setConversations(remaining)
      if (conversationId === selectedConversationId) {
        setSelectedConversationId(null)
        setMessages([])
        localStorage.removeItem('jarvis.activeConversationId')
        navigate('/chat', { replace: true })
      }
    } catch (requestError) {
      setError(getErrorMessage(requestError))
    }
  }

  return (
    <div className="page chat-page">
      <section className="chat-header">
        <div>
          <div className="eyebrow"><span className="eyebrow-line" /> Local intelligence</div>
          <h1>JARVIS Chat</h1>
          <p>Ask questions, think through problems, and work with your local AI assistant.</p>
        </div>
        <button className="secondary-button" type="button" disabled={isSending} onClick={clearConversation}>
          <Trash2 size={15} /> New chat
        </button>
      </section>

      <section className="chat-layout">
        <ConversationSidebar
          conversations={conversations}
          selectedConversationId={selectedConversationId}
          isLoading={isLoading}
          isSending={isSending}
          onNewChat={clearConversation}
          onSelect={selectConversation}
          onDelete={handleDeleteConversation}
        />
        <div className="chat-shell panel">
        <div className="chat-toolbar">
          <div className="chat-identity">
            <span className="chat-avatar"><Sparkles size={16} /></span>
            <span>
              <strong>JARVIS</strong>
              <small>Ollama · qwen2.5:3b</small>
            </span>
          </div>
          <span className="chat-mode"><span className="mini-dot online" /> Local session</span>
        </div>

        <div className="message-list" aria-live="polite">
          {isLoading ? (
            <div className="chat-loading">Loading conversations...</div>
          ) : messages.length === 0 ? (
            <ChatWelcome onSuggestion={(suggestion) => setDraft(suggestion)} />
          ) : (
            messages.map((message, index) => (
              <ChatBubble key={`${message.role}-${index}`} message={message} />
            ))
          )}
          {isSending && <TypingIndicator />}
          {error && (
            <div className="chat-error" role="alert">
              <AlertCircle size={17} />
              <span>{error}</span>
            </div>
          )}
          <div ref={messagesEndRef} />
        </div>

        <div className="voice-controls" aria-label="Voice controls">
          <button
            className={`voice-button ${isRecording ? 'active' : ''}`}
            type="button"
            onClick={() => void toggleRecording()}
            disabled={isSending}
            aria-label={isRecording ? 'Stop recording' : 'Start recording'}
          >
            {isRecording ? <MicOff size={15} /> : <Mic size={15} />}
            {isRecording ? 'Stop recording' : 'Speak'}
          </button>
          <button
            className={`voice-button ${voiceEnabled ? 'active' : ''}`}
            type="button"
            onClick={() => {
              setVoiceEnabled((enabled) => !enabled)
              if (voiceEnabled) stopSpeaking()
            }}
            aria-pressed={voiceEnabled}
          >
            {voiceEnabled ? <Volume2 size={15} /> : <VolumeX size={15} />}
            Voice {voiceEnabled ? 'on' : 'off'}
          </button>
          {voiceEnabled && (
            <button
              className="voice-button"
              type="button"
              onClick={() => {
                setVoiceMuted((muted) => !muted)
                if (!voiceMuted) stopSpeaking()
              }}
              aria-pressed={voiceMuted}
            >
              {voiceMuted ? <VolumeX size={15} /> : <Volume2 size={15} />}
              {voiceMuted ? 'Unmute' : 'Mute'}
            </button>
          )}
          {isSpeaking && (
            <button className="voice-button" type="button" onClick={stopSpeaking}>
              Stop speaking
            </button>
          )}
        </div>
        <form className="chat-composer" onSubmit={handleSubmit}>
          <textarea
            ref={textareaRef}
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            onKeyDown={handleDraftKeyDown}
            placeholder="Message JARVIS..."
            aria-label="Message JARVIS"
            rows={1}
            disabled={isSending}
          />
          <div className="composer-footer">
            <span>Enter to send · Shift + Enter for a new line</span>
            <button
              className={`send-button ${isSending ? 'stop-button' : ''}`}
              type={isSending ? 'button' : 'submit'}
              disabled={!isSending && !draft.trim()}
              onClick={isSending ? stopGeneration : undefined}
              aria-label={isSending ? 'Stop generation' : 'Send message'}
            >
              {isSending ? <Square size={16} /> : <Send size={17} />}
            </button>
          </div>
        </form>
        </div>
      </section>
    </div>
  )
}

function ConversationSidebar({
  conversations,
  selectedConversationId,
  isLoading,
  isSending,
  onNewChat,
  onSelect,
  onDelete,
}: {
  conversations: Conversation[]
  selectedConversationId: string | null
  isLoading: boolean
  isSending: boolean
  onNewChat: () => void
  onSelect: (id: string) => void
  onDelete: (id: string) => void
}) {
  return (
    <aside className="conversation-sidebar">
      <div className="conversation-sidebar-header">
        <strong>Conversations</strong>
        <button className="new-chat-icon" type="button" onClick={onNewChat} disabled={isSending} aria-label="New chat">
          <MessageSquareText size={15} />
        </button>
      </div>
      {isLoading ? (
        <span className="conversation-empty">Loading...</span>
      ) : conversations.length === 0 ? (
        <span className="conversation-empty">No saved conversations yet.</span>
      ) : (
        <div className="conversation-list">
          {conversations.map((conversation) => (
            <div className={`conversation-item ${conversation.id === selectedConversationId ? 'selected' : ''}`} key={conversation.id}>
              <button type="button" onClick={() => onSelect(conversation.id)} disabled={isSending}>
                <strong>{conversation.title}</strong>
                <small>{formatConversationDate(conversation.updated_at)}</small>
              </button>
              <button type="button" className="delete-conversation" onClick={() => onDelete(conversation.id)} disabled={isSending} aria-label={`Delete ${conversation.title}`}>
                <Trash2 size={14} />
              </button>
            </div>
          ))}
        </div>
      )}
    </aside>
  )
}

function toChatMessage(message: { role: ChatMessage['role']; content: string; created_at: string }): ChatMessage {
  return { role: message.role, content: message.content, timestamp: message.created_at }
}

function createConversationTitle(content: string) {
  const normalized = content.replace(/\s+/g, ' ').trim()
  return normalized.length > 48 ? `${normalized.slice(0, 48).trim()}...` : normalized
}

function formatConversationDate(timestamp: string) {
  return new Intl.DateTimeFormat(undefined, { month: 'short', day: 'numeric' }).format(new Date(timestamp))
}

function getErrorMessage(error: unknown) {
  return error instanceof Error ? error.message : 'JARVIS could not complete the request.'
}

function ChatWelcome({ onSuggestion }: { onSuggestion: (value: string) => void }) {
  const suggestions = [
    'Help me plan my priorities for today.',
    'Explain how you can help me with this project.',
    'Create a checklist for debugging a FastAPI service.',
  ]

  return (
    <div className="chat-welcome">
      <div className="welcome-orb"><Sparkles size={25} /></div>
      <h2>How can I help?</h2>
      <p>Your conversation stays in this browser session. JARVIS will be explicit about what it can and cannot do.</p>
      <div className="suggestion-grid">
        {suggestions.map((suggestion) => (
          <button key={suggestion} type="button" onClick={() => onSuggestion(suggestion)}>
            {suggestion}
            <ArrowUpRight size={14} />
          </button>
        ))}
      </div>
    </div>
  )
}

function ChatBubble({ message }: { message: ChatMessage }) {
  const isUser = message.role === 'user'

  return (
    <div className={`message-row ${isUser ? 'user-message' : 'assistant-message'}`}>
      <div className="message-avatar">
        {isUser ? <UserRound size={15} /> : <Bot size={16} />}
      </div>
      <div className="message-content">
        <div className="message-meta">
          <strong>{isUser ? 'You' : 'JARVIS'}</strong>
          <time>{formatMessageTime(message.timestamp)}</time>
        </div>
        <div className="message-bubble">{message.content}</div>
      </div>
    </div>
  )
}

function TypingIndicator() {
  return (
    <div className="message-row assistant-message">
      <div className="message-avatar"><Bot size={16} /></div>
      <div className="message-content">
        <div className="message-meta"><strong>JARVIS</strong><span>Thinking...</span></div>
        <div className="typing-bubble"><span /><span /><span /></div>
      </div>
    </div>
  )
}

function formatMessageTime(timestamp?: string) {
  return new Intl.DateTimeFormat(undefined, {
    hour: 'numeric',
    minute: '2-digit',
  }).format(timestamp ? new Date(timestamp) : new Date())
}

function Sidebar({
  open,
  mobileOpen,
  onCloseMobile,
}: {
  open: boolean
  mobileOpen: boolean
  onCloseMobile: () => void
}) {
  return (
    <aside className={`sidebar ${mobileOpen ? 'mobile-open' : ''}`}>
      <div className="brand">
        <div className="brand-mark">
          <Sparkles size={18} />
        </div>
        {open && (
          <div>
            <strong>JARVIS</strong>
            <span>Personal operating system</span>
          </div>
        )}
        <button className="icon-button mobile-close" type="button" aria-label="Close navigation" onClick={onCloseMobile}>
          <X size={18} />
        </button>
      </div>

      <div className="sidebar-section-label">{open ? 'Workspace' : '•'}</div>
      <nav className="navigation" aria-label="Primary navigation">
        {navigation.map(({ label, path, icon: Icon }) => (
          <NavLink
            className={({ isActive }) => `nav-item ${isActive ? 'active' : ''}`}
            end={path === '/'}
            key={path}
            to={path}
            title={!open ? label : undefined}
            onClick={onCloseMobile}
          >
            <Icon size={18} />
            {open && <span>{label}</span>}
          </NavLink>
        ))}
      </nav>

      <div className="sidebar-footer">
        <NavLink className="nav-item" to="/settings" onClick={onCloseMobile}>
          <Settings size={18} />
          {open && <span>Settings</span>}
        </NavLink>
        {open && (
          <div className="local-badge">
            <ShieldCheck size={16} />
            <span>
              <strong>Local-first</strong>
              <small>Your data stays yours</small>
            </span>
          </div>
        )}
      </div>
    </aside>
  )
}

function BreadcrumbTitle() {
  const location = useLocation()
  const item = navigation.find((entry) => entry.path === location.pathname)
  return <strong>{item?.label ?? (location.pathname === '/settings' ? 'Settings' : 'Workspace')}</strong>
}

function Overview({
  health,
  healthError,
  onNavigate,
}: {
  health: HealthResponse | null
  healthError: boolean
  onNavigate: () => void
}) {
  const navigate = useNavigate()
  const backendOnline = Boolean(health && !healthError)

  return (
    <div className="page">
      <section className="hero-panel">
        <div className="hero-copy">
          <div className="eyebrow"><span className="eyebrow-line" /> Command center</div>
          <h1>Good evening, Chaitanya.</h1>
          <p>JARVIS is ready to help you think, build, and move with clarity.</p>
          <button className="primary-button" type="button" onClick={() => navigate('/chat')}>
            <MessageSquareText size={17} />
            Start a conversation
            <ArrowUpRight size={16} />
          </button>
        </div>
        <div className="orb-wrap" aria-hidden="true">
          <div className="orb-ring ring-one" />
          <div className="orb-ring ring-two" />
          <div className="orb-core"><Sparkles size={28} /></div>
        </div>
      </section>

      <section className="section-heading">
        <div>
          <div className="eyebrow"><span className="eyebrow-line" /> System pulse</div>
          <h2>Everything is in view</h2>
        </div>
        <span className="updated-label"><Gauge size={14} /> Live connection checks</span>
      </section>

      <section className="status-grid">
        <StatusCard
          label="Backend"
          value={backendOnline ? 'Connected' : healthError ? 'Unavailable' : 'Checking'}
          detail={backendOnline ? 'FastAPI is responding' : '127.0.0.1:8081'}
          icon={Activity}
          state={backendOnline ? 'online' : healthError ? 'error' : 'checking'}
        />
        <StatusCard
          label="AI engine"
          value={health?.ai_engine ?? 'Ollama'}
          detail={health?.model ?? 'qwen2.5:3b'}
          icon={Bot}
          state={backendOnline ? 'online' : 'checking'}
        />
        <StatusCard
          label="Agent status"
          value="Ready"
          detail="Awaiting your direction"
          icon={Sparkles}
          state="online"
        />
        <StatusCard
          label="Active tasks"
          value="0"
          detail="No tasks in progress"
          icon={CheckCircle2}
          state="neutral"
        />
      </section>

      <section className="dashboard-grid">
        <div className="panel activity-panel">
          <PanelHeading title="Recent activity" action="View history" />
          <div className="empty-state">
            <div className="empty-icon"><Activity size={20} /></div>
            <strong>Your workspace is clear</strong>
            <p>Conversations, plans, and tool runs will appear here as you use JARVIS.</p>
          </div>
        </div>
        <div className="panel quick-panel">
          <PanelHeading title="Quick actions" />
          <div className="quick-actions">
            <QuickAction icon={MessageSquareText} label="Ask JARVIS" detail="Start a chat" onClick={() => navigate('/chat')} />
            <QuickAction icon={BriefcaseBusiness} label="Review career" detail="Open career tools" onClick={() => navigate('/career')} />
            <QuickAction icon={Code2} label="Developer mode" detail="Open coding workspace" onClick={() => navigate('/developer')} />
          </div>
        </div>
      </section>

      <section className="section-heading capabilities-heading">
        <div>
          <div className="eyebrow"><span className="eyebrow-line" /> Explore capabilities</div>
          <h2>Built around your work</h2>
        </div>
        <button className="text-button" type="button" onClick={() => { onNavigate(); navigate('/chat') }}>
          Open JARVIS Chat <ArrowUpRight size={15} />
        </button>
      </section>

      <section className="capability-grid">
        {capabilityCards.map(({ title, description, path, icon: Icon, accent }) => (
          <button className={`capability-card ${accent}`} key={path} type="button" onClick={() => navigate(path)}>
            <div className="capability-icon"><Icon size={19} /></div>
            <div>
              <strong>{title}</strong>
              <p>{description}</p>
            </div>
            <ChevronRight className="capability-arrow" size={17} />
          </button>
        ))}
      </section>
    </div>
  )
}

function StatusCard({
  label,
  value,
  detail,
  icon: Icon,
  state,
}: {
  label: string
  value: string
  detail: string
  icon: typeof Activity
  state: 'online' | 'error' | 'checking' | 'neutral'
}) {
  return (
    <div className="status-card">
      <div className="status-card-top">
        <span className="status-label">{label}</span>
        <Icon size={17} />
      </div>
      <strong>{value}</strong>
      <span className="status-detail"><span className={`mini-dot ${state}`} /> {detail}</span>
    </div>
  )
}

function PanelHeading({ title, action }: { title: string; action?: string }) {
  return (
    <div className="panel-heading">
      <h3>{title}</h3>
      {action && <button className="text-button" type="button">{action} <ArrowUpRight size={14} /></button>}
    </div>
  )
}

function QuickAction({
  icon: Icon,
  label,
  detail,
  onClick,
}: {
  icon: typeof Activity
  label: string
  detail: string
  onClick: () => void
}) {
  return (
    <button className="quick-action" type="button" onClick={onClick}>
      <span className="quick-icon"><Icon size={17} /></span>
      <span><strong>{label}</strong><small>{detail}</small></span>
      <ChevronRight size={16} />
    </button>
  )
}

function ModulePage() {
  const location = useLocation()
  const item = [...navigation, { label: 'Settings', path: '/settings', icon: Settings }].find(
    (entry) => entry.path === location.pathname,
  )
  const Icon = item?.icon ?? CircleHelp

  return (
    <div className="page module-page">
      <div className="eyebrow"><span className="eyebrow-line" /> Module workspace</div>
      <div className="module-title">
        <div className="module-icon"><Icon size={24} /></div>
        <div>
          <h1>{item?.label ?? 'Workspace'}</h1>
          <p>This workspace is ready for the next implementation milestone.</p>
        </div>
      </div>
      <div className="panel module-empty">
        <Sparkles size={22} />
        <h2>Coming into focus</h2>
        <p>JARVIS will grow this module incrementally with local-first tools, visible actions, and approval gates.</p>
      </div>
    </div>
  )
}

export default App
