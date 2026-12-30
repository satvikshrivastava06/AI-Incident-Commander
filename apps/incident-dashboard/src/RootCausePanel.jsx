/**
 * Root Cause Analysis Panel
 * ==========================
 * Shows root cause predictions for selected incidents using both
 * rule-based and ML-based analysis.
 * 
 * Features:
 * - Dual prediction approach (rules + ML)
 * - Confidence scoring
 * - Reasoning explanation
 * - Service highlighting on dependency graph
 */

import { useState, useEffect } from 'react'

const ROOTCAUSE_ENGINE_URL = 'http://localhost:8008'
const API_KEY = import.meta.env.VITE_API_KEY

function RootCausePanel({ incident }) {
  const [ruleBasedResult, setRuleBasedResult] = useState(null)
  const [mlResult, setMlResult] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)
  const [activeMode, setActiveMode] = useState('rules') // 'rules' or 'ml'

  useEffect(() => {
    if (!incident) {
      setRuleBasedResult(null)
      setMlResult(null)
      return
    }

    async function fetchRootCause() {
      setLoading(true)
      setError(null)

      try {
        // Fetch rule-based prediction
        const rulesResponse = await fetch(
          `${ROOTCAUSE_ENGINE_URL}/rootcause/${incident.id}`,
          {
            method: 'POST',
            headers: { 'X-API-Key': API_KEY },
          }
        )

        if (rulesResponse.ok) {
          const rulesData = await rulesResponse.json()
          setRuleBasedResult(rulesData)
        }

        // Fetch ML-based prediction
        const mlResponse = await fetch(
          `${ROOTCAUSE_ENGINE_URL}/rootcause/${incident.id}/ml`,
          {
            method: 'POST',
            headers: { 'X-API-Key': API_KEY },
          }
        )

        if (mlResponse.ok) {
          const mlData = await mlResponse.json()
          setMlResult(mlData)
        }
      } catch (err) {
        setError(err.message)
      } finally {
        setLoading(false)
      }
    }

    fetchRootCause()
  }, [incident])

  if (!incident) {
    return (
      <div style={{
        textAlign: 'center',
        padding: 48,
        backgroundColor: '#f9fafb',
        borderRadius: 12,
        border: '1px solid #e5e7eb',
      }}>
        <div style={{ fontSize: 48, marginBottom: 12 }}>🔍</div>
        <div style={{ fontSize: 16, fontWeight: 500, color: '#374151' }}>
          Select an incident to see root cause analysis
        </div>
      </div>
    )
  }

  const result = activeMode === 'rules' ? ruleBasedResult : mlResult

  return (
    <div style={{
      backgroundColor: 'white',
      border: '1px solid #e5e7eb',
      borderRadius: 12,
      overflow: 'hidden',
    }}>
      {/* Header */}
      <div style={{
        backgroundColor: '#f9fafb',
        padding: '16px 20px',
        borderBottom: '1px solid #e5e7eb',
      }}>
        <h2 style={{ margin: 0, fontSize: 18, fontWeight: 600, color: '#111827' }}>
          Root Cause Analysis
        </h2>
        <p style={{ margin: '4px 0 0 0', fontSize: 13, color: '#6b7280' }}>
          {incident.title} • {incident.service_name}
        </p>
      </div>

      {/* Mode Selector */}
      <div style={{
        display: 'flex',
        gap: 8,
        padding: '16px 20px',
        borderBottom: '1px solid #e5e7eb',
        backgroundColor: '#fafafa',
      }}>
        <button
          onClick={() => setActiveMode('rules')}
          style={{
            flex: 1,
            padding: '10px 16px',
            backgroundColor: activeMode === 'rules' ? '#3b82f6' : 'white',
            color: activeMode === 'rules' ? 'white' : '#6b7280',
            border: `1px solid ${activeMode === 'rules' ? '#3b82f6' : '#e5e7eb'}`,
            borderRadius: 8,
            fontSize: 14,
            fontWeight: 600,
            cursor: 'pointer',
            transition: 'all 0.2s',
          }}
        >
          📋 Rule-Based Analysis
        </button>
        <button
          onClick={() => setActiveMode('ml')}
          style={{
            flex: 1,
            padding: '10px 16px',
            backgroundColor: activeMode === 'ml' ? '#3b82f6' : 'white',
            color: activeMode === 'ml' ? 'white' : '#6b7280',
            border: `1px solid ${activeMode === 'ml' ? '#3b82f6' : '#e5e7eb'}`,
            borderRadius: 8,
            fontSize: 14,
            fontWeight: 600,
            cursor: 'pointer',
            transition: 'all 0.2s',
          }}
        >
          🤖 ML-Based Analysis
        </button>
      </div>

      {/* Content */}
      <div style={{ padding: 20 }}>
        {loading && (
          <div style={{
            textAlign: 'center',
            padding: 32,
            color: '#6b7280',
          }}>
            <div style={{ fontSize: 24, marginBottom: 8 }}>⏳</div>
            <div>Analyzing root cause...</div>
          </div>
        )}

        {error && (
          <div style={{
            padding: 16,
            backgroundColor: '#fee2e2',
            border: '1px solid #fecaca',
            borderRadius: 8,
            color: '#dc2626',
          }}>
            <strong>Error:</strong> {error}
          </div>
        )}

        {!loading && !error && result && (
          <div>
            {/* Top Prediction */}
            {result.probable_causes && result.probable_causes.length > 0 && (
              <div style={{
                backgroundColor: '#eff6ff',
                border: '2px solid #3b82f6',
                borderRadius: 12,
                padding: 20,
                marginBottom: 20,
              }}>
                <div style={{
                  fontSize: 12,
                  fontWeight: 600,
                  textTransform: 'uppercase',
                  color: '#1e40af',
                  marginBottom: 8,
                }}>
                  Most Likely Root Cause
                </div>
                <div style={{ fontSize: 20, fontWeight: 700, color: '#111827', marginBottom: 8 }}>
                  {result.probable_causes[0].service_name}
                </div>
                <div style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: 12,
                  marginBottom: 12,
                }}>
                  <div style={{
                    padding: '4px 12px',
                    backgroundColor: '#3b82f6',
                    color: 'white',
                    borderRadius: 6,
                    fontSize: 14,
                    fontWeight: 600,
                  }}>
                    {(result.probable_causes[0].probability * 100).toFixed(0)}% confidence
                  </div>
                  {result.probable_causes[0].anomaly_detected && (
                    <span style={{
                      padding: '4px 12px',
                      backgroundColor: '#fef3c7',
                      color: '#92400e',
                      borderRadius: 6,
                      fontSize: 12,
                      fontWeight: 600,
                    }}>
                      ⚠ Anomaly Detected
                    </span>
                  )}
                </div>
                <div style={{
                  fontSize: 14,
                  color: '#374151',
                  lineHeight: 1.6,
                }}>
                  <strong>Reasoning:</strong>
                  <ul style={{ margin: '8px 0 0 0', paddingLeft: 20 }}>
                    {result.probable_causes[0].reasons.map((reason, idx) => (
                      <li key={idx} style={{ marginBottom: 4 }}>{reason}</li>
                    ))}
                  </ul>
                </div>
              </div>
            )}

            {/* Other Candidates */}
            {result.probable_causes && result.probable_causes.length > 1 && (
              <div>
                <h3 style={{
                  fontSize: 15,
                  fontWeight: 600,
                  color: '#374151',
                  marginBottom: 12,
                }}>
                  Other Possible Causes
                </h3>
                <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
                  {result.probable_causes.slice(1).map((cause, idx) => (
                    <div
                      key={idx}
                      style={{
                        padding: 16,
                        backgroundColor: '#f9fafb',
                        border: '1px solid #e5e7eb',
                        borderRadius: 8,
                      }}
                    >
                      <div style={{
                        display: 'flex',
                        justifyContent: 'space-between',
                        alignItems: 'center',
                        marginBottom: 8,
                      }}>
                        <div style={{ fontSize: 15, fontWeight: 600, color: '#111827' }}>
                          {cause.service_name}
                        </div>
                        <div style={{
                          fontSize: 13,
                          fontWeight: 600,
                          color: '#6b7280',
                        }}>
                          {(cause.probability * 100).toFixed(0)}%
                        </div>
                      </div>
                      <div style={{ fontSize: 13, color: '#6b7280' }}>
                        {cause.reasons.join(' • ')}
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* Analysis Metadata */}
            <div style={{
              marginTop: 20,
              paddingTop: 20,
              borderTop: '1px solid #e5e7eb',
              fontSize: 12,
              color: '#9ca3af',
            }}>
              Analysis method: {activeMode === 'rules' ? 'Rule-based reasoning' : 'Machine learning'}
              {result.model_name && ` (${result.model_name})`}
              {' • '}
              Analyzed at {new Date().toLocaleString()}
            </div>
          </div>
        )}

        {!loading && !error && !result && (
          <div style={{
            textAlign: 'center',
            padding: 32,
            color: '#9ca3af',
          }}>
            <div style={{ fontSize: 48, marginBottom: 12 }}>🤔</div>
            <div style={{ fontSize: 15, fontWeight: 500 }}>
              No root cause analysis available
            </div>
            <div style={{ fontSize: 13, marginTop: 4 }}>
              {activeMode === 'rules' 
                ? 'Rule-based analysis could not determine probable causes'
                : 'ML models are not yet trained or available'}
            </div>
          </div>
        )}
      </div>
    </div>
  )
}

export default RootCausePanel
