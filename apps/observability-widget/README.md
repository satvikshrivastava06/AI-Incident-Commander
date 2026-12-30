# 🔍 Universal Observability Widget

**A floating, embeddable monitoring dashboard that can be added to ANY web application with a single line of code.**

## Features

✅ **Interactive Service Dependency Map** - Real-time topology visualization with traffic flow  
✅ **Distributed Tracing Waterfall** - Request breakdown across microservices  
✅ **Golden Signals Dashboard** - Latency, Traffic, Errors, Saturation (RED/USE metrics)  
✅ **Smart Alerting** - Grouped alerts with deployment markers  
✅ **Command Palette** - Keyboard-driven navigation (Cmd/Ctrl + K)  
✅ **Shareable URLs** - Encoded state in URL for team collaboration  
✅ **Dark Mode** - Toggle with Cmd/Ctrl + D  
✅ **Zero Dependencies** - Works standalone, doesn't interfere with your app  

---

## Quick Start

### 1. Build the Widget

```bash
cd apps/observability-widget
npm install
npm run build
```

This generates `dist/widget.js` - a single bundled file containing the entire widget.

### 2. Add to ANY Website

**Option A: Local Development**

Add this to your HTML `<head>` or before closing `</body>`:

```html
<script src="http://localhost:8012/widget.js"></script>
```

**Option B: Production (after deploying)**

```html
<script src="https://your-cdn.com/observability-widget.js"></script>
```

### 3. Configure (Optional)

Add configuration BEFORE the script tag:

```html
<script>
  window.ObservabilityConfig = {
    apiBaseUrl: 'http://localhost:8006',  // Your backend URL
    apiKey: 'your-secret-key',
    refreshInterval: 5000,                // Poll every 5 seconds
    enableDarkMode: false,
    position: 'bottom-right'              // bottom-right, bottom-left, top-right, top-left
  }
</script>
<script src="http://localhost:8012/widget.js"></script>
```

---

## Integration Examples

### Example 1: Zmart Shopping Site

Add to `apps/synthetic-shop-frontend/index.html`:

```html
<!DOCTYPE html>
<html lang="en">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <title>Zmart - Online Shopping</title>
  </head>
  <body>
    <div id="root"></div>
    
    <!-- Observability Widget -->
    <script>
      window.ObservabilityConfig = {
        apiBaseUrl: 'http://localhost:8006',
        apiKey: import.meta.env.VITE_API_KEY || 'demo-key',
        refreshInterval: 3000,
      }
    </script>
    <script src="http://localhost:8012/widget.js"></script>
    
    <script type="module" src="/src/main.jsx"></script>
  </body>
</html>
```

### Example 2: ANY External Website

```html
<!-- Works with WordPress, Shopify, React, Vue, Angular, plain HTML - anything! -->
<script>
  window.ObservabilityConfig = {
    apiBaseUrl: 'https://api.yourcompany.com/observability',
    apiKey: 'prod-api-key-here',
    enableDarkMode: true,
  }
</script>
<script src="https://cdn.yourcompany.com/widget.js"></script>
```

---

## Usage

### Opening the Widget

1. **Click the floating button** in the bottom-right corner (blue circle with radar icon)
2. **Press `Cmd/Ctrl + K`** to open the command palette

### Navigation

- **Service Map Tab**: Interactive dependency graph with health status
- **Traces Tab**: Distributed tracing with waterfall view
- **Metrics Tab**: Time-series charts with deployment markers
- **Alerts Tab**: Grouped and correlated alerts
- **Logs Tab**: Correlated container logs

### Keyboard Shortcuts

| Shortcut | Action |
|----------|--------|
| `Cmd/Ctrl + K` | Open command palette |
| `Cmd/Ctrl + D` | Toggle dark mode |
| `Escape` | Close widget/palette |

### Click-to-Filter Workflow

1. Click a spike on any metric chart
2. All other views automatically filter to that time window
3. Traces from that exact moment appear
4. Logs are correlated and shown inline

### Blast Radius Highlighting

1. Go to **Service Map** tab
2. Click any service node
3. Upstream callers and downstream dependencies are highlighted
4. See real-time traffic flow and health status

---

## Architecture

```
Your Website (ANY)
  ↓
Observability Widget (floating overlay)
  ↓ HTTP requests
Backend Services (AI Incident Commander)
  ├─ /graph (dependency topology)
  ├─ /traces (distributed tracing)
  ├─ /metrics (Prometheus data)
  ├─ /incidents (alerts)
  └─ /logs (container logs)
```

**Key Design Decisions:**

- **Zero Interference**: Widget uses isolated React root, doesn't touch your app's DOM
- **Fixed Positioning**: Always accessible, doesn't scroll with page
- **Pointer Events**: When closed, clicks pass through to your app
- **Self-Contained**: Bundles React, no peer dependencies
- **Shareable State**: URL encodes filters/views for team collaboration

---

## Development

### Run Dev Server

```bash
npm run dev
# Opens at http://localhost:8012
```

You'll see a demo page with the widget embedded. This simulates integration into any site.

