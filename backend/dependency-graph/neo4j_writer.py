"""
Neo4j Graph Writer — Step 2.2
================================
Periodically syncs the in-memory NetworkX dependency graph into Neo4j
using Cypher MERGE statements for idempotent writes.

Why Neo4j instead of keeping the graph in memory?
--------------------------------------------------
The in-memory NetworkX graph is fast and great for real-time updates,
but it has a fatal flaw: it dies when the process restarts. Neo4j gives
us:
  1. Persistence — the graph survives restarts and deploys.
  2. Rich queries — Cypher can express multi-hop traversals, shortest
     paths, and centrality algorithms that would be verbose in Python.
  3. Shared access — other services (simulation-engine, blast-radius)
     can query the graph directly without going through this service.
  4. Historical depth — we can keep timestamped snapshots (Milestone 4.H)
     to build an infrastructure "time machine" later.

Learning Objective:
  Cypher basics; MERGE for idempotent writes; why graph databases exist
  alongside relational databases, each serving different access patterns.
"""

import asyncio
import logging
import os
from datetime import datetime, timezone

from neo4j import AsyncGraphDatabase

logger = logging.getLogger("neo4j-writer")

# ── Configuration ──────────────────────────────────────────────────────────
NEO4J_URI = os.getenv("NEO4J_URI", "bolt://localhost:7687")
NEO4J_USER = os.getenv("NEO4J_USER", "neo4j")
NEO4J_PASSWORD = os.getenv("NEO4J_PASSWORD", "incident_commander")

# How often (seconds) to sync the in-memory graph → Neo4j.
# This is deliberately NOT real-time per-span — writing every span to
# Neo4j would hammer it with thousands of tiny transactions/sec for
# minimal benefit.  A periodic bulk sync (every 15s by default) is the
# standard pattern: fast enough to feel "live" on any dashboard, cheap
# enough to never become a bottleneck.
SYNC_INTERVAL_SECONDS = int(os.getenv("NEO4J_SYNC_INTERVAL", "15"))


