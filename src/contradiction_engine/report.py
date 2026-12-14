"""Self-contained dark-mode interactive HTML Contradiction Graph Dashboard."""

from __future__ import annotations

import html
import json
from pathlib import Path

from .models import ContradictionReport


def _esc(val: object) -> str:
    return html.escape(str(val or ""), quote=True)


def _fmt_tok(n: int) -> str:
    if n >= 1_000_000:
        return f"{n / 1_000_000:.2f}M"
    if n >= 1_000:
        return f"{n / 1_000:.1f}K"
    return str(n)


def _render_conflict_svg(report: ContradictionReport) -> str:
    findings = report.findings[:6]
    if not findings:
        return '<div style="color:#94a3b8;padding:12px;">No conflict edges to render.</div>'

    row_h = 68
    height = max(180, len(findings) * row_h + 62)
    sev_colors = {"critical": "#ff5c7c", "high": "#ff9f43", "medium": "#4bcffa", "low": "#94a3b8"}
    lines = [
        f'<svg viewBox="0 0 960 {height}" class="graph-svg" role="img" aria-label="Cross-document contradiction graph">',
        '<text x="30" y="26" fill="#94a3b8" font-size="12" font-weight="600" letter-spacing="0.08em">DOCUMENT A (CLAIM)</text>',
        '<text x="415" y="26" fill="#94a3b8" font-size="12" font-weight="600" letter-spacing="0.08em">CONFLICT TYPE</text>',
        '<text x="660" y="26" fill="#94a3b8" font-size="12" font-weight="600" letter-spacing="0.08em">DOCUMENT B (COUNTER-CLAIM)</text>',
    ]
    for i, f in enumerate(findings):
        y = 54 + i * row_h
        col = sev_colors.get(f.severity.lower(), "#4bcffa")
        da = _esc(f.doc_a_id[:30])
        db = _esc(f.doc_b_id[:30])
        kind = _esc(f.kind.replace("_", " "))
        lines.extend(
            [
                f'<line x1="300" y1="{y + 19}" x2="656" y2="{y + 19}" stroke="{col}" stroke-width="2" stroke-dasharray="6 4"/>',
                f'<rect x="30" y="{y}" width="270" height="38" rx="8" fill="#111827" stroke="#334155" stroke-width="1.2"/>',
                f'<text x="44" y="{y + 23}" fill="#38bdf8" font-family="monospace" font-size="12" font-weight="700">{da}</text>',
                f'<rect x="378" y="{y + 5}" width="204" height="28" rx="14" fill="#09101f" stroke="{col}" stroke-width="1.3"/>',
                f'<text x="480" y="{y + 23}" text-anchor="middle" fill="{col}" font-size="11" font-weight="700">{kind}</text>',
                f'<rect x="660" y="{y}" width="270" height="38" rx="8" fill="#111827" stroke="{col}" stroke-width="1.3"/>',
                f'<text x="674" y="{y + 23}" fill="#f8fafc" font-family="monospace" font-size="12" font-weight="700">{db}</text>',
            ]
        )
    lines.append("</svg>")
    return "\n".join(lines)


