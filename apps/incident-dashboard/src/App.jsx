/**
 * AI Incident Commander Dashboard
 * ================================
 * Enterprise-grade UI demonstrating all features through Milestone 3.E
 * 
 * Features:
 * - System health overview with real-time metrics
 * - Active incident management with severity tracking
 * - Interactive service dependency graph
 * - Cascading failure simulation (what-if analysis)
 * - Root cause analysis (rule-based + ML)
 * - Metric forecasting (15-min ahead predictions)
 * - AI Copilot for conversational incident analysis
 * - Model accuracy tracking
 */

import { useState, useEffect } from 'react'
import ServiceMap from './ServiceMap.jsx'
import SimulationPanel from './SimulationPanel.jsx'
import WhatIfPanel from './WhatIfPanel.jsx'
import CopilotPanel from './CopilotPanel.jsx'
import MetricsPanel from './MetricsPanel.jsx'
import RootCausePanel from './RootCausePanel.jsx'

const API_KEY = import.meta.env.VITE_API_KEY
const INCIDENT_ENGINE_URL = 'http://localhost:8007'
const DEPENDENCY_GRAPH_URL = 'http://localhost:8006'
const FORECASTING_ENGINE_URL = 'http://localhost:8010'

const SEVERITY_COLORS = {
  critical: '#dc2626',
  high: '#f97316',
  medium: '#eab308',
  low: '#65a30d',
}

const TAB_STYLES = {
  container: {
    borderBottom: '2px solid #e5e7eb',
    marginBottom: 24,
    display: 'flex',
    gap: 4,
  },
  tab: (active) => ({
    padding: '12px 24px',
    border: 'none',
    backgroundColor: active ? '#3b82f6' : 'transparent',
    color: active ? 'white' : '#6b7280',
    fontWeight: active ? 600 : 500,
    fontSize: 15,
    cursor: 'pointer',
    borderRadius: '8px 8px 0 0',
    transition: 'all 0.2s',
  }),
}

// System Health Overview Component
function SystemHealthCard() {
  const [health, setHealth] = useState({
    incident_engine: 'unknown',
    dependency_graph: 'unknown',
    rootcause_engine: 'unknown',
    simulation_engine: 'unknown',
    forecasting_engine: 'unknown',
  })

  useEffect(() => {
    async function checkHealth() {
      const services = [
        { name: 'incident_engine', url: 'http://localhost:8007/health' },
        { name: 'dependency_graph', url: 'http://localhost:8006/health' },
        { name: 'rootcause_engine', url: 'http://localhost:8008/health' },
        { name: 'simulation_engine', url: 'http://localhost:8009/health' },
        { name: 'forecasting_engine', url: 'http://localhost:8010/health' },
      ]

      const newHealth = {}
      for (const service of services) {
        try {
          const response = await fetch(service.url, { signal: AbortSignal.timeout(2000) })
          newHealth[service.name] = response.ok ? 'healthy' : 'degraded'
        } catch {
          newHealth[service.name] = 'down'
        }
      }
      setHealth(newHealth)
    }

    checkHealth()
    const id = setInterval(checkHealth, 10000)
    return () => clearInterval(id)
  }, [])

  const statusDot = (status) => {
    const colors = { healthy: '#10b981', degraded: '#f59e0b', down: '#ef4444', unknown: '#9ca3af' }
    return (
      <span style={{
        display: 'inline-block',
        width: 8,
        height: 8,
        borderRadius: '50%',
        backgroundColor: colors[status],
        marginRight: 6,
      }} />
    )
  }

  const healthyCount = Object.values(health).filter(s => s === 'healthy').length
  const totalCount = Object.keys(health).length

  return (
    <div style={{
      backgroundColor: '#f9fafb',
      border: '1px solid #e5e7eb',
      borderRadius: 12,
      padding: 20,
      marginBottom: 24,
    }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <div>
          <h3 style={{ margin: 0, fontSize: 16, fontWeight: 600, color: '#111827' }}>
            System Health
          </h3>
          <p style={{ margin: '4px 0 0 0', fontSize: 13, color: '#6b7280' }}>
            {healthyCount} of {totalCount} services operational
          </p>
        </div>
        <div style={{
          fontSize: 32,
          fontWeight: 700,
          color: healthyCount === totalCount ? '#10b981' : '#f59e0b',
        }}>
          {Math.round((healthyCount / totalCount) * 100)}%
        </div>
      </div>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 12, marginTop: 16 }}>
        {Object.entries(health).map(([name, status]) => (
          <div key={name} style={{
            display: 'flex',
            alignItems: 'center',
            fontSize: 13,
            padding: '8px 12px',
            backgroundColor: 'white',
            borderRadius: 6,
            border: '1px solid #e5e7eb',
          }}>
            {statusDot(status)}
            <span style={{ color: '#374151', fontWeight: 500 }}>
              {name.replace(/_/g, ' ')}
            </span>
          </div>
        ))}
      </div>
    </div>
  )
}

