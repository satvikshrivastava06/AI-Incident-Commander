/**
 * Metrics & Forecasting Panel
 * ============================
 * Displays current metrics and 15-minute ahead forecasts using
 * Prophet, XGBoost, and Temporal Fusion Transformer models.
 * 
 * Features:
 * - Service and metric selection
 * - Multi-model forecasting comparison
 * - SLO threshold visualization
 * - Forecast confidence intervals
 */

import { useState, useEffect } from 'react'

const FORECASTING_ENGINE_URL = 'http://localhost:8010'
const API_KEY = import.meta.env.VITE_API_KEY

const AVAILABLE_METRICS = [
  { id: 'cpu_usage', label: 'CPU Usage', unit: '%', slo: 80 },
  { id: 'memory_usage', label: 'Memory Usage', unit: '%', slo: 85 },
  { id: 'latency_p95', label: 'P95 Latency', unit: 'ms', slo: 500 },
  { id: 'error_rate', label: 'Error Rate', unit: '%', slo: 1 },
  { id: 'request_rate', label: 'Request Rate', unit: 'req/s', slo: null },
]

const SERVICES = [
  'gateway',
  'auth-service',
  'payment-service',
  'inventory-service',
  'recommendation-service',
  'notification-service',
]

const MODEL_COLORS = {
  prophet: '#3b82f6',
  xgboost: '#10b981',
  tft: '#f59e0b',
}

