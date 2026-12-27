"""CLI: collect (live cycle) | run | extract | queue | decide | brief |
compile | benchmark | stats. Clone-and-run: python3 -m bayyina.cli run"""
import argparse, json, os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from bayyina.ledger import Ledger
from bayyina.pipeline import Pipeline
from bayyina.seed import load_seed
from bayyina.collect import run_cycle
from bayyina.extract import extract_file
from bayyina.compiler import compile_claim, anomaly_scan

ROOT = os.path.join(os.path.dirname(__file__), "..", "..")
SEED = os.path.join(ROOT, "data", "seed")
OUT = os.path.join(ROOT, "output")

def main(argv=None):
    p = argparse.ArgumentParser(prog="bayyina")
    p.add_argument("cmd", choices=["collect", "run", "extract", "queue", "decide",
                                   "brief", "compile", "benchmark", "stats"])
    p.add_argument("--db", default=os.path.join(OUT, "ledger.db"))
    p.add_argument("--file"); p.add_argument("--url", default="")
    p.add_argument("--claim"); p.add_argument("--decision", default="accept_with_warning")
    p.add_argument("--reviewer", default=""); p.add_argument("--rationale", default="")
    p.add_argument("--op", default="quote"); p.add_argument("--ids", default="")
    p.add_argument("--text", default=""); p.add_argument("--headline", action="store_true")
    a = p.parse_args(argv)
    os.makedirs(OUT, exist_ok=True)
    ledger = Ledger(a.db)
    if a.cmd == "collect":
        summary_path = os.path.join(ROOT, "docs", "collection-summary.json")
        try:
            res = run_cycle(ledger)
        finally:
            # failure still exports the gap/counts summary for the commit
            # step; the non-zero exit below keeps the run red
            ledger.write_summary(summary_path)
        print(json.dumps(res, ensure_ascii=False, indent=1))
        print(json.dumps(ledger.counts(), ensure_ascii=False))
        return 0 if all(v["ok"] for v in res.values()) else 1
    if a.cmd in ("run", "brief", "stats", "queue"):
        r = Pipeline(ledger).run(SEED)
        open(os.path.join(OUT, "brief.md"), "w", encoding="utf-8").write(r["brief"])
        if a.cmd == "brief": print(r["brief"])
        elif a.cmd == "queue":
            for row in ledger.rows("claims"):
                if row["status"] == "review":
                    print(row["id"], row["label"], row["reasons"])
        else:
            print(json.dumps({k: v for k, v in r.items() if k != "brief"},
                             ensure_ascii=False, indent=1, default=str))
        return 0
    if a.cmd == "extract":
        if not a.file or not a.url:
            print("extract needs --file and --url (document origin)"); return 2
        try:
            claims = extract_file(a.file, a.url)
        except RuntimeError as e:
            ledger.log_cycle(f"extract:{os.path.basename(a.file)}",
                             time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                             False, error="extraction_gap", detail=str(e))
            print(json.dumps({"ok": False, "gap": str(e)}, ensure_ascii=False)); return 1
        for c in claims: ledger.upsert(c)
        print(json.dumps([c.to_dict() for c in claims], ensure_ascii=False, indent=1))
        return 0
    if a.cmd == "decide":
        ledger.record_review(a.claim, a.decision, a.reviewer, a.rationale)
        print(json.dumps(ledger.counts(), ensure_ascii=False)); return 0
    if a.cmd == "compile":
        claims = load_seed(SEED)
        out = compile_claim(claims, {"op": a.op, "ids": [i for i in a.ids.split(",") if i],
                                     "text": a.text, "headline": a.headline})
        print(json.dumps(out, ensure_ascii=False, indent=1)); return 0
    if a.cmd == "benchmark":
        times = []
        for _ in range(5):
            fresh = Ledger(":memory:"); t0 = time.time()
            r = Pipeline(fresh).run(SEED); times.append(time.time() - t0)
        median = sorted(times)[2]
        print(json.dumps({"claims": r["claims"], "median_seconds": round(median, 3),
                          "claims_per_second": round(r["claims"] / median),
                          "api_cost_usd": 0}, ensure_ascii=False, indent=1))
        return 0

if __name__ == "__main__":
    raise SystemExit(main())
