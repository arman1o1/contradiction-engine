"""Unit and CLI tests for contradiction-engine packing, BM25 RAG blindspot evaluation, and HTML dashboard."""

from __future__ import annotations

import json
from pathlib import Path

from contradiction_engine.cli import main
from contradiction_engine.ingest import pack_directory
from contradiction_engine.models import ContradictionFinding
from contradiction_engine.rag_baseline import evaluate_doc_rag_blindspots


def _make_sample_corpus(tmp_path: Path) -> Path:
    d = tmp_path / "papers"
    d.mkdir()
    for i in range(6):
        (d / f"paper_{i}.json").write_text(
            json.dumps(
                {
                    "doc_id": f"arXiv:2601.0000{i}",
                    "title": f"Sparse Attention Study {i}",
                    "published": "2026-01-10",
                    "source": f"https://arxiv.org/abs/2601.0000{i}",
                    "text": f"Paper {i} evaluates sparse attention at 1M tokens. Metric details and findings block {i}.",
                }
            ),
            encoding="utf-8",
        )
    return d


def test_pack_directory_is_deterministic(tmp_path: Path) -> None:
    d = _make_sample_corpus(tmp_path)
    c1 = pack_directory(d)
    c2 = pack_directory(d)
    assert c1.session_id == c2.session_id
    assert c1.prefix_text == c2.prefix_text
    assert len(c1.documents) == 6


def test_rag_blindspot_checks_both_docs_present(tmp_path: Path) -> None:
    d = _make_sample_corpus(tmp_path)
    corpus = pack_directory(d)
    f = ContradictionFinding(
        id="CE-001",
        kind="direct_contradiction",
        severity="high",
        title="Conflict between paper 0 and paper 5",
        summary="Conflicting results",
        doc_a_id="arXiv:2601.00000",
        doc_a_claim="Claim A",
        doc_b_id="arXiv:2601.00005",
        doc_b_claim="Claim B",
        conflict_mechanism="Different eval splits",
        why_rag_misses_this="Top-1 cannot fetch two papers",
        resolution_needed="Unified eval",
    )
    res = evaluate_doc_rag_blindspots(corpus, "sparse attention", [f], top_k=1)
    assert res["findings_missed_by_rag"] == 1
    assert res["savant_doc_coverage_pct"] == 100.0


def test_cli_pack_and_analyze_mock(tmp_path: Path, capsys) -> None:
    d = _make_sample_corpus(tmp_path)
    assert main(["pack", str(d)]) == 0
    meta = json.loads(capsys.readouterr().out)
    assert meta["documents_count"] == 6

    out_html = tmp_path / "out.html"
    out_json = tmp_path / "out.json"
    assert main(["analyze", str(d), "--mock", "--html-out", str(out_html), "--json-out", str(out_json)]) == 0
    assert out_html.exists()
    assert out_json.exists()
    html_text = out_html.read_text(encoding="utf-8")
    assert "SubQ Savant 1.4" in html_text
    assert "<svg" in html_text
