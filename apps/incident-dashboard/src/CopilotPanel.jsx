/**
 * AI Copilot Panel — Conversational Incident Analysis
 * ====================================================
 * Enterprise-grade conversational interface for incident analysis using
 * RAG (Retrieval-Augmented Generation) with Claude.
 * 
 * Features:
 * - Natural language queries about incidents
 * - Retrieval from past similar incidents
 * - Grounded responses with citations
 * - Confidence scoring
 * - Quick action buttons for common queries
 */

import { useState } from 'react'

const COPILOT_URL = 'http://localhost:8011'
const API_KEY = import.meta.env.VITE_API_KEY

const QUICK_QUERIES = [
  {
    label: 'Why is payment service slow?',
    query: 'Why is payment-service experiencing high latency?',
    service: 'payment-service',
  },
  {
    label: 'Database connection issues?',
    query: 'What causes database connection timeouts?',
    service: 'postgres',
  },
  {
    label: 'Cache failures impact',
    query: 'What happens when Redis cache fails?',
    service: 'redis',
  },
  {
    label: 'Gateway errors',
    query: 'What causes 502 errors in the gateway?',
    service: 'gateway',
  },
]

const CONFIDENCE_COLORS = {
  high: '#10b981',
  medium: '#f59e0b',
  low: '#ef4444',
  refused: '#9ca3af',
}

