#!/usr/bin/env python3
"""Build a cleaned per-impulse index from DATA_ROOT daily CSVs.

See protocols/PLAN.md §1.

Reads:   $DATA_ROOT/*.csv  (plant-sensor-data/.../impulse-staircase-2026q4/raw)
Writes:  <campaign>/derived/impulse_index.csv
         <campaign>/derived/calendar_splits.json
         <campaign>/derived/QC.md

Science filter: pico-sensors-0.97 only (Oct 12–13 commissioning segregated in QC).
Cycle identity: cycle_uid (impulse_id alone is reused after Pico reboots).
Dedup key: (cycle_uid, impulse_t_s) — keep earliest server_timestamp.
"""
from __future__ import annotations

import json
import os
import sys
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

FIRMWARE_SCIENCE = "pico-sensors-0.97"
EARLY_PEAK_WINDOW_S = 20.0
COMPLETE_TMAX_S = 1800.0
BASELINE_N_EXPECTED = 5
COMMISSIONING_DAYS = (date(2026, 10, 12), date(2026, 10, 13))

# Calendar freeze for FAR / threshold work — fault day NOT consulted.
# Oct 14–15 ran in a different coupling regime (abrupt all-node change ~15:00 UTC
# Oct 15); kept as "settling" so templates and thresholds learn only the steady state.
TRAIN_START = date(2026, 10, 16)
TRAIN_END = date(2026, 11, 14)  # inclusive
HOLDOUT_START = date(2026, 11, 15)


@dataclass
class QcStats:
    rows_raw: int = 0
    rows_science_fw: int = 0
    rows_commissioning_calendar: int = 0
    rows_other_fw: int = 0
    rows_missing_temp: int = 0
    rows_missing_impulse: int = 0
    rows_after_drop_missing: int = 0
    dup_extra_rows: int = 0
    rows_clean: int = 0
    impulses_dropped_commissioning: int = 0


def campaign_dir_from_raw(raw: Path) -> Path:
    """raw/ → campaign root (sibling of raw/)."""
    return raw.resolve().parent


def load_raw_frames(raw_dir: Path) -> tuple[pd.DataFrame, QcStats]:
    stats = QcStats()
    pieces: list[pd.DataFrame] = []

    paths = sorted(raw_dir.glob("*.csv"))
    if not paths:
        raise FileNotFoundError(f"No CSV files in {raw_dir}")

    for path in paths:
        df = pd.read_csv(path)
        stats.rows_raw += len(df)

        readings = df["readings_json"].map(json.loads)
        out = pd.DataFrame(
            {
                "server_timestamp": pd.to_datetime(
                    df["server_timestamp"], utc=True, format="ISO8601"
                ),
                "node_id": df["node_id"].astype(str),
                "firmware_version": df["firmware_version"].astype(str),
                "temperature_F": readings.map(
                    lambda r: r.get("temperature_F", np.nan)
                ),
                "humidity_percent": readings.map(
                    lambda r: r.get("humidity_percent", np.nan)
                ),
                "heater_on": readings.map(lambda r: r.get("heater_on", np.nan)),
                "impulse_id": readings.map(lambda r: r.get("impulse_id", np.nan)),
                "impulse_t_s": readings.map(lambda r: r.get("impulse_t_s", np.nan)),
                "impulse_phase": readings.map(lambda r: r.get("impulse_phase")),
                "source_file": path.name,
            }
        )
        pieces.append(out)

    all_rows = pd.concat(pieces, ignore_index=True)
    return all_rows, stats


