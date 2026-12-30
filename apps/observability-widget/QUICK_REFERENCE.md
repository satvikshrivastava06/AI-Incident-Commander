# ⚡ Observability Widget - Quick Reference

## 🚀 URLs

| Service | URL | Status |
|---------|-----|--------|
| **Zmart Shopping Site** | http://localhost:5173/ | ✅ RUNNING |
| **Widget Dev Server** | http://localhost:8012/ | ✅ RUNNING |
| **Standalone Test** | http://localhost:8012/test-standalone.html | ✅ RUNNING |

---

## ⌨️ Keyboard Shortcuts

| Shortcut | Action |
|----------|--------|
| `Cmd+K` / `Ctrl+K` | Open command palette |
| `Cmd+D` / `Ctrl+D` | Toggle dark mode |
| `Escape` | Close overlay |
| `Tab` | Navigate between tabs |
| `Enter` | Select item in command palette |

---

## 📊 Widget Tabs

| Tab | Icon | Purpose | Key Feature |
|-----|------|---------|-------------|
| **Topology** | 📊 | Service graph | Interactive nodes, click to filter |
| **Traces** | 🔍 | Request flow | Waterfall timeline, span details |
| **Metrics** | 📈 | Golden signals | Latency, traffic, errors, saturation |
| **Alerts** | 🚨 | Incidents | Grouped by service, severity filters |
| **Logs** | 📄 | Log stream | Service/severity/time filtering |

---

## 🎨 Health Status Colors

| Color | Status | Error Rate | Meaning |
|-------|--------|------------|---------|
| 🟢 Green | Healthy | < 1% | Service operating normally |
| 🟡 Yellow | Degraded | 1-10% | Service experiencing issues |
| 🔴 Red | Down | > 10% | Service critically impaired |
| ⚪ Gray | Unknown | N/A | No recent data |

---

## 📈 Golden Signals

| Metric | Description | Threshold |
|--------|-------------|-----------|
| **Latency P95** | 95th percentile response time | < 500ms |
| **Traffic** | Requests per second | Varies by service |
| **Errors** | Error rate percentage | < 1% |
| **Saturation** | CPU/Memory utilization | < 80% |

---

## 🔧 Configuration Options

```javascript
window.ObservabilityConfig = {
  // Required
  apiBaseUrl: 'http://localhost:8006',
  
  // Optional
  apiKey: 'secret',              // Authentication
  refreshInterval: 5000,         // Poll interval (ms)
  enableDarkMode: false,         // Theme
  position: 'bottom-right'       // Button position
};
```

### Position Options:
- `bottom-right` (default)
- `bottom-left`
- `top-right`
- `top-left`

---

## 🔗 URL State Parameters

| Parameter | Values | Example |
|-----------|--------|---------|
| `obs_view` | topology, traces, metrics, alerts, logs | `?obs_view=topology` |
| `obs_service` | Service name | `?obs_service=payment` |
| `obs_time` | 15m, 1h, 6h, 24h | `?obs_time=1h` |
| `obs_dark` | 0, 1 | `?obs_dark=1` |

**Example shareable URL:**
```
http://localhost:5173/?obs_view=traces&obs_service=payment&obs_time=1h&obs_dark=1
```

---

## 🎯 Command Palette Actions

Type in command palette (`Cmd+K`):

| Command | Action |
|---------|--------|
| `payment` | Filter to Payment Service |
| `topology` | Switch to Topology view |
| `traces` | Switch to Traces view |
| `dark mode` | Toggle dark mode |
| `clear` | Clear all filters |

---

## 📦 Integration Code

### Minimal:
```html
<script>
  window.ObservabilityConfig = {
    apiBaseUrl: 'http://localhost:8006'
  };
</script>
<script src="http://localhost:8012/widget.iife.js"></script>
```

### Full:
```html
<script>
  window.ObservabilityConfig = {
    apiBaseUrl: 'http://localhost:8006',
    apiKey: 'your-secret-key',
    refreshInterval: 5000,
    enableDarkMode: false,
    position: 'bottom-right'
  };
</script>
<script src="http://localhost:8012/widget.iife.js"></script>
```

---

## 🐛 Troubleshooting

| Problem | Solution |
|---------|----------|
| Button not visible | Check browser console for errors |
| No data in overlay | Verify `apiBaseUrl` configuration |
| CORS errors | Add CORS headers to backend API |
| Widget conflicts | Change `position` config |
| Slow loading | Increase `refreshInterval` |

---

## 📊 Backend API Endpoints

| Endpoint | Method | Purpose |
|----------|--------|---------|
| `/api/topology` | GET | Service graph data |
| `/api/traces` | GET | Distributed traces |
| `/api/metrics` | GET | Golden signals + custom metrics |
| `/api/alerts` | GET | Active incidents/alerts |
| `/api/logs` | GET | Filtered log stream |

**Query params:** `?service=X&time=1h&severity=high`

---

## 🏗️ Build & Deploy

### Development:
```bash
cd apps/observability-widget
npm run dev  # Port 8012
```

### Production Build:
```bash
npm run build
# Output: dist/widget.iife.js (151 KB gzipped)
```

### Deploy to CDN:
```bash
# AWS S3
aws s3 cp dist/widget.iife.js s3://your-bucket/observability/v1.0.0/

# Then update production HTML to:
<script src="https://cdn.yourcompany.com/observability/v1.0.0/widget.iife.js"></script>
```

---

## 🎯 Demo Checklist

- [ ] Open http://localhost:5173/
- [ ] Click floating button (bottom-right)
- [ ] Navigate all 5 tabs
- [ ] Click on a service in Topology
- [ ] Try `Cmd+K` command palette
- [ ] Toggle dark mode with `Cmd+D`
- [ ] Check URL state updates
- [ ] Copy URL and open in new tab
- [ ] Test on mobile viewport
- [ ] Record demo video

---

## 📞 Support

| Resource | Location |
|----------|----------|
| Full docs | `README.md` |
| Feature guide | `OBSERVABILITY_WIDGET_GUIDE.md` |
| Demo status | `CURRENT_DEMO_STATUS.md` |
| System arch | `SYSTEM_ARCHITECTURE.md` |

---

**🎉 Widget is PRODUCTION READY!**

Test now: http://localhost:5173/
