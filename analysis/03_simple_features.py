#!/usr/bin/env python3
"""Which simple per-pulse numbers matter for firmware reporting.

For Sensors 11 and 12, on each complete pulse compute:
  peak height, time to peak, cool-down drop, cool-down rate,
  total warmth (0–60 s), shape mismatch, humidity dip,
  humidity agreement (2–4 min), humidity speed (40–80 s).

Then measure (on the settled training weeks):
  - steadiness: interquartile range ÷ |median|
  - independence from peak height: |Spearman r| and leftover variance
  - season stability: holdout median ÷ train median

Decision: which fields a field device should compute and report.

Reads:   $DATA_ROOT/*.csv
         <campaign>/derived/impulse_index.csv
         <campaign>/derived/shape_scores.csv
         <campaign>/derived/humidity_features.csv
Writes:  <campaign>/derived/simple_features.csv
         <campaign>/derived/simple_features.json
         <campaign>/derived/simple_features.md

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

NODES = ("Byrne417_11", "Byrne417_12")
LABELS = {"Byrne417_11": "Sensor 11", "Byrne417_12": "Sensor 12"}
GRID = np.arange(0.0, 60.0 + 1e-9, 0.5)
PEAK_WINDOW_S = 20.0
FEATURES = (
    "peak_dT_F",
    "t_peak_s",
    "cool_drop_F",
    "cool_rate_F_per_s",
    "warmth_F_s",
    "shape_mismatch_F",
    "rh_dip_pct",
    "humidity_agreement",
    "humidity_speed",
)
FEATURE_LABEL = {
    "peak_dT_F": "Peak height (°F)",
    "t_peak_s": "Time to peak (s)",
    "cool_drop_F": "Cool-down drop, peak to 60 s (°F)",
    "cool_rate_F_per_s": "Cool-down rate, 20–60 s (°F/s)",
    "warmth_F_s": "Total warmth, 0–60 s (°F·s)",
    "shape_mismatch_F": "Shape mismatch (°F)",
    "rh_dip_pct": "Humidity dip (%RH)",
    "humidity_agreement": "Humidity agreement, 2–4 min",
    "humidity_speed": "Humidity speed, 40–80 s",
}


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


def trapz(y: np.ndarray, x: np.ndarray) -> float:
    fn = getattr(np, "trapezoid", None) or np.trapz
    return float(fn(y, x))


def pulse_temp_features(g: pd.DataFrame) -> dict[str, float] | None:
    g = g.sort_values("impulse_t_s")
    t = g["impulse_t_s"].to_numpy(dtype=float)
    temp = g["temperature_F"].to_numpy(dtype=float)
    base = t <= 0.0
    if base.sum() < 3:
        return None
    t0 = float(np.mean(temp[base]))
    post = (t >= 0.0) & np.isfinite(temp)
    t, temp = t[post], temp[post]
    t, uniq = np.unique(t, return_index=True)
    temp = temp[uniq]
    if len(t) < 80 or t.max() < 59.0:
        return None
    dT = np.interp(GRID, t, temp) - t0
    peak_mask = GRID <= PEAK_WINDOW_S
    ipeak = int(np.argmax(dT[peak_mask]))
    peak = float(dT[peak_mask][ipeak])
    t_peak = float(GRID[peak_mask][ipeak])
    i20 = int(np.argmin(np.abs(GRID - 20.0)))
    cool_drop = peak - float(dT[-1])
    cool_rate = (float(dT[i20]) - float(dT[-1])) / 40.0
    return {
        "peak_dT_F": peak,
        "t_peak_s": t_peak,
        "cool_drop_F": cool_drop,
        "cool_rate_F_per_s": cool_rate,
        "warmth_F_s": trapz(dT, GRID),
    }


def relative_iqr(x: pd.Series) -> float:
    x = x.dropna()
    med = float(x.median())
    if not np.isfinite(med) or med == 0:
        return float("nan")
    return float((x.quantile(0.75) - x.quantile(0.25)) / abs(med))


def leftover_vs_peak(peak: np.ndarray, y: np.ndarray) -> tuple[float, float]:
    m = np.isfinite(peak) & np.isfinite(y)
    peak, y = peak[m], y[m]
    if len(peak) < 20:
        return float("nan"), float("nan")
    r = float(pd.Series(peak).corr(pd.Series(y), method="spearman"))
    X = np.c_[np.ones(len(peak)), peak]
    beta, _, _, _ = np.linalg.lstsq(X, y, rcond=None)
    resid = y - X @ beta
    leftover = float(np.var(resid) / np.var(y)) if np.var(y) > 0 else float("nan")
    return abs(r), leftover


def analyze(feat: pd.DataFrame) -> dict[str, Any]:
    train = feat[feat["split"] == "train"]
    hold = feat[feat["split"] == "holdout"]
    steadiness: dict[str, Any] = {}
    independence: dict[str, Any] = {}
    season: dict[str, Any] = {}
    for col in FEATURES:
        by_node_rel = {}
        by_node_med = {}
        for node in NODES:
            g = train[train["node_id"] == node][col]
            by_node_rel[node] = round(relative_iqr(g), 4)
            by_node_med[node] = round(float(g.median()), 4)
        steadiness[col] = {
            "label": FEATURE_LABEL[col],
            "rel_iqr_by_node": by_node_rel,
            "rel_iqr_mean": round(float(np.nanmean(list(by_node_rel.values()))), 4),
            "train_median_by_node": by_node_med,
        }
        if col != "peak_dT_F":
            rs, lefts = [], []
            for node in NODES:
                g = train[train["node_id"] == node]
                r, left = leftover_vs_peak(
                    g["peak_dT_F"].to_numpy(dtype=float),
                    g[col].to_numpy(dtype=float),
                )
                rs.append(r)
                lefts.append(left)
            independence[col] = {
                "label": FEATURE_LABEL[col],
                "abs_spearman_vs_peak_mean": round(float(np.nanmean(rs)), 3),
                "leftover_variance_frac_mean": round(float(np.nanmean(lefts)), 3),
            }
        ratios = {}
        for node in NODES:
            tr = float(train.loc[train["node_id"] == node, col].median())
            ho = float(hold.loc[hold["node_id"] == node, col].median())
            ratios[node] = round(ho / tr, 4) if tr else float("nan")
        season[col] = {
            "label": FEATURE_LABEL[col],
            "holdout_over_train_median": ratios,
            "holdout_over_train_mean": round(float(np.nanmean(list(ratios.values()))), 4),
        }

    # Correlation matrix (Sensor 11 train) for reporting
    corr = (
        train.loc[train["node_id"] == "Byrne417_11", list(FEATURES)]
        .corr(method="spearman")
        .round(3)
    )

    ranked = sorted(steadiness.items(), key=lambda kv: kv[1]["rel_iqr_mean"])
    decision = {
        "report_on_device": [
            {
                "feature": "peak_dT_F",
                "why": "Steadiest temperature number; primary integrity channel; cheap.",
            },
            {
                "feature": "t_peak_s",
                "why": "Fairly steady and mostly independent of peak height; cheap timing check.",
            },
            {
                "feature": "humidity_agreement",
                "why": "Almost independent of peak; stable across dry season; chip self-check.",
            },
        ],
        "report_optional": [
            {
                "feature": "humidity_speed",
                "why": "Independent of peak; catches gradual humidity slowdown; noisier than agreement.",
            }
        ],
        "skip_or_host_only": [
            {
                "feature": "warmth_F_s",
                "why": "Very steady but redundant with peak height (|r|≈0.8).",
            },
            {
                "feature": "cool_drop_F",
                "why": "Mostly the same information as peak height (|r|≈0.8).",
            },
            {
                "feature": "cool_rate_F_per_s",
                "why": "Partly independent but noisier; not worth a dedicated field yet.",
            },
            {
                "feature": "rh_dip_pct",
                "why": "Shrinks with drier air (holdout≈0.6× train); do not report raw.",
            },
            {
                "feature": "shape_mismatch_F",
                "why": "Useful offline; needs a stored template and is high relative scatter. Peak + time-to-peak cover the first firmware cut.",
            },
        ],
        "verdict": (
            "Firmware should compute and report peak temperature rise, time to peak, "
            "and a humidity-agreement ratio (measured ÷ predicted drop over ~2–4 minutes). "
            "Humidity response speed is a useful optional diagnostic. Skip raw humidity dip, "
            "total warmth, and cool-down for on-device fields; keep shape mismatch offline for now."
        ),
    }
    return {
        "steadiness": steadiness,
        "independence_from_peak": independence,
        "season_stability": season,
        "spearman_corr_sensor11_train": corr.to_dict(),
        "steadiness_rank": [FEATURE_LABEL[k] for k, _ in ranked],
        "decision": decision,
        "n_train": int((feat["split"] == "train").sum()),
        "n_holdout": int((feat["split"] == "holdout").sum()),
    }


def write_markdown(path: Path, payload: dict[str, Any]) -> None:
    lines = [
        "# Byrne 417 — which simple numbers matter",
        "",
        f"Generated (UTC): `{payload['generated_utc']}`  ",
        f"plant-sensor-data commit: `{payload['data_commit']}`  ",
        f"plant-sensor-byrne-integrity commit: `{payload['integrity_commit']}`",
        "",
        f"Pulses: {payload['summary']['n_train']} train, {payload['summary']['n_holdout']} holdout "
        "(Sensors 11 and 12, settled weeks).",
        "",
        "## Verdict",
        "",
        payload["summary"]["decision"]["verdict"],
        "",
        "### Report on the device",
        "",
    ]
    for item in payload["summary"]["decision"]["report_on_device"]:
        lines.append(f"- **{FEATURE_LABEL[item['feature']]}** — {item['why']}")
    lines += ["", "### Optional", ""]
    for item in payload["summary"]["decision"]["report_optional"]:
        lines.append(f"- **{FEATURE_LABEL[item['feature']]}** — {item['why']}")
    lines += ["", "### Skip for on-device fields (for now)", ""]
    for item in payload["summary"]["decision"]["skip_or_host_only"]:
        lines.append(f"- **{FEATURE_LABEL[item['feature']]}** — {item['why']}")

    lines += [
        "",
        "## Steadiness on training weeks (IQR ÷ |median|; smaller is steadier)",
        "",
        "| Feature | Sensor 11 | Sensor 12 | Mean |",
        "|---------|-----------|-----------|------|",
    ]
    for col, row in sorted(
        payload["summary"]["steadiness"].items(),
        key=lambda kv: kv[1]["rel_iqr_mean"],
    ):
        lines.append(
            f"| {row['label']} | {row['rel_iqr_by_node']['Byrne417_11']:.3f} | "
            f"{row['rel_iqr_by_node']['Byrne417_12']:.3f} | {row['rel_iqr_mean']:.3f} |"
        )

    lines += [
        "",
        "## Independence from peak height (training weeks)",
        "",
        "| Feature | Mean |Spearman r| vs peak | Leftover variance fraction |",
        "|---------|-----------------------------|----------------------------|",
    ]
    for col, row in payload["summary"]["independence_from_peak"].items():
        lines.append(
            f"| {row['label']} | {row['abs_spearman_vs_peak_mean']:.2f} | "
            f"{row['leftover_variance_frac_mean']:.2f} |"
        )

    lines += [
        "",
        "## Season check (holdout median ÷ train median; ≈1 is good)",
        "",
        "| Feature | Sensor 11 | Sensor 12 | Mean |",
        "|---------|-----------|-----------|------|",
    ]
    for col, row in payload["summary"]["season_stability"].items():
        lines.append(
            f"| {row['label']} | {row['holdout_over_train_median']['Byrne417_11']:.3f} | "
            f"{row['holdout_over_train_median']['Byrne417_12']:.3f} | "
            f"{row['holdout_over_train_mean']:.3f} |"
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
    index = index[
        index["complete"]
        & index["node_id"].isin(NODES)
        & index["split"].isin(("train", "holdout"))
    ].copy()
    shape = pd.read_csv(derived / "shape_scores.csv")[
        ["cycle_uid", "rms_to_train_template_F"]
    ]
    humid = pd.read_csv(derived / "humidity_features.csv")[
        ["cycle_uid", "rh_dip_pct", "consistency_late", "consistency_mid"]
    ]

    print("Loading and cleaning raw CSVs…")
    all_rows, stats = hygiene.load_raw_frames(raw_dir)
    clean = hygiene.apply_hygiene(all_rows, stats)
    keep = set(index["cycle_uid"].astype(str))
    clean = clean[
        (clean["impulse_t_s"] <= 61.0) & clean["cycle_uid"].astype(str).isin(keep)
    ]

    print("Extracting temperature features (0–60 s)…")
    meta = index.set_index("cycle_uid")
    rows: list[dict[str, Any]] = []
    for cycle_uid, g in clean.groupby("cycle_uid", sort=False):
        feats = pulse_temp_features(g)
        if feats is None:
            continue
        r = meta.loc[cycle_uid]
        rows.append(
            {
                "cycle_uid": cycle_uid,
                "node_id": str(r["node_id"]),
                "split": r["split"],
                "impulse_date": r["impulse_date"],
                "heater_on_server_time": r["heater_on_server_time"],
                **feats,
            }
        )
    feat = pd.DataFrame(rows)
    feat = feat.merge(shape, on="cycle_uid", how="inner")
    feat = feat.merge(humid, on="cycle_uid", how="inner")
    feat = feat.rename(
        columns={
            "rms_to_train_template_F": "shape_mismatch_F",
            "consistency_late": "humidity_agreement",
            "consistency_mid": "humidity_speed",
        }
    )
    feat = feat.sort_values(["node_id", "heater_on_server_time"])
    print(f"  pulses with all features: {len(feat):,}")

    summary = analyze(feat)
    payload = {
        "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "data_commit": git_short(data_repo),
        "integrity_commit": git_short(integrity_repo),
        "features": FEATURES,
        "feature_labels": FEATURE_LABEL,
        "summary": summary,
    }

    feat.to_csv(derived / "simple_features.csv", index=False)
    (derived / "simple_features.json").write_text(json.dumps(payload, indent=2) + "\n")
    write_markdown(derived / "simple_features.md", payload)
    print(f"Wrote {derived / 'simple_features.csv'}")
    print(f"Wrote {derived / 'simple_features.json'}")
    print(f"Wrote {derived / 'simple_features.md'}")
    print("\nVERDICT:", summary["decision"]["verdict"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
