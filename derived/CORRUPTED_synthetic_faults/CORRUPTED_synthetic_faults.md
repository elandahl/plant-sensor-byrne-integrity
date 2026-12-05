# CORRUPTED — synthetic faults (NOT campaign data)

**This file summarizes software-altered pulses. It is not Byrne archive truth.**

Generated (UTC): `2026-12-05T14:31:56Z`  
plant-sensor-data commit (read-only source): `c76b498`  
plant-sensor-byrne-integrity commit: `254ebd8`

Trials per fault/severity/combo cell: ~250 windows of 6 pulses; persistence ≥ 3 odd pulses.

## Verdict

Use a persistence rule of ≥3 consecutive odd pulses. Make the primary alarm temperature-based: peak height below the training 5th percentile and/or time-to-peak above the 95th (peak + time-to-peak). Keep humidity agreement as a separate self-check (outside the training 1st–99th band), not OR-ed into the primary temperature alarm—combining them inflates false alarms. Stage a lab disturbance that cuts peak height by about 20% (leaving ~80% of normal). At that size, peak + time-to-peak with ≥3-pulse persistence caught 92% of synthetic trials at ~0.05 false alarms per sensor per day on quiet training weeks. Quiet-week FAR is ~0.05 alarms/sensor/day for peak+time-to-peak versus ~0.0 for humidity agreement alone.

## Natural false alarms (no injection)

| Rule | Train alarms/node/day | Holdout alarms/node/day |
|------|-----------------------|-------------------------|
| peak_only | 0.0333 | 0.1250 |
| t_peak_only | 0.0000 | 0.0250 |
| humidity_agreement_only | 0.0000 | 0.0000 |
| humidity_speed_only | 0.0000 | 0.0500 |
| peak_and_t_peak | 0.0500 | 0.1250 |
| peak_and_humidity_agreement | 0.1000 | 0.1250 |
| firmware_trio | 0.1333 | 0.1250 |
| firmware_trio_plus_speed | 0.1500 | 0.2000 |
| shape_only | 0.0000 | 0.0000 |

## Detection vs severity (peak + time-to-peak)

| Fault | Severity | Detection rate | Train FAR /node/day |
|-------|----------|----------------|---------------------|
| smaller | 0.1 | 0.124 | 0.0500 |
| smaller | 0.15 | 0.416 | 0.0500 |
| smaller | 0.2 | 0.916 | 0.0500 |
| smaller | 0.25 | 1.000 | 0.0500 |
| smaller | 0.3 | 1.000 | 0.0500 |
| smaller | 0.4 | 1.000 | 0.0500 |
| smaller | 0.5 | 1.000 | 0.0500 |
| smaller | 0.6 | 1.000 | 0.0500 |
| delayed | 1.0 | 0.024 | 0.0500 |
| delayed | 2.0 | 0.104 | 0.0500 |
| delayed | 3.0 | 0.688 | 0.0500 |
| delayed | 4.0 | 0.912 | 0.0500 |
| delayed | 6.0 | 1.000 | 0.0500 |
| delayed | 8.0 | 1.000 | 0.0500 |
| delayed | 10.0 | 1.000 | 0.0500 |
| slower | 0.25 | 0.136 | 0.0500 |
| slower | 0.5 | 0.936 | 0.0500 |
| slower | 0.75 | 1.000 | 0.0500 |
| slower | 1.0 | 1.000 | 0.0500 |
| slower | 1.5 | 1.000 | 0.0500 |
| slower | 2.0 | 1.000 | 0.0500 |
| flatter | 0.25 | 0.148 | 0.0500 |
| flatter | 0.5 | 0.920 | 0.0500 |
| flatter | 0.75 | 1.000 | 0.0500 |
| flatter | 1.0 | 1.000 | 0.0500 |
| flatter | 1.5 | 1.000 | 0.0500 |
| flatter | 2.0 | 1.000 | 0.0500 |
| rh_freeze | 0.2 | 0.000 | 0.0500 |
| rh_freeze | 0.4 | 0.012 | 0.0500 |
| rh_freeze | 0.6 | 0.004 | 0.0500 |
| rh_freeze | 0.8 | 0.004 | 0.0500 |
| rh_freeze | 1.0 | 0.004 | 0.0500 |

## Detection vs severity (humidity agreement alone)

| Fault | Severity | Detection rate | Train FAR /node/day |
|-------|----------|----------------|---------------------|
| smaller | 0.1 | 0.000 | 0.0000 |
| smaller | 0.15 | 0.000 | 0.0000 |
| smaller | 0.2 | 0.000 | 0.0000 |
| smaller | 0.25 | 0.000 | 0.0000 |
| smaller | 0.3 | 0.000 | 0.0000 |
| smaller | 0.4 | 0.000 | 0.0000 |
| smaller | 0.5 | 0.000 | 0.0000 |
| smaller | 0.6 | 0.000 | 0.0000 |
| delayed | 1.0 | 0.000 | 0.0000 |
| delayed | 2.0 | 0.000 | 0.0000 |
| delayed | 3.0 | 0.000 | 0.0000 |
| delayed | 4.0 | 0.000 | 0.0000 |
| delayed | 6.0 | 0.000 | 0.0000 |
| delayed | 8.0 | 0.000 | 0.0000 |
| delayed | 10.0 | 0.000 | 0.0000 |
| slower | 0.25 | 0.000 | 0.0000 |
| slower | 0.5 | 0.000 | 0.0000 |
| slower | 0.75 | 0.000 | 0.0000 |
| slower | 1.0 | 0.000 | 0.0000 |
| slower | 1.5 | 0.000 | 0.0000 |
| slower | 2.0 | 0.000 | 0.0000 |
| flatter | 0.25 | 0.000 | 0.0000 |
| flatter | 0.5 | 0.000 | 0.0000 |
| flatter | 0.75 | 0.000 | 0.0000 |
| flatter | 1.0 | 0.000 | 0.0000 |
| flatter | 1.5 | 0.000 | 0.0000 |
| flatter | 2.0 | 0.000 | 0.0000 |
| rh_freeze | 0.2 | 0.000 | 0.0000 |
| rh_freeze | 0.4 | 0.000 | 0.0000 |
| rh_freeze | 0.6 | 0.000 | 0.0000 |
| rh_freeze | 0.8 | 0.244 | 0.0000 |
| rh_freeze | 1.0 | 1.000 | 0.0000 |

## Lab staging hint

Stage a lab disturbance that cuts peak height by about 20% (leaving ~80% of normal). At that size, peak + time-to-peak with ≥3-pulse persistence caught 92% of synthetic trials at ~0.05 false alarms per sensor per day on quiet training weeks.

