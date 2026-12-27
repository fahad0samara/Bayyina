"""Held-out evaluation: 36 cases authored by the judge, not the builder.
Field-level precision/recall for value/unit/qualifier/period + decision
confusion. Errors published unedited in docs/heldout-results.json.
Decision semantics: extractor status (usable/review/rejected for a brief);
a record extracted correctly but held for human review counts as review,
even where the case author wrote usable — that disagreement is reported,
not hidden."""
import json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from bayyina.extract import extract_from_lines
from bayyina.normalize import unit_of, parse_period

ROOT = os.path.join(os.path.dirname(__file__), "..")
UNIT_CANON = {"شاحنة": "trucks", "مسافر": "passengers", "حركة": "movements",
              "طن": "tonnes", "دولار": "USD", "٪": "percent", "%": "percent",
              "ليرة جديدة": "SYP_new", "ليرة قديمة": "SYP_old", "ليرة": "SYP",
              "نداء ميناء": "portcalls"}

def period_match(expected, claim):
    e = str(expected or "").strip()
    if e in ("غير محددة", "مقارنة سنوية غير مؤرخة", ""):
        return not claim.period_start
    if not claim.period_start: return False
    e = e.split(" مقابل ")[0].split(" + ")[0].strip()
    if "-Q" in e:
        y, q = e.split("-Q"); sm = (int(q) - 1) * 3 + 1
        return claim.period_start == f"{y}-{sm:02d}-01"
    if len(e) == 10 and e[4] == "-":
        return claim.period_start == e and claim.period_end == e
    if e.endswith("-H1"): return claim.period_start == f"{e[:4]}-01-01" and claim.period_end == f"{e[:4]}-06-30"
    if e.endswith("-H2"): return claim.period_start == f"{e[:4]}-07-01"
    if "/" in e:
        a, b = e.split("/")
        sa, _ = parse_period(a); _, eb = parse_period(b)
        return claim.period_start == sa and claim.period_end == eb
    s, en = parse_period(e)
    return claim.period_start == s and claim.period_end == en

def main(path=None):
    path = path or os.path.join(ROOT, "eval", "heldout.jsonl")
    cases = [json.loads(l) for l in open(path, encoding="utf-8") if l.strip()]
    fields = ["value", "unit", "qualifier", "period", "decision"]
    tp = {f: 0 for f in fields}; fp = {f: 0 for f in fields}; fn = {f: 0 for f in fields}
    errors, confusion = [], {}
    for case in cases:
        exp = case["expected"]
        claims = extract_from_lines([case["input_text_arabic"]],
                                    "https://example.org/heldout")
        # best-matching claim by value closeness
        claim = min(claims, key=lambda c: abs(c.value - exp["value"]), default=None)
        got = {}
        if claim is None:
            for f in fields: fn[f] += 1
            errors.append({"id": case["id"], "error": "no_claim_extracted", "expected": exp})
            continue
        got = {"value": claim.value, "unit": claim.unit, "qualifier": claim.qualifier,
               "period": f"{claim.period_start}/{claim.period_end}", "decision": claim.status}
        checks = {
            "value": abs(claim.value - exp["value"]) < 0.01,
            "unit": claim.unit == UNIT_CANON.get(exp["unit"], unit_of(exp["unit"])),
            "qualifier": claim.qualifier == exp["qualifier"],
            "period": period_match(exp["period"], claim),
            "decision": claim.status == exp["decision"],
        }
        for f, ok in checks.items():
            if ok: tp[f] += 1
            else: fp[f] += 1; fn[f] += 1
        confusion[f"{exp['decision']}->{claim.status}"] = confusion.get(f"{exp['decision']}->{claim.status}", 0) + 1
        if not all(checks.values()):
            errors.append({"id": case["id"], "input": case["input_text_arabic"],
                           "expected": exp, "got": got,
                           "failed_fields": [f for f, ok in checks.items() if not ok]})
    report = {"cases": len(cases), "authored_by": "judge (independent of builder)",
              "fields": {f: {"precision": round(tp[f] / (tp[f] + fp[f]), 3) if tp[f] + fp[f] else None,
                             "recall": round(tp[f] / (tp[f] + fn[f]), 3) if tp[f] + fn[f] else None,
                             "correct": tp[f]} for f in fields},
              "decision_confusion": confusion, "errors": errors}
    open(os.path.join(ROOT, "docs", "heldout-results.json"), "w").write(
        json.dumps(report, ensure_ascii=False, indent=1))
    print(json.dumps({k: report[k] for k in ("cases", "fields", "decision_confusion")},
                     ensure_ascii=False, indent=1))
    print(f"errors published: {len(errors)}")
    return report

if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else None)
