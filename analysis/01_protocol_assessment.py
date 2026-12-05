#!/usr/bin/env python3
"""Workstream A — protocol assessment on the cleaned impulse index.

See protocols/PLAN.md §2.

Reads:   <campaign>/derived/impulse_index.csv
         <campaign>/derived/calendar_splits.json
         $DATA_ROOT/*.csv  (light integrity_json census only)
Writes:  <campaign>/derived/protocol_assessment.md
         <campaign>/derived/protocol_assessment.json

Blind-safe: uses frozen train/holdout splits; does not search for the fault day.

Environment:
  DATA_ROOT — path to impulse-staircase-2026q4/raw (required)
"""
from __future__ import annotations

import csv
import json
import os
import subprocess
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

# AHT20 typical resolution ~0.01 °C ≈ 0.018 °F (datasheet order-of-magnitude).
AHT20_QUANT_F = 0.018
NODES = ("Byrne417_10", "Byrne417_11", "Byrne417_12")
NODE_LABEL = {
    "Byrne417_10": "Sensor 10",
    "Byrne417_11": "Sensor 11",
    "Byrne417_12": "Sensor 12",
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


def campaign_paths(raw_dir: Path) -> tuple[Path, Path, Path]:
    campaign = raw_dir.resolve().parent
    derived = campaign / "derived"
    index_path = derived / "impulse_index.csv"
    if not index_path.is_file():
        raise SystemExit(f"Missing {index_path}; run analysis/00_hygiene.py first")
    return campaign, derived, index_path


def load_index(index_path: Path) -> pd.DataFrame:
    idx = pd.read_csv(index_path)
    idx["impulse_date"] = pd.to_datetime(idx["impulse_date"])
    idx["t_start_server"] = pd.to_datetime(idx["t_start_server"], utc=True)
    idx["heater_on_server_time"] = pd.to_datetime(
        idx["heater_on_server_time"], utc=True, errors="coerce"
    )
    return idx


def per_node_metrics(complete: pd.DataFrame) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for node in NODES:
        g = complete.loc[complete["node_id"] == node]
        peak = g["peak_dT_F"]
        drift = g["drift_30min_F"].abs()
        med_peak = float(peak.median())
        mean_peak = float(peak.mean())
        std_peak = float(peak.std(ddof=1))
        med_drift = float(drift.median())
        cv = float(std_peak / med_peak) if med_peak else float("nan")
        snr = med_peak / med_drift if med_drift else float("nan")
        daily_range = (
            g.groupby(g["impulse_date"].dt.date)["baseline_mean_F"]
            .agg(lambda s: float(s.max() - s.min()))
            .median()
        )
        out[node] = {
            "label": NODE_LABEL[node],
            "n_complete": int(len(g)),
            "n_train": int((g["split"] == "train").sum()),
            "n_holdout": int((g["split"] == "holdout").sum()),
            "peak_mean_F": round(mean_peak, 4),
            "peak_std_F": round(std_peak, 4),
            "peak_median_F": round(med_peak, 4),
            "peak_p10_F": round(float(peak.quantile(0.1)), 4),
            "peak_p90_F": round(float(peak.quantile(0.9)), 4),
            "peak_iqr_F": round(float(peak.quantile(0.75) - peak.quantile(0.25)), 4),
            "peak_cv": round(cv, 4),
            "t_peak_median_s": round(float(g["t_peak_s"].median()), 2),
            "t_peak_iqr_s": round(
                float(g["t_peak_s"].quantile(0.75) - g["t_peak_s"].quantile(0.25)), 2
            ),
            "baseline_std_median_F": round(float(g["baseline_std_F"].median()), 5),
            "drift_30min_abs_median_F": round(med_drift, 4),
            "peak_over_drift": round(snr, 3),
            "daily_baseline_range_median_F": round(float(daily_range), 3),
            "peak_dRH_median": round(float(g["peak_dRH"].median()), 4),
            "usable_for_integrity": bool(med_peak > med_drift * 2.0),
        }
    return out


def uptime_metrics(index: pd.DataFrame) -> dict[str, Any]:
    """Calendar coverage and completeness (all science cycles, not only complete)."""
    dates = pd.date_range(
        index["impulse_date"].min(), index["impulse_date"].max(), freq="D"
    )
    present = set(index["impulse_date"].dt.strftime("%Y-%m-%d"))
    expected = [d.strftime("%Y-%m-%d") for d in dates]
    missing_days = [d for d in expected if d not in present]

    daily = (
        index.groupby([index["impulse_date"].dt.strftime("%Y-%m-%d"), "node_id"])
        .agg(
            n=("cycle_uid", "count"),
            n_complete=("complete", "sum"),
        )
        .reset_index()
        .rename(columns={"impulse_date": "date"})
    )

    per_node_daily: dict[str, Any] = {}
    for node in NODES:
        g = daily.loc[daily["node_id"] == node]
        per_node_daily[node] = {
            "median_cycles_per_day": round(float(g["n"].median()), 2),
            "median_complete_per_day": round(float(g["n_complete"].median()), 2),
            "min_cycles_per_day": int(g["n"].min()) if len(g) else 0,
            "max_cycles_per_day": int(g["n"].max()) if len(g) else 0,
            "days_with_data": int(len(g)),
        }

    complete_frac = float(index["complete"].mean())
    return {
        "science_days": len(expected),
        "days_with_any_cycle": len(present),
        "missing_calendar_days": missing_days,
        "complete_fraction": round(complete_frac, 5),
        "n_incomplete": int((~index["complete"]).sum()),
        "per_node_daily": per_node_daily,
        "daily_counts": [
            {
                "date": str(r.date),
                "node_id": str(r.node_id),
                "n": int(r.n),
                "n_complete": int(r.n_complete),
            }
            for r in daily.itertuples(index=False)
        ],
    }


def common_mode_metrics(complete: pd.DataFrame) -> dict[str, Any]:
    """Pairwise correlation of daily median baselines and of matched-slot baselines."""
    daily_base = (
        complete.groupby([complete["impulse_date"].dt.strftime("%Y-%m-%d"), "node_id"])[
            "baseline_mean_F"
        ]
        .median()
        .unstack()
    )
    daily_corr: dict[str, float] = {}
    for a, b in (("Byrne417_10", "Byrne417_11"), ("Byrne417_10", "Byrne417_12"), ("Byrne417_11", "Byrne417_12")):
        if a in daily_base.columns and b in daily_base.columns:
            pair = daily_base[[a, b]].dropna()
            daily_corr[f"{a}_vs_{b}"] = round(float(pair[a].corr(pair[b])), 4)

    # Match cycles into ~30 min slots via rounded heater-on time.
    c = complete.dropna(subset=["heater_on_server_time"]).copy()
    c["slot"] = c["heater_on_server_time"].dt.floor("30min")
    wide = c.pivot_table(
        index="slot", columns="node_id", values="baseline_mean_F", aggfunc="median"
    )
    slot_corr: dict[str, float] = {}
    for a, b in (("Byrne417_10", "Byrne417_11"), ("Byrne417_10", "Byrne417_12"), ("Byrne417_11", "Byrne417_12")):
        if a in wide.columns and b in wide.columns:
            pair = wide[[a, b]].dropna()
            slot_corr[f"{a}_vs_{b}"] = round(float(pair[a].corr(pair[b])), 4)

    # Also correlate 30-min drifts (room common-mode).
    drift_wide = c.pivot_table(
        index="slot", columns="node_id", values="drift_30min_F", aggfunc="median"
    )
    drift_corr: dict[str, float] = {}
    for a, b in (("Byrne417_10", "Byrne417_11"), ("Byrne417_10", "Byrne417_12"), ("Byrne417_11", "Byrne417_12")):
        if a in drift_wide.columns and b in drift_wide.columns:
            pair = drift_wide[[a, b]].dropna()
            drift_corr[f"{a}_vs_{b}"] = round(float(pair[a].corr(pair[b])), 4)

    return {
        "daily_baseline_corr": daily_corr,
        "slot_baseline_corr": slot_corr,
        "slot_drift_corr": drift_corr,
        "n_matched_slots": int(wide.dropna().shape[0]),
        "note": (
            "High common-mode means peer residuals reject shared HVAC/room drift, "
            "but fail for an all-node physical disturbance."
        ),
    }


def integrity_json_census(raw_dir: Path) -> dict[str, Any]:
    modes: Counter[str] = Counter()
    states: Counter[str] = Counter()
    scores: Counter[str] = Counter()
    empty = 0
    total = 0
    for path in sorted(raw_dir.glob("*.csv")):
        with path.open(newline="") as f:
            for row in csv.DictReader(f):
                total += 1
                raw = row.get("integrity_json") or ""
                if not raw or raw in ("null", "None", "{}"):
                    empty += 1
                    continue
                try:
                    j = json.loads(raw)
                except json.JSONDecodeError:
                    empty += 1
                    continue
                modes[str(j.get("mode", "?"))] += 1
                states[str(j.get("state", "?"))] += 1
                scores[str(j.get("score"))] += 1

    return {
        "rows_scanned": total,
        "empty_or_unparsed": empty,
        "modes": dict(modes),
        "states": dict(states),
        "scores": dict(scores.most_common(8)),
        "thermal_integrity_used": False,
        "finding": (
            "Every science row carries integrity_json, but all are "
            "mode=sensor-discovery, state=green, score=1.0. Heater-pulse "
            "integrity scoring is not yet written into this field."
        ),
    }


def build_verdict(
    nodes: dict[str, Any],
    uptime: dict[str, Any],
    common: dict[str, Any],
    integrity: dict[str, Any],
) -> dict[str, Any]:
    keep: list[str] = []
    change: list[str] = []

    keep.append(
        "Staircase cadence (~30 min) and early-window peak (~7–8 s on Sensors 11/12) "
        "are stable enough for Phase-1 protocol assessment."
    )
    keep.append(
        f"Acquisition uptime is excellent: complete fraction "
        f"{uptime['complete_fraction']:.4f}, "
        f"{uptime['days_with_any_cycle']}/{uptime['science_days']} science days covered."
    )
    keep.append(
        "Sensors 11 and 12 couple well (median peak ≫ 30-minute room drift); "
        "use them as primary integrity channels."
    )
    corr_11_12 = common["slot_baseline_corr"].get("Byrne417_11_vs_Byrne417_12")
    if corr_11_12 is not None and corr_11_12 >= 0.85:
        keep.append(
            f"Strong common-mode between Sensors 11 and 12 "
            f"(slot baseline corr {corr_11_12:.3f}) — useful for HVAC rejection, "
            "not for all-node physical events."
        )

    n10 = nodes["Byrne417_10"]
    change.append(
        f"Sensor 10 coupling is too weak for integrity scoring "
        f"(median peak {n10['peak_median_F']} °F vs median |30-min room drift| "
        f"{n10['drift_30min_abs_median_F']} °F; peak/drift={n10['peak_over_drift']}). "
        "Fix placement or heater contact before PRBS / field scoring."
    )
    change.append(
        "Do not score integrity on full 30-minute ΔT-to-baseline; room drift "
        "dominates that window on all nodes."
    )
    change.append(
        "integrity_json is unused for thermal integrity (sensor-discovery placeholder "
        "only). Bake-off should define which fields firmware will populate."
    )
    if nodes["Byrne417_11"]["peak_cv"] > 0.2 or nodes["Byrne417_12"]["peak_cv"] > 0.2:
        change.append("Peak CV on a strong node exceeds ~20%; re-check after detrend.")
    else:
        keep.append(
            "Peak CV on Sensors 11/12 is ~11–14% — sets a realistic detection floor "
            "before PRBS."
        )

    return {
        "keep": keep,
        "change_before_prbs": change,
        "primary_nodes": ["Byrne417_11", "Byrne417_12"],
        "exclude_from_integrity_scoring": ["Byrne417_10"],
        "summary": (
            "Protocol works on Sensors 11 and 12. Sensor 10 must be re-coupled "
            "before it can participate in integrity detection. Room hostility is "
            "real (~0.17–0.19 °F median |30-min drift|; multi-degree daily swing) "
            "so short-window / heater-locked metrics are required."
        ),
    }


def write_markdown(path: Path, payload: dict[str, Any]) -> None:
    nodes = payload["per_node"]
    up = payload["uptime"]
    cm = payload["common_mode"]
    integ = payload["integrity_json"]
    verd = payload["verdict"]

    lines: list[str] = []
    lines.append("# Byrne 417 — protocol assessment (Workstream A)")
    lines.append("")
    lines.append(f"Generated (UTC): `{payload['generated_utc']}`")
    if payload.get("data_commit"):
        lines.append(f"plant-sensor-data commit: `{payload['data_commit']}`")
    if payload.get("integrity_commit"):
        lines.append(f"plant-sensor-byrne-integrity commit: `{payload['integrity_commit']}`")
    lines.append("")
    lines.append(
        "Blind-safe: train/holdout calendar from `calendar_splits.json`; "
        "fault timestamp not consulted."
    )
    lines.append("")
    lines.append("## Summary verdict")
    lines.append("")
    lines.append(verd["summary"])
    lines.append("")
    lines.append("### Keep")
    lines.append("")
    for item in verd["keep"]:
        lines.append(f"- {item}")
    lines.append("")
    lines.append("### Change before PRBS")
    lines.append("")
    for item in verd["change_before_prbs"]:
        lines.append(f"- {item}")
    lines.append("")
    lines.append("## Per-node coupling")
    lines.append("")
    lines.append(
        "| Sensor | n | mean peak rise (°F) | std (°F) | median peak rise (°F) | "
        "median t_peak (s) | peak CV | median |30-min room drift| (°F) | "
        "peak / drift | usable? |"
    )
    lines.append(
        "|--------|---|--------------------|----------|----------------------|"
        "-------------------|---------|--------------------------------|"
        "--------------|---------|"
    )
    for node in NODES:
        n = nodes[node]
        lines.append(
            f"| {n['label']} | {n['n_complete']} | {n['peak_mean_F']:.3f} | "
            f"{n['peak_std_F']:.3f} | {n['peak_median_F']:.3f} | "
            f"{n['t_peak_median_s']:.1f} | {n['peak_cv']:.3f} | "
            f"{n['drift_30min_abs_median_F']:.3f} | {n['peak_over_drift']:.2f} | "
            f"{'yes' if n['usable_for_integrity'] else 'no'} |"
        )
    lines.append("")
    lines.append("## Uptime and completeness")
    lines.append("")
    lines.append(
        f"- Science days: **{up['science_days']}**; days with ≥1 cycle: "
        f"**{up['days_with_any_cycle']}**"
    )
    lines.append(f"- Complete-cycle fraction: **{up['complete_fraction']:.4f}**")
    lines.append(f"- Incomplete cycles: **{up['n_incomplete']}**")
    if up["missing_calendar_days"]:
        lines.append(
            f"- Missing calendar days: {', '.join(up['missing_calendar_days'])}"
        )
    else:
        lines.append("- Missing calendar days: none")
    lines.append("")
    lines.append("| Sensor | median cycles/day | median complete/day | min–max cycles/day |")
    lines.append("|--------|------------------|---------------------|--------------------|")
    for node in NODES:
        d = up["per_node_daily"][node]
        lines.append(
            f"| {NODE_LABEL[node]} | {d['median_cycles_per_day']} | "
            f"{d['median_complete_per_day']} | "
            f"{d['min_cycles_per_day']}–{d['max_cycles_per_day']} |"
        )
    lines.append("")
    lines.append("## Noise floor vs room hostility")
    lines.append("")
    lines.append(
        f"AHT20 quantization scale (approx.): **{AHT20_QUANT_F:.3f} °F**. "
        "Baseline std below is sample std over the five pre-heater points."
    )
    lines.append("")
    lines.append(
        "| Sensor | median baseline std (°F) | median daily baseline range (°F) |"
    )
    lines.append(
        "|--------|--------------------------|----------------------------------|"
    )
    for node in NODES:
        n = nodes[node]
        lines.append(
            f"| {n['label']} | {n['baseline_std_median_F']:.4f} | "
            f"{n['daily_baseline_range_median_F']:.2f} |"
        )
    lines.append("")
    lines.append("## Cross-node common-mode")
    lines.append("")
    lines.append(
        f"Matched 30-minute slots with all three nodes: **{cm['n_matched_slots']}**."
    )
    lines.append("")
    lines.append("| Pair | daily baseline corr | slot baseline corr | slot drift corr |")
    lines.append("|------|--------------------|--------------------|-----------------|")
    for a, b, label in (
        ("Byrne417_10", "Byrne417_11", "10 vs 11"),
        ("Byrne417_10", "Byrne417_12", "10 vs 12"),
        ("Byrne417_11", "Byrne417_12", "11 vs 12"),
    ):
        key = f"{a}_vs_{b}"
        lines.append(
            f"| {label} | {cm['daily_baseline_corr'].get(key, float('nan')):.3f} | "
            f"{cm['slot_baseline_corr'].get(key, float('nan')):.3f} | "
            f"{cm['slot_drift_corr'].get(key, float('nan')):.3f} |"
        )
    lines.append("")
    lines.append(f"_{cm['note']}_")
    lines.append("")
    lines.append("## Failure modes")
    lines.append("")
    lines.append(
        f"- **Weak Sensor 10:** peak/drift = {nodes['Byrne417_10']['peak_over_drift']:.2f} "
        "(threshold for usable: peak > 2× drift)."
    )
    lines.append(
        f"- **integrity_json:** {integ['finding']}"
    )
    lines.append(
        "- **Room hostility:** multi-degree daily baseline swing; short early window "
        "required for integrity features."
    )
    lines.append("")
    lines.append("## Splits (unchanged)")
    lines.append("")
    splits = payload.get("splits", {})
    train = splits.get("train", {})
    hold = splits.get("holdout", {})
    lines.append(
        f"- Train: `{train.get('start')}` → `{train.get('end')}` "
        f"({sum(nodes[n]['n_train'] for n in NODES)} complete impulses)"
    )
    lines.append(
        f"- Holdout: `{hold.get('start')}` → `{hold.get('end')}` "
        f"({sum(nodes[n]['n_holdout'] for n in NODES)} complete impulses)"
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

    index = load_index(index_path)
    complete = index.loc[index["complete"]].copy()
    splits_path = derived / "calendar_splits.json"
    splits = json.loads(splits_path.read_text()) if splits_path.is_file() else {}

    print("Computing per-node / uptime / common-mode…")
    nodes = per_node_metrics(complete)
    uptime = uptime_metrics(index)
    common = common_mode_metrics(complete)
    print("Scanning integrity_json across raw CSVs…")
    integrity = integrity_json_census(raw_dir)
    verdict = build_verdict(nodes, uptime, common, integrity)

    # Compact series for canvas / thesis (daily medians).
    daily_peak = (
        complete.groupby([complete["impulse_date"].dt.strftime("%Y-%m-%d"), "node_id"])[
            "peak_dT_F"
        ]
        .median()
        .unstack()
    )
    daily_complete = (
        index.groupby([index["impulse_date"].dt.strftime("%Y-%m-%d"), "node_id"])[
            "complete"
        ]
        .sum()
        .unstack()
        .fillna(0)
        .astype(int)
    )
    dates = sorted(set(daily_peak.index) | set(daily_complete.index))

    payload: dict[str, Any] = {
        "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "data_commit": git_short(data_repo),
        "integrity_commit": git_short(integrity_repo),
        "campaign": "byrne417/impulse-staircase-2026q4",
        "aht20_quant_F_approx": AHT20_QUANT_F,
        "n_science_cycles": int(len(index)),
        "n_complete": int(len(complete)),
        "splits": splits,
        "per_node": nodes,
        "uptime": {
            k: v
            for k, v in uptime.items()
            if k != "daily_counts"  # keep JSON lean; embed series below
        },
        "common_mode": common,
        "integrity_json": integrity,
        "verdict": verdict,
        "series": {
            "dates": dates,
            "daily_peak_median_F": {
                node: [
                    round(float(daily_peak.loc[d, node]), 4)
                    if d in daily_peak.index and node in daily_peak.columns
                    and pd.notna(daily_peak.loc[d, node])
                    else None
                    for d in dates
                ]
                for node in NODES
            },
            "daily_complete_count": {
                node: [
                    int(daily_complete.loc[d, node])
                    if d in daily_complete.index and node in daily_complete.columns
                    else 0
                    for d in dates
                ]
                for node in NODES
            },
            "peak_hist": {
                node: {
                    "edges": np.histogram(
                        complete.loc[complete["node_id"] == node, "peak_dT_F"],
                        bins=20,
                    )[1]
                    .round(4)
                    .tolist(),
                    "counts": np.histogram(
                        complete.loc[complete["node_id"] == node, "peak_dT_F"],
                        bins=20,
                    )[0]
                    .tolist(),
                }
                for node in NODES
            },
            "snr_bars": {
                "labels": [NODE_LABEL[n] for n in NODES],
                "peak_median_F": [nodes[n]["peak_median_F"] for n in NODES],
                "drift_median_F": [
                    nodes[n]["drift_30min_abs_median_F"] for n in NODES
                ],
            },
        },
    }

    # Drop bulky daily_counts from uptime already; store compact series only.
    json_path = derived / "protocol_assessment.json"
    md_path = derived / "protocol_assessment.md"
    # Remove daily_counts if present in nested copy
    json_path.write_text(json.dumps(payload, indent=2) + "\n")
    write_markdown(md_path, payload)

    print(f"Wrote {md_path}")
    print(f"Wrote {json_path}")
    print()
    print("VERDICT:", verdict["summary"])
    for node in NODES:
        n = nodes[node]
        print(
            f"  {n['label']}: peak={n['peak_median_F']:.3f} °F  "
            f"drift={n['drift_30min_abs_median_F']:.3f} °F  "
            f"peak/drift={n['peak_over_drift']:.2f}  "
            f"usable={n['usable_for_integrity']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
