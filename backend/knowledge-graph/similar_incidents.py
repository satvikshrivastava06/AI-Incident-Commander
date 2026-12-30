"""
Similar Incident Retrieval — Step 3.16
=======================================
Knowledge Graph endpoint that finds past incidents similar to a current one
by combining:
1. Vector similarity (from embeddings)
2. Graph-based similarity (shared cause, service, symptoms in Neo4j)

This dual approach gives better results than either alone:
- Vector search finds semantically similar descriptions
- Graph queries find structurally related incidents (same cause/service)

The endpoint returns ranked results with BOTH similarity scores so the
RAG pipeline can decide which evidence is strongest.

Learning Objective:
  Combining vector search with graph queries; ranking multi-modal retrieval;
  nearest-neighbor retrieval from Neo4j.
"""

from __future__ import annotations

import logging
import os
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from dotenv import load_dotenv

try:
    import neo4j
    from neo4j import GraphDatabase
    NEO4J_AVAILABLE = True
except ImportError:
    NEO4J_AVAILABLE = False

load_dotenv()

logger = logging.getLogger("similar-incidents")

# ── Configuration ────────────────────────────────────────────────────────────

NEO4J_URI = os.getenv("NEO4J_URI", "bolt://localhost:7687")
NEO4J_USER = os.getenv("NEO4J_USER", "neo4j")
NEO4J_PASSWORD = os.getenv("NEO4J_PASSWORD", "incident_commander")

# Weights for hybrid ranking
VECTOR_WEIGHT = 0.6  # Weight for embedding similarity
GRAPH_WEIGHT = 0.4   # Weight for graph-based similarity