function CopilotPanel({ incidents }) {
  const [query, setQuery] = useState('')
  const [loading, setLoading] = useState(false)
  const [response, setResponse] = useState(null)
  const [error, setError] = useState(null)
  const [chatHistory, setChatHistory] = useState([])

  async function askCopilot(queryText, serviceName = null) {
    if (!queryText.trim()) return

    setLoading(true)
    setError(null)

    // Add user message to history
    const userMessage = { role: 'user', content: queryText, timestamp: new Date() }
    setChatHistory(prev => [...prev, userMessage])

    try {
      const response = await fetch(`${COPILOT_URL}/copilot/ask`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-API-Key': API_KEY,
        },
        body: JSON.stringify({
          query: queryText,
          service_name: serviceName,
          k: 5,
        }),
      })

      if (!response.ok) {
        const errorData = await response.json().catch(() => ({}))
        throw new Error(errorData.detail || `HTTP ${response.status}`)
      }

      const data = await response.json()
      setResponse(data)

      // Add assistant response to history
      const assistantMessage = {
        role: 'assistant',
        content: data.answer || data.refusal_reason || 'No response',
        confidence: data.confidence,
        citations: data.citations || [],
        evidence_quality: data.evidence_quality,
        timestamp: new Date(),
      }
      setChatHistory(prev => [...prev, assistantMessage])

      setQuery('')
    } catch (err) {
      setError(err.message)
      const errorMessage = {
        role: 'error',
        content: `Failed to get response: ${err.message}`,
        timestamp: new Date(),
      }
      setChatHistory(prev => [...prev, errorMessage])
    } finally {
      setLoading(false)
    }
  }

  function handleQuickQuery(quickQuery) {
    setQuery(quickQuery.query)
    askCopilot(quickQuery.query, quickQuery.service)
  }

  function handleSubmit(e) {
    e.preventDefault()
    askCopilot(query)
  }

  return (
    <div style={{
      display: 'grid',
      gridTemplateColumns: '300px 1fr',
      gap: 24,
      minHeight: 600,
    }}>
      {/* Sidebar with quick actions and recent incidents */}
      <div>
        <div style={{
          backgroundColor: '#f9fafb',
          border: '1px solid #e5e7eb',
          borderRadius: 12,
          padding: 20,
          marginBottom: 16,
        }}>
          <h3 style={{ margin: '0 0 16px 0', fontSize: 15, fontWeight: 600 }}>
            Quick Queries
          </h3>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
            {QUICK_QUERIES.map((q, idx) => (
              <button
                key={idx}
                onClick={() => handleQuickQuery(q)}
                disabled={loading}
                style={{
                  padding: '10px 14px',
                  backgroundColor: 'white',
                  border: '1px solid #e5e7eb',
                  borderRadius: 8,
                  fontSize: 13,
                  textAlign: 'left',
                  cursor: loading ? 'not-allowed' : 'pointer',
                  transition: 'all 0.2s',
                  color: '#374151',
                  fontWeight: 500,
                }}
                onMouseEnter={(e) => {
                  if (!loading) {
                    e.currentTarget.style.backgroundColor = '#eff6ff'
                    e.currentTarget.style.borderColor = '#3b82f6'
                  }
                }}
                onMouseLeave={(e) => {
                  e.currentTarget.style.backgroundColor = 'white'
                  e.currentTarget.style.borderColor = '#e5e7eb'
                }}
              >
                {q.label}
              </button>
            ))}
          </div>
        </div>

        {incidents.length > 0 && (
          <div style={{
            backgroundColor: '#f9fafb',
            border: '1px solid #e5e7eb',
            borderRadius: 12,
            padding: 20,
          }}>
            <h3 style={{ margin: '0 0 12px 0', fontSize: 15, fontWeight: 600 }}>
              Recent Incidents ({incidents.slice(0, 5).length})
            </h3>
            <div style={{ fontSize: 13, color: '#6b7280' }}>
              {incidents.slice(0, 5).map((inc) => (
                <div
                  key={inc.id}
                  style={{
                    padding: '8px 0',
                    borderBottom: '1px solid #e5e7eb',
                  }}
                >
                  <div style={{ fontWeight: 600, color: '#111827', marginBottom: 2 }}>
                    {inc.service_name}
                  </div>
                  <div>{inc.title}</div>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>

      {/* Main chat interface */}
      <div style={{
        display: 'flex',
        flexDirection: 'column',
        backgroundColor: 'white',
        border: '1px solid #e5e7eb',
        borderRadius: 12,
        overflow: 'hidden',
      }}>
        {/* Header */}
        <div style={{
          padding: '16px 20px',
          backgroundColor: '#f9fafb',
          borderBottom: '1px solid #e5e7eb',
        }}>
          <h2 style={{ margin: 0, fontSize: 18, fontWeight: 600, color: '#111827' }}>
            🤖 AI Incident Copilot
          </h2>
          <p style={{ margin: '4px 0 0 0', fontSize: 13, color: '#6b7280' }}>
            Ask questions about incidents, get insights from past resolutions
          </p>
        </div>

        {/* Chat history */}
        <div style={{
          flex: 1,
          overflowY: 'auto',
          padding: 20,
          minHeight: 400,
          maxHeight: 500,
          backgroundColor: '#fafafa',
        }}>
          {chatHistory.length === 0 ? (
            <div style={{
              textAlign: 'center',
              padding: 48,
              color: '#9ca3af',
            }}>
              <div style={{ fontSize: 48, marginBottom: 12 }}>💬</div>
              <div style={{ fontSize: 16, fontWeight: 500, marginBottom: 8 }}>
                Start a conversation
              </div>
              <div style={{ fontSize: 14 }}>
                Ask questions about incidents, service issues, or use a quick query above
              </div>
            </div>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
              {chatHistory.map((message, idx) => (
                <div
                  key={idx}
                  style={{
                    display: 'flex',
                    justifyContent: message.role === 'user' ? 'flex-end' : 'flex-start',
                  }}
                >
                  <div style={{
                    maxWidth: '80%',
                    padding: 16,
                    borderRadius: 12,
                    backgroundColor: 
                      message.role === 'user' ? '#3b82f6' :
                      message.role === 'error' ? '#fee2e2' :
                      'white',
                    color: message.role === 'user' ? 'white' : '#111827',
                    border: message.role !== 'user' ? '1px solid #e5e7eb' : 'none',
                  }}>
                    {message.role === 'assistant' && message.confidence && (
                      <div style={{
                        display: 'flex',
                        alignItems: 'center',
                        gap: 8,
                        marginBottom: 12,
                        paddingBottom: 12,
                        borderBottom: '1px solid #e5e7eb',
                      }}>
                        <span style={{
                          padding: '4px 10px',
                          borderRadius: 6,
                          fontSize: 12,
                          fontWeight: 600,
                          textTransform: 'uppercase',
                          backgroundColor: `${CONFIDENCE_COLORS[message.confidence]}20`,
                          color: CONFIDENCE_COLORS[message.confidence],
                        }}>
                          {message.confidence} confidence
                        </span>
                        <span style={{ fontSize: 12, color: '#6b7280' }}>
                          Evidence: {(message.evidence_quality * 100).toFixed(0)}%
                        </span>
                      </div>
                    )}
                    <div style={{
                      fontSize: 14,
                      lineHeight: 1.6,
                      whiteSpace: 'pre-wrap',
                    }}>
                      {message.content}
                    </div>
                    {message.citations && message.citations.length > 0 && (
                      <div style={{
                        marginTop: 12,
                        paddingTop: 12,
                        borderTop: '1px solid #e5e7eb',
                        fontSize: 12,
                        color: '#6b7280',
                      }}>
                        <strong>Sources:</strong> {message.citations.length} incident{message.citations.length !== 1 ? 's' : ''} referenced
                      </div>
                    )}
                    <div style={{
                      marginTop: 8,
                      fontSize: 11,
                      color: message.role === 'user' ? 'rgba(255,255,255,0.7)' : '#9ca3af',
                    }}>
                      {message.timestamp.toLocaleTimeString()}
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Input area */}
        <form onSubmit={handleSubmit} style={{
          padding: 20,
          backgroundColor: 'white',
          borderTop: '1px solid #e5e7eb',
        }}>
          {error && (
            <div style={{
              marginBottom: 12,
              padding: 12,
              backgroundColor: '#fee2e2',
              border: '1px solid #fecaca',
              borderRadius: 8,
              color: '#dc2626',
              fontSize: 13,
            }}>
              <strong>Error:</strong> {error}
            </div>
          )}
          <div style={{ display: 'flex', gap: 12 }}>
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Ask about an incident or service issue..."
              disabled={loading}
              style={{
                flex: 1,
                padding: '12px 16px',
                borderRadius: 8,
                border: '1px solid #d1d5db',
                fontSize: 14,
                outline: 'none',
              }}
              onFocus={(e) => e.target.style.borderColor = '#3b82f6'}
              onBlur={(e) => e.target.style.borderColor = '#d1d5db'}
            />
            <button
              type="submit"
              disabled={loading || !query.trim()}
              style={{
                padding: '12px 24px',
                backgroundColor: loading || !query.trim() ? '#9ca3af' : '#3b82f6',
                color: 'white',
                border: 'none',
                borderRadius: 8,
                fontSize: 14,
                fontWeight: 600,
                cursor: loading || !query.trim() ? 'not-allowed' : 'pointer',
                transition: 'background-color 0.2s',
              }}
            >
              {loading ? 'Thinking...' : 'Send'}
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}

export default CopilotPanel
