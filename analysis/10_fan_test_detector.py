#!/usr/bin/env python3
"""Pre-registered detector for the December 2026 fan test (see protocols/PREREG_FAN_TEST.md).

Rules are frozen in PREREG_FAN_TEST.md; this script implements them verbatim.
Do not edit thresholds or rules after the results commit — make a new,
labeled version instead.

Scores only pulses whose heater starts after SEGMENT_START (end of the
2026-10-12 → 2026-12-04 archive). Thresholds are the frozen training-week
values from the synthetic-fault study; nothing is refit on the new data.

Reads:   $DATA_ROOT/*.csv   (raw daily CSVs, read-only)
Writes:  <campaign>/derived/fan_test_detector.json
         <campaign>/derived/fan_test_detector.md

Environment:
  DATA_ROOT     — raw CSV directory containing the post-4-Dec days (required)
  SEGMENT_START — override segment start (ISO UTC); only for smoke tests on
                  already-archived quiet weeks, never for the scored run.
                  Smoke output goes to $SMOKE_OUT (default /tmp), not the archive.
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

SEGMENT_START_DEFAULT = "2026-12-04T19:00:00Z"
SCORED = ("Byrne417_11", "Byrne417_12")
LABEL = {"Byrne417_10": "Sensor 10", "Byrne417_11": "Sensor 11", "Byrne417_12": "Sensor 12"}

# Frozen from derived/CORRUPTED_synthetic_faults/CORRUPTED_thresholds_train.json
# (train weeks 16 Oct – 14 Nov 2026; integrity commit 6f1f3ea).
THRESHOLDS = {
    "Byrne417_11": {
        "peak_dT_F_low": 1.051804,
        "t_peak_s_high": 9.15,
        "humidity_agreement_low": 0.174217,
        "humidity_agreement_high": 2.386943,
    },
    "Byrne417_12": {
        "peak_dT_F_low": 0.939312,
        "t_peak_s_high": 11.0,
        "humidity_agreement_low": 0.198932,
        "humidity_agreement_high": 2.361925,
    },
}
TRAIN_MEDIAN_PEAK_F = {"Byrne417_11": 1.2189, "Byrne417_12": 1.1091}

MIN_RUN = 3              # alarm: ≥3 consecutive odd pulses
MERGE_GAP_PULSES = 2     # alarms separated by ≤2 normal pulses join one episode
LASTING_MIN_PULSES = 8   # lasting episode: first-to-last odd spans ≥8 pulses (~4 h)
EDGE_EXCLUDE = pd.Timedelta(hours=1)


def load_module(name: str, filename: str):
    path = Path(__file__).resolve().parent / filename
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load {path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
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


def iso(ts: Any) -> str | None:
    if ts is None or pd.isna(ts):
        return None
    return pd.Timestamp(ts).tz_convert("UTC").strftime("%Y-%m-%dT%H:%M:%SZ")


def pulse_table(raw_dir: Path, start: pd.Timestamp) -> pd.DataFrame:
    hygiene = load_module("byrne_hygiene", "00_hygiene.py")
    simple = load_module("byrne_simple", "03_simple_features.py")
    humid = load_module("byrne_humid", "07_humidity_channel.py")

    all_rows, stats = hygiene.load_raw_frames(raw_dir)
    clean = hygiene.apply_hygiene(all_rows, stats)
    index = hygiene.build_impulse_index(clean)
    index["heater_on_server_time"] = pd.to_datetime(
        index["heater_on_server_time"], utc=True, errors="coerce"
    )
    index = index[
        index["complete"]
        & index["node_id"].isin(LABEL)
        & (index["heater_on_server_time"] > start)
    ].copy()
    keep = set(index["cycle_uid"].astype(str))
    clean = clean[clean["cycle_uid"].astype(str).isin(keep)]
    meta = index.set_index("cycle_uid")

    rows: list[dict[str, Any]] = []
    for cycle_uid, g in clean.groupby("cycle_uid", sort=False):
        temp = simple.pulse_temp_features(g[g["impulse_t_s"] <= 61.0])
        if temp is None:
            continue
        curves = humid.pulse_curves(g[g["impulse_t_s"] <= humid.T_MAX_S + 1.0])
        agree = np.nan
        if curves is not None:
            _, d_rh, d_rh_pred, rh0 = curves
            agree = humid.features(d_rh, d_rh_pred, rh0)["consistency_late"]
        r = meta.loc[cycle_uid]
        rows.append(
            {
                "cycle_uid": cycle_uid,
                "node_id": str(r["node_id"]),
                "heater_on_server_time": r["heater_on_server_time"],
                "baseline_mean_F": float(r["baseline_mean_F"]),
                "peak_dT_F": temp["peak_dT_F"],
                "t_peak_s": temp["t_peak_s"],
                "humidity_agreement": agree,
            }
        )
    df = pd.DataFrame(rows)
    return df.sort_values(["node_id", "heater_on_server_time"]).reset_index(drop=True)


def mark_odd(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["odd_temp"] = False
    df["odd_humidity"] = False
    for node, thr in THRESHOLDS.items():
        m = df["node_id"] == node
        df.loc[m, "odd_temp"] = (df.loc[m, "peak_dT_F"] < thr["peak_dT_F_low"]) | (
            df.loc[m, "t_peak_s"] > thr["t_peak_s_high"]
        )
        a = df.loc[m, "humidity_agreement"]
        df.loc[m, "odd_humidity"] = a.notna() & (
            (a < thr["humidity_agreement_low"]) | (a > thr["humidity_agreement_high"])
        )
    return df


def alarm_runs(odd: np.ndarray) -> list[tuple[int, int]]:
    runs, start = [], None
    for i, flag in enumerate(odd):
        if flag and start is None:
            start = i
        if (not flag or i == len(odd) - 1) and start is not None:
            end = i if flag else i - 1
            if end - start + 1 >= MIN_RUN:
                runs.append((start, end))
            start = None
    return runs


def episodes_for(g: pd.DataFrame, seg_start: pd.Timestamp, seg_end: pd.Timestamp) -> list[dict]:
    g = g.sort_values("heater_on_server_time").reset_index(drop=True)
    runs = alarm_runs(g["odd_temp"].to_numpy())
    merged: list[list[int]] = []
    for s, e in runs:
        if merged and s - merged[-1][1] - 1 <= MERGE_GAP_PULSES:
            merged[-1][1] = e
        else:
            merged.append([s, e])
    times = g["heater_on_server_time"]
    out = []
    for s, e in merged:
        n_span = e - s + 1
        inside = g.iloc[s : e + 1]
        onset_lo = times.iloc[s - 1] if s > 0 else None
        offset_hi = times.iloc[e + 1] if e + 1 < len(g) else None
        out.append(
            {
                "n_pulses_span": int(n_span),
                "n_odd": int(inside["odd_temp"].sum()),
                "lasting": bool(n_span >= LASTING_MIN_PULSES),
                "onset_bracket": [iso(onset_lo), iso(times.iloc[s])],
                "offset_bracket": [iso(times.iloc[e]), iso(offset_hi)],
                "onset_best_guess": iso(times.iloc[s]),
                "offset_best_guess": iso(offset_hi) if offset_hi is not None else None,
                "onset_at_segment_edge": bool(times.iloc[s] - seg_start < EDGE_EXCLUDE),
                "offset_at_segment_edge": bool(seg_end - times.iloc[e] < EDGE_EXCLUDE),
                "median_peak_dT_F": round(float(inside["peak_dT_F"].median()), 4),
                "median_t_peak_s": round(float(inside["t_peak_s"].median()), 2),
                "humidity_agreement_in_band_frac": round(
                    float(1.0 - inside["odd_humidity"].mean()), 3
                ),
            }
        )
    return out


def write_markdown(path: Path, payload: dict[str, Any]) -> None:
    lines = [
        "# Fan test — pre-registered detector output",
        "",
        f"Generated (UTC): `{payload['generated_utc']}`  ",
        f"plant-sensor-data commit: `{payload['data_commit']}`  ",
        f"plant-sensor-byrne-integrity commit: `{payload['integrity_commit']}`  ",
        f"Segment: `{payload['segment_start']}` → `{payload['segment_end']}`",
        "",
        "Rules: `protocols/PREREG_FAN_TEST.md`. Run once; output committed unchanged.",
        "",
    ]
    for node, s in payload["sensors"].items():
        lines += [
            f"## {LABEL[node]} ({'scored' if node in SCORED else 'not scored'})",
            "",
            f"- Pulses: {s['n_pulses']}; odd (temperature): {s['n_odd_temp']}; "
            f"median peak {s['median_peak_dT_F']} °F "
            f"({s['median_peak_vs_train']}× train median)",
        ]
        if not s["episodes"]:
            lines.append("- No alarm episodes.")
        for i, ep in enumerate(s["episodes"], 1):
            lines.append(
                f"- Episode {i}: {'LASTING' if ep['lasting'] else 'brief'}, "
                f"{ep['n_pulses_span']} pulses; onset {ep['onset_bracket'][0]} → "
                f"{ep['onset_bracket'][1]}; offset {ep['offset_bracket'][0]} → "
                f"{ep['offset_bracket'][1]}; median peak {ep['median_peak_dT_F']} °F; "
                f"humidity agreement in band {100 * ep['humidity_agreement_in_band_frac']:.0f}%"
            )
        lines.append("")
    path.write_text("\n".join(lines) + "\n")


def main() -> int:
    raw = os.environ.get("DATA_ROOT")
    if not raw or not Path(raw).is_dir():
        print("Set DATA_ROOT to the raw CSV directory", file=sys.stderr)
        return 1
    raw_dir = Path(raw).resolve()
    campaign = raw_dir.parent
    derived = campaign / "derived"
    data_repo = campaign.parents[1]
    integrity_repo = Path(__file__).resolve().parents[1]

    start_env = os.environ.get("SEGMENT_START")
    smoke = bool(start_env)
    seg_start = pd.Timestamp(start_env or SEGMENT_START_DEFAULT)

    print(f"Building pulses after {seg_start} …")
    df = mark_odd(pulse_table(raw_dir, seg_start))
    if df.empty:
        print("No complete pulses after segment start.", file=sys.stderr)
        return 1
    seg_end = df["heater_on_server_time"].max()

    sensors: dict[str, Any] = {}
    for node, g in df.groupby("node_id", sort=True):
        med = float(g["peak_dT_F"].median())
        entry: dict[str, Any] = {
            "n_pulses": int(len(g)),
            "n_odd_temp": int(g["odd_temp"].sum()),
            "n_odd_humidity": int(g["odd_humidity"].sum()),
            "median_peak_dT_F": round(med, 4),
            "median_peak_vs_train": (
                round(med / TRAIN_MEDIAN_PEAK_F[node], 3) if node in TRAIN_MEDIAN_PEAK_F else None
            ),
            "episodes": episodes_for(g, seg_start, seg_end) if node in SCORED else [],
        }
        sensors[node] = entry
        print(
            f"  {LABEL[node]}: {entry['n_pulses']} pulses, {entry['n_odd_temp']} odd, "
            f"{len(entry['episodes'])} episodes "
            f"({sum(e['lasting'] for e in entry['episodes'])} lasting)"
        )

    payload = {
        "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "data_commit": git_short(data_repo),
        "integrity_commit": git_short(integrity_repo),
        "smoke_test": smoke,
        "segment_start": iso(seg_start),
        "segment_end": iso(seg_end),
        "rules": {
            "thresholds": THRESHOLDS,
            "min_run": MIN_RUN,
            "merge_gap_pulses": MERGE_GAP_PULSES,
            "lasting_min_pulses": LASTING_MIN_PULSES,
        },
        "sensors": sensors,
    }
    out = Path(os.environ.get("SMOKE_OUT", "/tmp")) if smoke else derived
    stem = "fan_test_detector_SMOKE" if smoke else "fan_test_detector"
    (out / f"{stem}.json").write_text(json.dumps(payload, indent=2) + "\n")
    write_markdown(out / f"{stem}.md", payload)
    print(f"Wrote {out / (stem + '.json')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
