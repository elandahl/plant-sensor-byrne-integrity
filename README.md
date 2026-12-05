# plant-sensor-byrne-integrity

Analysis and **MS thesis** materials for the Byrne Hall 417 **heater / thermal integrity** campaign (staircase impulses on `Byrne417_10` / `_11` / `_12`, 2026 Q4).

| Sibling | Role |
|---------|------|
| [`elandahl/plant-sensor-server`](https://github.com/elandahl/plant-sensor-server) | Ops: Pico firmware, Flask host, OTA, lab firmware variants |
| [`elandahl/plant-sensor-data`](https://github.com/elandahl/plant-sensor-data) | Immutable raw CSV archive + checksums |

**Rollback:** full pre-split tree (including CSVs inside the ops repo) is tagged `pre-byrne-campaign-split` on `plant-sensor-server`.

## Layout

```text
protocols/     PLAN.md, DATASET.md (campaign science plan)
analysis/      Scripts / notebooks (hygiene → metrics → model → PRBS sims)
thesis/        Chapter outline and drafts (Misha MS)
figures/       Thesis-ready and early characterization figures
data/          Pointers only — clone plant-sensor-data for raw CSVs
```

## Quick start

```bash
# siblings as siblings under Projects/
git clone git@github.com:elandahl/plant-sensor-data.git ../plant-sensor-data
export DATA_ROOT=../plant-sensor-data/byrne417/impulse-staircase-2026q4/raw
cd ../plant-sensor-data/byrne417/impulse-staircase-2026q4/raw && shasum -a 256 -c ../CHECKSUMS.sha256
```

Primary human docs: [`protocols/PLAN.md`](protocols/PLAN.md), [`protocols/DATASET.md`](protocols/DATASET.md).
