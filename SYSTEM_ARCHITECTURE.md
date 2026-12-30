# 🏛️ AI Incident Commander - System Architecture

**Complete architecture through Milestone 3.E**

---

## 🎯 High-Level Architecture

```
┌────────────────────────────────────────────────────────────────────┐
│                        USER INTERFACE LAYER                         │
│                                                                     │
│  ┌─────────────────────────────────────────────────────────────┐  │
│  │          AI Incident Commander Dashboard                     │  │
│  │              (React + Vite - Port 5174)                      │  │
│  │                                                              │  │
│  │  [Overview] [Incidents] [Topology] [Simulation]            │  │
│  │  [Forecasting] [AI Copilot]                                │  │
│  └─────────────────────────────────────────────────────────────┘  │
└──────────────────────────────┬──────────────────────────────────────┘
                               │ REST APIs (HTTP/JSON)
                               │ X-API-Key Authentication
                               │
┌──────────────────────────────┴──────────────────────────────────────┐
│                      APPLICATION LAYER                               │
│                     (FastAPI Microservices)                          │
│                                                                      │
│  ┌────────────────┐  ┌────────────────┐  ┌────────────────┐       │
│  │  Dependency    │  │   Incident     │  │  Root Cause    │       │
│  │  Graph Service │  │    Engine      │  │    Engine      │       │
│  │  Port: 8006    │  │  Port: 8007    │  │  Port: 8008    │       │
│  └────────────────┘  └────────────────┘  └────────────────┘       │
│                                                                      │
│  ┌────────────────┐  ┌────────────────┐  ┌────────────────┐       │
│  │  Simulation    │  │  Forecasting   │  │    Copilot     │       │
│  │    Engine      │  │    Engine      │  │    Service     │       │
│  │  Port: 8009    │  │  Port: 8010    │  │  Port: 8011    │       │
│  └────────────────┘  └────────────────┘  └────────────────┘       │
└──────────────────────────────┬───────────────────────────────────────┘
                               │
┌──────────────────────────────┴──────────────────────────────────────┐
│                        DATA LAYER                                    │
│                                                                      │
│  ┌────────────────┐  ┌────────────────┐  ┌────────────────┐       │
│  │  Neo4j Graph   │  │  PostgreSQL    │  │  ChromaDB      │       │
│  │  Database      │  │  Relational DB │  │  Vector Store  │       │
│  │  Port: 7687    │  │  Port: 5432    │  │  Port: 8000    │       │
│  │                │  │                │  │                │       │
│  │ • Service deps │  │ • Incidents    │  │ • Embeddings   │       │
│  │ • Topology     │  │ • Deployments  │  │ • Similarity   │       │
│  │ • Call graphs  │  │ • Resolutions  │  │   search       │       │
│  └────────────────┘  └────────────────┘  └────────────────┘       │
│                                                                      │
│  ┌────────────────┐  ┌────────────────┐                            │
│  │  Kafka         │  │  Redis Cache   │                            │
│  │  Message Bus   │  │  Port: 6379    │                            │
│  │  Port: 9092    │  │                │                            │
│  │                │  │ • Metric cache │                            │
│  │ • Telemetry    │  │ • Session data │                            │
│  │ • Traces       │  │                │                            │
│  └────────────────┘  └────────────────┘                            │
└──────────────────────────────────────────────────────────────────────┘

┌──────────────────────────────────────────────────────────────────────┐
│                   OBSERVABILITY LAYER                                │
│                                                                      │
│  ┌────────────────┐  ┌────────────────┐  ┌────────────────┐       │
│  │  Prometheus    │  │    Grafana     │  │     Tempo      │       │
│  │  Metrics Store │  │  Visualization │  │  Trace Store   │       │
│  │  Port: 9090    │  │  Port: 3000    │  │  Port: 3200    │       │
│  └────────────────┘  └────────────────┘  └────────────────┘       │
└──────────────────────────────────────────────────────────────────────┘

┌──────────────────────────────────────────────────────────────────────┐
│                 SYNTHETIC WORKLOAD (TEST SYSTEM)                     │
│                                                                      │
│  ┌────────────┐  ┌────────────┐  ┌────────────┐  ┌────────────┐  │
│  │  Gateway   │  │    Auth    │  │  Payment   │  │ Inventory  │  │
│  │ Port: 8005 │  │ Port: 8001 │  │ Port: 8002 │  │ Port: 8000 │  │
│  └────────────┘  └────────────┘  └────────────┘  └────────────┘  │
│                                                                      │
│  ┌────────────┐  ┌────────────┐                                    │
│  │Recommend   │  │Notification│                                    │
│  │Port: 8003  │  │ Port: 8004 │                                    │
│  └────────────┘  └────────────┘                                    │
└──────────────────────────────────────────────────────────────────────┘
```

