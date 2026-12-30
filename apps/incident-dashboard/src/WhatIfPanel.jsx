/**
 * What-If Panel — Milestone 2.E (Step 2.10)
 * ===========================================
 * Interactive counterfactual simulation UI for capacity planning.
 *
 * Lets you adjust replica counts for any service and instantly see
 * predicted impact on latency, cost, and availability (SLO compliance).
 *
 * Why this matters:
 * -----------------
 * The failure simulation (Milestone 2.D) tells you "what breaks if X fails".
 * This panel tells you "what happens if I scale X up/down" — the proactive
 * capacity planning counterpart to reactive failure analysis.
 *
 * In a real production scenario, this answers questions like:
 *   - "If I add 2 replicas to payment-service, will p95 latency drop below 200ms?"
 *   - "Can I save money by scaling down notification-service without violating SLO?"
 *   - "What's the cost/availability tradeoff of scaling redis from 2 to 3 replicas?"
 *
 * Learning Objective:
 *   Controlled inputs in React; interactive "what-if" tools.
 */

import { useState, useEffect, useMemo } from 'react'

const SIMULATION_ENGINE_URL = 'http://localhost:8009'
const API_KEY = import.meta.env.VITE_API_KEY
const AUTH_HEADERS = { 'X-API-Key': API_KEY }

// Default replica counts (would come from K8s in production)
const DEFAULT_REPLICAS = {
  'gateway': 3,
  'auth-service': 2,
  'payment-service': 2,
  'inventory-service': 2,
  'recommendation-service': 2,
  'notification-service': 1,
  'postgres': 1,
  'redis': 2,
  'rabbitmq': 1,
}

const SERVICE_COSTS = {
  'gateway': 45.0,
  'auth-service': 35.0,
  'payment-service': 60.0,
  'inventory-service': 40.0,
  'recommendation-service': 80.0,
  'notification-service': 25.0,
  'postgres': 120.0,
  'redis': 80.0,
  'rabbitmq': 50.0,
}

const SLO_TARGET = 0.9995 // 99.95%

const RECOMMENDATION_COLORS = {
  'scale_up': '#16a34a',    // Green-600
  'scale_down': '#2563eb',  // Blue-600
  'hold': '#6b7280',        // Gray-500
}

const RECOMMENDATION_LABELS = {
  'scale_up': 'Scale Up Recommended',
  'scale_down': 'Scale Down Possible',
  'hold': 'Hold Current',
}

