# Byrne 417 impulse campaign — analysis and next-step plan

**Audience:** MS thesis chapter + Feature 3 integrity R&D  
**Data:** [`elandahl/plant-sensor-data`](https://github.com/elandahl/plant-sensor-data) → `byrne417/impulse-staircase-2026q4/` ([DATASET.md](DATASET.md))  
**Firmware / ops:** [`elandahl/plant-sensor-server`](https://github.com/elandahl/plant-sensor-server) (`lab/byrne417_10/`, roadmap Feature 3)  
**Ops rollback tag:** `pre-byrne-campaign-split`

---

## 0. Framing

Each staircase cycle measures temperature (and humidity) around a known heater pulse \(u(t)\):

\[
y(t) = (h * u)(t) + d(t) + e(t)
\]

- \(h\): thermal impulse response (integrity-relevant)
- \(d\): room / HVAC drift (real climate — not a technique failure)
- \(e\): sensor noise

**Textbook approach** when we control the actuator: **system identification** (classically **PRBS + cross-correlation / coherence**). Short windows, detrend, and high-pass are **pre-processing**, not the estimator.

This campaign used **single impulses ~every 30 min** with dense-then-sparse sampling. Valid Phase-1 transient protocol; long ΔT-to-baseline curves conflate \(h*u\) with \(d\).

**Blind constraint:** one known unscheduled physical fault (student moved all three sensors). Timestamp **held out** until detectors and thresholds are frozen.

### Observed constraints (re-verify after hygiene)

| Fact | Implication |
|------|-------------|
| `_11`/`_12` median peak ~1.1–1.2 °F @ ~7–8 s; CV ~13–16% | Protocol works; detection floor ~that CV |
| `_10` median peak ~0.10 °F; often \|30-min drift\| > peak | Placement/coupling issue |
| Median \|30-min drift\| ~0.19 °F; daily T range ~6.5 °F | Do not score integrity on full-staircase ΔT-to-baseline |
| Pairwise 30-min baseline Δ corr ~0.90+ | Common-mode rejection possible; **fails** for all-node physical events |
| Large duplicate POSTs; some missing `temperature_F` | Deduplicate before science |

---

## 1. Data hygiene (do first)

1. Use `pico-sensors-0.97` unless studying commissioning (exclude/segregate Oct 12–13).
2. Deduplicate `(node_id, impulse_id, impulse_t_s)`.
3. Drop rows missing `temperature_F`.
4. Build per-impulse index: baseline mean/std, early peak ΔT/time, optional ΔRH, completeness, heater-on server time.
5. Freeze **train** vs **holdout** calendar blocks for FAR **without** using the fault day.

**Deliverable:** derived impulse index under `plant-sensor-data/.../derived/` (or local cache) + short QC note.

**Script stub:** `analysis/00_hygiene.py`

---

## 2. Workstream A — Protocol assessment *(idea 1)*

**Goal:** How well did hardware, placement, firmware, room, and acquisition work?

- Uptime / cycle completeness per node  
- Coupling strength & stability (peak ΔT, lag, shape CV)  
- Noise floor vs AHT20 quantization  
- Room hostility (daily range, drift vs peak)  
- Cross-node common-mode  
- Failure modes: WiFi duplicates, weak `_10`, unused `integrity_json`

**Deliverable:** protocol report — what to keep vs change before PRBS (especially `_10` coupling).

**Script stub:** `analysis/01_protocol_assessment.py`

---

## 3. Workstream B — Integrity metric bake-off vs blind fault *(idea 2)*

**Goal:** Implement multiple extractors; set thresholds blind; score detection of the held-out student event and FAR on quiet days.

### Core methods

| ID | Method |
|----|--------|
| M1 | Short-window transient features (\(t \in [0,T_w]\)): peak ΔT, \(t_{\mathrm{peak}}\), \(t_{63}\), early energy |
| M2 | Detrend / high-pass, then M1-style features |
| M3 | Heater-locked / matched metrics (corr with \(\hat h * u\), lag vs `heater_on`) |
| M4 | Template / shape distance to per-node median impulse (also used in workstream H) |
| M5 | Common-mode residual vs peer nodes (**negative control** for all-node fault) |

### Blind protocol

1. No searching for the intervention time while tuning.  
2. Freeze code + thresholds on declared train window.  
3. Reveal timestamp.  
4. Score detection, timing, FAR (alarms/day), per-node and OR/AND rules.

**Deliverable:** bake-off table + recommendation for firmware `integrity` JSON fields.

**Status (simple-number cut, 2026-12-05):** On settled Sensors~11/12 weeks, report
`peak_dT`, `t_peak`, and humidity agreement (2–4~min); optional humidity speed;
skip raw humidity dip / warmth / cool-down as on-device fields; keep shape offline
for now. See `analysis/03_simple_features.py` and thesis §05. Full blind M1–M5
bake-off still pending (`03_metric_bakeoff.py`).

**Scripts:** `analysis/03_simple_features.py`; stub `analysis/03_metric_bakeoff.py`

---

## 4. Workstream C — Thermal transport model *(idea 4)*

**Goal:** Lumped (or simple continuum) model heater → air/board → AHT20; fit `_11`/`_12`; diagnose `_10`; bound sensitivity. Thesis-ready.

- Reproduce ~tens-of-seconds and ~few-minute corners  
- Predict peak vs pulse energy / duty  
- Relate CV to convection / airflow if possible  
- Geometry → coupling map for hardware

**Deliverable:** model writeup, parameters per node, overlay figures (linear + log time).

**Script stub:** `analysis/04_thermal_fit.py`

---

## 5. Workstream D — PRBS / system-ID protocol, then rerun *(idea 3)*

**Goal:** Design PRBS using campaign physics + real room stats; **simulate on recorded drift** before lab time; then rerun in Byrne 417.

Design inputs: corners from C, power budget (avoid large mean offsets), bit time, sequence length > slow memory, **uniform bit-clock sampling** (staircase sampler is wrong for PRBS).

Simulation: inject \(h * u_{\mathrm{PRBS}}\) into real \(d(t)\); recover \(r_{uy}\) / coherence; sweep parameters.

Rerun: fix `_10` if possible; separate integrity posts from room log; log aligned \(u,y\).

**Deliverable:** protocol spec + simulation report + new campaign under `plant-sensor-data`.

**Script stub:** `analysis/05_prbs_simulate.py`

---

## 6. Workstream E — Protocol thinning *(extra)*

**Goal:** Use dense sampling to **simulate cheaper field schedules** (drop samples / shorten windows / fewer pulses) and measure detection loss on the frozen peak+t_peak alarm.

- Subsample early 0.5 s grid → 1 s, 2 s  
- Truncate analysis at 20 s, 30 s, 60 s  
- Keep every 2nd / 4th pulse (≈1–2 h) vs every ≈30 min  
- Re-score the same CORRUPTED 20% peak-cut overlays; publish “minimum samples for detection”

**Why:** Directly informs field firmware cost (RAM, WiFi, power).

**Script:** `analysis/06_protocol_thinning.py` (writes only under
`derived/CORRUPTED_protocol_thinning/`; never modifies `plant-sensor-data`).

**Status (2026-12-05):** At 30-min cadence, 2 s sampling + 30 s window still
catches a 20% peak cut ≥90% with low FAR (16 early samples/pulse). Stopping at
20 s is fine at 0.5 s; 1–2 s needs closer to 30 s. Lengthening pulse interval
mainly buys fewer samples/day and slower persistence (≈6 h at 2 h cadence), not
better detection on kept pulses.

---

## 7. Workstream F — Humidity as second integrity channel *(extra)*

**Goal:** Heater-locked **ΔRH** (and joint T+RH) as integrity features.

Example: on a clear pulse, RH fell ~54.15% → ~53.5% with the heat pulse. Coupled T+RH is harder to fake than temperature alone.

- Quantify ΔRH peak / timing vs `impulse_t_s`  
- Add RH features to M1–M4  
- Compare T-only vs T+RH ROC / synthetic detection curves  

**Script stub:** `analysis/07_humidity_channel.py`

---

## 7b. Room covariates vs pulse *(supporting)*

**Goal:** Check whether early peak / shape depend on room temperature, humidity,
time of day, or fast room change; if so, correct before thresholding.

**Status (2026-12-05):** On Sensors~11/12 the early peak is nearly room-independent
(strongest training $|r|\approx0.10$; room-model $R^2\approx1.8\%$; IQR band not
meaningfully narrowed). Holdout RH $\approx0.60\times$ train while peak $\approx1.00\times$.
No on-device room correction for the first firmware cut. See
`analysis/09_room_effects.py` and thesis §06.

---

## 8. Workstream G — Synthetic fault injection *(extra)*

**Goal:** Detection-rate curves that do **not** rest on a single real event.

- On random non-fault days: scale gain, delay peak, flatten \(h\), or zero heater coupling in software  
- Sweep severity; plot detection probability vs FAR for each method  
- Use to set thresholds before blind reveal  

**Script:** `analysis/08_synthetic_faults.py` (writes only under
`derived/CORRUPTED_synthetic_faults/`; never modifies `plant-sensor-data`).

**Status (2026-12-05):** Peak + time-to-peak with ≥3-pulse persistence catches
~20% smaller warm-ups at ~92% with ~0.05 alarms/sensor/day on quiet train weeks.
Keep humidity agreement as a separate check. Lab staging target ≈ 20% peak cut.

---

## 9. Workstream H — Whole-curve shape score over time *(extra)*

**Goal:** Track how close each new impulse is to that node’s **typical shape**; catch slow aging and sudden steps.

- Maintain rolling median (or PCA) template per node on early window (and optionally log-time resampled tail)  
- Distance / Mahalanobis vs template → time series  
- Separate **step change** (fault) from **gradual drift** (aging, season)  
- Feeds M4 in the bake-off  

**Script stub:** `analysis/02_shape_score.py` (can run before bake-off)

---

## 9b. Deliberate airflow test *(December 2026)*

**Goal:** First labeled, scored physical fault: steady fan airflow on one of
Sensors 11/12 (other is the control), ≥10 days unattended, no relocation,
firmware, or acquisition change. Sensor and times held by the experimenter.

Frozen rules, thresholds, and predictions: [`PREREG_FAN_TEST.md`](PREREG_FAN_TEST.md).
Detector: `analysis/10_fan_test_detector.py` (run once on the post-4-Dec
download). Reveal → `protocols/FAN_TEST_REVEAL.md`.

---

## 10. Suggested order

```text
0. Hygiene + impulse index
1. A Protocol assessment
2. H Shape score time series (templates)
3. C Thermal model fit          } parallel where possible
4. F Humidity channel stats
5. G Synthetic faults → tune thresholds
6. E Protocol thinning study
7. B Blind bake-off (freeze) → reveal fault
8. D PRBS simulation → hardware fix → lab rerun
```

---

## 11. Success criteria (chapter / campaign closure)

- [ ] Protocol verdict (incl. `_10` coupling)  
- [ ] ≥1 metric with documented FAR that detects the blind event **or** a clear negative with explanation  
- [ ] Synthetic-fault detection curves for the chosen metric  
- [x] Thinning study → recommended field sample budget  
- [ ] Humidity channel evaluated (keep or drop)  
- [ ] Shape/aging score defined and plotted over the campaign  
- [ ] Thermal model fit with residuals understood for thesis  
- [ ] PRBS protocol + simulation under Byrne-like \(d(t)\)  
- [ ] Data cited via `plant-sensor-data` commit + checksums  

## 12. Non-goals (this phase)

- Shipping scored `integrity` JSON in production before bake-off  
- Scoring on full 30-minute ΔT-to-baseline  
- Relying on node-vs-node residuals for an all-node disturbance  
- Mining the timeline for the student event while tuning detectors  