// Model Accuracy Tracker Component
function ModelAccuracyCard() {
  const [accuracy, setAccuracy] = useState(null)

  useEffect(() => {
    async function fetchAccuracy() {
      try {
        const response = await fetch(`${INCIDENT_ENGINE_URL}/accuracy`, {
          headers: { 'X-API-Key': API_KEY },
        })
        if (response.ok) {
          setAccuracy(await response.json())
        }
      } catch { /* silently ignore */ }
    }
    fetchAccuracy()
    const id = setInterval(fetchAccuracy, 10000)
    return () => clearInterval(id)
  }, [])

  if (!accuracy) return null

  const accuracyPercent = accuracy.accuracy != null 
    ? (accuracy.accuracy * 100).toFixed(1) 
    : '0.0'
  const color = accuracy.accuracy >= 0.8 ? '#10b981' : accuracy.accuracy >= 0.6 ? '#f59e0b' : '#ef4444'

  return (
    <div style={{
      backgroundColor: '#f9fafb',
      border: '1px solid #e5e7eb',
      borderRadius: 12,
      padding: 20,
      marginBottom: 24,
    }}>
      <h3 style={{ margin: 0, fontSize: 16, fontWeight: 600, color: '#111827' }}>
        Root Cause Prediction Accuracy
      </h3>
      <div style={{ display: 'flex', gap: 32, marginTop: 16 }}>
        <div>
          <div style={{ fontSize: 13, color: '#6b7280', marginBottom: 4 }}>Accuracy</div>
          <div style={{ fontSize: 28, fontWeight: 700, color }}>{accuracyPercent}%</div>
        </div>
        <div>
          <div style={{ fontSize: 13, color: '#6b7280', marginBottom: 4 }}>Predictions</div>
          <div style={{ fontSize: 28, fontWeight: 700, color: '#111827' }}>
            {accuracy.total_predictions}
          </div>
        </div>
        <div>
          <div style={{ fontSize: 13, color: '#6b7280', marginBottom: 4 }}>Correct</div>
          <div style={{ fontSize: 28, fontWeight: 700, color: '#10b981' }}>
            {accuracy.correct_predictions}
          </div>
        </div>
      </div>
    </div>
  )
}