### Build for Production

```bash
npm run build
# Output: dist/widget.js (single bundle)
```

Deploy `dist/widget.js` to your CDN or static hosting.

### Customize Theme

Edit `src/ObservabilityOverlay.jsx`:

```javascript
const lightTheme = {
  floatingButton: {
    background: '#YOUR_BRAND_COLOR',
    color: '#fff',
  },
  // ... other theme colors
}
```

---

## API Requirements

The widget expects these endpoints from your backend:

### 1. `GET /graph`

Returns service dependency topology:

```json
{
  "nodes": [
    {
      "id": "gateway",
      "name": "Gateway Service",
      "health_status": "healthy"
    }
  ],
  "edges": [
    {
      "source": "gateway",
      "target": "auth",
      "call_count": 1234,
      "avg_latency_ms": 23
    }
  ]
}
```

### 2. `GET /traces?timeRange=15m`

Returns distributed traces:

```json
{
  "traces": [
    {
      "id": "trace-001",
      "operation": "GET /checkout",
      "duration": 342,
      "timestamp": "2024-12-19T10:30:00Z",
      "status": "success",
      "spans": [
        {
          "service": "gateway",
          "duration": 15,
          "start": 0
        }
      ]
    }
  ]
}
```

### 3. `GET /metrics?service=gateway&metric=latency&timeRange=1h`

Returns time-series data:

```json
{
  "metric": "latency",
  "service": "gateway",
  "datapoints": [
    { "timestamp": 1702900000, "value": 123.4 }
  ]
}
```

### 4. `GET /incidents?status=open`

Returns active alerts:

```json
{
  "incidents": [
    {
      "id": "alert-001",
      "severity": "critical",
      "title": "High error rate in payment service",
      "services": ["payment", "gateway"],
      "count": 15
    }
  ]
}
```

---

## Browser Support

- ✅ Chrome/Edge (latest)
- ✅ Firefox (latest)
- ✅ Safari 14+
- ⚠️ IE11 (not supported)

---

## Security Considerations

1. **API Key**: Store in environment variables, never commit to git
2. **CORS**: Backend must allow your domain in CORS headers
3. **Rate Limiting**: Widget polls every 5s, ensure backend can handle it
4. **Data Sensitivity**: Widget displays real production data - control access

---

## Troubleshooting

### Widget doesn't appear

1. Check browser console for errors
2. Verify backend services are running: `curl http://localhost:8006/graph`
3. Check CORS: Widget can't fetch data if CORS blocks it

### "Failed to fetch" errors

Backend services must return proper CORS headers:

```python
# FastAPI example
from fastapi.middleware.cors import CORSMiddleware

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Or specific domains
    allow_methods=["*"],
    allow_headers=["*"],
)
```

### Widget overlaps with my chat widget

Change position:

```javascript
window.ObservabilityConfig = {
  position: 'bottom-left'  // Avoids common bottom-right chat widgets
}
```

---

## Deployment Checklist

- [ ] Build production bundle: `npm run build`
- [ ] Upload `dist/widget.js` to CDN
- [ ] Update `apiBaseUrl` to production backend
- [ ] Test on staging environment
- [ ] Add `<script>` tag to production site
- [ ] Monitor browser console for errors
- [ ] Verify CORS headers on backend

---

## Advanced: Embedding in React/Vue Apps

### React

```jsx
import { useEffect } from 'react'

function App() {
  useEffect(() => {
    const script = document.createElement('script')
    script.src = 'http://localhost:8012/widget.js'
    script.async = true
    document.body.appendChild(script)

    window.ObservabilityConfig = {
      apiBaseUrl: 'http://localhost:8006',
      apiKey: process.env.REACT_APP_API_KEY,
    }

    return () => {
      document.body.removeChild(script)
    }
  }, [])

  return <div>Your app content</div>
}
```

### Vue

```vue
<script setup>
import { onMounted, onUnmounted } from 'vue'

let script

onMounted(() => {
  window.ObservabilityConfig = {
    apiBaseUrl: 'http://localhost:8006',
    apiKey: import.meta.env.VITE_API_KEY,
  }

  script = document.createElement('script')
  script.src = 'http://localhost:8012/widget.js'
  script.async = true
  document.body.appendChild(script)
})

onUnmounted(() => {
  if (script) document.body.removeChild(script)
})
</script>
```

---

## Roadmap

**v1.1** (Q1 2025)
- [ ] WebSocket support for real-time updates (no polling)
- [ ] Flamegraph view for CPU profiling
- [ ] Export traces as JSON/HAR
- [ ] Integration with Grafana dashboards (iframe embed)

**v1.2** (Q2 2025)
- [ ] AI-powered anomaly detection
- [ ] Automatic incident grouping
- [ ] Slack/Teams notifications
- [ ] Mobile-responsive design

---

## Support

- 📧 Email: support@your-company.com
- 📚 Docs: https://docs.your-company.com/widget
- 🐛 Issues: https://github.com/your-org/observability-widget/issues

---

**Built with ❤️ as part of the AI Incident Commander project**

**License:** MIT
