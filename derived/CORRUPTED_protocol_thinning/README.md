# CORRUPTED — protocol thinning (NOT campaign data)

**Do not treat anything in this folder as real Byrne 417 measurements.**

- Dense archive CSVs stay untouched in `plant-sensor-data`.
- Files here simulate cheaper field sample budgets and re-score
  the same synthetic faults used for alarm sizing.
- Filenames are intentionally loud.

Regenerate with:

```bash
export DATA_ROOT=../plant-sensor-data/byrne417/impulse-staircase-2026q4/raw
python3 analysis/06_protocol_thinning.py
```