// Incident List Component with expanded details
function IncidentListPanel({ incidents, onSelectIncident, selectedIncident }) {
  if (incidents.length === 0) {
    return (
      <div style={{
        textAlign: 'center',
        padding: 48,
        color: '#9ca3af',
        backgroundColor: '#f9fafb',
        borderRadius: 12,
        border: '1px solid #e5e7eb',
      }}>
        <div style={{ fontSize: 48, marginBottom: 12 }}>✓</div>
        <div style={{ fontSize: 16, fontWeight: 500 }}>No Active Incidents</div>
        <div style={{ fontSize: 14, marginTop: 4 }}>All systems operational</div>
      </div>
    )
  }

  return (
    <div style={{
      border: '1px solid #e5e7eb',
      borderRadius: 12,
      overflow: 'hidden',
      backgroundColor: 'white',
    }}>
      <div style={{
        backgroundColor: '#f9fafb',
        padding: '12px 16px',
        borderBottom: '1px solid #e5e7eb',
        fontWeight: 600,
        fontSize: 14,
        color: '#374151',
      }}>
        Active Incidents ({incidents.length})
      </div>
      {incidents.map((incident) => (
        <div
          key={incident.id}
          onClick={() => onSelectIncident(incident)}
          style={{
            padding: 16,
            borderBottom: '1px solid #e5e7eb',
            cursor: 'pointer',
            backgroundColor: selectedIncident?.id === incident.id ? '#eff6ff' : 'white',
            transition: 'background-color 0.2s',
          }}
          onMouseEnter={(e) => {
            if (selectedIncident?.id !== incident.id) {
              e.currentTarget.style.backgroundColor = '#f9fafb'
            }
          }}
          onMouseLeave={(e) => {
            if (selectedIncident?.id !== incident.id) {
              e.currentTarget.style.backgroundColor = 'white'
            }
          }}
        >
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
            <div style={{ flex: 1 }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 6 }}>
                <span style={{
                  display: 'inline-block',
                  width: 10,
                  height: 10,
                  borderRadius: '50%',
                  backgroundColor: SEVERITY_COLORS[incident.severity] || '#6b7280',
                }} />
                <span style={{
                  fontSize: 12,
                  fontWeight: 600,
                  textTransform: 'uppercase',
                  color: SEVERITY_COLORS[incident.severity] || '#6b7280',
                }}>
                  {incident.severity}
                </span>
                <span style={{
                  fontSize: 12,
                  color: '#6b7280',
                  fontWeight: 500,
                }}>
                  {incident.service_name}
                </span>
              </div>
              <div style={{ fontSize: 15, fontWeight: 600, color: '#111827', marginBottom: 4 }}>
                {incident.title}
              </div>
              <div style={{ fontSize: 13, color: '#6b7280' }}>
                Detected {new Date(incident.detected_at).toLocaleString()}
              </div>
            </div>
            <div style={{
              padding: '4px 10px',
              borderRadius: 6,
              backgroundColor: incident.status === 'open' ? '#fef3c7' : '#d1fae5',
              color: incident.status === 'open' ? '#92400e' : '#065f46',
              fontSize: 12,
              fontWeight: 600,
              textTransform: 'uppercase',
            }}>
              {incident.status}
            </div>
          </div>
        </div>
      ))}
    </div>
  )
}

