# Quick Start Guide - AI Incident Commander

## Step 1: Start Docker Desktop

**Before running the services, make sure Docker Desktop is running.**

- Open Docker Desktop application
- Wait for it to say "Docker Desktop is running"

## Step 2: Start all backend services

Open a terminal and run:

```bash
cd "D:/AI Incident Commander/ai-incident-commander/infra"
docker-compose up -d
```

Wait ~30-60 seconds for all services to start. Check status:

```bash
docker-compose ps
```

All services should show "Up" or "Up (healthy)".

## Step 3: Start the Synthetic Shop frontend

Open another terminal and run:

```bash
cd "D:/AI Incident Commander/ai-incident-commander/apps/synthetic-shop-frontend"
npm run dev
```

## Step 4: Open the UI

Open your browser to: **http://localhost:5173**

You should see a beautiful e-commerce storefront with:
- Product catalog (Wireless Mouse, Mechanical Keyboard, USB-C Hub, etc.)
- Shopping cart
- Checkout flow
- Service health indicator

## Step 5: Generate traffic and see the demo

1. **Add products to cart** - Click "Add to Cart" on any product
2. **Open the cart** - Click the 🛒 icon in the header
3. **Checkout** - Click "Proceed to Checkout"
4. **Complete purchase** - Use default credentials (demo_user / demo_pass) and click "Pay"

Each checkout flows through:
- Gateway (8005) → Auth (8001) → Payment (8002) → Inventory (8000) → Recommendation (8003)

This generates:
- **Distributed traces** (spans showing the full request path)
- **Metrics** (latency, error rates, throughput)
- **Logs** (structured logs from each service)

## Step 6: View observability data

- **Grafana**: http://localhost:3000 (login: admin/admin)
  - View pre-configured dashboards
  - Explore traces in the Tempo datasource
- **Prometheus**: http://localhost:9090
  - Query raw metrics
- **Gateway API**: http://localhost:8005/health
  - Check service health directly

## Architecture

```
┌───────────────────────────────────────────────────────────┐
│                    Synthetic Shop UI                      │
│              (React - http://localhost:5173)              │
└─────────────────────────┬─────────────────────────────────┘
                          │ HTTP POST /checkout
                          v
                   ┌──────────────┐
                   │   Gateway    │  :8005
                   └──────┬───────┘
                          │
         ┌────────────────┼────────────────┐
         │                │                │
         v                v                v
    ┌────────┐      ┌──────────┐     ┌──────────┐
    │  Auth  │      │ Payment  │     │Inventory │
    │ :8001  │      │  :8002   │     │  :8000   │
    └────────┘      └────┬─────┘     └──────────┘
                         │
                    ┌────┴────┐
                    │         │
                    v         v
               ┌────────┐ ┌───────┐
               │Postgres│ │ Redis │
               │ :5432  │ │ :6379 │
               └────────┘ └───────┘

All services emit telemetry:
  → OpenTelemetry Collector → Tempo (traces)
  → Prometheus (metrics)
  → Loki (logs)
```

## Troubleshooting

### "Docker daemon not running"
Start Docker Desktop and wait for it to fully start.

### "Port already in use"
Another application is using one of the ports. Options:
1. Stop the conflicting application
2. Edit `docker-compose.yml` and change the port mappings

### "502 Bad Gateway" when clicking Checkout
The backend services haven't fully started yet. Wait 30 more seconds and try again.

Check logs:
```bash
docker-compose logs gateway
docker-compose logs payment-service
```

### Frontend shows "Gateway Unreachable"
Make sure docker-compose is running:
```bash
docker-compose ps
```

### Services won't start - "password required"
This shouldn't happen anymore since we've set passwords in `.env`, but if you see this error, check that `infra/.env` has actual values (not CHANGE_ME).

## What's Next?

The current system demonstrates **Stage 1** of the roadmap - basic telemetry collection and microservice orchestration.

Next milestones:
- **Dependency graph discovery** - Auto-build the service topology from traces
- **Anomaly detection** - Flag unusual metrics patterns
- **Root cause analysis** - Pinpoint which service caused an incident
- **Incident dashboard** - UI to visualize incidents and recommendations
- **Chaos engineering** - Inject faults and watch the system respond

See `AI_Incident_Commander_Developer_Roadmap.md` for the full plan.
