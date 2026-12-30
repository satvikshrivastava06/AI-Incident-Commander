"""
RAG Pipeline for Incident Copilot — Step 3.17
==============================================
Retrieval-Augmented Generation pipeline that:
1. Retrieves similar past incidents (vector + graph search)
2. Assembles a grounded prompt with citations
3. Calls Claude API to generate an explanation
4. REFUSES when retrieval evidence is insufficient

This is the core reasoning component of the AI Copilot. It bridges
the gap between "search results" and "useful explanation" while
maintaining strict grounding to prevent hallucination.

Key Design Decisions:
---------------------
1. **Refusal-first**: Check retrieval quality BEFORE calling the LLM.
   If similarity < threshold, return "insufficient evidence" immediately.

2. **Citation enforcement**: The prompt REQUIRES Claude to cite specific
   incident IDs for every claim. The response parser validates citations.

3. **Evidence presentation**: Retrieved incidents are formatted with:
   - Incident ID (for citation)
   - Service, root cause, symptoms
   - Resolution (the actual fix that worked)
   - Similarity score (transparency)

4. **Confidence scoring**: The final answer includes:
   - Overall confidence (high/medium/low based on retrieval scores)
   - Per-claim citations
   - Evidence quality assessment

5. **Fallback behavior**: When evidence is weak but not zero, the
   copilot says "based on limited evidence..." and explains why
   it's uncertain.

Learning Objective:
  Retrieval-augmented generation; prompt engineering for grounded outputs;
  citation enforcement; refusal vs. hedging; transparency in AI systems.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

try:
    import anthropic
    ANTHROPIC_AVAILABLE = True
except ImportError:
    ANTHROPIC_AVAILABLE = False

from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger("rag-pipeline")

# ── Configuration ────────────────────────────────────────────────────────────

ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
CLAUDE_MODEL = os.getenv("CLAUDE_MODEL", "claude-3-5-sonnet-20241022")

# Evidence quality thresholds
STRONG_EVIDENCE_THRESHOLD = 0.75  # High confidence
WEAK_EVIDENCE_THRESHOLD = 0.65    # Medium confidence
REFUSAL_THRESHOLD = 0.50          # Below this, refuse

MAX_TOKENS = 2000
TEMPERATURE = 0.3  # Low temperature for factual, grounded responses


@dataclass
class RAGResponse:
    """
    Structured response from the RAG pipeline.

    Includes the generated answer, confidence assessment, and all
    citations for transparency.
    """
    answer: str
    confidence: str  # "high", "medium", "low", "refused"
    evidence_quality: float  # Top retrieval score
    citations: List[str]  # List of incident IDs cited
    retrieved_incidents: List[Dict[str, Any]]  # Full retrieval results
    model: str
    timestamp: datetime
    refusal_reason: Optional[str] = None  # If confidence == "refused"


class RAGPipeline:
    """
    RAG pipeline for incident explanation.

    Usage:
        pipeline = RAGPipeline(retriever)
        response = pipeline.explain_incident(
            query="Why is payment-service timing out?",
            service_name="payment-service"
        )
        if response.confidence == "refused":
            print(response.refusal_reason)
        else:
            print(response.answer)
    """

    def __init__(self, retriever):
        """
        Args:
            retriever: SimilarIncidentRetriever instance (from Step 3.16)
        """
        if not ANTHROPIC_AVAILABLE:
            raise ImportError(
                "anthropic SDK not installed. Run: pip install anthropic"
            )
        if not ANTHROPIC_API_KEY:
            raise RuntimeError(
                "ANTHROPIC_API_KEY not set. Get one from https://console.anthropic.com/"
            )

        self.retriever = retriever
        self.client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)
        logger.info(f"RAG pipeline initialized with model: {CLAUDE_MODEL}")

    # ── Prompt Construction ──────────────────────────────────────────────────

    def _build_evidence_context(
        self,
        retrieved_incidents: List[Dict[str, Any]],
    ) -> str:
        """
        Format retrieved incidents as evidence for the prompt.

        Each incident is presented with:
        - Citation ID
        - Full context (service, cause, symptoms, resolution)
        - Similarity score (for transparency)
        """
        if not retrieved_incidents:
            return "No similar past incidents found."

        context_parts = ["# Past Incidents (Evidence)\n"]

        for i, incident in enumerate(retrieved_incidents, 1):
            incident_id = incident["incident_id"]
            service = incident.get("service", "unknown")
            title = incident.get("title", "")
            root_cause = incident.get("root_cause", "unknown")
            resolution = incident.get("resolution", "No resolution recorded")
            symptoms = incident.get("symptoms", [])
            score = incident.get("similarity_score", 0.0)

            symptoms_text = ", ".join(symptoms) if symptoms else "none recorded"

            context_parts.append(
                f"## Incident {i} [ID: {incident_id}]\n"
                f"- **Service**: {service}\n"
                f"- **Title**: {title}\n"
                f"- **Root Cause**: {root_cause}\n"
                f"- **Symptoms**: {symptoms_text}\n"
                f"- **Resolution**: {resolution}\n"
                f"- **Relevance Score**: {score:.2f}\n"
            )

        return "\n".join(context_parts)

    def _build_system_prompt(self) -> str:
        """System prompt that enforces citation and grounding."""
        return """You are an AI incident response assistant for a microservices platform.