---

## 🔄 Data Flow Diagrams

### 1. Incident Detection & Root Cause Analysis

```
┌─────────────────┐
│ Service Crashes │ (e.g., payment-service goes down)
└────────┬────────┘
         │
         ↓ OpenTelemetry Traces
┌────────────────────────┐
│  Telemetry Consumer    │ (Kafka → Postgres)
│  (backend/telemetry-   │
│   consumer/main.py)    │
└────────┬───────────────┘
         │
         ↓ Anomaly Detection (z-score / ML)
┌────────────────────────┐
│  Incident Engine       │ POST /incidents
│  (backend/incident-    │ Creates new incident record
│   engine/main.py)      │
└────────┬───────────────┘
         │
         ↓ Trigger root cause analysis
┌────────────────────────┐
│  Root Cause Engine     │ POST /rootcause/{incident_id}
│  (backend/rootcause-   │
│   engine/main.py)      │
│                        │
│  RULE-BASED:           │ 1. Fetch dependency graph
│    rules.py            │ 2. Check graph proximity
│                        │ 3. Query Prometheus for anomalies
│  ML-BASED:             │ 4. Build feature vector
│    XGBoost/LightGBM    │ 5. Run trained model
│                        │ 6. Return ranked causes
└────────┬───────────────┘
         │
         ↓ Probable causes with confidence scores
┌────────────────────────┐
│  Dashboard UI          │ Display in RootCausePanel
│  (apps/incident-       │ Shows both rule + ML results
│   dashboard)           │
└────────────────────────┘
```

---

### 2. Cascading Failure Simulation

```
┌────────────────────────┐
│  User Action           │ Select "payment-service", click "Simulate"
└────────┬───────────────┘
         │
         ↓ POST /simulate/fail/payment-service
┌────────────────────────┐
│  Simulation Engine     │
│  (backend/simulation-  │
│   engine/main.py)      │
│                        │
│  1. Fetch live graph   │ ──→ GET /graph from Dependency Graph Service
│     from Neo4j         │
│                        │
│  2. Run BFS traversal  │     Start at payment-service node
│     from origin node   │     → Level 1: gateway (direct dependent)
│                        │     → Level 2: auth-service, inventory-service
│  3. Assign severity    │     → Level 3: ...
│     by depth           │
│                        │     depth 0 = critical
│  4. Count affected     │     depth 1 = high
│     services           │     depth 2 = medium
│                        │     depth 3+ = low
│                        │
│  5. Return result      │
└────────┬───────────────┘
         │
         ↓ SimulationResult JSON
┌────────────────────────┐
│  Dashboard UI          │
│  (SimulationPanel)     │
│                        │
│  1. Receive result     │
│  2. Pass to ServiceMap │ ──→ ServiceMap re-renders with colored nodes
│  3. Display summary    │     (red/orange/yellow/green by severity)
└────────────────────────┘
```

---

### 3. Forecasting Pipeline

