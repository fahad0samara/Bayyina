"""Live scheduled collection from two legal, keyless, documented APIs.
1) World Bank Indicators API v2 (CC BY 4.0, attribution in every claim).
2) IMF PortWatch ArcGIS REST (official API; small scheduled pull of 3 Syrian
   ports, derivatives only with Kpler/UNGP/IMF attribution, no raw bulk
   redistribution, no commercial use — see docs/sources-legal.md).
Failure of a source writes a gap row and exits non-zero for that source;
a missing value (World Bank null) is a declared gap, never a zero.
Idempotent: re-running a cycle inserts 0 new claims."""
import json, urllib.parse, urllib.request
from datetime import datetime, timezone
from .models import Claim
from .compiler import audit_claim

UA = {"User-Agent": "Bayyina/1.0 (open research; contact via GitHub fahad0samara)"}
WB_INDICATORS = [("SP.POP.TOTL", "population_total", "people"),
                 ("NY.GDP.MKTP.CD", "gdp_current_usd", "USD"),
                 ("NY.GDP.PCAP.CD", "gdp_per_capita_usd", "USD"),
                 ("FP.CPI.TOTL.ZG", "inflation_cpi_pct", "percent")]
PORTS = {"port26": "Latakia", "port2227": "Tartus", "port2228": "Banias"}
PW_BASE = ("https://services9.arcgis.com/weJ1QsnbMYJlCHdG/arcgis/rest/services/"
           "Daily_Ports_Data/FeatureServer/0/query")

def _get_json(url, timeout=30):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))

def fetch_worldbank(per_page=8, opener=_get_json):
    claims, gaps = [], []
    for code, label, unit in WB_INDICATORS:
        url = (f"https://api.worldbank.org/v2/country/SYR/indicator/{code}"
               f"?format=json&per_page={per_page}")
        meta, rows = opener(url)
        for i, r in enumerate(rows or []):
            if r.get("value") is None:
                gaps.append(f"{code} {r['date']}: null in WDI (declared gap, not zero)")
                continue
            y = r["date"]
            denom = "; denominator: previous-year CPI index (WDI definition)" if unit == "percent" else ""
            c = Claim(label=label, value=float(r["value"]), unit=unit,
                      period_start=f"{y}-01-01", period_end=f"{y}-12-31",
                      publisher="The World Bank: World Development Indicators (CC BY 4.0)",
                      source_url=url, definition=f"{r['indicator']['value']} — Syria, annual{denom}",
                      confidence="documented", published_date=meta.get("lastupdated", ""),
                      scope="Syria", source_kind="live",
                      field_provenance={f: {"locator": f"WB API $[1][{i}]", "excerpt": f"{code} {y}"}
                                        for f in ("value", "unit", "period", "publisher", "source_url")})
            claims.append(audit_claim(c))
    return claims, gaps

def fetch_portwatch(days=14, opener=_get_json):
    claims = []
    for portid, name in PORTS.items():
        q = urllib.parse.urlencode({
            "where": f"portid='{portid}'", "outFields": "date,portid,portcalls",
            "orderByFields": "date DESC", "resultRecordCount": days, "f": "json"})
        url = f"{PW_BASE}?{q}"
        data = opener(url)
        if "error" in data:
            raise RuntimeError(f"PortWatch error for {portid}: {data['error']}")
        for i, feat in enumerate(data.get("features", [])):
            a = feat["attributes"]; day = str(a["date"])[:10]
            c = Claim(label="ais_visible_portcalls_daily", value=float(a["portcalls"]),
                      unit="portcalls", period_start=day, period_end=day, scope=name,
                      publisher="Sources: Kpler; UN Global Platform; IMF PortWatch (portwatch.imf.org)",
                      source_url=url,
                      definition="AIS-visible port calls that day; not official totals, not cargo; "
                                 "absence of signal is not absence of ships",
                      confidence="unaudited", published_date=day, source_kind="live",
                      field_provenance={f: {"locator": f"PortWatch $.features[{i}].attributes",
                                            "excerpt": f"{portid} {day}"}
                                        for f in ("value", "unit", "period", "publisher", "source_url")})
            claims.append(audit_claim(c))
    return claims, []

SOURCES = {"worldbank": fetch_worldbank, "portwatch": fetch_portwatch}

def run_cycle(ledger, sources=("worldbank", "portwatch"), fetchers=None):
    """One documented cycle per source. Returns per-source results; a failed
    source is a gap row + ok=False, other sources still complete."""
    fetchers = fetchers or SOURCES
    results = {}
    for name in sources:
        started = datetime.now(timezone.utc).isoformat(timespec="seconds")
        try:
            claims, gaps = fetchers[name]()
            new = sum(1 for c in claims if ledger.upsert(c))
            ledger.log_cycle(name, started, True, rows_seen=len(claims), rows_new=new,
                             detail="; ".join(gaps[:6]))
            results[name] = {"ok": True, "rows_seen": len(claims), "rows_new": new,
                             "declared_gaps": gaps}
        except Exception as e:  # failure = gap, loudly, never zero
            ledger.log_cycle(name, started, False, error=type(e).__name__, detail=str(e)[:300])
            results[name] = {"ok": False, "error": f"{type(e).__name__}: {e}"}
    return results
