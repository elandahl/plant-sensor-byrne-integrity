# Thesis chapter outline — Byrne thermal measurement integrity

Working title ideas:

- *Heater-impulse integrity testing for networked environmental sensors in a real room*
- *Separating sensor health from climate drift: staircase and PRBS approaches on the Byrne 417 deployment*

## 1. Introduction

- Why “plausible” temperature streams are not enough  
- Measurement integrity via known thermal stimulus  
- Byrne 417 as a long unattended testbed; link to multi-site plant-sensor network  

## 2. Hardware and protocol

- Pico W, AHT20, GP12 heater board, staircase timing  
- Three nodes; coupling asymmetry (`_10` vs `_11`/`_12`)  
- Room environment (daily swing, common-mode drift)  

## 3. Dataset

- Cite `plant-sensor-data` archive + checksums  
- QC: duplicates, completeness, firmware era  
- Blind physical fault (methods sealed until results)  

## 4. Signal model and methods

- \(y = h*u + d + e\); why baseline ΔT over 30 min fails  
- Extractors: short window, detrend/HP, heater-locked, shape score, humidity, common-mode (negative control)  
- Synthetic faults; protocol thinning  
- Thermal lumped model  

## 5. Results — protocol performance

- Workstream A metrics; node comparison  

## 6. Results — detection

- Synthetic curves; thinning study; humidity channel  
- Blind event outcome (after reveal)  
- Shape/aging time series  
- Simple-feature bakeoff → firmware report fields (peak, time-to-peak, humidity agreement)  
- Room covariates vs pulse (T, RH, time of day, 30-min change); seasonal humidity stress test  


## 7. Results — physical model

- Fits, residuals, sensitivity limits, hardware lessons  

## 8. Toward PRBS

- Simulation on real drift; proposed field protocol  

## 9. Discussion / conclusions

- What ships in firmware; multi-site implications; open work  

## Appendix

- Blind reveal timestamp and audit trail  
- Impulse index schema; reproducibility (git commits)  
