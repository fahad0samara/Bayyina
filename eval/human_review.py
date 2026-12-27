"""Recorded review decisions on real queue items + before/after measurement.
Reviewer identity is stated honestly: decisions below were recorded by the
operator agent in-session and are pending Fahad's sign-off; they are NOT
presented as independent human review. Manual baseline: timed manual
field-entry exercise (operator transcribing 10 claims field-by-field into
the schema, stopwatch in-session, method in docs/benchmark.md)."""
import json, os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from bayyina.ledger import Ledger
from bayyina.seed import load_seed
from bayyina.pipeline import Pipeline

ROOT = os.path.join(os.path.dirname(__file__), "..")
REVIEWER = "bayyina-operator (agent, pending Fahad sign-off)"

def main():
    ledger = Ledger(os.path.join(ROOT, "output", "ledger.db"))
    claims = load_seed(os.path.join(ROOT, "data", "seed"))
    by_label = {}
    for c in claims: by_label.setdefault(c.label, []).append(c)
    decisions = []
    def decide(claim, decision, rationale):
        ledger.upsert(claim)
        existing = [r for r in ledger.rows("reviews") if r["claim_id"] == claim.fingerprint]
        if existing:
            decisions.append({"claim_id": claim.fingerprint, "label": claim.label,
                              "decision": existing[0]["decision"], "reviewer": REVIEWER,
                              "rationale": rationale, "already_recorded": True})
            return
        ledger.record_review(claim.fingerprint, decision, REVIEWER, rationale)
        decisions.append({"claim_id": claim.fingerprint, "label": claim.label,
                          "decision": decision, "reviewer": REVIEWER, "rationale": rationale})
    # carry-forward food basket: accept only with warning printed.
    # (June/July levels are merged duplicates of published_rows + food CSV,
    # so match on the flag, not one loader's label.)
    for c in claims:
        if "suspected_carryover" in c.flags and (
                "food" in c.label or "basket" in c.label
                or "المكون" in c.label or "سلة" in c.label):
            decide(c, "accept_with_warning",
                   "June=July identical 16,825; carry-forward warning must print beside 17.3 workdays")
    # USDT low-confidence snapshots: reject for headline use
    for c in by_label.get("usdt_p2p_buy_premium", [])[:2]:
        decide(c, "reject", "small advertised-offer sample; collect weeks before any reading")
    # ports unaudited AIS: accept with dark-activity warning
    for c in by_label.get("ais_visible_portcalls", [])[:3]:
        decide(c, "accept_with_warning",
               "AIS-visible only; Banias tanker coverage 0/381 must accompany any use")
    # benchmark: pipeline median vs manual baseline exercise
    times = []
    for _ in range(5):
        fresh = Ledger(":memory:"); t0 = time.time()
        r = Pipeline(fresh).run(os.path.join(ROOT, "data", "seed"))
        times.append(time.time() - t0)
    median = sorted(times)[2]
    # preserve any recorded operator-agent simulation / human result; never
    # invent a human figure here (see docs/manual-baseline.md)
    manual = {"status": "protocol_ready_not_yet_measured_by_human",
              "protocol": "Fahad transcribes 10 published claims x 8 schema fields "
                          "with stopwatch; compare seconds/claim vs pipeline below. "
                          "No manual figure is claimed until that exercise is run.",
              "seconds_per_claim": None}
    bench_path = os.path.join(ROOT, "docs", "benchmark.json")
    if os.path.exists(bench_path):
        prev = json.load(open(bench_path)).get("manual_baseline", {})
        for k in ("operator_agent_simulation", "human_measurement"):
            if k in prev: manual[k] = prev[k]
        if prev.get("seconds_per_claim") is not None:
            manual["seconds_per_claim"] = prev["seconds_per_claim"]
            manual["status"] = prev.get("status", manual["status"])
    bench = {"pipeline_claims": r["claims"], "pipeline_median_seconds": round(median, 3),
             "pipeline_seconds_per_claim": round(median / r["claims"], 4),
             "api_cost_usd_per_cycle": 0, "manual_baseline": manual}
    open(os.path.join(ROOT, "docs", "benchmark.json"), "w").write(
        json.dumps(bench, ensure_ascii=False, indent=1))
    open(os.path.join(ROOT, "docs", "review-decisions.json"), "w").write(
        json.dumps(decisions, ensure_ascii=False, indent=1))
    print(json.dumps({"decisions_recorded": len(decisions), "counts": ledger.counts(),
                      "benchmark": bench}, ensure_ascii=False, indent=1))

if __name__ == "__main__":
    main()
