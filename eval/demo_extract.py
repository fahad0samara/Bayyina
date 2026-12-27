"""Real raw-material extraction demo: SCPR Arabic PDF bulletin (table) +
WFP PDF cross-check + image-OCR attempt (gap declared if tesseract absent).
Downloads from publisher URLs into data/raw (gitignored), extracts full
records with field provenance, writes docs/extraction-evidence.json."""
import json, os, sys, urllib.request, hashlib
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from bayyina.extract import extract_file, image_lines
from bayyina.ledger import Ledger

ROOT = os.path.join(os.path.dirname(__file__), "..")
DOCS = [
    ("scpr-2026-08-ar.pdf",
     "https://scpr-syria.org/wp-content/uploads/2026/11/Monthly-Bulletin-Issue-8-2026-AR-1.pdf"),
    ("wfp-2026-07.pdf", "https://docs.wfp.org/api/documents/WFP-0000175819/download/"),
]

def _redacted(claim):
    """Evidence sample without verbatim source text (NC-ND): keep the
    extracted facts and provenance locators, withhold every excerpt."""
    d = claim.to_dict()
    d["label"] = "[withheld: verbatim source text, NC-ND]"
    d["raw_excerpt"] = ""
    d["field_provenance"] = {
        f: {"locator": v.get("locator", ""), "excerpt": "[withheld: NC-ND]"}
        for f, v in d["field_provenance"].items()}
    return d

def main():
    raw = os.path.join(ROOT, "data", "raw"); os.makedirs(raw, exist_ok=True)
    ledger = Ledger(os.path.join(ROOT, "output", "ledger.db"))
    evidence = {}
    for name, url in DOCS:
        path = os.path.join(raw, name)
        if not os.path.exists(path):
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "Bayyina/2.0 research"})
                with urllib.request.urlopen(req, timeout=60) as r:
                    open(path, "wb").write(r.read())
            except Exception as e:  # download failure = declared gap, never faked
                evidence[name] = {"url": url, "ok": False, "gap": f"{type(e).__name__}: {e}"}
                print(name, "GAP", evidence[name]["gap"]); continue
        sha = hashlib.sha256(open(path, "rb").read()).hexdigest()
        claims = extract_file(path, url)
        for c in claims: ledger.upsert(c)
        evidence[name] = {"url": url, "sha256": sha, "bytes": os.path.getsize(path),
                          "licence_note": "SCPR bulletin is CC BY-NC-ND 4.0: numeric "
                                          "facts + locators only below; every verbatim "
                                          "excerpt/label is withheld, not redistributed",
                          "claims_extracted": len(claims),
                          "by_status": {s: sum(1 for c in claims if c.status == s)
                                        for s in ("usable", "review", "rejected")},
                          "sample": [_redacted(c) for c in claims[:8]]}
        print(name, evidence[name]["claims_extracted"], evidence[name]["by_status"])
    # image path: render SCPR p.8 to PNG, attempt OCR; absence = declared gap
    img = os.path.join(raw, "scpr-p8.png")
    os.system(f"pdftoppm -png -r 150 -f 8 -l 8 {os.path.join(raw,'scpr-2026-08-ar.pdf')} "
              f"{os.path.join(raw,'scpr-p8')} >/dev/null 2>&1")
    rendered = [f for f in os.listdir(raw) if f.startswith("scpr-p8")]
    try:
        if not rendered: raise RuntimeError("pdftoppm produced no image")
        lines, _ = image_lines(os.path.join(raw, rendered[0]))
        evidence["image_ocr"] = {"ok": True, "lines": len(lines), "file": rendered[0]}
    except RuntimeError as e:
        evidence["image_ocr"] = {"ok": False, "gap": str(e),
                                 "rendered_page_image": rendered[0] if rendered else None,
                                 "note": "OCR adapter implemented (tesseract ara+eng); "
                                         "engine absent in this environment — declared, not faked"}
    print("image_ocr", evidence["image_ocr"])
    open(os.path.join(ROOT, "docs", "extraction-evidence.json"), "w").write(
        json.dumps(evidence, ensure_ascii=False, indent=1))
    print(json.dumps(ledger.counts(), ensure_ascii=False))

if __name__ == "__main__":
    main()
