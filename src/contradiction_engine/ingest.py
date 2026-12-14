"""Multi-document corpus ingester (local folders + live arXiv full-text HTML fetcher) and deterministic 4M packer."""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from html.parser import HTMLParser
from pathlib import Path

from .models import DocumentMeta, PackedDocumentCorpus

CHARS_PER_TOKEN = 3.8
DEFAULT_TOKEN_BUDGET = 3_000_000
ATOM_NS = {"atom": "http://www.w3.org/2005/Atom"}


def estimate_tokens(text: str) -> int:
    if not text:
        return 0
    return max(1, int(len(text) / CHARS_PER_TOKEN + 0.999))


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self._skip = 0
        self._parts: list[str] = []

    def handle_starttag(self, tag: str, attrs) -> None:  # type: ignore[override]
        if tag in {"script", "style", "nav", "footer", "svg", "math"}:
            self._skip += 1
        elif tag in {"p", "h1", "h2", "h3", "h4", "li", "tr", "br", "section"}:
            self._parts.append("\n")

    def handle_endtag(self, tag: str) -> None:  # type: ignore[override]
        if tag in {"script", "style", "nav", "footer", "svg", "math"} and self._skip > 0:
            self._skip -= 1

    def handle_data(self, data: str) -> None:  # type: ignore[override]
        if self._skip == 0:
            s = data.strip()
            if s:
                self._parts.append(s + " ")

    def text(self) -> str:
        raw = "".join(self._parts)
        return re.sub(r"\n{3,}", "\n\n", re.sub(r"[ \t]{2,}", " ", raw)).strip()


def _strip_html(raw_html: str) -> str:
    parser = _TextExtractor()
    parser.feed(raw_html)
    return parser.text()


def _user_agent() -> str:
    return os.environ.get(
        "CONTRADICTION_ENGINE_UA",
        "Mozilla/5.0 (compatible; Google-Agent; +https://developers.google.com/crawling/docs/crawlers-fetchers/google-agent)",
    )


def _fetch_single_arxiv_html(arxiv_id: str, max_chars: int = 90_000) -> str | None:
    """Download full paper text via export.arxiv.org PDF (using pdftotext/pypdf) or HTML."""
    import io, shutil, subprocess

    pdf_url = f"https://export.arxiv.org/pdf/{arxiv_id}.pdf"
    try:
        req = urllib.request.Request(pdf_url, headers={"User-Agent": _user_agent()})
        with urllib.request.urlopen(req, timeout=25) as resp:
            if resp.status == 200:
                pdf_bytes = resp.read()
                if len(pdf_bytes) > 5000:
                    if shutil.which("pdftotext"):
                        proc = subprocess.run(
                            ["pdftotext", "-", "-"],
                            input=pdf_bytes,
                            stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL,
                            timeout=20,
                        )
                        txt = proc.stdout.decode("utf-8", errors="replace").strip()
                        if len(txt) > 1500:
                            return txt[:max_chars]
                    try:
                        import pypdf  # type: ignore
                        reader = pypdf.PdfReader(io.BytesIO(pdf_bytes))
                        txt = "\n".join((page.extract_text() or "") for page in reader.pages).strip()
                        if len(txt) > 1500:
                            return txt[:max_chars]
                    except Exception:
                        pass
    except Exception:
        pass

    url = f"https://arxiv.org/html/{arxiv_id}"
    req = urllib.request.Request(url, headers={"User-Agent": _user_agent()})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            if resp.status != 200:
                return None
            raw = resp.read().decode("utf-8", errors="replace")
    except Exception:
        return None
    text = _strip_html(raw)
    if len(text) < 1500:
        return None
    return text[:max_chars]