def assign_cycle_uid(sci: pd.DataFrame) -> pd.DataFrame:
    """Split reused firmware impulse_id values into distinct physical cycles.

    Nodes reboot and restart the impulse counter. Deduping or grouping on
    (node_id, impulse_id) alone merges unrelated cycles. A new cycle starts
    when impulse_id changes or impulse_t_s rewinds while sorted by receive time.
    """
    sci = sci.sort_values(["node_id", "server_timestamp"], kind="mergesort").copy()
    cycle_uids: list[str] = []
    counters: dict[str, int] = {}
    prev_id: dict[str, int | None] = {}
    prev_t: dict[str, float | None] = {}

    for node, iid, t in zip(
        sci["node_id"].to_numpy(),
        sci["impulse_id"].to_numpy(),
        sci["impulse_t_s"].to_numpy(),
        strict=True,
    ):
        iid_i = int(iid)
        t_f = float(t)
        new_cycle = False
        if node not in counters:
            counters[node] = 0
            new_cycle = True
        elif iid_i != prev_id[node]:
            new_cycle = True
        elif prev_t[node] is not None and t_f < float(prev_t[node]) - 1.0:
            # Same firmware id after a counter reset (or corrupt reorder).
            new_cycle = True

        if new_cycle:
            counters[node] += 1
        cycle_uids.append(f"{node}-{counters[node]:05d}")
        prev_id[node] = iid_i
        prev_t[node] = t_f

    sci["cycle_uid"] = cycle_uids
    return sci


def apply_hygiene(all_rows: pd.DataFrame, stats: QcStats) -> pd.DataFrame:
    fw = all_rows["firmware_version"]
    stats.rows_science_fw = int((fw == FIRMWARE_SCIENCE).sum())
    sample_day = all_rows["server_timestamp"].dt.tz_convert("UTC").dt.date
    stats.rows_commissioning_calendar = int(sample_day.isin(COMMISSIONING_DAYS).sum())
    stats.rows_other_fw = int((fw != FIRMWARE_SCIENCE).sum())

    # Keep all 0.97 samples through dedup; drop commissioning *impulses* after index build
    # so cycles that start late on Oct 13 are not half-truncated.
    sci = all_rows.loc[fw == FIRMWARE_SCIENCE].copy()

    miss_temp = sci["temperature_F"].isna()
    miss_imp = sci["impulse_id"].isna() | sci["impulse_t_s"].isna()
    stats.rows_missing_temp = int(miss_temp.sum())
    stats.rows_missing_impulse = int(miss_imp.sum())
    sci = sci.loc[~miss_temp & ~miss_imp].copy()
    stats.rows_after_drop_missing = len(sci)

    sci["impulse_id"] = sci["impulse_id"].astype(np.int64)
    sci["impulse_t_s"] = sci["impulse_t_s"].astype(float)
    sci["heater_on"] = pd.to_numeric(sci["heater_on"], errors="coerce")

    # Cycle identity first — firmware impulse_id is reused after reboots.
    sci = assign_cycle_uid(sci)

    # Dedup within a physical cycle only (keep earliest server receive time).
    sci = sci.sort_values(
        ["cycle_uid", "impulse_t_s", "server_timestamp"],
        kind="mergesort",
    )
    before = len(sci)
    sci = sci.drop_duplicates(subset=["cycle_uid", "impulse_t_s"], keep="first")
    stats.dup_extra_rows = before - len(sci)
    stats.rows_clean = len(sci)
    return sci.reset_index(drop=True)


def drop_commissioning_impulses(
    index: pd.DataFrame, stats: QcStats
) -> pd.DataFrame:
    """Remove impulses whose first sample falls on Oct 12–13."""
    dates = pd.to_datetime(index["impulse_date"]).dt.date
    keep = ~dates.isin(COMMISSIONING_DAYS)
    stats.impulses_dropped_commissioning = int((~keep).sum())
    return index.loc[keep].reset_index(drop=True)


def _peak_features(
    t: np.ndarray,
    y: np.ndarray,
    rh: np.ndarray,
    baseline_mean: float,
    baseline_rh: float,
    window_s: float = EARLY_PEAK_WINDOW_S,
) -> dict[str, float]:
    early = (t >= 0.0) & (t <= window_s)
    if not np.any(early):
        return {
            "peak_dT_F": np.nan,
            "t_peak_s": np.nan,
            "peak_dRH": np.nan,
            "t_peak_RH_s": np.nan,
        }
    dT = y[early] - baseline_mean
    i = int(np.nanargmax(dT))
    t_e = t[early]
    rh_e = rh[early]
    dRH = rh_e - baseline_rh
    # Heater-locked RH often falls; report most-negative early ΔRH.
    j = int(np.nanargmin(dRH)) if np.any(np.isfinite(dRH)) else 0
    return {
        "peak_dT_F": float(dT[i]),
        "t_peak_s": float(t_e[i]),
        "peak_dRH": float(dRH[j]) if np.isfinite(dRH[j]) else np.nan,
        "t_peak_RH_s": float(t_e[j]) if np.isfinite(dRH[j]) else np.nan,
    }


