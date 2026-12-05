#!/usr/bin/env python3
"""Workstream F — humidity as a second, heater-locked integrity channel.

See protocols/PLAN.md §7.

During a heat pulse the air's water content near the sensor should not change,
so relative humidity (RH) should fall exactly as much as warming predicts. For
each complete pulse this script compares the measured RH change with that
"water content fixed" prediction, computed from the same chip's temperature:

    RH_pred(t) = RH0 * e_s(T0) / e_s(T(t))     (Magnus saturation pressure)

Per-pulse features (0–300 s after heater start):
  rh_bump_pct        largest RH rise in 0–10 s (brief early overshoot)
  rh_dip_pct         most-negative RH change in 0–120 s; t_rh_dip_s its time
  consistency_mid    mean measured / mean predicted RH change over 40–80 s
  consistency_late   same over 120–240 s (≈1 when T and RH agree)

Also reports a side check: the temperature step when sampling slows from
0.5 s to 10 s at 60 s (sensor self-heating during the fast burst).

Reads:   $DATA_ROOT/*.csv, <campaign>/derived/impulse_index.csv,
         <campaign>/derived/shape_scores.csv (optional, for odd-pulse comparison)
Writes:  <campaign>/derived/humidity_features.csv
         <campaign>/derived/humidity_channel.json
         <campaign>/derived/humidity_channel.md

Environment:
  DATA_ROOT — path to impulse-staircase-2026q4/raw (required)
"""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

NODES = ("Byrne417_10", "Byrne417_11", "Byrne417_12")
NODE_LABEL = {"Byrne417_10": "Sensor 10", "Byrne417_11": "Sensor 11", "Byrne417_12": "Sensor 12"}
T_MAX_S = 300.0
GRID = np.r_[np.arange(0.0, 60.0 + 1e-9, 0.5), np.arange(70.0, T_MAX_S + 1e-9, 10.0)]
MID = (40.0, 80.0)
LATE = (120.0, 240.0)
ODD_SHAPE_F = 0.15
SPLITS = ("settling", "train", "holdout")


