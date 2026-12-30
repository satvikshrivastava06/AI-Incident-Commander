/**
 * AI Incident Commander - Observability Widget with Grafana & Prometheus
 * Pure vanilla JS, no build step, no React conflict.
 * Drop this single file into any website.
 */
(function () {
  'use strict';

  const cfg = Object.assign({
    graphApi:       'http://localhost:8006',
    incidentApi:    'http://localhost:8007',
    rcaApi:         'http://localhost:8008',
    simApi:         'http://localhost:8009',
    grafanaUrl:     'http://localhost:3000',
    prometheusUrl:  'http://localhost:9090',
    lokiUrl:        'http://localhost:3100',
    tempoUrl:       'http://localhost:3200',
    apiKey:         'test-key-123',
    refreshInterval: 10000,
    position:       'bottom-right',
  }, window.ObservabilityConfig || {});

  const H = (tag, attrs, ...children) => {
    const el = document.createElement(tag);
    Object.entries(attrs || {}).forEach(([k, v]) => {
      if (k === 'style' && typeof v === 'object') Object.assign(el.style, v);
      else if (k.startsWith('on')) el.addEventListener(k.slice(2).toLowerCase(), v);
      else el.setAttribute(k, v);
    });
    children.flat().forEach(c => c != null && el.appendChild(typeof c === 'string' ? document.createTextNode(c) : c));
    return el;
  };

  const css = `
    #obs-panel * { box-sizing: border-box; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; }
    #obs-fab { position:fixed; bottom:24px; right:24px; width:54px; height:54px; border-radius:50%;
      background:linear-gradient(135deg,#6366f1,#8b5cf6); border:none; cursor:pointer;
      box-shadow:0 4px 24px rgba(99,102,241,0.5); z-index:2147483647; display:flex;
      align-items:center; justify-content:center; color:#fff; transition:transform .2s; }
    #obs-fab:hover { transform:scale(1.1); }
    #obs-badge { position:absolute; top:-4px; right:-4px; background:#ef4444; color:#fff;
      font-size:10px; font-weight:700; border-radius:50%; width:18px; height:18px;
      display:flex; align-items:center; justify-content:center; }
    #obs-panel { position:fixed; bottom:16px; right:16px; width:min(840px,95vw);
      height:min(680px,90vh); background:#fff; border-radius:16px; box-shadow:0 20px 60px rgba(0,0,0,.2);
      border:1px solid #e5e7eb; z-index:2147483646; display:flex; flex-direction:column; overflow:hidden; }
    #obs-panel.dark { background:#111827; border-color:#374151; color:#f9fafb; }
    .obs-header { display:flex; align-items:center; gap:10px; padding:10px 16px;
      border-bottom:1px solid #e5e7eb; flex-wrap:wrap; background:#fff; }
    .dark .obs-header { background:#1f2937; border-color:#374151; }
    .obs-signals { display:flex; gap:8px; flex:1; }
    .obs-sig { padding:4px 12px; border-radius:8px; background:#f3f4f6; border:1px solid #e5e7eb; text-align:center; min-width:90px; }
    .dark .obs-sig { background:#374151; border-color:#4b5563; }
    .obs-sig-label { font-size:10px; color:#6b7280; font-weight:500; }
    .obs-sig-value { font-size:17px; font-weight:800; color:#111827; }
    .dark .obs-sig-value { color:#f9fafb; }
    .obs-sig-value.warn { color:#ef4444; }
    .obs-controls { display:flex; gap:6px; }
    .obs-btn { padding:5px 10px; border:1px solid #d1d5db; border-radius:6px; cursor:pointer;
      font-size:12px; background:transparent; color:#374151; }
    .dark .obs-btn { border-color:#4b5563; color:#d1d5db; }
    .obs-btn:hover { background:#f3f4f6; }
    .dark .obs-btn:hover { background:#374151; }
    .obs-tabs { display:flex; padding:0 12px; border-bottom:1px solid #e5e7eb; background:#f9fafb; overflow-x:auto; }
    .dark .obs-tabs { border-color:#374151; background:#1f2937; }
    .obs-tab { padding:9px 14px; border:none; border-bottom:2px solid transparent; cursor:pointer;
      font-size:13px; font-weight:500; color:#6b7280; background:transparent; white-space:nowrap; }
    .obs-tab.active { color:#6366f1; border-bottom-color:#6366f1; }
    .dark .obs-tab { color:#9ca3af; }
    .dark .obs-tab.active { color:#818cf8; border-bottom-color:#818cf8; }
    .obs-content { flex:1; overflow-y:auto; padding:16px; }
    .obs-card { background:#fff; border:1px solid #e5e7eb; border-radius:8px; padding:12px 14px; margin-bottom:8px; }
    .dark .obs-card { background:#1f2937; border-color:#374151; }
    .obs-row { display:flex; align-items:center; gap:10px; }
    .obs-dot { width:10px; height:10px; border-radius:50%; flex-shrink:0; }
    .obs-title { font-weight:700; font-size:14px; color:#111827; }
    .dark .obs-title { color:#f9fafb; }
    .obs-sub { font-size:12px; color:#6b7280; margin-top:2px; }
    .obs-bar-wrap { height:10px; background:#f3f4f6; border-radius:4px; overflow:hidden; margin:6px 0; }
    .dark .obs-bar-wrap { background:#374151; }
    .obs-bar { height:100%; border-radius:4px; }
    .obs-sev { font-size:11px; font-weight:700; text-transform:uppercase; padding:2px 7px; border-radius:4px; }
    .obs-node { cursor:pointer; }
    .obs-node circle { transition:r .15s; }
    .obs-node:hover circle { r:30; }
    .obs-empty { text-align:center; padding:48px 16px; color:#6b7280; }
    .obs-rca-btn { padding:7px 14px; background:#6366f1; color:#fff; border:none; border-radius:7px;
      cursor:pointer; font-size:13px; font-weight:600; margin-top:10px; }
    .obs-rca-btn:disabled { opacity:.6; cursor:not-allowed; }
    .obs-expand { border-top:1px solid #e5e7eb; padding-top:12px; margin-top:10px; }
    .dark .obs-expand { border-color:#374151; }
    .obs-logo { font-weight:800; font-size:14px; color:#6366f1; }
    .dark .obs-logo { color:#818cf8; }
    .obs-pulse { font-size:11px; color:#6b7280; }
    .obs-iframe { width:100%; height:520px; border:1px solid #e5e7eb; border-radius:8px; }
    .dark .obs-iframe { border-color:#374151; }
    .obs-metric-grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(280px,1fr)); gap:12px; }
    .obs-chart { background:#fff; border:1px solid #e5e7eb; border-radius:8px; padding:14px; }
    .dark .obs-chart { background:#1f2937; border-color:#374151; }
    .obs-chart canvas { width:100%; height:180px; }
  `;

  const style = document.createElement('style');
  style.textContent = css;
  document.head.appendChild(style);

  // State
  let dark = false, activeTab = 'topology', open = false;
  let graph = { nodes: [], edges: [] };
  let incidents = [], blastData = null, selSvc = null;
  let lastFetch = null, fetchTimer = null;
  let metricsData = {};

  // ── API helpers ──────────────────────────────────────────────────────────
  async function apiFetch(url) {
    try {
      const r = await fetch(url, { headers: { 'X-API-Key': cfg.apiKey } });
      if (!r.ok) return null;
      return r.json();
    } catch { return null; }
  }

  async function fetchAll() {
    const [g, inc] = await Promise.all([
      apiFetch(`${cfg.graphApi}/graph`),
      apiFetch(`${cfg.incidentApi}/incidents`),
    ]);
    if (g)   { graph = g; }
    if (inc) { incidents = inc; }
    lastFetch = new Date();
    if (open) renderPanel();
  }

  async function fetchPrometheusMetrics() {
    // Fetch key metrics from Prometheus
    const queries = [
      { name: 'cpu', query: 'rate(process_cpu_seconds_total[5m])' },
      { name: 'memory', query: 'process_resident_memory_bytes / 1024 / 1024' },
      { name: 'requests', query: 'rate(http_requests_total[5m])' },
      { name: 'errors', query: 'rate(http_requests_total{status=~"5.."}[5m])' },
    ];

    for (const q of queries) {
      const url = `${cfg.prometheusUrl}/api/v1/query?query=${encodeURIComponent(q.query)}`;
      const data = await apiFetch(url);
      if (data?.data?.result) {
        metricsData[q.name] = data.data.result;
      }
    }
  }

  // ── Colour helpers ───────────────────────────────────────────────────────
  const latCol  = ms => ms > 300 ? '#ef4444' : ms > 100 ? '#f59e0b' : '#10b981';
  const sevCol  = s  => ({ critical:'#ef4444', high:'#f97316', medium:'#f59e0b', low:'#3b82f6' }[s] || '#6b7280');

  // ── Build FAB ────────────────────────────────────────────────────────────
  const fab = H('button', { id:'obs-fab', title:'Open Observability Dashboard' },
    H('svg', { width:'22', height:'22', viewBox:'0 0 24 24', fill:'none',
      stroke:'currentColor', 'stroke-width':'2.2', 'stroke-linecap':'round' },
      H('circle', { cx:'12', cy:'12', r:'3' }),
      H('path', { d:'M12 2v3m0 14v3M2 12h3m14 0h3m-3.6-6.4-2.1 2.1M7.7 16.3l-2.1 2.1m0-12.8 2.1 2.1m8.6 8.6 2.1 2.1' })
    )
  );
  const fabBadge = H('span', { id:'obs-badge' }, '0');
  fab.appendChild(fabBadge);
  fab.addEventListener('click', () => { open = true; fetchAll(); showPanel(); });

  // ── Build Panel ──────────────────────────────────────────────────────────
  let panel = null;

  function showPanel() {
    if (panel) panel.remove();
    panel = buildPanel();
    document.body.appendChild(panel);
  }

  function buildPanel() {
    const p = H('div', { id:'obs-panel', class: dark ? 'dark' : '' });

    // Header
    const signals = buildSignals();
    const header = H('div', { class:'obs-header' },
      H('span', { class:'obs-logo' }, '⬡ AI Incident Commander'),
      H('div', { class:'obs-signals' }, ...signals),
      H('div', { class:'obs-controls' },
        H('button', { class:'obs-btn', onclick: () => { dark=!dark; showPanel(); } }, dark?'☀️':'🌙'),
        H('button', { class:'obs-btn', onclick: fetchAll }, '⟳'),
        H('button', { class:'obs-btn', onclick: closePanel }, '✕'),
      )
    );
    p.appendChild(header);

    // Pulse line
    if (lastFetch) {
      header.appendChild(H('span', { class:'obs-pulse' }, `↻ ${lastFetch.toLocaleTimeString()}`));
    }

    // Tabs - now includes Grafana & Metrics
    const tabs = H('div', { class:'obs-tabs' });
    [
      ['topology','🗺️ Service Map'],
      ['incidents','🚨 Incidents'],
      ['grafana','📊 Dashboards'],
      ['metrics','📈 Metrics'],
      ['traces','🔍 Traces'],
      ['blast','💥 Blast']
    ].forEach(([id, label]) => {
      const t = H('button', { class: `obs-tab${activeTab===id?' active':''}`,
        onclick: () => { activeTab = id; if(id==='metrics') fetchPrometheusMetrics(); showPanel(); }
      }, label);
      if (id === 'incidents' && incidents.filter(i=>i.status==='open').length > 0) {
        t.appendChild(H('span', { style:{
          marginLeft:'4px', background:'#ef4444', color:'#fff', fontSize:'10px',
          borderRadius:'10px', padding:'1px 5px', fontWeight:'700'
        }}, String(incidents.filter(i=>i.status==='open').length)));
      }
      tabs.appendChild(t);
    });
    p.appendChild(tabs);

    // Content
    const content = H('div', { class:'obs-content' });
    if      (activeTab === 'topology')  buildTopology(content);
    else if (activeTab === 'incidents') buildIncidents(content);
    else if (activeTab === 'grafana')   buildGrafana(content);
    else if (activeTab === 'metrics')   buildMetrics(content);
    else if (activeTab === 'traces')    buildTraces(content);
    else if (activeTab === 'blast')     buildBlast(content);
    p.appendChild(content);

    return p;
  }

  function buildSignals() {
    const edges = graph.edges || [];
    const maxLat = edges.length ? Math.max(...edges.map(e => e.avg_latency_ms||0)) : 0;
    const totalCalls = edges.reduce((s,e) => s + (e.call_count||0), 0);
    const openInc = incidents.filter(i=>i.status==='open');
    const crit = openInc.filter(i=>i.severity==='critical'||i.severity==='high').length;

    return [
      { label:'Max Latency',    value: maxLat  ? `${maxLat.toFixed(0)}ms` : '—',       warn: maxLat>300 },
      { label:'Total Calls',    value: totalCalls || '—',                                warn: false },
      { label:'Open Incidents', value: openInc.length,                                  warn: openInc.length>0 },
      { label:'Critical/High',  value: crit,                                             warn: crit>0 },
    ].map(s => H('div', { class:'obs-sig' },
      H('div', { class:'obs-sig-label' }, s.label),
      H('div', { class:`obs-sig-value${s.warn?' warn':''}` }, String(s.value))
    ));
  }

  function closePanel() {
    open = false;
    if (panel) { panel.remove(); panel = null; }
  }

  function renderPanel() { if (open) showPanel(); }

  // ── Grafana Tab ──────────────────────────────────────────────────────────
  function buildGrafana(container) {
    container.appendChild(H('p', { class:'obs-sub', style:{marginBottom:'12px'} },
      'Live Grafana dashboards showing real-time metrics, traces, and logs from your services.'));

    const dashboards = [
      { name: 'Service Overview', path: '/d/service-overview' },
      { name: 'Latency & Errors', path: '/d/latency-errors' },
      { name: 'Resource Usage', path: '/d/resource-usage' },
    ];

    dashboards.forEach(dash => {
      const card = H('div', { class:'obs-card', style:{marginBottom:'12px'} });
      card.appendChild(H('div', { class:'obs-title' }, dash.name));
      
      const iframeUrl = `${cfg.grafanaUrl}${dash.path}?orgId=1&kiosk&theme=${dark?'dark':'light'}`;
      const iframe = H('iframe', {
        class: 'obs-iframe',
        src: iframeUrl,
        frameborder: '0',
        style: { marginTop: '8px' }
      });
      
      iframe.onerror = () => {
        iframe.style.display = 'none';
        card.appendChild(H('div', { class:'obs-empty', style:{padding:'20px'} },
          '⚠️ Grafana not accessible. Start Docker monitoring stack.'));
      };
      
      card.appendChild(iframe);
      container.appendChild(card);
    });

    // Quick link to full Grafana
    const link = H('a', {
      href: cfg.grafanaUrl,
      target: '_blank',
      style: {
        display: 'inline-block',
        padding: '8px 16px',
        background: '#6366f1',
        color: '#fff',
        borderRadius: '8px',
        textDecoration: 'none',
        fontSize: '13px',
        fontWeight: '600',
        marginTop: '8px'
      }
    }, '🔗 Open Full Grafana');
    container.appendChild(link);
  }

  // ── Metrics Tab (Prometheus) ─────────────────────────────────────────────
  function buildMetrics(container) {
    container.appendChild(H('p', { class:'obs-sub', style:{marginBottom:'12px'} },
      'Real-time Prometheus metrics showing CPU, memory, requests, and error rates across all services.'));

    const grid = H('div', { class:'obs-metric-grid' });

    // Check if Prometheus is accessible
    fetch(`${cfg.prometheusUrl}/api/v1/query?query=up`)
      .then(r => r.ok ? r.json() : null)
      .then(data => {
        if (!data) {
          container.appendChild(H('div', { class:'obs-empty' },
            '⚠️ Prometheus not accessible. Start monitoring stack with:',
            H('pre', { style:{marginTop:'12px',padding:'12px',background:dark?'#1f2937':'#f3f4f6',borderRadius:'8px',fontSize:'12px'} },
              'docker-compose up -d prometheus'
            )
          ));
          return;
        }

        // Show live metric charts
        buildMetricChart(grid, 'CPU Usage (%)', 'cpu');
        buildMetricChart(grid, 'Memory (MB)', 'memory');
        buildMetricChart(grid, 'Request Rate (/s)', 'requests');
        buildMetricChart(grid, 'Error Rate (/s)', 'errors');
        
        container.appendChild(grid);

        // Quick link to Prometheus
        const link = H('a', {
          href: cfg.prometheusUrl,
          target: '_blank',
          style: {
            display: 'inline-block',
            padding: '8px 16px',
            background: '#f97316',
            color: '#fff',
            borderRadius: '8px',
            textDecoration: 'none',
            fontSize: '13px',
            fontWeight: '600',
            marginTop: '16px'
          }
        }, '🔗 Open Prometheus');
        container.appendChild(link);
      })
      .catch(() => {
        container.appendChild(H('div', { class:'obs-empty' },
          '⚠️ Cannot connect to Prometheus. Ensure Docker monitoring stack is running.'
        ));
      });
  }

  function buildMetricChart(container, title, metricKey) {
    const card = H('div', { class:'obs-chart' });
    card.appendChild(H('div', { class:'obs-title', style:{marginBottom:'8px',fontSize:'13px'} }, title));

    const canvas = H('canvas');
    card.appendChild(canvas);
    
    // Simple line chart rendering
    const ctx = canvas.getContext('2d');
    const data = metricsData[metricKey] || [];
    
    if (data.length === 0) {
      card.appendChild(H('div', { class:'obs-sub', style:{textAlign:'center',padding:'20px'} }, 'No data'));
    } else {
      // Draw simple chart
      setTimeout(() => drawChart(ctx, data, dark), 0);
    }

    container.appendChild(card);
  }

  function drawChart(ctx, data, isDark) {
    const canvas = ctx.canvas;
    const W = canvas.offsetWidth * 2; // 2x for retina
    const H = canvas.offsetHeight * 2;
    canvas.width = W;
    canvas.height = H;
    ctx.scale(2, 2);

    const w = W / 2, h = H / 2;
    const padding = 30;
    
    // Background
    ctx.fillStyle = isDark ? '#1f2937' : '#fff';
    ctx.fillRect(0, 0, w, h);

    if (data.length === 0) return;

    // Extract values
    const values = data.map(d => parseFloat(d.value[1]));
    const max = Math.max(...values, 1);
    const min = Math.min(...values, 0);
    const range = max - min || 1;

    // Grid
    ctx.strokeStyle = isDark ? '#374151' : '#e5e7eb';
    ctx.lineWidth = 1;
    for (let i = 0; i <= 4; i++) {
      const y = padding + (h - 2 * padding) * i / 4;
      ctx.beginPath();
      ctx.moveTo(padding, y);
      ctx.lineTo(w - padding, y);
      ctx.stroke();
    }

    // Line
    ctx.strokeStyle = '#6366f1';
    ctx.lineWidth = 2;
    ctx.beginPath();
    
    values.forEach((val, i) => {
      const x = padding + (w - 2 * padding) * i / (values.length - 1 || 1);
      const y = h - padding - ((val - min) / range) * (h - 2 * padding);
      
      if (i === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    });
    
    ctx.stroke();

    // Points
    ctx.fillStyle = '#6366f1';
    values.forEach((val, i) => {
      const x = padding + (w - 2 * padding) * i / (values.length - 1 || 1);
      const y = h - padding - ((val - min) / range) * (h - 2 * padding);
      ctx.beginPath();
      ctx.arc(x, y, 3, 0, 2 * Math.PI);
      ctx.fill();
    });

    // Labels
    ctx.fillStyle = isDark ? '#9ca3af' : '#6b7280';
    ctx.font = '10px sans-serif';
    ctx.textAlign = 'right';
    
    for (let i = 0; i <= 4; i++) {
      const val = max - (range * i / 4);
      const y = padding + (h - 2 * padding) * i / 4;
      ctx.fillText(val.toFixed(1), padding - 8, y + 3);
    }
  }

  // ── Topology ─────────────────────────────────────────────────────────────
  function buildTopology(container) {
    const nodes = graph.nodes || [], edges = graph.edges || [];
    if (!nodes.length) {
      container.appendChild(H('div', { class:'obs-empty' }, '🔍 No service data yet. Place an order on Zmart to generate traces.'));
      return;
    }

    container.appendChild(H('p', { class:'obs-sub', style:{marginBottom:'12px'} },
      'Real topology from live trace data. Click a service to highlight its connections.'));

    const W = 700, H_px = 420;
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    svg.setAttribute('viewBox', `0 0 ${W} ${H_px}`);
    svg.style.cssText = `width:100%;border:1px solid ${dark?'#374151':'#e5e7eb'};border-radius:10px;background:${dark?'#1f2937':'#f9fafb'}`;

    // Layout: gateway center, others in circle
    const layout = {};
    const others = nodes.filter(n => n.id !== 'gateway');
    if (nodes.find(n => n.id === 'gateway')) layout['gateway'] = { x: W/2, y: H_px/2 };
    others.forEach((n, i) => {
      const angle = (i / others.length) * 2 * Math.PI - Math.PI / 2;
      const r = Math.min(W, H_px) * 0.36;
      layout[n.id] = { x: W/2 + r * Math.cos(angle), y: H_px/2 + r * Math.sin(angle) };
    });
    // fallback for nodes without 'gateway'
    if (!layout['gateway'] && nodes.length) {
      nodes.forEach((n, i) => {
        const angle = (i / nodes.length) * 2 * Math.PI - Math.PI / 2;
        const r = Math.min(W, H_px) * 0.36;
        layout[n.id] = { x: W/2 + r * Math.cos(angle), y: H_px/2 + r * Math.sin(angle) };
      });
    }

    // Defs
    const defs = document.createElementNS('http://www.w3.org/2000/svg', 'defs');
    const marker = document.createElementNS('http://www.w3.org/2000/svg', 'marker');
    marker.setAttribute('id', 'obs-arr'); marker.setAttribute('markerWidth','8');
    marker.setAttribute('markerHeight','6'); marker.setAttribute('refX','8');
    marker.setAttribute('refY','3'); marker.setAttribute('orient','auto');
    const poly = document.createElementNS('http://www.w3.org/2000/svg', 'polygon');
    poly.setAttribute('points','0 0, 8 3, 0 6'); poly.setAttribute('fill', dark?'#4b5563':'#d1d5db');
    marker.appendChild(poly); defs.appendChild(marker); svg.appendChild(defs);

    // Edges
    edges.forEach(e => {
      const src = layout[e.source], tgt = layout[e.target];
      if (!src || !tgt) return;
      const col = latCol(e.avg_latency_ms || 0);
      const thickness = Math.max(1.5, Math.min(5, (e.call_count||1) * 1.5));

      const line = document.createElementNS('http://www.w3.org/2000/svg', 'line');
      line.setAttribute('x1', src.x); line.setAttribute('y1', src.y);
      line.setAttribute('x2', tgt.x); line.setAttribute('y2', tgt.y);
      line.setAttribute('stroke', col); line.setAttribute('stroke-width', thickness);
      line.setAttribute('stroke-opacity', '0.7');
      line.setAttribute('marker-end', 'url(#obs-arr)');
      svg.appendChild(line);

      // Latency label
      const txt = document.createElementNS('http://www.w3.org/2000/svg', 'text');
      txt.setAttribute('x', (src.x + tgt.x) / 2);
      txt.setAttribute('y', (src.y + tgt.y) / 2 - 5);
      txt.setAttribute('font-size', '10'); txt.setAttribute('fill', col);
      txt.setAttribute('text-anchor', 'middle'); txt.setAttribute('font-weight', '600');
      txt.textContent = `${(e.avg_latency_ms||0).toFixed(0)}ms`;
      svg.appendChild(txt);
    });

    // Nodes
    nodes.forEach(n => {
      const pos = layout[n.id]; if (!pos) return;
      const isSel = selSvc === n.id;
      const nodeEdges = edges.filter(e => e.source===n.id || e.target===n.id);
      const avgLat = nodeEdges.length ? nodeEdges.reduce((s,e)=>s+(e.avg_latency_ms||0),0)/nodeEdges.length : 0;
      const fill = isSel ? '#6366f1' : latCol(avgLat);
      const r = n.id === 'gateway' ? 32 : 24;

      const g = document.createElementNS('http://www.w3.org/2000/svg', 'g');
      g.setAttribute('class', 'obs-node');
      g.style.cursor = 'pointer';

      if (isSel) {
        const glow = document.createElementNS('http://www.w3.org/2000/svg', 'circle');
        glow.setAttribute('cx', pos.x); glow.setAttribute('cy', pos.y);
        glow.setAttribute('r', r + 10); glow.setAttribute('fill', fill); glow.setAttribute('fill-opacity', '0.15');
        g.appendChild(glow);
      }

      const circle = document.createElementNS('http://www.w3.org/2000/svg', 'circle');
      circle.setAttribute('cx', pos.x); circle.setAttribute('cy', pos.y);
      circle.setAttribute('r', r); circle.setAttribute('fill', fill);
      circle.setAttribute('stroke', isSel ? '#fff' : (dark?'#374151':'#e5e7eb'));
      circle.setAttribute('stroke-width', isSel ? '2.5' : '1');
      g.appendChild(circle);

      const label = document.createElementNS('http://www.w3.org/2000/svg', 'text');
      label.setAttribute('x', pos.x); label.setAttribute('y', pos.y + 4);
      label.setAttribute('text-anchor', 'middle'); label.setAttribute('font-size', '9');
      label.setAttribute('fill', '#fff'); label.setAttribute('font-weight', '700');
      label.textContent = n.id.replace('-service','').replace('postgres','pg').replace('recommendation','rec');
      g.appendChild(label);

      const sub = document.createElementNS('http://www.w3.org/2000/svg', 'text');
      sub.setAttribute('x', pos.x); sub.setAttribute('y', pos.y + r + 14);
      sub.setAttribute('text-anchor', 'middle'); sub.setAttribute('font-size', '10');
      sub.setAttribute('fill', dark?'#9ca3af':'#6b7280');
      sub.textContent = n.id;
      g.appendChild(sub);

      g.addEventListener('click', () => {
        selSvc = selSvc === n.id ? null : n.id;
        if (selSvc) apiFetch(`${cfg.simApi}/simulate/fail/${selSvc}`).then(d => { blastData = d; renderPanel(); });
        else blastData = null;
        renderPanel();
      });
      svg.appendChild(g);
    });

    container.appendChild(svg);

    // Legend
    const legend = H('div', { style:{display:'flex',gap:'16px',marginTop:'10px',fontSize:'12px',flexWrap:'wrap'} });
    [['#10b981','<100ms healthy'],['#f59e0b','100–300ms degraded'],['#ef4444','>300ms critical']].forEach(([c,l]) => {
      legend.appendChild(H('div', { style:{display:'flex',alignItems:'center',gap:'5px'} },
        H('div', { style:{width:'16px',height:'4px',background:c,borderRadius:'2px'} }),
        H('span', { style:{color:dark?'#9ca3af':'#6b7280'} }, l)
      ));
    });
    container.appendChild(legend);

    // Selected service details
    if (selSvc) {
      const detail = H('div', { class:'obs-card', style:{marginTop:'12px'} });
      detail.appendChild(H('div', { class:'obs-title' }, `📍 ${selSvc}`));
      edges.filter(e => e.source===selSvc || e.target===selSvc).forEach(e => {
        const row = H('div', { class:'obs-sub', style:{marginTop:'4px'} });
        row.innerHTML = `${e.source} → ${e.target} &nbsp;<strong style="color:${latCol(e.avg_latency_ms)}">${(e.avg_latency_ms||0).toFixed(0)}ms</strong> · ${e.call_count} call${e.call_count!==1?'s':''}`;
        detail.appendChild(row);
      });
      const clear = H('button', { class:'obs-btn', style:{marginTop:'8px',color:'#6366f1'},
        onclick: () => { selSvc=null; blastData=null; renderPanel(); }
      }, 'Clear selection');
      detail.appendChild(clear);
      container.appendChild(detail);
    }
  }

  // ── Incidents ─────────────────────────────────────────────────────────────
  function buildIncidents(container) {
    if (!incidents.length) {
      container.appendChild(H('div', { class:'obs-empty' }, '✅ No incidents — all services healthy.'));
      return;
    }

    incidents.forEach(inc => {
      const card = H('div', { class:'obs-card' });
      const header = H('div', { class:'obs-row', style:{cursor:'pointer'} });
      header.appendChild(H('span', { class:'obs-dot', style:{background:sevCol(inc.severity)} }));
      const info = H('div', { style:{flex:'1'} });
      info.appendChild(H('div', { class:'obs-title' }, inc.title));
      info.appendChild(H('div', { class:'obs-sub' }, `${inc.service_name} · ${inc.severity} · ${inc.status} · ${new Date(inc.detected_at).toLocaleTimeString()}`));
      header.appendChild(info);
      const sev = H('span', { class:'obs-sev', style:{background:sevCol(inc.severity)+'22',color:sevCol(inc.severity)} }, inc.severity);
      header.appendChild(sev);
      card.appendChild(header);

      // Expandable RCA
      let expanded = false, rcaResult = null;
      const expandArea = H('div', { class:'obs-expand', style:{display:'none'} });

      if (inc.description) expandArea.appendChild(H('p', { class:'obs-sub', style:{margin:'0 0 8px'} }, inc.description));

      if (inc.status === 'open') {
        const rcaBtn = H('button', { class:'obs-rca-btn' }, '🔍 Run Root Cause Analysis');
        const rcaOut = H('div', { style:{marginTop:'12px'} });
        rcaBtn.addEventListener('click', async () => {
          rcaBtn.disabled = true; rcaBtn.textContent = 'Analysing…';
          const r = await fetch(`${cfg.rcaApi}/rootcause/${inc.id}`, { method:'POST', headers:{'X-API-Key':cfg.apiKey} });
          rcaResult = r.ok ? await r.json() : null;
          rcaBtn.textContent = rcaResult ? '✓ Analysis Complete' : '✗ Analysis Failed';
          if (rcaResult) {
            rcaOut.innerHTML = '';
            rcaOut.appendChild(H('div', { class:'obs-title', style:{fontSize:'12px',marginTop:'8px'} }, 'Top Root Causes:'));
            (rcaResult.top_causes || []).slice(0, 5).forEach(c => {
              const row = H('div', { style:{display:'flex',alignItems:'center',marginTop:'6px'} });
              row.appendChild(H('span', { style:{flex:'1',fontSize:'12px',color:dark?'#d1d5db':'#374151'} }, c.entity));
              const barW = c.probability * 100;
              const bar = H('div', { class:'obs-bar-wrap', style:{width:'120px',marginLeft:'8px'} },
                H('div', { class:'obs-bar', style:{width:`${barW}%`,background:'#6366f1'} })
              );
              row.appendChild(bar);
              row.appendChild(H('span', { style:{marginLeft:'6px',fontSize:'11px',fontWeight:'600',color:dark?'#9ca3af':'#6b7280'} }, `${(c.probability*100).toFixed(0)}%`));
              rcaOut.appendChild(row);
            });
          }
        });
        expandArea.appendChild(rcaBtn);
        expandArea.appendChild(rcaOut);
      }

      header.addEventListener('click', () => {
        expanded = !expanded;
        expandArea.style.display = expanded ? 'block' : 'none';
      });

      card.appendChild(expandArea);
      container.appendChild(card);
    });
  }

  // ── Traces ───────────────────────────────────────────────────────────────
  function buildTraces(container) {
    const edges = graph.edges || [];
    if (!edges.length) {
      container.appendChild(H('div', { class:'obs-empty' }, '🔍 No trace data yet.'));
      return;
    }

    container.appendChild(H('p', { class:'obs-sub', style:{marginBottom:'12px'} },
      'Distributed traces showing latency and call volume between services.'));

    edges.forEach(e => {
      const card = H('div', { class:'obs-card' });
      const row = H('div', { class:'obs-row' });
      row.appendChild(H('span', { class:'obs-dot', style:{background:latCol(e.avg_latency_ms||0)} }));
      const info = H('div', { style:{flex:'1'} });
      info.appendChild(H('div', { class:'obs-title' }, `${e.source} → ${e.target}`));
      info.appendChild(H('div', { class:'obs-sub' }, `${e.call_count} call${e.call_count!==1?'s':''} · avg ${(e.avg_latency_ms||0).toFixed(0)}ms`));
      row.appendChild(info);
      row.appendChild(H('span', { style:{fontSize:'18px',fontWeight:'800',color:latCol(e.avg_latency_ms||0)} }, `${(e.avg_latency_ms||0).toFixed(0)}ms`));
      card.appendChild(row);
      container.appendChild(card);
    });

    // Link to Tempo
    const link = H('a', {
      href: cfg.tempoUrl,
      target: '_blank',
      style: {
        display: 'inline-block',
        padding: '8px 16px',
        background: '#8b5cf6',
        color: '#fff',
        borderRadius: '8px',
        textDecoration: 'none',
        fontSize: '13px',
        fontWeight: '600',
        marginTop: '12px'
      }
    }, '🔗 Open Tempo (Full Trace Explorer)');
    container.appendChild(link);
  }

  // ── Blast Radius ─────────────────────────────────────────────────────────
  function buildBlast(container) {
    if (!selSvc) {
      container.appendChild(H('div', { class:'obs-empty' },
        '💡 Select a service from the Service Map tab to simulate failure and see blast radius.'));
      return;
    }

    if (!blastData) {
      container.appendChild(H('div', { class:'obs-empty' }, '⏳ Loading simulation...'));
      return;
    }

    container.appendChild(H('p', { class:'obs-sub', style:{marginBottom:'12px'} },
      `Simulated failure impact for: ${selSvc}`));

    const card = H('div', { class:'obs-card' });
    card.appendChild(H('div', { class:'obs-title' }, `Impact: ${blastData.affected_count || 0} / ${blastData.total_count || 0} services affected`));

    if (blastData.affected_services) {
      card.appendChild(H('div', { class:'obs-sub', style:{marginTop:'8px'} }, 'Affected Services:'));
      blastData.affected_services.forEach(svc => {
        const row = H('div', { style:{marginTop:'6px',fontSize:'13px',color:dark?'#d1d5db':'#374151'} });
        row.textContent = `• ${svc}`;
        card.appendChild(row);
      });
    }

    container.appendChild(card);
  }

  // ── Auto-refresh ─────────────────────────────────────────────────────────
  setInterval(() => {
    if (open) fetchAll();
  }, cfg.refreshInterval);

  // ── Init ─────────────────────────────────────────────────────────────────
  function init() {
    document.body.appendChild(fab);
    fetchAll();
    console.log('[ObsWidget] ✓ Ready — click the purple button (bottom-right) to open');
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }

})();