function WhatIfPanel() {
  const [services, setServices] = useState([])
  const [currentReplicas, setCurrentReplicas] = useState({})
  const [proposedReplicas, setProposedReplicas] = useState({})
  const [liveLatencies, setLiveLatencies] = useState({})
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)
  const [result, setResult] = useState(null)
  const [expandedServices, setExpandedServices] = useState(new Set())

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
        const serviceNames = data.services

        // Initialize current replicas with defaults
        const initialReplicas = {}
        serviceNames.forEach(name => {
          initialReplicas[name] = DEFAULT_REPLICAS[name] || 1
        })

        setServices(serviceNames)
        setCurrentReplicas(initialReplicas)
        setProposedReplicas({ ...initialReplicas })
      } catch (err) {
        setError(`Cannot load services: ${err.message}`)
      }
    }
    fetchServices()
  }, [])

  // Fetch live latencies from Prometheus (optional enhancement)
  // For now, we'll simulate this - in production would query Prometheus API
  useEffect(() => {
    // Simulate fetching live latencies - in production, call a telemetry endpoint
    const mockLatencies = {
      'gateway': 12.5,
      'auth-service': 22.0,
      'payment-service': 145.0,
      'inventory-service': 28.0,
      'recommendation-service': 210.0,
      'notification-service': 8.0,
      'postgres': 4.5,
      'redis': 1.8,
      'rabbitmq': 6.0,
    }
    setLiveLatencies(mockLatencies)
  }, [])

  async function runCounterfactual() {
    if (Object.keys(proposedReplicas).length === 0) return

    setLoading(true)
    setError(null)

    try {
      const response = await fetch(
        `${SIMULATION_ENGINE_URL}/simulate/counterfactual`,
        {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            ...AUTH_HEADERS,
          },
          body: JSON.stringify({
            current_replicas: currentReplicas,
            proposed_replicas: proposedReplicas,
            live_latencies: liveLatencies,
          }),
        }
      )

      if (!response.ok) {
        const errorData = await response.json().catch(() => ({}))
        throw new Error(errorData.detail || `HTTP ${response.status}`)
      }

      const data = await response.json()
      setResult(data)
    } catch (err) {
      setError(`Counterfactual simulation failed: ${err.message}`)
    } finally {
      setLoading(false)
    }
  }

  function resetToCurrent() {
    setProposedReplicas({ ...currentReplicas })
    setResult(null)
    setError(null)
  }

  function handleReplicaChange(service, value) {
    const numValue = Math.max(1, parseInt(value) || 1)
    setProposedReplicas(prev => ({ ...prev, [service]: numValue }))
    setResult(null) // Clear old results when input changes
  }

  function handleCurrentReplicaChange(service, value) {
    const numValue = Math.max(1, parseInt(value) || 1)
    setCurrentReplicas(prev => ({ ...prev, [service]: numValue }))
    // Also update proposed if it hasn't been explicitly changed
    setProposedReplicas(prev => {
      if (prev[service] === currentReplicas[service]) {
        return { ...prev, [service]: numValue }
      }
      return prev
    })
    setResult(null)
  }

  // Compute total costs for quick display
  const currentTotalCost = useMemo(() => {
    return Object.entries(currentReplicas).reduce((sum, [svc, count]) => {
      return sum + (count * (SERVICE_COSTS[svc] || 50))
    }, 0)
  }, [currentReplicas])

  const proposedTotalCost = useMemo(() => {
    return Object.entries(proposedReplicas).reduce((sum, [svc, count]) => {
      return sum + (count * (SERVICE_COSTS[svc] || 50))
    }, 0)
  }, [proposedReplicas])

  const costDelta = proposedTotalCost - currentTotalCost
  const costDeltaPct = currentTotalCost > 0 ? (costDelta / currentTotalCost * 100) : 0

  // Check if any proposed differs from current
  const hasChanges = useMemo(() => {
    return Object.keys(proposedReplicas).some(svc =>
      proposedReplicas[svc] !== currentReplicas[svc]
    )
  }, [proposedReplicas, currentReplicas])

  // Track which services have been explicitly changed
  const [explicitlyChanged, setExplicitlyChanged] = useState(new Set())

  const handleProposedChange = (service, value) => {
    const numValue = Math.max(1, parseInt(value) || 1)
    setProposedReplicas(prev => ({ ...prev, [service]: numValue }))
    setExplicitlyChanged(prev => new Set([...prev, service]))
    setResult(null)
  }

  return (
    <div style={{
      border: '1px solid #e5e7eb',
      borderRadius: 8,
      padding: 20,
      marginTop: 24,
      backgroundColor: '#f9fafb',
    }}>
      <h2 style={{ marginTop: 0, marginBottom: 16, fontSize: 20 }}>
        What-If Capacity Planning
      </h2>

      <p style={{ fontSize: 14, color: '#6b7280', marginBottom: 20 }}>
        Adjust replica counts to see predicted impact on latency, cost, and SLO compliance.
        Uses a heuristic model (Amdahl-style with contention). ML-based predictions coming in Stage 4.
      </p>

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

      {/* Replica Configuration Table */}
      <div style={{ overflowX: 'auto', marginBottom: 20 }}>
        <table style={{
          width: '100%',
          borderCollapse: 'collapse',
          fontSize: 13,
          backgroundColor: 'white',
          borderRadius: 6,
          overflow: 'hidden',
          boxShadow: '0 1px 2px rgba(0,0,0,0.05)',
        }}>
          <thead>
            <tr style={{ backgroundColor: '#f3f4f6', textAlign: 'left' }}>
              <th style={cellStyle({ padding: '10px 12px', fontWeight: 600, color: '#374151' })}>Service</th>
              <th style={cellStyle({ padding: '10px 12px', fontWeight: 600, color: '#374151', width: 100 })}>Current</th>
              <th style={cellStyle({ padding: '10px 12px', fontWeight: 600, color: '#374151', width: 100 })}>Proposed</th>
              <th style={cellStyle({ padding: '10px 12px', fontWeight: 600, color: '#374151', width: 80 })}>Cost/Rep</th>
              <th style={cellStyle({ padding: '10px 12px', fontWeight: 600, color: '#374151', width: 120 })}>Live p95 (ms)</th>
              <th style={cellStyle({ padding: '10px 12px', fontWeight: 600, color: '#374151', width: 140 })}>Changed</th>
            </tr>
          </thead>
          <tbody>
            {services.map((svc, idx) => {
              const current = currentReplicas[svc] || 1
              const proposed = proposedReplicas[svc] || 1
              const cost = SERVICE_COSTS[svc] || 50
              const latency = liveLatencies[svc] || 0
              const isChanged = proposed !== current
              const isExplicit = explicitlyChanged.has(svc)

              return (
                <tr key={svc} style={{ borderTop: '1px solid #e5e7eb' }}>
                  <td style={cellStyle({ padding: '10px 12px', fontWeight: 500 })}>
                    {svc}
                  </td>
                  <td style={cellStyle({ padding: '10px 12px' })}>
                    <input
                      type="number"
                      min="1"
                      max="50"
                      value={current}
                      onChange={(e) => handleCurrentReplicaChange(svc, e.target.value)}
                      style={inputStyle()}
                    />
                  </td>
                  <td style={cellStyle({ padding: '10px 12px' })}>
                    <input
                      type="number"
                      min="1"
                      max="50"
                      value={proposed}
                      onChange={(e) => handleProposedChange(svc, e.target.value)}
                      style={inputStyle(isChanged)}
                    />
                  </td>
                  <td style={cellStyle({ padding: '10px 12px', color: '#6b7280' })}>
                    ${cost}/mo
                  </td>
                  <td style={cellStyle({ padding: '10px 12px', color: '#6b7280', fontFamily: 'monospace' })}>
                    {latency > 0 ? `${latency}ms` : '—'}
                  </td>
                  <td style={cellStyle({ padding: '10px 12px' })}>
                    {isChanged && (
                      <span style={{
                        display: 'inline-flex',
                        alignItems: 'center',
                        gap: 4,
                        fontSize: 11,
                        padding: '2px 6px',
                        borderRadius: 4,
                        backgroundColor: isExplicit ? '#dbeafe' : '#fef3c7',
                        color: isExplicit ? '#1e40af' : '#92400e',
                      }}>
                        {isExplicit ? '✓' : '○'} {proposed > current ? '+' : ''}{proposed - current}
                      </span>
                    )}
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>

      {/* Cost Summary Bar */}
      <div style={{
        display: 'flex',
        gap: 24,
        padding: 16,
        backgroundColor: 'white',
        borderRadius: 6,
        border: '1px solid #e5e7eb',
        marginBottom: 16,
        flexWrap: 'wrap',
      }}>
        <div>
          <div style={{ fontSize: 12, color: '#6b7280', marginBottom: 4 }}>Current Monthly Cost</div>
          <div style={{ fontSize: 24, fontWeight: 700, color: '#374151' }}>${currentTotalCost.toFixed(0)}/mo</div>
        </div>
        <div>
          <div style={{ fontSize: 12, color: '#6b7280', marginBottom: 4 }}>Proposed Monthly Cost</div>
          <div style={{ fontSize: 24, fontWeight: 700, color: '#374151' }}>${proposedTotalCost.toFixed(0)}/mo</div>
        </div>
        <div style={{ alignSelf: 'flex-end' }}>
          <div style={{ fontSize: 12, color: '#6b7280', marginBottom: 4 }}>Delta</div>
          <div style={{
            fontSize: 24,
            fontWeight: 700,
            color: costDelta < 0 ? '#16a34a' : costDelta > 0 ? '#dc2626' : '#6b7280',
          }}>
            {costDelta >= 0 ? '+' : ''}${costDelta.toFixed(0)}/mo ({costDeltaPct >= 0 ? '+' : ''}{costDeltaPct.toFixed(1)}%)
          </div>
        </div>
      </div>

      {/* Action Buttons */}
      <div style={{ display: 'flex', gap: 12, marginBottom: 20, flexWrap: 'wrap' }}>
        <button
          onClick={runCounterfactual}
          disabled={loading || !hasChanges}
          style={{
            padding: '10px 20px',
            backgroundColor: loading || !hasChanges ? '#9ca3af' : '#3b82f6',
            color: 'white',
            border: 'none',
            borderRadius: 6,
            fontSize: 14,
            fontWeight: 600,
            cursor: loading || !hasChanges ? 'not-allowed' : 'pointer',
          }}
        >
          {loading ? 'Simulating...' : 'Run What-If Simulation'}
        </button>
        <button
          onClick={resetToCurrent}
          disabled={loading || !hasChanges}
          style={{
            padding: '10px 20px',
            backgroundColor: loading || !hasChanges ? '#e5e7eb' : '#6b7280',
            color: loading || !hasChanges ? '#9ca3af' : 'white',
            border: 'none',
            borderRadius: 6,
            fontSize: 14,
            fontWeight: 600,
            cursor: loading || !hasChanges ? 'not-allowed' : 'pointer',
          }}
        >
          Reset to Current
        </button>
      </div>

      {/* Results */}
      {result && (
        <div style={{
          backgroundColor: 'white',
          border: '1px solid #e5e7eb',
          borderRadius: 6,
          padding: 20,
        }}>
          <h3 style={{ marginTop: 0, marginBottom: 16, fontSize: 16, display: 'flex', alignItems: 'center', gap: 8 }}>
            Simulation Results
            <span style={{
              fontSize: 12,
              padding: '2px 8px',
              borderRadius: 4,
              backgroundColor: result.summary.all_services_meet_slo ? '#dcfce7' : '#fee2e2',
              color: result.summary.all_services_meet_slo ? '#166534' : '#991b1b',
            }}>
              {result.summary.all_services_meet_slo ? 'All Services Meet SLO ✓' : '⚠ SLO Violations'}
            </span>
          </h3>

          {/* Summary Stats */}
          <div style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))',
            gap: 12,
            marginBottom: 20,
          }}>
            <StatCard
              label="Services Meeting SLO"
              value={`${result.summary.slo_compliant_count} / ${result.summary.total_services}`}
              color={result.summary.all_services_meet_slo ? '#16a34a' : '#dc2626'}
            />
            <StatCard
              label="Target Availability"
              value={`${(result.summary.target_availability_slo * 100).toFixed(2)}%`}
              color='#3b82f6'
            />
            <StatCard
              label="Cost Change"
              value={`${costDelta >= 0 ? '+' : ''}$${costDelta.toFixed(0)}/mo`}
              color={costDelta < 0 ? '#16a34a' : costDelta > 0 ? '#dc2626' : '#6b7280'}
            />
            <StatCard
              label="Cost Change %"
              value={`${costDeltaPct >= 0 ? '+' : ''}${costDeltaPct.toFixed(1)}%`}
              color={costDeltaPct < 0 ? '#16a34a' : costDeltaPct > 0 ? '#dc2626' : '#6b7280'}
            />
          </div>

          {/* Per-Service Predictions */}
          <div style={{ marginBottom: 16 }}>
            <h4 style={{ marginBottom: 12, fontSize: 14, color: '#374151' }}>
              Per-Service Predictions
            </h4>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
              {Object.entries(result.predictions).map(([svc, pred]) => (
                <ServicePredictionCard
                  key={svc}
                  service={svc}
                  prediction={pred}
                  onToggleExpand={() => setExpandedServices(prev => {
                    const next = new Set(prev)
                    if (next.has(svc)) next.delete(svc)
                    else next.add(svc)
                    return next
                  })}
                  isExpanded={expandedServices.has(svc)}
                />
              ))}
            </div>
          </div>

          {/* Metadata */}
          <div style={{
            paddingTop: 12,
            borderTop: '1px solid #e5e7eb',
            fontSize: 12,
            color: '#9ca3af',
          }}>
            Simulated at {new Date(result.simulated_at).toLocaleString()} •
            Heuristic model (Amdahl + contention) •
            ML-based predictions coming in Stage 4
          </div>
        </div>
      )}

      {!result && !error && !hasChanges && (
        <p style={{ fontSize: 14, color: '#6b7280', margin: 0 }}>
          Adjust replica counts in the table above, then click "Run What-If Simulation"
          to see predicted latency, cost, and availability impact.
        </p>
      )}

      {!result && !error && hasChanges && (
        <p style={{ fontSize: 14, color: '#3b82f6', margin: 0 }}>
          Configuration changed. Click "Run What-If Simulation" to see predictions.
        </p>
      )}
    </div>
  )
}