def render_contradiction_html(report: ContradictionReport) -> str:
    cs = report.corpus_summary
    u = report.usage
    rag = report.rag_comparison or {}
    ptok = u.prompt_tokens if u else int(cs.get("total_est_tokens", 0))
    ctok = u.cached_tokens if u else 0
    cache_pct = round(100.0 * ctok / ptok, 1) if ptok else 0.0
    cost = u.cost_usd if u else 0.0
    sav_x = u.savings_multiplier if u else 0.0
    rtok = u.reasoning_tokens if u else 0
    lat = u.latency_seconds if u else 0.0
    is_mock = u.mock if u else False

    cards = []
    for f in report.findings:
        cards.append(
            f"""
            <article class="card sev-{_esc(f.severity)}" data-sev="{_esc(f.severity)}" data-kind="{_esc(f.kind)}">
              <div class="card-head">
                <div class="badges">
                  <span class="badge b-{_esc(f.severity)}">{_esc(f.severity.upper())}</span>
                  <span class="badge b-kind">{_esc(f.kind.replace('_', ' '))}</span>
                  <span class="badge b-id">{_esc(f.id)}</span>
                </div>
                <div class="pair"><code>{_esc(f.doc_a_id)}</code> <span style="color:#ff5c7c;">⚡</span> <code>{_esc(f.doc_b_id)}</code></div>
              </div>
              <h3>{_esc(f.title)}</h3>
              <p class="summary">{_esc(f.summary)}</p>
              <div class="claims-grid">
                <div class="claim-box">
                  <div class="cl-label">Claim in {_esc(f.doc_a_id)}</div>
                  <p>{_esc(f.doc_a_claim)}</p>
                </div>
                <div class="claim-box claim-b">
                  <div class="cl-label">Counter-Claim in {_esc(f.doc_b_id)}</div>
                  <p>{_esc(f.doc_b_claim)}</p>
                </div>
              </div>
              <div class="meta-grid">
                <div class="meta-box"><div class="cl-label">Conflict Mechanism</div><p>{_esc(f.conflict_mechanism)}</p></div>
                <div class="meta-box meta-rag"><div class="cl-label">Why Chunked RAG Misses This</div><p>{_esc(f.why_rag_misses_this)}</p></div>
                <div class="meta-box meta-fix"><div class="cl-label">Resolution / Experiment Needed</div><p>{_esc(f.resolution_needed)}</p></div>
              </div>
            </article>
            """
        )

    rag_html = ""
    if rag:
        rows = []
        for item in rag.get("per_finding") or []:
            ok_pill = (
                '<span class="pill-ok">BOTH SEEN</span>'
                if item.get("recoverable_by_rag")
                else '<span class="pill-miss">MISSED BY RAG</span>'
            )
            a_mark = "✓" if item.get("doc_a_seen") else "✗"
            b_mark = "✓" if item.get("doc_b_seen") else "✗"
            rows.append(
                f"<tr><td><code>{_esc(item.get('id'))}</code></td>"
                f"<td>{_esc(item.get('title'))}</td>"
                f"<td><code>{_esc(item.get('doc_a_id'))}</code> ({a_mark})</td>"
                f"<td><code>{_esc(item.get('doc_b_id'))}</code> ({b_mark})</td>"
                f"<td>{ok_pill}</td></tr>"
            )
        rag_html = f"""
        <section class="panel">
          <div class="panel-head">
            <h2>Empirical Proof: Standard BM25 RAG vs. SubQ Savant 4M Single-Pass</h2>
            <span class="tag">{rag.get('findings_missed_by_rag', 0)}/{rag.get('findings_total', 0)} contradictions invisible to RAG</span>
          </div>
          <p class="sub" style="margin-bottom:14px;">BM25 RAG (top-{rag.get('rag_config', {}).get('top_k', 16)}) retrieved chunks from only <strong>{rag.get('rag_docs_seen', 0)}/{rag.get('total_docs', 0)} documents ({rag.get('rag_doc_coverage_pct', 0)}%)</strong>, whereas SubQ Savant 1.4 read <strong>100% of all {rag.get('total_docs', 0)} documents simultaneously</strong>.</p>
          <div class="table-wrap">
            <table>
              <thead><tr><th>ID</th><th>Contradiction</th><th>Doc A Retrieved?</th><th>Doc B Retrieved?</th><th>RAG Verdict</th></tr></thead>
              <tbody>{''.join(rows)}</tbody>
            </table>
          </div>
        </section>
        """

    blindspots_html = "".join(f"<li>{_esc(b)}</li>" for b in report.field_blindspots)
    mock_banner = (
        '<div class="mock-banner">OFFLINE MOCK DEMO — Export <code>SUBQ_API_KEY</code> and re-run without <code>--mock</code> for live SubQ Savant 1.4 synthesis.</div>'
        if is_mock
        else ""
    )
    svg = _render_conflict_svg(report)
    raw_json = html.escape(json.dumps(report.to_dict(), indent=2)[:40000])

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>Contradiction Engine · {_esc(cs.get('corpus_name', 'Corpus'))}</title>
<style>
  :root {{ --bg:#070b14; --surf:#0e1626; --surf2:#131f35; --bdr:#1e2d4a; --txt:#e2e8f0; --muted:#94a3b8; --acc:#38bdf8; --grn:#34d399; --crit:#ff5c7c; --high:#ff9f43; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; background:radial-gradient(circle at top right, #1b1535 0%, var(--bg) 52%); color:var(--txt); font-family:-apple-system,BlinkMacSystemFont,Inter,Segoe UI,sans-serif; line-height:1.55; }}
  .wrap {{ max-width:1120px; margin:0 auto; padding:28px 20px 64px; }}
  .mock-banner {{ background:rgba(255,159,67,.14); border:1px solid rgba(255,159,67,.45); color:#ffd099; padding:10px 14px; border-radius:10px; font-size:13px; margin-bottom:18px; }}
  .hero {{ background:linear-gradient(135deg, rgba(255,92,124,.10), rgba(56,189,248,.09)); border:1px solid var(--bdr); border-radius:16px; padding:24px 26px; margin-bottom:22px; }}
  .brand {{ font-family:ui-monospace,monospace; font-size:12.5px; color:var(--acc); letter-spacing:.06em; text-transform:uppercase; }}
  h1 {{ margin:6px 0 8px; font-size:28px; }}
  .sub {{ margin:0; color:#cbd5e1; max-width:900px; font-size:15px; }}
  .kpis {{ display:grid; grid-template-columns:repeat(auto-fit, minmax(175px,1fr)); gap:12px; margin-top:20px; }}
  .kpi {{ background:rgba(7,11,20,.65); border:1px solid var(--bdr); border-radius:12px; padding:12px 14px; }}
  .kpi-l {{ font-size:11px; color:var(--muted); text-transform:uppercase; letter-spacing:.07em; }}
  .kpi-v {{ font-size:22px; font-weight:700; margin-top:4px; font-family:ui-monospace,monospace; }}
  .kpi-s {{ font-size:11.5px; color:var(--muted); margin-top:2px; }}
  .panel {{ background:var(--surf); border:1px solid var(--bdr); border-radius:16px; padding:20px 22px; margin-bottom:22px; }}
  .panel-head {{ display:flex; flex-wrap:wrap; justify-content:space-between; align-items:center; gap:10px; margin-bottom:14px; }}
  h2 {{ margin:0; font-size:18px; }}
  .tag {{ background:rgba(56,189,248,.14); border:1px solid rgba(56,189,248,.35); color:var(--acc); padding:4px 10px; border-radius:999px; font-size:12px; font-weight:600; }}
  .graph-svg {{ width:100%; height:auto; display:block; background:rgba(7,11,20,.55); border-radius:12px; border:1px solid var(--bdr); }}
  .filters {{ display:flex; flex-wrap:wrap; gap:8px; margin-bottom:14px; }}
  .fbtn {{ background:var(--surf2); color:var(--txt); border:1px solid var(--bdr); border-radius:999px; padding:6px 12px; font-size:12.5px; cursor:pointer; }}
  .fbtn.active {{ background:var(--acc); color:#04101f; border-color:var(--acc); font-weight:600; }}
  .card {{ background:var(--surf2); border:1px solid var(--bdr); border-left:4px solid var(--acc); border-radius:12px; padding:16px 18px; margin-bottom:14px; }}
  .sev-critical {{ border-left-color:var(--crit); }}
  .sev-high {{ border-left-color:var(--high); }}
  .card-head {{ display:flex; flex-wrap:wrap; justify-content:space-between; align-items:center; gap:8px; margin-bottom:8px; }}
  .badges {{ display:flex; flex-wrap:wrap; gap:6px; }}
  .badge {{ font-size:11px; font-weight:700; padding:3px 8px; border-radius:6px; text-transform:uppercase; }}
  .b-critical {{ background:rgba(255,92,124,.18); color:#ff8aa1; }}
  .b-high {{ background:rgba(255,159,67,.18); color:#ffbe7d; }}
  .b-medium {{ background:rgba(75,207,250,.16); color:#7ce0ff; }}
  .b-low {{ background:rgba(148,163,184,.18); color:#cbd5e1; }}
  .b-kind {{ background:rgba(129,140,248,.16); color:#a5b4fc; }}
  .b-id {{ background:rgba(15,23,42,.8); color:var(--muted); font-family:monospace; }}
  .pair {{ font-family:ui-monospace,monospace; font-size:12px; color:#cbd5e1; }}
  .card h3 {{ margin:4px 0 8px; font-size:16.5px; }}
  .summary {{ margin:0 0 12px; color:#cbd5e1; font-size:14px; }}
  .claims-grid, .meta-grid {{ display:grid; grid-template-columns:repeat(auto-fit, minmax(260px,1fr)); gap:10px; margin-bottom:10px; }}
  .claim-box, .meta-box {{ background:rgba(7,11,20,.55); border:1px solid var(--bdr); border-radius:10px; padding:10px 12px; font-size:13px; }}
  .claim-b {{ border-color:rgba(255,92,124,.4); }}
  .cl-label {{ font-size:11px; font-weight:700; text-transform:uppercase; letter-spacing:.05em; color:var(--muted); margin-bottom:4px; }}
  .meta-rag .cl-label {{ color:var(--high); }}
  .meta-fix .cl-label {{ color:var(--grn); }}
  .claim-box p, .meta-box p {{ margin:0; color:#cbd5e1; }}
  .table-wrap {{ overflow-x:auto; }}
  table {{ width:100%; border-collapse:collapse; font-size:13px; }}
  th, td {{ text-align:left; padding:9px 10px; border-bottom:1px solid var(--bdr); }}
  th {{ color:var(--muted); font-size:11.5px; text-transform:uppercase; }}
  .pill-miss {{ background:rgba(255,92,124,.18); color:#ff8aa1; padding:2px 8px; border-radius:999px; font-size:11px; font-weight:700; }}
  .pill-ok {{ background:rgba(52,211,153,.16); color:#6ee7b7; padding:2px 8px; border-radius:999px; font-size:11px; font-weight:700; }}
  ul.blindspots {{ margin:0; padding-left:20px; color:#cbd5e1; }}
  ul.blindspots li {{ margin-bottom:8px; }}
  details {{ margin-top:10px; }}
  summary {{ cursor:pointer; color:var(--acc); font-size:13px; font-weight:600; }}
  pre {{ background:#050810; border:1px solid var(--bdr); border-radius:10px; padding:12px; overflow-x:auto; font-size:12px; white-space:pre-wrap; }}
</style>
</head>
<body>
<div class="wrap">
  {mock_banner}
  <header class="hero">
    <div class="brand">Contradiction Engine · Whole-Corpus 4M Document Intelligence · SubQ Savant 1.4</div>
    <h1>{_esc(cs.get('corpus_name', 'Document Corpus'))}</h1>
    <p class="sub">{_esc(report.executive_summary)}</p>
    <div class="kpis">
      <div class="kpi"><div class="kpi-l">Single-Pass Corpus</div><div class="kpi-v">{_fmt_tok(ptok)} tok</div><div class="kpi-s">{cs.get('documents_count', 0)} full documents</div></div>
      <div class="kpi"><div class="kpi-l">Prefix Cache Hit</div><div class="kpi-v" style="color:var(--grn);">{cache_pct}%</div><div class="kpi-s">{_fmt_tok(ctok)} cached @ $0.01/1M</div></div>
      <div class="kpi"><div class="kpi-l">Savant Cost</div><div class="kpi-v">${cost:.4f}</div><div class="kpi-s">{sav_x:.1f}x cheaper than dense 1M+</div></div>
      <div class="kpi"><div class="kpi-l">Contradictions</div><div class="kpi-v">{len(report.findings)}</div><div class="kpi-s">{_fmt_tok(rtok)} reasoning tok · {lat:.1f}s</div></div>
    </div>
  </header>

  <section class="panel">
    <div class="panel-head">
      <h2>Cross-Document Contradiction Graph</h2>
      <span class="tag">session: {_esc(cs.get('session_id', ''))}</span>
    </div>
    {svg}
  </section>

  {rag_html}

  <section class="panel">
    <div class="panel-head"><h2>Detected Cross-Document Contradictions ({len(report.findings)})</h2></div>
    <div class="filters">
      <button class="fbtn active" onclick="flt('all', this)">All</button>
      <button class="fbtn" onclick="flt('critical', this)">Critical</button>
      <button class="fbtn" onclick="flt('high', this)">High</button>
      <button class="fbtn" onclick="flt('direct_contradiction', this)">Direct Contradiction</button>
      <button class="fbtn" onclick="flt('metric_incompatibility', this)">Metric Incompatibility</button>
    </div>
    {''.join(cards) or '<p style="color:#94a3b8;">No contradictions reported.</p>'}
  </section>

  <section class="panel">
    <div class="panel-head"><h2>Field-Wide Blindspots (Global Absence Detection)</h2></div>
    <ul class="blindspots">{blindspots_html}</ul>
    <details><summary>Inspect SubQ Savant Reasoning Trace</summary><pre>{_esc(report.reasoning_trace)}</pre></details>
    <details><summary>Inspect Raw Structured JSON</summary><pre>{raw_json}</pre></details>
  </section>
</div>
<script>
function flt(k, btn) {{
  document.querySelectorAll('.fbtn').forEach(b => b.classList.remove('active'));
  btn.classList.add('active');
  document.querySelectorAll('.card').forEach(c => {{
    c.style.display = (k === 'all' || c.dataset.sev === k || c.dataset.kind === k) ? 'block' : 'none';
  }});
}}
</script>
</body>
</html>
"""


def write_contradiction_html(report: ContradictionReport, output_path: str | Path) -> Path:
    dest = Path(output_path).resolve()
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(render_contradiction_html(report), encoding="utf-8")
    return dest
