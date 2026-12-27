"""Deterministic agent stages with traces: Collector -> Extractor ->
Auditor (compiler diagnostics + anomaly passes) -> BriefWriter.
An LLM may propose upstream; guards dispose here."""
import time, uuid
from .seed import load_seed
from .compiler import audit_claim, anomaly_scan, compile_claim

class Pipeline:
    def __init__(self, ledger):
        self.ledger, self.spans = ledger, []

    def _timed(self, stage, fn, *a, **kw):
        t0 = time.time(); out = fn(*a, **kw)
        self.spans.append({"id": uuid.uuid4().hex[:8], "stage": stage,
                           "ms": round((time.time() - t0) * 1000, 2)})
        return out

    def run(self, seed_dir, extra_claims=()):
        t0 = time.time()
        claims = self._timed("Collector", load_seed, seed_dir) + list(extra_claims)
        anomalies = self._timed("Auditor.anomaly_scan", anomaly_scan, claims)
        flagged = {eid for a in anomalies if a["kind"] == "carry_forward_suspect" for eid in a["evidence"][1:]}
        for c in claims:
            if c.fingerprint in flagged and "suspected_carryover" not in c.flags:
                c.flags.append("suspected_carryover")
            audit_claim(c)
        new = sum(1 for c in claims if self.ledger.upsert(c))
        brief = self._timed("BriefWriter", make_brief, claims, anomalies)
        return {"claims": len(claims), "new": new, "anomalies": anomalies,
                "counts": self.ledger.counts(), "brief": brief,
                "trace_spans": self.spans, "elapsed_s": round(time.time() - t0, 3)}

def make_brief(claims, anomalies=()):
    usable = [c for c in claims if c.status == "usable"]
    review = [c for c in claims if c.status == "review"]
    rejected = [c for c in claims if c.status == "rejected"]
    lines = ["# موجز أدلة سوريا — أرقام قابلة للاستعمال فقط", "",
             f"قابل للاستعمال {len(usable)} | بانتظار مراجعة بشرية {len(review)} | مرفوض {len(rejected)}", ""]
    for c in sorted(usable, key=lambda x: (x.period_start, x.label)):
        lines.append(f"- **{c.label}**: {c.value:,.2f} {c.unit} ({c.period_start} إلى {c.period_end}) "
                     f"— {c.publisher}. يقيس: {c.definition} [المصدر]({c.source_url})")
    if anomalies:
        lines += ["", "## شذوذ مرصود (لا يدخل الموجز قبل قرار بشري)"]
        lines += [f"- {a['kind']}: {a['detail']}" for a in anomalies]
    lines += ["", "## ما لا نقوله",
              "- لا جمع عبر فترات غير متجانسة، لا نمو بلا فترتين متساويتين، لا نسبة بلا مقام، "
              "لا «أكثر من» كرقم دقيق، لا رقم غير مدقق أو منخفض الثقة في العنوان، "
              "غياب الإشارة ليس صفراً، والفشل في الجمع فجوة معلنة لا صفر."]
    return "\n".join(lines) + "\n"
