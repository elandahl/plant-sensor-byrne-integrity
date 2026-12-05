# CORRUPTED — protocol thinning (field sample budget)

> **WARNING:** Simulated cheaper schedules + synthetic fault overlays. Not original Byrne 417 archive products.

Generated (UTC): `2026-12-05T14:53:00Z`  
plant-sensor-data commit: `c76b498`  
plant-sensor-byrne-integrity commit: `d612cb9`

## Verdict

Baseline (0.5 s, 60 s, every pulse) catches a 20% peak cut 92% of the time at ~0.05 false alarms/sensor/day. Keeping the 30-minute cadence, 2 s sampling and a 30 s analysis window still meets ≥90% catch with low FAR (16 early samples/pulse). Cheapest overall OK budget uses pulses every ~2 h at 2 s / 20 s (~132 early samples/day; alarm latency ≈ 6.0 h). Stopping at 20 s is usually enough because the warm-up peaks near 7–8 s; 2 s sampling coarsens time-to-peak but still catches a lasting 20% peak cut. Lengthening the pulse interval mainly buys fewer samples/day at the cost of slower persistence alarms—not loss of feature quality on the pulses you keep.

## Lab-size fault (20% smaller warm-up) by schedule

| dt (s) | Window (s) | Pulse interval | Early samples/pulse | Catch rate | FAR /sensor/day | Early samples/day |
|-------:|-----------:|:---------------|--------------------:|-----------:|----------------:|------------------:|
| 0.5 | 20 | ~30 min | 41 | 90.5% | 0.050 | 1968 |
| 0.5 | 30 | ~30 min | 61 | 92.5% | 0.050 | 2928 |
| 0.5 | 60 | ~30 min | 121 | 92.0% | 0.050 | 5808 |
| 1 | 20 | ~30 min | 21 | 86.5% | 0.017 | 1008 |
| 1 | 30 | ~30 min | 31 | 89.0% | 0.017 | 1488 |
| 1 | 60 | ~30 min | 61 | 92.0% | 0.017 | 2928 |
| 2 | 20 | ~30 min | 11 | 86.0% | 0.033 | 528 |
| 2 | 30 | ~30 min | 16 | 90.5% | 0.033 | 768 |
| 2 | 60 | ~30 min | 31 | 88.5% | 0.033 | 1488 |
| 0.5 | 20 | ~1 h | 41 | 93.5% | 0.000 | 984 |
| 0.5 | 30 | ~1 h | 61 | 92.0% | 0.000 | 1464 |
| 0.5 | 60 | ~1 h | 121 | 92.5% | 0.000 | 2904 |
| 1 | 20 | ~1 h | 21 | 90.5% | 0.033 | 504 |
| 1 | 30 | ~1 h | 31 | 92.0% | 0.033 | 744 |
| 1 | 60 | ~1 h | 61 | 91.5% | 0.033 | 1464 |
| 2 | 20 | ~1 h | 11 | 90.0% | 0.000 | 264 |
| 2 | 30 | ~1 h | 16 | 84.5% | 0.000 | 384 |
| 2 | 60 | ~1 h | 31 | 88.5% | 0.000 | 744 |
| 0.5 | 20 | ~2 h | 41 | 97.0% | 0.017 | 492 |
| 0.5 | 30 | ~2 h | 61 | 94.0% | 0.017 | 732 |
| 0.5 | 60 | ~2 h | 121 | 94.0% | 0.017 | 1452 |
| 1 | 20 | ~2 h | 21 | 96.0% | 0.000 | 252 |
| 1 | 30 | ~2 h | 31 | 95.5% | 0.000 | 372 |
| 1 | 60 | ~2 h | 61 | 97.0% | 0.000 | 732 |
| 2 | 20 | ~2 h | 11 | 92.5% | 0.000 | 132 |
| 2 | 30 | ~2 h | 16 | 90.5% | 0.000 | 192 |
| 2 | 60 | ~2 h | 31 | 91.5% | 0.000 | 372 |

## Notes

- Thresholds are refit on each thinned training set (peak 5th / t_peak 95th).
- Persistence alarm = ≥3 consecutive odd pulses on peak + time-to-peak.
- Pulse-interval thinning keeps every Nth real pulse; features on kept pulses are unchanged by stride alone—latency and samples/day are what change.
- Humidity is out of scope here (needs the longer recover window).
