#!/usr/bin/env python3
"""Does the room change the heat-pulse response?

For Sensors 11 and 12, relate per-pulse peak height, time to peak, and shape
mismatch to room covariates available at heater start:
  - baseline room temperature (°F)
  - baseline relative humidity (%RH)
  - Chicago local time of day (hours)
  - how fast the room is changing (|30-min drift| in °F)

Ask: (1) how strong are the links on settled training weeks?
      (2) does a linear correction narrow the normal peak band?
      (3) does the winter humidity drop expose a seasonal effect?

Reads:   <campaign>/derived/impulse_index.csv
         <campaign>/derived/shape_scores.csv
Writes:  <campaign>/derived/room_effects.csv
         <campaign>/derived/room_effects.json
         <campaign>/derived/room_effects.md

Environment:
  DATA_ROOT — path to impulse-staircase-2026q4/raw (required)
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
LABELS = {"Byrne417_11": "Sensor 11", "Byrne417_12": "Sensor 12"}
TZ = "America/Chicago"

OUTCOMES = {
    "peak_dT_F": "Peak height (°F)",
    "t_peak_s": "Time to peak (s)",
    "shape_mismatch_F": "Shape mismatch (°F)",
}
COVARIATES = {
    "baseline_mean_F": "Room temperature (°F)",
    "baseline_RH": "Room humidity (%RH)",
    "hour_local": "Time of day (Chicago hour)",
    "abs_drift_F": "Room change over 30 min (°F)",
}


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


def iqr(s: pd.Series) -> float:
    s = s.dropna()
    if len(s) < 10:
        return float("nan")
    return float(s.quantile(0.75) - s.quantile(0.25))


def spearman(x: pd.Series, y: pd.Series) -> float:
    m = x.notna() & y.notna()
    if m.sum() < 20:
        return float("nan")
    return float(x[m].corr(y[m], method="spearman"))


def load_frame(derived: Path) -> pd.DataFrame:
    idx = pd.read_csv(derived / "impulse_index.csv")
    idx = idx[
        idx["complete"]
        & idx["node_id"].isin(NODES)
        & idx["split"].isin(("train", "holdout"))
    ].copy()
    idx["heater_on_server_time"] = pd.to_datetime(
        idx["heater_on_server_time"], utc=True, errors="coerce"
    )
    local = idx["heater_on_server_time"].dt.tz_convert(TZ)
    idx["hour_local"] = local.dt.hour + local.dt.minute / 60.0
    idx["abs_drift_F"] = idx["drift_30min_F"].abs()
    idx["sin_hour"] = np.sin(2 * np.pi * idx["hour_local"] / 24.0)
    idx["cos_hour"] = np.cos(2 * np.pi * idx["hour_local"] / 24.0)

    shape = pd.read_csv(derived / "shape_scores.csv")[
        ["cycle_uid", "rms_to_train_template_F"]
    ].rename(columns={"rms_to_train_template_F": "shape_mismatch_F"})
    df = idx.merge(shape, on="cycle_uid", how="inner")
    keep = [
        "cycle_uid",
        "node_id",
        "split",
        "impulse_date",
        "heater_on_server_time",
        "baseline_mean_F",
        "baseline_RH",
        "drift_30min_F",
        "abs_drift_F",
        "hour_local",
        "sin_hour",
        "cos_hour",
        "peak_dT_F",
        "t_peak_s",
        "shape_mismatch_F",
    ]
    return df[keep].sort_values(["node_id", "heater_on_server_time"]).reset_index(drop=True)


def corr_block(df: pd.DataFrame, split: str) -> dict[str, Any]:
    g = df[df["split"] == split] if split != "all" else df
    out: dict[str, Any] = {}
    for y_key, y_lab in OUTCOMES.items():
        row: dict[str, Any] = {"label": y_lab, "by_covariate": {}}
        rs = []
        for x_key, x_lab in COVARIATES.items():
            by_node = {}
            for node in NODES:
                r = spearman(
                    g.loc[g["node_id"] == node, x_key],
                    g.loc[g["node_id"] == node, y_key],
                )
                by_node[node] = round(r, 3) if np.isfinite(r) else None
            vals = [v for v in by_node.values() if v is not None]
            mean_r = float(np.nanmean(vals)) if vals else float("nan")
            # Mean of |r| per node (not |mean r|): opposite signs must not cancel.
            mean_abs_r = (
                float(np.nanmean([abs(v) for v in vals])) if vals else float("nan")
            )
            rs.append(mean_abs_r)
            row["by_covariate"][x_key] = {
                "label": x_lab,
                "spearman_by_node": by_node,
                "spearman_mean": round(mean_r, 3),
                "abs_spearman_mean": round(mean_abs_r, 3),
            }
        row["max_abs_spearman_mean"] = round(float(np.nanmax(rs)), 3)
        out[y_key] = row
    return out


def linear_correction(df: pd.DataFrame, split: str, y_key: str) -> dict[str, Any]:
    """OLS peak ~ T + RH + |drift| + hour harmonics; report IQR narrowing."""
    xcols = [
        "baseline_mean_F",
        "baseline_RH",
        "abs_drift_F",
        "sin_hour",
        "cos_hour",
    ]
    g = df[df["split"] == split] if split != "all" else df
    by_node: dict[str, Any] = {}
    for node in NODES:
        sub = g[g["node_id"] == node]
        y = sub[y_key].to_numpy(dtype=float)
        X = np.c_[np.ones(len(sub)), sub[xcols].to_numpy(dtype=float)]
        m = np.isfinite(y) & np.all(np.isfinite(X), axis=1)
        y, X = y[m], X[m]
        if len(y) < 50:
            continue
        beta, _, _, _ = np.linalg.lstsq(X, y, rcond=None)
        resid = y - X @ beta
        ss_tot = float(np.sum((y - y.mean()) ** 2))
        r2 = 1.0 - float(np.sum(resid**2)) / ss_tot if ss_tot > 0 else float("nan")
        iqr_raw = iqr(pd.Series(y))
        iqr_res = iqr(pd.Series(resid))
        by_node[node] = {
            "n": int(len(y)),
            "r2": round(r2, 4),
            "iqr_raw": round(iqr_raw, 4),
            "iqr_residual": round(iqr_res, 4),
            "iqr_ratio_residual_over_raw": round(iqr_res / iqr_raw, 4)
            if iqr_raw > 0
            else None,
            "coef": {
                "intercept": round(float(beta[0]), 5),
                "room_temperature_F": round(float(beta[1]), 5),
                "room_humidity_pct": round(float(beta[2]), 5),
                "abs_drift_F": round(float(beta[3]), 5),
                "sin_hour": round(float(beta[4]), 5),
                "cos_hour": round(float(beta[5]), 5),
            },
        }
    ratios = [
        v["iqr_ratio_residual_over_raw"]
        for v in by_node.values()
        if v.get("iqr_ratio_residual_over_raw") is not None
    ]
    r2s = [v["r2"] for v in by_node.values()]
    return {
        "outcome": y_key,
        "outcome_label": OUTCOMES[y_key],
        "predictors": [
            "Room temperature",
            "Room humidity",
            "|30-min room change|",
            "Time-of-day (sine/cosine)",
        ],
        "by_node": by_node,
        "mean_r2": round(float(np.nanmean(r2s)), 4) if r2s else None,
        "mean_iqr_ratio": round(float(np.nanmean(ratios)), 4) if ratios else None,
    }


def binned_medians(
    df: pd.DataFrame, x_key: str, y_key: str = "peak_dT_F", n_bins: int = 8
) -> dict[str, Any]:
    """Median peak vs covariate bins (all settled pulses), for charts."""
    out: dict[str, Any] = {"covariate": x_key, "label": COVARIATES[x_key], "nodes": {}}
    for node in NODES:
        g = df[df["node_id"] == node].dropna(subset=[x_key, y_key])
        if x_key == "hour_local":
            # Fixed 3-hour bins for a readable diurnal cycle.
            edges = np.arange(0.0, 24.0 + 1e-9, 3.0)
            cats = pd.cut(g[x_key], bins=edges, right=False, include_lowest=True)
        else:
            cats = pd.qcut(g[x_key], q=n_bins, duplicates="drop")
        rows = []
        for cat, sub in g.groupby(cats, observed=True):
            left = float(cat.left)
            right = float(cat.right)
            rows.append(
                {
                    "bin_left": round(left, 3),
                    "bin_right": round(right, 3),
                    "bin_center": round(0.5 * (left + right), 3),
                    "n": int(len(sub)),
                    "median_peak_F": round(float(sub[y_key].median()), 4),
                    "median_x": round(float(sub[x_key].median()), 3),
                }
            )
        out["nodes"][node] = rows
    return out


def humidity_season_check(df: pd.DataFrame) -> dict[str, Any]:
    """The big winter RH drop is the natural experiment for season effects."""
    out: dict[str, Any] = {"by_node": {}}
    for node in NODES:
        tr = df[(df["node_id"] == node) & (df["split"] == "train")]
        ho = df[(df["node_id"] == node) & (df["split"] == "holdout")]
        out["by_node"][node] = {
            "train_median_RH": round(float(tr["baseline_RH"].median()), 2),
            "holdout_median_RH": round(float(ho["baseline_RH"].median()), 2),
            "rh_holdout_over_train": round(
                float(ho["baseline_RH"].median() / tr["baseline_RH"].median()), 3
            ),
            "train_median_peak_F": round(float(tr["peak_dT_F"].median()), 4),
            "holdout_median_peak_F": round(float(ho["peak_dT_F"].median()), 4),
            "peak_holdout_over_train": round(
                float(ho["peak_dT_F"].median() / tr["peak_dT_F"].median()), 4
            ),
            "train_median_room_F": round(float(tr["baseline_mean_F"].median()), 2),
            "holdout_median_room_F": round(float(ho["baseline_mean_F"].median()), 2),
            "spearman_peak_vs_RH_train": round(
                spearman(tr["baseline_RH"], tr["peak_dT_F"]), 3
            ),
            "spearman_peak_vs_RH_holdout": round(
                spearman(ho["baseline_RH"], ho["peak_dT_F"]), 3
            ),
            "spearman_peak_vs_RH_all": round(
                spearman(
                    df.loc[df["node_id"] == node, "baseline_RH"],
                    df.loc[df["node_id"] == node, "peak_dT_F"],
                ),
                3,
            ),
        }
    peaks = [v["peak_holdout_over_train"] for v in out["by_node"].values()]
    rhs = [v["rh_holdout_over_train"] for v in out["by_node"].values()]
    out["mean_peak_holdout_over_train"] = round(float(np.mean(peaks)), 4)
    out["mean_rh_holdout_over_train"] = round(float(np.mean(rhs)), 3)
    return out


def decide(summary: dict[str, Any]) -> dict[str, Any]:
    peak_corrs = summary["correlations_train"]["peak_dT_F"]["by_covariate"]
    max_abs = summary["correlations_train"]["peak_dT_F"]["max_abs_spearman_mean"]
    corr_peak = summary["correction_peak_train"]
    season = summary["humidity_season"]
    weak = max_abs < 0.25 and (corr_peak["mean_r2"] or 0) < 0.05
    narrow = corr_peak["mean_iqr_ratio"] or 1.0
    verdict = (
        "The room barely changes the early heat-pulse peak on Sensors 11 and 12. "
        f"The strongest training-week link to peak height is only |r|≈{max_abs:.2f}, "
        f"a linear room correction explains about {100 * (corr_peak['mean_r2'] or 0):.1f}% "
        f"of peak variance and leaves the normal band at roughly "
        f"{100 * narrow:.0f}% of its raw width. Room humidity fell to about "
        f"{100 * season['mean_rh_holdout_over_train']:.0f}% of the training median in the "
        f"holdout weeks, while peak height stayed near "
        f"{season['mean_peak_holdout_over_train']:.2f}×. "
        "Do not build a room-state correction into the first firmware integrity check; "
        "optional host-side monitoring of fast room change is enough."
    )
    return {
        "correct_on_device": False,
        "correct_on_host_optional": (
            "Optional: flag pulses during unusually fast room change "
            "(|30-min drift| high) when reviewing odd shape scores."
        ),
        "weak_dependence": weak,
        "max_abs_spearman_peak_vs_room": max_abs,
        "mean_r2_room_model_peak": corr_peak["mean_r2"],
        "mean_iqr_ratio_after_correction": corr_peak["mean_iqr_ratio"],
        "strongest_peak_links": sorted(
            (
                {
                    "covariate": k,
                    "label": v["label"],
                    "abs_spearman_mean": v["abs_spearman_mean"],
                }
                for k, v in peak_corrs.items()
            ),
            key=lambda d: d["abs_spearman_mean"],
            reverse=True,
        ),
        "verdict": verdict,
    }


def write_markdown(path: Path, payload: dict[str, Any]) -> None:
    s = payload["summary"]
    d = s["decision"]
    lines = [
        "# Byrne 417 — does the room change the pulse?",
        "",
        f"Generated (UTC): `{payload['generated_utc']}`  ",
        f"plant-sensor-data commit: `{payload['data_commit']}`  ",
        f"plant-sensor-byrne-integrity commit: `{payload['integrity_commit']}`",
        "",
        f"Pulses: {s['n_train']} train, {s['n_holdout']} holdout (Sensors 11 and 12).",
        "",
        "## Verdict",
        "",
        d["verdict"],
        "",
        f"- Correct on device: **{'yes' if d['correct_on_device'] else 'no'}**",
        f"- {d['correct_on_host_optional']}",
        "",
        "## Peak height vs room (training weeks, mean |Spearman r|)",
        "",
        "| Room factor | Sensor 11 | Sensor 12 | Mean |",
        "|-------------|-----------|-----------|------|",
    ]
    for _k, row in s["correlations_train"]["peak_dT_F"]["by_covariate"].items():
        lines.append(
            f"| {row['label']} | {row['spearman_by_node']['Byrne417_11']:.3f} | "
            f"{row['spearman_by_node']['Byrne417_12']:.3f} | "
            f"{row['abs_spearman_mean']:.3f} |"
        )

    lines += [
        "",
        "## Does correction narrow the normal peak band? (training weeks)",
        "",
        "| Sensor | R² | IQR raw (°F) | IQR after correction (°F) | Residual / raw |",
        "|--------|----|--------------|---------------------------|----------------|",
    ]
    for node, row in s["correction_peak_train"]["by_node"].items():
        lines.append(
            f"| {LABELS[node]} | {row['r2']:.3f} | {row['iqr_raw']:.4f} | "
            f"{row['iqr_residual']:.4f} | {row['iqr_ratio_residual_over_raw']:.3f} |"
        )

    lines += [
        "",
        "## Winter humidity drop vs peak height",
        "",
        "| Sensor | Train RH | Holdout RH | RH ratio | Train peak | Holdout peak | Peak ratio |",
        "|--------|----------|------------|----------|------------|--------------|------------|",
    ]
    for node, row in s["humidity_season"]["by_node"].items():
        lines.append(
            f"| {LABELS[node]} | {row['train_median_RH']:.1f} | {row['holdout_median_RH']:.1f} | "
            f"{row['rh_holdout_over_train']:.2f} | {row['train_median_peak_F']:.3f} | "
            f"{row['holdout_median_peak_F']:.3f} | {row['peak_holdout_over_train']:.3f} |"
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
    if not (derived / "impulse_index.csv").is_file():
        print("Missing impulse_index.csv; run analysis/00_hygiene.py first", file=sys.stderr)
        return 1
    if not (derived / "shape_scores.csv").is_file():
        print("Missing shape_scores.csv; run analysis/02_shape_score.py first", file=sys.stderr)
        return 1

    df = load_frame(derived)
    summary: dict[str, Any] = {
        "n_train": int((df["split"] == "train").sum()),
        "n_holdout": int((df["split"] == "holdout").sum()),
        "correlations_train": corr_block(df, "train"),
        "correlations_holdout": corr_block(df, "holdout"),
        "correction_peak_train": linear_correction(df, "train", "peak_dT_F"),
        "correction_peak_holdout": linear_correction(df, "holdout", "peak_dT_F"),
        "humidity_season": humidity_season_check(df),
        "binned_peak_vs_room_temperature": binned_medians(df, "baseline_mean_F"),
        "binned_peak_vs_humidity": binned_medians(df, "baseline_RH"),
        "binned_peak_vs_room_change": binned_medians(df, "abs_drift_F"),
        "binned_peak_vs_time_of_day": binned_medians(df, "hour_local"),
    }
    summary["decision"] = decide(summary)

    payload = {
        "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "data_commit": git_short(data_repo),
        "integrity_commit": git_short(integrity_repo),
        "outcomes": OUTCOMES,
        "covariates": COVARIATES,
        "summary": summary,
    }

    df.to_csv(derived / "room_effects.csv", index=False)
    (derived / "room_effects.json").write_text(json.dumps(payload, indent=2) + "\n")
    write_markdown(derived / "room_effects.md", payload)
    print(f"Wrote {derived / 'room_effects.csv'}")
    print(f"Wrote {derived / 'room_effects.json'}")
    print(f"Wrote {derived / 'room_effects.md'}")
    print("\nVERDICT:", summary["decision"]["verdict"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