class Neo4jWriter:
    """
    Manages the async Neo4j driver and provides methods to sync graph
    state and query the persisted graph.
    """

    def __init__(
        self,
        uri: str = NEO4J_URI,
        user: str = NEO4J_USER,
        password: str = NEO4J_PASSWORD,
    ):
        self._driver = AsyncGraphDatabase.driver(uri, auth=(user, password))
        self._healthy = False

    # ── Lifecycle ──────────────────────────────────────────────────────

    async def verify_connectivity(self) -> bool:
        """Check that Neo4j is reachable.  Called once at startup."""
        try:
            await self._driver.verify_connectivity()
            self._healthy = True
            logger.info("Neo4j connectivity verified at %s", NEO4J_URI)
            return True
        except Exception as exc:
            logger.warning("Neo4j not reachable: %s — will retry on next sync", exc)
            self._healthy = False
            return False

    async def close(self) -> None:
        await self._driver.close()

    @property
    def healthy(self) -> bool:
        return self._healthy

    # ── Schema setup ───────────────────────────────────────────────────

    async def ensure_constraints(self) -> None:
        """
        Create uniqueness constraints and indexes.  MERGE performance
        depends heavily on having an index on the property you're
        merging on — without this, every MERGE does a full label scan.
        """
        async with self._driver.session() as session:
            await session.run(
                "CREATE CONSTRAINT service_name_unique IF NOT EXISTS "
                "FOR (s:Service) REQUIRE s.name IS UNIQUE"
            )
            logger.info("Neo4j constraints ensured.")

    # ── Sync: NetworkX → Neo4j ─────────────────────────────────────────

    async def sync_graph(self, snapshot: dict) -> None:
        """
        Upsert the full graph snapshot into Neo4j.

        Uses MERGE (not CREATE) so that running this repeatedly is
        idempotent — it updates existing nodes/edges in place rather
        than creating duplicates.  This is critical: the sync loop
        calls this every SYNC_INTERVAL_SECONDS, and we never want
        duplicate Service nodes or CALLS_TO relationships.

        Parameters
        ----------
        snapshot : dict
            The output of DependencyGraphBuilder.snapshot():
            {
                "nodes": [{"id": "gateway"}, ...],
                "edges": [{"source": "gateway", "target": "auth-service",
                           "call_count": 42, "avg_latency_ms": 12.5}, ...]
            }
        """
        nodes = snapshot.get("nodes", [])
        edges = snapshot.get("edges", [])
        now = datetime.now(timezone.utc).isoformat()

        async with self._driver.session() as session:
            # ── Upsert nodes ───────────────────────────────────────
            # UNWIND + MERGE in a single query is far more efficient
            # than N separate MERGE statements — it's one round-trip
            # to Neo4j instead of N.
            if nodes:
                await session.run(
                    """
                    UNWIND $nodes AS n
                    MERGE (s:Service {name: n.id})
                    SET s.last_seen = $now
                    """,
                    nodes=nodes,
                    now=now,
                )

            # ── Upsert edges ───────────────────────────────────────
            if edges:
                await session.run(
                    """
                    UNWIND $edges AS e
                    MATCH (src:Service {name: e.source})
                    MATCH (tgt:Service {name: e.target})
                    MERGE (src)-[r:CALLS_TO]->(tgt)
                    SET r.call_count     = e.call_count,
                        r.avg_latency_ms = e.avg_latency_ms,
                        r.last_seen      = $now
                    """,
                    edges=edges,
                    now=now,
                )

        self._healthy = True
        logger.info(
            "Neo4j sync complete — %d nodes, %d edges synced at %s",
            len(nodes), len(edges), now,
        )

    # ── Query: read the persisted graph back ───────────────────────────

    async def read_graph(self) -> dict:
        """
        Read the full dependency graph from Neo4j and return it in the
        same shape as DependencyGraphBuilder.snapshot() — so the /graph
        API can switch between in-memory and Neo4j transparently.

        Returns
        -------
        dict with keys "nodes" and "edges", matching the snapshot format.
        """
        nodes = []
        edges = []

        async with self._driver.session() as session:
            # ── Nodes ──────────────────────────────────────────────
            result = await session.run(
                """
                MATCH (s:Service)
                RETURN s.name AS id, s.last_seen AS last_seen
                ORDER BY s.name
                """
            )
            async for record in result:
                node = {"id": record["id"]}
                if record["last_seen"]:
                    node["last_seen"] = record["last_seen"]
                nodes.append(node)

            # ── Edges ──────────────────────────────────────────────
            result = await session.run(
                """
                MATCH (src:Service)-[r:CALLS_TO]->(tgt:Service)
                RETURN src.name      AS source,
                       tgt.name      AS target,
                       r.call_count  AS call_count,
                       r.avg_latency_ms AS avg_latency_ms,
                       r.last_seen   AS last_seen
                ORDER BY src.name, tgt.name
                """
            )
            async for record in result:
                edge = {
                    "source": record["source"],
                    "target": record["target"],
                    "call_count": record["call_count"],
                    "avg_latency_ms": record["avg_latency_ms"],
                }
                if record["last_seen"]:
                    edge["last_seen"] = record["last_seen"]
                edges.append(edge)

        return {"nodes": nodes, "edges": edges}

    # ── Stats helper ───────────────────────────────────────────────────

    async def get_stats(self) -> dict:
        """Quick stats for the /health endpoint."""
        async with self._driver.session() as session:
            node_count = (await (await session.run(
                "MATCH (s:Service) RETURN count(s) AS c"
            )).single())["c"]
            edge_count = (await (await session.run(
                "MATCH ()-[r:CALLS_TO]->() RETURN count(r) AS c"
            )).single())["c"]

        return {
            "neo4j_nodes": node_count,
            "neo4j_edges": edge_count,
            "neo4j_healthy": self._healthy,
        }


async def run_sync_loop(
    writer: Neo4jWriter,
    get_snapshot: callable,
) -> None:
    """
    Long-running coroutine that periodically syncs the in-memory
    NetworkX graph into Neo4j.

    Parameters
    ----------
    writer       : The Neo4jWriter instance.
    get_snapshot  : A callable that returns the current graph snapshot
                    dict (i.e. DependencyGraphBuilder.snapshot).
    """
    # Wait for Neo4j to become available (it may start slower than us)
    while True:
        if await writer.verify_connectivity():
            break
        logger.info("Waiting for Neo4j to become available...")
        await asyncio.sleep(5)

    await writer.ensure_constraints()
    logger.info(
        "Neo4j sync loop started — syncing every %ds", SYNC_INTERVAL_SECONDS
    )

    while True:
        try:
            snapshot = get_snapshot()
            await writer.sync_graph(snapshot)
        except Exception as exc:
            logger.error("Neo4j sync failed: %s", exc, exc_info=True)
            writer._healthy = False
        await asyncio.sleep(SYNC_INTERVAL_SECONDS)

