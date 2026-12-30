# 🚀 Quick Start - AI Incident Commander Demo

This guide gets the entire system running in under 5 minutes.

---

## Prerequisites Check

```bash
# 1. Verify Python
python --version  # Should be 3.11+

# 2. Verify Node.js
node --version    # Should be 18+

# 3. Verify Docker
docker --version  # For Neo4j and other services

# 4. Check virtual environment
# Should be in: d:\AI Incident Commander\ai-incident-commander\.venv
```

---

## Step 1: Start Infrastructure Services

### Neo4j (Required for Dependency Graph)

```bash
docker run -d \
  --name neo4j \
  -p 7474:7474 -p 7687:7687 \
  -e NEO4J_AUTH=neo4j/password123 \
  neo4j:latest
```

**Verify:**
- Open http://localhost:7474
- Login with: `neo4j` / `password123`

### Kafka (Required for Telemetry)

```bash
cd infra
docker-compose up -d kafka zookeeper
```

---

## Step 2: Start Backend Services

Open **6 separate terminals** (or use tmux/screen):

### Terminal 1: Dependency Graph Service

```bash
cd backend/dependency-graph
python main.py
```

**Expected output:**
```
INFO:     Dependency Graph Service started
INFO:     Uvicorn running on http://0.0.0.0:8006
```

### Terminal 2: Incident Engine

```bash
cd backend/incident-engine
python main.py
```

**Expected output:**
```
INFO:     Incident Engine started; tables verified/created
INFO:     Uvicorn running on http://0.0.0.0:8007
```

### Terminal 3: Root Cause Engine

```bash
cd backend/rootcause-engine
python main.py
```

**Expected output:**
```
INFO:     Root Cause Engine started
INFO:     Uvicorn running on http://0.0.0.0:8008
```

### Terminal 4: Simulation Engine

```bash
cd backend/simulation-engine
python main.py
```

**Expected output:**
```
INFO:     Simulation Engine started
INFO:     Uvicorn running on http://0.0.0.0:8009
```

### Terminal 5: Forecasting Engine

```bash
cd backend/forecasting-engine
python main.py
```

**Expected output:**
```
INFO:     Forecasting Engine started
INFO:     Uvicorn running on http://0.0.0.0:8010
```

### Terminal 6 (Optional): Copilot Service

**Note:** Only if you have ANTHROPIC_API_KEY set

```bash
cd backend/copilot
python main.py
```

**Expected output:**
```
INFO:     Copilot Service started
INFO:     Uvicorn running on http://0.0.0.0:8011
```

---

## Step 3: Start the Dashboard

### Terminal 7: Incident Dashboard

```bash
cd apps/incident-dashboard
npm run dev
```

**Expected output:**
```
  VITE v5.4.21  ready in 234 ms

  ➜  Local:   http://localhost:5174/
  ➜  Network: use --host to expose
```

---

## Step 4: Verify Everything

### Quick Health Checks

```bash
# Check all services
curl http://localhost:8006/health  # Dependency Graph
curl http://localhost:8007/health  # Incident Engine
curl http://localhost:8008/health  # Root Cause Engine
curl http://localhost:8009/health  # Simulation Engine
curl http://localhost:8010/health  # Forecasting Engine
curl http://localhost:8011/health  # Copilot (optional)

# All should return: {"status": "healthy", ...}
```

### Open the Dashboard

**URL:** http://localhost:5174

You should see:
- System Health card showing all services as "healthy" (green dots)
- Empty incident list (until you generate some)
- Service topology graph
- All 6 tabs accessible

---

## Step 5: Generate Test Data

### Option A: Create a Test Incident via API

```bash
curl -X POST http://localhost:8007/incidents \
  -H "X-API-Key: your-secret-key-here" \
  -H "Content-Type: application/json" \
  -d '{
    "service_name": "payment-service",
    "title": "High latency on checkout endpoint",
    "description": "95th percentile latency increased to 850ms",
    "severity": "high"
  }'
```

### Option B: Run Traffic Generator (If Synthetic Services Running)

```bash
cd chaos
python traffic_generator.py --requests 100
```

### Option C: Simulate a Failure

```bash
# In the UI:
1. Go to "Simulation" tab
2. Select "payment-service"
3. Click "Simulate Failure"
4. See the cascade visualization
```

---

## 🎯 Demo Checklist

After starting everything, verify these features work:

### Overview Tab
- [ ] System health shows 5-6 services healthy (green)
- [ ] Model accuracy card displays (even if 0%)
- [ ] Incident list appears (may be empty initially)
- [ ] Service topology map renders with nodes and edges

### Incidents Tab
- [ ] Create a test incident (via API or manually)
- [ ] Click incident to see root cause analysis
- [ ] Switch between "Rule-Based" and "ML-Based" tabs

### Topology Tab
- [ ] Service map shows all nodes in circular layout
- [ ] Hover over edges to see call counts
- [ ] Nodes update colors based on incidents

### Simulation Tab
- [ ] Service dropdown populates with available services
- [ ] Click "Simulate Failure" on any service
- [ ] Service map nodes change colors by severity
- [ ] Impact summary shows affected services count

### Forecasting Tab
- [ ] Select service and metric
- [ ] Click "Refresh"
- [ ] See 3 model predictions (Prophet, XGBoost, TFT)
- [ ] Consensus forecast appears at bottom

### Copilot Tab (if service running)
- [ ] Quick query buttons appear
- [ ] Click a quick query
- [ ] Response appears with confidence badge
- [ ] Citations shown at bottom of response

---

## ⚠️ Common Issues

### "Cannot connect to Incident Engine"

**Cause:** Incident engine not running or wrong API key

**Fix:**
1. Check terminal 2 - is incident engine running?
2. Verify `.env` files in both frontend and backend have matching API_KEY

### "Neo4j connection failed"

**Cause:** Neo4j not running

**Fix:**
```bash
docker start neo4j
# Or if not created:
docker run -d --name neo4j -p 7474:7474 -p 7687:7687 \
  -e NEO4J_AUTH=neo4j/password123 neo4j:latest
```

### Service map is empty

**Cause:** No telemetry data yet (clean installation)

**Fix:**
1. Run synthetic services to generate traces
2. Or manually add test data:
```bash
curl -X POST http://localhost:8006/graph/seed \
  -H "X-API-Key: your-secret-key-here"
```

### Forecasting returns "Model not available"

**Cause:** Prophet/XGBoost/PyTorch not installed

**Fix:**
```bash
cd ml/forecasting
pip install prophet xgboost torch pytorch-forecasting
```

### Copilot refuses all queries

**Cause:** Knowledge graph is empty (no past incidents)

**Fix:**
```bash
cd backend/knowledge-graph
python seed_incidents.py
```

---

## 🔄 Stopping Everything

### Stop Backend Services
Press `Ctrl+C` in each terminal (1-7)

### Stop Docker Services
```bash
docker stop neo4j kafka zookeeper
```

### Full Cleanup (if needed)
```bash
# Remove Docker containers
docker rm neo4j kafka zookeeper

# Remove Docker volumes (WARNING: deletes data)
docker volume prune
```

---

## 📊 Service Port Reference

| Service | Port | Health Check |
|---------|------|--------------|
| Dependency Graph | 8006 | http://localhost:8006/health |
| Incident Engine | 8007 | http://localhost:8007/health |
| Root Cause Engine | 8008 | http://localhost:8008/health |
| Simulation Engine | 8009 | http://localhost:8009/health |
| Forecasting Engine | 8010 | http://localhost:8010/health |
| Copilot Service | 8011 | http://localhost:8011/health |
| Dashboard UI | 5174 | http://localhost:5174 |
| Neo4j Browser | 7474 | http://localhost:7474 |
| Neo4j Bolt | 7687 | bolt://localhost:7687 |

---

## 🎬 Ready to Demo!

Your system is now fully operational. Open http://localhost:5174 and start exploring!

**Recommended demo flow:**
1. Start at **Overview** tab - show system health
2. Create a test incident (via API or manually)
3. Click the incident to show root cause analysis
4. Go to **Simulation** tab - simulate payment-service failure
5. Go to **Forecasting** tab - show 15-min ahead predictions
6. If copilot running, demonstrate conversational analysis

---

## 💡 Tips for Impressive Demos

1. **Have backup screenshots**: In case live demo fails, have screenshots ready
2. **Pre-seed data**: Create 2-3 interesting incidents before the demo starts
3. **Test beforehand**: Run through the demo script 2-3 times before showing anyone
4. **Explain the "why"**: Don't just show features - explain the business value
5. **Have the architecture diagram ready**: People love seeing the big picture

---

**You're ready to demonstrate a production-grade intelligent incident commander!** 🚀