def build_impulse_index(clean: pd.DataFrame) -> pd.DataFrame:
    records: list[dict[str, Any]] = []

    grouped = clean.groupby("cycle_uid", sort=True)
    for cycle_uid, g in grouped:
        g = g.sort_values("impulse_t_s")
        node_id = str(g["node_id"].iloc[0])
        impulse_id = int(g["impulse_id"].iloc[0])
        t = g["impulse_t_s"].to_numpy(dtype=float)
        y = g["temperature_F"].to_numpy(dtype=float)
        rh = g["humidity_percent"].to_numpy(dtype=float)
        heater = g["heater_on"].to_numpy(dtype=float)
        phase = g["impulse_phase"].to_numpy()
        ts = g["server_timestamp"]

        baseline_mask = (phase == "baseline") | (t <= 0.0)
        if np.any(baseline_mask):
            baseline_mean = float(np.nanmean(y[baseline_mask]))
            baseline_std = float(np.nanstd(y[baseline_mask], ddof=1)) if baseline_mask.sum() > 1 else 0.0
            baseline_rh = float(np.nanmean(rh[baseline_mask]))
            n_baseline = int(baseline_mask.sum())
        else:
            baseline_mean = np.nan
            baseline_std = np.nan
            baseline_rh = np.nan
            n_baseline = 0

        peaks = _peak_features(t, y, rh, baseline_mean, baseline_rh)

        # Drift proxies (not integrity scores — room climate).
        def y_at(target: float) -> float:
            if len(t) == 0:
                return np.nan
            i = int(np.argmin(np.abs(t - target)))
            if abs(t[i] - target) > 35.0:  # loose match for 30 s tail grid
                return np.nan
            return float(y[i])

        y_1800 = y_at(1800.0)
        drift_30min = (
            y_1800 - baseline_mean if np.isfinite(y_1800) and np.isfinite(baseline_mean) else np.nan
        )

        on_idx = np.where(heater >= 1)[0]
        if len(on_idx):
            heater_on_server_time = ts.iloc[int(on_idx[0])]
            heater_on_t_s = float(t[int(on_idx[0])])
        else:
            heater_on_server_time = pd.NaT
            heater_on_t_s = np.nan

        t_min = float(np.nanmin(t)) if len(t) else np.nan
        t_max = float(np.nanmax(t)) if len(t) else np.nan
        complete = bool(
            n_baseline >= BASELINE_N_EXPECTED
            and np.isfinite(t_max)
            and t_max >= COMPLETE_TMAX_S
        )

        # Impulse calendar day from first sample (for train/holdout assignment).
        t0 = ts.iloc[0]
        impulse_date = t0.tz_convert("UTC").date() if pd.notna(t0) else None

        if impulse_date is None:
            split = "unknown"
        elif impulse_date < TRAIN_START:
            split = "settling"
        elif impulse_date <= TRAIN_END:
            split = "train"
        elif impulse_date >= HOLDOUT_START:
            split = "holdout"
        else:
            split = "gap"

        records.append(
            {
                "cycle_uid": cycle_uid,
                "node_id": node_id,
                "impulse_id": int(impulse_id),
                "split": split,
                "impulse_date": impulse_date.isoformat() if impulse_date else None,
                "t_start_server": ts.iloc[0],
                "t_end_server": ts.iloc[-1],
                "heater_on_server_time": heater_on_server_time,
                "heater_on_t_s": heater_on_t_s,
                "n_samples": int(len(g)),
                "n_baseline": n_baseline,
                "t_min_s": t_min,
                "t_max_s": t_max,
                "complete": complete,
                "baseline_mean_F": baseline_mean,
                "baseline_std_F": baseline_std,
                "baseline_RH": baseline_rh,
                "peak_dT_F": peaks["peak_dT_F"],
                "t_peak_s": peaks["t_peak_s"],
                "peak_dRH": peaks["peak_dRH"],
                "t_peak_RH_s": peaks["t_peak_RH_s"],
                "drift_30min_F": drift_30min,
            }
        )

    return pd.DataFrame.from_records(records)


