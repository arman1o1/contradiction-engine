"""Zero-dependency SubQ Savant 1.4 SSE streaming client for Contradiction Engine."""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from typing import Any

from .models import ContradictionFinding, PackedDocumentCorpus, SavantUsage
from .prompts import CONTRADICTION_SCHEMA, SYSTEM_PROMPT

DEFAULT_BASE_URL = "https://api.subq.ai/v1"
DEFAULT_MODEL = "subq-savant-1.4"


class SubQSavantDocClient:
    """Streams structured cross-document synthesis from SubQ Savant 1.4 with x-session-id caching."""

    def __init__(
        self,
        api_key: str | None = None,
        base_url: str = DEFAULT_BASE_URL,
        model: str = DEFAULT_MODEL,
        timeout_seconds: float = 600.0,
    ) -> None:
        self.api_key = api_key or os.environ.get("SUBQ_API_KEY", "")
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout_seconds = timeout_seconds

    def analyze(
        self,
        corpus: PackedDocumentCorpus,
        task_prompt: str,
        *,
        reasoning_effort: str = "low",
        mock: bool = False,
    ) -> tuple[dict[str, Any], str, SavantUsage]:
        if mock:
            return self._mock_analyze(corpus)

        if not self.api_key:
            raise RuntimeError("SUBQ_API_KEY is not set. Export SUBQ_API_KEY or pass --mock.")
        if reasoning_effort not in {"low", "medium", "high", "max"}:
            raise ValueError("reasoning_effort must be one of: low, medium, high, max")

        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": (
                        "Below is the complete multi-document corpus. Hold every document in memory "
                        "for global cross-document contradiction detection.\n\n"
                        f"{corpus.prefix_text}"
                    ),
                },
                {
                    "role": "assistant",
                    "content": (
                        f"Loaded {len(corpus.documents)} documents from '{corpus.corpus_name}' "
                        f"(~{corpus.total_est_tokens:,} tokens). Ready for cross-document synthesis."
                    ),
                },
                {"role": "user", "content": task_prompt},
            ],
            "reasoning_effort": reasoning_effort,
            "stream": True,
            "stream_options": {"include_usage": True},
            "response_format": {
                "type": "json_schema",
                "json_schema": CONTRADICTION_SCHEMA,
            },
        }

        req = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            method="POST",
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
                "x-session-id": corpus.session_id,
                "User-Agent": os.environ.get("SUBQ_USER_AGENT", "contradiction-engine/0.1.0"),
            },
        )

        start = time.monotonic()
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_seconds) as resp:
                content, reasoning, usage_raw, model_name = _read_sse(resp)
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"SubQ API error (HTTP {exc.code}): {body[:500]}") from exc
        elapsed = time.monotonic() - start

        p_det = usage_raw.get("prompt_tokens_details") or {}
        c_det = usage_raw.get("completion_tokens_details") or {}
        usage = SavantUsage(
            model=model_name or self.model,
            prompt_tokens=int(usage_raw.get("prompt_tokens") or 0),
            cached_tokens=int(p_det.get("cached_tokens") or 0),
            completion_tokens=int(usage_raw.get("completion_tokens") or 0),
            reasoning_tokens=int(c_det.get("reasoning_tokens") or 0),
            latency_seconds=elapsed,
            session_id=corpus.session_id,
            mock=False,
        )
        return _extract_json(content), reasoning, usage

    def _mock_analyze(self, corpus: PackedDocumentCorpus) -> tuple[dict[str, Any], str, SavantUsage]:
        doc_a = corpus.documents[0].doc_id if corpus.documents else "doc_1"
        doc_b = corpus.documents[-1].doc_id if len(corpus.documents) > 1 else doc_a
        parsed = {
            "executive_summary": (
                f"[OFFLINE MOCK] Synthesized {len(corpus.documents)} documents (~{corpus.total_est_tokens:,} tokens) "
                "in a single pass. Set SUBQ_API_KEY for live SubQ Savant 1.4 cross-document analysis."
            ),
            "findings": [
                {
                    "id": "CE-001",
                    "kind": "direct_contradiction",
                    "severity": "critical",
                    "title": f"Conflicting scaling assumptions between {doc_a} and {doc_b}",
                    "summary": f"{doc_a} and {doc_b} report incompatible long-context efficiency conclusions.",
                    "doc_a_id": doc_a,
                    "doc_a_claim": f"{doc_a} assumes sparse selection preserves retrieval accuracy across all hops.",
                    "doc_b_id": doc_b,
                    "doc_b_claim": f"{doc_b} documents degradation on multi-hop global aggregation without dynamic routing.",
                    "conflict_mechanism": "Evaluated on incompatible sequence-length regimes and retrieval densities.",
                    "why_rag_misses_this": "Top-k retrieval rarely fetches both conflicting papers simultaneously without a prior query naming both.",
                    "resolution_needed": "Run a matched-compute evaluation across both single-needle and global multi-hop benchmarks.",
                }
            ],
            "field_blindspots": [
                "End-to-end latency including KV-cache prefix reuse under multi-turn workloads is rarely benchmarked.",
                "Absence/negative-proof queries across 1M+ token corpora are underrepresented in standard benchmarks.",
            ],
        }
        usage = SavantUsage(
            model=self.model,
            prompt_tokens=max(1000, corpus.total_est_tokens + 400),
            cached_tokens=0,
            completion_tokens=980,
            reasoning_tokens=610,
            latency_seconds=2.4,
            session_id=corpus.session_id,
            mock=True,
        )
        return parsed, "Cross-referenced all documents in one pass.", usage


