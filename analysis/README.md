# Analysis scripts

Set `DATA_ROOT` to the raw CSV directory from `plant-sensor-data`:

```bash
export DATA_ROOT=../../plant-sensor-data/byrne417/impulse-staircase-2026q4/raw
```

Outputs from `00_hygiene.py` land in sibling
`plant-sensor-data/byrne417/impulse-staircase-2026q4/derived/`
(`impulse_index.csv`, `calendar_splits.json`, `QC.md`) — not in this repo.

| Script | Workstream |
|--------|------------|
| `00_hygiene.py` | Deduplicate, filter firmware, build impulse index |
| `export_hygiene_to_thesis.py` | PDF + provenance `.tex` → sibling `plant-sensor-byrne-thesis` |
| `01_protocol_assessment.py` | A — protocol performance |
| `02_shape_score.py` | H — template distance over time |
| `03_metric_bakeoff.py` | B — extractors + blind scoring hooks |
| `04_thermal_fit.py` | C — lumped thermal model |
| `05_prbs_simulate.py` | D — PRBS on recorded drift |
| `06_protocol_thinning.py` | E — subsample / shorten windows |
| `07_humidity_channel.py` | F — ΔRH integrity features |
| `08_synthetic_faults.py` | G — injected gain/delay/flat faults |

Stubs below print their intended I/O; implement in thesis order (see `protocols/PLAN.md`).