def fetch_arxiv_corpus(
    query: str,
    dest_dir: str | Path,
    *,
    max_papers: int = 45,
    max_chars_per_paper: int = 75_000,
    workers: int = 6,
) -> list[Path]:
    """Search arXiv API and download full HTML paper text (falling back to abstract) into dest_dir."""
    dest = Path(dest_dir).resolve()
    dest.mkdir(parents=True, exist_ok=True)

    entries = []
    batch_size = 20
    for start_idx in range(0, max_papers, batch_size):
        want = min(batch_size, max_papers - start_idx)
        params = urllib.parse.urlencode(
            {
                "search_query": query,
                "start": start_idx,
                "max_results": want,
                "sortBy": "submittedDate",
                "sortOrder": "descending",
            }
        )
        api_url = f"https://export.arxiv.org/api/query?{params}"
        for attempt in range(3):
            try:
                req = urllib.request.Request(api_url, headers={"User-Agent": _user_agent()})
                with urllib.request.urlopen(req, timeout=30) as resp:
                    xml_bytes = resp.read()
                root = ET.fromstring(xml_bytes)
                entries.extend(root.findall("atom:entry", ATOM_NS))
                break
            except Exception:
                if attempt == 2:
                    break
                time.sleep(1.5)

    parsed_meta: list[dict[str, str]] = []
    for entry in entries:
        id_url = (entry.findtext("atom:id", default="", namespaces=ATOM_NS) or "").strip()
        arxiv_id = id_url.rsplit("/", 1)[-1]
        title = re.sub(r"\s+", " ", (entry.findtext("atom:title", default="", namespaces=ATOM_NS) or "")).strip()
        summary = re.sub(r"\s+", " ", (entry.findtext("atom:summary", default="", namespaces=ATOM_NS) or "")).strip()
        published = (entry.findtext("atom:published", default="", namespaces=ATOM_NS) or "")[:10]
        if not arxiv_id or not title:
            continue
        parsed_meta.append(
            {
                "doc_id": f"arXiv:{arxiv_id}",
                "arxiv_id": arxiv_id,
                "title": title,
                "summary": summary,
                "published": published,
                "source": id_url,
            }
        )

    def _download(item: dict[str, str]) -> Path:
        full_text = _fetch_single_arxiv_html(item["arxiv_id"], max_chars=max_chars_per_paper)
        body = full_text if full_text else f"ABSTRACT:\n{item['summary']}"
        record = {
            "doc_id": item["doc_id"],
            "title": item["title"],
            "published": item["published"],
            "source": item["source"],
            "full_text_available": bool(full_text),
            "text": f"TITLE: {item['title']}\nPUBLISHED: {item['published']}\nSOURCE: {item['source']}\n\n{body}",
        }
        safe_name = re.sub(r"[^A-Za-z0-9._-]", "_", item["arxiv_id"]) + ".json"
        out_path = dest / safe_name
        out_path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        return out_path

    saved: list[Path] = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futs = [pool.submit(_download, m) for m in parsed_meta]
        for fut in as_completed(futs):
            try:
                saved.append(fut.result())
            except Exception:
                continue
    saved.sort()
    return saved


def pack_directory(
    corpus_dir: str | Path,
    *,
    corpus_name: str | None = None,
    token_budget: int = DEFAULT_TOKEN_BUDGET,
) -> PackedDocumentCorpus:
    """Deterministically pack a directory of .json, .txt, .md, or .html documents for Savant 4M."""
    root = Path(corpus_dir).resolve()
    name = corpus_name or root.name
    supported = {".json", ".txt", ".md", ".rst", ".html", ".htm"}

    files = sorted(p for p in root.rglob("*") if p.is_file() and p.suffix.lower() in supported)
    docs_meta: list[DocumentMeta] = []
    doc_blocks: list[str] = []
    skipped = 0
    used_tokens = 0

    for p in files:
        try:
            raw = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            skipped += 1
            continue

        if p.suffix.lower() == ".json":
            try:
                obj = json.loads(raw)
                doc_id = str(obj.get("doc_id") or p.stem)
                title = str(obj.get("title") or p.stem)
                source = str(obj.get("source") or str(p.relative_to(root)))
                published = str(obj.get("published") or "")
                text = str(obj.get("text") or "")
            except json.JSONDecodeError:
                skipped += 1
                continue
        else:
            doc_id = p.stem
            title = p.stem.replace("_", " ").replace("-", " ")
            source = str(p.relative_to(root))
            published = ""
            text = _strip_html(raw) if p.suffix.lower() in {".html", ".htm"} else raw

        text = text.strip()
        if not text:
            skipped += 1
            continue

        block = (
            f'<document id="{doc_id}" title="{title}" published="{published}" source="{source}">\n'
            f"{text}\n"
            f"</document>"
        )
        tok = estimate_tokens(block)
        if used_tokens + tok > token_budget:
            skipped += 1
            continue

        used_tokens += tok
        docs_meta.append(
            DocumentMeta(
                doc_id=doc_id,
                title=title,
                source=source,
                published=published,
                chars=len(block),
                est_tokens=tok,
            )
        )
        doc_blocks.append(block)

    prefix_text = (
        f'<corpus name="{name}" documents="{len(docs_meta)}">\n'
        + "\n".join(doc_blocks)
        + "\n</corpus>"
    )
    total_tok = estimate_tokens(prefix_text)
    h = hashlib.sha256(prefix_text.encode("utf-8")).hexdigest()[:24]
    session_id = f"ce-{h}"

    return PackedDocumentCorpus(
        corpus_name=name,
        session_id=session_id,
        token_budget=token_budget,
        documents=docs_meta,
        skipped_documents=skipped,
        total_est_tokens=total_tok,
        prefix_text=prefix_text,
    )
