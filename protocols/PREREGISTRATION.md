# Pre-registration — blind physical disturbance (Byrne 417, 2026 Q4)

Committed **before** the held-out disturbance time is revealed. The git commit
that adds this file is the timestamp of record. Nothing below may be edited
after the reveal; amendments go in a new, dated section and are scored
separately.

## Why pre-register instead of a clean blind test

The campaign has one unscheduled physical disturbance: a student moved the
apparatus, affecting all three sensors at one moment ([DATASET.md](DATASET.md)).
The plan was to freeze detectors without looking for it.

During Workstream H we looked at the shape score over the whole campaign and
found an abrupt, lasting change on **all three sensors on 15 Oct around
15:00 UTC**: Sensor 11's peak rise jumped from ~0.4 °F to ~1.2 °F, Sensor 10
fell from ~0.6 °F to ~0.08 °F, and Sensor 12 shifted over the same window. We
first read this as commissioning settling, but it also fits the disturbance
description. The test is therefore no longer cleanly blind. Writing down our
guess, detector, and predictions before the reveal keeps it honest.

### What we had already seen (disclosure)

- Daily and per-pulse shape scores for the full campaign (14 Oct – 4 Dec),
  including the 14–15 Oct regime above.
- From 16 Oct on: daily median mismatch stays at ~0.03–0.06 °F with no lasting
  rise; ~2% of pulses are "odd" (≥ 0.15 °F), they cluster in time across
  Sensors 11 and 12, coincide with faster room-temperature change, and never
  run longer than 2 pulses in a row.
- These observations informed two rule choices below: the reference window
  starts 16 Oct, and an alarm needs ≥ 3 consecutive odd pulses.
- Nobody holding the disturbance time has given any hint.

## Frozen inputs

- Per-pulse shape scores: `plant-sensor-data` commit `dd5dcac`,
  `byrne417/impulse-staircase-2026q4/derived/shape_scores.csv`
  (templates from `02_shape_score.py` at integrity commit `95ce6f1`).
- Detector code: `analysis/02b_prereg_detector.py`, as committed alongside this file.

## Frozen detector rules

1. **Channels:** Sensors 11 and 12 only. Sensor 10 is excluded (its heat pulse
   is smaller than typical 30-minute room drift after 15 Oct).
2. **Threshold per sensor:** 99th percentile of per-pulse shape mismatch (°F)
   over the reference window **16 Oct – 14 Nov 2026**.
3. **Sensor alarm:** a run of **≥ 3 consecutive** scored pulses at or above that
   sensor's threshold.
4. **Joint event:** a Sensor 11 run and a Sensor 12 run that overlap in time
   after padding each by 1 h.
5. **Candidate fault times:** the onset and offset of each joint event, each
   reported as a bracket between the last normal pulse and the first abnormal
   one (or vice versa). Boundaries within 1 h of the start or end of the
   archive are not candidates, since they reflect the archive edge.

The detector is run **once**, after this file is committed, and its output is
committed unchanged.

## Best guess

**2026-10-15, about 15:00 UTC (10:00 CDT), ± 1 h.**

## Predictions and how they are scored

| # | Prediction | Real test? |
|---|------------|------------|
| P1 | The revealed time is within ± 1 h of 2026-10-15 15:00 UTC. | Yes |
| P2 | The revealed time falls inside, or within 1 h of, a candidate bracket from the detector output. | Yes |
| P3 | From 16 Oct to 4 Dec the detector reports no joint events. | Weak — the odd-pulse behavior above was already seen |

**Outcomes:**

- **Hit (P1 and/or P2 true):** the shape score, with a persistence rule, detects
  an all-sensor physical move as a lasting change. Report false alarms as the
  joint events away from the revealed time over 16 Oct – 4 Dec.
- **Miss (P1 and P2 false):** report a negative result. A move at the revealed
  time did not leave a lasting change in the 0–60 s heat-pulse shape on Sensors
  11–12 that this rule could catch. The 15 Oct change is then an unlabeled
  physical change (most likely a commissioning adjustment) and is reported as
  such. Synthetic faults (Workstream G) remain the main quantitative evidence
  in either case.

## Reveal procedure

1. Push the detector results commit (`derived/prereg_detector.{json,md}` in
   `plant-sensor-data`).
2. The person holding the disturbance time reveals it.
3. Record the time, who revealed it, and the scoring against the commits above
   in `protocols/BLIND_REVEAL.md`.
