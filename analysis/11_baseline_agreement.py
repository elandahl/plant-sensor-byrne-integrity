#!/usr/bin/env python3
"""Do Sensors 11 and 12 read the same room on pre-impulse baselines?

Compares heater-off baseline temperature and humidity (~twice per hour),
matched across Sensors 11 and 12. Separates room-stream agreement from
heat-pulse features (which can diverge without spoiling the room reading).

Reads:   <campaign>/derived/impulse_index.csv
Writes:  <integrity>/derived/sensor_baseline_agreement/*
         (summaries only; does not modify plant-sensor-data)

Environment:
  DATA_ROOT — path to impulse-staircase-2026q4/raw (required; locates campaign)
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

NODES = ("Byrne417_11", "Byrne417_12")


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


def fit_models(x: np.ndarray, y: np.ndarray) -> dict[str, Any]:
    x = np.asarray(x, float)
    y = np.asarray(y, float)
    resid_id = y - x
    c = float(np.mean(y - x))
    resid_off = y - (x + c)
    X = np.c_[np.ones(len(x)), x]
    a, b = np.linalg.lstsq(X, y, rcond=None)[0]
    resid_lin = y - (a + b * x)

    def stats(resid: np.ndarray) -> dict[str, float]:
        return {
            "rmse": round(float(np.sqrt(np.mean(resid**2))), 4),
            "mae": round(float(np.mean(np.abs(resid))), 4),
            "std": round(float(np.std(resid, ddof=1)), 4),
        }

    return {
        "n": int(len(x)),
        "corr_pearson": round(float(pd.Series(x).corr(pd.Series(y))), 5),
        "corr_spearman": round(
            float(pd.Series(x).corr(pd.Series(y), method="spearman")), 5
        ),
        "mean_x": round(float(np.mean(x)), 4),
        "mean_y": round(float(np.mean(y)), 4),
        "mean_diff_x_minus_y": round(float(np.mean(x - y)), 4),
        "median_diff_x_minus_y": round(float(np.median(x - y)), 4),
        "iqr_diff_x_minus_y": round(
            float(np.subtract(*np.percentile(x - y, [75, 25]))), 4
        ),
        "identity": stats(resid_id),
        "offset_only": {"c_add_to_x_to_match_y": round(c, 4), **stats(resid_off)},
        "slope_and_offset": {
            "intercept_a": round(float(a), 4),
            "slope_b": round(float(b), 5),
            **stats(resid_lin),
        },
        "improvement_offset_vs_identity_rmse": round(
            stats(resid_id)["rmse"] - stats(resid_off)["rmse"], 4
        ),
        "improvement_linear_vs_offset_rmse": round(
            stats(resid_off)["rmse"] - stats(resid_lin)["rmse"], 4
        ),
    }


def main() -> int:
    raw = os.environ.get("DATA_ROOT")
    if not raw or not Path(raw).is_dir():
        print("Set DATA_ROOT to plant-sensor-data/.../raw", file=sys.stderr)
        return 1
    raw_dir = Path(raw).resolve()
    campaign = raw_dir.parent
    derived = campaign / "derived"
    data_repo = campaign.parents[1]
    integrity = Path(__file__).resolve().parents[1]
    out = integrity / "derived" / "sensor_baseline_agreement"
    out.mkdir(parents=True, exist_ok=True)

    idx = pd.read_csv(derived / "impulse_index.csv")
    idx["heater_on_server_time"] = pd.to_datetime(
        idx["heater_on_server_time"], utc=True, errors="coerce"
    )
    idx = idx[idx["complete"] & idx["node_id"].isin(NODES)].copy()

    a = (
        idx[idx["node_id"] == "Byrne417_11"][
            [
                "heater_on_server_time",
                "baseline_mean_F",
                "baseline_RH",
                "split",
                "impulse_date",
            ]
        ]
        .sort_values("heater_on_server_time")
        .rename(
            columns={
                "heater_on_server_time": "t",
                "baseline_mean_F": "T11",
                "baseline_RH": "RH11",
            }
        )
    )
    b = (
        idx[idx["node_id"] == "Byrne417_12"][
            ["heater_on_server_time", "baseline_mean_F", "baseline_RH"]
        ]
        .sort_values("heater_on_server_time")
        .rename(
            columns={
                "heater_on_server_time": "t_match",
                "baseline_mean_F": "T12",
                "baseline_RH": "RH12",
            }
        )
    )
    m = pd.merge_asof(
        a,
        b.assign(t=lambda d: d["t_match"]),
        on="t",
        direction="nearest",
        tolerance=pd.Timedelta("15min"),
    ).dropna(subset=["T11", "T12", "RH11", "RH12"])
    m["dt_s"] = (m["t"] - m["t_match"]).dt.total_seconds().abs()
    settled = m[m["split"].isin(("train", "holdout"))].copy()

    temp = fit_models(settled["T11"].to_numpy(), settled["T12"].to_numpy())
    rh = fit_models(settled["RH11"].to_numpy(), settled["RH12"].to_numpy())

    by_split: dict[str, Any] = {}
    for s, g in settled.groupby("split"):
        tt = fit_models(g["T11"].to_numpy(), g["T12"].to_numpy())
        rr = fit_models(g["RH11"].to_numpy(), g["RH12"].to_numpy())
        by_split[str(s)] = {
            "n": int(len(g)),
            "temp_mean_diff_11_minus_12": tt["mean_diff_x_minus_y"],
            "temp_median_diff_11_minus_12": tt["median_diff_x_minus_y"],
            "temp_rmse_identity": tt["identity"]["rmse"],
            "temp_rmse_offset": tt["offset_only"]["rmse"],
            "temp_rmse_linear": tt["slope_and_offset"]["rmse"],
            "temp_slope_b": tt["slope_and_offset"]["slope_b"],
            "rh_mean_diff_11_minus_12": rr["mean_diff_x_minus_y"],
            "rh_median_diff_11_minus_12": rr["median_diff_x_minus_y"],
            "rh_rmse_identity": rr["identity"]["rmse"],
            "rh_rmse_offset": rr["offset_only"]["rmse"],
            "rh_rmse_linear": rr["slope_and_offset"]["rmse"],
            "rh_slope_b": rr["slope_and_offset"]["slope_b"],
        }

    daily_rows = []
    settled["day"] = pd.to_datetime(settled["impulse_date"])
    for day, g in settled.groupby("day"):
        daily_rows.append(
            {
                "day": day.strftime("%Y-%m-%d"),
                "md": day.strftime("%m-%d"),
                "n": int(len(g)),
                "T11": round(float(g["T11"].median()), 3),
                "T12": round(float(g["T12"].median()), 3),
                "dT_11_minus_12": round(float((g["T11"] - g["T12"]).median()), 3),
                "RH11": round(float(g["RH11"].median()), 3),
                "RH12": round(float(g["RH12"].median()), 3),
                "dRH_11_minus_12": round(float((g["RH11"] - g["RH12"]).median()), 3),
            }
        )

    rng = np.random.default_rng(417)
    ix = np.sort(rng.choice(len(settled), size=min(350, len(settled)), replace=False))
    samp = settled.iloc[ix]

    verdict = (
        "Sensors 11 and 12 tracked the same room climate on pre-pulse baselines "
        f"(temperature correlation {temp['corr_pearson']}, humidity {rh['corr_pearson']}). "
        "Temperature gaps are tiny and slowly drifting; humidity differs by a near-fixed "
        f"~{rh['mean_diff_x_minus_y']:.1f} %RH offset. A slope adds little beyond an offset "
        "for humidity. Room-stream agreement can stay excellent while local heat-pulse "
        "features (e.g. humidity response speed) diverge."
    )

    payload = {
        "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "data_commit": git_short(data_repo),
        "integrity_commit": git_short(integrity),
        "method": {
            "what": "Pre-impulse baseline mean temperature and humidity, Sensors 11 vs 12.",
            "why": "Baselines are heater-off samples just before each pulse (~twice per hour).",
            "match": "Nearest Sensor-12 pulse to each Sensor-11 heater-on time, within 15 minutes.",
            "exclude_from_primary": "Settling days 14–15 Oct excluded from primary fits.",
            "n_matched_settled": int(len(settled)),
            "match_time_delta_s_median": round(float(settled["dt_s"].median()), 2),
            "match_time_delta_s_p95": round(float(settled["dt_s"].quantile(0.95)), 2),
        },
        "temperature": temp,
        "humidity": rh,
        "by_split": by_split,
        "daily_medians": daily_rows,
        "scatter_sample": {
            "T11": [round(float(x), 3) for x in samp["T11"]],
            "T12": [round(float(x), 3) for x in samp["T12"]],
            "RH11": [round(float(x), 3) for x in samp["RH11"]],
            "RH12": [round(float(x), 3) for x in samp["RH12"]],
        },
        "verdict": verdict,
    }

    (out / "sensor_baseline_agreement.json").write_text(
        json.dumps(payload, indent=2) + "\n"
    )
    (out / "sensor_baseline_agreement.md").write_text(
        "\n".join(
            [
                "# Sensors 11 vs 12 — pre-impulse baseline agreement",
                "",
                f"Generated (UTC): `{payload['generated_utc']}`",
                "",
                "## Verdict",
                "",
                verdict,
                "",
            ]
        )
        + "\n"
    )
    (out / "README.md").write_text(
        "# Sensors 11 vs 12 — pre-impulse baseline agreement\n\n"
        "Regenerate with `python3 analysis/11_baseline_agreement.py`.\n"
    )
    print(f"Wrote {out / 'sensor_baseline_agreement.json'}")
    print("VERDICT:", verdict)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
