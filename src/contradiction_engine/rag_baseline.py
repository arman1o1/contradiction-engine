"""Empirical Okapi BM25 RAG Blindspot Evaluator for cross-document contradiction detection."""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from typing import Any

from .models import ContradictionFinding, PackedDocumentCorpus
from .ingest import estimate_tokens

TOKEN_RE = re.compile(r"[A-Za-z0-9_]{2,}")


@dataclass(frozen=True)
class DocChunk:
    chunk_id: str
    doc_id: str
    text: str
    est_tokens: int


def _tokenize(text: str) -> list[str]:
    return [t.lower() for t in TOKEN_RE.findall(text)]


def build_doc_chunks(corpus: PackedDocumentCorpus, chunk_chars: int = 2400) -> list[DocChunk]:
    chunks: list[DocChunk] = []
    pat = re.compile(r'<document id="([^"]+)"[^>]*>\n(.*?)\n</document>', re.DOTALL)
    for m in pat.finditer(corpus.prefix_text):
        doc_id, body = m.group(1), m.group(2)
        for i in range(0, max(1, len(body)), chunk_chars):
            piece = body[i : i + chunk_chars]
            chunks.append(
                DocChunk(
                    chunk_id=f"{doc_id}#{i // chunk_chars}",
                    doc_id=doc_id,
                    text=piece,
                    est_tokens=estimate_tokens(piece),
                )
            )
    return chunks


def evaluate_doc_rag_blindspots(
    corpus: PackedDocumentCorpus,
    query: str,
    findings: list[ContradictionFinding],
    *,
    top_k: int = 16,
    max_context_tokens: int = 24_000,
) -> dict[str, Any]:
    """Measure whether standard BM25 top-k RAG retrieved BOTH conflicting documents simultaneously."""
    chunks = build_doc_chunks(corpus)
    q_terms = _tokenize(query)
    doc_tokens = [_tokenize(c.text) for c in chunks]
    dfs: Counter[str] = Counter()
    for toks in doc_tokens:
        for t in set(toks):
            dfs[t] += 1

    n_docs = max(1, len(chunks))
    avgdl = sum(len(t) for t in doc_tokens) / n_docs
    scored: list[tuple[float, int]] = []
    k1, b = 1.5, 0.75
    for idx, toks in enumerate(doc_tokens):
        tf = Counter(toks)
        dl = len(toks)
        sc = 0.0
        for term in q_terms:
            df = dfs.get(term, 0)
            if df == 0:
                continue
            idf = math.log((n_docs - df + 0.5) / (df + 0.5) + 1.0)
            f = tf.get(term, 0)
            sc += idf * ((f * (k1 + 1.0)) / max(1e-9, f + k1 * (1.0 - b + b * (dl / max(1.0, avgdl)))))
        scored.append((sc, idx))

    scored.sort(key=lambda x: x[0], reverse=True)
    selected: list[DocChunk] = []
    used = 0
    for _, idx in scored[:top_k]:
        ch = chunks[idx]
        if used + ch.est_tokens > max_context_tokens and selected:
            break
        selected.append(ch)
        used += ch.est_tokens

    seen_doc_ids = {c.doc_id for c in selected}
    total_docs = max(1, len(corpus.documents))

    per_finding: list[dict[str, Any]] = []
    recoverable = 0
    for f in findings:
        a_seen = any(f.doc_a_id in d or d in f.doc_a_id for d in seen_doc_ids) if f.doc_a_id else False
        b_seen = any(f.doc_b_id in d or d in f.doc_b_id for d in seen_doc_ids) if f.doc_b_id else False
        both = a_seen and b_seen
        if both:
            recoverable += 1
        per_finding.append(
            {
                "id": f.id,
                "title": f.title,
                "doc_a_id": f.doc_a_id,
                "doc_a_seen": a_seen,
                "doc_b_id": f.doc_b_id,
                "doc_b_seen": b_seen,
                "recoverable_by_rag": both,
            }
        )

    return {
        "rag_config": {"retriever": "Okapi BM25", "top_k": top_k, "chunks_indexed": len(chunks), "chunks_retrieved": len(selected)},
        "rag_docs_seen": len(seen_doc_ids),
        "total_docs": len(corpus.documents),
        "rag_doc_coverage_pct": round(100.0 * len(seen_doc_ids) / total_docs, 1),
        "savant_doc_coverage_pct": 100.0,
        "findings_total": len(findings),
        "findings_recoverable_by_rag": recoverable,
        "findings_missed_by_rag": len(findings) - recoverable,
        "per_finding": per_finding,
    }
