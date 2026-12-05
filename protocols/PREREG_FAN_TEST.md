# Pre-registration — deliberate airflow disturbance (Byrne 417, December 2026)

Committed **before** the disturbance is set up. The git commit that adds this
file is the timestamp of record. Nothing below may be edited after the reveal;
amendments go in a new, dated section and are scored separately.

This is separate from the original held-out student move
([PREREGISTRATION.md](PREREGISTRATION.md)), whose reveal is still pending and
is not affected by this test.

## Purpose

The campaign so far has no labeled physical fault of known timing. The two
early mysteries (Sensor 10's weak pulse; the all-sensor step on 15 Oct) are
unlabeled and are not scored as detection. Synthetic overlays sized the alarm
in software: a lasting ~20% smaller warm-up is caught ~92% of the time at
~0.05 false alarms per sensor per day. This test asks whether the same frozen
rule catches a **real, deliberate, logged local change** on one sensor, while
the other sensor serves as an untouched control.

## The disturbance (set up by the experimenter)

- **What:** steady forced airflow from a small mains-powered fan, fixed in
  place and aimed at **one** of Sensors 11 or 12 (recommended: Sensor 12).
  Nothing is moved, touched, covered, or reflashed; acquisition is not halted.
- **Why airflow:** on normal weeks, brief odd pulses coincide with air
  movement, while ordinary room climate barely changes the peak. More local
  convection should make the warm-up smaller — the direction the frozen alarm
  watches.
- **Duration:** continuous until the next visit (≥ 10 days), **or** switched by
  a programmable plug timer in irregular on/off blocks of **≥ 6 h** each.
- **Sensor 10** is left alone and is not scored.

### Held by the experimenter until reveal (not given to the analyst)

1. Which sensor was disturbed.
2. Fan-on time (UTC), and the time of any later adjustment.
3. Fan model, speed setting, distance and angle; a photo of the setup.
4. Timer schedule, if used.
5. Fan-off time (UTC) at the next visit.

The analyst does not inspect, plot, or summarize any post-4-Dec data before the
detector below has been run once and its output committed.

## Frozen inputs

- **Segment scored:** complete pulses whose heater starts after
  **2026-12-04T19:00:00Z** (end of the 12 Oct – 4 Dec archive) through the end
  of the next download.
- **Detector code:** `analysis/10_fan_test_detector.py`, as committed with this
  file. It re-extracts per-pulse peak rise (0–20 s on a 0.5 s grid, 0–60 s
  window) and time-to-peak with `03_simple_features.py`, and humidity
  agreement (120–240 s) with `07_humidity_channel.py`.
- **Thresholds (from training weeks 16 Oct – 14 Nov; not refit):**

| Sensor | Odd if peak rise below | Odd if time-to-peak above | Humidity agreement band |
|--------|-----------------------:|--------------------------:|------------------------:|
| 11 | 1.0518 °F | 9.15 s | 0.174 – 2.387 |
| 12 | 0.9393 °F | 11.0 s | 0.199 – 2.362 |

Training median peak rise: Sensor 11 1.219 °F; Sensor 12 1.109 °F.

## Frozen detector rules

1. **Odd pulse (temperature):** peak rise below threshold **or** time-to-peak
   above threshold. Humidity agreement is recorded but does not trigger the
   alarm.
2. **Alarm:** ≥ 3 consecutive odd pulses on one sensor.
3. **Episode:** alarms on the same sensor separated by ≤ 2 normal pulses are
   merged.
4. **Lasting episode:** the episode spans ≥ 8 pulses (~4 h) from its first to
   last odd pulse.
5. **Onset estimate:** heater-on time of the first odd pulse of an episode
   (bracket: previous pulse → that pulse). **Offset estimate:** heater-on time
   of the first normal pulse after the episode.
6. Boundaries within 1 h of the segment start or end are flagged as edge
   effects, not timing estimates.

The detector is run **once** on the new download; its output
(`derived/fan_test_detector.{json,md}` in `plant-sensor-data`) is committed
unchanged before the reveal.

## Disclosure — what was tuned on archived quiet weeks

The episode-merge and lasting-length rules were chosen after a smoke test of
this exact script on the archived 16 Oct – 4 Dec pulses (no fan present):

| Sensor | Pulses | Odd pulses | Brief episodes | Lasting episodes | Longest |
|--------|-------:|-----------:|---------------:|-----------------:|--------:|
| 11 | 2,383 | 169 | 2 | **0** | 3 pulses |
| 12 | 2,384 | 157 | 6 | **0** | 6 pulses |

Sensor 12's two most recent brief episodes fell on 4 Dec (09:42 and 14:42 UTC),
before the fan. Expected false alarms over ~10 quiet days: ~0.4 brief episodes
on Sensor 11, ~1.2 on Sensor 12, and no lasting ones.

## Predictions and how they are scored

| # | Prediction | Real test? |
|---|------------|------------|
| F1 | Exactly one scored sensor shows ≥ 1 lasting episode, and it is the disturbed sensor. The other shows none. | Yes — primary |
| F2 | The onset estimate of the first lasting episode is within ± 1 h of the true fan-on time. | Yes — primary |
| F3 | If the fan was off before the download, the last lasting episode's offset estimate is within ± 1 h of the true fan-off time; if not, the episode reaches the segment end. | Yes |
| F4 | During the lasting episode, the disturbed sensor's median peak rise is ≤ 0.80× its training median (a ≥ 20% cut). | Magnitude guess — fan strength not calibrated |
| F5 | Humidity agreement stays inside its band for ≥ 90% of pulses in the lasting episode. | Weak — brief air-movement episodes sometimes left the band |
| F6 | *(Timer only)* ≥ 90% of on-blocks produce a lasting episode overlapping them, and no lasting episode begins during an off-block. | Yes |
| F7 | The undisturbed sensor has ≤ 3 brief episodes over the segment. | Yes — false-alarm check |

**Outcomes:**

- **Hit (F1 and F2 true):** first labeled, scored detection for this method —
  a deliberate local airflow change on one board was caught by the frozen rule
  with a usable onset time, while its neighbor stayed quiet.
- **Partial (F1 true, F2 false):** the right sensor, but slow or smeared onset;
  report the actual latency.
- **Miss (F1 false):** report a negative result with the measured peak change.
  If the peak fell by < ~15%, the fan was too weak for this rule (consistent
  with the synthetic curves); if it fell more and was still missed, the rule
  needs revisiting. Either way it calibrates the synthetic severity scale
  against a real effect.

## Reveal procedure

1. Download new data into `plant-sensor-data` and commit raw CSVs + checksums.
2. Run `analysis/10_fan_test_detector.py` once; commit its output unchanged.
3. The experimenter reveals the held items above.
4. Record the reveal and the scoring against F1–F7 in
   `protocols/FAN_TEST_REVEAL.md`.
