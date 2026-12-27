"""Claim schema: a number without period, publisher, link, definition and
field-level provenance is not a claim. Qualifier keeps 'أكثر من' a lower
bound forever — it is never silently promoted to an exact value."""
import hashlib, json
from dataclasses import dataclass, field, asdict
from datetime import date

CONFIDENCE = {"documented", "derived", "unaudited", "low"}
STATUS = {"usable", "review", "rejected"}
QUALIFIERS = {"exact", "at_least", "at_most", "approx"}
PERCENT_UNITS = {"percent", "pct", "%", "٪", "percentage"}

@dataclass
class Claim:
    label: str
    value: float
    unit: str
    period_start: str
    period_end: str
    publisher: str
    source_url: str
    definition: str
    confidence: str = "documented"
    published_date: str = ""
    scope: str = ""
    source_kind: str = "csv"
    raw_excerpt: str = ""
    qualifier: str = "exact"          # exact | at_least | at_most | approx
    flags: list = field(default_factory=list)
    status: str = "review"
    reasons: list = field(default_factory=list)
    # field name -> {"locator": "p.3 line 12" / "image y=412" / "json $.a[2]",
    #                "excerpt": verbatim text the field was read from}
    field_provenance: dict = field(default_factory=dict)

    @property
    def approx(self):  # backwards-compatible view; qualifier is the truth
        return self.qualifier != "exact"

    @property
    def fingerprint(self) -> str:
        key = json.dumps([self.label, self.value, self.unit, self.period_start,
                          self.period_end, self.publisher, self.source_url, self.qualifier],
                         ensure_ascii=False, sort_keys=True)
        return hashlib.sha256(key.encode()).hexdigest()[:16]

    def validate(self) -> list:
        errs = []
        if not self.label.strip(): errs.append("missing_label")
        if self.value is None: errs.append("missing_value")
        if not self.unit.strip(): errs.append("missing_unit")
        if self.qualifier not in QUALIFIERS: errs.append("bad_qualifier")
        if not (self.period_start and self.period_end): errs.append("missing_period")
        elif self.period_end < self.period_start: errs.append("period_inverted")
        try:
            date.fromisoformat(self.period_start); date.fromisoformat(self.period_end)
        except Exception: errs.append("invalid_date")
        if self.value is not None and self.value < 0 and self.unit not in PERCENT_UNITS:
            errs.append("negative_count")
        if not self.publisher.strip(): errs.append("missing_publisher")
        if not self.source_url.startswith(("http://", "https://")): errs.append("missing_source_url")
        if not self.definition.strip(): errs.append("missing_definition")
        if self.confidence not in CONFIDENCE: errs.append("bad_confidence")
        return errs

    def soft_flags(self) -> list:
        """Review-level defects: record is real but cannot enter a brief yet."""
        out = []
        if self.unit.lower() in PERCENT_UNITS and "denominator" not in self.definition.lower() \
           and "مقام" not in self.definition and "من أصل" not in self.definition:
            out.append("percent_without_denominator")
        if "غير مذكور" in self.publisher:
            out.append("publisher_not_in_text")
        return out

    def to_dict(self):
        d = asdict(self); d["id"] = self.fingerprint; return d
