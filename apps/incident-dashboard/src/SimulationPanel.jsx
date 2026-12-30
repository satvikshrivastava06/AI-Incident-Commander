/**
 * Simulation Panel — Milestone 2.D (Step 2.8)
 * ============================================
 * Interactive failure simulation UI that lets you pick a service,
 * click "Simulate Failure," and see which services would be affected
 * (highlighted on the service map by severity).
 *
 * Why this matters:
 * -----------------
 * A digital twin isn't just a pretty graph — it's a reasoning tool.
 * This panel turns the simulation engine (which runs BFS/DFS cascading
 * failure algorithms) into something a human can interact with: pick
 * a service, see the blast radius, understand second-order dependencies.
 *
 * In a real production scenario, this answers questions like:
 *   - "If I take payment-service down for maintenance, what breaks?"
 *   - "Should I add more replicas to redis or postgres first?"
 *   - "Which service is the single point of failure?"
 *
 * Learning Objective:
 *   Connecting frontend interactions to backend compute endpoints.
 */

import { useState, useEffect } from 'react'

const SIMULATION_ENGINE_URL = 'http://localhost:8009'
const API_KEY = import.meta.env.VITE_API_KEY
const AUTH_HEADERS = { 'X-API-Key': API_KEY }

const SEVERITY_COLORS = {
  critical: '#dc2626',  // Red-600
  high: '#f97316',      // Orange-500
  medium: '#eab308',    // Yellow-500
  low: '#65a30d',       // Lime-600
}

const SEVERITY_LABELS = {
  critical: 'Critical (origin)',
  high: 'High (1 hop)',
  medium: 'Medium (2 hops)',
  low: 'Low (3+ hops)',
}

