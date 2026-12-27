"""Bundled published seed data -> claims. Everything lives inside the repo;
zero dependence on ~/workspace/projects (the Daleel clone-killer)."""
import csv, json
from pathlib import Path
from .models import Claim
from .normalize import parse_period, parse_number
from .compiler import audit_claim

def _prov(locator, excerpt=""):
    return {f: {"locator": locator, "excerpt": excerpt} for f in
            ("value", "unit", "period", "publisher", "source_url")}

def from_published_rows(path):
    rows = json.loads(Path(path).read_text(encoding="utf-8")); out = []
    for i, r in enumerate(rows):
        s, e = parse_period(r["period"])
        value, qual = parse_number(str(r["value"]))
        c = Claim(label=r["label"], value=value, unit=r["unit"],
                  period_start=s or "", period_end=e or "", publisher=r["publisher"],
                  source_url=r["source_url"], definition=r["definition"],
                  confidence=r.get("confidence", "documented"),
                  published_date=r.get("publication_date", ""), source_kind="seed_json",
                  qualifier=r.get("qualifier", qual),
                  field_provenance=_prov(f"published_rows.json $[{i}]", r["label"]))
        out.append(audit_claim(c))
    return out

def from_crossings_csv(path):
    out = []
    with open(path, newline="", encoding="utf-8") as f:
        for i, r in enumerate(csv.DictReader(f), start=2):
            try: v = float(str(r["value"]).replace(",", ""))
            except (TypeError, ValueError): continue
            if not str(r.get("source_url", "")).startswith("http"): continue
            flags = ["suspected_carryover"] if "carry" in (r.get("notes") or "") else []
            c = Claim(label=r["indicator"], value=v, unit=r["unit"],
                      period_start=r["period_start"], period_end=r["period_end"],
                      publisher="الهيئة العامة للمنافذ والمعابر (كما نُشر)",
                      source_url=r["source_url"], definition=r["definition_as_published"],
                      confidence="documented" if r["quality"] == "exact" else "unaudited",
                      published_date=r.get("published", ""), scope=r["scope"],
                      source_kind="seed_csv", flags=flags, raw_excerpt=r.get("notes", ""),
                      field_provenance=_prov(f"crossings_snapshots.csv row {i}", r["period_label"]))
            out.append(audit_claim(c))
    return out

def from_food_csv(path):
    out = []
    metrics = [("food_basket_cost", "food_component_syp_new", "SYP_new"),
               ("full_basket_cost", "full_basket_syp_new", "SYP_new"),
               ("unskilled_daily_wage", "daily_wage_unskilled_syp_new", "SYP_new/day"),
               ("food_workdays", "food_days_of_work", "workdays")]
    with open(path, newline="", encoding="utf-8") as f:
        for i, r in enumerate(csv.DictReader(f), start=2):
            s, e = parse_period(r["period"])
            for label, key, unit in metrics:
                if not r.get(key): continue
                flags = []
                if "carryover" in r["quality"]: flags.append("suspected_carryover")
                if "excluded" in r["quality"]: flags.append("excluded_series_break")
                if "separate_basket" in r["quality"]:
                    flags.append("separate_basket_not_comparable")
                # denominator is defined only where a ratio exists (workdays);
                # basket/wage levels have no denominator. JMMI SMEB (household 6)
                # is a different basket from WFP MEB (household 5): never merged.
                if label == "food_workdays":
                    definition = (f"food component / unskilled daily wage; denominator: "
                                  f"{r['daily_wage_unskilled_syp_new']} SYP_new/day, same "
                                  f"bulletin and period; {r['basket']} basket, "
                                  f"household {r['household_size']}")
                elif label == "unskilled_daily_wage":
                    definition = (f"unskilled daily wage as published by {r['source']}; "
                                  f"a level, no denominator")
                else:
                    definition = (f"{r['basket']} basket monthly cost, household "
                                  f"{r['household_size']}, as published by {r['source']}; "
                                  f"a level, no denominator"
                                  + ("; separate basket/household from WFP MEB household 5, "
                                     "not comparable" if "separate_basket" in r["quality"] else ""))
                c = Claim(label=label, value=float(r[key]), unit=unit,
                          period_start=s, period_end=e, publisher=r["source"],
                          source_url=r["source_url"], definition=definition,
                          confidence="low" if flags else "documented",
                          published_date=r["period"], scope=f"Syria family of {r['household_size']}",
                          source_kind="seed_csv", flags=flags,
                          field_provenance=_prov(f"food_basket_series.csv row {i} col {key}", r["period"]))
                out.append(audit_claim(c))
    return out

