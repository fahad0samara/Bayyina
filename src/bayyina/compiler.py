"""Daleel's brain inside Bayyina's body: claims are compiled, not written.
A type checker verifies period/unit/scope/definition/confidence/qualifier
compatibility before any number is emitted; invalid claims produce
compiler-style diagnostics (E_*) instead of prose. Anomaly passes flag
carry-forward, contradictions, visibility gaps and stale snapshots."""
from dataclasses import dataclass, field, asdict
from datetime import date, datetime, timezone
from .normalize import period_days

@dataclass
class Diagnostic:
    code: str; severity: str; message: str; evidence: list = field(default_factory=list)

def _d(s): return date.fromisoformat(s[:10])
def _days(c): return period_days(c.period_start, c.period_end)
def _overlaps(a, b): return _d(a.period_start) <= _d(b.period_end) and _d(b.period_start) <= _d(a.period_end)

def audit_claim(c):
    """Assign status. unaudited/low, flagged and non-exact claims go to human
    review, never straight into a brief."""
    for f in c.soft_flags():
        if f not in c.flags: c.flags.append(f)
    errs = c.validate()
    if errs: c.status, c.reasons = "rejected", errs
    elif c.confidence in ("unaudited", "low"):
        c.status, c.reasons = "review", [f"confidence_{c.confidence}"]
    elif c.flags: c.status, c.reasons = "review", list(c.flags)
    elif c.qualifier != "exact": c.status, c.reasons = "review", [f"qualifier_{c.qualifier}"]
    else: c.status, c.reasons = "usable", []
    return c

def compile_claim(claims, claim: dict) -> dict:
    """claim: {op: quote|sum|growth|ratio|compare, ids:[...], headline:bool, text:str}"""
    by = {c.fingerprint: c for c in claims}
    diags, sel = [], []
    for i in claim.get("ids", []):
        if i not in by:
            diags.append(Diagnostic("E_UNKNOWN_EVIDENCE", "error",
                f"evidence id {i} does not exist; citation would be fabricated", [i]))
        else: sel.append(by[i])
    op = claim.get("op", "quote")
    if not sel: return _verdict(claim, diags, None, sel)
    for c in sel:
        if c.status == "rejected":
            diags.append(Diagnostic("E_REJECTED_EVIDENCE", "error",
                f"{c.label} failed validation: {', '.join(c.reasons)}", [c.fingerprint]))
        if c.confidence in ("low", "unaudited") and claim.get("headline"):
            diags.append(Diagnostic("E_LOW_CONFIDENCE_HEADLINE", "error",
                f"{c.label} {c.period_start} is {c.confidence} and cannot carry a headline", [c.fingerprint]))
        if c.qualifier != "exact" and op in ("sum", "growth", "ratio"):
            diags.append(Diagnostic("E_QUALIFIER_ARITHMETIC", "error",
                f"{c.label} is '{c.qualifier}', not exact; arithmetic on a bound is invalid", [c.fingerprint]))
        for f in c.flags:
            if f == "suspected_carryover":
                diags.append(Diagnostic("W_CARRYOVER_SUSPECT", "warning",
                    f"{c.label} identical to previous period; suspected carry-forward", [c.fingerprint]))
            elif f == "excluded_series_break":
                diags.append(Diagnostic("E_EXCLUDED_SERIES_BREAK", "error",
                    f"{c.label} excluded: unexplained series break", [c.fingerprint]))
    if len(sel) > 1:
        if len({c.unit for c in sel}) > 1:
            diags.append(Diagnostic("E_UNIT_MISMATCH", "error",
                f"units differ: {sorted({c.unit for c in sel})}", [c.fingerprint for c in sel]))
        if len({c.label for c in sel}) > 1 and op in ("sum", "growth"):
            diags.append(Diagnostic("E_METRIC_MISMATCH", "error",
                f"metrics differ: {sorted({c.label for c in sel})}", [c.fingerprint for c in sel]))
        if len({c.scope for c in sel}) > 1 and op == "growth":
            diags.append(Diagnostic("E_SCOPE_MISMATCH", "error",
                f"scopes differ: {sorted({c.scope for c in sel})}", [c.fingerprint for c in sel]))
        if len({c.definition for c in sel}) > 1 and op in ("sum", "growth") and len({c.label for c in sel}) == 1:
            diags.append(Diagnostic("E_DEFINITION_BREAK", "error",
                "same metric name, different definition; silent series break", [c.fingerprint for c in sel]))
    value = None
    if op == "sum" and len(sel) > 1:
        for i in range(len(sel)):
            for j in range(i + 1, len(sel)):
                if _overlaps(sel[i], sel[j]) and sel[i].label == sel[j].label and sel[i].scope == sel[j].scope:
                    diags.append(Diagnostic("E_PERIOD_OVERLAP_DOUBLE_COUNT", "error",
                        f"{sel[i].period_start}..{sel[i].period_end} overlaps "
                        f"{sel[j].period_start}..{sel[j].period_end}; summing double-counts",
                        [sel[i].fingerprint, sel[j].fingerprint]))
        if len({_days(c) for c in sel}) > 1 and len({c.scope for c in sel}) == 1:
            diags.append(Diagnostic("W_NONUNIFORM_PERIODS", "warning",
                "period lengths differ; total is not a rate and must carry every period",
                [c.fingerprint for c in sel]))
        value = sum(c.value for c in sel)
    elif op == "growth" and len(sel) == 2:
        a, b = sorted(sel, key=lambda c: c.period_start)
        if _days(a) != _days(b):
            diags.append(Diagnostic("E_PERIOD_LENGTH_MISMATCH", "error",
                f"growth across {_days(a)}d vs {_days(b)}d is meaningless without period matching",
                [a.fingerprint, b.fingerprint]))
        if a.value == 0:
            diags.append(Diagnostic("E_ZERO_DENOMINATOR", "error",
                "base value is zero (or invisible); growth rate undefined", [a.fingerprint]))
        else: value = round((b.value - a.value) / a.value * 100, 2)
    elif op == "ratio" and len(sel) == 2:
        if sel[1].value == 0:
            diags.append(Diagnostic("E_ZERO_DENOMINATOR", "error", "denominator is zero", [sel[1].fingerprint]))
        else: value = round(sel[0].value / sel[1].value, 4)
    elif op == "quote" and len(sel) == 1:
        value = sel[0].value
    elif op == "compare" and len(sel) == 2:
        value = sel[0].value - sel[1].value
    return _verdict(claim, diags, value, sel)

