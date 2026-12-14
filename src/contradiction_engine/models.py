"""Typed data models for multi-document corpus packing, contradiction edges, telemetry, and RAG proofs."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class DocumentMeta:
    doc_id: str
    title: str
    source: str
    published: str
    chars: int
    est_tokens: int


@dataclass
class PackedDocumentCorpus:
    corpus_name: str
    session_id: str
    token_budget: int
    documents: list[DocumentMeta]
    skipped_documents: int
    total_est_tokens: int
    prefix_text: str

    def summary_dict(self) -> dict[str, Any]:
        return {
            "corpus_name": self.corpus_name,
            "session_id": self.session_id,
            "token_budget": self.token_budget,
            "documents_count": len(self.documents),
            "skipped_documents": self.skipped_documents,
            "total_est_tokens": self.total_est_tokens,
        }


@dataclass
class SavantUsage:
    model: str
    prompt_tokens: int = 0
    cached_tokens: int = 0
    completion_tokens: int = 0
    reasoning_tokens: int = 0
    latency_seconds: float = 0.0
    session_id: str = ""
    mock: bool = False

    INPUT_PRICE_PER_M: float = 0.10
    CACHED_INPUT_PRICE_PER_M: float = 0.01
    OUTPUT_PRICE_PER_M: float = 0.50
    FRONTIER_INPUT_PRICE_PER_M: float = 3.00
    FRONTIER_OUTPUT_PRICE_PER_M: float = 15.00

    @property
    def uncached_prompt_tokens(self) -> int:
        return max(0, self.prompt_tokens - self.cached_tokens)

    @property
    def cache_hit_rate(self) -> float:
        return (self.cached_tokens / self.prompt_tokens) if self.prompt_tokens > 0 else 0.0

    @property
    def cost_usd(self) -> float:
        return (
            (self.uncached_prompt_tokens / 1_000_000) * self.INPUT_PRICE_PER_M
            + (self.cached_tokens / 1_000_000) * self.CACHED_INPUT_PRICE_PER_M
            + (self.completion_tokens / 1_000_000) * self.OUTPUT_PRICE_PER_M
        )

    @property
    def dense_frontier_cost_usd(self) -> float:
        return (
            (self.prompt_tokens / 1_000_000) * self.FRONTIER_INPUT_PRICE_PER_M
            + (self.completion_tokens / 1_000_000) * self.FRONTIER_OUTPUT_PRICE_PER_M
        )

    @property
    def savings_multiplier(self) -> float:
        return (self.dense_frontier_cost_usd / self.cost_usd) if self.cost_usd > 0 else 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "model": self.model,
            "prompt_tokens": self.prompt_tokens,
            "cached_tokens": self.cached_tokens,
            "cache_hit_rate": round(self.cache_hit_rate, 4),
            "completion_tokens": self.completion_tokens,
            "reasoning_tokens": self.reasoning_tokens,
            "latency_seconds": round(self.latency_seconds, 2),
            "cost_usd": round(self.cost_usd, 6),
            "dense_frontier_cost_usd": round(self.dense_frontier_cost_usd, 4),
            "savings_multiplier": round(self.savings_multiplier, 1),
            "session_id": self.session_id,
            "mock": self.mock,
        }


@dataclass
class ContradictionFinding:
    id: str
    kind: str  # direct_contradiction | metric_incompatibility | shared_blindspot | unstated_failure_mode
    severity: str  # critical | high | medium | low
    title: str
    summary: str
    doc_a_id: str
    doc_a_claim: str
    doc_b_id: str
    doc_b_claim: str
    conflict_mechanism: str
    why_rag_misses_this: str
    resolution_needed: str


@dataclass
class ContradictionReport:
    corpus_summary: dict[str, Any]
    query: str
    executive_summary: str
    findings: list[ContradictionFinding] = field(default_factory=list)
    field_blindspots: list[str] = field(default_factory=list)
    reasoning_trace: str = ""
    usage: SavantUsage | None = None
    rag_comparison: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "corpus_summary": self.corpus_summary,
            "query": self.query,
            "executive_summary": self.executive_summary,
            "findings": [asdict(f) for f in self.findings],
            "field_blindspots": self.field_blindspots,
            "reasoning_trace": self.reasoning_trace,
            "usage": self.usage.to_dict() if self.usage else None,
            "rag_comparison": self.rag_comparison,
        }