def from_ports_json(path):
    d = json.loads(Path(path).read_text(encoding="utf-8")); out = []
    for port, years in d.get("yearly_portcalls", {}).items():
        for year, v in years.items():
            if v is None:
                continue  # no AIS signal = declared gap in ports_summary.json
                          # "gaps", never a zero claim (Banias 2019-2023)
            s, e = parse_period(year)
            partial = (d.get("partial_years") or {}).get(year)
            flags, extra = [], ""
            if partial:
                e = partial["period_end"]; flags.append("partial_period")
                extra = (f"; {year} is a partial year {partial['period_start']}.."
                         f"{partial['period_end']} (through date_max), not a full "
                         f"calendar year; do not growth-compare with full years")
            c = Claim(label="ais_visible_portcalls", value=float(v), unit="portcalls",
                      period_start=s, period_end=e, scope=port,
                      publisher="IMF PortWatch (derived aggregate)", source_url=d["source_url"],
                      definition="AIS-visible port calls; not official totals, not cargo; "
                                 "absence of signal is not absence of ships" + extra,
                      confidence="unaudited", published_date=str(d["fetched_at"])[:10],
                      source_kind="seed_json", flags=flags,
                      field_provenance=_prov(f"ports_summary.json $.yearly_portcalls.{port}.{year}"))
            out.append(audit_claim(c))
    return out

def from_usdt_csv(path):
    out = []
    with open(path, newline="", encoding="utf-8") as f:
        for i, r in enumerate(csv.DictReader(f), start=2):
            if r.get("error"): continue
            day = r["timestamp_utc"][:10]
            for side in ("buy", "sell"):
                c = Claim(label=f"usdt_p2p_{side}_premium", value=float(r[f"user_{side}_premium_pct"]),
                          unit="percent", period_start=day, period_end=day,
                          publisher="Binance P2P (observed advertised offers, bundled snapshot)",
                          source_url="https://p2p.binance.com/en/trade/all-payments/USDT?fiat=SYP",
                          definition=f"median best 10 of {r[f'user_{side}_n_filtered']} filtered advertised offers; "
                                     f"denominator: official mid {r['official_mid_syp']} bulletin {r['official_bulletin_date']}; "
                                     "advertised, not executed trades; link is the Binance P2P "
                                     "market page, not a permalink to this historical snapshot "
                                     f"({r['timestamp_utc']}); values are a bundled observed "
                                     "snapshot, not live-collected by this product and no "
                                     "redistribution licence is claimed (see docs/sources-legal.md)",
                          confidence="low", published_date=day, scope="Syria P2P",
                          source_kind="seed_csv",
                          field_provenance=_prov(f"usdt_series.csv row {i} col user_{side}_premium_pct"))
                out.append(audit_claim(c))
    return out

LOADERS = [("published_rows.json", from_published_rows),
           ("crossings_snapshots.csv", from_crossings_csv),
           ("food_basket_series.csv", from_food_csv),
           ("ports_summary.json", from_ports_json),
           ("usdt_series.csv", from_usdt_csv)]

def load_seed(seed_dir):
    claims = []
    for name, fn in LOADERS:
        p = Path(seed_dir) / name
        if p.exists(): claims.extend(fn(p))
    # Dedup: exact fingerprint, plus known same-figure aliases published via
    # two carriers (e.g. Nasib 50,272 in published_rows.json AND
    # crossings_snapshots.csv; WFP basket levels in published_rows.json AND
    # food_basket_series.csv). Merged record keeps strictest flags/confidence
    # and records the duplicate carrier in provenance; counted once.
    seen = {}
    for c in claims:
        key = _semantic_key(c)
        if key in seen:
            keep = seen[key]
            keep.flags = sorted(set(keep.flags) | set(c.flags))
            if c.confidence in ("low", "unaudited"): keep.confidence = c.confidence
            keep.field_provenance.setdefault("also_published_as", []).append(
                {"label": c.label, "publisher": c.publisher, "source_url": c.source_url})
            keep.definition += (f"; duplicate record of the same figure via "
                                f"{c.publisher} merged and counted once")
            audit_claim(keep)
        else: seen[key] = c
    return list(seen.values())

_ALIASES = [("nasib_trucks", ("trucks_total_nasib", "شاحنات نصيب")),
            ("full_basket_cost", ("full_basket_cost", "سلة الحد الأدنى للإنفاق")),
            ("food_component_cost", ("food_basket_cost", "المكون الغذائي")),
            ("unskilled_daily_wage", ("unskilled_daily_wage", "الأجر اليومي"))]

def _semantic_key(c):
    for concept, needles in _ALIASES:
        if any(n in c.label for n in needles):
            return (concept, c.value, c.period_start, c.period_end)
    return c.fingerprint
