# Manual baseline — honest protocol + operator-agent simulation

## Status (2026-12-27)

**No human manual-baseline figure exists yet.** `docs/benchmark.json`
keeps `"seconds_per_claim": null` for the manual baseline. Nothing in
this file may be quoted as "a human takes X seconds per claim" or as a
speedup ratio versus the pipeline.

## Operator-agent simulation actually run (2026-12-27)

Labelled for what it is: an **AI operator-agent**, not a human.

- Task: transcribe the first 10 rows of `data/seed/published_rows.json`
  into the 8-field schema (`label, value, unit, period, publisher,
  source_url, publication_date, definition`), typed field-by-field
  in-session into `docs/manual-baseline-transcription.csv`.
- Wall time (stopwatch epochs around the transcription step):
  **6.37 s** for 10 claims / 80 fields.
- Accuracy vs source, checked programmatically afterwards:
  **75/80 fields exact; 5 mismatches**, all dropped Arabic commas in
  `publisher`/`definition` (CSV-delimiter avoidance). Every value,
  unit, period, URL and date was exact.
- **Validity limit:** 6.37 s is AI text-generation speed, not typing,
  reading or human transcription speed. It measures that the schema
  fields are transcribable and where punctuation gets lost — nothing
  about human effort. Do not divide pipeline time by it.

## Human protocol (ready to run, not yet run)

1. Operator: Fahad or any named human; record name and date.
2. Material: the same first 10 rows of `data/seed/published_rows.json`
   printed/displayed as published claims (not as JSON to copy-paste).
   No copy-paste, no autocomplete; type into a blank CSV with the
   8-column header above.
3. Stopwatch starts when the first claim is shown, stops when the
   10th row is complete. One sitting, no breaks; note interruptions.
4. Score afterwards against the source (exact-match per field, as in
   the simulation check); report mismatches by field, do not fix them
   before scoring.
5. Record in `docs/benchmark.json` under `manual_baseline`:
   `human_measurement: {operator, date, wall_seconds, claims: 10,
   fields_exact, mismatches}` and set `seconds_per_claim =
   wall_seconds / 10`, status `measured_by_human`. Only then may a
   comparison with `pipeline_seconds_per_claim` be stated, with the
   operator and date attached.
6. `eval/human_review.py` preserves a recorded `human_measurement`
   (and the operator-agent simulation) across benchmark regenerations;
   it never invents one.

## Pipeline side (for reference, already measured)

105 claims, median 0.007 s per full pipeline run
(`docs/benchmark.json`), $0 API cost per cycle. That is machine time
for compilation/validation of already-structured seed records — not
the same task as human transcription from published sources, which is
exactly why the human exercise above must be run before any
before/after claim is made.