```
┌────────────────────────┐
│  User Action           │ Select "payment-service" + "cpu_usage"
└────────┬───────────────┘
         │
         ↓ GET /forecast/payment-service/cpu_usage
┌────────────────────────┐
│  Forecasting Engine    │
│  (backend/forecasting- │
│   engine/main.py)      │
│                        │
│  1. Query Prometheus   │ ──→ Fetch last 60 mins of CPU usage
│     for historical     │     with 1-min resolution
│     metric data        │
│                        │
│  2. Run 3 models:      │
│                        │
│     Prophet Model      │     Decompose trend + seasonality
│       ↓                │     Forecast 15 min ahead
│     predicted: 72.3%   │     confidence interval: [65, 80]
│                        │
│     XGBoost Model      │     Lag features (t-1, t-2, t-3)
│       ↓                │     Gradient boosting regression
│     predicted: 74.1%   │     confidence interval: [70, 78]
│                        │
│     TFT Model          │     Attention-based multi-horizon
│       ↓                │     Transformer architecture
│     predicted: 73.5%   │     confidence interval: [68, 79]
│                        │
│  3. Compute consensus  │     Average: (72.3 + 74.1 + 73.5) / 3 = 73.3%
│                        │
│  4. Check SLO          │     SLO threshold: 80%
│     threshold          │     Status: Within SLO ✓
│                        │
│  5. Generate           │     "CPU usage predicted to remain stable
│     recommendation     │      at 73.3% over next 15 minutes"
└────────┬───────────────┘
         │
         ↓ ForecastResult JSON
┌────────────────────────┐
│  Dashboard UI          │
│  (MetricsPanel)        │
│                        │
│  Display 3 model cards │ Show consensus + recommendation
└────────────────────────┘
```

---

### 4. AI Copilot (RAG Pipeline)

```
┌────────────────────────┐
│  User Query            │ "Why is payment service slow?"
└────────┬───────────────┘
         │
         ↓ POST /copilot/ask
┌────────────────────────┐
│  Copilot Service       │
│  (backend/copilot/     │
│   main.py)             │
│                        │
│  RAG Pipeline:         │
│                        │
│  1. EMBED QUERY        │
│     ↓                  │
│  sentence-transformers │ Convert query to 384-dim vector
│     ↓                  │
│  [0.23, -0.45, ...]    │
│                        │
│  2. RETRIEVE SIMILAR   │
│     ↓                  │
│  ChromaDB Vector DB    │ ──→ Cosine similarity search
│     ↓                  │     Top 5 most similar past incidents
│  [inc-123, inc-456,    │
│   inc-789, ...]        │
│                        │
│  3. CHECK QUALITY      │
│     ↓                  │
│  Top similarity: 0.82  │ ──→ Above threshold (0.65)? ✓ Proceed
│                        │     Below threshold? Refuse
│                        │
│  4. BUILD PROMPT       │
│     ↓                  │
│  System Prompt:        │ "You are an SRE assistant. Cite sources."
│  User Prompt:          │ "Query: [user question]"
│                        │ "Past incidents: [5 retrieved with IDs]"
│                        │
│  5. CALL CLAUDE API    │
│     ↓                  │
│  Claude 3.5 Sonnet     │ ──→ Generate explanation
│     ↓                  │     WITH citations: [ID: inc-123]
│  Generated Answer      │
│                        │
│  6. VALIDATE CITATIONS │
│     ↓                  │
│  Extract [ID: xxx]     │ ──→ Check all cited IDs exist in retrieval
│  patterns              │     Invalid citations? Log warning
│                        │
│  7. SCORE CONFIDENCE   │
│     ↓                  │
│  evidence >= 0.75?     │ → High confidence
│  evidence >= 0.65?     │ → Medium confidence
│  evidence >= 0.50?     │ → Low confidence
│  evidence < 0.50?      │ → Refused
└────────┬───────────────┘
         │
         ↓ RAGResponse JSON
┌────────────────────────┐
│  Dashboard UI          │
│  (CopilotPanel)        │
│                        │
│  Display:              │ [Confidence Badge] [Evidence %]
│  - Generated answer    │ [Citations: 3 incidents]
│  - Confidence score    │
│  - Citations           │
└────────────────────────┘
```

