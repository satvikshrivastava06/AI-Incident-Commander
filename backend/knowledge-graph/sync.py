"""
Incident Knowledge Graph — Step 3.14 (Milestone 3.E)
======================================================
Pushes resolved incidents from PostgreSQL into Neo4j as a graph.

Graph Schema:
  (:Incident {id, title, severity, service_name, detected_at, resolved_at})
      -[:CAUSED_BY]->
  (:Cause {name: confirmed_root_cause})

  (:Incident)
      -[:HAS_SYMPTOM]->
  (:Symptom {tag: symptom_string})

  (:Incident)
      -[:RESOLVED_BY]->
  (:Resolution {text: resolution_text})

  (:Incident)
      -[:AFFECTED]->
  (:Service {name: service_name})

Why model this as a graph?
--------------------------
Storing incidents as nodes and their relationships as edges lets us ask
graph-native questions that are hard in a relational schema:

  1. "Find all incidents that were CAUSED_BY redis and had symptom
     'high_latency' — what did they have in common?"
     → Pattern matching across incidents

  2. "Which causes appear most often after a payment-service incident?"
     → Frequency analysis on CAUSED_BY edges

  3. "What resolution was most effective for postgres-related incidents?"
     → Join across CAUSED_BY and RESOLVED_BY paths

  4. "Are there clusters of incidents with the same symptom fingerprint
     that we haven't yet identified as related?"
     → Community detection on the symptom graph

  Later, in Milestone 3.F, the vector-search + RAG copilot will query
  this same Neo4j graph to find "similar past incidents" for a new one.

Learning Objective:
  Modeling domain knowledge as a graph; Cypher `MERGE` for idempotent writes;
  connecting Python to Neo4j; the difference between MATCH and MERGE.
"""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from uuid import UUID

from dotenv import load_dotenv

try:
    import neo4j
    from neo4j import GraphDatabase, AsyncGraphDatabase
    NEO4J_AVAILABLE = True
except ImportError:
    NEO4J_AVAILABLE = False

load_dotenv()

logger = logging.getLogger("knowledge-graph-sync")

# ── Configuration ──────────────────────────────────────────────────────────

NEO4J_URI = os.getenv("NEO4J_URI", "bolt://localhost:7687")
NEO4J_USER = os.getenv("NEO4J_USER", "neo4j")
NEO4J_PASSWORD = os.getenv("NEO4J_PASSWORD", "incident_commander")

# Incident Engine URL and API key for fetching resolved incidents
INCIDENT_ENGINE_URL = os.getenv("INCIDENT_ENGINE_URL", "http://localhost:8007")


# ── Neo4j connection ───────────────────────────────────────────────────────