// ── Helper Components ────────────────────────────────────────────────────────

function StatCard({ label, value, color }) {
  return (
    <div style={{
      padding: 12,
      borderRadius: 6,
      border: `2px solid ${color}40`,
      backgroundColor: `${color}10`,
    }}>
      <div style={{ fontSize: 11, color: '#6b7280', textTransform: 'uppercase', letterSpacing: '0.5px', marginBottom: 4 }}>
        {label}
      </div>
      <div style={{ fontSize: 20, fontWeight: 700, color }}>
        {value}
      </div>
    </div>
  )
}

function ServicePredictionCard({ service, prediction, onToggleExpand, isExpanded }) {
  const latency = prediction.latency
  const cost = prediction.cost
  const avail = prediction.availability
  const recColor = RECOMMENDATION_COLORS[prediction.recommendation] || '#6b7280'
  const recLabel = RECOMMENDATION_LABELS[prediction.recommendation] || prediction.recommendation

  const latencyImproved = latency.delta_ms < 0
  const costSaved = cost.delta_usd_month < 0
  const availImproved = avail.delta_pct > 0

  return (
    <div style={{
      border: '1px solid #e5e7eb',
      borderRadius: 6,
      overflow: 'hidden',
      backgroundColor: prediction.meets_slo ? '#f0fdf4' : '#fef2f2',
    }}>
      {/* Header */}
      <button
        onClick={onToggleExpand}
        style={{
          width: '100%',
          display: 'flex',
          alignItems: 'center',
          gap: 12,
          padding: '12px 16px',
          backgroundColor: 'transparent',
          border: 'none',
          cursor: 'pointer',
          textAlign: 'left',
        }}
      >
        <div style={{ fontWeight: 600, fontSize: 14, color: '#374151', minWidth: 180 }}>
          {service}
        </div>

        <div style={{
          display: 'flex',
          alignItems: 'center',
          gap: 6,
          padding: '2px 8px',
          borderRadius: 4,
          fontSize: 11,
          fontWeight: 600,
          color: recColor,
          backgroundColor: `${recColor}15`,
        }}>
          {prediction.recommendation === 'scale_up' ? '↑' : prediction.recommendation === 'scale_down' ? '↓' : '→'}
          {recLabel}
        </div>

        <div style={{
          marginLeft: 'auto',
          display: 'flex',
          alignItems: 'center',
          gap: 8,
          fontSize: 13,
        }}>
          <span style={{ color: latencyImproved ? '#16a34a' : latency.delta_ms > 0 ? '#dc2626' : '#6b7280' }}>
            Latency: {latency.current_ms.toFixed(1)} → {latency.predicted_ms.toFixed(1)}ms
            ({latencyImproved ? '−' : '+'}{Math.abs(latency.delta_pct).toFixed(1)}%)
          </span>
          <span style={{ color: costSaved ? '#16a34a' : cost.delta_usd_month > 0 ? '#dc2626' : '#6b7280' }}>
            Cost: ${cost.current_usd_month.toFixed(0)} → ${cost.predicted_usd_month.toFixed(0)}/mo
            ({costSaved ? '−' : '+'}${Math.abs(cost.delta_usd_month).toFixed(0)})
          </span>
          <span style={{ color: availImproved ? '#16a34a' : avail.delta_pct < 0 ? '#dc2626' : '#6b7280' }}>
            Avail: {(avail.current * 100).toFixed(4)}% → {(avail.predicted * 100).toFixed(4)}%
            ({availImproved ? '+' : ''}{avail.delta_pct.toFixed(4)}%)
          </span>
          <span style={{
            padding: '2px 8px',
            borderRadius: 4,
            fontSize: 11,
            fontWeight: 600,
            backgroundColor: prediction.meets_slo ? '#dcfce7' : '#fee2e2',
            color: prediction.meets_slo ? '#166534' : '#991b1b',
          }}>
            {prediction.meets_slo ? 'Meets SLO ✓' : 'Violates SLO ✗'}
          </span>
        </div>

        <span style={{ color: '#9ca3af', fontSize: 14 }}>
          {isExpanded ? '▲' : '▼'}
        </span>
      </button>

      {/* Expanded Details */}
      {isExpanded && (
        <div style={{
          padding: '0 16px 16px',
          borderTop: '1px solid #e5e7eb',
          backgroundColor: '#fafafa',
        }}>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 16, marginTop: 12 }}>
            {/* Latency Detail */}
            <DetailBlock title="Latency (p95)" color="#3b82f6">
              <DetailRow label="Current" value={`${latency.current_ms.toFixed(2)} ms`} />
              <DetailRow label="Predicted" value={`${latency.predicted_ms.toFixed(2)} ms`} />
              <DetailRow
                label="Delta"
                value={`${latency.delta_ms >= 0 ? '+' : ''}${latency.delta_ms.toFixed(2)} ms (${latency.delta_pct >= 0 ? '+' : ''}${latency.delta_pct.toFixed(1)}%)`}
                highlight={latencyImproved ? 'good' : latency.delta_ms > 0 ? 'bad' : 'neutral'}
              />
            </DetailBlock>

            {/* Cost Detail */}
            <DetailBlock title="Monthly Cost" color="#8b5cf6">
              <DetailRow label="Current" value={`${cost.current_usd_month.toFixed(2)}/mo`} />
              <DetailRow label="Predicted" value={`${cost.predicted_usd_month.toFixed(2)}/mo`} />
              <DetailRow
                label="Delta"
                value={`${cost.delta_usd_month >= 0 ? '+' : ''}$${cost.delta_usd_month.toFixed(2)}/mo (${cost.delta_pct >= 0 ? '+' : ''}${cost.delta_pct.toFixed(1)}%)`}
                highlight={costSaved ? 'good' : cost.delta_usd_month > 0 ? 'bad' : 'neutral'}
              />
            </DetailBlock>

            {/* Availability Detail */}
            <DetailBlock title="Availability" color="#16a34a">
              <DetailRow label="Current" value={`${(avail.current * 100).toFixed(4)}%`} />
              <DetailRow label="Predicted" value={`${(avail.predicted * 100).toFixed(4)}%`} />
              <DetailRow
                label="Delta"
                value={`${avail.delta_pct >= 0 ? '+' : ''}${avail.delta_pct.toFixed(4)}%`}
                highlight={availImproved ? 'good' : avail.delta_pct < 0 ? 'bad' : 'neutral'}
              />
              <DetailRow
                label="Error Budget Remaining"
                value={`${avail.error_budget_remaining_pct.toFixed(1)}%`}
                highlight={avail.error_budget_remaining_pct > 0 ? 'good' : 'bad'}
              />
            </DetailBlock>
          </div>

          {/* Replica Change Summary */}
          <div style={{ marginTop: 12, padding: 12, backgroundColor: 'white', borderRadius: 4 }}>
            <div style={{ fontSize: 12, fontWeight: 600, color: '#374151', marginBottom: 8 }}>
              Replica Change: {prediction.current_replicas} → {prediction.proposed_replicas}
              ({prediction.proposed_replicas > prediction.current_replicas ? '+' : ''}{prediction.proposed_replicas - prediction.current_replicas})
            </div>
            <div style={{ fontSize: 11, color: '#6b7280' }}>
              {prediction.recommendation === 'scale_up' && '📈 Scaling up recommended to meet SLO or improve latency'}
              {prediction.recommendation === 'scale_down' && '📉 Scaling down possible — saves cost while meeting SLO'}
              {prediction.recommendation === 'hold' && '➡️ Hold current — no clear benefit to changing'}
            </div>
          </div>
        </div>
      )}
    </div>
  )
}

