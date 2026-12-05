# plant-sensor-byrne-integrity

Analysis and **MS thesis** materials for the Byrne Hall 417 **heater / thermal integrity** campaign (staircase impulses on `Byrne417_10` / `_11` / `_12`, 2026 Q4).

| Sibling | Role |
|---------|------|
| [`elandahl/plant-sensor-server`](https://github.com/elandahl/plant-sensor-server) | Ops: Pico firmware, Flask host, OTA, lab firmware variants |
| [`elandahl/plant-sensor-data`](https://github.com/elandahl/plant-sensor-data) | Immutable raw CSV archive + checksums |
| [`elandahl/plant-sensor-byrne-thesis`](https://github.com/elandahl/plant-sensor-byrne-thesis) | Thin Overleaf TeX + figures (sync this, not the monorepo) |

**Rollback:** full pre-split tree (including CSVs inside the ops repo) is tagged `pre-byrne-campaign-split` on `plant-sensor-server`.

## Layout

```text
protocols/     PLAN.md, DATASET.md (campaign science plan)
analysis/      Scripts / notebooks (hygiene → metrics → model → PRBS sims)
thesis/        Chapter outline (prose drafts may move to byrne-thesis)
figures/       Early characterization; publication PDFs export to byrne-thesis
data/          Pointers only — clone plant-sensor-data for raw CSVs
```

## Quick start

```bash
# siblings as siblings under Projects/
git clone git@github.com:elandahl/plant-sensor-data.git ../plant-sensor-data
git clone git@github.com:elandahl/plant-sensor-byrne-thesis.git ../plant-sensor-byrne-thesis
export DATA_ROOT=../plant-sensor-data/byrne417/impulse-staircase-2026q4/raw
export THESIS_ROOT=../plant-sensor-byrne-thesis
cd ../plant-sensor-data/byrne417/impulse-staircase-2026q4/raw && shasum -a 256 -c ../CHECKSUMS.sha256
python3 analysis/00_hygiene.py
python3 analysis/01_protocol_assessment.py
python3 analysis/02_shape_score.py
python3 analysis/07_humidity_channel.py
python3 analysis/03_simple_features.py
python3 analysis/09_room_effects.py
python3 analysis/08_synthetic_faults.py                # CORRUPTED overlays only
python3 analysis/06_protocol_thinning.py               # CORRUPTED field-budget study
python3 analysis/export_hygiene_to_thesis.py           # hygiene PDFs → thesis
python3 analysis/export_protocol_to_thesis.py          # protocol PDFs → thesis
python3 analysis/export_shape_to_thesis.py             # shape PDFs → thesis
python3 analysis/export_humidity_to_thesis.py          # humidity PDFs → thesis
python3 analysis/11_baseline_agreement.py              # Sensors 11 vs 12 room baselines
python3 analysis/export_baseline_agreement_to_thesis.py
python3 analysis/export_simple_features_to_thesis.py   # firmware-number decision → thesis
python3 analysis/export_room_effects_to_thesis.py      # room-effects decision → thesis
python3 analysis/export_synthetic_faults_to_thesis.py  # CORRUPTED fault curves → thesis
```

Primary human docs: [`protocols/PLAN.md`](protocols/PLAN.md), [`protocols/DATASET.md`](protocols/DATASET.md).