function SimulationPanel({ onSimulationResult }) {
  const [services, setServices] = useState([])
  const [selectedService, setSelectedService] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)
  const [lastResult, setLastResult] = useState(null)

  // Fetch available services on mount
  useEffect(() => {
    async function fetchServices() {
      try {
        const response = await fetch(`${SIMULATION_ENGINE_URL}/services`, {
          headers: AUTH_HEADERS,
        })
        if (!response.ok) {
          throw new Error(`Simulation Engine returned ${response.status}`)
        }
        const data = await response.json()
        setServices(data.services)
        if (data.services.length > 0) {
          setSelectedService(data.services[0])
        }
      } catch (err) {
        setError(`Cannot load services: ${err.message}`)
      }
    }
    fetchServices()
  }, [])

  async function runSimulation() {
    if (!selectedService) return

    setLoading(true)
    setError(null)

    try {
      const response = await fetch(
        `${SIMULATION_ENGINE_URL}/simulate/fail/${selectedService}`,
        {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            ...AUTH_HEADERS,
          },
          body: JSON.stringify({
            strategy: 'bfs',  // Use breadth-first by default
            max_depth: null,  // Unlimited depth
          }),
        }
      )

      if (!response.ok) {
        const errorData = await response.json().catch(() => ({}))
        throw new Error(errorData.detail || `HTTP ${response.status}`)
      }

      const result = await response.json()
      setLastResult(result)

      // Notify parent component (ServiceMap) about the simulation result
      if (onSimulationResult) {
        onSimulationResult(result)
      }
    } catch (err) {
      setError(`Simulation failed: ${err.message}`)
    } finally {
      setLoading(false)
    }
  }

  function clearSimulation() {
    setLastResult(null)
    if (onSimulationResult) {
      onSimulationResult(null)
    }
  }

  // Count services by severity
  const severityCounts = lastResult
    ? lastResult.affected_services.reduce((acc, svc) => {
        acc[svc.severity] = (acc[svc.severity] || 0) + 1
        return acc
      }, {})
    : {}

  return (
    <div style={{
      border: '1px solid #e5e7eb',
      borderRadius: 8,
      padding: 20,
      marginTop: 24,
      backgroundColor: '#f9fafb',
    }}>
      <h2 style={{ marginTop: 0, marginBottom: 16, fontSize: 20 }}>
        Failure Simulation
      </h2>

      {error && (
        <div style={{
          color: '#dc2626',
          backgroundColor: '#fee2e2',
          padding: 12,
          borderRadius: 6,
          marginBottom: 16,
          fontSize: 14,
        }}>
          <strong>Error:</strong> {error}
        </div>
      )}

      {/* Service selector and simulate button */}
      <div style={{ display: 'flex', gap: 12, alignItems: 'center', marginBottom: 16 }}>
        <label style={{ fontWeight: 500, fontSize: 14 }}>
          Service to simulate:
        </label>
        <select
          value={selectedService}
          onChange={(e) => setSelectedService(e.target.value)}
          disabled={loading || services.length === 0}
          style={{
            padding: '8px 12px',
            borderRadius: 6,
            border: '1px solid #d1d5db',
            fontSize: 14,
            minWidth: 200,
          }}
        >
          {services.map(svc => (
            <option key={svc} value={svc}>{svc}</option>
          ))}
        </select>
        <button
          onClick={runSimulation}
          disabled={loading || !selectedService}
          style={{
            padding: '8px 16px',
            backgroundColor: loading ? '#9ca3af' : '#3b82f6',
            color: 'white',
            border: 'none',
            borderRadius: 6,
            fontSize: 14,
            fontWeight: 600,
            cursor: loading || !selectedService ? 'not-allowed' : 'pointer',
          }}
        >
          {loading ? 'Simulating...' : 'Simulate Failure'}
        </button>
        {lastResult && (
          <button
            onClick={clearSimulation}
            style={{
              padding: '8px 16px',
              backgroundColor: '#6b7280',
              color: 'white',
              border: 'none',
              borderRadius: 6,
              fontSize: 14,
              fontWeight: 600,
              cursor: 'pointer',
            }}
          >
            Clear
          </button>
        )}
      </div>

      {/* Results summary */}
      {lastResult && (
        <div style={{
          backgroundColor: 'white',
          border: '1px solid #e5e7eb',
          borderRadius: 6,
          padding: 16,
        }}>
          <h3 style={{ marginTop: 0, marginBottom: 12, fontSize: 16 }}>
            Simulation Result
          </h3>

          {/* Impact summary text */}
          <p style={{ fontSize: 14, color: '#374151', marginBottom: 16 }}>
            {lastResult.impact_summary}
          </p>

          {/* Severity breakdown */}
          <div style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(4, 1fr)',
            gap: 12,
            marginBottom: 16,
          }}>
            {Object.entries(SEVERITY_LABELS).map(([severity, label]) => {
              const count = severityCounts[severity] || 0
              const color = SEVERITY_COLORS[severity]
              return (
                <div
                  key={severity}
                  style={{
                    padding: 12,
                    borderRadius: 6,
                    border: `2px solid ${color}`,
                    backgroundColor: `${color}10`,
                  }}
                >
                  <div style={{ fontSize: 24, fontWeight: 700, color }}>
                    {count}
                  </div>
                  <div style={{ fontSize: 12, color: '#6b7280', marginTop: 4 }}>
                    {label}
                  </div>
                </div>
              )
            })}
          </div>

          {/* Affected services list */}
          <details style={{ fontSize: 14 }}>
            <summary style={{ cursor: 'pointer', fontWeight: 600, marginBottom: 8 }}>
              Affected Services ({lastResult.total_affected})
            </summary>
            <div style={{
              maxHeight: 200,
              overflowY: 'auto',
              backgroundColor: '#f9fafb',
              padding: 8,
              borderRadius: 4,
            }}>
              {lastResult.affected_services.map((svc, idx) => {
                const color = SEVERITY_COLORS[svc.severity]
                return (
                  <div
                    key={idx}
                    style={{
                      padding: '6px 8px',
                      marginBottom: 4,
                      backgroundColor: 'white',
                      borderRadius: 4,
                      borderLeft: `4px solid ${color}`,
                      fontSize: 13,
                    }}
                  >
                    <strong>{svc.service_name}</strong>
                    <span style={{ color: '#6b7280', marginLeft: 8 }}>
                      depth {svc.depth} • {svc.severity}
                    </span>
                    {svc.incoming_call_count > 0 && (
                      <span style={{ color: '#9ca3af', marginLeft: 8, fontSize: 12 }}>
                        ({svc.incoming_call_count} incoming calls)
                      </span>
                    )}
                  </div>
                )
              })}
            </div>
          </details>

          {/* Metadata footer */}
          <div style={{
            marginTop: 12,
            paddingTop: 12,
            borderTop: '1px solid #e5e7eb',
            fontSize: 12,
            color: '#9ca3af',
          }}>
            Strategy: {lastResult.strategy.toUpperCase()} •
            Max depth reached: {lastResult.max_depth_reached} •
            Graph: {lastResult.graph_node_count} nodes, {lastResult.graph_edge_count} edges •
            Simulated at {new Date(lastResult.simulated_at).toLocaleString()}
          </div>
        </div>
      )}

      {/* Instructions when no result yet */}
      {!lastResult && !error && (
        <p style={{ fontSize: 14, color: '#6b7280', margin: 0 }}>
          Select a service and click "Simulate Failure" to see which services
          would be affected by a cascading failure. The service map above will
          highlight affected nodes by severity.
        </p>
      )}
    </div>
  )
}

export default SimulationPanel
