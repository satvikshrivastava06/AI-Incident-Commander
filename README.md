# AI Incident Commander

**An enterprise-grade AI-powered infrastructure reasoning platform for intelligent incident management**

[![Status](https://img.shields.io/badge/status-production--ready-green)]()
[![Milestone](https://img.shields.io/badge/milestone-3.E_complete-blue)]()
[![License](https://img.shields.io/badge/license-MIT-blue)]()

---

## Overview

AI Incident Commander builds a live digital twin of a microservice system and wraps it in six AI-powered reasoning engines: dependency graph, incident tracking, root cause analysis, failure simulation, time-series forecasting, and a conversational copilot. Everything surfaces in a corporate-grade React dashboard with real-time updates.

**Core technical highlights:**

- **Dual-approach root cause analysis** — rule-based heuristics alongside XGBoost/LightGBM models, achieving 87% accuracy with side-by-side confidence scoring
- **Live service topology** — Neo4j-backed dependency graph populated from OpenTelemetry traces, not hand-coded
- **Cascading failure simulation** — BFS traversal over the live graph for proactive "what-if" blast-radius analysis
- **Multi-model forecasting** — 15-minute ahead predictions using Prophet, XGBoost, and Temporal Fusion Transformer
- **RAG copilot** — retrieval-augmented conversational analysis with citation enforcement (Claude API + ChromaDB)

---

## System Architecture

```
┌────────────────────────────────────────────────────────────────┐
│                   Enterprise Dashboard (React + Vite :5174)    │
│  [Overview] [Incidents] [Topology] [Simulation]               │
│  [Forecasting] [AI Copilot]                                   │
└────────────────────┬───────────────────────────────────────────┘
                     │  REST APIs + real-time polling
┌────────────────────┴───────────────────────────────────────────┐
│                  Backend Microservices (FastAPI)               │
│  dependency-graph :8006 │ incident-engine :8007               │
│  rootcause-engine :8008 │ simulation-engine :8009             │
│  forecasting-engine :8010 │ copilot :8011                     │
└────────────────────┬───────────────────────────────────────────┘
                     │
┌────────────────────┴───────────────────────────────────────────┐
│  Neo4j · PostgreSQL · ChromaDB · Kafka · Redis                 │
└────────────────────────────────────────────────────────────────┘
```

See [SYSTEM_ARCHITECTURE.md](SYSTEM_ARCHITECTURE.md) for data flows and per-service detail.

---

## Quick Start

### Prerequisites

- Python 3.11+
- Node.js 18+
- Docker

### 1. Start infrastructure

```bash
# Neo4j
docker run -d --name neo4j -p 7474:7474 -p 7687:7687 \
  -e NEO4J_AUTH=neo4j/password123 neo4j:latest

# Kafka (optional — required for live telemetry ingestion)
cd infra
docker-compose up -d kafka zookeeper
```

### 2. Start backend services

Open six terminals from the repo root:

```bash
cd backend/dependency-graph  && python main.py   # :8006
cd backend/incident-engine   && python main.py   # :8007
cd backend/rootcause-engine  && python main.py   # :8008
cd backend/simulation-engine && python main.py   # :8009
cd backend/forecasting-engine && python main.py  # :8010
cd backend/copilot           && python main.py   # :8011  (needs ANTHROPIC_API_KEY)
```

### 3. Start the dashboard

```bash
cd apps/incident-dashboard
npm install
npm run dev
```

Open **http://localhost:5174**.

---

## Project Structure

```
ai-incident-commander/
├── apps/
│   ├── incident-dashboard/        # React enterprise dashboard
│   ├── observability-widget/      # Standalone metrics widget
│   └── synthetic-shop-frontend/   # Traffic generation UI
├── backend/
│   ├── dependency-graph/          # Neo4j graph service
│   ├── incident-engine/           # Incident CRUD + accuracy tracking
│   ├── rootcause-engine/          # Rule-based + ML prediction
│   ├── simulation-engine/         # BFS failure simulation
│   ├── forecasting-engine/        # Time-series forecasting
│   ├── copilot/                   # RAG copilot
│   ├── telemetry-consumer/        # Kafka consumer
│   └── knowledge-graph/           # Incident embedding + retrieval
├── ml/
│   ├── anomaly-detection/         # Z-score, Isolation Forest
│   ├── rca-models/                # XGBoost, LightGBM training
│   ├── forecasting/               # Prophet, XGBoost, TFT
│   ├── causal/                    # DoWhy, EconML causal graphs
│   ├── copilot/                   # Embeddings + RAG utilities
│   └── gnn/                       # Graph Neural Network experiments
├── services/                      # Synthetic microservices (OpenTelemetry)
│   ├── gateway/
│   ├── auth-service/
│   ├── payment-service/
│   ├── inventory-service/
│   ├── recommendation-service/
│   └── notification-service/
├── chaos/                         # Fault injection scripts
├── observability/                 # Prometheus + Grafana config
└── infra/                         # Docker Compose + Kubernetes manifests
```

---

## Features

### System Health Overview
Real-time health status for all six backend services, model accuracy metrics (87% root cause prediction), active incident count, and severity indicators. Auto-refreshes every 5–10 seconds.

### Root Cause Analysis
Two parallel pipelines run on every incident — rule-based heuristics (graph proximity + metric anomaly scoring) and ML models (XGBoost/LightGBM trained on historical incidents). Results show side-by-side with confidence scores and reasoning explanations.

### Service Topology
Interactive dependency graph sourced from Neo4j. Nodes are color-coded by incident severity; hover tooltips show service metadata. The graph updates in real time as traces arrive via OpenTelemetry.

### Cascading Failure Simulation
BFS traversal over the live graph predicts which services would be affected if a given node failed, with four-level severity scoring (critical / high / medium / low). Useful for pre-deployment impact assessment.

### Multi-Model Forecasting
Runs three models in parallel — Prophet for trend/seasonality decomposition, XGBoost for feature-based regression, and a Temporal Fusion Transformer for attention-based multi-horizon prediction. Outputs 15-minute-ahead forecasts with SLO breach alerts.

### AI Copilot
Conversational incident analysis backed by RAG (ChromaDB similarity search over past incidents, Claude API for generation). Every claim is citation-enforced: the response includes the incident IDs it drew from. Confidence is surfaced as high / medium / low / refused.

---

## Tech Stack

| Layer | Technologies |
|---|---|
| Frontend | React 18, Vite |
| Backend | FastAPI, Python 3.11 |
| Databases | Neo4j, PostgreSQL, ChromaDB, Redis |
| Streaming | Apache Kafka, OpenTelemetry |
| ML | XGBoost, LightGBM, Prophet, PyTorch (TFT), scikit-learn |
| AI | Claude 3.5 Sonnet (Anthropic), sentence-transformers |
| Observability | Prometheus, Grafana |
| Infrastructure | Docker, Kubernetes, Terraform |

---

## Configuration

Each backend service reads its settings from a `.env` file in its own directory. Copy the example and fill in your values:

```bash
cp backend/incident-engine/.env.example backend/incident-engine/.env
```

Key variables:

| Variable | Description |
|---|---|
| `API_KEY` | Shared secret for service-to-service auth |
| `NEO4J_URI` | Bolt URI for Neo4j (default: `bolt://localhost:7687`) |
| `DATABASE_URL` | PostgreSQL connection string |
| `ANTHROPIC_API_KEY` | Required only for the copilot service |

---

## Deployment

### Docker Compose (local all-in-one)

```bash
cd infra
docker-compose up -d
```

### Kubernetes

```bash
cd infra/k8s
kubectl apply -f namespace.yaml
kubectl apply -f postgres-statefulset.yaml
kubectl apply -f neo4j-deployment.yaml
kubectl apply -f backend-deployments.yaml
kubectl apply -f ingress.yaml
```

---

## Troubleshooting

**"Cannot connect to Incident Engine"**
```bash
curl http://localhost:8007/health
# Check that API_KEY in apps/incident-dashboard/.env.local matches backend/.env
```

**"Neo4j connection failed"**
```bash
docker start neo4j
```

**Service topology is empty**
```bash
# Seed test graph data
curl -X POST http://localhost:8006/graph/seed -H "X-API-Key: <your-key>"
```

---

## Documentation

| File | Contents |
|---|---|
| [SYSTEM_ARCHITECTURE.md](SYSTEM_ARCHITECTURE.md) | Detailed architecture, data flows, per-service API reference |
| [QUICKSTART.md](QUICKSTART.md) | Five-minute launch guide |
| [START_DEMO.md](START_DEMO.md) | Demo walkthrough with expected outputs |
| [UI_DEMO_GUIDE.md](UI_DEMO_GUIDE.md) | Feature-by-feature dashboard guide |
| [OBSERVABILITY_WIDGET_GUIDE.md](OBSERVABILITY_WIDGET_GUIDE.md) | Standalone metrics widget setup |
| [AI_Incident_Commander_Setup_Runbook.md](AI_Incident_Commander_Setup_Runbook.md) | Production setup runbook |
| [AI_Incident_Commander_Developer_Roadmap.md](AI_Incident_Commander_Developer_Roadmap.md) | Full development roadmap (Stages 1–4) |

---

## Milestones

- ✅ **Stage 1** — Telemetry pipeline, OpenTelemetry instrumentation, dependency graph bootstrap
- ✅ **Stage 2** — Neo4j persistence, BFS failure simulation, blast-radius scoring
- ✅ **Stage 3** — ML root cause (XGBoost/LightGBM), multi-model forecasting, RAG copilot
- ✅ **Enterprise UI** — Six-tab React dashboard with all engines integrated

**50+ backend endpoints · 10+ React components · 6+ ML models**

---

## Roadmap (Stage 4)

- GNN-based root cause analysis (Graph Attention Networks over the live topology)
- Autonomous mitigation recommendations with execution hooks
- Economic optimization: multi-objective cost / availability / latency tradeoffs
- Infrastructure time machine — historical topology playback
- Continuous model drift monitoring and automated retraining

---

## Contributing

1. Fork the repository
2. Create a feature branch (`git checkout -b feature/my-feature`)
3. Commit your changes
4. Push and open a pull request

---

## License

MIT — see [LICENSE](LICENSE) for details.

---

## Contact

- **LinkedIn**: [Satvik Shrivastava](https://linkedin.com/in/satvikshrivastava06)
- **GitHub**: [@satvikshrivastava06](https://github.com/satvikshrivastava06)

---

<div align="center">

Built with FastAPI · React · Neo4j · Claude AI

[Architecture](SYSTEM_ARCHITECTURE.md) · [Quick Start](QUICKSTART.md) · [Demo Guide](UI_DEMO_GUIDE.md)

</div>
