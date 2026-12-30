"""
Dependency Graph Service — Step 2.3
======================================
Exposes the live dependency graph over a simple HTTP API.

Stage 2 changes (Milestone 2.A):
  - Neo4j is now the source of truth for /graph reads.
  - The in-memory NetworkX graph still receives real-time Kafka spans
    (unchanged from Stage 1), but a background sync loop periodically
    MERGEs its state into Neo4j.
  - /graph now reads FROM Neo4j, not from the in-memory builder.
  - Added /graph/live endpoint that reads from the in-memory builder
    (useful for debugging — shows the real-time view before the next
    Neo4j sync).
  - /health now reports Neo4j connectivity status.

Exposes:
  - GET /health       -> liveness check (UNAUTHENTICATED)
  - GET /graph        -> current graph from Neo4j (requires X-API-Key)
  - GET /graph/live   -> current in-memory graph (requires X-API-Key)
  - GET /graph/stats  -> node/edge counts from Neo4j (requires X-API-Key)
"""

import asyncio
import logging
import os
from datetime import datetime, timezone

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from builder import DependencyGraphBuilder, run_consumer
from neo4j_writer import Neo4jWriter, run_sync_loop

load_dotenv()

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("dependency-graph-service")


def require_env(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise RuntimeError(
            f"Required environment variable '{name}' is not set. "
            f"Copy .env.example to .env in this directory and fill in a real value."
        )
    return value


API_KEY = require_env("API_KEY")

app = FastAPI(
    title="Dependency Graph Service",
    description=(
        "Live service dependency graph, built from observed trace spans "
        "and persisted in Neo4j as a digital twin."
    ),
    version="0.4.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5174"],
    allow_methods=["*"],
    allow_headers=["*"],
)


async def verify_api_key(x_api_key: str = Header(...)) -> None:
    if x_api_key != API_KEY:
        raise HTTPException(status_code=401, detail="Invalid or missing API key")


# ── Shared instances ───────────────────────────────────────────────────────
builder = DependencyGraphBuilder()
neo4j_writer = Neo4jWriter()

_consumer_task: asyncio.Task | None = None
_sync_task: asyncio.Task | None = None


# ── Lifecycle ──────────────────────────────────────────────────────────────
@app.on_event("startup")
async def startup():
    global _consumer_task, _sync_task

    # 1. Start the Kafka consumer (unchanged from Stage 1)
    _consumer_task = asyncio.create_task(run_consumer(builder))
    logger.info("Started background Kafka consumer task for dependency graph building.")

    # 2. Start the Neo4j sync loop (new in Stage 2)
    _sync_task = asyncio.create_task(run_sync_loop(neo4j_writer, builder.snapshot))
    logger.info("Started background Neo4j sync task.")


@app.on_event("shutdown")
async def shutdown():
    if _consumer_task is not None:
        _consumer_task.cancel()
    if _sync_task is not None:
        _sync_task.cancel()
    await neo4j_writer.close()


# ── Routes ─────────────────────────────────────────────────────────────────
@app.get("/health")
async def health_check():
    neo4j_status = "healthy" if neo4j_writer.healthy else "degraded"
    return {
        "status": "healthy",
        "service": "dependency-graph",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "neo4j": neo4j_status,
    }


@app.get("/graph", dependencies=[Depends(verify_api_key)])
async def get_graph():
    """
    Return the dependency graph from Neo4j (the persisted digital twin).

    Falls back to the in-memory graph if Neo4j is unavailable — this
    ensures the dashboard never goes blank just because Neo4j is
    restarting.  Graceful degradation, not hard failure.
    """
    if neo4j_writer.healthy:
        try:
            return await neo4j_writer.read_graph()
        except Exception as exc:
            logger.warning(
                "Neo4j read failed, falling back to in-memory graph: %s", exc
            )
    return builder.snapshot()


@app.get("/graph/live", dependencies=[Depends(verify_api_key)])
async def get_graph_live():
    """
    Return the real-time in-memory graph (pre-sync).

    Useful for debugging: shows spans that arrived since the last
    Neo4j sync.  The /graph endpoint shows the Neo4j version, which
    may lag by up to SYNC_INTERVAL_SECONDS.
    """
    return builder.snapshot()


@app.get("/graph/stats", dependencies=[Depends(verify_api_key)])
async def get_graph_stats():
    """Return node/edge counts from both the in-memory graph and Neo4j."""
    in_memory = builder.snapshot()

    neo4j_stats = {}
    if neo4j_writer.healthy:
        try:
            neo4j_stats = await neo4j_writer.get_stats()
        except Exception as exc:
            logger.warning("Could not fetch Neo4j stats: %s", exc)
            neo4j_stats = {"neo4j_healthy": False, "error": str(exc)}

    return {
        "in_memory": {
            "nodes": len(in_memory["nodes"]),
            "edges": len(in_memory["edges"]),
        },
        "neo4j": neo4j_stats,
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8006)