class Neo4jKnowledgeGraphClient:
    """
    Manages the Neo4j connection and provides high-level write methods
    for the incident knowledge graph.

    This class is NOT async because Neo4j's Python driver is most naturally
    used with a synchronous session for small writes like ours.  For
    high-throughput production use, switch to AsyncGraphDatabase.
    """

    def __init__(
        self,
        uri: str = NEO4J_URI,
        user: str = NEO4J_USER,
        password: str = NEO4J_PASSWORD,
    ):
        self.uri = uri
        self.user = user
        self.password = password
        self._driver = None

    def connect(self):
        """Open a Neo4j driver connection."""
        if not NEO4J_AVAILABLE:
            raise ImportError(
                "neo4j driver not installed: pip install neo4j\n"
                "Make sure Neo4j is running: docker-compose up -d neo4j"
            )
        self._driver = GraphDatabase.driver(
            self.uri,
            auth=(self.user, self.password),
        )
        logger.info("Connected to Neo4j at %s", self.uri)
        return self

    def close(self):
        """Close the driver and release connections."""
        if self._driver:
            self._driver.close()
            self._driver = None

    def __enter__(self):
        return self.connect()

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()

    # ── Core write operations ──────────────────────────────────────────────

    def ensure_constraints(self):
        """
        Create uniqueness constraints to prevent duplicate nodes.

        MERGE (not CREATE) is the idempotent Neo4j operation for
        "create if not exists, otherwise match the existing node."
        Without a constraint, two concurrent MERGE calls for the same
        Incident id could create two nodes.  The constraint makes
        the MERGE atomic and unique.
        """
        with self._driver.session() as session:
            constraints = [
                "CREATE CONSTRAINT incident_id_unique IF NOT EXISTS "
                "FOR (i:Incident) REQUIRE i.id IS UNIQUE",

                "CREATE CONSTRAINT cause_name_unique IF NOT EXISTS "
                "FOR (c:Cause) REQUIRE c.name IS UNIQUE",

                "CREATE CONSTRAINT service_name_unique IF NOT EXISTS "
                "FOR (s:Service) REQUIRE s.name IS UNIQUE",

                "CREATE CONSTRAINT symptom_tag_unique IF NOT EXISTS "
                "FOR (sym:Symptom) REQUIRE sym.tag IS UNIQUE",
            ]
            for cypher in constraints:
                try:
                    session.run(cypher)
                except Exception as e:
                    # Constraint may already exist — not an error
                    logger.debug("Constraint skipped (may exist): %s", e)

        logger.info("Neo4j constraints ensured")

    def push_resolved_incident(
        self,
        incident_id: str,
        service_name: str,
        title: str,
        severity: str,
        confirmed_root_cause: str,
        detected_at: Optional[str],
        resolved_at: Optional[str],
        symptoms: Optional[List[str]] = None,
        resolution: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Push one resolved incident into the knowledge graph.

        Graph operations performed:
        1. MERGE (:Incident {id: ...})       — idempotent incident node
        2. MERGE (:Cause {name: ...})        — idempotent cause node
        3. MERGE (:Incident)-[:CAUSED_BY]->(:Cause)
        4. MERGE (:Service {name: ...})
        5. MERGE (:Incident)-[:AFFECTED]->(:Service)
        6. For each symptom tag:
              MERGE (:Symptom {tag: ...})
              MERGE (:Incident)-[:HAS_SYMPTOM]->(:Symptom)
        7. If resolution text given:
              MERGE (:Resolution {incident_id: ...})
              MERGE (:Incident)-[:RESOLVED_BY]->(:Resolution)

        MERGE semantics:
          - If the pattern already exists in the graph, nothing is written.
          - This makes the sync idempotent: you can run it repeatedly without
            creating duplicate nodes or edges.

        Parameters
        ----------
        incident_id : str
        service_name : str
        title : str
        severity : str
        confirmed_root_cause : str
        detected_at : str, ISO8601
        resolved_at : str, ISO8601
        symptoms : list of str, optional
        resolution : str, optional

        Returns
        -------
        dict with counts of nodes/relationships created.
        """
        nodes_created = 0
        rels_created = 0

        with self._driver.session() as session:
            # 1. Incident node
            result = session.run(
                """
                MERGE (i:Incident {id: $id})
                ON CREATE SET
                    i.title = $title,
                    i.severity = $severity,
                    i.service_name = $service_name,
                    i.detected_at = $detected_at,
                    i.resolved_at = $resolved_at,
                    i.synced_at = $synced_at
                ON MATCH SET
                    i.resolved_at = $resolved_at,
                    i.synced_at = $synced_at
                RETURN i
                """,
                id=incident_id,
                title=title,
                severity=severity,
                service_name=service_name,
                detected_at=detected_at or "",
                resolved_at=resolved_at or "",
                synced_at=datetime.now(timezone.utc).isoformat(),
            )
            summary = result.consume()
            nodes_created += summary.counters.nodes_created

            # 2. Cause node + CAUSED_BY relationship
            result = session.run(
                """
                MATCH (i:Incident {id: $id})
                MERGE (c:Cause {name: $cause})
                MERGE (i)-[r:CAUSED_BY]->(c)
                RETURN type(r) as rel_type
                """,
                id=incident_id,
                cause=confirmed_root_cause,
            )
            summary = result.consume()
            nodes_created += summary.counters.nodes_created
            rels_created += summary.counters.relationships_created

            # 3. Service node + AFFECTED relationship
            result = session.run(
                """
                MATCH (i:Incident {id: $id})
                MERGE (s:Service {name: $service_name})
                MERGE (i)-[:AFFECTED]->(s)
                """,
                id=incident_id,
                service_name=service_name,
            )
            summary = result.consume()
            nodes_created += summary.counters.nodes_created
            rels_created += summary.counters.relationships_created

            # 4. Symptom nodes + HAS_SYMPTOM relationships
            if symptoms:
                for tag in symptoms:
                    if not tag or not isinstance(tag, str):
                        continue
                    result = session.run(
                        """
                        MATCH (i:Incident {id: $id})
                        MERGE (sym:Symptom {tag: $tag})
                        MERGE (i)-[:HAS_SYMPTOM]->(sym)
                        """,
                        id=incident_id,
                        tag=tag.strip().lower().replace(" ", "_"),
                    )
                    summary = result.consume()
                    nodes_created += summary.counters.nodes_created
                    rels_created += summary.counters.relationships_created

            # 5. Resolution node + RESOLVED_BY relationship
            if resolution and resolution.strip():
                result = session.run(
                    """
                    MATCH (i:Incident {id: $id})
                    MERGE (res:Resolution {incident_id: $id})
                    ON CREATE SET res.text = $resolution_text,
                                  res.created_at = $created_at
                    ON MATCH  SET res.text = $resolution_text
                    MERGE (i)-[:RESOLVED_BY]->(res)
                    """,
                    id=incident_id,
                    resolution_text=resolution.strip(),
                    created_at=datetime.now(timezone.utc).isoformat(),
                )
                summary = result.consume()
                nodes_created += summary.counters.nodes_created
                rels_created += summary.counters.relationships_created

        logger.info(
            "Synced incident %s to Neo4j — +%d nodes, +%d relationships",
            incident_id, nodes_created, rels_created
        )
        return {
            "incident_id": incident_id,
            "nodes_created": nodes_created,
            "relationships_created": rels_created,
        }

    def find_similar_incidents(
        self,
        service_name: str,
        cause: str,
        limit: int = 5,
    ) -> List[Dict[str, Any]]:
        """
        Find past incidents with the same affected service and cause.

        Cypher pattern:
            MATCH (i:Incident)-[:CAUSED_BY]->(c:Cause {name: $cause})
            WHERE i.service_name = $service
            RETURN i ORDER BY i.detected_at DESC LIMIT $limit

        This is the simplest "similarity" query — shared cause + service.
        Milestone 3.F will add vector embedding similarity for richer matching.

        Returns
        -------
        list of incident property dicts
        """
        if self._driver is None:
            return []

        with self._driver.session() as session:
            result = session.run(
                """
                MATCH (i:Incident)-[:CAUSED_BY]->(c:Cause {name: $cause})
                WHERE i.service_name = $service
                OPTIONAL MATCH (i)-[:HAS_SYMPTOM]->(sym:Symptom)
                OPTIONAL MATCH (i)-[:RESOLVED_BY]->(res:Resolution)
                RETURN
                    i.id          AS id,
                    i.title       AS title,
                    i.severity    AS severity,
                    i.detected_at AS detected_at,
                    i.resolved_at AS resolved_at,
                    c.name        AS cause,
                    collect(sym.tag)  AS symptoms,
                    res.text      AS resolution
                ORDER BY i.detected_at DESC
                LIMIT $limit
                """,
                service=service_name,
                cause=cause,
                limit=limit,
            )
            rows = result.data()
        return rows

    def get_graph_stats(self) -> Dict[str, int]:
        """Return high-level counts of the knowledge graph."""
        if self._driver is None:
            return {}

        with self._driver.session() as session:
            result = session.run(
                """
                MATCH (i:Incident)   WITH count(i) AS incidents
                MATCH (c:Cause)      WITH incidents, count(c) AS causes
                MATCH (s:Service)    WITH incidents, causes, count(s) AS services
                MATCH (sym:Symptom)  WITH incidents, causes, services, count(sym) AS symptoms
                RETURN incidents, causes, services, symptoms
                """
            )
            row = result.single()
            return dict(row) if row else {}


# ── Sync logic (fetch from Postgres, push to Neo4j) ───────────────────────

def sync_resolved_incidents_to_neo4j(
    since: Optional[datetime] = None,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """
    Fetch resolved incidents from the Incident Engine (PostgreSQL) and
    push them into Neo4j as knowledge graph nodes.

    Parameters
    ----------
    since : datetime, optional
        Only sync incidents resolved after this timestamp.
        Defaults to "last 24 hours" so incremental syncs are fast.
    dry_run : bool
        If True, fetch incidents but don't write to Neo4j.  Useful
        for testing the fetch logic without a live Neo4j instance.

    Returns
    -------
    dict with sync statistics
    """
    import httpx
    import os

    api_key = os.getenv("API_KEY", "")
    if not api_key:
        raise RuntimeError(
            "API_KEY environment variable is not set. "
            "Cannot authenticate with the Incident Engine."
        )

    headers = {"X-API-Key": api_key}
    base_url = INCIDENT_ENGINE_URL.rstrip("/")

    # Fetch resolved incidents from the Incident Engine REST API
    logger.info("Fetching resolved incidents from %s ...", base_url)
    response = httpx.get(
        f"{base_url}/incidents",
        params={"status": "resolved"},
        headers=headers,
        timeout=30.0,
    )
    response.raise_for_status()
    incidents = response.json()
    logger.info("Fetched %d resolved incidents", len(incidents))

    # Filter by `since` if provided
    if since:
        since_ts = since.timestamp()
        incidents = [
            inc for inc in incidents
            if inc.get("resolved_at") and
            datetime.fromisoformat(
                inc["resolved_at"].replace("Z", "+00:00")
            ).timestamp() >= since_ts
        ]
        logger.info("After `since` filter: %d incidents", len(incidents))

    # Filter to only those with a confirmed root cause
    to_sync = [inc for inc in incidents if inc.get("confirmed_root_cause")]
    logger.info(
        "%d incidents have confirmed_root_cause and will be synced",
        len(to_sync)
    )

    if dry_run:
        return {
            "dry_run": True,
            "incidents_fetched": len(incidents),
            "incidents_to_sync": len(to_sync),
            "sample": to_sync[:3],
        }

    if not to_sync:
        return {
            "incidents_fetched": len(incidents),
            "incidents_synced": 0,
            "message": "No incidents with confirmed root cause to sync.",
        }

    total_nodes = 0
    total_rels = 0
    errors = []

    with Neo4jKnowledgeGraphClient() as client:
        client.ensure_constraints()

        for inc in to_sync:
            try:
                # Parse symptoms (stored as JSON string in the DB)
                symptoms_raw = inc.get("symptoms")
                symptoms: Optional[List[str]] = None
                if symptoms_raw:
                    try:
                        symptoms = json.loads(symptoms_raw)
                    except (json.JSONDecodeError, TypeError):
                        # Treat as a plain string tag
                        symptoms = [symptoms_raw]

                result = client.push_resolved_incident(
                    incident_id=inc["id"],
                    service_name=inc["service_name"],
                    title=inc["title"],
                    severity=inc["severity"],
                    confirmed_root_cause=inc["confirmed_root_cause"],
                    detected_at=inc.get("detected_at"),
                    resolved_at=inc.get("resolved_at"),
                    symptoms=symptoms,
                    resolution=inc.get("resolution"),
                )
                total_nodes += result["nodes_created"]
                total_rels += result["relationships_created"]

            except Exception as e:
                error_msg = f"Failed to sync incident {inc.get('id')}: {e}"
                logger.error(error_msg)
                errors.append(error_msg)

        stats = client.get_graph_stats()

    return {
        "incidents_fetched": len(incidents),
        "incidents_synced": len(to_sync) - len(errors),
        "incidents_failed": len(errors),
        "total_nodes_created": total_nodes,
        "total_relationships_created": total_rels,
        "errors": errors[:5],  # Limit to first 5 errors
        "graph_stats": stats,
        "synced_at": datetime.now(timezone.utc).isoformat(),
    }


# ── Convenience helper for single-incident push ────────────────────────────

def push_single_incident(incident: Dict[str, Any]) -> Dict[str, Any]:
    """
    Push a single incident dict to Neo4j.

    Called by the incident-engine's /resolve endpoint (or any downstream
    consumer) right after an incident is resolved, so the knowledge graph
    stays current in real time.

    Parameters
    ----------
    incident : dict
        Must have keys: id, service_name, title, severity,
        confirmed_root_cause.  Optional: detected_at, resolved_at,
        symptoms (JSON string), resolution.
    """
    if not NEO4J_AVAILABLE:
        logger.warning(
            "Neo4j driver not available. Skipping knowledge graph push for %s.",
            incident.get("id")
        )
        return {"skipped": True, "reason": "neo4j driver not installed"}

    symptoms_raw = incident.get("symptoms")
    symptoms: Optional[List[str]] = None
    if symptoms_raw:
        try:
            symptoms = json.loads(symptoms_raw)
        except Exception:
            symptoms = [symptoms_raw]

    with Neo4jKnowledgeGraphClient() as client:
        client.ensure_constraints()
        return client.push_resolved_incident(
            incident_id=str(incident["id"]),
            service_name=incident["service_name"],
            title=incident["title"],
            severity=incident.get("severity", "medium"),
            confirmed_root_cause=incident["confirmed_root_cause"],
            detected_at=incident.get("detected_at"),
            resolved_at=incident.get("resolved_at"),
            symptoms=symptoms,
            resolution=incident.get("resolution"),
        )


# ── Main: standalone sync runner ───────────────────────────────────────────

if __name__ == "__main__":
    import sys
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s  %(levelname)s  %(name)s — %(message)s",
    )

    print("\n" + "=" * 70)
    print("Step 3.14 — Incident Knowledge Graph Sync")
    print("=" * 70)
    print()

    # Allow --dry-run CLI flag for safe testing without Neo4j
    dry_run = "--dry-run" in sys.argv

    if dry_run:
        print("🧪 DRY RUN mode — will fetch incidents but NOT write to Neo4j")
        print()

    if not NEO4J_AVAILABLE:
        print("⚠️  neo4j Python driver not installed.")
        print("   Install with: pip install neo4j")
        print("   Then start Neo4j: docker-compose up -d neo4j")
        print()
        print("   Running in DRY RUN mode (forced).")
        dry_run = True

    # Test Neo4j connectivity (skip in dry-run)
    if not dry_run:
        print(f"🔌 Testing Neo4j connection: {NEO4J_URI} ...")
        try:
            with Neo4jKnowledgeGraphClient() as client:
                stats = client.get_graph_stats()
                print(f"   ✅ Connected. Current graph stats: {stats}")
        except Exception as e:
            print(f"   ❌ Could not connect to Neo4j: {e}")
            print(
                "   Make sure Neo4j is running: docker-compose up -d neo4j\n"
                "   Or set NEO4J_URI / NEO4J_PASSWORD in your .env file."
            )
            raise SystemExit(1)

    print(f"\n📥 Syncing resolved incidents from {INCIDENT_ENGINE_URL} → Neo4j ...")

    try:
        result = sync_resolved_incidents_to_neo4j(dry_run=dry_run)
        print("\n" + "=" * 70)
        print("SYNC RESULTS")
        print("=" * 70)
        for k, v in result.items():
            if k not in ("errors", "sample"):
                print(f"  {k:<35s}: {v}")
        if result.get("errors"):
            print(f"\n  Errors:")
            for err in result["errors"]:
                print(f"    - {err}")
        print("=" * 70)

        if not dry_run and result.get("incidents_synced", 0) > 0:
            print("\n✅ Sync complete!")
            print(
                f"   {result['incidents_synced']} incidents are now in the "
                "Neo4j knowledge graph as:\n"
                "   (:Incident)-[:CAUSED_BY]->(:Cause)\n"
                "   (:Incident)-[:HAS_SYMPTOM]->(:Symptom)\n"
                "   (:Incident)-[:RESOLVED_BY]->(:Resolution)\n"
                "   (:Incident)-[:AFFECTED]->(:Service)"
            )
            print("\nNext: Milestone 3.F — Vector search + AI Copilot (Step 3.15)")
        elif result.get("incidents_to_sync", 0) == 0 and dry_run:
            print(
                "\nNote: No resolved incidents with confirmed root cause found.\n"
                "  1. Run traffic_generator.py to generate traffic\n"
                "  2. Wait for zscore_detector.py to flag anomalies\n"
                "  3. Resolve an incident via POST /incidents/{id}/resolve\n"
                "     with confirmed_root_cause + symptoms + resolution\n"
                "  4. Then re-run this script."
            )
        else:
            print("\n✅ Done (no new incidents to sync, or dry run).")

    except Exception as e:
        print(f"\n❌ Sync failed: {e}")
        logger.exception("Sync failed")
        raise SystemExit(1)
