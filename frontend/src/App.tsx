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
  Mail,
  Menu,
  Mic,
  MicOff,
  MessageSquareText,
  Network,
  PanelLeftClose,
  PanelLeftOpen,
  Save,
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
  connectOutlook,
  disconnectOutlook,
  deleteMemory,
  fetchConversationMessages,
  fetchConversations,
  fetchDesktopApps,
  fetchHealth,
  fetchMemories,
  fetchOutlookMessage,
  fetchOutlookMessages,
  fetchOutlookStatus,
  logVoiceTiming,
  launchDesktopApp,
  synthesizeSpeech,
  streamChat,
  transcribeAudio,
  saveMemory,
  updateMemory,
  warmTranscription,
  warmVoice,
  type ChatMessage,
  type Conversation,
  type DesktopApp,
  type HealthResponse,
  type MemoryCategory,
  type MemoryRecord,
  type OutlookMessage,
  type OutlookStatus,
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
  { label: 'Outlook Inbox', path: '/inbox', icon: Mail },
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

type QueuedSpeech = {
  text: string
  completedAt: number
  isFirstSentence: boolean
}

type ReadySpeech = {
  buffer: AudioBuffer
  readyAt: number
}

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
            <Route
              path="/memory"
              element={<MemoryPage />}
            />
            <Route
              path="/desktop"
              element={<DesktopPage />}
            />
            <Route
              path="/inbox"
              element={<OutlookInboxPage />}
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
  const [isTranscribing, setIsTranscribing] = useState(false)
  const [isVoiceInitializing, setIsVoiceInitializing] = useState(false)
  const [isSpeaking, setIsSpeaking] = useState(false)
  const [isPreparingSpeech, setIsPreparingSpeech] = useState(false)
  const abortControllerRef = useRef<AbortController | null>(null)
  const mediaRecorderRef = useRef<MediaRecorder | null>(null)
  const audioChunksRef = useRef<Blob[]>([])
  const recordingStoppedAtRef = useRef(0)
  const speechQueueRef = useRef<QueuedSpeech[]>([])
  const readySpeechQueueRef = useRef<ReadySpeech[]>([])
  const speechBufferRef = useRef('')
  const speechProcessingRef = useRef(false)
  const playbackProcessingRef = useRef(false)
  const speechGenerationRef = useRef(0)
  const voiceAbortControllerRef = useRef<AbortController | null>(null)
  const audioContextRef = useRef<AudioContext | null>(null)
  const gainNodeRef = useRef<GainNode | null>(null)
  const currentSourceRef = useRef<AudioBufferSourceNode | null>(null)
  const voiceEnabledRef = useRef(false)
  const voiceMutedRef = useRef(false)
  const firstSentenceQueuedRef = useRef(false)
  const messagesEndRef = useRef<HTMLDivElement>(null)
  const textareaRef = useRef<HTMLTextAreaElement>(null)
  const voiceStatus = isRecording
    ? 'Listening...'
    : isTranscribing
      ? 'Transcribing...'
      : isVoiceInitializing
        ? 'Initializing voice...'
      : isSpeaking
        ? 'Speaking...'
        : isPreparingSpeech
          ? 'Preparing speech...'
          : isSending
            ? 'Thinking...'
            : voiceEnabled
              ? voiceMuted
                ? 'Voice muted'
                : 'Voice ready'
              : 'Voice disabled'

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

  useEffect(() => () => {
    speechGenerationRef.current += 1
    voiceAbortControllerRef.current?.abort()
    currentSourceRef.current?.stop()
    void audioContextRef.current?.close()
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
      let firstTokenAt: number | null = null
      firstSentenceQueuedRef.current = false
      const chatStartedAt = performance.now()
      await streamChat(
        conversationId,
        content,
        nextMessages,
        controller.signal,
        (event) => {
          if (event.type === 'token') {
            if (firstTokenAt === null) {
              firstTokenAt = performance.now()
              logVoiceTiming('chat request started -> first response token', firstTokenAt - chatStartedAt)
            }
            assistantMessage.content += event.content
            setMessages([...nextMessages, { ...assistantMessage }])
            if (voiceEnabledRef.current && !voiceMutedRef.current) {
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

  function getAudioContext() {
    if (!audioContextRef.current) {
      const context = new AudioContext()
      const gain = context.createGain()
      gain.gain.value = voiceMutedRef.current ? 0 : 1
      gain.connect(context.destination)
      audioContextRef.current = context
      gainNodeRef.current = gain
    }
    return audioContextRef.current
  }

  function enqueueSpeech(content: string) {
    speechBufferRef.current += content
    const chunks = speechBufferRef.current.split(/(?<=[.!?])\s+|\n+/)
    speechBufferRef.current = chunks.pop() ?? ''
    for (const chunk of chunks) {
      if (chunk.trim()) {
        speechQueueRef.current.push({
          text: chunk.trim(),
          completedAt: performance.now(),
          isFirstSentence: !firstSentenceQueuedRef.current,
        })
        firstSentenceQueuedRef.current = true
      }
    }
    void processSpeechQueue()
  }

  function flushSpeechBuffer() {
    if (speechBufferRef.current.trim()) {
      speechQueueRef.current.push({
        text: speechBufferRef.current.trim(),
        completedAt: performance.now(),
        isFirstSentence: !firstSentenceQueuedRef.current,
      })
      firstSentenceQueuedRef.current = true
      speechBufferRef.current = ''
      void processSpeechQueue()
    }
  }

  async function processSpeechQueue() {
    if (speechProcessingRef.current || voiceMutedRef.current || !voiceEnabledRef.current) {
      return
    }
    speechProcessingRef.current = true
    const generation = speechGenerationRef.current
    setIsPreparingSpeech(true)
    try {
      while (
        generation === speechGenerationRef.current &&
        speechQueueRef.current.length > 0 &&
        voiceEnabledRef.current &&
        !voiceMutedRef.current
      ) {
        const speech = speechQueueRef.current.shift()
        if (!speech) continue

        const requestStartedAt = performance.now()
        if (speech.isFirstSentence) {
          logVoiceTiming(
            'first complete sentence -> TTS request started',
            requestStartedAt - speech.completedAt,
          )
        }
        const controller = new AbortController()
        voiceAbortControllerRef.current = controller
        try {
          const audioBlob = await synthesizeSpeech(speech.text, controller.signal)
          if (generation !== speechGenerationRef.current) return
          const audioContext = getAudioContext()
          const audioBuffer = await audioContext.decodeAudioData(await audioBlob.arrayBuffer())
          if (generation !== speechGenerationRef.current) return
          readySpeechQueueRef.current.push({ buffer: audioBuffer, readyAt: performance.now() })
          void playNextSpeech()
        } catch (requestError) {
          if (generation !== speechGenerationRef.current) return
          if (!(requestError instanceof DOMException && requestError.name === 'AbortError')) {
            setError(`Voice playback failed: ${getErrorMessage(requestError)} Text response is still available.`)
          }
        } finally {
          if (voiceAbortControllerRef.current === controller) {
            voiceAbortControllerRef.current = null
          }
        }
      }
    } finally {
      speechProcessingRef.current = false
      if (generation === speechGenerationRef.current) {
        setIsPreparingSpeech(false)
      }
      if (
        speechQueueRef.current.length > 0 &&
        voiceEnabledRef.current &&
        !voiceMutedRef.current
      ) {
        void processSpeechQueue()
      }
    }
  }

  async function playNextSpeech() {
    if (
      playbackProcessingRef.current ||
      voiceMutedRef.current ||
      !voiceEnabledRef.current ||
      readySpeechQueueRef.current.length === 0
    ) {
      return
    }
    playbackProcessingRef.current = true
    const generation = speechGenerationRef.current
    const speech = readySpeechQueueRef.current.shift()
    const audioContext = audioContextRef.current
    const gainNode = gainNodeRef.current
    if (!speech || !audioContext || !gainNode) {
      playbackProcessingRef.current = false
      return
    }

    try {
      if (audioContext.state !== 'running') {
        await audioContext.resume()
      }
      if (generation !== speechGenerationRef.current) {
        return
      }
      if (voiceMutedRef.current || !voiceEnabledRef.current) {
        readySpeechQueueRef.current.unshift(speech)
        playbackProcessingRef.current = false
        return
      }
      const source = audioContext.createBufferSource()
      source.buffer = speech.buffer
      source.connect(gainNode)
      source.onended = () => {
        source.disconnect()
        if (currentSourceRef.current === source) {
          currentSourceRef.current = null
          setIsSpeaking(false)
          playbackProcessingRef.current = false
          void playNextSpeech()
        }
      }
      currentSourceRef.current = source
      source.start()
      setIsSpeaking(true)
      logVoiceTiming('audio ready -> playback started', performance.now() - speech.readyAt)
    } catch (requestError) {
      playbackProcessingRef.current = false
      setIsSpeaking(false)
      setError(`Audio playback could not start: ${getErrorMessage(requestError)}`)
      void playNextSpeech()
    }
  }

  function stopSpeaking() {
    speechGenerationRef.current += 1
    voiceAbortControllerRef.current?.abort()
    voiceAbortControllerRef.current = null
    speechQueueRef.current = []
    readySpeechQueueRef.current = []
    speechBufferRef.current = ''
    try {
      currentSourceRef.current?.stop()
      currentSourceRef.current?.disconnect()
    } catch {
      // The source may have ended between the stop click and this call.
    }
    currentSourceRef.current = null
    playbackProcessingRef.current = false
    setIsSpeaking(false)
    setIsPreparingSpeech(false)
  }

  async function toggleVoice() {
    if (voiceEnabledRef.current) {
      voiceEnabledRef.current = false
      setVoiceEnabled(false)
      stopSpeaking()
      return
    }

    voiceEnabledRef.current = true
    setVoiceEnabled(true)
    setIsVoiceInitializing(true)
    try {
      await getAudioContext().resume()
      await warmVoice()
    } catch (requestError) {
      setError(`Voice initialization failed: ${getErrorMessage(requestError)}`)
    } finally {
      setIsVoiceInitializing(false)
    }
  }

  function toggleMute() {
    const muted = !voiceMutedRef.current
    voiceMutedRef.current = muted
    setVoiceMuted(muted)
    if (gainNodeRef.current && audioContextRef.current) {
      gainNodeRef.current.gain.setTargetAtTime(
        muted ? 0 : 1,
        audioContextRef.current.currentTime,
        0.015,
      )
    }
    if (!muted) {
      void playNextSpeech()
      void processSpeechQueue()
    }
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
      void warmTranscription().catch((requestError) => {
        setError(`Transcription initialization failed: ${getErrorMessage(requestError)}`)
      })
      const recorder = new MediaRecorder(stream)
      audioChunksRef.current = []
      recorder.ondataavailable = (event) => {
        if (event.data.size > 0) {
          audioChunksRef.current.push(event.data)
        }
      }
      recorder.onstop = async () => {
        const recordingStoppedAt = performance.now()
        recordingStoppedAtRef.current = recordingStoppedAt
        stream.getTracks().forEach((track) => track.stop())
        setIsRecording(false)
        setIsTranscribing(true)
        const transcriptionStartedAt = performance.now()
        logVoiceTiming(
          'recording stopped -> transcription started',
          transcriptionStartedAt - recordingStoppedAtRef.current,
        )
        try {
          const transcript = await transcribeAudio(
            new Blob(audioChunksRef.current, { type: recorder.mimeType || 'audio/webm' }),
          )
          logVoiceTiming(
            'transcription started -> transcript received',
            performance.now() - transcriptionStartedAt,
          )
          setIsTranscribing(false)
          setDraft(transcript.text)
          await sendMessage(transcript.text)
        } catch (requestError) {
          setIsTranscribing(false)
          setError(getErrorMessage(requestError))
        }
      }
      recorder.start()
      mediaRecorderRef.current = recorder
      setIsRecording(true)
      setError(null)
    } catch (requestError) {
      const name = requestError instanceof DOMException ? requestError.name : ''
      setError(
        name === 'NotAllowedError'
          ? 'Microphone permission was denied. Allow microphone access and try again.'
          : name === 'NotFoundError'
            ? 'No microphone is available. Connect a microphone and try again.'
            : `Microphone could not start: ${getErrorMessage(requestError)}`,
      )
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
            disabled={isSending || isTranscribing}
            aria-label={isRecording ? 'Stop recording' : 'Start recording'}
          >
            {isRecording ? <MicOff size={15} /> : <Mic size={15} />}
            {isRecording ? 'Stop recording' : 'Speak'}
          </button>
          <button
            className={`voice-button ${voiceEnabled ? 'active' : ''}`}
            type="button"
            onClick={() => void toggleVoice()}
            aria-pressed={voiceEnabled}
          >
            {voiceEnabled ? <Volume2 size={15} /> : <VolumeX size={15} />}
            Voice {voiceEnabled ? 'on' : 'off'}
          </button>
          {voiceEnabled && (
            <button
              className="voice-button"
              type="button"
              onClick={toggleMute}
              aria-pressed={voiceMuted}
            >
              {voiceMuted ? <VolumeX size={15} /> : <Volume2 size={15} />}
              {voiceMuted ? 'Unmute' : 'Mute'}
            </button>
          )}
          {(isSpeaking || isPreparingSpeech) && (
            <button className="voice-button" type="button" onClick={stopSpeaking}>
              Stop speaking
            </button>
          )}
          <span className="voice-status" role="status" aria-live="polite">{voiceStatus}</span>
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

const memoryCategories: MemoryCategory[] = ['fact', 'preference', 'goal', 'project', 'note']

function OutlookInboxPage() {
  const [status, setStatus] = useState<OutlookStatus | null>(null)
  const [messages, setMessages] = useState<OutlookMessage[]>([])
  const [selectedMessage, setSelectedMessage] = useState<OutlookMessage | null>(null)
  const [search, setSearch] = useState('')
  const [isLoading, setIsLoading] = useState(true)
  const [isConnecting, setIsConnecting] = useState(false)
  const [isDisconnecting, setIsDisconnecting] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const selectedMessageIdRef = useRef<string | null>(null)

  useEffect(() => {
    let active = true
    fetchOutlookStatus()
      .then((result) => {
        if (active) {
          setStatus(result)
          setIsLoading(result.connected)
        }
      })
      .catch((requestError) => {
        if (active) {
          setError(getErrorMessage(requestError))
          setIsLoading(false)
        }
      })
    return () => {
      active = false
    }
  }, [])

  useEffect(() => {
    if (!status?.connected) {
      return
    }
    let active = true
    fetchOutlookMessages(search)
      .then((items) => {
        if (active) {
          setMessages(items)
          setSelectedMessage(null)
          setError(null)
        }
      })
      .catch((requestError) => {
        if (active) setError(getErrorMessage(requestError))
      })
      .finally(() => {
        if (active) setIsLoading(false)
      })
    return () => {
      active = false
    }
  }, [search, status?.connected])

  async function connectAccount() {
    setIsConnecting(true)
    setError(null)
    try {
      const result = await connectOutlook()
      setStatus(result)
      setIsLoading(true)
    } catch (requestError) {
      setError(getErrorMessage(requestError))
    } finally {
      setIsConnecting(false)
    }
  }

  async function openMessage(message: OutlookMessage) {
    selectedMessageIdRef.current = message.id
    setSelectedMessage(message)
    if (message.body !== undefined) return
    setError(null)
    try {
      const details = await fetchOutlookMessage(message.id)
      if (selectedMessageIdRef.current === message.id) {
        setSelectedMessage(details)
      }
    } catch (requestError) {
      setError(getErrorMessage(requestError))
    }
  }

  async function disconnectAccount() {
    if (!window.confirm('Disconnect JARVIS from the Outlook profile? This will not sign out of or close Outlook.')) {
      return
    }
    setIsDisconnecting(true)
    setError(null)
    try {
      await disconnectOutlook()
      setStatus({
        configured: true,
        connected: false,
        status: 'disconnected',
        account: null,
        error: null,
      })
      setMessages([])
      setSelectedMessage(null)
      selectedMessageIdRef.current = null
    } catch (requestError) {
      setError(getErrorMessage(requestError))
    } finally {
      setIsDisconnecting(false)
    }
  }

  return (
    <div className="page outlook-page">
      <div className="eyebrow"><span className="eyebrow-line" /> Local classic Outlook profile</div>
      <div className="module-title outlook-title">
        <div className="module-icon"><Mail size={24} /></div>
        <div>
          <h1>Outlook Inbox</h1>
          <p>Read your inbox through the classic Outlook profile already configured on this computer.</p>
        </div>
      </div>
      <div className="outlook-privacy panel">
        <ShieldCheck size={18} />
        <span>
          JARVIS reads the default Inbox through Outlook’s local interface. It does not send,
          change, or delete mail, and message content is not sent to Ollama unless you include it
          in a chat.
        </span>
      </div>
      {error && <div className="chat-error" role="alert"><AlertCircle size={16} />{error}</div>}
      {isLoading && !status ? (
        <div className="panel outlook-connect-card">Checking Outlook connection...</div>
      ) : !status?.configured ? (
        <div className="panel outlook-connect-card">
          <h2>Classic Outlook is not available</h2>
          <p>
            JARVIS needs classic Outlook for Windows and the backend dependencies installed.
            Open classic Outlook once and confirm your mailbox is available, then restart JARVIS.
          </p>
        </div>
      ) : !status.connected ? (
        <div className="panel outlook-connect-card">
          <h2>Use your classic Outlook profile</h2>
          <p>
            JARVIS will access the default Outlook Inbox on this computer. Outlook remains
            responsible for your account sign-in and security prompts.
          </p>
          <button className="primary-button" type="button" onClick={() => void connectAccount()} disabled={isConnecting}>
            {isConnecting ? 'Opening Outlook profile...' : 'Use Outlook profile'}
            <ArrowUpRight size={14} />
          </button>
        </div>
      ) : (
        <div className="outlook-connected">
          <div className="outlook-account-bar panel">
            <span><span className="mini-dot online" /> Connected to classic Outlook</span>
            <button className="secondary-button" type="button" onClick={() => void disconnectAccount()} disabled={isDisconnecting}>
              {isDisconnecting ? 'Disconnecting...' : 'Disconnect'}
            </button>
          </div>
          <div className="outlook-mail-layout">
            <section className="panel outlook-message-list" aria-label="Inbox messages">
              <div className="outlook-list-heading">
                <h2>Inbox</h2>
                <input
                  type="search"
                  value={search}
                  onChange={(event) => {
                    setIsLoading(true)
                    setSearch(event.target.value)
                  }}
                  placeholder="Search loaded messages"
                  aria-label="Search inbox"
                />
              </div>
              {isLoading ? (
                <div className="outlook-empty">Loading inbox...</div>
              ) : messages.length === 0 ? (
                <div className="outlook-empty">No inbox messages match this search.</div>
              ) : (
                <div className="outlook-message-items">
                  {messages.map((message) => (
                    <button
                      className={`outlook-message-item ${!message.is_read ? 'unread' : ''} ${selectedMessage?.id === message.id ? 'selected' : ''}`}
                      key={message.id}
                      type="button"
                      onClick={() => void openMessage(message)}
                    >
                      <span className="outlook-message-meta">
                        <strong>{message.sender}</strong>
                        <time>{formatEmailDate(message.received_at)}</time>
                      </span>
                      <strong className="outlook-subject">{message.subject}</strong>
                      <span className="outlook-preview">{message.preview}</span>
                    </button>
                  ))}
                </div>
              )}
            </section>
            <section className="panel outlook-message-reader" aria-label="Selected message">
              {!selectedMessage ? (
                <div className="outlook-empty">Select an email to read it here.</div>
              ) : (
                <>
                  <div className="outlook-reader-heading">
                    <h2>{selectedMessage.subject}</h2>
                    <span>{selectedMessage.sender} {selectedMessage.sender_address && `<${selectedMessage.sender_address}>`}</span>
                    <time>{formatEmailDate(selectedMessage.received_at, true)}</time>
                  </div>
                  {selectedMessage.body === undefined ? (
                    <div className="outlook-empty">Loading message...</div>
                  ) : (
                    <pre className="outlook-message-body">{selectedMessage.body}</pre>
                  )}
                </>
              )}
            </section>
          </div>
        </div>
      )}
    </div>
  )
}

function formatEmailDate(timestamp: string, includeTime = false) {
  if (!timestamp) return ''
  return new Intl.DateTimeFormat(undefined, {
    month: 'short',
    day: 'numeric',
    ...(includeTime ? { year: 'numeric', hour: 'numeric', minute: '2-digit' } : {}),
  }).format(new Date(timestamp))
}

function DesktopPage() {
  const [apps, setApps] = useState<DesktopApp[]>([])
  const [isLoading, setIsLoading] = useState(true)
  const [launchingId, setLaunchingId] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [status, setStatus] = useState<string | null>(null)

  useEffect(() => {
    let active = true
    fetchDesktopApps()
      .then((items) => {
        if (active) setApps(items)
      })
      .catch((requestError) => {
        if (active) setError(getErrorMessage(requestError))
      })
      .finally(() => {
        if (active) setIsLoading(false)
      })
    return () => {
      active = false
    }
  }, [])

  async function handleLaunch(app: DesktopApp) {
    if (!app.available || !window.confirm(`Open ${app.name} on this computer?`)) {
      return
    }
    setLaunchingId(app.id)
    setError(null)
    setStatus(null)
    try {
      const launched = await launchDesktopApp(app.id)
      setStatus(`${launched.name} launch requested.`)
    } catch (requestError) {
      setError(getErrorMessage(requestError))
    } finally {
      setLaunchingId(null)
    }
  }

  return (
    <div className="page desktop-page">
      <div className="eyebrow"><span className="eyebrow-line" /> Local computer actions</div>
      <div className="module-title desktop-title">
        <div className="module-icon"><Cpu size={24} /></div>
        <div>
          <h1>Desktop Assistant</h1>
          <p>Open a small set of approved Windows applications with your confirmation.</p>
        </div>
      </div>
      <div className="desktop-safety-note panel">
        <ShieldCheck size={18} />
        <span>
          JARVIS can only launch the applications listed here after you confirm. It cannot run
          arbitrary commands or access files from this page.
        </span>
      </div>
      {error && <div className="chat-error" role="alert"><AlertCircle size={16} />{error}</div>}
      {status && <div className="desktop-status" role="status">{status}</div>}
      {isLoading ? (
        <div className="panel desktop-empty">Checking approved Windows applications...</div>
      ) : apps.length === 0 && !error ? (
        <div className="panel desktop-empty">No supported applications are available on this system.</div>
      ) : (
        <div className="desktop-app-grid">
          {apps.map((app) => (
            <article className="panel desktop-app-card" key={app.id}>
              <span className="desktop-app-icon"><Cpu size={18} /></span>
              <h2>{app.name}</h2>
              <p>{app.description}</p>
              <span className={`desktop-app-availability ${app.available ? 'available' : ''}`}>
                {app.available ? 'Available' : 'Not found'}
              </span>
              <button
                className="primary-button"
                type="button"
                disabled={!app.available || launchingId !== null}
                onClick={() => void handleLaunch(app)}
              >
                {launchingId === app.id ? 'Opening...' : `Open ${app.name}`}
                <ArrowUpRight size={14} />
              </button>
            </article>
          ))}
        </div>
      )}
    </div>
  )
}

function MemoryPage() {
  const [memories, setMemories] = useState<MemoryRecord[]>([])
  const [isLoading, setIsLoading] = useState(true)
  const [isSaving, setIsSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [editingId, setEditingId] = useState<string | null>(null)
  const [category, setCategory] = useState<MemoryCategory>('fact')
  const [memoryKey, setMemoryKey] = useState('')
  const [value, setValue] = useState('')
  const [importance, setImportance] = useState(3)
  const [confidence, setConfidence] = useState(1)

  useEffect(() => {
    let active = true
    fetchMemories()
      .then((items) => {
        if (active) setMemories(items)
      })
      .catch((requestError) => {
        if (active) setError(getErrorMessage(requestError))
      })
      .finally(() => {
        if (active) setIsLoading(false)
      })
    return () => {
      active = false
    }
  }, [])

  function resetForm() {
    setEditingId(null)
    setCategory('fact')
    setMemoryKey('')
    setValue('')
    setImportance(3)
    setConfidence(1)
  }

  function beginEdit(memory: MemoryRecord) {
    setEditingId(memory.id)
    setCategory(memory.category)
    setMemoryKey(memory.memory_key)
    setValue(memory.value)
    setImportance(memory.importance)
    setConfidence(memory.confidence)
    setError(null)
  }

  async function submitMemory(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const payload = {
      category,
      memory_key: memoryKey.trim(),
      value: value.trim(),
      importance,
      confidence,
    }
    if (!payload.memory_key || !payload.value) {
      setError('Enter both a memory label and its value.')
      return
    }
    setIsSaving(true)
    setError(null)
    try {
      const saved = editingId
        ? await updateMemory(editingId, payload)
        : await saveMemory(payload)
      setMemories((current) => [
        saved,
        ...current.filter((memory) => memory.id !== saved.id),
      ])
      resetForm()
    } catch (requestError) {
      setError(getErrorMessage(requestError))
    } finally {
      setIsSaving(false)
    }
  }

  async function removeMemory(memoryId: string) {
    try {
      await deleteMemory(memoryId)
      setMemories((current) => current.filter(({ id }) => id !== memoryId))
      if (editingId === memoryId) resetForm()
      setError(null)
    } catch (requestError) {
      setError(getErrorMessage(requestError))
    }
  }

  return (
    <div className="page memory-page">
      <div className="eyebrow"><span className="eyebrow-line" /> Local knowledge</div>
      <div className="module-title memory-title">
        <div className="module-icon"><FolderKanban size={24} /></div>
        <div>
          <h1>Personal Memory</h1>
          <p>Manage the facts, preferences, goals, and projects JARVIS may use in future chats.</p>
        </div>
      </div>
      <div className="memory-grid">
        <form className="panel memory-editor" onSubmit={(event) => void submitMemory(event)}>
          <h2>{editingId ? 'Edit memory' : 'Add a memory'}</h2>
          <label>
            Category
            <select value={category} onChange={(event) => setCategory(event.target.value as MemoryCategory)}>
              {memoryCategories.map((item) => (
                <option key={item} value={item}>{item[0].toUpperCase() + item.slice(1)}</option>
              ))}
            </select>
          </label>
          <label>
            Label
            <input value={memoryKey} maxLength={120} onChange={(event) => setMemoryKey(event.target.value)} placeholder="e.g. preferred programming language" />
          </label>
          <label>
            Remembered information
            <textarea value={value} maxLength={2000} onChange={(event) => setValue(event.target.value)} placeholder="The value JARVIS should remember" rows={4} />
          </label>
          <label>
            Importance (1-5)
            <input
              type="number"
              min={1}
              max={5}
              value={importance}
              onChange={(event) => setImportance(Number(event.target.value))}
            />
          </label>
          <label>
            Confidence ({Math.round(confidence * 100)}%)
            <input
              type="range"
              min={0}
              max={1}
              step={0.05}
              value={confidence}
              onChange={(event) => setConfidence(Number(event.target.value))}
            />
          </label>
          {error && <div className="chat-error" role="alert"><AlertCircle size={16} />{error}</div>}
          <div className="memory-form-actions">
            <button className="primary-button" type="submit" disabled={isSaving}>
              <Save size={15} /> {isSaving ? 'Saving...' : editingId ? 'Update memory' : 'Save memory'}
            </button>
            {editingId && <button className="secondary-button" type="button" onClick={resetForm}>Cancel</button>}
          </div>
          <p className="memory-help">In chat, use “Remember that …” to save a durable detail, or “Forget …” to remove a matching memory.</p>
        </form>

        <section className="panel memory-library">
          <div className="panel-heading">
            <h2>Saved memories</h2>
            <span className="memory-count">{memories.length}</span>
          </div>
          {isLoading ? (
            <div className="memory-empty">Loading memories...</div>
          ) : memories.length === 0 ? (
            <div className="memory-empty">
              <Sparkles size={20} />
              <strong>No memories saved yet</strong>
              <span>JARVIS only stores explicit requests and clear durable details.</span>
            </div>
          ) : (
            <div className="memory-list">
              {memories.map((memory) => (
                <article className="memory-card" key={memory.id}>
                  <div className="memory-card-heading">
                    <span className={`memory-category ${memory.category}`}>{memory.category}</span>
                    <div className="memory-actions">
                      <button type="button" onClick={() => beginEdit(memory)} aria-label={`Edit ${memory.memory_key}`}>Edit</button>
                      <button type="button" onClick={() => void removeMemory(memory.id)} aria-label={`Delete ${memory.memory_key}`}><Trash2 size={14} /></button>
                    </div>
                  </div>
                  <strong>{memory.memory_key}</strong>
                  <p>{memory.value}</p>
                  <small>
                    Importance {memory.importance}/5 · Confidence {Math.round(memory.confidence * 100)}%
                    {' · '}Updated {formatConversationDate(memory.updated_at)}
                  </small>
                </article>
              ))}
            </div>
          )}
        </section>
      </div>
    </div>
  )
}

export default App
