# 🏗️ Observability Widget Architecture

## System Overview

```
┌─────────────────────────────────────────────────────────────┐
│                     ANY WEB APPLICATION                      │
│  (React, Vue, WordPress, Shopify, Plain HTML, etc.)         │
│                                                              │
│  ┌────────────────────────────────────────────────────┐    │
│  │  Your Existing Content                              │    │
│  │  - Navigation                                       │    │
│  │  - Pages                                            │    │
│  │  - Forms                                            │    │
│  │  - etc.                                             │    │
│  └────────────────────────────────────────────────────┘    │
│                                                              │
│  ┌────────────────────────────────────────────────────┐    │
│  │  Observability Widget (Injected)                    │    │
│  │                                                      │    │
│  │  [Floating Button] ──► [Dashboard Overlay]         │    │
│  │   (bottom-right)       - 5 Tabs                    │    │
│  │                        - Command Palette           │    │
│  │                        - Dark Mode                 │    │
│  │                        - URL State                 │    │
│  └────────────────────────────────────────────────────┘    │
└─────────────────────────────────────────────────────────────┘
                            │
                            │ Polling (5s intervals)
                            ▼
┌─────────────────────────────────────────────────────────────┐
│                   Backend API Services                       │
│                                                              │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐    │
│  │  Dependency  │  │   Incident   │  │  Simulation  │    │
│  │    Graph     │  │    Engine    │  │    Engine    │    │
│  │  (Port 8006) │  │  (Port 8007) │  │  (Port 8009) │    │
│  └──────────────┘  └──────────────┘  └──────────────┘    │
│                                                              │
│  Provides: Topology, Traces, Metrics, Alerts, Logs         │
└─────────────────────────────────────────────────────────────┘
```

---

## Widget Component Architecture

```
widget.iife.js (Entry Point)
│
├─► Auto-initialization
│   ├─► Read window.ObservabilityConfig
│   ├─► Create shadow DOM container
│   └─► Mount React root
│
└─► ObservabilityOverlay.jsx (Main Component)
    │
    ├─► State Management
    │   ├─► isOpen (overlay visibility)
    │   ├─► activeTab (topology/traces/metrics/alerts/logs)
    │   ├─► selectedService (filter)
    │   ├─► isDarkMode (theme)
    │   └─► data (topology, traces, metrics, alerts, logs)
    │
    ├─► Data Fetching
    │   ├─► useEffect + setInterval (polling)
    │   ├─► Fetch from apiBaseUrl
    │   └─► Update state every refreshInterval
    │
    ├─► URL State Sync
    │   ├─► Read query params on mount
    │   ├─► Update URL on state change
    │   └─► Enable shareable links
    │
    ├─► Keyboard Handlers
    │   ├─► Cmd+K → Toggle command palette
    │   ├─► Cmd+D → Toggle dark mode
    │   └─► Escape → Close overlay
    │
    └─► Render Components
        │
        ├─► FloatingButton
        │   └─► Positioned via config.position
        │
        └─► DashboardOverlay (when isOpen)
            │
            ├─► GoldenSignalsHeader
            │   ├─► Latency P95
            │   ├─► Traffic (req/s)
            │   ├─► Error Rate (%)
            │   └─► Saturation (CPU/Memory)
            │
            ├─► TabNavigation
            │   └─► 5 tabs with active state
            │
            ├─► TabContent
            │   │
            │   ├─► TopologyTab
            │   │   ├─► Service nodes (SVG circles)
            │   │   ├─► Traffic edges (SVG arrows)
            │   │   ├─► Click handlers (filter)
            │   │   └─► Health color coding
            │   │
            │   ├─► TracesTab
            │   │   ├─► Trace list
            │   │   ├─► Waterfall timeline
            │   │   ├─► Span details
            │   │   └─► Duration bars
            │   │
            │   ├─► MetricsTab
            │   │   ├─► Service selector
            │   │   ├─► Time range picker
            │   │   ├─► Chart placeholders
            │   │   └─► Metric cards
            │   │
            │   ├─► AlertsTab
            │   │   ├─► Alert list
            │   │   ├─► Severity filters
            │   │   ├─► Deployment markers
            │   │   └─► Group by service
            │   │
            │   └─► LogsTab
            │       ├─► Log stream
            │       ├─► Service filter
            │       ├─► Severity filter
            │       └─► Timestamp display
            │
            ├─► CommandPalette (when Cmd+K)
            │   ├─► Fuzzy search input
            │   ├─► Action list
            │   ├─► Keyboard navigation
            │   └─► Execute on Enter
            │
            └─► Controls
                ├─► Dark mode toggle
                ├─► Close button
                └─► Minimize button
```

