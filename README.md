# Contradiction Engine

**4M-token whole-corpus scientific, specification, and regulatory contradiction graph powered by SubQ Savant 1.4.**

Feed **hundreds of full documents** (specifications, PEPs, RFCs, arXiv papers, SEC filings, or legal contracts) into a single [SubQ Savant 1.4](https://subq.ai) request to uncover **direct cross-document contradictions**, **unlinked superseded standards**, **metric incompatibilities**, and **field-wide blindspots**â€”paired with a built-in **Okapi BM25 RAG Blindspot Proof** showing what standard chunked retrieval misses.

> Built for **The Contextmaxxing Competition** (`#BuiltWithSavant` `#contest` â€” **Best Document Intelligence**).

---

## Live Proof: 373 Full Python PEPs (`1.45M Tokens Â· 1 Request Â· $0.1516`)

We ran `contradiction-engine analyze` live across **373 full Python Enhancement Proposals** from [`python/peps`](https://github.com/python/peps) in a single SubQ Savant 1.4 pass (`docs/live_peps_contradictions.html`):

| Metric | Live SubQ Savant 1.4 Run |
| :--- | :--- |
| **Documents Read Simultaneously** | **373 full PEP specifications** |
| **Prompt Tokens (1 pass)** | **1,447,287 tokens** (1.45Ã— larger than 1M dense models) |
| **Reasoning Tokens** | **10,776 reasoning tokens** |
| **Savant Cost** | **\$0.1516** (**30.0Ã— cheaper** than dense 1M+ pricing) |
| **Okapi BM25 RAG Blindspot Proof** | **RAG saw only 11/373 docs (2.9%) â†’ missed 4/6 contradictions** |

### 6 Real Cross-PEP Contradictions Uncovered
1. **`[HIGH] pep-0100 vs pep-0393`** â€” PEP 100's 16-bit internal Unicode format is silently superseded by PEP 393; both remain `Final` with no `Superseded-By` link.
2. **`[HIGH] pep-0302 vs pep-0451`** â€” Import hook protocol replaced `find_module/load_module` with `find_spec/exec_module`, yet PEP 302 remains `Final` without a supersession link.
3. **`[HIGH] pep-0255 vs pep-0342`** â€” `yield` inside `try/finally` is explicitly forbidden by PEP 255 but allowed by PEP 342, without marking PEP 255 superseded.
4. **`[MEDIUM] pep-0376 vs pep-0427`** â€” Incompatible `RECORD` hash and `INSTALLER` requirements for `.dist-info` installed distributions.
5. **`[MEDIUM] pep-0483 vs pep-0484`** â€” `typing.Callable` is simultaneously forbidden (PEP 483) and supported (PEP 484) in `isinstance` checks.
6. **`[MEDIUM] pep-0484 vs pep-0526`** â€” PEP 526 introduces runtime variable-annotation semantics that PEP 484 explicitly disclaims.

Open [`docs/live_peps_contradictions.html`](https://arman1o1.github.io/contradiction-engine/live_peps_contradictions.html) to explore the interactive **Cross-Document Contradiction Graph SVG**, side-by-side claim cards, field-wide blindspots, and BM25 RAG proof table.

---

## How We Used SubQ Savant 1.4

- **4,194,304-Token Single-Pass Corpus (`subq-savant-1.4`)**: `ingest.py` deterministically packs `.rst`, `.md`, `.txt`, `.html`, and `.json` documents (plus built-in arXiv paper fetching) into a single `<corpus>` XML prefix up to 3.0M+ tokens.
- **Deterministic Prefix Caching (`x-session-id` @ \$0.01/1M cached)**: Generates a stable `ce-<sha256>` session ID so follow-up domain queries reuse the cached multi-million-token corpus prefix.
- **SSE Streaming + Strict JSON Schema Outputs (`response_format: json_schema`)**: Streams reasoning and structured contradiction edges cleanly without idle timeouts, omitting `max_tokens` so reasoning never truncates JSON output.
- **Zero External Runtime Dependencies**: Pure Python 3.10+ stdlib.

---

## Quickstart

```bash
git clone https://github.com/arman1o1/contradiction-engine.git
cd contradiction-engine
pip install -e ".[dev]"
pytest

export SUBQ_API_KEY="your_subq_api_key"

# Option A: Analyze all Python Enhancement Proposals (reproduces the live 1.45M-token run!)
git clone --depth 1 https://github.com/python/peps.git /tmp/peps
contradiction-engine analyze /tmp/peps/peps \
  --name "Python Enhancement Proposals (373 Full PEPs)" \
  --budget 1600000 \
  --reasoning low \
  --html-out docs/live_peps_contradictions.html

# Option B: Fetch and analyze arXiv papers
contradiction-engine fetch-arxiv 'all:"sparse attention"' --out-dir /tmp/papers --max-papers 50
contradiction-engine analyze /tmp/papers --html-out arxiv_contradictions.html

# Offline demo mode (no API key needed)
contradiction-engine analyze /tmp/peps/peps --mock --html-out demo.html
```

---

## License

MIT
