#!/usr/bin/env python3
"""Workstream H — early-window shape score vs per-node train template.

See protocols/PLAN.md §9.

For each complete heat pulse:
  1. Subtract pre-heater baseline temperature.
  2. Interpolate temperature rise onto a fixed 0.5 s grid over [0, 60] s.
  3. Compare to that sensor's training-period median curve (RMS °F).

Template is frozen on the blind-safe train calendar (16 Oct – 14 Nov 2026;
the 14–15 Oct settling regime is excluded).
Scores are written for train + holdout; we do not tune on the held-out fault.

Reads:   $DATA_ROOT/*.csv
         <campaign>/derived/impulse_index.csv
Writes:  <campaign>/derived/shape_templates.json
         <campaign>/derived/shape_scores.csv
         <campaign>/derived/shape_score.md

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
NODE_LABEL = {
    "Byrne417_10": "Sensor 10",
    "Byrne417_11": "Sensor 11",
    "Byrne417_12": "Sensor 12",
}
FIRMWARE_SCIENCE = "pico-sensors-0.97"
SHAPE_T_MAX_S = 60.0
GRID = np.arange(0.0, SHAPE_T_MAX_S + 1e-9, 0.5)
MIN_POINTS = 80  # need most of the 0–60 s grid (121 points)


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


def campaign_paths(raw_dir: Path) -> tuple[Path, Path, Path]:
    campaign = raw_dir.resolve().parent
    derived = campaign / "derived"
    index_path = derived / "impulse_index.csv"
    if not index_path.is_file():
        raise SystemExit(f"Missing {index_path}; run analysis/00_hygiene.py first")
    return campaign, derived, index_path


def interpolate_rise(
    t: np.ndarray, y: np.ndarray, baseline: float, grid: np.ndarray
) -> np.ndarray | None:
    """Baseline-subtracted rise on grid; None if coverage is too thin."""
    if len(t) < 8 or not np.isfinite(baseline):
        return None
    order = np.argsort(t)
    t = t[order]
    y = y[order]
    # Prefer unique times (dedup already done; still guard).
    _, uniq = np.unique(t, return_index=True)
    t = t[uniq]
    y = y[uniq]
    dT = y - baseline
    # Need samples spanning most of [0, SHAPE_T_MAX_S].
    if t.min() > 1.0 or t.max() < SHAPE_T_MAX_S - 5.0:
        return None
    # Only interpolate inside observed span.
    out = np.full(grid.shape, np.nan, dtype=float)
    mask = (grid >= t.min()) & (grid <= t.max())
    if mask.sum() < MIN_POINTS:
        return None
    out[mask] = np.interp(grid[mask], t, dT)
    if np.isfinite(out).sum() < MIN_POINTS:
        return None
    return out


def extract_curves(
    clean: pd.DataFrame, index: pd.DataFrame
) -> dict[str, np.ndarray]:
    """cycle_uid -> rise curve on GRID (NaN rows omitted from dict)."""
    meta = index.set_index("cycle_uid")
    curves: dict[str, np.ndarray] = {}

    # Restrict to early+baseline samples for speed.
    early = clean.loc[clean["impulse_t_s"] <= SHAPE_T_MAX_S + 1.0].copy()
    for cycle_uid, g in early.groupby("cycle_uid", sort=False):
        if cycle_uid not in meta.index:
            continue
        row = meta.loc[cycle_uid]
        if isinstance(row, pd.DataFrame):
            row = row.iloc[0]
        if not bool(row["complete"]):
            continue
        g = g.sort_values("impulse_t_s")
        t = g["impulse_t_s"].to_numpy(dtype=float)
        y = g["temperature_F"].to_numpy(dtype=float)
        baseline = float(row["baseline_mean_F"])
        curve = interpolate_rise(t, y, baseline, GRID)
        if curve is not None:
            curves[str(cycle_uid)] = curve
    return curves


def build_templates(
    curves: dict[str, np.ndarray], index: pd.DataFrame
) -> dict[str, Any]:
    idx = index.set_index("cycle_uid")
    templates: dict[str, Any] = {
        "grid_s": GRID.round(3).tolist(),
        "shape_window_s": [0.0, SHAPE_T_MAX_S],
        "train_policy": "median of complete train cycles; fault day not consulted",
        "nodes": {},
    }
    for node in NODES:
        mats = []
        for uid, curve in curves.items():
            if uid not in idx.index:
                continue
            r = idx.loc[uid]
            if isinstance(r, pd.DataFrame):
                r = r.iloc[0]
            if str(r["node_id"]) != node:
                continue
            if str(r["split"]) != "train":
                continue
            mats.append(curve)
        if not mats:
            templates["nodes"][node] = {"n_train_curves": 0}
            continue
        M = np.vstack(mats)
        med = np.nanmedian(M, axis=0)
        mad = np.nanmedian(np.abs(M - med), axis=0)
        # Robust scale ≈ 1.4826 * MAD for Gaussian; keep raw MAD too.
        templates["nodes"][node] = {
            "label": NODE_LABEL[node],
            "n_train_curves": int(len(mats)),
            "median_dT_F": np.round(med, 5).tolist(),
            "mad_dT_F": np.round(mad, 5).tolist(),
            "median_peak_F": round(float(np.nanmax(med)), 4),
            "t_peak_s": round(float(GRID[int(np.nanargmax(med))]), 2),
        }
    return templates


def rms_distance(curve: np.ndarray, template: np.ndarray) -> float:
    mask = np.isfinite(curve) & np.isfinite(template)
    if mask.sum() < MIN_POINTS:
        return float("nan")
    err = curve[mask] - template[mask]
    return float(np.sqrt(np.mean(err * err)))


def score_all(
    curves: dict[str, np.ndarray],
    index: pd.DataFrame,
    templates: dict[str, Any],
) -> pd.DataFrame:
    idx = index.set_index("cycle_uid")
    tmpl = {
        node: np.asarray(templates["nodes"][node]["median_dT_F"], dtype=float)
        for node in NODES
        if templates["nodes"].get(node, {}).get("n_train_curves", 0) > 0
    }
    rows: list[dict[str, Any]] = []
    for uid, curve in curves.items():
        if uid not in idx.index:
            continue
        r = idx.loc[uid]
        if isinstance(r, pd.DataFrame):
            r = r.iloc[0]
        node = str(r["node_id"])
        if node not in tmpl:
            continue
        rms = rms_distance(curve, tmpl[node])
        # Also peak of this curve for context.
        peak = float(np.nanmax(curve)) if np.isfinite(curve).any() else float("nan")
        t_peak = (
            float(GRID[int(np.nanargmax(curve))])
            if np.isfinite(curve).any()
            else float("nan")
        )
        rows.append(
            {
                "cycle_uid": uid,
                "node_id": node,
                "split": str(r["split"]),
                "impulse_date": str(r["impulse_date"]),
                "heater_on_server_time": r["heater_on_server_time"],
                "rms_to_train_template_F": round(rms, 5) if np.isfinite(rms) else np.nan,
                "curve_peak_dT_F": round(peak, 5) if np.isfinite(peak) else np.nan,
                "curve_t_peak_s": round(t_peak, 2) if np.isfinite(t_peak) else np.nan,
                "index_peak_dT_F": float(r["peak_dT_F"]),
            }
        )
    return pd.DataFrame.from_records(rows)


def write_markdown(
    path: Path,
    templates: dict[str, Any],
    scores: pd.DataFrame,
    *,
    data_commit: str | None,
    integrity_commit: str | None,
    generated_utc: str,
) -> None:
    lines: list[str] = []
    lines.append("# Byrne 417 — shape score (Workstream H)")
    lines.append("")
    lines.append(f"Generated (UTC): `{generated_utc}`")
    if data_commit:
        lines.append(f"plant-sensor-data commit: `{data_commit}`")
    if integrity_commit:
        lines.append(f"plant-sensor-byrne-integrity commit: `{integrity_commit}`")
    lines.append("")
    lines.append(
        "Each complete heat pulse is compared to that sensor’s **usual early shape** "
        "(median temperature-rise curve over 0–60 s, learned only from the training "
        "calendar). The score is RMS difference in °F — smaller means closer to usual."
    )
    lines.append("")
    lines.append("Blind-safe: templates use `split=train` only; fault day not consulted.")
    lines.append("")
    lines.append("## Templates (train)")
    lines.append("")
    lines.append(
        "| Sensor | Train pulses in template | Template peak rise (°F) | Time of template peak (s) |"
    )
    lines.append(
        "|--------|--------------------------|-------------------------|---------------------------|"
    )
    for node in NODES:
        n = templates["nodes"][node]
        if n.get("n_train_curves", 0) == 0:
            continue
        lines.append(
            f"| {n['label']} | {n['n_train_curves']} | {n['median_peak_F']:.3f} | "
            f"{n['t_peak_s']:.1f} |"
        )
    lines.append("")
    lines.append("## Score summary (RMS to train template, °F)")
    lines.append("")
    lines.append(
        "| Sensor | n scored | Train median RMS | Train p95 RMS | "
        "Holdout median RMS | Holdout p95 RMS |"
    )
    lines.append(
        "|--------|----------|------------------|---------------|"
        "--------------------|------------------|"
    )
    for node in NODES:
        g = scores.loc[scores["node_id"] == node]
        if g.empty:
            continue
        tr = g.loc[g["split"] == "train", "rms_to_train_template_F"]
        ho = g.loc[g["split"] == "holdout", "rms_to_train_template_F"]
        lines.append(
            f"| {NODE_LABEL[node]} | {len(g)} | "
            f"{tr.median():.4f} | {tr.quantile(0.95):.4f} | "
            f"{ho.median():.4f} | {ho.quantile(0.95):.4f} |"
        )
    lines.append("")
    lines.append("## Notes")
    lines.append("")
    lines.append(
        "- Sensor 10’s template peak is tiny; high relative RMS is expected and not "
        "very informative until coupling is fixed."
    )
    lines.append(
        "- A slow rise in RMS may mean aging or season; a sudden step is more like a "
        "disturbance. Thresholds for alarms are not frozen in this step."
    )
    lines.append("")
    path.write_text("\n".join(lines) + "\n")


def main() -> int:
    raw = os.environ.get("DATA_ROOT")
    if not raw or not Path(raw).is_dir():
        print("Set DATA_ROOT to plant-sensor-data/.../raw", file=sys.stderr)
        return 1
    raw_dir = Path(raw).resolve()
    campaign, derived, index_path = campaign_paths(raw_dir)
    data_repo = campaign.parents[1]
    integrity_repo = Path(__file__).resolve().parents[1]
    hygiene = load_hygiene()

    print("Loading impulse index…")
    index = pd.read_csv(index_path)
    index["heater_on_server_time"] = pd.to_datetime(
        index["heater_on_server_time"], utc=True, errors="coerce"
    )

    print("Loading and cleaning raw CSVs (reuse hygiene)…")
    all_rows, stats = hygiene.load_raw_frames(raw_dir)
    clean = hygiene.apply_hygiene(all_rows, stats)
    # Drop commissioning cycles using index membership (science index already filtered).
    science_uids = set(index["cycle_uid"].astype(str))
    clean = clean.loc[clean["cycle_uid"].astype(str).isin(science_uids)].copy()
    print(f"  clean rows in science cycles: {len(clean):,}")

    print("Extracting 0–60 s rise curves…")
    curves = extract_curves(clean, index)
    print(f"  curves: {len(curves):,}")

    print("Building train median templates…")
    templates = build_templates(curves, index)
    for node in NODES:
        n = templates["nodes"][node]
        print(
            f"  {n.get('label', node)}: n_train={n.get('n_train_curves', 0)} "
            f"peak={n.get('median_peak_F', float('nan'))}"
        )

    print("Scoring all curves…")
    scores = score_all(curves, index, templates)
    scores = scores.sort_values(["node_id", "heater_on_server_time"])

    generated_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    data_commit = git_short(data_repo)
    integrity_commit = git_short(integrity_repo)
    templates["generated_utc"] = generated_utc
    templates["data_commit"] = data_commit
    templates["integrity_commit"] = integrity_commit

    tmpl_path = derived / "shape_templates.json"
    scores_path = derived / "shape_scores.csv"
    md_path = derived / "shape_score.md"
    tmpl_path.write_text(json.dumps(templates, indent=2) + "\n")
    scores.to_csv(scores_path, index=False)
    write_markdown(
        md_path,
        templates,
        scores,
        data_commit=data_commit,
        integrity_commit=integrity_commit,
        generated_utc=generated_utc,
    )
    print(f"Wrote {tmpl_path}")
    print(f"Wrote {scores_path} ({len(scores)} rows)")
    print(f"Wrote {md_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
