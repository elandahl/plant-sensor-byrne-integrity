# CORRUPTED — synthetic fault overlays (NOT campaign data)

**Do not treat anything in this folder as real Byrne 417 measurements.**

- Original raw CSVs and derived science tables live only in
  `plant-sensor-data` and are **never modified** by the synthetic-fault scripts.
- Files here are software-altered overlays used to estimate detection power and
  false-alarm rates for integrity alarm rules.
- Filenames and this folder name are intentionally loud so they cannot be
  mistaken for the archive.

Regenerate with:

```bash
export DATA_ROOT=../plant-sensor-data/byrne417/impulse-staircase-2026q4/raw
python3 analysis/08_synthetic_faults.py
```

Large trial CSVs may be gitignored; the JSON/MD decision summaries are the
durable research artifacts.
