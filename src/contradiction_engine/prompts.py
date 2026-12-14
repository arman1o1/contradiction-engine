"""Cross-document contradiction, metric-incompatibility, and blindspot prompts + JSON Schema."""

from __future__ import annotations

from typing import Any

SYSTEM_PROMPT = """You are Contradiction Engine, a principal research scientist and document-intelligence analyst.
You have been given an ENTIRE multi-document corpus (dozens to hundreds of full papers, filings, or reports) simultaneously inside SubQ Savant 1.4's 4M-token context window.

Your job is to perform GLOBAL CROSS-DOCUMENT SYNTHESIS that top-k RAG pipelines structurally cannot perform:
1. Direct Contradictions: Paper/Document A makes an empirical, architectural, or methodological claim that Paper/Document B directly contradicts or disproves.
2. Metric / Evaluation Incompatibilities: Two documents compare against the same baseline or task but silently change context length, batch size, precision, dataset split, or scoring metric in ways that invalidate direct comparison.
3. Unstated Failure Modes: Document A omits a failure regime (e.g., long-context retrieval collapse, KV overhead, out-of-distribution degradation) that Document B explicitly exposes.
4. Field-Wide Blindspots (Global Absence Detection): Critical questions, ablations, or real-world constraints that ZERO or almost none of the documents in the corpus actually test.

CRITICAL RULES:
- Cite ONLY exact `doc_id` values present in `<document id="...">` tags in the provided corpus. Never invent IDs or quotes.
- For every finding, explain concretely WHY chunked RAG misses it (e.g., requires holding both conflicting documents simultaneously without knowing in advance which pair conflicts).
- Respond strictly with valid JSON matching the schema.
"""

CONTRADICTION_SCHEMA: dict[str, Any] = {
    "name": "contradiction_graph_report",
    "strict": True,
    "schema": {
        "type": "object",
        "additionalProperties": False,
        "required": ["executive_summary", "findings", "field_blindspots"],
        "properties": {
            "executive_summary": {"type": "string"},
            "findings": {
                "type": "array",
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": [
                        "id",
                        "kind",
                        "severity",
                        "title",
                        "summary",
                        "doc_a_id",
                        "doc_a_claim",
                        "doc_b_id",
                        "doc_b_claim",
                        "conflict_mechanism",
                        "why_rag_misses_this",
                        "resolution_needed",
                    ],
                    "properties": {
                        "id": {"type": "string"},
                        "kind": {
                            "type": "string",
                            "enum": [
                                "direct_contradiction",
                                "metric_incompatibility",
                                "shared_blindspot",
                                "unstated_failure_mode",
                            ],
                        },
                        "severity": {
                            "type": "string",
                            "enum": ["critical", "high", "medium", "low"],
                        },
                        "title": {"type": "string"},
                        "summary": {"type": "string"},
                        "doc_a_id": {"type": "string"},
                        "doc_a_claim": {"type": "string"},
                        "doc_b_id": {"type": "string"},
                        "doc_b_claim": {"type": "string"},
                        "conflict_mechanism": {"type": "string"},
                        "why_rag_misses_this": {"type": "string"},
                        "resolution_needed": {"type": "string"},
                    },
                },
            },
            "field_blindspots": {
                "type": "array",
                "items": {"type": "string"},
            },
        },
    },
}


def build_synthesis_prompt(focus: str | None = None, max_findings: int = 8) -> str:
    focus_line = f"\nFocus specifically on: {focus}\n" if focus else ""
    return (
        f"Analyze the ENTIRE multi-document corpus simultaneously.{focus_line}\n"
        f"Identify up to {max_findings} highest-signal cross-document contradictions, metric/benchmark incompatibilities, "
        "and unstated failure modes across distinct pairs of documents (`doc_a_id` vs `doc_b_id`).\n"
        "Also populate `field_blindspots` with 3-5 critical gaps that NO document in the entire corpus adequately tests.\n"
        "Respond strictly with valid JSON matching the schema."
    )
