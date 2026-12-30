import { useState, useEffect, useRef, useCallback } from 'react'

const DEFAULT_CONFIG = {
  graphApi:    'http://localhost:8006',
  incidentApi: 'http://localhost:8007',
  rcaApi:      'http://localhost:8008',
  simApi:      'http://localhost:8009',
  apiKey:      'test-key-123',
  refreshInterval: 8000,
  position:    'bottom-right',
}

const cfg = () => ({ ...DEFAULT_CONFIG, ...(window.ObservabilityConfig || {}) })
const hdr = () => ({ 'X-API-Key': cfg().apiKey, 'Content-Type': 'application/json' })

async function apiFetch(url) {
  const r = await fetch(url, { headers: hdr() })
  if (!r.ok) return null
  return r.json()
}

// ─── severity colour ────────────────────────────────────────────────────────
const sevColor = s => ({ critical:'#ef4444', high:'#f97316', medium:'#f59e0b', low:'#3b82f6' }[s] ?? '#6b7280')

// ─── edge latency → health colour ───────────────────────────────────────────
const latColor = ms => ms > 300 ? '#ef4444' : ms > 100 ? '#f59e0b' : '#10b981'

// ═══════════════════════════════════════════════════════════════════════════
//  MAIN OVERLAY
// ═══════════════════════════════════════════════════════════════════════════
export default function ObservabilityOverlay() {
  const [open, setOpen]       = useState(false)
  const [dark, setDark]       = useState(false)
  const [tab,  setTab]        = useState('topology')
  const [cmdOpen, setCmdOpen] = useState(false)
  const [selSvc, setSelSvc]   = useState(null)

  // real data
  const [graph,     setGraph]     = useState({ nodes: [], edges: [] })
  const [incidents, setIncidents] = useState([])
  const [blastData, setBlastData] = useState(null)
  const [loading,   setLoading]   = useState(false)
  const [lastFetch, setLastFetch] = useState(null)

  // ── keyboard shortcuts ───────────────────────────────────────────────────
  useEffect(() => {
    const kd = e => {
      if ((e.metaKey || e.ctrlKey) && e.key === 'k') { e.preventDefault(); setCmdOpen(v => !v) }
      if ((e.metaKey || e.ctrlKey) && e.key === 'd') { e.preventDefault(); setDark(v => !v) }
      if (e.key === 'Escape') { setCmdOpen(false); setOpen(false) }
    }
    window.addEventListener('keydown', kd)
    return () => window.removeEventListener('keydown', kd)
  }, [])

  // ── data fetch ───────────────────────────────────────────────────────────
  const fetchAll = useCallback(async () => {
    setLoading(true)
    try {
      const c = cfg()
      const [g, inc] = await Promise.all([
        apiFetch(`${c.graphApi}/graph`),
        apiFetch(`${c.incidentApi}/incidents`),
      ])
      if (g)   setGraph(g)
      if (inc) setIncidents(inc)
      setLastFetch(new Date())
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    if (!open) return
    fetchAll()
    const t = setInterval(fetchAll, cfg().refreshInterval)
    return () => clearInterval(t)
  }, [open, fetchAll])

  // blast radius when service selected
  useEffect(() => {
    if (!selSvc) { setBlastData(null); return }
    apiFetch(`${cfg().simApi}/simulate/fail/${selSvc}`)
      .then(d => setBlastData(d))
      .catch(() => {})
  }, [selSvc])

  // ── derived golden signals from real graph edges ─────────────────────────
  const edges = graph.edges || []
  const maxLatency   = edges.length ? Math.max(...edges.map(e => e.avg_latency_ms || 0)) : 0
  const totalCalls   = edges.reduce((s, e) => s + (e.call_count || 0), 0)
  const openIncidents = incidents.filter(i => i.status === 'open')
  const criticalCount = openIncidents.filter(i => i.severity === 'critical' || i.severity === 'high').length

  // ── theme ────────────────────────────────────────────────────────────────
  const T = dark ? DARK : LIGHT

  const pos = cfg().position
  const btnPos = {
    [pos.includes('bottom') ? 'bottom' : 'top']: 24,
    [pos.includes('right')  ? 'right'  : 'left']: 24,
  }

  return (
    <div style={{ position:'fixed', inset:0, pointerEvents:'none', zIndex:999999 }}>

      {/* ── floating trigger button ── */}
      {!open && (
        <button onClick={() => setOpen(true)} style={{ ...btnPos, ...S.fab, background: T.accent, pointerEvents:'auto' }}>
          <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="#fff" strokeWidth="2.2">
            <circle cx="12" cy="12" r="3"/><path d="M12 2v3m0 14v3M2 12h3m14 0h3m-3.6-6.4-2.1 2.1M7.7 16.3l-2.1 2.1m0-12.8 2.1 2.1m8.6 8.6 2.1 2.1"/>
          </svg>
          {criticalCount > 0 && (
            <span style={S.badge}>{criticalCount}</span>
          )}
        </button>
      )}

      {/* ── main panel ── */}
      {open && (
        <div style={{ ...S.panel, ...T.panel, pointerEvents:'auto' }}>

          {/* header */}
          <div style={{ ...S.header, background: T.headerBg, borderBottom: `1px solid ${T.border}` }}>
            <div style={{ display:'flex', alignItems:'center', gap:10 }}>
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke={T.accent} strokeWidth="2.5">
                <circle cx="12" cy="12" r="3"/><path d="M12 2v3m0 14v3M2 12h3m14 0h3m-3.6-6.4-2.1 2.1M7.7 16.3l-2.1 2.1m0-12.8 2.1 2.1m8.6 8.6 2.1 2.1"/>
              </svg>
              <span style={{ fontWeight:700, fontSize:14, color: T.text }}>AI Incident Commander</span>
              {loading && <span style={{ fontSize:11, color: T.muted }}>↻ syncing…</span>}
              {lastFetch && !loading && (
                <span style={{ fontSize:11, color: T.muted }}>
                  updated {lastFetch.toLocaleTimeString()}
                </span>
              )}
            </div>

            {/* golden signals */}
            <div style={{ display:'flex', gap:6 }}>
              {[
                { label:'Max Latency', value: maxLatency ? `${maxLatency.toFixed(0)}ms` : '—', warn: maxLatency > 200 },
                { label:'Total Calls', value: totalCalls || '—', warn: false },
                { label:'Open Incidents', value: openIncidents.length, warn: openIncidents.length > 0 },
                { label:'Critical/High', value: criticalCount, warn: criticalCount > 0 },
              ].map(sig => (
                <div key={sig.label} style={{ ...S.sigCard, background: T.sigBg, border: `1px solid ${T.border}` }}>
                  <div style={{ fontSize:10, color: T.muted }}>{sig.label}</div>
                  <div style={{ fontSize:16, fontWeight:700, color: sig.warn ? '#ef4444' : T.text }}>{sig.value}</div>
                </div>
              ))}
            </div>

            {/* controls */}
            <div style={{ display:'flex', gap:6 }}>
              <Btn onClick={() => setDark(v=>!v)} title="Toggle dark mode (Ctrl+D)">{dark?'☀️':'🌙'}</Btn>
              <Btn onClick={() => setCmdOpen(true)} title="Command palette (Ctrl+K)">⌘K</Btn>
              <Btn onClick={fetchAll} title="Refresh now">⟳</Btn>
              <Btn onClick={() => setOpen(false)} title="Close (Esc)">✕</Btn>
            </div>
          </div>

          {/* tabs */}
          <div style={{ display:'flex', gap:2, padding:'0 12px', background: T.tabsBg, borderBottom:`1px solid ${T.border}` }}>
            {[
              ['topology','🗺️ Service Map'],
              ['incidents','🚨 Incidents'],
              ['traces','🔍 Traces'],
              ['blast','💥 Blast Radius'],
            ].map(([id, label]) => (
              <button key={id} onClick={() => setTab(id)} style={{
                ...S.tab,
                borderBottom: tab===id ? `2px solid ${T.accent}` : '2px solid transparent',
                color: tab===id ? T.accent : T.muted,
                background:'transparent',
              }}>
                {label}
                {id==='incidents' && openIncidents.length > 0 && (
                  <span style={{ ...S.tabBadge, background: T.accent }}>{openIncidents.length}</span>
                )}
              </button>
            ))}
          </div>

          {/* content */}
          <div style={{ flex:1, overflow:'auto', padding:16, background: T.bg }}>
            {tab === 'topology'  && <TopologyTab  graph={graph}     selSvc={selSvc} onSelect={setSelSvc} T={T} />}
            {tab === 'incidents' && <IncidentsTab incidents={incidents} T={T} />}
            {tab === 'traces'    && <TracesTab    graph={graph}     T={T} />}
            {tab === 'blast'     && <BlastTab     blastData={blastData} selSvc={selSvc} onSelect={setSelSvc} graph={graph} T={T} />}
          </div>
        </div>
      )}

      {/* command palette */}
      {cmdOpen && (
        <CommandPalette
          graph={graph} incidents={incidents}
          onGo={(t, s) => { setTab(t); if (s) setSelSvc(s); setCmdOpen(false); setOpen(true) }}
          onClose={() => setCmdOpen(false)}
          T={T}
        />
      )}
    </div>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  TAB: TOPOLOGY
// ═══════════════════════════════════════════════════════════════════════════
function TopologyTab({ graph, selSvc, onSelect, T }) {
  const svgRef = useRef(null)
  const [hov, setHov] = useState(null)

  const { nodes, edges } = graph
  const W = 700, H = 440

  // layout: gateway in center, rest in circle
  const layoutNodes = nodes.map((n, i) => {
    if (n.id === 'gateway') return { ...n, x: W/2, y: H/2 }
    const others = nodes.filter(x => x.id !== 'gateway')
    const idx = others.indexOf(others.find(x => x.id === n.id))
    const angle = (idx / others.length) * 2 * Math.PI - Math.PI/2
    const r = Math.min(W, H) * 0.36
    return { ...n, x: W/2 + r * Math.cos(angle), y: H/2 + r * Math.sin(angle) }
  })
  const byId = Object.fromEntries(layoutNodes.map(n => [n.id, n]))

  const maxLat = edges.length ? Math.max(...edges.map(e => e.avg_latency_ms || 0)) : 1

  return (
    <div>
      <p style={{ margin:'0 0 12px', fontSize:13, color: T.muted }}>
        Real service topology built from live trace data. Click a node to run blast radius simulation.
      </p>
      <div style={{ overflow:'auto', border:`1px solid ${T.border}`, borderRadius:10, background: T.card }}>
        <svg ref={svgRef} viewBox={`0 0 ${W} ${H}`} style={{ width:'100%', minWidth:420, display:'block' }}>
          <defs>
            <marker id="arr" markerWidth="8" markerHeight="6" refX="8" refY="3" orient="auto">
              <polygon points="0 0, 8 3, 0 6" fill={T.border} />
            </marker>
          </defs>

          {/* edges */}
          {edges.map((e, i) => {
            const src = byId[e.source], tgt = byId[e.target]
            if (!src || !tgt) return null
            const col = latColor(e.avg_latency_ms || 0)
            const thickness = Math.max(1, Math.min(5, (e.call_count || 1) * 1.5))
            return (
              <g key={i}>
                <line x1={src.x} y1={src.y} x2={tgt.x} y2={tgt.y}
                  stroke={col} strokeWidth={thickness} strokeOpacity={0.7}
                  markerEnd="url(#arr)" />
                <text x={(src.x+tgt.x)/2} y={(src.y+tgt.y)/2 - 5}
                  fontSize="10" fill={col} textAnchor="middle" fontWeight="600">
                  {e.avg_latency_ms?.toFixed(0)}ms
                </text>
              </g>
            )
          })}

          {/* nodes */}
          {layoutNodes.map(n => {
            const isSel = selSvc === n.id
            const isHov = hov === n.id
            const r = n.id === 'gateway' ? 34 : 26
            const edgesFrom = edges.filter(e => e.source === n.id || e.target === n.id)
            const avgLat = edgesFrom.length
              ? edgesFrom.reduce((s, e) => s + (e.avg_latency_ms||0), 0) / edgesFrom.length : 0
            const fill = isSel ? T.accent : latColor(avgLat)

            return (
              <g key={n.id} style={{ cursor:'pointer' }}
                onClick={() => onSelect(selSvc === n.id ? null : n.id)}
                onMouseEnter={() => setHov(n.id)}
                onMouseLeave={() => setHov(null)}>
                {/* glow when selected */}
                {(isSel || isHov) && (
                  <circle cx={n.x} cy={n.y} r={r+8} fill={fill} fillOpacity={0.15} />
                )}
                <circle cx={n.x} cy={n.y} r={r} fill={fill} stroke={isSel?'#fff':T.border} strokeWidth={isSel?2.5:1} />
                <text x={n.x} y={n.y+4} textAnchor="middle" fontSize={n.id==='gateway'?11:9}
                  fill="#fff" fontWeight="700">
                  {n.id.replace('-service','').replace('postgres','pg').replace('recommendation','recom')}
                </text>
                <text x={n.x} y={n.y+r+14} textAnchor="middle" fontSize="10" fill={T.muted}>
                  {n.id}
                </text>
              </g>
            )
          })}
        </svg>
      </div>

      {/* legend */}
      <div style={{ display:'flex', gap:16, marginTop:10, fontSize:12 }}>
        {[['#10b981','<100ms healthy'],['#f59e0b','100–300ms degraded'],['#ef4444','>300ms critical']].map(([c,l])=>(
          <div key={l} style={{ display:'flex', alignItems:'center', gap:5 }}>
            <div style={{ width:12, height:4, background:c, borderRadius:2 }} />
            <span style={{ color: T.muted }}>{l}</span>
          </div>
        ))}
        <div style={{ marginLeft:'auto', fontSize:11, color: T.muted }}>
          Edge thickness = call count · edge colour = latency
        </div>
      </div>

      {/* selected service details */}
      {selSvc && (
        <div style={{ marginTop:14, padding:14, borderRadius:8, border:`1px solid ${T.border}`, background: T.card }}>
          <div style={{ fontWeight:700, fontSize:14, color: T.text, marginBottom:8 }}>
            📍 {selSvc}
          </div>
          {edges.filter(e => e.source === selSvc || e.target === selSvc).map((e, i) => (
            <div key={i} style={{ fontSize:12, color: T.muted, marginBottom:4 }}>
              {e.source} → {e.target} &nbsp;
              <span style={{ color: latColor(e.avg_latency_ms), fontWeight:600 }}>{e.avg_latency_ms?.toFixed(0)}ms</span>
              &nbsp;· {e.call_count} call{e.call_count !== 1 ? 's' : ''}
            </div>
          ))}
          <button onClick={() => onSelect(null)} style={{ marginTop:8, fontSize:12, color: T.accent, background:'none', border:'none', cursor:'pointer', padding:0 }}>
            Clear selection
          </button>
        </div>
      )}
    </div>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  TAB: INCIDENTS
// ═══════════════════════════════════════════════════════════════════════════
function IncidentsTab({ incidents, T }) {
  const [selInc, setSelInc] = useState(null)
  const [rca, setRca]       = useState(null)
  const [rcaLoading, setRcaLoading] = useState(false)

  const runRca = async (id) => {
    setRcaLoading(true)
    setRca(null)
    try {
      const r = await fetch(`${cfg().rcaApi}/rootcause/${id}`, { method:'POST', headers: hdr() })
      if (r.ok) setRca(await r.json())
    } finally {
      setRcaLoading(false)
    }
  }

  if (!incidents.length) return (
    <Empty icon="✅" title="No incidents" sub="All services are healthy." T={T} />
  )

  return (
    <div style={{ display:'flex', flexDirection:'column', gap:10 }}>
      {incidents.map(inc => {
        const isSel = selInc === inc.id
        return (
          <div key={inc.id} style={{ borderRadius:8, border:`1px solid ${T.border}`, overflow:'hidden', background: T.card }}>
            {/* row */}
            <div onClick={() => { setSelInc(isSel ? null : inc.id); setRca(null) }}
              style={{ display:'flex', alignItems:'center', gap:12, padding:'12px 16px', cursor:'pointer' }}>
              <span style={{ width:10, height:10, borderRadius:'50%', background: sevColor(inc.severity), flexShrink:0 }} />
              <div style={{ flex:1 }}>
                <div style={{ fontWeight:600, fontSize:13, color: T.text }}>{inc.title}</div>
                <div style={{ fontSize:11, color: T.muted, marginTop:2 }}>
                  {inc.service_name} · {inc.severity} · {inc.status} · {new Date(inc.detected_at).toLocaleTimeString()}
                </div>
              </div>
              <span style={{ fontSize:11, color: T.muted }}>{isSel ? '▲' : '▼'}</span>
            </div>

            {/* expanded */}
            {isSel && (
              <div style={{ padding:'0 16px 16px', borderTop:`1px solid ${T.border}` }}>
                {inc.description && (
                  <p style={{ fontSize:12, color: T.muted, margin:'10px 0' }}>{inc.description}</p>
                )}
                {inc.confirmed_root_cause && (
                  <div style={{ fontSize:12, color:'#10b981', marginBottom:8 }}>
                    ✅ Root cause: <strong>{inc.confirmed_root_cause}</strong>
                  </div>
                )}

                {/* RCA button */}
                {inc.status === 'open' && !rca && (
                  <button onClick={() => runRca(inc.id)} disabled={rcaLoading}
                    style={{ ...S.btn, background: T.accent, color:'#fff', marginTop:8 }}>
                    {rcaLoading ? 'Analysing…' : '🔍 Run Root Cause Analysis'}
                  </button>
                )}

                {/* RCA results */}
                {rca && rca.incident_id === inc.id && (
                  <div style={{ marginTop:12, padding:12, borderRadius:6, background: T.sigBg, border:`1px solid ${T.border}` }}>
                    <div style={{ fontWeight:700, fontSize:13, color: T.text, marginBottom:8 }}>
                      Probable Causes ({rca.method})
                    </div>
                    {rca.probable_causes.map((c, i) => (
                      <div key={i} style={{ display:'flex', alignItems:'center', gap:10, marginBottom:6 }}>
                        <div style={{ width:`${(c.probability * 100).toFixed(0)}%`, maxWidth:'60%', height:8, background: sevColor(i===0?'critical':i===1?'high':'medium'), borderRadius:4 }} />
                        <span style={{ fontSize:12, color: T.text, fontWeight: i===0?700:400 }}>
                          {c.service_name} — {(c.probability*100).toFixed(0)}%
                        </span>
                      </div>
                    ))}
                    {rca.probable_causes[0]?.reasons?.length > 0 && (
                      <div style={{ marginTop:8, fontSize:11, color: T.muted }}>
                        Top reason: {rca.probable_causes[0].reasons[0]}
                      </div>
                    )}
                  </div>
                )}
              </div>
            )}
          </div>
        )
      })}
    </div>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  TAB: TRACES (from real graph edges as a call timeline)
// ═══════════════════════════════════════════════════════════════════════════
function TracesTab({ graph, T }) {
  const { edges } = graph
  if (!edges.length) return <Empty icon="🔍" title="No traces yet" sub="Place an order on Zmart to generate traces." T={T} />

  // build trace-like rows from real edges, sorted by latency desc
  const sorted = [...edges].sort((a, b) => b.avg_latency_ms - a.avg_latency_ms)
  const maxLat = sorted[0]?.avg_latency_ms || 1

  return (
    <div>
      <p style={{ margin:'0 0 12px', fontSize:13, color: T.muted }}>
        Call chains observed from live OpenTelemetry traces, sorted by latency.
      </p>
      {sorted.map((e, i) => {
        const pct = ((e.avg_latency_ms / maxLat) * 100).toFixed(1)
        const col = latColor(e.avg_latency_ms)
        return (
          <div key={i} style={{ marginBottom:12, padding:'12px 14px', borderRadius:8, background: T.card, border:`1px solid ${T.border}` }}>
            <div style={{ display:'flex', justifyContent:'space-between', marginBottom:6 }}>
              <span style={{ fontWeight:600, fontSize:13, color: T.text }}>
                {e.source} → {e.target}
              </span>
              <span style={{ fontWeight:700, fontSize:13, color: col }}>
                {e.avg_latency_ms?.toFixed(0)}ms
              </span>
            </div>
            {/* waterfall bar */}
            <div style={{ height:12, background: T.sigBg, borderRadius:4, overflow:'hidden' }}>
              <div style={{ width:`${pct}%`, height:'100%', background: col, borderRadius:4 }} />
            </div>
            <div style={{ marginTop:5, fontSize:11, color: T.muted }}>
              {e.call_count} call{e.call_count!==1?'s':''} · last seen {new Date(e.last_seen).toLocaleTimeString()}
            </div>
          </div>
        )
      })}
    </div>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  TAB: BLAST RADIUS
// ═══════════════════════════════════════════════════════════════════════════
function BlastTab({ blastData, selSvc, onSelect, graph, T }) {
  const [picking, setPicking] = useState(false)

  if (!selSvc) return (
    <div style={{ textAlign:'center', padding:40 }}>
      <div style={{ fontSize:40, marginBottom:12 }}>💥</div>
      <div style={{ fontWeight:700, fontSize:16, color: T.text, marginBottom:8 }}>Blast Radius Simulator</div>
      <div style={{ fontSize:13, color: T.muted, marginBottom:20 }}>
        Select a service from the Service Map tab (or pick one below) to see which services it would take down if it failed.
      </div>
      <div style={{ display:'flex', flexWrap:'wrap', gap:8, justifyContent:'center' }}>
        {(graph.nodes||[]).map(n => (
          <button key={n.id} onClick={() => { onSelect(n.id); setPicking(false) }}
            style={{ ...S.btn, background: T.card, color: T.text, border:`1px solid ${T.border}` }}>
            {n.id}
          </button>
        ))}
      </div>
    </div>
  )

  if (!blastData) return (
    <div style={{ textAlign:'center', padding:40, color: T.muted }}>
      Simulating failure of <strong style={{ color: T.text }}>{selSvc}</strong>…
    </div>
  )

  return (
    <div>
      <div style={{ display:'flex', alignItems:'center', gap:12, marginBottom:16 }}>
        <div style={{ flex:1 }}>
          <div style={{ fontWeight:700, fontSize:16, color: T.text }}>
            💥 {blastData.failed_service} failure impact
          </div>
          <div style={{ fontSize:13, color: T.muted, marginTop:2 }}>
            {blastData.impact_summary}
          </div>
        </div>
        <button onClick={() => onSelect(null)}
          style={{ ...S.btn, background: T.card, color: T.text, border:`1px solid ${T.border}`, fontSize:12 }}>
          Clear
        </button>
      </div>

      {/* summary stats */}
      <div style={{ display:'flex', gap:10, marginBottom:16 }}>
        {[
          ['Total affected', blastData.total_affected],
          ['Max depth', blastData.max_depth_reached],
          ['Services in graph', blastData.graph_node_count],
        ].map(([l, v]) => (
          <div key={l} style={{ flex:1, padding:'10px 14px', borderRadius:8, background: T.card, border:`1px solid ${T.border}`, textAlign:'center' }}>
            <div style={{ fontSize:22, fontWeight:800, color: T.accent }}>{v}</div>
            <div style={{ fontSize:11, color: T.muted }}>{l}</div>
          </div>
        ))}
      </div>

      {/* affected services list */}
      {(blastData.affected_services || []).map((svc, i) => (
        <div key={i} style={{ display:'flex', alignItems:'center', gap:12, padding:'10px 14px', marginBottom:6, borderRadius:8, background: T.card, border:`1px solid ${T.border}` }}>
          <span style={{ width:10, height:10, borderRadius:'50%', background: sevColor(svc.severity), flexShrink:0 }} />
          <div style={{ flex:1 }}>
            <span style={{ fontWeight:600, fontSize:13, color: T.text }}>{svc.service_name}</span>
            {svc.path_from_origin.length > 1 && (
              <span style={{ fontSize:11, color: T.muted }}> · path: {svc.path_from_origin.join(' → ')}</span>
            )}
          </div>
          <div style={{ textAlign:'right' }}>
            <span style={{ fontSize:12, fontWeight:700, color: sevColor(svc.severity), textTransform:'uppercase' }}>
              {svc.severity}
            </span>
            <div style={{ fontSize:11, color: T.muted }}>depth {svc.depth}</div>
          </div>
          {svc.avg_latency_from_parent_ms && (
            <div style={{ fontSize:12, color: latColor(svc.avg_latency_from_parent_ms), fontWeight:600 }}>
              {svc.avg_latency_from_parent_ms}ms
            </div>
          )}
        </div>
      ))}
    </div>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  COMMAND PALETTE
// ═══════════════════════════════════════════════════════════════════════════
function CommandPalette({ graph, incidents, onGo, onClose, T }) {
  const [q, setQ] = useState('')
  const ref = useRef(null)

  useEffect(() => { ref.current?.focus() }, [])

  const cmds = [
    ...((graph.nodes||[]).map(n => ({ label:`Go to ${n.id}`, action: () => onGo('topology', n.id) }))),
    { label:'Service Map', action: () => onGo('topology') },
    { label:'Incidents', action: () => onGo('incidents') },
    { label:'Traces', action: () => onGo('traces') },
    { label:'Blast Radius', action: () => onGo('blast') },
    ...(incidents.filter(i=>i.status==='open').map(inc => ({
      label: `Incident: ${inc.title}`, action: () => onGo('incidents')
    }))),
  ]

  const filtered = q ? cmds.filter(c => c.label.toLowerCase().includes(q.toLowerCase())) : cmds

  return (
    <div style={{ position:'fixed', inset:0, background:'rgba(0,0,0,0.5)', display:'flex', alignItems:'flex-start', justifyContent:'center', paddingTop:80, zIndex:1000001, pointerEvents:'auto' }}
      onClick={onClose}>
      <div style={{ width:480, maxWidth:'90vw', background: T.panel.background, borderRadius:12, overflow:'hidden', boxShadow:'0 20px 60px rgba(0,0,0,0.4)' }}
        onClick={e => e.stopPropagation()}>
        <input ref={ref} value={q} onChange={e => setQ(e.target.value)}
          placeholder="Search services, incidents, views…"
          style={{ width:'100%', padding:'14px 16px', border:'none', outline:'none', fontSize:15, background: T.headerBg, color: T.text, boxSizing:'border-box' }} />
        <div style={{ maxHeight:320, overflow:'auto' }}>
          {filtered.slice(0, 12).map((c, i) => (
            <div key={i} onClick={c.action}
              style={{ padding:'10px 16px', cursor:'pointer', fontSize:14, color: T.text, borderTop:`1px solid ${T.border}` }}
              onMouseEnter={e => e.currentTarget.style.background = T.sigBg}
              onMouseLeave={e => e.currentTarget.style.background = 'transparent'}>
              {c.label}
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  HELPERS
// ═══════════════════════════════════════════════════════════════════════════
function Btn({ children, onClick, title }) {
  return (
    <button onClick={onClick} title={title} style={{ padding:'5px 10px', border:'1px solid #ffffff30', borderRadius:6, cursor:'pointer', fontSize:12, background:'transparent', color:'inherit' }}>
      {children}
    </button>
  )
}

function Empty({ icon, title, sub, T }) {
  return (
    <div style={{ textAlign:'center', padding:48 }}>
      <div style={{ fontSize:40, marginBottom:12 }}>{icon}</div>
      <div style={{ fontWeight:700, fontSize:16, color: T.text, marginBottom:6 }}>{title}</div>
      <div style={{ fontSize:13, color: T.muted }}>{sub}</div>
    </div>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  THEMES
// ═══════════════════════════════════════════════════════════════════════════
const LIGHT = {
  accent:    '#6366f1',
  text:      '#111827',
  muted:     '#6b7280',
  border:    '#e5e7eb',
  bg:        '#f9fafb',
  card:      '#ffffff',
  headerBg:  '#ffffff',
  tabsBg:    '#f3f4f6',
  sigBg:     '#f3f4f6',
  panel: { background:'#ffffff', boxShadow:'0 20px 60px rgba(0,0,0,0.15)', border:'1px solid #e5e7eb' },
}

const DARK = {
  accent:    '#818cf8',
  text:      '#f9fafb',
  muted:     '#9ca3af',
  border:    '#374151',
  bg:        '#111827',
  card:      '#1f2937',
  headerBg:  '#1f2937',
  tabsBg:    '#1f2937',
  sigBg:     '#374151',
  panel: { background:'#111827', boxShadow:'0 20px 60px rgba(0,0,0,0.5)', border:'1px solid #374151' },
}

// ═══════════════════════════════════════════════════════════════════════════
//  STYLES
// ═══════════════════════════════════════════════════════════════════════════
const S = {
  fab: {
    position:'fixed', width:52, height:52, borderRadius:'50%',
    border:'none', cursor:'pointer', display:'flex', alignItems:'center', justifyContent:'center',
    boxShadow:'0 4px 20px rgba(0,0,0,0.3)', transition:'transform 0.15s',
  },
  badge: {
    position:'absolute', top:-4, right:-4, background:'#ef4444', color:'#fff',
    fontSize:10, fontWeight:700, borderRadius:'50%', width:18, height:18,
    display:'flex', alignItems:'center', justifyContent:'center',
  },
  panel: {
    position:'fixed', right:16, bottom:16, width:'min(820px, 95vw)', height:'min(680px, 90vh)',
    borderRadius:16, display:'flex', flexDirection:'column', overflow:'hidden',
  },
  header: {
    display:'flex', alignItems:'center', justifyContent:'space-between',
    padding:'10px 16px', gap:12, flexWrap:'wrap',
  },
  sigCard: {
    padding:'4px 10px', borderRadius:8, minWidth:80, textAlign:'center',
  },
  tabs: {
    display:'flex', gap:0, padding:'0 12px',
  },
  tab: {
    padding:'8px 14px', border:'none', cursor:'pointer', fontSize:13, fontWeight:500,
    display:'flex', alignItems:'center', gap:6, transition:'color 0.15s',
  },
  tabBadge: {
    fontSize:10, borderRadius:10, padding:'1px 6px', color:'#fff', fontWeight:700,
  },
  btn: {
    padding:'7px 14px', borderRadius:7, border:'none', cursor:'pointer', fontSize:13, fontWeight:500,
  },
}