def _read_sse(resp: Any) -> tuple[str, str, dict[str, Any], str]:
    c_parts: list[str] = []
    r_parts: list[str] = []
    usage_raw: dict[str, Any] = {}
    model_name = ""
    for raw_line in resp:
        line = raw_line.decode("utf-8", errors="replace").strip()
        if not line or not line.startswith("data:"):
            continue
        payload_str = line[5:].strip()
        if payload_str == "[DONE]":
            break
        try:
            ev = json.loads(payload_str)
        except json.JSONDecodeError:
            continue
        if ev.get("model"):
            model_name = str(ev["model"])
        if ev.get("usage"):
            usage_raw = ev["usage"]
        for ch in ev.get("choices") or []:
            delta = ch.get("delta") or {}
            if delta.get("content"):
                c_parts.append(str(delta["content"]))
            if delta.get("reasoning"):
                r_parts.append(str(delta["reasoning"]))
            elif delta.get("reasoning_content"):
                r_parts.append(str(delta["reasoning_content"]))
    return "".join(c_parts), "".join(r_parts), usage_raw, model_name


def _extract_json(content: str) -> dict[str, Any]:
    text = content.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        s, e = text.find("{"), text.rfind("}")
        if s != -1 and e != -1 and e > s:
            try:
                return json.loads(text[s : e + 1])
            except json.JSONDecodeError:
                pass
        return {"executive_summary": text[:800], "findings": [], "field_blindspots": []}


def parse_contradictions(parsed: dict[str, Any]) -> list[ContradictionFinding]:
    out: list[ContradictionFinding] = []
    for idx, raw in enumerate(parsed.get("findings") or [], start=1):
        out.append(
            ContradictionFinding(
                id=str(raw.get("id") or f"CE-{idx:03d}"),
                kind=str(raw.get("kind") or "direct_contradiction"),
                severity=str(raw.get("severity") or "medium"),
                title=str(raw.get("title") or "Untitled contradiction"),
                summary=str(raw.get("summary") or ""),
                doc_a_id=str(raw.get("doc_a_id") or ""),
                doc_a_claim=str(raw.get("doc_a_claim") or ""),
                doc_b_id=str(raw.get("doc_b_id") or ""),
                doc_b_claim=str(raw.get("doc_b_claim") or ""),
                conflict_mechanism=str(raw.get("conflict_mechanism") or ""),
                why_rag_misses_this=str(raw.get("why_rag_misses_this") or ""),
                resolution_needed=str(raw.get("resolution_needed") or ""),
            )
        )
    return out