def load_hygiene():
    path = Path(__file__).resolve().parent / "00_hygiene.py"
    spec = importlib.util.spec_from_file_location("byrne_hygiene", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load {path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["byrne_hygiene"] = mod
    spec.loader.exec_module(mod)
    return mod


def git_short(repo: Path) -> str | None:
    try:
        out = subprocess.check_output(
            ["git", "-C", str(repo), "rev-parse", "--short", "HEAD"],
            text=True,
            stderr=subprocess.DEVNULL,
        )
        return out.strip()
    except (subprocess.CalledProcessError, FileNotFoundError):
        return None


def sat_vapor_hpa(temp_f: np.ndarray | float) -> np.ndarray | float:
    t_c = (np.asarray(temp_f) - 32.0) / 1.8
    return 6.112 * np.exp(17.62 * t_c / (243.12 + t_c))


def pulse_curves(g: pd.DataFrame) -> tuple[np.ndarray, np.ndarray, np.ndarray, float] | None:
    """Temperature rise, measured RH change, predicted RH change on GRID; baseline RH."""
    g = g.sort_values("impulse_t_s")
    t = g["impulse_t_s"].to_numpy(dtype=float)
    temp = g["temperature_F"].to_numpy(dtype=float)
    rh = g["humidity_percent"].to_numpy(dtype=float)
    base = t <= 0.0
    if base.sum() < 3 or not np.isfinite(rh[base]).all():
        return None
    t0, rh0 = float(np.mean(temp[base])), float(np.mean(rh[base]))
    post = (t >= 0.0) & np.isfinite(temp) & np.isfinite(rh)
    t, temp, rh = t[post], temp[post], rh[post]
    t, uniq = np.unique(t, return_index=True)
    temp, rh = temp[uniq], rh[uniq]
    if len(t) < 100 or t.max() < T_MAX_S - 10.0:
        return None
    temp_g = np.interp(GRID, t, temp)
    d_temp = temp_g - t0
    d_rh = np.interp(GRID, t, rh) - rh0
    d_rh_pred = rh0 * sat_vapor_hpa(t0) / sat_vapor_hpa(temp_g) - rh0
    return d_temp, d_rh, d_rh_pred, rh0


def window_ratio(d_rh: np.ndarray, d_rh_pred: np.ndarray, lo: float, hi: float) -> float:
    m = (GRID >= lo) & (GRID <= hi)
    pred = float(np.mean(d_rh_pred[m]))
    if abs(pred) < 0.05:
        return np.nan
    return float(np.mean(d_rh[m]) / pred)


def features(d_rh: np.ndarray, d_rh_pred: np.ndarray, rh0: float) -> dict[str, float]:
    early = GRID <= 10.0
    dip_win = GRID <= 120.0
    j = int(np.argmin(d_rh[dip_win]))
    return {
        "baseline_RH": rh0,
        "rh_bump_pct": float(np.max(d_rh[early])),
        "rh_dip_pct": float(d_rh[dip_win][j]),
        "t_rh_dip_s": float(GRID[dip_win][j]),
        "consistency_mid": window_ratio(d_rh, d_rh_pred, *MID),
        "consistency_late": window_ratio(d_rh, d_rh_pred, *LATE),
    }


def at(curve: np.ndarray, t_s: float) -> float:
    return float(curve[int(np.argmin(np.abs(GRID - t_s)))])


def self_heating_step(d_temp_median: np.ndarray) -> dict[str, float]:
    """Excess temperature drop across the 60→70 s sampling switch vs the local decay trend."""
    before = (at(d_temp_median, 50) - at(d_temp_median, 60)) / 10.0
    after = (at(d_temp_median, 70) - at(d_temp_median, 90)) / 20.0
    observed = at(d_temp_median, 60) - at(d_temp_median, 70)
    expected = 10.0 * 0.5 * (before + after)
    return {
        "drop_60_to_70_F": round(observed, 4),
        "expected_from_trend_F": round(expected, 4),
        "excess_drop_F": round(observed - expected, 4),
    }


def robust_spread(x: pd.Series) -> float:
    med = float(x.median())
    if not np.isfinite(med) or med == 0:
        return np.nan
    return float((x.quantile(0.75) - x.quantile(0.25)) / abs(med))


def summarize(feat: pd.DataFrame, shape: pd.DataFrame | None) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for node in NODES:
        g = feat[feat["node_id"] == node]
        node_out: dict[str, Any] = {"label": NODE_LABEL[node], "by_split": {}}
        for split in SPLITS:
            s = g[g["split"] == split]
            if s.empty:
                continue
            node_out["by_split"][split] = {
                "n": int(len(s)),
                "baseline_RH_median": round(float(s["baseline_RH"].median()), 2),
                "rh_bump_median": round(float(s["rh_bump_pct"].median()), 4),
                "rh_dip_median": round(float(s["rh_dip_pct"].median()), 4),
                "t_rh_dip_median_s": round(float(s["t_rh_dip_s"].median()), 1),
                "consistency_mid_median": round(float(s["consistency_mid"].median()), 3),
                "consistency_late_median": round(float(s["consistency_late"].median()), 3),
            }
        steady = g[g["split"].isin(("train", "holdout"))].dropna(subset=["consistency_late"])
        node_out["steady"] = {
            "dip_spread_iqr_over_median": round(robust_spread(steady["rh_dip_pct"]), 3),
            "consistency_late_spread_iqr_over_median": round(robust_spread(steady["consistency_late"]), 3),
            "consistency_mid_spread_iqr_over_median": round(robust_spread(steady["consistency_mid"]), 3),
            "corr_dip_vs_room_RH": round(float(steady["rh_dip_pct"].corr(steady["baseline_RH"])), 3),
            "corr_consistency_late_vs_room_RH": round(
                float(steady["consistency_late"].corr(steady["baseline_RH"])), 3
            ),
            "corr_consistency_late_vs_peak_rise": round(
                float(steady["consistency_late"].corr(steady["peak_dT_F"])), 3
            ),
            "corr_consistency_mid_vs_peak_rise": round(
                float(steady["consistency_mid"].corr(steady["peak_dT_F"])), 3
            ),
        }
        if shape is not None:
            m = steady.merge(shape[["cycle_uid", "rms_to_train_template_F"]], on="cycle_uid")
            odd = m["rms_to_train_template_F"] >= ODD_SHAPE_F
            node_out["steady"]["odd_temperature_pulses"] = {
                "n_odd": int(odd.sum()),
                "consistency_late_median_odd": round(float(m.loc[odd, "consistency_late"].median()), 3)
                if odd.any()
                else None,
                "consistency_late_median_normal": round(float(m.loc[~odd, "consistency_late"].median()), 3),
                "consistency_mid_median_odd": round(float(m.loc[odd, "consistency_mid"].median()), 3)
                if odd.any()
                else None,
                "consistency_mid_median_normal": round(float(m.loc[~odd, "consistency_mid"].median()), 3),
            }
        out[node] = node_out
    return out


def write_markdown(path: Path, payload: dict[str, Any]) -> None:
    s = payload["summary"]
    lines = [
        "# Byrne 417 — humidity channel (Workstream F)",
        "",
        f"Generated (UTC): `{payload['generated_utc']}`  ",
        f"plant-sensor-data commit: `{payload['data_commit']}`  ",
        f"plant-sensor-byrne-integrity commit: `{payload['integrity_commit']}`",
        "",
        "Each heat pulse should lower relative humidity (RH) by exactly as much as warming",
        "predicts if the air's water content stays fixed. The **consistency ratio** is",
        "measured RH change ÷ predicted RH change (1.0 = perfect agreement), using the same",
        "chip's temperature reading for the prediction.",
        "",
        "## Typical humidity response (median, steady weeks)",
        "",
        "| Sensor | Split | Room RH (%) | Early RH rise (%RH) | Deepest RH dip (%RH) | Time of dip (s) | Consistency 40–80 s | Consistency 120–240 s |",
        "|--------|-------|-------------|---------------------|----------------------|-----------------|---------------------|-----------------------|",
    ]
    for node in NODES:
        for split, v in s[node]["by_split"].items():
            lines.append(
                f"| {s[node]['label']} | {split} | {v['baseline_RH_median']:.1f} | {v['rh_bump_median']:+.3f} | "
                f"{v['rh_dip_median']:+.3f} | {v['t_rh_dip_median_s']:.0f} | "
                f"{v['consistency_mid_median']:.2f} | {v['consistency_late_median']:.2f} |"
            )
    lines += [
        "",
        "## Stability over the steady weeks (16 Oct – 4 Dec)",
        "",
        "Spread = interquartile range ÷ median (smaller is steadier).",
        "",
        "| Sensor | Raw dip spread | Consistency 40–80 s spread | Consistency 120–240 s spread | Raw dip vs room RH corr | Consistency vs room RH corr | Consistency 120–240 s vs peak rise corr |",
        "|--------|----------------|----------------------------|------------------------------|-------------------------|-----------------------------|-----------------------------------------|",
    ]
    for node in NODES:
        st = s[node]["steady"]
        lines.append(
            f"| {s[node]['label']} | {st['dip_spread_iqr_over_median']:.2f} | "
            f"{st['consistency_mid_spread_iqr_over_median']:.2f} | "
            f"{st['consistency_late_spread_iqr_over_median']:.2f} | {st['corr_dip_vs_room_RH']:+.2f} | "
            f"{st['corr_consistency_late_vs_room_RH']:+.2f} | {st['corr_consistency_late_vs_peak_rise']:+.2f} |"
        )
    lines += ["", "## Odd temperature pulses (shape mismatch ≥ 0.15 °F)", ""]
    for node in NODES:
        o = s[node]["steady"].get("odd_temperature_pulses")
        if o and o["n_odd"]:
            lines.append(
                f"- {s[node]['label']}: {o['n_odd']} odd pulses; consistency 40–80 s "
                f"{o['consistency_mid_median_odd']:.2f} (odd) vs {o['consistency_mid_median_normal']:.2f} (normal); "
                f"120–240 s {o['consistency_late_median_odd']:.2f} vs {o['consistency_late_median_normal']:.2f}"
            )
    lines += [
        "",
        "## Side finding: sensor self-heating during fast sampling",
        "",
        "Sampling slows from every 0.5 s to every 10 s at 60 s. A temperature drop at that",
        "moment beyond the normal cool-down trend means the fast burst itself warms the sensor.",
        "",
        "| Sensor | Drop 60→70 s (°F) | Expected from cool-down trend (°F) | Excess drop (°F) |",
        "|--------|-------------------|------------------------------------|------------------|",
    ]
    for node in NODES:
        h = payload["self_heating"][node]
        lines.append(
            f"| {NODE_LABEL[node]} | {h['drop_60_to_70_F']:.3f} | {h['expected_from_trend_F']:.3f} | "
            f"{h['excess_drop_F']:.3f} |"
        )
    lines.append("")
    path.write_text("\n".join(lines) + "\n")


def main() -> int:
    raw = os.environ.get("DATA_ROOT")
    if not raw or not Path(raw).is_dir():
        print("Set DATA_ROOT to plant-sensor-data/.../raw", file=sys.stderr)
        return 1
    raw_dir = Path(raw).resolve()
    campaign = raw_dir.parent
    derived = campaign / "derived"
    data_repo = campaign.parents[1]
    integrity_repo = Path(__file__).resolve().parents[1]
    hygiene = load_hygiene()

    index = pd.read_csv(derived / "impulse_index.csv")
    index = index[index["complete"] & index["split"].isin(SPLITS)]
    shape_path = derived / "shape_scores.csv"
    shape = pd.read_csv(shape_path) if shape_path.is_file() else None

    print("Loading and cleaning raw CSVs (reuse hygiene)…")
    all_rows, stats = hygiene.load_raw_frames(raw_dir)
    clean = hygiene.apply_hygiene(all_rows, stats)
    keep = set(index["cycle_uid"].astype(str))
    clean = clean[(clean["impulse_t_s"] <= T_MAX_S + 1.0) & clean["cycle_uid"].astype(str).isin(keep)]

    print("Extracting temperature and humidity curves (0–300 s)…")
    meta = index.set_index("cycle_uid")
    rows: list[dict[str, Any]] = []
    stacks: dict[str, dict[str, list[np.ndarray]]] = {
        n: {"d_temp": [], "d_rh": [], "d_rh_pred": []} for n in NODES
    }
    for cycle_uid, g in clean.groupby("cycle_uid", sort=False):
        curves = pulse_curves(g)
        if curves is None:
            continue
        d_temp, d_rh, d_rh_pred, rh0 = curves
        row = meta.loc[cycle_uid]
        node = str(row["node_id"])
        rows.append(
            {
                "cycle_uid": cycle_uid,
                "node_id": node,
                "split": row["split"],
                "impulse_date": row["impulse_date"],
                "heater_on_server_time": row["heater_on_server_time"],
                "peak_dT_F": row["peak_dT_F"],
                **features(d_rh, d_rh_pred, rh0),
            }
        )
        if row["split"] == "train":
            stacks[node]["d_temp"].append(d_temp)
            stacks[node]["d_rh"].append(d_rh)
            stacks[node]["d_rh_pred"].append(d_rh_pred)
    feat = pd.DataFrame(rows).sort_values(["node_id", "heater_on_server_time"])
    print(f"  pulses with curves: {len(feat):,}")

    median_curves = {
        n: {k: np.round(np.median(np.vstack(v), axis=0), 4).tolist() for k, v in stacks[n].items()}
        for n in NODES
    }
    self_heating = {n: self_heating_step(np.asarray(median_curves[n]["d_temp"])) for n in NODES}

    daily = (
        feat.groupby(["node_id", "impulse_date"])
        .agg(
            room_RH=("baseline_RH", "median"),
            rh_dip=("rh_dip_pct", "median"),
            consistency_mid=("consistency_mid", "median"),
            consistency_late=("consistency_late", "median"),
            n=("cycle_uid", "size"),
        )
        .round(4)
        .reset_index()
    )

    payload = {
        "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "data_commit": git_short(data_repo),
        "integrity_commit": git_short(integrity_repo),
        "grid_s": GRID.tolist(),
        "windows_s": {"mid": list(MID), "late": list(LATE)},
        "median_curves_train": median_curves,
        "self_heating": self_heating,
        "summary": summarize(feat, shape),
        "daily": daily.to_dict(orient="records"),
    }

    feat.to_csv(derived / "humidity_features.csv", index=False)
    (derived / "humidity_channel.json").write_text(json.dumps(payload, indent=2) + "\n")
    write_markdown(derived / "humidity_channel.md", payload)
    print(f"Wrote {derived / 'humidity_features.csv'}")
    print(f"Wrote {derived / 'humidity_channel.json'}")
    print(f"Wrote {derived / 'humidity_channel.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