---

## 🧩 Service Responsibilities

### 1. Dependency Graph Service (Port 8006)

**Purpose:** Maintain live digital twin of service topology

**Data Sources:**
- OpenTelemetry traces from Kafka
- Span parent-child relationships

**Storage:**
- In-memory NetworkX graph (real-time updates)
- Neo4j graph database (persistent snapshot)

**Key Endpoints:**
- `GET /graph` - Return current topology (from Neo4j)
- `GET /graph/live` - Return real-time in-memory graph
- `GET /graph/stats` - Node/edge counts

**Learning:** Graph databases, real-time data pipelines

---

### 2. Incident Engine (Port 8007)

**Purpose:** CRUD operations for incidents + accuracy tracking

**Data Sources:**
- Anomaly detection scripts
- Manual incident creation
- Root cause feedback loop

**Storage:**
- PostgreSQL (incidents, deployments, accuracy metrics)

**Key Endpoints:**
- `POST /incidents` - Create new incident
- `GET /incidents` - List incidents (with status filter)
- `GET /incidents/{id}` - Fetch single incident
- `GET /accuracy` - Prediction accuracy stats

**Learning:** REST API design, SQL schemas, ORM (SQLAlchemy)

---

### 3. Root Cause Engine (Port 8008)

**Purpose:** Predict root cause using rules + ML

**Data Sources:**
- Dependency graph (service proximity)
- Prometheus (metric anomalies)
- Deployment history
- Trained XGBoost/LightGBM models

**Storage:**
- None (stateless, queries other services)
- Model files on disk (pickle)

**Key Endpoints:**
- `POST /rootcause/{incident_id}` - Rule-based analysis
- `POST /rootcause/{incident_id}/ml` - ML-based analysis
- `GET /models/status` - Check loaded models

**Learning:** Hybrid AI (rules + ML), feature engineering, model serving

---

### 4. Simulation Engine (Port 8009)

**Purpose:** What-if failure analysis + counterfactual simulation

**Data Sources:**
- Live dependency graph from service #1

**Algorithms:**
- BFS/DFS traversal for cascading failures
- PageRank for criticality scoring
- Heuristic formulas for capacity planning

**Key Endpoints:**
- `POST /simulate/fail/{service}` - Cascading failure simulation
- `POST /simulate/counterfactual` - What-if capacity planning
- `GET /services` - List simulatable services

**Learning:** Graph algorithms, simulation techniques, heuristic modeling

---

### 5. Forecasting Engine (Port 8010)

**Purpose:** Predict future metric values using time-series models

**Data Sources:**
- Prometheus (historical metrics)

**Models:**
- Prophet (trend/seasonality)
- XGBoost (lag features)
- Temporal Fusion Transformer (attention-based)

**Key Endpoints:**
- `GET /forecast/{service}/{metric}` - Single forecast
- `POST /forecast/batch` - Batch forecasts
- `GET /models/compare` - Model comparison

**Learning:** Time-series forecasting, multi-model ensembles, SLO monitoring

---

### 6. Copilot Service (Port 8011)

**Purpose:** Conversational incident explanation via RAG

**Data Sources:**
- ChromaDB (past incident embeddings)
- Claude API (LLM)

**Pipeline:**
1. Embed user query
2. Vector similarity search
3. Retrieve top-k incidents
4. Build grounded prompt
5. Call Claude
6. Validate citations
7. Score confidence

**Key Endpoints:**
- `POST /copilot/ask` - Main conversational endpoint
- `GET /copilot/history` - Chat history (optional)

**Learning:** RAG architecture, vector databases, citation enforcement, refusal handling

---

## 🔐 Security Architecture

### Authentication Flow