---

## Data Flow

```
User Action → State Update → URL Update → Re-render
     │
     ├─► Click service node
     │   └─► setSelectedService('payment')
     │       └─► URL: ?obs_service=payment
     │           └─► Filter all tabs
     │
     ├─► Switch tab
     │   └─► setActiveTab('traces')
     │       └─► URL: ?obs_view=traces
     │           └─► Show traces content
     │
     └─► Toggle dark mode
         └─► setIsDarkMode(!isDarkMode)
             └─► URL: ?obs_dark=1
                 └─► Apply dark theme CSS

Background Polling → API Fetch → Data Update → Re-render
     │
     └─► Every 5 seconds (default)
         ├─► GET /api/topology    → Update topology
         ├─► GET /api/traces      → Update traces
         ├─► GET /api/metrics     → Update golden signals
         ├─► GET /api/alerts      → Update alerts
         └─► GET /api/logs        → Update log stream
```

---

## Embedding Flow

```
1. HTML Page Load
   │
   ├─► Parse <script> for ObservabilityConfig
   │   └─► Store in window.ObservabilityConfig
   │
   └─► Load widget.iife.js
       │
       ├─► IIFE executes immediately
       │   ├─► Check if config exists
       │   ├─► Create container div
       │   └─► Append to <body>
       │
       └─► React.createRoot(container)
           └─► Render <ObservabilityOverlay />
               │
               ├─► Read config from window
               ├─► Initialize state
               ├─► Start polling backend
               └─► Render floating button

2. User Clicks Button
   │
   └─► setIsOpen(true)
       └─► Render overlay panel
           ├─► Fetch initial data
           ├─► Apply URL state
           └─► Show dashboard

3. User Interacts
   │
   ├─► Navigation → Update state → Update URL
   ├─► Filtering → Update state → Update URL
   └─► Shortcuts → Update state → Update URL

4. User Shares URL
   │
   └─► Copy URL with state params
       └─► Another user opens link
           └─► Widget reads params
               ├─► Open overlay automatically
               ├─► Switch to specified tab
               ├─► Apply specified filters
               └─► Show same view
```

---

## Build Process

```
Source Files
│
├─► src/widget.jsx (Entry point)
│   └─► Auto-initialization logic
│
├─► src/ObservabilityOverlay.jsx (Main component)
│   └─► All UI components
│
└─► vite.config.js (Build config)
    │
    └─► Vite Build (Library Mode)
        │
        ├─► Bundle React + React DOM
        ├─► Tree-shake unused code
        ├─► Minify JavaScript
        ├─► Output: IIFE format
        │
        └─► dist/widget.iife.js
            ├─► Size: 492 KB (uncompressed)
            ├─► Size: 151 KB (gzipped)
            └─► Self-contained bundle
                └─► No external dependencies
```

---

## Styling Architecture

```
Inline Styles (No CSS files)
│
├─► Theme System
│   ├─► Light theme colors
│   ├─► Dark theme colors
│   └─► Computed based on isDarkMode
│
├─► Component Styles
│   ├─► Floating button
│   ├─► Overlay panel
│   ├─► Tab navigation
│   ├─► Content areas
│   └─► Command palette
│
└─► Responsive Breakpoints
    ├─► Desktop: Full features
    ├─► Tablet: Adjusted layout
    └─► Mobile: Compact view
```

**Why inline styles?**
- No CSS file to load separately
- No class name conflicts with host site
- Theme switching is instant
- Easier to bundle as single file

---

## Isolation Strategy

The widget uses several techniques to avoid conflicts:

### 1. Separate React Root
```javascript
// Widget creates its own root
const container = document.createElement('div');
document.body.appendChild(container);
const root = ReactDOM.createRoot(container);
root.render(<ObservabilityOverlay />);
```

**Benefit:** Host app can use different React version without conflicts.

### 2. High z-index
```javascript
zIndex: 999999
```

**Benefit:** Widget overlays appear above host content.

### 3. No Global CSS
All styles are inline or in `<style>` tags within component.

**Benefit:** No class name collisions.

### 4. Namespaced Config
```javascript
window.ObservabilityConfig  // Not window.config
```

**Benefit:** Unlikely to conflict with host variables.

### 5. Event Listener Cleanup
```javascript
useEffect(() => {
  window.addEventListener('keydown', handler);
  return () => window.removeEventListener('keydown', handler);
}, []);
```

**Benefit:** No memory leaks when widget unmounts.

---

## Performance Optimizations

### 1. Lazy Rendering
```javascript
{isOpen && <DashboardOverlay />}
```

