"""SQLite ledger: claims, collection cycles, gaps, human review decisions.
Idempotent by fingerprint; a failed source writes a gap row, never a zero."""
import json, sqlite3
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS claims(
  id TEXT PRIMARY KEY, label TEXT, value REAL, unit TEXT, qualifier TEXT,
  period_start TEXT, period_end TEXT, publisher TEXT, source_url TEXT,
  definition TEXT, confidence TEXT, published_date TEXT, scope TEXT,
  source_kind TEXT, status TEXT, reasons TEXT, flags TEXT,
  raw_excerpt TEXT, field_provenance TEXT, first_seen TEXT, last_seen TEXT);
CREATE TABLE IF NOT EXISTS cycles(
  id INTEGER PRIMARY KEY AUTOINCREMENT, source TEXT, started_at TEXT,
  finished_at TEXT, ok INTEGER, rows_seen INTEGER, rows_new INTEGER,
  error TEXT, detail TEXT);
CREATE TABLE IF NOT EXISTS gaps(
  id INTEGER PRIMARY KEY AUTOINCREMENT, source TEXT, detected_at TEXT,
  reason TEXT, detail TEXT);
CREATE TABLE IF NOT EXISTS reviews(
  id INTEGER PRIMARY KEY AUTOINCREMENT, claim_id TEXT, decision TEXT,
  reviewer TEXT, rationale TEXT, decided_at TEXT);
"""

def _now(): return datetime.now(timezone.utc).isoformat(timespec="seconds")

class Ledger:
    def __init__(self, path):
        self.path = Path(path); self.path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.path); self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    def upsert(self, claim) -> bool:
        """True if newly inserted; re-seeing the same fingerprint only touches last_seen."""
        now = _now()
        cur = self.db.execute("SELECT id FROM claims WHERE id=?", (claim.fingerprint,))
        if cur.fetchone():
            self.db.execute("UPDATE claims SET last_seen=? WHERE id=?", (now, claim.fingerprint))
            self.db.commit(); return False
        d = claim.to_dict()
        self.db.execute(
            "INSERT INTO claims VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (d["id"], d["label"], d["value"], d["unit"], d["qualifier"], d["period_start"],
             d["period_end"], d["publisher"], d["source_url"], d["definition"], d["confidence"],
             d["published_date"], d["scope"], d["source_kind"], d["status"],
             json.dumps(d["reasons"], ensure_ascii=False), json.dumps(d["flags"], ensure_ascii=False),
             d["raw_excerpt"], json.dumps(d["field_provenance"], ensure_ascii=False), now, now))
        self.db.commit(); return True

    def log_cycle(self, source, started, ok, rows_seen=0, rows_new=0, error="", detail=""):
        self.db.execute("INSERT INTO cycles(source,started_at,finished_at,ok,rows_seen,rows_new,error,detail)"
                        " VALUES (?,?,?,?,?,?,?,?)",
                        (source, started, _now(), int(ok), rows_seen, rows_new, error, detail))
        if not ok:
            self.db.execute("INSERT INTO gaps(source,detected_at,reason,detail) VALUES (?,?,?,?)",
                            (source, _now(), error or "collection_failed",
                             detail or "source unreachable; recorded as gap, never as zero"))
        self.db.commit()

    def record_review(self, claim_id, decision, reviewer, rationale):
        if decision not in ("accept", "reject", "accept_with_warning"):
            raise ValueError("decision must be accept|reject|accept_with_warning")
        if not reviewer.strip() or not rationale.strip():
            raise ValueError("reviewer and rationale are mandatory; no silent approval")
        if not self.db.execute("SELECT 1 FROM claims WHERE id=?", (claim_id,)).fetchone():
            raise ValueError(f"unknown claim {claim_id}")
        self.db.execute("INSERT INTO reviews(claim_id,decision,reviewer,rationale,decided_at)"
                        " VALUES (?,?,?,?,?)", (claim_id, decision, reviewer, rationale, _now()))
        new_status = {"accept": "usable", "accept_with_warning": "usable", "reject": "rejected"}[decision]
        self.db.execute("UPDATE claims SET status=? WHERE id=?", (new_status, claim_id))
        self.db.commit()

    def counts(self):
        q = lambda s: self.db.execute(s).fetchone()[0]
        return {"claims": q("SELECT COUNT(*) FROM claims"),
                "usable": q("SELECT COUNT(*) FROM claims WHERE status='usable'"),
                "review": q("SELECT COUNT(*) FROM claims WHERE status='review'"),
                "rejected": q("SELECT COUNT(*) FROM claims WHERE status='rejected'"),
                "cycles": q("SELECT COUNT(*) FROM cycles"),
                "cycles_ok": q("SELECT COUNT(*) FROM cycles WHERE ok=1"),
                "gaps": q("SELECT COUNT(*) FROM gaps"),
                "reviews": q("SELECT COUNT(*) FROM reviews")}

    def summary(self, previous=None):
        """Derived collection summary safe to commit: counts, gap records and
        cycle metadata only — never claim rows, never the ledger.db binary.
        Merges a previous summary so history survives ephemeral CI ledgers;
        cycles/gaps dedupe on (source, started/detected_at)."""
        cycles, gaps = {}, {}
        for c in (previous or {}).get("cycles", []):
            cycles[(c["source"], c["started_at"])] = c
        for g in (previous or {}).get("gaps", []):
            gaps[(g["source"], g["detected_at"], g["reason"])] = g
        for r in self.rows("cycles"):
            cycles[(r["source"], r["started_at"])] = {
                "source": r["source"], "started_at": r["started_at"],
                "ok": bool(r["ok"]), "rows_seen": r["rows_seen"],
                "rows_new": r["rows_new"], "error": r["error"]}
        for r in self.rows("gaps"):
            gaps[(r["source"], r["detected_at"], r["reason"])] = {
                "source": r["source"], "detected_at": r["detected_at"],
                "reason": r["reason"]}
        cl = sorted(cycles.values(), key=lambda c: c["started_at"])
        gl = sorted(gaps.values(), key=lambda g: g["detected_at"])
        return {"schema": "bayyina-collection-summary/1",
                "generated_at": _now(),
                "note": "derived counts/gaps only; ledger.db is never committed",
                "counts": {"cycles": len(cl),
                           "cycles_ok": sum(1 for c in cl if c["ok"]),
                           "cycles_failed": sum(1 for c in cl if not c["ok"]),
                           "gaps": len(gl),
                           "rows_seen": sum(c["rows_seen"] for c in cl),
                           "rows_new": sum(c["rows_new"] for c in cl)},
                "cycles": cl, "gaps": gl}

    def write_summary(self, path):
        path = Path(path); previous = None
        if path.exists():
            try: previous = json.loads(path.read_text(encoding="utf-8"))
            except (ValueError, OSError): previous = None
        out = self.summary(previous)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n",
                        encoding="utf-8")
        return out

    def rows(self, table):
        return [dict(r) for r in self.db.execute(f"SELECT * FROM {table} ORDER BY 1")]