```
┌────────────────────────┐
│  Dashboard UI          │
└────────┬───────────────┘
         │
         ↓ HTTP Request with header:
         ↓ X-API-Key: <secret-key-from-.env>
         │
┌────────┴───────────────┐
│  Any Backend Service   │
│                        │
│  @app.middleware       │
│  verify_api_key()      │
│    ↓                   │
│  if key != API_KEY:    │
│    return 401          │
│    "Invalid API key"   │
│    ↓                   │
│  else:                 │
│    proceed to route    │
└────────────────────────┘
```

**Current Implementation:**
- Shared secret (single API key)
- Not per-user authentication
- Sufficient for internal tooling
- **Production Need:** OAuth2/OIDC for multi-user systems

---

## 📊 Data Models

### PostgreSQL Schema (Incident Engine)

```sql
-- Incidents table
CREATE TABLE incidents (
    id UUID PRIMARY KEY,
    service_name VARCHAR(255) NOT NULL,
    title VARCHAR(500) NOT NULL,
    description TEXT,
    severity VARCHAR(50) NOT NULL,  -- low, medium, high, critical
    status VARCHAR(50) NOT NULL,    -- open, resolved
    detected_at TIMESTAMP NOT NULL,
    resolved_at TIMESTAMP,
    created_at TIMESTAMP DEFAULT NOW(),
    related_deployment_id UUID,
    confirmed_root_cause VARCHAR(255),
    symptoms TEXT,                  -- JSON-encoded list
    resolution TEXT
);

-- Deployments table
CREATE TABLE deployments (
    id UUID PRIMARY KEY,
    service_name VARCHAR(255) NOT NULL,
    version VARCHAR(100) NOT NULL,
    deployed_at TIMESTAMP NOT NULL,
    deployed_by VARCHAR(255),
    rollback BOOLEAN DEFAULT FALSE
);

-- Root cause accuracy tracking
CREATE TABLE rootcause_predictions (
    id UUID PRIMARY KEY,
    incident_id UUID REFERENCES incidents(id),
    predicted_service VARCHAR(255) NOT NULL,
    confidence FLOAT NOT NULL,
    actual_service VARCHAR(255),
    correct BOOLEAN,
    predicted_at TIMESTAMP DEFAULT NOW()
);
```

---

### Neo4j Schema (Dependency Graph)

```cypher
// Service node
CREATE (s:Service {
    name: "payment-service",
    last_seen: timestamp(),
    health_status: "healthy"
})

// Dependency edge
CREATE (gateway:Service {name: "gateway"})
       -[:CALLS {
           call_count: 1543,
           avg_latency_ms: 23.5,
           error_rate: 0.002,
           last_updated: timestamp()
       }]->
       (payment:Service {name: "payment-service"})
```

---

## 🌐 Network Topology

### Port Allocation

| Service | Port | Protocol | Public? |
|---------|------|----------|---------|
| Dashboard UI | 5174 | HTTP | Yes |
| Dependency Graph | 8006 | HTTP | Internal |
| Incident Engine | 8007 | HTTP | Internal |
| Root Cause Engine | 8008 | HTTP | Internal |
| Simulation Engine | 8009 | HTTP | Internal |
| Forecasting Engine | 8010 | HTTP | Internal |
| Copilot Service | 8011 | HTTP | Internal |
| Neo4j Browser | 7474 | HTTP | Internal |
| Neo4j Bolt | 7687 | Bolt | Internal |
| PostgreSQL | 5432 | PostgreSQL | Internal |
| Kafka | 9092 | Kafka | Internal |
| Redis | 6379 | Redis | Internal |
| Prometheus | 9090 | HTTP | Internal |
| Grafana | 3000 | HTTP | Yes |

**Public:** Accessible from browser  
**Internal:** Backend-to-backend only (firewall-protected in production)

---

## 🚀 Deployment Architecture (Future)

### Kubernetes Deployment