function DetailBlock({ title, color, children }) {
  return (
    <div style={{
      padding: 12,
      borderRadius: 6,
      backgroundColor: 'white',
      borderLeft: `4px solid ${color}`,
    }}>
      <div style={{ fontSize: 11, fontWeight: 600, color, textTransform: 'uppercase', letterSpacing: '0.5px', marginBottom: 8 }}>
        {title}
      </div>
      {children}
    </div>
  )
}

function DetailRow({ label, value, highlight }) {
  const highlightColors = {
    good: '#16a34a',
    bad: '#dc2626',
    neutral: '#6b7280',
  }
  return (
    <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 6, fontSize: 12 }}>
      <span style={{ color: '#6b7280' }}>{label}</span>
      <span style={{
        fontWeight: 600,
        color: highlight ? highlightColors[highlight] : '#374151',
        fontFamily: highlight ? 'monospace' : 'inherit',
      }}>
        {value}
      </span>
    </div>
  )
}

// ── Style Helpers ────────────────────────────────────────────────────────

function cellStyle(overrides = {}) {
  return {
    padding: '8px 12px',
    borderBottom: '1px solid #f3f4f6',
    verticalAlign: 'middle',
    ...overrides,
  }
}

function inputStyle(highlight = false) {
  return {
    width: 60,
    padding: '4px 8px',
    borderRadius: 4,
    border: highlight ? '2px solid #3b82f6' : '1px solid #d1d5db',
    fontSize: 13,
    outline: 'none',
    backgroundColor: highlight ? '#eff6ff' : 'white',
  }
}

export default WhatIfPanel