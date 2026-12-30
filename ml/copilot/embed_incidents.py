"""
Incident Embedding for Vector Search — Step 3.15
=================================================
Generates embeddings for resolved incidents so they can be retrieved
via semantic similarity for the AI Copilot's RAG pipeline.

Key Design Decisions:
---------------------
1. **What we embed**: Incident title + description + symptoms + resolution
   (the full "knowledge" of how an incident was diagnosed and fixed).

2. **Embedding model**: sentence-transformers/all-MiniLM-L6-v2
   - Fast, good quality, 384 dimensions
   - Alternative: all-mpnet-base-v2 (768D, slower but better)

3. **Storage**: ChromaDB (lightweight, persistent, simple)
   - Stores embeddings + metadata (incident_id, service, timestamp, etc.)
   - Enables filtering (e.g., "find similar postgres incidents")

4. **Citation tracking**: Metadata includes:
   - incident_id: for looking up full details
   - service_name: for filtering
   - confirmed_root_cause: ground truth
   - detected_at: timestamp for recency filtering
   - resolution: actual text that fixed it

5. **Grounding requirement**: Every retrieval result includes the metadata
   needed to cite the source incident. The RAG pipeline MUST check
   retrieval scores and refuse when similarity is too low.

Learning Objective:
  What embeddings are; semantic similarity search; grounding LLM outputs
  with retrieval; citation tracking for transparency.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx
import numpy as np

try:
    from sentence_transformers import SentenceTransformer
    SENTENCE_TRANSFORMERS_AVAILABLE = True
except ImportError:
    SENTENCE_TRANSFORMERS_AVAILABLE = False

try:
    import chromadb
    from chromadb.config import Settings
    CHROMADB_AVAILABLE = True
except ImportError:
    CHROMADB_AVAILABLE = False

from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger("incident-embeddings")

# ── Configuration ────────────────────────────────────────────────────────────

EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "all-MiniLM-L6-v2")
CHROMA_DB_PATH = Path(os.getenv("CHROMA_DB_PATH", "ml/copilot/chroma_db"))
COLLECTION_NAME = "incidents"

INCIDENT_ENGINE_URL = os.getenv("INCIDENT_ENGINE_URL", "http://localhost:8007")
API_KEY = os.getenv("API_KEY", "")

# Similarity threshold for retrieval (0-1, cosine similarity)
# Below this, the copilot should refuse to answer
SIMILARITY_THRESHOLD = float(os.getenv("SIMILARITY_THRESHOLD", "0.65"))


@dataclass
class IncidentDocument:
    """
    A single incident document ready for embedding.

    Includes all the text that should be searchable plus metadata
    for citation and filtering.
    """
    incident_id: str
    service_name: str
    title: str
    description: str
    symptoms: List[str]
    resolution: str
    confirmed_root_cause: str
    detected_at: datetime
    resolved_at: datetime

    def to_text(self) -> str:
        """
        Convert to a single text string for embedding.

        Format optimized for semantic search: structured but natural.
        """
        symptom_text = "; ".join(self.symptoms) if self.symptoms else "none recorded"

        return (
            f"Incident: {self.title}\n"
            f"Service: {self.service_name}\n"
            f"Description: {self.description}\n"
            f"Symptoms: {symptom_text}\n"
            f"Root Cause: {self.confirmed_root_cause}\n"
            f"Resolution: {self.resolution}"
        )

    def to_metadata(self) -> Dict[str, Any]:
        """
        Convert to metadata dict for ChromaDB.

        Includes everything needed for citation and filtering.
        """
        return {
            "incident_id": self.incident_id,
            "service_name": self.service_name,
            "title": self.title,
            "confirmed_root_cause": self.confirmed_root_cause,
            "detected_at": self.detected_at.isoformat(),
            "resolved_at": self.resolved_at.isoformat(),
            "resolution": self.resolution,
            # ChromaDB metadata must be JSON-serializable
            "symptoms": "; ".join(self.symptoms) if self.symptoms else "",
        }


class IncidentEmbedder:
    """
    Embeds incidents and stores them in ChromaDB for semantic search.

    Usage:
        embedder = IncidentEmbedder()
        embedder.embed_all_incidents()  # One-time bulk embedding
        embedder.embed_incident(incident_data)  # Incremental
        results = embedder.search("payment service timing out", k=5)
    """

    def __init__(
        self,
        model_name: str = EMBEDDING_MODEL,
        chroma_path: Path = CHROMA_DB_PATH,
        collection_name: str = COLLECTION_NAME,
    ):
        if not SENTENCE_TRANSFORMERS_AVAILABLE:
            raise ImportError(
                "sentence-transformers not installed. Run: pip install sentence-transformers"
            )
        if not CHROMADB_AVAILABLE:
            raise ImportError(
                "chromadb not installed. Run: pip install chromadb"
            )

        self.model_name = model_name
        self.chroma_path = chroma_path
        self.collection_name = collection_name

        # Load embedding model
        logger.info(f"Loading embedding model: {model_name}")
        self.model = SentenceTransformer(model_name)
        self.embedding_dim = self.model.get_sentence_embedding_dimension()
        logger.info(f"Embedding dimension: {self.embedding_dim}")

        # Initialize ChromaDB
        self.chroma_path.mkdir(parents=True, exist_ok=True)
        self.client = chromadb.PersistentClient(
            path=str(self.chroma_path),
            settings=Settings(anonymized_telemetry=False),
        )

        # Get or create collection
        self.collection = self.client.get_or_create_collection(
            name=collection_name,
            metadata={"hnsw:space": "cosine"},  # Cosine similarity
        )

        logger.info(
            f"ChromaDB collection '{collection_name}' ready "
            f"(current size: {self.collection.count()})"
        )

    def embed_text(self, text: str) -> np.ndarray:
        """Generate embedding vector for a text string."""
        return self.model.encode(text, convert_to_numpy=True)

    async def fetch_resolved_incidents(
        self,
        limit: int = 1000,
    ) -> List[IncidentDocument]:
        """
        Fetch resolved incidents from Incident Engine.

        Only embeds incidents with:
        - status = resolved
        - confirmed_root_cause is set
        - resolution text is provided
        """
        if not API_KEY:
            raise RuntimeError("API_KEY not set. Cannot fetch incidents.")

        headers = {"X-API-Key": API_KEY}

        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.get(
                f"{INCIDENT_ENGINE_URL}/incidents",
                params={"status": "resolved", "limit": limit},
                headers=headers,
            )
            resp.raise_for_status()
            incidents = resp.json()

        # Filter and convert
        documents = []
        for inc in incidents:
            # Must have root cause and resolution
            if not inc.get("confirmed_root_cause") or not inc.get("resolution"):
                continue

            # Parse symptoms (JSON string)
            symptoms_raw = inc.get("symptoms", "")
            if symptoms_raw:
                try:
                    import json
                    symptoms = json.loads(symptoms_raw)
                except Exception:
                    symptoms = [symptoms_raw]
            else:
                symptoms = []

            doc = IncidentDocument(
                incident_id=inc["id"],
                service_name=inc["service_name"],
                title=inc["title"],
                description=inc.get("description", ""),
                symptoms=symptoms,
                resolution=inc["resolution"],
                confirmed_root_cause=inc["confirmed_root_cause"],
                detected_at=datetime.fromisoformat(
                    inc["detected_at"].replace("Z", "+00:00")
                ),
                resolved_at=datetime.fromisoformat(
                    inc["resolved_at"].replace("Z", "+00:00")
                ),
            )
            documents.append(doc)

        logger.info(
            f"Fetched {len(documents)} resolved incidents "
            f"(out of {len(incidents)} total)"
        )
        return documents

    def embed_incident(self, doc: IncidentDocument) -> str:
        """
        Embed a single incident and add to ChromaDB.

        Returns the incident_id for confirmation.
        """
        text = doc.to_text()
        embedding = self.embed_text(text)
        metadata = doc.to_metadata()

        # Add to collection
        # Use incident_id as the document ID for idempotency
        self.collection.add(
            ids=[doc.incident_id],
            embeddings=[embedding.tolist()],
            metadatas=[metadata],
            documents=[text],
        )

        return doc.incident_id

    async def embed_all_incidents(
        self,
        limit: int = 1000,
        batch_size: int = 50,
    ) -> Dict[str, Any]:
        """
        Bulk embed all resolved incidents.

        This is the main one-time operation to build the initial index.
        After this, use embed_incident() for incremental updates when
        new incidents are resolved.
        """
        logger.info("Starting bulk incident embedding...")

        # Fetch incidents
        documents = await self.fetch_resolved_incidents(limit=limit)

        if not documents:
            logger.warning("No incidents to embed")
            return {"embedded": 0, "skipped": 0}

        # Check which are already embedded
        existing_ids = set(self.collection.get()["ids"])
        to_embed = [doc for doc in documents if doc.incident_id not in existing_ids]

        logger.info(
            f"Found {len(existing_ids)} already embedded, "
            f"{len(to_embed)} new incidents to embed"
        )

        if not to_embed:
            return {"embedded": 0, "skipped": len(documents)}

        # Batch embed
        embedded = 0
        for i in range(0, len(to_embed), batch_size):
            batch = to_embed[i:i+batch_size]

            # Generate embeddings for batch
            texts = [doc.to_text() for doc in batch]
            embeddings = self.model.encode(texts, convert_to_numpy=True, show_progress_bar=False)

            # Prepare for ChromaDB
            ids = [doc.incident_id for doc in batch]
            metadatas = [doc.to_metadata() for doc in batch]

            # Add batch
            self.collection.add(
                ids=ids,
                embeddings=embeddings.tolist(),
                metadatas=metadatas,
                documents=texts,
            )

            embedded += len(batch)
            logger.info(f"Embedded {embedded}/{len(to_embed)} incidents...")

        logger.info(
            f"✅ Embedding complete: {embedded} new, "
            f"{len(existing_ids)} existing, "
            f"{self.collection.count()} total"
        )

        return {
            "embedded": embedded,
            "skipped": len(existing_ids),
            "total": self.collection.count(),
        }

    def search(
        self,
        query: str,
        k: int = 5,
        where: Optional[Dict] = None,
    ) -> List[Dict[str, Any]]:
        """
        Search for similar incidents.

        Args:
            query: Natural language query (e.g., "payment service timing out")
            k: Number of results to return
            where: Optional metadata filter (e.g., {"service_name": "payment-service"})

        Returns:
            List of dicts with keys:
                - incident_id
                - distance (lower = more similar)
                - similarity (0-1, higher = more similar)
                - metadata (all citation info)
                - document (the full text)
        """
        # Embed query
        query_embedding = self.embed_text(query)

        # Search
        results = self.collection.query(
            query_embeddings=[query_embedding.tolist()],
            n_results=k,
            where=where,
        )

        # Format results
        formatted = []
        for i in range(len(results["ids"][0])):
            distance = results["distances"][0][i]
            # ChromaDB returns cosine distance [0, 2]
            # Convert to similarity [0, 1]: similarity = 1 - (distance / 2)
            similarity = 1 - (distance / 2)

            formatted.append({
                "incident_id": results["ids"][0][i],
                "distance": distance,
                "similarity": similarity,
                "metadata": results["metadatas"][0][i],
                "document": results["documents"][0][i],
            })

        return formatted

    def search_with_threshold(
        self,
        query: str,
        k: int = 5,
        threshold: float = SIMILARITY_THRESHOLD,
        where: Optional[Dict] = None,
    ) -> tuple[List[Dict[str, Any]], bool]:
        """
        Search with a minimum similarity threshold.

        Returns:
            (results, has_sufficient_evidence)

        If the top result's similarity < threshold, has_sufficient_evidence = False
        and the copilot should refuse to answer.
        """
        results = self.search(query, k=k, where=where)

        if not results:
            return [], False

        # Check if top result meets threshold
        top_similarity = results[0]["similarity"]
        has_sufficient_evidence = top_similarity >= threshold

        if not has_sufficient_evidence:
            logger.warning(
                f"Top similarity {top_similarity:.3f} below threshold {threshold:.3f} "
                f"for query: {query[:100]}"
            )

        return results, has_sufficient_evidence

    def get_stats(self) -> Dict[str, Any]:
        """Get index statistics."""
        all_data = self.collection.get()

        # Count by service
        service_counts = {}
        for meta in all_data["metadatas"]:
            service = meta.get("service_name", "unknown")
            service_counts[service] = service_counts.get(service, 0) + 1

        # Count by root cause
        cause_counts = {}
        for meta in all_data["metadatas"]:
            cause = meta.get("confirmed_root_cause", "unknown")
            cause_counts[cause] = cause_counts.get(cause, 0) + 1

        return {
            "total_incidents": self.collection.count(),
            "by_service": service_counts,
            "by_root_cause": cause_counts,
            "embedding_model": self.model_name,
            "embedding_dim": self.embedding_dim,
            "similarity_threshold": SIMILARITY_THRESHOLD,
        }


# ── Demo / Testing ───────────────────────────────────────────────────────────

async def main():
    """Demo: Embed incidents and test retrieval."""
    logging.basicConfig(level=logging.INFO)

    print("\n" + "=" * 70)
    print("Step 3.15 — Incident Embedding for Vector Search")
    print("=" * 70)

    # Check dependencies
    if not SENTENCE_TRANSFORMERS_AVAILABLE:
        print("❌ sentence-transformers not installed")
        print("   Run: pip install sentence-transformers")
        return

    if not CHROMADB_AVAILABLE:
        print("❌ chromadb not installed")
        print("   Run: pip install chromadb")
        return

    embedder = IncidentEmbedder()

    # 1. Embed all incidents
    print("\n📥 Fetching and embedding resolved incidents...")
    result = await embedder.embed_all_incidents()
    print(f"   Embedded: {result['embedded']}")
    print(f"   Skipped (already indexed): {result['skipped']}")
    print(f"   Total in index: {result['total']}")

    if result['total'] == 0:
        print("\n⚠️  No incidents in index.")
        print("   1. Run traffic_generator.py to generate traffic")
        print("   2. Wait for anomaly detection to flag incidents")
        print("   3. Resolve incidents via POST /incidents/{id}/resolve")
        print("      with confirmed_root_cause + symptoms + resolution")
        print("   4. Then re-run this script")
        return

    # 2. Show stats
    print("\n📊 Index Statistics:")
    stats = embedder.get_stats()
    print(f"   Total incidents: {stats['total_incidents']}")
    print(f"   Embedding model: {stats['embedding_model']}")
    print(f"   Embedding dim: {stats['embedding_dim']}")
    print(f"   Similarity threshold: {stats['similarity_threshold']}")
    print(f"\n   By service:")
    for service, count in sorted(stats['by_service'].items(), key=lambda x: -x[1])[:5]:
        print(f"     {service}: {count}")
    print(f"\n   By root cause:")
    for cause, count in sorted(stats['by_root_cause'].items(), key=lambda x: -x[1])[:5]:
        print(f"     {cause}: {count}")

    # 3. Test retrieval with grounding check
    print("\n🔍 Testing retrieval with threshold enforcement...")

    test_queries = [
        "payment service is slow and timing out",
        "redis CPU is spiking",
        "database connection errors",
        "this is a completely unrelated query about weather",  # Should fail threshold
    ]

    for query in test_queries:
        print(f"\n   Query: '{query}'")
        results, has_evidence = embedder.search_with_threshold(query, k=3)

        if not has_evidence:
            print(f"      ❌ INSUFFICIENT EVIDENCE (top similarity < {SIMILARITY_THRESHOLD})")
            print("      → Copilot should REFUSE to answer this query")
            if results:
                print(f"      (best match: {results[0]['similarity']:.3f})")
        else:
            print(f"      ✅ Sufficient evidence (top similarity: {results[0]['similarity']:.3f})")
            print("      Top 3 results:")
            for i, result in enumerate(results[:3], 1):
                meta = result["metadata"]
                print(f"        {i}. [{meta['service_name']}] {meta['title']}")
                print(f"           Cause: {meta['confirmed_root_cause']}")
                print(f"           Similarity: {result['similarity']:.3f}")
                print(f"           Incident ID: {result['incident_id']}")

    print("\n✅ Step 3.15 complete!")
    print("\nKey takeaways:")
    print("  1. Incidents are embedded with full citation metadata")
    print("  2. Retrieval includes similarity scores")
    print("  3. Threshold enforcement prevents hallucination")
    print("  4. Low-similarity queries are flagged for refusal")
    print("\nNext: Step 3.16 — Similar incident retrieval endpoint")


if __name__ == "__main__":
    import asyncio
    asyncio.run(main())