def _verdict(claim, diags, value, sel):
    errors = [d for d in diags if d.severity == "error"]
    verdict = "reject" if errors else ("needs_review" if diags else "accept")
    return {"claim": claim.get("text", ""), "op": claim.get("op"), "verdict": verdict,
            "value": None if errors else value,
            "diagnostics": [asdict(d) for d in diags],
            "citations": [f"[{c.fingerprint}] {c.publisher}, {c.period_start}..{c.period_end}, {c.source_url}" for c in sel],
            "evidence_ids": [c.fingerprint for c in sel]}

# ---------------- anomaly passes ----------------
def anomaly_scan(claims, today=None) -> list:
    today = today or datetime.now(timezone.utc).date()
    out = []
    groups = {}
    for c in claims: groups.setdefault((c.label, c.scope, c.unit), []).append(c)
    for key, cs in groups.items():
        cs = sorted(cs, key=lambda c: c.period_start)
        for a, b in zip(cs, cs[1:]):
            if a.value == b.value and a.value != 0 and a.period_start != b.period_start \
               and a.period_end < b.period_start:
                out.append({"kind": "carry_forward_suspect", "severity": "high",
                            "evidence": [a.fingerprint, b.fingerprint],
                            "detail": f"{key[0]} identical {a.value} in {a.period_start} and {b.period_start}"})
    seen = {}
    for c in claims:
        k = (c.label, c.unit, c.scope, c.period_start, c.period_end, c.definition)
        if k in seen and abs(seen[k].value - c.value) > 0.001 * max(1, abs(c.value)):
            out.append({"kind": "contradiction", "severity": "high",
                        "evidence": [seen[k].fingerprint, c.fingerprint],
                        "detail": f"{c.label} {c.period_start}: {seen[k].value} ({seen[k].publisher}) vs {c.value} ({c.publisher})"})
        else: seen[k] = c
    for c in claims:
        if c.unit == "percent" and c.value == 0 and "coverage" in c.label:
            out.append({"kind": "total_visibility_gap", "severity": "high", "evidence": [c.fingerprint],
                        "detail": f"{c.label} {c.period_start}: 0% coverage; absence of signal is not zero activity"})
        if c.source_kind == "live" and (today - _d(c.period_end)).days > 45:
            out.append({"kind": "stale_snapshot", "severity": "medium", "evidence": [c.fingerprint],
                        "detail": f"{c.label} last period ends {c.period_end}, {(today - _d(c.period_end)).days} days ago"})
    return out

def mirror(a, b):
    """Mirror check (Nasib vs Jaber): ratio only with equal periods/units.
    A gap is a research question, not proof of error or smuggling."""
    if a.unit != b.unit: return {"allowed": False, "reason": "different_units"}
    da, db = _days(a), _days(b)
    if da != db:
        return {"allowed": False, "reason": "periods_not_equal_length",
                "daily_a": round(a.value / da, 1), "daily_b": round(b.value / db, 1),
                "note": "daily rates for orientation only; definitions may differ"}
    if min(a.value, b.value) <= 0: return {"allowed": False, "reason": "non_positive"}
    return {"allowed": True, "ratio": round(max(a.value, b.value) / min(a.value, b.value), 2),
            "note": "a gap is a research question, not proof of error or smuggling"}
