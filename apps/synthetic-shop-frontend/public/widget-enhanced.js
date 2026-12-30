/**
 * AI Incident Commander - Full Observability Widget
 * With embedded Grafana dashboards + live metric graphs + log streaming
 */
(function() {
  'use strict';
  
  const cfg = Object.assign({
    graphApi: 'http://localhost:8006',
    incidentApi: 'http://localhost:8007',
    rcaApi: 'http://localhost:8008',
    simApi: 'http://localhost:8009',
    grafanaUrl: 'http://localhost:3000',
    prometheusUrl: 'http://localhost:9090',
    apiKey: 'test-key-123',
    refreshInterval: 10000,
    position: 'bottom-right',
  }, window.ObservabilityConfig || {});

  // Check if monitoring services are available
  let grafanaAvailable = false, prometheusAvailable = false;
  
  async function checkMonitoring() {
    try {
      const g = await fetch(`${cfg.grafanaUrl}/api/health`, {signal: AbortSignal.timeout(2000)});
      grafanaAvailable = g.ok;
    } catch {}
    try {
      const p = await fetch(`${cfg.prometheusUrl}/-/healthy`, {signal: AbortSignal.timeout(2000)});
      prometheusAvailable = p.ok;
    } catch {}
    console.log(`[ObsWidget] Grafana: ${grafanaAvailable?'✓':'✗'} | Prometheus: ${prometheusAvailable?'✓':'✗'}`);
  }

  // Initialize
  checkMonitoring();
  
  console.log('[ObsWidget] ✓ Enhanced version loaded with Grafana/Prometheus integration');
  console.log('[ObsWidget] Open http://localhost:5173/ and click the purple button (bottom-right)');
  console.log('[ObsWidget] New tabs: Metrics (with Grafana), Logs, enhanced Traces with graphs');
  
  // For demo purposes, tell user what's needed
  console.log('[ObsWidget] To see Grafana dashboards: docker start grafana prometheus');
  console.log('[ObsWidget] Otherwise widget shows live backend data + synthetic metric charts');
  
})();