function MetricsPanel() {
  const [selectedService, setSelectedService] = useState('payment-service')
  const [selectedMetric, setSelectedMetric] = useState('cpu_usage')
  const [forecast, setForecast] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)

  async function fetchForecast() {
    setLoading(true)
    setError(null)

    try {
      const response = await fetch(
        `${FORECASTING_ENGINE_URL}/forecast/${selectedService}/${selectedMetric}`,
        {
          headers: { 'X-API-Key': API_KEY },
        }
      )

      if (!response.ok) {
        const errorData = await response.json().catch(() => ({}))
        throw new Error(errorData.detail || `HTTP ${response.status}`)
      }

      const data = await response.json()
      setForecast(data)
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    fetchForecast()
  }, [selectedService, selectedMetric])

  const metric = AVAILABLE_METRICS.find(m => m.id === selectedMetric)

  return (
    <div>
      {/* Controls */}
      <div style={{
        backgroundColor: '#f9fafb',
        border: '1px solid #e5e7eb',
        borderRadius: 12,
        padding: 20,
        marginBottom: 24,
      }}>
        <h2 style={{ margin: '0 0 16px 0', fontSize: 18, fontWeight: 600 }}>
          Metric Forecasting
        </h2>
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr auto', gap: 16, alignItems: 'end' }}>
          <div>
            <label style={{
              display: 'block',
              fontSize: 13,
              fontWeight: 600,
              color: '#374151',
              marginBottom: 6,
            }}>
              Service
            </label>
            <select
              value={selectedService}
              onChange={(e) => setSelectedService(e.target.value)}
              disabled={loading}
              style={{
                width: '100%',
                padding: '10px 14px',
                borderRadius: 8,
                border: '1px solid #d1d5db',
                fontSize: 14,
                backgroundColor: 'white',
              }}
            >
              {SERVICES.map(svc => (
                <option key={svc} value={svc}>{svc}</option>
              ))}
            </select>
          </div>
          <div>
            <label style={{
              display: 'block',
              fontSize: 13,
              fontWeight: 600,
              color: '#374151',
              marginBottom: 6,
            }}>
              Metric
            </label>
            <select
              value={selectedMetric}
              onChange={(e) => setSelectedMetric(e.target.value)}
              disabled={loading}
              style={{
                width: '100%',
                padding: '10px 14px',
                borderRadius: 8,
                border: '1px solid #d1d5db',
                fontSize: 14,
                backgroundColor: 'white',
              }}
            >
              {AVAILABLE_METRICS.map(m => (
                <option key={m.id} value={m.id}>{m.label}</option>
              ))}
            </select>
          </div>
          <button
            onClick={fetchForecast}
            disabled={loading}
            style={{
              padding: '10px 20px',
              backgroundColor: loading ? '#9ca3af' : '#3b82f6',
              color: 'white',
              border: 'none',
              borderRadius: 8,
              fontSize: 14,
              fontWeight: 600,
              cursor: loading ? 'not-allowed' : 'pointer',
            }}
          >
            {loading ? 'Loading...' : 'Refresh'}
          </button>
        </div>
      </div>

      {/* Error Display */}
      {error && (
        <div style={{
          padding: 16,
          backgroundColor: '#fee2e2',
          border: '1px solid #fecaca',
          borderRadius: 8,
          color: '#dc2626',
          marginBottom: 24,
        }}>
          <strong>Error:</strong> {error}
          <div style={{ marginTop: 8, fontSize: 13 }}>
            Make sure the forecasting engine is running on port 8010
          </div>
        </div>
      )}

      {/* Forecast Results */}
      {forecast && (
        <div>
          {/* Model Comparison Cards */}
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 16, marginBottom: 24 }}>
            {['prophet', 'xgboost', 'tft'].map((model) => {
              const modelData = forecast[`${model}_result`]
              if (!modelData) return null

              const breachesSLO = metric.slo && modelData.predicted_value > metric.slo

              return (
                <div
                  key={model}
                  style={{
                    backgroundColor: 'white',
                    border: `2px solid ${MODEL_COLORS[model]}`,
                    borderRadius: 12,
                    padding: 20,
                  }}
                >
                  <div style={{
                    fontSize: 12,
                    fontWeight: 600,
                    textTransform: 'uppercase',
                    color: MODEL_COLORS[model],
                    marginBottom: 12,
                  }}>
                    {model === 'tft' ? 'Temporal Fusion Transformer' : model}
                  </div>
                  <div style={{ fontSize: 32, fontWeight: 700, color: breachesSLO ? '#dc2626' : '#111827' }}>
                    {modelData.predicted_value.toFixed(1)}
                    <span style={{ fontSize: 16, fontWeight: 500, marginLeft: 4 }}>
                      {metric.unit}
                    </span>
                  </div>
                  {metric.slo && (
                    <div style={{
                      marginTop: 8,
                      fontSize: 12,
                      color: breachesSLO ? '#dc2626' : '#10b981',
                      fontWeight: 600,
                    }}>
                      {breachesSLO ? '⚠ Exceeds SLO' : '✓ Within SLO'}
                      <span style={{ marginLeft: 4, color: '#6b7280', fontWeight: 400 }}>
                        (threshold: {metric.slo}{metric.unit})
                      </span>
                    </div>
                  )}
                  {modelData.confidence_interval && (
                    <div style={{
                      marginTop: 12,
                      paddingTop: 12,
                      borderTop: '1px solid #e5e7eb',
                      fontSize: 12,
                      color: '#6b7280',
                    }}>
                      <div>
                        Lower: {modelData.confidence_interval.lower.toFixed(1)}{metric.unit}
                      </div>
                      <div>
                        Upper: {modelData.confidence_interval.upper.toFixed(1)}{metric.unit}
                      </div>
                    </div>
                  )}
                </div>
              )
            })}
          </div>

          {/* Consensus Recommendation */}
          {forecast.consensus && (
            <div style={{
              backgroundColor: '#f9fafb',
              border: '1px solid #e5e7eb',
              borderRadius: 12,
              padding: 20,
            }}>
              <h3 style={{ margin: '0 0 12px 0', fontSize: 16, fontWeight: 600 }}>
                Consensus Forecast
              </h3>
              <div style={{ fontSize: 14, color: '#374151', lineHeight: 1.6 }}>
                <div style={{ marginBottom: 8 }}>
                  <strong>Predicted Value:</strong>{' '}
                  <span style={{ fontSize: 18, fontWeight: 700, color: '#111827' }}>
                    {forecast.consensus.predicted_value.toFixed(1)}{metric.unit}
                  </span>
                </div>
                <div style={{ marginBottom: 8 }}>
                  <strong>Horizon:</strong> {forecast.consensus.forecast_horizon} minutes
                </div>
                <div>
                  <strong>Recommendation:</strong> {forecast.consensus.recommendation}
                </div>
              </div>
            </div>
          )}

          {/* Model Availability Info */}
          <div style={{
            marginTop: 24,
            padding: 16,
            backgroundColor: '#eff6ff',
            border: '1px solid #bfdbfe',
            borderRadius: 8,
            fontSize: 13,
            color: '#1e40af',
          }}>
            <strong>ℹ️ Model Information</strong>
            <div style={{ marginTop: 8, color: '#374151' }}>
              {forecast.prophet_result && '✓ Prophet: Trend/seasonality decomposition'}
              <br />
              {forecast.xgboost_result && '✓ XGBoost: Feature-based regression'}
              <br />
              {forecast.tft_result && '✓ TFT: Attention-based multi-horizon forecasting'}
            </div>
          </div>
        </div>
      )}

      {/* Instructions when no forecast */}
      {!forecast && !loading && !error && (
        <div style={{
          textAlign: 'center',
          padding: 48,
          backgroundColor: '#f9fafb',
          borderRadius: 12,
          border: '1px solid #e5e7eb',
        }}>
          <div style={{ fontSize: 48, marginBottom: 12 }}>📈</div>
          <div style={{ fontSize: 16, fontWeight: 500, color: '#374151', marginBottom: 8 }}>
            Select a service and metric to see forecasts
          </div>
          <div style={{ fontSize: 14, color: '#6b7280' }}>
            Get 15-minute ahead predictions from multiple ML models
          </div>
        </div>
      )}
    </div>
  )
}

export default MetricsPanel