function App() {
  const [activeTab, setActiveTab] = useState('overview')
  const [incidents, setIncidents] = useState([])
  const [selectedIncident, setSelectedIncident] = useState(null)
  const [error, setError] = useState(null)
  const [lastUpdated, setLastUpdated] = useState(null)
  const [simulationResult, setSimulationResult] = useState(null)

  useEffect(() => {
    async function fetchIncidents() {
      try {
        const response = await fetch(`${INCIDENT_ENGINE_URL}/incidents`, {
          headers: { 'X-API-Key': API_KEY },
        })
        if (!response.ok) {
          throw new Error(`Incident Engine returned ${response.status}`)
        }
        const data = await response.json()
        setIncidents(data)
        setError(null)
        setLastUpdated(new Date())
      } catch (err) {
        setError(err.message)
      }
    }

    fetchIncidents()
    const intervalId = setInterval(fetchIncidents, 5000)
    return () => clearInterval(intervalId)
  }, [])

  function handleSimulationResult(result) {
    setSimulationResult(result)
  }

  const openIncidents = incidents.filter(i => i.status === 'open')

  return (
    <div style={{
      fontFamily: '-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif',
      minHeight: '100vh',
      backgroundColor: '#ffffff',
    }}>
      {/* Header */}
      <div style={{
        backgroundColor: '#1e3a8a',
        color: 'white',
        padding: '20px 0',
        boxShadow: '0 2px 8px rgba(0,0,0,0.1)',
      }}>
        <div style={{
          maxWidth: 1400,
          margin: '0 auto',
          padding: '0 24px',
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
        }}>
          <div>
            <h1 style={{ margin: 0, fontSize: 28, fontWeight: 700 }}>
              AI Incident Commander
            </h1>
            <p style={{ margin: '4px 0 0 0', fontSize: 14, opacity: 0.9 }}>
              Intelligent Infrastructure Reasoning Platform
            </p>
          </div>
          <div style={{ textAlign: 'right' }}>
            <div style={{ fontSize: 24, fontWeight: 700 }}>
              {openIncidents.length}
            </div>
            <div style={{ fontSize: 12, opacity: 0.9 }}>
              Active Incident{openIncidents.length !== 1 ? 's' : ''}
            </div>
          </div>
        </div>
      </div>

      {/* Main Content */}
      <div style={{ maxWidth: 1400, margin: '0 auto', padding: '32px 24px' }}>
        {/* Status Bar */}
        <div style={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          marginBottom: 24,
          padding: '12px 16px',
          backgroundColor: '#f9fafb',
          borderRadius: 8,
          border: '1px solid #e5e7eb',
        }}>
          <div style={{ fontSize: 13, color: '#6b7280' }}>
            <strong>Last Updated:</strong> {lastUpdated ? lastUpdated.toLocaleTimeString() : 'Loading...'}
          </div>
          {error && (
            <div style={{ fontSize: 13, color: '#dc2626', fontWeight: 500 }}>
              ⚠ {error}
            </div>
          )}
        </div>

        {/* System Overview Cards */}
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 24, marginBottom: 32 }}>
          <SystemHealthCard />
          <ModelAccuracyCard />
        </div>

        {/* Tab Navigation */}
        <div style={TAB_STYLES.container}>
          {[
            { id: 'overview', label: 'Overview', icon: '📊' },
            { id: 'incidents', label: 'Incidents', icon: '🔥' },
            { id: 'topology', label: 'Service Topology', icon: '🗺️' },
            { id: 'simulation', label: 'Failure Simulation', icon: '⚡' },
            { id: 'forecasting', label: 'Forecasting', icon: '📈' },
            { id: 'copilot', label: 'AI Copilot', icon: '🤖' },
          ].map((tab) => (
            <button
              key={tab.id}
              style={TAB_STYLES.tab(activeTab === tab.id)}
              onClick={() => setActiveTab(tab.id)}
            >
              <span style={{ marginRight: 8 }}>{tab.icon}</span>
              {tab.label}
            </button>
          ))}
        </div>

        {/* Tab Content */}
        {activeTab === 'overview' && (
          <div>
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 24 }}>
              <div>
                <h2 style={{ fontSize: 20, fontWeight: 600, marginBottom: 16 }}>Active Incidents</h2>
                <IncidentListPanel 
                  incidents={openIncidents} 
                  onSelectIncident={setSelectedIncident}
                  selectedIncident={selectedIncident}
                />
              </div>
              <div>
                <h2 style={{ fontSize: 20, fontWeight: 600, marginBottom: 16 }}>Service Topology</h2>
                <ServiceMap simulationResult={simulationResult} />
              </div>
            </div>
            {selectedIncident && (
              <div style={{ marginTop: 24 }}>
                <RootCausePanel incident={selectedIncident} />
              </div>
            )}
          </div>
        )}

        {activeTab === 'incidents' && (
          <div>
            <IncidentListPanel 
              incidents={incidents} 
              onSelectIncident={setSelectedIncident}
              selectedIncident={selectedIncident}
            />
            {selectedIncident && (
              <div style={{ marginTop: 24 }}>
                <RootCausePanel incident={selectedIncident} />
              </div>
            )}
          </div>
        )}

        {activeTab === 'topology' && (
          <div>
            <ServiceMap simulationResult={simulationResult} />
          </div>
        )}

        {activeTab === 'simulation' && (
          <div>
            <div style={{ marginBottom: 24 }}>
              <ServiceMap simulationResult={simulationResult} />
            </div>
            <SimulationPanel onSimulationResult={handleSimulationResult} />
            <div style={{ marginTop: 24 }}>
              <WhatIfPanel />
            </div>
          </div>
        )}

        {activeTab === 'forecasting' && (
          <div>
            <MetricsPanel />
          </div>
        )}

        {activeTab === 'copilot' && (
          <div>
            <CopilotPanel incidents={incidents} />
          </div>
        )}
      </div>

      {/* Footer */}
      <div style={{
        borderTop: '1px solid #e5e7eb',
        padding: '24px 0',
        marginTop: 48,
        textAlign: 'center',
        color: '#9ca3af',
        fontSize: 13,
      }}>
        <div style={{ maxWidth: 1400, margin: '0 auto', padding: '0 24px' }}>
          AI Incident Commander • Stage 3 Complete (Milestone 3.E) • 
          Built with FastAPI, React, Neo4j, OpenTelemetry, and Claude
        </div>
      </div>
    </div>
  )
}

export default App