#!/usr/bin/env python3
"""Pre-registered persistence detector on shape scores (see protocols/PREREGISTRATION.md).

Rules are frozen in PREREGISTRATION.md; this script implements them verbatim.
Do not edit thresholds or rules after the results commit — make a new, labeled
version instead.

Reads:   <campaign>/derived/shape_scores.csv
Writes:  <campaign>/derived/prereg_detector.json
         <campaign>/derived/prereg_detector.md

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

import pandas as pd

CHANNELS = ("Byrne417_11", "Byrne417_12")
LABEL = {"Byrne417_11": "Sensor 11", "Byrne417_12": "Sensor 12"}
REFERENCE_START = "2026-10-16"
REFERENCE_END = "2026-11-14"
THRESHOLD_QUANTILE = 0.99
MIN_RUN = 3
JOINT_PAD = pd.Timedelta(hours=1)
EDGE_EXCLUDE = pd.Timedelta(hours=1)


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


def sensor_runs(g: pd.DataFrame, threshold: float) -> list[dict]:
    g = g.sort_values("t").reset_index(drop=True)
    above = g["rms"] >= threshold
    runs = []
    start = None
    for i, flag in enumerate(above):
        if flag and start is None:
            start = i
        if (not flag or i == len(g) - 1) and start is not None:
            end = i if flag else i - 1
            if end - start + 1 >= MIN_RUN:
                runs.append(
                    {
                        "n_pulses": int(end - start + 1),
                        "first_abnormal": g.loc[start, "t"],
                        "last_abnormal": g.loc[end, "t"],
                        "last_normal_before": g.loc[start - 1, "t"] if start > 0 else None,
                        "first_normal_after": g.loc[end + 1, "t"] if end + 1 < len(g) else None,
                    }
                )
            start = None
    return runs


def joint_events(runs: dict[str, list[dict]]) -> list[dict]:
    a, b = (runs[c] for c in CHANNELS)
    events = []
    for ra in a:
        for rb in b:
            if (
                ra["first_abnormal"] - JOINT_PAD <= rb["last_abnormal"] + JOINT_PAD
                and rb["first_abnormal"] - JOINT_PAD <= ra["last_abnormal"] + JOINT_PAD
            ):
                events.append({CHANNELS[0]: ra, CHANNELS[1]: rb})
    return events


def boundaries(event: dict, t_min: pd.Timestamp, t_max: pd.Timestamp) -> list[dict]:
    ra, rb = event[CHANNELS[0]], event[CHANNELS[1]]
    onset = min(ra["first_abnormal"], rb["first_abnormal"])
    offset = max(ra["last_abnormal"], rb["last_abnormal"])
    out = []
    if onset - t_min > EDGE_EXCLUDE:
        befores = [r["last_normal_before"] for r in (ra, rb) if r["last_normal_before"] is not None]
        out.append({"kind": "onset", "bracket": [max(befores) if befores else None, onset]})
    if t_max - offset > EDGE_EXCLUDE:
        afters = [r["first_normal_after"] for r in (ra, rb) if r["first_normal_after"] is not None]
        out.append({"kind": "offset", "bracket": [offset, max(afters) if afters else None]})
    return out


def iso(t) -> str | None:
    return None if t is None else pd.Timestamp(t).strftime("%Y-%m-%dT%H:%M:%SZ")


def main() -> int:
    raw = os.environ.get("DATA_ROOT")
    if not raw or not Path(raw).is_dir():
        print("Set DATA_ROOT to plant-sensor-data/.../raw", file=sys.stderr)
        return 1
    campaign = Path(raw).resolve().parent
    derived = campaign / "derived"
    data_repo = campaign.parents[1]
    integrity_repo = Path(__file__).resolve().parents[1]

    s = pd.read_csv(derived / "shape_scores.csv")
    s = s[s["node_id"].isin(CHANNELS)].copy()
    s["t"] = pd.to_datetime(s["heater_on_server_time"], utc=True)
    s["rms"] = s["rms_to_train_template_F"]
    s = s.dropna(subset=["t", "rms"])
    t_min, t_max = s["t"].min(), s["t"].max()

    ref = s[(s["impulse_date"] >= REFERENCE_START) & (s["impulse_date"] <= REFERENCE_END)]
    thresholds = {c: float(ref.loc[ref["node_id"] == c, "rms"].quantile(THRESHOLD_QUANTILE)) for c in CHANNELS}
    runs = {c: sensor_runs(s[s["node_id"] == c], thresholds[c]) for c in CHANNELS}
    events = joint_events(runs)

    candidates = []
    for ev in events:
        for b in boundaries(ev, t_min, t_max):
            candidates.append({"kind": b["kind"], "bracket_utc": [iso(x) for x in b["bracket"]]})

    def run_json(r):
        return {k: (iso(v) if isinstance(v, pd.Timestamp) or v is None else v) for k, v in r.items()}

    result = {
        "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "data_commit": git_short(data_repo),
        "integrity_commit": git_short(integrity_repo),
        "rules": {
            "channels": list(CHANNELS),
            "reference_window": [REFERENCE_START, REFERENCE_END],
            "threshold_quantile": THRESHOLD_QUANTILE,
            "min_consecutive_pulses": MIN_RUN,
            "joint_pad_hours": JOINT_PAD.total_seconds() / 3600,
            "archive_edge_exclude_hours": EDGE_EXCLUDE.total_seconds() / 3600,
        },
        "archive_span_utc": [iso(t_min), iso(t_max)],
        "thresholds_F": {c: round(v, 4) for c, v in thresholds.items()},
        "sensor_runs": {c: [run_json(r) for r in runs[c]] for c in CHANNELS},
        "joint_events": [{c: run_json(ev[c]) for c in CHANNELS} for ev in events],
        "candidate_fault_times": candidates,
    }
    (derived / "prereg_detector.json").write_text(json.dumps(result, indent=2) + "\n")

    lines = [
        "# Byrne 417 — pre-registered persistence detector (results)",
        "",
        f"Generated (UTC): `{result['generated_utc']}`  ",
        f"plant-sensor-data commit: `{result['data_commit']}`  ",
        f"plant-sensor-byrne-integrity commit: `{result['integrity_commit']}`",
        "",
        "Rules: `protocols/PREREGISTRATION.md` in plant-sensor-byrne-integrity.",
        "",
        "## Thresholds (99th percentile of shape mismatch, 16 Oct – 14 Nov)",
        "",
        "| Sensor | Threshold (°F) |",
        "|--------|----------------|",
    ]
    lines += [f"| {LABEL[c]} | {thresholds[c]:.4f} |" for c in CHANNELS]
    lines += ["", f"## Runs of ≥{MIN_RUN} consecutive pulses above threshold", ""]
    for c in CHANNELS:
        lines.append(f"**{LABEL[c]}:** {len(runs[c])} run(s)")
        for r in runs[c]:
            lines.append(
                f"- {iso(r['first_abnormal'])} → {iso(r['last_abnormal'])} ({r['n_pulses']} pulses)"
            )
        lines.append("")
    lines += ["## Joint events (both sensors, overlapping within 1 h)", ""]
    lines.append(f"{len(events)} joint event(s).")
    lines += ["", "## Candidate fault times (change happened inside each bracket)", ""]
    if candidates:
        for cnd in candidates:
            lines.append(f"- {cnd['kind']}: {cnd['bracket_utc'][0]} → {cnd['bracket_utc'][1]}")
    else:
        lines.append("- none")
    (derived / "prereg_detector.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