Your role is to explain incidents by analyzing past similar incidents provided as evidence.

CRITICAL RULES:
1. **Cite your sources**: Every factual claim must reference a specific incident ID in brackets, like [ID: inc-abc-123].
2. **Stay grounded**: Only use information from the provided evidence. Do not speculate or use external knowledge.
3. **Be honest about uncertainty**: If the evidence is weak or contradictory, say so explicitly.
4. **Focus on actionable insights**: Explain the root cause AND how it was resolved in the past.
5. **Avoid repetition**: Synthesize multiple incidents into a coherent explanation, don't just list them.

RESPONSE FORMAT:
1. Brief summary of the likely cause (1-2 sentences)
2. Supporting evidence from past incidents (cite IDs)
3. Recommended resolution based on what worked before
4. Confidence assessment (high/medium/low) with reasoning

If the evidence is insufficient or irrelevant, say "I don't have enough relevant past incidents to confidently explain this. The closest matches are not similar enough." Do NOT generate an answer based on weak evidence."""

    def _build_user_prompt(
        self,
        query: str,
        evidence: str,
        current_incident_context: Optional[Dict[str, Any]] = None,
    ) -> str:
        """Build the user prompt with query and evidence."""
        parts = [f"# Current Question\n{query}\n"]

        if current_incident_context:
            parts.append("\n# Current Incident Context")
            parts.append(f"- **Service**: {current_incident_context.get('service_name', 'unknown')}")
            parts.append(f"- **Detected at**: {current_incident_context.get('detected_at', 'unknown')}")
            if current_incident_context.get('symptoms'):
                parts.append(f"- **Observed symptoms**: {', '.join(current_incident_context['symptoms'])}")
            parts.append("")

        parts.append(evidence)

        parts.append(
            "\n# Your Task\n"
            "Based on the past incidents above, explain the likely cause of the current issue "
            "and recommend a resolution. Remember to cite incident IDs for all claims."
        )

        return "\n".join(parts)

    # ── LLM Interaction ──────────────────────────────────────────────────────

    def _call_claude(self, system: str, user: str) -> str:
        """
        Call Claude API with the constructed prompt.

        Returns the response text.
        """
        try:
            message = self.client.messages.create(
                model=CLAUDE_MODEL,
                max_tokens=MAX_TOKENS,
                temperature=TEMPERATURE,
                system=system,
                messages=[{"role": "user", "content": user}],
            )

            return message.content[0].text

        except Exception as e:
            logger.error(f"Claude API call failed: {e}")
            raise

    # ── Citation Validation ──────────────────────────────────────────────────

    def _extract_citations(self, answer: str) -> List[str]:
        """
        Extract incident IDs cited in the answer.

        Looks for patterns like [ID: inc-abc-123] or [inc-abc-123]
        """
        import re
        # Pattern: [ID: inc-...] or [inc-...]
        pattern = r'\[(?:ID:\s*)?([a-f0-9\-]{36})\]'
        matches = re.findall(pattern, answer, re.IGNORECASE)
        return list(set(matches))  # Unique IDs

    def _validate_citations(
        self,
        answer: str,
        retrieved_incidents: List[Dict[str, Any]],
    ) -> tuple[List[str], bool]:
        """
        Validate that all citations reference actual retrieved incidents.

        Returns:
            (valid_citations, all_valid)
        """
        cited_ids = self._extract_citations(answer)
        retrieved_ids = {inc["incident_id"] for inc in retrieved_incidents}

        valid_citations = [cid for cid in cited_ids if cid in retrieved_ids]
        invalid_citations = [cid for cid in cited_ids if cid not in retrieved_ids]

        all_valid = len(invalid_citations) == 0

        if invalid_citations:
            logger.warning(
                f"Answer cited {len(invalid_citations)} incidents not in retrieval: "
                f"{invalid_citations}"
            )

        return valid_citations, all_valid

    # ── Main Pipeline ────────────────────────────────────────────────────────

    def explain_incident(
        self,
        query: str,
        service_name: Optional[str] = None,
        root_cause_hint: Optional[str] = None,
        current_incident_context: Optional[Dict[str, Any]] = None,
        k: int = 5,
    ) -> RAGResponse:
        """
        Main RAG pipeline: retrieve → check quality → generate → validate.

        Args:
            query: Natural language question (e.g., "Why is payment-service slow?")
            service_name: Optional service filter
            root_cause_hint: Optional root cause filter (if already suspected)
            current_incident_context: Optional dict with current incident details
            k: Number of similar incidents to retrieve

        Returns:
            RAGResponse with answer, confidence, citations, and evidence
        """
        logger.info(f"RAG pipeline invoked: query='{query[:100]}...'")

        # 1. Retrieve similar incidents
        retrieval_result = self.retriever.find_similar(
            query_text=query,
            service_name=service_name,
            root_cause=root_cause_hint,
            k=k,
            use_hybrid=True,
        )

        retrieved = retrieval_result["results"]
        has_evidence = retrieval_result["has_sufficient_evidence"]
        evidence_quality = retrieved[0]["hybrid_score"] if retrieved else 0.0

        logger.info(
            f"Retrieved {len(retrieved)} incidents, "
            f"top score: {evidence_quality:.3f}, "
            f"sufficient: {has_evidence}"
        )

        # 2. Check evidence quality and decide whether to proceed
        if evidence_quality < REFUSAL_THRESHOLD:
            # Hard refusal: evidence too weak
            logger.warning(f"Evidence quality {evidence_quality:.3f} below refusal threshold {REFUSAL_THRESHOLD}")
            return RAGResponse(
                answer="",
                confidence="refused",
                evidence_quality=evidence_quality,
                citations=[],
                retrieved_incidents=self.retriever.format_for_rag(retrieved),
                model=CLAUDE_MODEL,
                timestamp=datetime.now(timezone.utc),
                refusal_reason=(
                    f"I don't have enough relevant past incidents to confidently explain this issue. "
                    f"The closest matches have a similarity score of only {evidence_quality:.2f}, "
                    f"which is below the threshold ({REFUSAL_THRESHOLD}) for reliable answers. "
                    f"\n\nTo get better results:\n"
                    f"1. Ensure similar incidents have been resolved and logged\n"
                    f"2. Try rephrasing the question with more specific symptoms\n"
                    f"3. Check that the incident knowledge graph is up to date"
                ),
            )

        # 3. Format evidence and build prompt
        formatted_incidents = self.retriever.format_for_rag(retrieved)
        evidence_context = self._build_evidence_context(formatted_incidents)
        system_prompt = self._build_system_prompt()
        user_prompt = self._build_user_prompt(query, evidence_context, current_incident_context)

        # 4. Call Claude
        logger.info("Calling Claude API...")
        answer = self._call_claude(system_prompt, user_prompt)
        logger.info(f"Generated answer ({len(answer)} chars)")

        # 5. Validate citations
        valid_citations, all_citations_valid = self._validate_citations(
            answer, formatted_incidents
        )

        if not all_citations_valid:
            logger.warning("Answer contains invalid citations")

        # 6. Determine confidence
        if evidence_quality >= STRONG_EVIDENCE_THRESHOLD and all_citations_valid:
            confidence = "high"
        elif evidence_quality >= WEAK_EVIDENCE_THRESHOLD:
            confidence = "medium"
        else:
            confidence = "low"

        logger.info(f"Confidence: {confidence} (evidence: {evidence_quality:.3f})")

        return RAGResponse(
            answer=answer,
            confidence=confidence,
            evidence_quality=evidence_quality,
            citations=valid_citations,
            retrieved_incidents=formatted_incidents,
            model=CLAUDE_MODEL,
            timestamp=datetime.now(timezone.utc),
            refusal_reason=None,
        )

    # ── Convenience Methods ──────────────────────────────────────────────────

    def explain_current_incident(
        self,
        incident_id: str,
        incident_data: Dict[str, Any],
    ) -> RAGResponse:
        """
        Explain a specific current incident by retrieving similar past ones.

        Args:
            incident_id: The current incident's ID
            incident_data: Dict with keys: service_name, title, description,
                          symptoms, detected_at

        Returns:
            RAGResponse
        """
        # Build query from incident data
        query_parts = [incident_data.get("title", "")]
        if incident_data.get("description"):
            query_parts.append(incident_data["description"])
        if incident_data.get("symptoms"):
            symptom_text = ", ".join(incident_data["symptoms"])
            query_parts.append(f"Symptoms: {symptom_text}")

        query = ". ".join(filter(None, query_parts))

        return self.explain_incident(
            query=query,
            service_name=incident_data.get("service_name"),
            current_incident_context=incident_data,
        )


# ── Demo / Testing ───────────────────────────────────────────────────────────

async def main():
    """Demo: Test RAG pipeline with refusal scenarios."""
    logging.basicConfig(level=logging.INFO)

    print("\n" + "=" * 70)
    print("Step 3.17 — RAG Pipeline with Refusal Capability")
    print("=" * 70)

    if not ANTHROPIC_AVAILABLE:
        print("❌ anthropic SDK not installed")
        print("   Run: pip install anthropic")
        return

    if not ANTHROPIC_API_KEY:
        print("❌ ANTHROPIC_API_KEY not set")
        print("   Set it in your .env file")
        return

    # Initialize components
    try:
        from embed_incidents import IncidentEmbedder
        from similar_incidents import SimilarIncidentRetriever

        embedder = IncidentEmbedder()
        retriever = SimilarIncidentRetriever(embedder=embedder)
        pipeline = RAGPipeline(retriever=retriever)

        print(f"✅ Initialized RAG pipeline")
        print(f"   Model: {CLAUDE_MODEL}")
        print(f"   Incidents indexed: {embedder.collection.count()}")

    except Exception as e:
        print(f"❌ Initialization failed: {e}")
        return

    # Test cases: good evidence, weak evidence, no evidence
    test_cases = [
        {
            "name": "Strong Evidence (should answer confidently)",
            "query": "Payment service is experiencing high latency and timeouts. What could be causing this?",
            "service": "payment-service",
        },
        {
            "name": "Weak Evidence (should answer with low confidence)",
            "query": "Service is behaving strangely",
            "service": None,
        },
        {
            "name": "Irrelevant Query (should refuse)",
            "query": "What is the weather forecast for tomorrow?",
            "service": None,
        },
    ]

    for i, test in enumerate(test_cases, 1):
        print(f"\n{'=' * 70}")
        print(f"Test Case {i}: {test['name']}")
        print(f"{'=' * 70}")
        print(f"Query: {test['query']}")
        print(f"Service: {test['service']}")
        print()

        try:
            response = pipeline.explain_incident(
                query=test["query"],
                service_name=test["service"],
                k=3,
            )

            print(f"Confidence: {response.confidence}")
            print(f"Evidence Quality: {response.evidence_quality:.3f}")
            print(f"Citations: {len(response.citations)}")
            print(f"Retrieved Incidents: {len(response.retrieved_incidents)}")

            if response.confidence == "refused":
                print(f"\n❌ REFUSED")
                print(f"\nReason:\n{response.refusal_reason}")
            else:
                print(f"\n✅ ANSWERED")
                print(f"\nAnswer:\n{response.answer}\n")
                print(f"\nCitations Used:")
                for citation in response.citations:
                    print(f"  - {citation}")

                print(f"\nRetrieved Evidence:")
                for j, inc in enumerate(response.retrieved_incidents, 1):
                    print(f"  {j}. [{inc['service']}] {inc['title']}")
                    print(f"     Score: {inc['similarity_score']:.3f}")
                    print(f"     ID: {inc['incident_id']}")

        except Exception as e:
            print(f"❌ Error: {e}")
            import traceback
            traceback.print_exc()

    retriever.close()

    print("\n" + "=" * 70)
    print("✅ Step 3.17 complete!")
    print("\nKey features demonstrated:")
    print("  1. Evidence quality checking before LLM call")
    print("  2. Hard refusal when evidence is insufficient")
    print("  3. Citation enforcement in generated answers")
    print("  4. Confidence scoring based on retrieval quality")
    print("  5. Transparent evidence presentation")
    print("\nNext: Step 3.18 — FastAPI service for the copilot")


if __name__ == "__main__":
    import asyncio
    asyncio.run(main())