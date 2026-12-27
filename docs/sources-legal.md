# Live sources — legality notes (verified 2026-12-27)

## World Bank Indicators API v2
- Endpoint: `https://api.worldbank.org/v2/country/SYR/indicator/{code}?format=json`
- No key, no account. Licence: CC BY 4.0 by default (third-party series
  excepted); attribution carried in every claim's publisher field:
  "The World Bank: World Development Indicators (CC BY 4.0)".
- `value: null` (e.g. Syria GDP 2023–2025) is recorded as a declared gap.

## IMF PortWatch (ArcGIS REST)
- Endpoint: `Daily_Ports_Data/FeatureServer/0/query` on services9.arcgis.com,
  official documented API, no key. Small scheduled pull: 3 Syrian ports,
  14 days, explicit `outFields`.
- Not CC. Recommended attribution carried in every claim:
  "Sources: Kpler; UN Global Platform; IMF PortWatch (portwatch.imf.org)".
  Commercial redistribution requires IMF written permission
  (copyright@imf.org) — this project does derivatives/summaries only,
  no raw bulk redistribution, no commercial use.
- AIS-visible only: a ship with AIS off does not appear; absence of
  signal is never read as zero ships.

## Rejected sources (documented, not used)
- UNCTADstat OData: current Facts endpoint requires account + keys.
- Binance P2P advertised offers: no documented public endpoint; terms
  prohibit crawlers/scripts except as expressly permitted. Seed USDT rows
  bundled in-repo are historical observed snapshots, labelled low
  confidence, not live-collected by this product.

## Raw documents
- SCPR bulletin PDF: CC BY-NC-ND 4.0 as printed inside; extraction here is
  internal research with attribution and link; no modified table is
  redistributed. Raw file is gitignored (`data/raw/`), SHA-256 recorded
  in `docs/extraction-evidence.json`.
- WFP bulletin: download returned HTTP 403 in this environment; recorded
  as a gap. No licence is claimed for it.

## Bundled seed data (`data/seed/`) — per-file basis

Seed rows are published facts / derived aggregates with attribution in
every claim; no seed file is relicensed under MIT or CC by this repo
(see the data clause in `LICENSE`). Where a publisher's licence is not
documented, only the numeric fact, period, publisher and source link are
carried — no verbatim text or bulk tables.

| File | Publisher / carrier | Basis |
|---|---|---|
| `published_rows.json` | Named per row (e.g. Petra/Jordan clearing syndicate, GABC via SANA carriers, WFP bulletins via ReliefWeb, GACA) | Numeric facts with per-row publisher + link; carrier distinguished from originator in the publisher field |
| `crossings_snapshots.csv` | GABC figures as published, via the carrier named in each `source_url` | Numeric facts; quality labels kept (`unverified_do_not_use` rows stay in review) |
| `food_basket_series.csv` | WFP MEB bulletins; JMMI SMEB (Oct 2026) | Numeric facts; WFP MEB household-5 and JMMI SMEB household-6 are separate baskets, flagged not comparable, never merged |
| `ports_summary.json` | IMF PortWatch derived yearly aggregate | Derivatives only with Kpler/UNGP/IMF attribution, no raw redistribution, no commercial use; Banias 2019–2023 = null/gap (no AIS signal, not zero); 2026 is partial through 2026-12-18 |
| `usdt_series.csv` | Binance P2P advertised offers, observed snapshots 2026-12-25..27 | Historical observed advertised prices (facts), low confidence, not executed trades, **not live-collected by this product**; Binance terms prohibit crawlers/scripts, so no live collection and no redistribution licence is claimed; the claim link is the P2P market page, explicitly not a permalink to the snapshot |
