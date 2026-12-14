"""Command-line interface for contradiction-engine."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from . import __version__
from .client import DEFAULT_BASE_URL, DEFAULT_MODEL, SubQSavantDocClient, parse_contradictions
from .ingest import DEFAULT_TOKEN_BUDGET, fetch_arxiv_corpus, pack_directory
from .models import ContradictionReport
from .prompts import build_synthesis_prompt
from .rag_baseline import evaluate_doc_rag_blindspots
from .report import write_contradiction_html


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="contradiction-engine",
        description="4M-token whole-corpus scientific & regulatory contradiction graph powered by SubQ Savant 1.4.",
    )
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    p_fetch = sub.add_parser("fetch-arxiv", help="Fetch full-text arXiv HTML papers into a local corpus folder")
    p_fetch.add_argument("query", help='arXiv query (e.g., all:"sparse attention" OR all:"long context")')
    p_fetch.add_argument("--out-dir", default="corpus_cache/arxiv", help="Destination directory")
    p_fetch.add_argument("--max-papers", type=int, default=45)
    p_fetch.add_argument("--max-chars", type=int, default=75_000)

    p_pack = sub.add_parser("pack", help="Pack a directory of documents and print token & cache-key stats")
    p_pack.add_argument("corpus_dir", help="Directory containing .json/.txt/.md/.html documents")
    p_pack.add_argument("--budget", type=int, default=DEFAULT_TOKEN_BUDGET)
    p_pack.add_argument("--name", default=None)

    p_an = sub.add_parser("analyze", help="Run single-pass 4M-token cross-document contradiction synthesis + RAG proof")
    p_an.add_argument("corpus_dir", help="Directory containing documents")
    p_an.add_argument("--name", default=None)
    p_an.add_argument("--focus", default=None, help="Optional domain focus")
    p_an.add_argument("--budget", type=int, default=DEFAULT_TOKEN_BUDGET)
    p_an.add_argument("--max-findings", type=int, default=6)
    p_an.add_argument("--reasoning", choices=["low", "medium", "high", "max"], default="low")
    p_an.add_argument("--model", default=DEFAULT_MODEL)
    p_an.add_argument("--base-url", default=DEFAULT_BASE_URL)
    p_an.add_argument("--html-out", default="contradiction_report.html")
    p_an.add_argument("--json-out", default=None)
    p_an.add_argument("--mock", action="store_true")

    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.command == "fetch-arxiv":
        saved = fetch_arxiv_corpus(
            args.query,
            args.out_dir,
            max_papers=args.max_papers,
            max_chars_per_paper=args.max_chars,
        )
        print(f"Downloaded {len(saved)} papers into {Path(args.out_dir).resolve()}")
        return 0

    if args.command == "pack":
        corpus = pack_directory(args.corpus_dir, corpus_name=args.name, token_budget=args.budget)
        print(json.dumps(corpus.summary_dict(), indent=2))
        return 0

    if args.command == "analyze":
        corpus = pack_directory(args.corpus_dir, corpus_name=args.name, token_budget=args.budget)
        client = SubQSavantDocClient(base_url=args.base_url, model=args.model)
        task = build_synthesis_prompt(focus=args.focus, max_findings=args.max_findings)
        parsed, reasoning, usage = client.analyze(
            corpus,
            task,
            reasoning_effort=args.reasoning,
            mock=args.mock,
        )
        findings = parse_contradictions(parsed)
        rag = evaluate_doc_rag_blindspots(corpus, args.focus or "contradictions benchmark failure modes", findings)
        report = ContradictionReport(
            corpus_summary=corpus.summary_dict(),
            query=args.focus or "global cross-document contradictions",
            executive_summary=str(parsed.get("executive_summary", "")),
            findings=findings,
            field_blindspots=[str(x) for x in (parsed.get("field_blindspots") or [])],
            reasoning_trace=reasoning,
            usage=usage,
            rag_comparison=rag,
        )
        out_html = write_contradiction_html(report, args.html_out)
        if args.json_out:
            p = Path(args.json_out).resolve()
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(json.dumps(report.to_dict(), indent=2), encoding="utf-8")

        print("=" * 72)
        print(f"Contradiction Engine · {corpus.corpus_name} ({len(corpus.documents)} docs)")
        print(
            f"Savant: {usage.prompt_tokens:,} prompt tok ({usage.cached_tokens:,} cached, {usage.cache_hit_rate * 100:.1f}% hit) | "
            f"{usage.reasoning_tokens:,} reasoning tok | ${usage.cost_usd:.4f} "
            f"({usage.savings_multiplier:.1f}x cheaper) | {usage.latency_seconds:.1f}s"
        )
        print("=" * 72)
        print(report.executive_summary)
        print()
        for f in findings:
            print(f"[{f.severity.upper()}] {f.id} ({f.kind}): {f.title}")
            print(f"  Conflict: {f.doc_a_id}  vs  {f.doc_b_id}")
            print(f"  Mechanism: {f.conflict_mechanism}\n")
        print(
            f"RAG vs. Savant Proof: BM25 RAG saw {rag['rag_docs_seen']}/{rag['total_docs']} docs "
            f"({rag['rag_doc_coverage_pct']}%) -> missed {rag['findings_missed_by_rag']}/{rag['findings_total']} contradictions."
        )
        print(f"Interactive HTML dashboard written to: {out_html}")
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