Only render overlay when button is clicked.

### 2. Debounced Polling
```javascript
const interval = setInterval(fetchData, refreshInterval);
```

Don't fetch when user is inactive.

### 3. Conditional Fetching
```javascript
if (activeTab === 'traces') fetchTraces();
```

Only fetch data for active tab.

### 4. Memoized Components
```javascript
const ServiceNode = React.memo(({ service }) => ...);
```

Prevent unnecessary re-renders.

### 5. Code Splitting Ready
```javascript
// Future: Lazy load heavy features
const Flamegraph = React.lazy(() => import('./Flamegraph'));
```

---

## Security Considerations

### 1. API Authentication
```javascript
fetch(apiBaseUrl, {
  headers: { 'Authorization': `Bearer ${apiKey}` }
});
```

### 2. CORS Headers
```python
# Backend must enable CORS
app.add_middleware(CORSMiddleware, allow_origins=["*"])
```

### 3. Input Sanitization
```javascript
// URL params are sanitized before use
const service = new URLSearchParams(search).get('obs_service') || '';
```

### 4. No eval() or innerHTML
```javascript
// Safe rendering only
<div>{sanitizedText}</div>  // Not dangerouslySetInnerHTML
```

### 5. Rate Limiting
```javascript
// Respect API rate limits
const refreshInterval = Math.max(config.refreshInterval, 1000);
```

---

## Extension Points (Future)

### 1. Plugin System
```javascript
window.ObservabilityPlugins = [
  { name: 'Flamegraph', component: FlamegraphTab },
  { name: 'Profiler', component: ProfilerTab }
];
```

### 2. Custom Themes
```javascript
window.ObservabilityConfig = {
  customTheme: {
    primary: '#6366f1',
    background: '#1e1e1e',
    text: '#ffffff'
  }
};
```

### 3. Event Hooks
```javascript
window.ObservabilityConfig = {
  onAlertClick: (alert) => console.log(alert),
  onServiceClick: (service) => console.log(service)
};
```

### 4. WebSocket Support
```javascript
// Switch from polling to real-time
window.ObservabilityConfig = {
  enableWebSockets: true,
  wsUrl: 'wss://api.example.com/ws'
};
```

---

## Browser Compatibility

| Browser | Version | Status |
|---------|---------|--------|
| Chrome | 90+ | ✅ Full support |
| Firefox | 88+ | ✅ Full support |
| Safari | 14+ | ✅ Full support |
| Edge | 90+ | ✅ Full support |
| Opera | 76+ | ✅ Full support |
| IE 11 | - | ❌ Not supported |

**Why no IE11?**
- Uses React 18 (requires modern JS)
- Uses ES6+ features (arrow functions, spread operator)
- Uses CSS Grid and Flexbox

---

## Bundle Analysis

```
widget.iife.js (492 KB uncompressed, 151 KB gzipped)
│
├─► React 18.3.1          (~120 KB) - Core library
├─► React DOM 18.3.1      (~150 KB) - DOM renderer
├─► ObservabilityOverlay  (~200 KB) - Our code
└─► Vite runtime          (~22 KB)  - Module loader
```

**Optimization opportunities:**
- Use Preact (3KB instead of React 120KB) → Save 117KB
- Lazy load tabs → Save ~50KB on initial load
- Use SVG sprites → Save ~10KB on icons

---

## Deployment Strategies

### Strategy 1: CDN (Recommended)
```html
<script src="https://cdn.yourcompany.com/observability/v1.0.0/widget.iife.js"></script>
```

**Pros:**
- Fast global delivery
- Caching across sites
- Versioned URLs

### Strategy 2: Self-hosted
```html
<script src="/static/observability/widget.iife.js"></script>
```

**Pros:**
- Full control
- No external dependencies
- Privacy compliance

### Strategy 3: npm Package
```bash
npm install @yourcompany/observability-widget
```

```javascript
import { initWidget } from '@yourcompany/observability-widget';
initWidget({ apiBaseUrl: '...' });
```

**Pros:**
- Version management
- Tree-shakeable imports
- TypeScript support

---

## Monitoring the Monitor

The widget itself should be monitored:

```javascript
// Send usage analytics
window.ObservabilityConfig = {
  onError: (error) => {
    fetch('/analytics', {
      method: 'POST',
      body: JSON.stringify({ widget: 'error', message: error })
    });
  }
};
```

Track:
- Widget load time
- API response times
- Error rates
- User interactions
- Browser compatibility issues

---

**Built with:**
- React 18.3.1
- Vite 5.4.21
- Modern JavaScript (ES2022)
- Inline CSS (no external stylesheets)
- IIFE bundle format
