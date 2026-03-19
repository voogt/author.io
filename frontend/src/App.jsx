import { useEffect, useMemo, useRef, useState } from 'react'
import './App.css'

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8080'

function App() {
  const [models, setModels] = useState([])
  const [model, setModel] = useState('')
  const [input, setInput] = useState('')
  const [messages, setMessages] = useState([])
  const [loading, setLoading] = useState(false)
  const [loadingModels, setLoadingModels] = useState(true)
  const [error, setError] = useState('')
  const abortControllerRef = useRef(null)
  const messagesRef = useRef(null)

  const canSend = useMemo(
    () => input.trim().length > 0 && model.trim().length > 0 && !loading,
    [input, model, loading],
  )

  useEffect(() => {
    const fetchModels = async () => {
      setLoadingModels(true)
      try {
        const response = await fetch(`${API_BASE_URL}/api/models`)
        const data = await response.json()
        if (!response.ok) {
          throw new Error(data.error || 'Failed to fetch models')
        }

        const availableModels = Array.isArray(data.models) ? data.models : []
        setModels(availableModels)
        if (availableModels.length > 0) {
          setModel((current) => current || availableModels[0])
        }
      } catch (requestError) {
        setError(requestError.message || 'Unable to load models')
      } finally {
        setLoadingModels(false)
      }
    }

    fetchModels()
  }, [])

  useEffect(() => {
    if (!messagesRef.current) {
      return
    }

    messagesRef.current.scrollTop = messagesRef.current.scrollHeight
  }, [messages, loading])

  const sendMessage = async (event) => {
    event.preventDefault()
    if (!canSend) {
      return
    }

    const userMessage = { role: 'user', content: input.trim() }
    const nextMessages = [...messages, userMessage]
    const assistantMessageIndex = nextMessages.length
    setMessages([...nextMessages, { role: 'assistant', content: '' }])
    setInput('')
    setError('')
    setLoading(true)
    abortControllerRef.current = new AbortController()

    const applyAssistantText = (text) => {
      setMessages((current) => {
        const updated = [...current]
        if (!updated[assistantMessageIndex]) {
          updated.push({ role: 'assistant', content: text })
          return updated
        }

        updated[assistantMessageIndex] = {
          ...updated[assistantMessageIndex],
          content: text,
        }
        return updated
      })
    }

    try {
      const response = await fetch(`${API_BASE_URL}/api/chat`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        signal: abortControllerRef.current.signal,
        body: JSON.stringify({
          model,
          messages: nextMessages,
        }),
      })
      if (!response.ok) {
        const data = await response.json()
        throw new Error(data.error || 'Request failed')
      }
      const data = await response.json()
      const reply = typeof data.reply === 'string' ? data.reply : ''
      if (!reply) {
        throw new Error('Empty response from backend')
      }
      applyAssistantText(reply)
    } catch (requestError) {
      if (requestError?.name === 'AbortError') {
        setError('Request stopped')
      } else {
        setError(requestError.message || 'Unable to connect to backend')
      }

      setMessages((current) => {
        if (current[assistantMessageIndex]?.content?.trim()) {
          return current
        }

        const updated = [...current]
        if (updated[assistantMessageIndex]?.role === 'assistant') {
          updated.splice(assistantMessageIndex, 1)
        }
        return updated
      })
    } finally {
      setLoading(false)
      abortControllerRef.current = null
    }
  }

  const stopRequest = () => {
    if (abortControllerRef.current) {
      abortControllerRef.current.abort()
    }
  }

  const clearChat = () => {
    setMessages([])
    setInput('')
    setError('')
  }

  return (
    <main className="chat-app">
      <header className="chat-header">
        <h1>Auther.io</h1>
        <div className="header-controls">
          <label className="model-picker" htmlFor="model-select">
            Model
            <select
              id="model-select"
              value={model}
              onChange={(event) => setModel(event.target.value)}
              disabled={loadingModels || models.length === 0}
            >
              {loadingModels ? (
                <option value="">Loading models...</option>
              ) : models.length === 0 ? (
                <option value="">No models available</option>
              ) : (
                models.map((item) => (
                  <option key={item} value={item}>
                    {item}
                  </option>
                ))
              )}
            </select>
          </label>
        </div>
      </header>

      <section ref={messagesRef} className="messages" aria-live="polite">
        {messages.length === 0 ? (
          <p className="empty-state">Send a message to start chatting with Ollama.</p>
        ) : (
          messages.map((message, index) => (
            <article key={`${message.role}-${index}`} className={`message ${message.role}`}>
              <div className="role">{message.role === 'user' ? 'You' : 'Assistant'}</div>
              <div className="content">{message.content}</div>
            </article>
          ))
        )}
        {loading && <p className="loading">Thinking…</p>}
      </section>

      <form className="composer" onSubmit={sendMessage}>
        <textarea
          value={input}
          onChange={(event) => setInput(event.target.value)}
          placeholder="Type your message"
          rows={3}
        />
        <div style={{"display": "flex", "gap": "8px"}}>
          <button type="submit" disabled={!canSend}>
            Send
          </button>
          <button type="button" onClick={stopRequest} disabled={!loading}>
            Stop
          </button>
          <button
            type="button"
            className="clear-button"
            onClick={clearChat}
            disabled={messages.length === 0 && input.trim().length === 0 && !error}
          >
            Clear Chat
          </button>
        </div>
      </form>

      {error && (
        <div className="error" role="alert">
          {error}
        </div>
      )}
    </main>
  )
}

export default App