class SimilarIncidentRetriever:
    """
    Retrieves similar past incidents using hybrid search:
    - Vector similarity (via embeddings)
    - Graph similarity (via Neo4j knowledge graph)

    Usage:
        retriever = SimilarIncidentRetriever(embedder)
        results = retriever.find_similar(
            incident_id="inc-123",
            query_text="payment service timing out",
            k=5
        )
    """

    def __init__(self, embedder=None):
        """
        Args:
            embedder: IncidentEmbedder instance (from Step 3.15)
        """
        self.embedder = embedder
        self._driver = None

        if NEO4J_AVAILABLE:
            self._driver = GraphDatabase.driver(
                NEO4J_URI,
                auth=(NEO4J_USER, NEO4J_PASSWORD),
            )
            logger.info(f"Connected to Neo4j at {NEO4J_URI}")

    def close(self):
        if self._driver:
            self._driver.close()

    # ── Graph-Based Retrieval ────────────────────────────────────────────────

    def find_by_cause_and_service(
        self,
        service_name: str,
        cause: Optional[str] = None,
        limit: int = 10,
    ) -> List[Dict[str, Any]]:
        """
        Find past incidents with the same affected service and (optionally)
        the same confirmed root cause.

        This uses the Neo4j knowledge graph built in Step 3.14.

        Returns:
            List of incident dicts with metadata
        """
        if not self._driver:
            logger.warning("Neo4j not available, skipping graph-based retrieval")
            return []

        with self._driver.session() as session:
            if cause:
                # Find incidents with matching service AND cause
                query = """
                MATCH (i:Incident)-[:AFFECTED]->(s:Service {name: $service})
                MATCH (i)-[:CAUSED_BY]->(c:Cause {name: $cause})
                OPTIONAL MATCH (i)-[:HAS_SYMPTOM]->(sym:Symptom)
                OPTIONAL MATCH (i)-[:RESOLVED_BY]->(res:Resolution)
                RETURN
                    i.id AS incident_id,
                    i.title AS title,
                    i.severity AS severity,
                    i.detected_at AS detected_at,
                    i.resolved_at AS resolved_at,
                    s.name AS service_name,
                    c.name AS root_cause,
                    collect(DISTINCT sym.tag) AS symptoms,
                    res.text AS resolution
                ORDER BY i.detected_at DESC
                LIMIT $limit
                """
                result = session.run(
                    query,
                    service=service_name,
                    cause=cause,
                    limit=limit,
                )
            else:
                # Find incidents with matching service only
                query = """
                MATCH (i:Incident)-[:AFFECTED]->(s:Service {name: $service})
                OPTIONAL MATCH (i)-[:CAUSED_BY]->(c:Cause)
                OPTIONAL MATCH (i)-[:HAS_SYMPTOM]->(sym:Symptom)
                OPTIONAL MATCH (i)-[:RESOLVED_BY]->(res:Resolution)
                RETURN
                    i.id AS incident_id,
                    i.title AS title,
                    i.severity AS severity,
                    i.detected_at AS detected_at,
                    i.resolved_at AS resolved_at,
                    s.name AS service_name,
                    c.name AS root_cause,
                    collect(DISTINCT sym.tag) AS symptoms,
                    res.text AS resolution
                ORDER BY i.detected_at DESC
                LIMIT $limit
                """
                result = session.run(query, service=service_name, limit=limit)

            rows = result.data()

        # Add graph_similarity score based on match quality
        for row in rows:
            # Score: 1.0 if exact cause match, 0.5 if service-only match
            if cause and row.get("root_cause") == cause:
                row["graph_similarity"] = 1.0
            else:
                row["graph_similarity"] = 0.5

        return rows

    # ── Hybrid Retrieval ─────────────────────────────────────────────────────

    def find_similar(
        self,
        incident_id: Optional[str] = None,
        query_text: Optional[str] = None,
        service_name: Optional[str] = None,
        root_cause: Optional[str] = None,
        k: int = 5,
        use_hybrid: bool = True,
    ) -> Dict[str, Any]:
        """
        Find similar past incidents using hybrid search.

        Args:
            incident_id: Optional incident ID to find similar to (fetches its data)
            query_text: Natural language query (required if no incident_id)
            service_name: Optional filter by service
            root_cause: Optional filter by known root cause
            k: Number of results to return
            use_hybrid: If True, combine vector + graph. If False, vector only.

        Returns:
            Dict with:
                - results: List of similar incidents with hybrid scores
                - has_sufficient_evidence: Boolean (top result meets threshold)
                - retrieval_method: "hybrid", "vector_only", or "graph_only"
        """
        if not query_text and not incident_id:
            raise ValueError("Must provide either query_text or incident_id")

        # If incident_id given, construct query from its data
        if incident_id and not query_text:
            # Fetch incident details to build query
            # (In practice, you'd fetch from incident-engine or Neo4j)
            query_text = f"incident {incident_id}"  # Placeholder

        vector_results = []
        graph_results = []

        # 1. Vector-based retrieval
        if self.embedder:
            where_filter = None
            if service_name:
                where_filter = {"service_name": service_name}

            vector_results, has_evidence = self.embedder.search_with_threshold(
                query_text,
                k=k * 2,  # Retrieve more for hybrid ranking
                where=where_filter,
            )
        else:
            has_evidence = False
            logger.warning("No embedder provided, skipping vector search")

        # 2. Graph-based retrieval (if Neo4j available and filters provided)
        if use_hybrid and service_name and self._driver:
            graph_results = self.find_by_cause_and_service(
                service_name=service_name,
                cause=root_cause,
                limit=k * 2,
            )

        # 3. Hybrid ranking
        if use_hybrid and vector_results and graph_results:
            # Merge results by incident_id
            merged = self._merge_hybrid_results(vector_results, graph_results)
            retrieval_method = "hybrid"
        elif vector_results:
            # Vector only
            merged = [
                {
                    "incident_id": r["incident_id"],
                    "hybrid_score": r["similarity"],
                    "vector_similarity": r["similarity"],
                    "graph_similarity": None,
                    "metadata": r["metadata"],
                    "document": r["document"],
                }
                for r in vector_results[:k]
            ]
            retrieval_method = "vector_only"
        elif graph_results:
            # Graph only
            merged = [
                {
                    "incident_id": r["incident_id"],
                    "hybrid_score": r["graph_similarity"],
                    "vector_similarity": None,
                    "graph_similarity": r["graph_similarity"],
                    "metadata": {
                        "incident_id": r["incident_id"],
                        "service_name": r["service_name"],
                        "title": r["title"],
                        "confirmed_root_cause": r["root_cause"],
                        "resolution": r["resolution"],
                        "symptoms": r["symptoms"],
                    },
                    "document": None,
                }
                for r in graph_results[:k]
            ]
            retrieval_method = "graph_only"
        else:
            merged = []
            retrieval_method = "none"

        # Sort by hybrid score
        merged.sort(key=lambda x: x["hybrid_score"], reverse=True)

        # Take top k
        final_results = merged[:k]

        # Check if top result meets threshold
        if final_results:
            top_score = final_results[0]["hybrid_score"]
            # Use the embedder's threshold
            threshold = self.embedder.similarity_threshold if self.embedder else 0.65
            has_sufficient_evidence = top_score >= threshold
        else:
            has_sufficient_evidence = False

        return {
            "results": final_results,
            "has_sufficient_evidence": has_sufficient_evidence,
            "retrieval_method": retrieval_method,
            "count": len(final_results),
        }

    def _merge_hybrid_results(
        self,
        vector_results: List[Dict],
        graph_results: List[Dict],
    ) -> List[Dict[str, Any]]:
        """
        Merge vector and graph results with weighted hybrid scoring.

        Hybrid score = VECTOR_WEIGHT * vector_sim + GRAPH_WEIGHT * graph_sim
        """
        # Index by incident_id
        incidents = {}

        # Add vector results
        for r in vector_results:
            incident_id = r["incident_id"]
            incidents[incident_id] = {
                "incident_id": incident_id,
                "vector_similarity": r["similarity"],
                "graph_similarity": 0.0,  # Default
                "metadata": r["metadata"],
                "document": r["document"],
            }

        # Add/update with graph results
        for r in graph_results:
            incident_id = r["incident_id"]
            if incident_id in incidents:
                incidents[incident_id]["graph_similarity"] = r["graph_similarity"]
            else:
                # Graph-only result (not in vector search)
                incidents[incident_id] = {
                    "incident_id": incident_id,
                    "vector_similarity": 0.0,  # Not found in vector search
                    "graph_similarity": r["graph_similarity"],
                    "metadata": {
                        "incident_id": incident_id,
                        "service_name": r["service_name"],
                        "title": r["title"],
                        "confirmed_root_cause": r["root_cause"],
                        "resolution": r["resolution"],
                        "symptoms": r["symptoms"],
                    },
                    "document": None,
                }

        # Compute hybrid scores
        for incident in incidents.values():
            vector_sim = incident["vector_similarity"]
            graph_sim = incident["graph_similarity"]
            hybrid_score = (VECTOR_WEIGHT * vector_sim) + (GRAPH_WEIGHT * graph_sim)
            incident["hybrid_score"] = hybrid_score

        return list(incidents.values())

    # ── FastAPI Integration Helpers ──────────────────────────────────────────

    def format_for_rag(self, results: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        Format retrieval results for the RAG pipeline.

        Each result includes:
        - Full citation metadata
        - Relevance scores
        - Resolution text (the actual fix that worked)
        """
        formatted = []
        for r in results:
            meta = r["metadata"]
            formatted.append({
                "incident_id": r["incident_id"],
                "service": meta.get("service_name"),
                "title": meta.get("title"),
                "root_cause": meta.get("confirmed_root_cause"),
                "resolution": meta.get("resolution"),
                "symptoms": meta.get("symptoms", "").split("; ") if meta.get("symptoms") else [],
                "detected_at": meta.get("detected_at"),
                "similarity_score": r.get("hybrid_score") or r.get("vector_similarity", 0.0),
                "vector_similarity": r.get("vector_similarity"),
                "graph_similarity": r.get("graph_similarity"),
                "full_text": r.get("document"),
            })
        return formatted


# ── Demo / Testing ───────────────────────────────────────────────────────────

async def main():
    """Demo: Test hybrid retrieval."""
    logging.basicConfig(level=logging.INFO)

    print("\n" + "=" * 70)
    print("Step 3.16 — Similar Incident Retrieval")
    print("=" * 70)

    # Import embedder from Step 3.15
    try:
        from embed_incidents import IncidentEmbedder
        embedder = IncidentEmbedder()
        print(f"✅ Loaded embedder with {embedder.collection.count()} incidents")
    except Exception as e:
        print(f"⚠️  Could not load embedder: {e}")
        embedder = None

    retriever = SimilarIncidentRetriever(embedder=embedder)

    # Test queries
    test_cases = [
        {
            "query": "payment service slow and timing out",
            "service": "payment-service",
            "description": "Should find payment-related incidents with high scores",
        },
        {
            "query": "redis CPU spike causing cache misses",
            "service": "redis",
            "description": "Should find redis incidents",
        },
        {
            "query": "database connection pool exhausted",
            "service": "postgres",
            "description": "Should find postgres incidents",
        },
    ]

    for i, test in enumerate(test_cases, 1):
        print(f"\n{'=' * 70}")
        print(f"Test Case {i}: {test['description']}")
        print(f"{'=' * 70}")
        print(f"Query: '{test['query']}'")
        print(f"Service filter: {test['service']}")

        try:
            result = retriever.find_similar(
                query_text=test["query"],
                service_name=test["service"],
                k=3,
                use_hybrid=True,
            )

            print(f"\nRetrieval method: {result['retrieval_method']}")
            print(f"Has sufficient evidence: {result['has_sufficient_evidence']}")
            print(f"Results found: {result['count']}")

            if not result['has_sufficient_evidence']:
                print("❌ INSUFFICIENT EVIDENCE - RAG should refuse to answer")

            if result['results']:
                print("\nTop results:")
                formatted = retriever.format_for_rag(result['results'])
                for j, res in enumerate(formatted, 1):
                    print(f"\n  {j}. [{res['service']}] {res['title']}")
                    print(f"     Root cause: {res['root_cause']}")
                    print(f"     Hybrid score: {res['similarity_score']:.3f}")
                    if res['vector_similarity'] is not None:
                        print(f"     Vector similarity: {res['vector_similarity']:.3f}")
                    if res['graph_similarity'] is not None:
                        print(f"     Graph similarity: {res['graph_similarity']:.3f}")
                    print(f"     Resolution: {res['resolution'][:100]}...")
                    print(f"     Incident ID: {res['incident_id']}")
            else:
                print("\n  No results found")

        except Exception as e:
            print(f"❌ Error: {e}")
            import traceback
            traceback.print_exc()

    retriever.close()

    print("\n" + "=" * 70)
    print("✅ Step 3.16 complete!")
    print("\nKey features:")
    print("  1. Hybrid retrieval (vector + graph)")
    print("  2. Weighted scoring (60% vector, 40% graph)")
    print("  3. Full citation metadata for RAG")
    print("  4. Threshold-based evidence checking")
    print("\nNext: Step 3.17 — RAG pipeline with refusal capability")


if __name__ == "__main__":
    import asyncio
    asyncio.run(main())