# Bayyina — بيّنة

**An evidence compiler for Syrian economic data.** Numbers enter only as
full records — value, qualifier, unit, period, publisher, publication date,
source link, definition, confidence, and field-level provenance — and
claims are *compiled* (period/unit/scope/definition/qualifier type-checked)
before any number is emitted. Invalid claims produce compiler diagnostics
(`E_PERIOD_LENGTH_MISMATCH`, `E_QUALIFIER_ARITHMETIC`, …), not prose.

Built for a research team that publishes Syria numbers it must defend:
the refusals are the product. No summing non-homogeneous periods, no
growth without equal periods, no percent without a denominator, no
"أكثر من" promoted to an exact value, no low-confidence headline,
absence of signal is never zero, and a failed collection is a declared
gap — never a zero.

## Clone and run (one command, Python stdlib only)

```bash
python3 run.py            # seed pipeline -> output/brief.md + ledger
python3 run.py collect    # one live cycle: World Bank + IMF PortWatch
python3 -m unittest discover -s tests
python3 eval/run_heldout.py
```

No pip install, no API key, no paths outside this repo. The Python code is
stdlib-only; two extraction adapters shell out to external binaries when
present — `pdftotext` (poppler) for PDF layout and `tesseract` (ara+eng)
for image OCR (`pdftoppm` in the demo script). Without them the extractor
records a declared gap (or a limited stdlib PDF fallback), never a fake
transcript.

## What is inside

| Stage | Module | Evidence |
|---|---|---|
| Live scheduled collection, 2 legal keyless sources | `src/bayyina/collect.py`, `.github/workflows/collect.yml` (weekly cron) | `docs/collection-summary.json` (derived counts/gaps only, written by the code; `ledger.db` is never committed): 3 live rounds on 2026-12-27 = 6 source-cycles (World Bank + PortWatch each round; rounds 2–3 added 0 new rows — idempotent), WDI nulls declared as gaps, plus 1 labelled failure drill = 7 cycle records, 1 gap |
| Arabic raw extraction PDF/image → full record | `src/bayyina/extract.py` | `docs/extraction-evidence.json`: SCPR Arabic bulletin (CC BY-NC-ND) extracted to 28 records with page/line locators, verbatim excerpts withheld; all 28 held at `review` (0 usable — cover-month periods, compound/cumulative figures and denominator-less percents are flagged, not promoted); WFP download 403 = declared gap; image OCR adapter (tesseract ara+eng) — engine absent here, gap declared, not faked |
| Claim compiler + anomaly passes | `src/bayyina/compiler.py` | diagnostics, carry-forward/contradiction/gap/stale scan, mirror guard (Nasib vs Jaber) |
| Ledger + recorded review | `src/bayyina/ledger.py` | SQLite claims/cycles/gaps/reviews; reviewer+rationale mandatory |
| MCP server | `src/bayyina/mcp_server.py` | 10 tools external agents call; arithmetic never freehand |
| Held-out evaluation | `eval/heldout.jsonl` (36 cases, judge-authored) | `docs/heldout-results.json`: value P/R 1.00, unit 0.97, qualifier 0.94, period 0.81, decision 0.25 with confusion published (see below) |
| Benchmark | `eval/human_review.py` | pipeline 105 claims, median 0.007s, $0/cycle; manual baseline protocol ready, **not yet measured by a human — no figure claimed** |

## Honest limits (read before judging)

- **Decision disagreement is published, not hidden.** Held-out authors
  labelled correctly-extracted records "usable"; Bayyina holds every
  non-exact / unaudited / denominator-less record at `review` until a
  recorded human decision. Decision accuracy 0.25 is that policy
  difference, shown in the confusion matrix.
- **Review decisions recorded so far are operator-agent decisions pending
  Fahad's sign-off** (`docs/review-decisions.json`), not independent human
  review. The queue, schema and enforcement are real; the sign-off is owed.
- **Image OCR** needs tesseract with Arabic data installed; without it the
  extractor records a gap instead of inventing a transcript.
- **PortWatch** is pulled small (3 Syrian ports) via its official API;
  derivatives only with Kpler/UNGP/IMF attribution, no raw bulk
  redistribution, no commercial use. World Bank data is CC BY 4.0.
  See `docs/sources-legal.md`.
- Deterministic stages, not LLM agents: an LLM may propose upstream;
  guards dispose here. No model is trusted with arithmetic or citation.

## Layout

```
run.py                  one-command entry
src/bayyina/            models · normalize · extract · collect · compiler · ledger · pipeline · mcp_server · cli
data/seed/              bundled published seed (inside repo, clone-safe)
eval/                   heldout.jsonl · run_heldout.py · demo_extract.py · human_review.py
docs/                   evidence/summary JSONs · sources-legal.md · review/benchmark records
tests/                  35 unittest tests, standard command
.github/workflows/      weekly scheduled collection
```

Presentation material (demo video, video script/frames, outreach note) and
generated output (`output/ledger.db`, `output/brief.md`) are gitignored on
purpose: the video is a presentation file shared as a file, not repo
content, and the ledger is regenerated locally — CI commits only the
derived `docs/collection-summary.json`.
