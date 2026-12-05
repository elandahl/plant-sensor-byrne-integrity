# Analysis scripts

Set `DATA_ROOT` to the raw CSV directory from `plant-sensor-data`:

```bash
export DATA_ROOT=../../plant-sensor-data/byrne417/impulse-staircase-2026q4/raw
```

Derived outputs land in sibling
`plant-sensor-data/byrne417/impulse-staircase-2026q4/derived/`
(not in this repo):

| Script | Writes |
|--------|--------|
| `00_hygiene.py` | `impulse_index.csv`, `calendar_splits.json`, `QC.md` |
| `01_protocol_assessment.py` | `protocol_assessment.md`, `protocol_assessment.json` |
| `02_shape_score.py` | `shape_templates.json`, `shape_scores.csv`, `shape_score.md` |
| `02b_prereg_detector.py` | `prereg_detector.json`, `prereg_detector.md` (rules frozen in `protocols/PREREGISTRATION.md`) |
| `10_fan_test_detector.py` | `fan_test_detector.json`, `fan_test_detector.md` (rules frozen in `protocols/PREREG_FAN_TEST.md`; run once on the post-4-Dec download) |
| `11_baseline_agreement.py` | integrity `derived/sensor_baseline_agreement/*` (Sensors 11 vs 12 pre-pulse baselines) |
| `export_baseline_agreement_to_thesis.py` | same-room PDFs + `.tex` + `sections/05-same-room.tex` → thesis |
| `export_sensor10_contrast_to_thesis.py` | Sensor 10 daily peak + baseline vs 11/12 → thesis |
| `07_humidity_channel.py` | `humidity_features.csv`, `humidity_channel.json`, `humidity_channel.md` |
| `03_simple_features.py` | `simple_features.csv`, `simple_features.json`, `simple_features.md` |
| `09_room_effects.py` | `room_effects.csv`, `room_effects.json`, `room_effects.md` |
| `08_synthetic_faults.py` | integrity `derived/CORRUPTED_synthetic_faults/*` (never writes data repo) |
| `06_protocol_thinning.py` | integrity `derived/CORRUPTED_protocol_thinning/*` (never writes data repo) |
| `export_humidity_to_thesis.py` | humidity PDFs + `.tex` + `sections/04-humidity.tex` → thesis |
| `export_simple_features_to_thesis.py` | feature PDFs + `.tex` + `sections/06-simple-features.tex` → thesis |
| `export_room_effects_to_thesis.py` | room PDFs + `.tex` + `sections/07-room-effects.tex` → thesis |
| `export_baseline_agreement_to_thesis.py` | same-room PDFs + `.tex` + `sections/05-same-room.tex` → thesis |
| `export_hygiene_to_thesis.py` | PDF + provenance `.tex` → sibling `plant-sensor-byrne-thesis` |
| `export_protocol_to_thesis.py` | protocol PDFs + `.tex` + `sections/02-protocol-assessment.tex` |
| `export_shape_to_thesis.py` | shape PDFs + `.tex` + `sections/03-shape-score.tex` |

```bash
export DATA_ROOT=../plant-sensor-data/byrne417/impulse-staircase-2026q4/raw
export THESIS_ROOT=../plant-sensor-byrne-thesis
python3 analysis/00_hygiene.py
python3 analysis/01_protocol_assessment.py
python3 analysis/02_shape_score.py
python3 analysis/export_shape_to_thesis.py
```

| Script | Workstream |
|--------|------------|
| `00_hygiene.py` | Deduplicate, filter firmware, build impulse index |
| `01_protocol_assessment.py` | A — protocol performance |
| `02_shape_score.py` | H — usual early shape + RMS mismatch over time |
| `02b_prereg_detector.py` | Pre-registered persistence detector for the blind disturbance |
| `10_fan_test_detector.py` | Pre-registered detector for the December airflow test (`protocols/PREREG_FAN_TEST.md`) |
| `export_hygiene_to_thesis.py` | Hygiene PDFs → `plant-sensor-byrne-thesis` |
| `export_protocol_to_thesis.py` | Protocol PDFs → `plant-sensor-byrne-thesis` |
| `export_shape_to_thesis.py` | Shape PDFs → `plant-sensor-byrne-thesis` |
| `export_humidity_to_thesis.py` | Humidity PDFs → `plant-sensor-byrne-thesis` |
| `03_simple_features.py` | B — which simple numbers firmware should report |
| `03_metric_bakeoff.py` | B — extractors + blind scoring hooks (stub) |
| `export_simple_features_to_thesis.py` | Simple-feature PDFs → `plant-sensor-byrne-thesis` |
| `09_room_effects.py` | Room covariates vs pulse; seasonal humidity stress test |
| `export_room_effects_to_thesis.py` | Room-effects PDFs → `plant-sensor-byrne-thesis` |
| `04_thermal_fit.py` | C — lumped thermal model |
| `05_prbs_simulate.py` | D — PRBS on recorded drift |
| `06_protocol_thinning.py` | E — CORRUPTED subsample / shorten window / pulse interval |
| `07_humidity_channel.py` | F — humidity drop vs fixed-water prediction; response speed |
| `08_synthetic_faults.py` | G — CORRUPTED gain/delay/flat/humidity faults; FAR vs detection |
| `export_synthetic_faults_to_thesis.py` | Synthetic-fault PDFs → `plant-sensor-byrne-thesis` |
| `export_protocol_thinning_to_thesis.py` | Optional thinning → thesis (not in chapter draft yet) |

Remaining stubs print their intended I/O; implement in thesis order (see `protocols/PLAN.md`).