```yaml
# Example: incident-engine deployment
apiVersion: apps/v1
kind: Deployment
metadata:
  name: incident-engine
spec:
  replicas: 3
  selector:
    matchLabels:
      app: incident-engine
  template:
    metadata:
      labels:
        app: incident-engine
    spec:
      containers:
      - name: incident-engine
        image: incident-commander/incident-engine:latest
        ports:
        - containerPort: 8007
        env:
        - name: API_KEY
          valueFrom:
            secretKeyRef:
              name: incident-commander-secrets
              key: api-key
        - name: POSTGRES_HOST
          value: postgres-service
        livenessProbe:
          httpGet:
            path: /health
            port: 8007
          initialDelaySeconds: 10
          periodSeconds: 30
        readinessProbe:
          httpGet:
            path: /health
            port: 8007
          initialDelaySeconds: 5
          periodSeconds: 10
```

---

## 📈 Scalability Considerations

### Horizontal Scaling

**Stateless Services (can scale horizontally):**
- Dependency Graph Service (read-heavy)
- Root Cause Engine (compute-heavy)
- Simulation Engine (compute-heavy)
- Forecasting Engine (compute-heavy)
- Copilot Service (LLM API calls)

**Stateful Services (require coordination):**
- Incident Engine (uses PostgreSQL, can scale with read replicas)

### Bottlenecks

1. **Neo4j writes** (Dependency Graph): Single-writer bottleneck
   - Mitigation: Batch writes, eventual consistency acceptable

2. **LLM API rate limits** (Copilot): Claude API has rate limits
   - Mitigation: Request queuing, caching similar queries

3. **Prometheus queries** (Root Cause, Forecasting): Heavy queries
   - Mitigation: Pre-aggregate metrics, use Thanos for federation

---

## 🎓 Key Design Decisions

### 1. Why Polling Instead of WebSockets?

**Decision:** Dashboard polls backend every 5-10 seconds

**Rationale:**
- Simpler to implement and debug
- No persistent connection overhead
- Sufficient for internal tool (not user-facing)
- More robust to network interruptions

**Tradeoff:** 5-10 second latency vs. instant updates

---

### 2. Why Neo4j for Dependency Graph?

**Decision:** Use graph database instead of relational

**Rationale:**
- Native graph queries (BFS, shortest path, centrality)
- Schema flexibility (new edge types without migrations)
- Visualization-ready (Cypher queries return graph formats)

**Tradeoff:** Operational complexity (one more database to manage)

---

### 3. Why Dual Root Cause Analysis (Rules + ML)?

**Decision:** Serve both rule-based and ML-based predictions

**Rationale:**
- Rules provide interpretability ("why did it decide this?")
- ML provides accuracy (learns patterns rules can't encode)
- Gradual migration path (rules first, then ML)
- Trust-building (users can compare approaches)

**Tradeoff:** Double the compute for each incident

---

### 4. Why RAG with Citations Instead of Fine-Tuning?

**Decision:** Use retrieval-augmented generation with citation enforcement

**Rationale:**
- No training data required (uses past incident logs)
- Transparent (shows which incidents it referenced)
- Prevents hallucination (refusal when evidence is weak)
- Incremental updates (new incidents immediately available)

**Tradeoff:** Slower inference (retrieval + LLM call vs. just LLM)

---

## ✅ This Architecture Demonstrates

1. **Microservices Design**: 6 independent services with clear boundaries
2. **Polyglot Persistence**: Right database for each job (Neo4j, PostgreSQL, ChromaDB)
3. **API-First**: REST APIs with OpenAPI schemas
4. **Observability**: Health checks, metrics, logging
5. **ML in Production**: Model serving, accuracy tracking, graceful degradation
6. **Graph Theory**: BFS/DFS, centrality, shortest paths
7. **Time-Series Analysis**: Forecasting, anomaly detection
8. **RAG Architecture**: Retrieval, grounding, citation
9. **Scalability**: Stateless services, horizontal scaling
10. **Security**: API key authentication, least privilege

---

**This architecture is production-ready for internal SRE tooling.**

For public-facing deployment, add:
- OAuth2/OIDC authentication
- Rate limiting
- TLS/SSL certificates
- CDN for static assets
- Multi-region deployment
- Disaster recovery