def write_calendar_splits(path: Path) -> dict[str, Any]:
    payload = {
        "firmware_science": FIRMWARE_SCIENCE,
        "science_calendar": {"start": "2026-10-14", "end": "2026-12-04"},
        "commissioning_exclude": ["2026-10-12", "2026-10-13"],
        "settling": {
            "start": "2026-10-14",
            "end": (TRAIN_START - timedelta(days=1)).isoformat(),
            "note": "Different coupling regime before an abrupt all-node change on Oct 15; "
            "excluded from templates and thresholds (see protocols/PREREGISTRATION.md)",
        },
        "train": {
            "start": TRAIN_START.isoformat(),
            "end": TRAIN_END.isoformat(),
            "note": "Threshold / template fitting; FAR model fitting",
        },
        "holdout": {
            "start": HOLDOUT_START.isoformat(),
            "end": "2026-12-04",
            "note": "FAR evaluation without retuning",
        },
        "blind_fault": {
            "policy": "Timestamp held out until detectors and thresholds are frozen. "
            "These calendar splits were chosen without consulting the fault time."
        },
        "early_peak_window_s": EARLY_PEAK_WINDOW_S,
        "complete_definition": {
            "n_baseline_ge": BASELINE_N_EXPECTED,
            "t_max_s_ge": COMPLETE_TMAX_S,
        },
        "frozen_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    path.write_text(json.dumps(payload, indent=2) + "\n")
    return payload


def write_qc(
    path: Path,
    stats: QcStats,
    index: pd.DataFrame,
    splits: dict[str, Any],
    data_commit: str | None,
) -> None:
    complete = index.loc[index["complete"]]
    lines: list[str] = []
    lines.append("# Byrne 417 impulse hygiene — QC note")
    lines.append("")
    lines.append(f"Generated (UTC): `{splits['frozen_utc']}`")
    if data_commit:
        lines.append(f"plant-sensor-data commit: `{data_commit}`")
    lines.append("")
    lines.append("## Row accounting")
    lines.append("")
    lines.append(f"| Stage | Rows |")
    lines.append(f"|-------|------|")
    lines.append(f"| Raw (all daily CSVs) | {stats.rows_raw:,} |")
    lines.append(f"| Firmware `{FIRMWARE_SCIENCE}` | {stats.rows_science_fw:,} |")
    lines.append(f"| Other firmware (excluded) | {stats.rows_other_fw:,} |")
    lines.append(
        f"| Server days Oct 12–13 (any fw, informational) | "
        f"{stats.rows_commissioning_calendar:,} |"
    )
    lines.append(f"| Dropped missing `temperature_F` | {stats.rows_missing_temp:,} |")
    lines.append(f"| Dropped missing impulse tags | {stats.rows_missing_impulse:,} |")
    lines.append(f"| After missing-field drops | {stats.rows_after_drop_missing:,} |")
    lines.append(
        f"| Within-cycle duplicate extras removed | {stats.dup_extra_rows:,} |"
    )
    lines.append(f"| Clean `0.97` samples (pre index filter) | {stats.rows_clean:,} |")
    lines.append("")
    lines.append("## Impulse index")
    lines.append("")
    lines.append(
        "- Cycles keyed by `cycle_uid` (firmware `impulse_id` restarts after reboots)."
    )
    lines.append(
        f"- Commissioning impulses dropped (start on Oct 12–13): "
        f"**{stats.impulses_dropped_commissioning:,}**"
    )
    lines.append(f"- Science cycles: **{len(index):,}**")
    lines.append(f"- Complete (baseline≥5 & tmax≥1800 s): **{len(complete):,}**")
    lines.append("")
    lines.append("### Per-node complete impulses")
    lines.append("")
    lines.append(
        "| node_id | n_complete | median peak ΔT °F | median t_peak s | "
        "median |30-min drift| °F | peak CV |"
    )
    lines.append(
        "|---------|------------|-------------------|-----------------|"
        "---------------------------|---------|"
    )
    for node, g in complete.groupby("node_id"):
        peak = g["peak_dT_F"]
        med = float(peak.median())
        cv = float(peak.std(ddof=1) / med) if med else float("nan")
        lines.append(
            f"| {node} | {len(g)} | {med:.3f} | {g['t_peak_s'].median():.1f} | "
            f"{g['drift_30min_F'].abs().median():.3f} | {cv:.3f} |"
        )
    lines.append("")
    lines.append("### Splits (blind-safe)")
    lines.append("")
    lines.append(
        f"- Settling (excluded from templates/thresholds): `{splits['settling']['start']}` → "
        f"`{splits['settling']['end']}` ({(index['split'] == 'settling').sum()} impulses)"
    )
    lines.append(
        f"- Train: `{splits['train']['start']}` → `{splits['train']['end']}` "
        f"({(index['split'] == 'train').sum()} impulses)"
    )
    lines.append(
        f"- Holdout: `{splits['holdout']['start']}` → `{splits['holdout']['end']}` "
        f"({(index['split'] == 'holdout').sum()} impulses)"
    )
    lines.append(f"- Policy: {splits['blind_fault']['policy']}")
    lines.append("")
    lines.append("## Notes")
    lines.append("")
    lines.append(
        "- Early peak = max (T − baseline_mean) for `impulse_t_s ∈ [0, 20]`."
    )
    lines.append(
        "- `peak_dRH` = most-negative early ΔRH vs baseline RH (heater-locked humidity dip)."
    )
    lines.append(
        "- Do not score integrity on `drift_30min_F`; it is a room-climate diagnostic."
    )
    lines.append(
        "- Oct 12–13 are excluded from the science index (firmware and calendar); "
        "raw/ still holds commissioning CSVs."
    )
    lines.append("")
    path.write_text("\n".join(lines))


def git_head(repo: Path) -> str | None:
    head = repo / ".git" / "HEAD"
    if not head.exists():
        return None
    text = head.read_text().strip()
    if text.startswith("ref:"):
        ref = repo / ".git" / text.split(" ", 1)[1].strip()
        if ref.exists():
            return ref.read_text().strip()[:12]
        return None
    return text[:12]


def main() -> int:
    root = os.environ.get("DATA_ROOT")
    if not root or not os.path.isdir(root):
        print(
            "Set DATA_ROOT to plant-sensor-data/.../impulse-staircase-2026q4/raw",
            file=sys.stderr,
        )
        return 1

    raw_dir = Path(root).resolve()
    derived = campaign_dir_from_raw(raw_dir) / "derived"
    derived.mkdir(parents=True, exist_ok=True)

    print(f"Reading {raw_dir} ...")
    all_rows, stats = load_raw_frames(raw_dir)
    print(f"  raw rows: {stats.rows_raw:,}")

    clean = apply_hygiene(all_rows, stats)
    print(
        f"  clean samples: {stats.rows_clean:,} "
        f"(dropped missing temp={stats.rows_missing_temp:,}, "
        f"dup extras={stats.dup_extra_rows:,})"
    )

    print("Building impulse index ...")
    index = build_impulse_index(clean)
    index = drop_commissioning_impulses(index, stats)
    index_path = derived / "impulse_index.csv"
    index.to_csv(index_path, index=False)
    print(
        f"  wrote {index_path} ({len(index):,} impulses; "
        f"dropped {stats.impulses_dropped_commissioning} commissioning)"
    )

    splits = write_calendar_splits(derived / "calendar_splits.json")
    data_repo = campaign_dir_from_raw(raw_dir).parents[1]  # .../plant-sensor-data
    write_qc(
        derived / "QC.md",
        stats,
        index,
        splits,
        git_head(data_repo),
    )
    print(f"  wrote {derived / 'QC.md'}")
    print(f"  wrote {derived / 'calendar_splits.json'}")

    # Sanity: print medians matching DATASET.md ballpark
    complete = index.loc[index["complete"]]
    print("\nComplete-impulse median peak ΔT (°F):")
    for node, g in complete.groupby("node_id"):
        print(
            f"  {node}: peak={g['peak_dT_F'].median():.3f} "
            f"t_peak={g['t_peak_s'].median():.1f}s "
            f"|drift30|={g['drift_30min_F'].abs().median():.3f}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
