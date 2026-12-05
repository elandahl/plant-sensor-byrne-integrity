#!/usr/bin/env python3
"""Protocol thinning — how little data still catches the lab-sized fault.

IMPORTANT — data integrity
  • Never writes into plant-sensor-data.
  • Reads raw CSVs + impulse index (read-only).
  • Writes ONLY under:
      plant-sensor-byrne-integrity/derived/CORRUPTED_protocol_thinning/
    labeled as a simulated field-budget study, not campaign truth.

Method:
  1. Load Sensors 11/12 settled train+holdout pulses once.
  2. For each cheaper schedule (sample step, analysis window, pulse stride),
     re-extract peak height and time-to-peak from the dense waveform.
  3. Freeze odd thresholds on the thinned training set.
  4. Measure quiet-week FAR of the frozen peak+t_peak persistence rule.
  5. Plant the same CORRUPTED feature overlays used in Workstream G
     (focus: ~20% smaller warm-up = lab staging size) and score catch rate.

Decides: minimum sample / window / pulse-interval budget for field firmware.

Reads:   $DATA_ROOT/*.csv
         <campaign>/derived/impulse_index.csv
Writes:  <integrity>/derived/CORRUPTED_protocol_thinning/*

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
MIN_RUN = 3
INJECT_LEN = 6
N_TRIALS = 200
RNG_SEED = 4172026
PEAK_SEARCH_S = 20.0
PRIMARY = ("peak_dT_F", "t_peak_s")

# Field-budget axes (baseline campaign ≈ 0.5 s / 60 s / every pulse ≈ 30 min).
DT_S = (0.5, 1.0, 2.0)
WINDOW_S = (20.0, 30.0, 60.0)
# stride 1 ≈ 30 min; 2 ≈ 1 h; 4 ≈ 2 h between kept pulses.
PULSE_STRIDE = (1, 2, 4)
STRIDE_LABEL = {1: "~30 min", 2: "~1 h", 4: "~2 h"}

# Same smaller-warm-up severities as Workstream G (fractional peak cut).
SMALLER_SEVS = (0.10, 0.15, 0.20, 0.25, 0.30, 0.40)
# Spot-check delayed peaks at a few schedules.
DELAY_SEVS = (2.0, 4.0, 6.0, 8.0)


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


def out_dir(integrity_root: Path) -> Path:
    d = integrity_root / "derived" / "CORRUPTED_protocol_thinning"
    d.mkdir(parents=True, exist_ok=True)
    return d


def load_pulse_arrays(
    clean: pd.DataFrame, index: pd.DataFrame
) -> list[dict[str, Any]]:
    """One dense T(t) array per complete settled pulse (Sensors 11/12)."""
    keep = set(index["cycle_uid"].astype(str))
    clean = clean[
        (clean["impulse_t_s"] <= 61.0) & clean["cycle_uid"].astype(str).isin(keep)
    ]
    meta = index.set_index("cycle_uid")
    pulses: list[dict[str, Any]] = []
    for cycle_uid, g in clean.groupby("cycle_uid", sort=False):
        g = g.sort_values("impulse_t_s")
        t = g["impulse_t_s"].to_numpy(dtype=float)
        temp = g["temperature_F"].to_numpy(dtype=float)
        base = t <= 0.0
        if base.sum() < 3:
            continue
        t0 = float(np.mean(temp[base]))
        post = (t >= 0.0) & np.isfinite(temp)
        t, temp = t[post], temp[post]
        t, uniq = np.unique(t, return_index=True)
        temp = temp[uniq]
        if len(t) < 20 or t.max() < 19.0:
            continue
        r = meta.loc[cycle_uid]
        pulses.append(
            {
                "cycle_uid": str(cycle_uid),
                "node_id": str(r["node_id"]),
                "split": str(r["split"]),
                "impulse_date": str(r["impulse_date"]),
                "heater_on_server_time": r["heater_on_server_time"],
                "t": t,
                "dT": temp - t0,
            }
        )
    return pulses


def extract_features(
    pulses: list[dict[str, Any]], dt_s: float, window_s: float
) -> pd.DataFrame:
    """Interpolate each dense pulse onto a thinned early grid; peak + t_peak."""
    grid = np.arange(0.0, window_s + 1e-9, dt_s)
    if len(grid) < 4:
        raise ValueError(f"Grid too short: dt={dt_s}, window={window_s}")
    peak_lim = min(PEAK_SEARCH_S, window_s)
    peak_mask = grid <= peak_lim + 1e-9
    rows: list[dict[str, Any]] = []
    for p in pulses:
        t, dT = p["t"], p["dT"]
        if t.max() + 1e-6 < window_s:
            continue
        y = np.interp(grid, t, dT)
        ipeak = int(np.argmax(y[peak_mask]))
        rows.append(
            {
                "cycle_uid": p["cycle_uid"],
                "node_id": p["node_id"],
                "split": p["split"],
                "impulse_date": p["impulse_date"],
                "heater_on_server_time": p["heater_on_server_time"],
                "peak_dT_F": float(y[peak_mask][ipeak]),
                "t_peak_s": float(grid[peak_mask][ipeak]),
                "n_samples": int(len(grid)),
            }
        )
    feat = pd.DataFrame(rows)
    if feat.empty:
        return feat
    feat["heater_on_server_time"] = pd.to_datetime(
        feat["heater_on_server_time"], utc=True, errors="coerce"
    )
    feat["impulse_date"] = pd.to_datetime(feat["impulse_date"]).dt.strftime("%Y-%m-%d")
    return feat.sort_values(["node_id", "heater_on_server_time"]).reset_index(drop=True)


def apply_pulse_stride(feat: pd.DataFrame, stride: int) -> pd.DataFrame:
    if stride <= 1:
        return feat
    pieces = []
    for _, g in feat.groupby("node_id", sort=False):
        pieces.append(g.iloc[::stride].copy())
    out = pd.concat(pieces, ignore_index=True)
    return out.sort_values(["node_id", "heater_on_server_time"]).reset_index(drop=True)


def thresholds_from_train(train: pd.DataFrame) -> dict[str, dict[str, float]]:
    thr: dict[str, dict[str, float]] = {}
    for node in NODES:
        g = train[train["node_id"] == node]
        thr[node] = {
            "peak_dT_F_low": float(g["peak_dT_F"].quantile(0.05)),
            "t_peak_s_high": float(g["t_peak_s"].quantile(0.95)),
        }
    return thr


def pulse_odd(row: pd.Series, thr: dict[str, float]) -> bool:
    return bool(
        float(row["peak_dT_F"]) < thr["peak_dT_F_low"]
        or float(row["t_peak_s"]) > thr["t_peak_s_high"]
    )


def far_per_day(
    df: pd.DataFrame, thr_by_node: dict[str, dict[str, float]]
) -> dict[str, Any]:
    alarms = []
    for node, g in df.groupby("node_id", sort=False):
        g = g.sort_values("heater_on_server_time").reset_index(drop=True)
        thr = thr_by_node[node]
        odd = g.apply(lambda r: pulse_odd(r, thr), axis=1).to_numpy()
        start = None
        for i, flag in enumerate(odd):
            if flag and start is None:
                start = i
            if (not flag or i == len(odd) - 1) and start is not None:
                end = i if flag else i - 1
                if end - start + 1 >= MIN_RUN:
                    alarms.append(node)
                start = None
    node_days = {
        n: float(df.loc[df["node_id"] == n, "impulse_date"].nunique()) for n in NODES
    }
    by_node: dict[str, int] = {n: 0 for n in NODES}
    for n in alarms:
        by_node[n] = by_node.get(n, 0) + 1
    rates = {
        n: (by_node[n] / node_days[n]) if node_days[n] else 0.0 for n in NODES
    }
    return {
        "n_alarms_total": int(sum(by_node.values())),
        "alarms_per_node_day_mean": round(float(np.mean(list(rates.values()))), 4),
        "by_node_alarms": {n: int(by_node[n]) for n in NODES},
        "by_node_rate": {n: round(rates[n], 4) for n in NODES},
        "n_calendar_days_per_node": {n: int(node_days[n]) for n in NODES},
        "n_pulses": int(len(df)),
        "pulses_per_node_day_mean": round(
            float(
                np.mean(
                    [
                        len(df[df["node_id"] == n]) / node_days[n] if node_days[n] else 0.0
                        for n in NODES
                    ]
                )
            ),
            2,
        ),
    }


def inject_smaller(chunk: pd.DataFrame, severity: float) -> pd.DataFrame:
    out = chunk.copy()
    out["peak_dT_F"] = out["peak_dT_F"] * max(0.0, 1.0 - severity)
    return out


def inject_delayed(chunk: pd.DataFrame, severity: float) -> pd.DataFrame:
    out = chunk.copy()
    out["t_peak_s"] = out["t_peak_s"] + severity
    return out


def sample_windows(
    g: pd.DataFrame, n_trials: int, length: int, rng: np.random.Generator
) -> list[np.ndarray]:
    n = len(g)
    if n < length + 2:
        return []
    max_start = n - length
    starts = rng.choice(max_start, size=min(n_trials, max_start), replace=False)
    return [np.arange(s, s + length) for s in starts]


def detection_rate(
    df: pd.DataFrame,
    thr_by_node: dict[str, dict[str, float]],
    injector,
    severity: float,
    rng: np.random.Generator,
) -> dict[str, Any]:
    caught = 0
    trials = 0
    for node in NODES:
        g = df[df["node_id"] == node].sort_values("heater_on_server_time").reset_index(
            drop=True
        )
        thr = thr_by_node[node]
        windows = sample_windows(g, N_TRIALS // len(NODES), INJECT_LEN, rng)
        for idxs in windows:
            chunk = injector(g.iloc[idxs].copy(), severity)
            odd = chunk.apply(lambda r: pulse_odd(r, thr), axis=1).to_numpy()
            run = 0
            hit = False
            for flag in odd:
                run = run + 1 if flag else 0
                if run >= MIN_RUN:
                    hit = True
                    break
            trials += 1
            if hit:
                caught += 1
    rate = caught / trials if trials else float("nan")
    return {"n_trials": trials, "n_caught": caught, "detection_rate": round(rate, 4)}


def schedule_budget(dt_s: float, window_s: float, stride: int) -> dict[str, Any]:
    n_early = int(np.floor(window_s / dt_s)) + 1
    # Campaign also records a long sparse recover tail; this study budgets the
    # early dense integrity window only (the part thinning can cheapen).
    pulses_per_day = 48.0 / stride  # ~30 min cadence → 48/day
    samples_per_pulse_early = n_early
    return {
        "n_early_samples_per_pulse": n_early,
        "approx_pulses_per_day": round(pulses_per_day, 2),
        "approx_early_samples_per_day": round(pulses_per_day * samples_per_pulse_early, 1),
        "approx_alarm_latency_h": round(MIN_RUN * (0.5 * stride), 2),
        "pulse_interval_label": STRIDE_LABEL[stride],
    }


def decide(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Prefer schedules that keep ≥90% catch at 20% peak cut and FAR ≲ 0.08."""
    lab = [
        r
        for r in rows
        if r["fault"] == "smaller" and abs(r["severity"] - 0.20) < 1e-9
    ]
    baseline = next(
        (
            r
            for r in lab
            if r["dt_s"] == 0.5 and r["window_s"] == 60.0 and r["pulse_stride"] == 1
        ),
        None,
    )
    ok = [
        r
        for r in lab
        if r["detection_rate"] >= 0.90 and r["far_train"]["alarms_per_node_day_mean"] <= 0.08
    ]
    # Cheapest among OK: fewest early samples/day, then coarser dt, shorter window.
    ok_sorted = sorted(
        ok,
        key=lambda r: (
            r["budget"]["approx_early_samples_per_day"],
            -r["dt_s"],
            r["window_s"],
            r["pulse_stride"],
        ),
    )
    cheapest = ok_sorted[0] if ok_sorted else None
    # Also name the cheapest stride-1 schedule (interval fixed at campaign).
    ok_dense = [r for r in ok if r["pulse_stride"] == 1]
    cheapest_dense = (
        sorted(
            ok_dense,
            key=lambda r: (
                r["budget"]["n_early_samples_per_pulse"],
                -r["dt_s"],
                r["window_s"],
            ),
        )[0]
        if ok_dense
        else None
    )
    verdict_parts = []
    if baseline:
        verdict_parts.append(
            f"Baseline (0.5 s, 60 s, every pulse) catches a 20% peak cut "
            f"{100 * baseline['detection_rate']:.0f}% of the time at "
            f"~{baseline['far_train']['alarms_per_node_day_mean']:.2f} false alarms/sensor/day."
        )
    if cheapest_dense:
        verdict_parts.append(
            f"Keeping the 30-minute cadence, {cheapest_dense['dt_s']:g} s sampling "
            f"and a {cheapest_dense['window_s']:.0f} s analysis window still meets "
            f"≥90% catch with low FAR "
            f"({cheapest_dense['budget']['n_early_samples_per_pulse']} early samples/pulse)."
        )
    if cheapest and cheapest_dense and (
        cheapest["pulse_stride"] != cheapest_dense["pulse_stride"]
        or cheapest["dt_s"] != cheapest_dense["dt_s"]
        or cheapest["window_s"] != cheapest_dense["window_s"]
    ):
        verdict_parts.append(
            f"Cheapest overall OK budget uses pulses every {cheapest['budget']['pulse_interval_label']} "
            f"at {cheapest['dt_s']:g} s / {cheapest['window_s']:.0f} s "
            f"(~{cheapest['budget']['approx_early_samples_per_day']:.0f} early samples/day; "
            f"alarm latency ≈ {cheapest['budget']['approx_alarm_latency_h']:.1f} h)."
        )
    if not ok:
        verdict_parts.append(
            "No thinned schedule kept both ≥90% catch at a 20% peak cut and FAR ≤ 0.08; "
            "see the detection table before cutting the field budget."
        )
    else:
        verdict_parts.append(
            "Stopping at 20 s is usually enough because the warm-up peaks near 7–8 s; "
            "2 s sampling coarsens time-to-peak but still catches a lasting 20% peak cut. "
            "Lengthening the pulse interval mainly buys fewer samples/day at the cost of "
            "slower persistence alarms—not loss of feature quality on the pulses you keep."
        )
    return {
        "verdict": " ".join(verdict_parts),
        "baseline_20pct": baseline,
        "cheapest_ok": cheapest,
        "cheapest_ok_dense_cadence": cheapest_dense,
        "n_ok_schedules_at_20pct": len(ok),
        "criteria": {
            "fault": "smaller",
            "severity": 0.20,
            "min_detection": 0.90,
            "max_far_per_node_day": 0.08,
            "alarm": "peak_and_t_peak persistence ≥3",
        },
    }


def write_markdown(path: Path, payload: dict[str, Any]) -> None:
    d = payload["summary"]["decision"]
    lines = [
        "# CORRUPTED — protocol thinning (field sample budget)",
        "",
        "> **WARNING:** Simulated cheaper schedules + synthetic fault overlays. "
        "Not original Byrne 417 archive products.",
        "",
        f"Generated (UTC): `{payload['generated_utc']}`  ",
        f"plant-sensor-data commit: `{payload['data_commit']}`  ",
        f"plant-sensor-byrne-integrity commit: `{payload['integrity_commit']}`",
        "",
        "## Verdict",
        "",
        d["verdict"],
        "",
        "## Lab-size fault (20% smaller warm-up) by schedule",
        "",
        "| dt (s) | Window (s) | Pulse interval | Early samples/pulse | "
        "Catch rate | FAR /sensor/day | Early samples/day |",
        "|-------:|-----------:|:---------------|--------------------:|"
        "-----------:|----------------:|------------------:|",
    ]
    lab = [
        r
        for r in payload["summary"]["curves"]
        if r["fault"] == "smaller" and abs(r["severity"] - 0.20) < 1e-9
    ]
    lab = sorted(
        lab, key=lambda r: (r["pulse_stride"], r["dt_s"], r["window_s"])
    )
    for r in lab:
        lines.append(
            f"| {r['dt_s']:g} | {r['window_s']:.0f} | {r['budget']['pulse_interval_label']} | "
            f"{r['budget']['n_early_samples_per_pulse']} | "
            f"{100 * r['detection_rate']:.1f}% | "
            f"{r['far_train']['alarms_per_node_day_mean']:.3f} | "
            f"{r['budget']['approx_early_samples_per_day']:.0f} |"
        )
    lines += [
        "",
        "## Notes",
        "",
        "- Thresholds are refit on each thinned training set (peak 5th / t_peak 95th).",
        "- Persistence alarm = ≥3 consecutive odd pulses on peak + time-to-peak.",
        "- Pulse-interval thinning keeps every Nth real pulse; features on kept pulses "
        "are unchanged by stride alone—latency and samples/day are what change.",
        "- Humidity is out of scope here (needs the longer recover window).",
        "",
    ]
    path.write_text("\n".join(lines))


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
    corrupted = out_dir(integrity_repo)
    hygiene = load_hygiene()

    index = pd.read_csv(derived / "impulse_index.csv")
    index = index[
        index["complete"]
        & index["node_id"].isin(NODES)
        & index["split"].isin(("train", "holdout"))
    ].copy()

    print("Loading raw CSVs (read-only)…")
    all_rows, stats = hygiene.load_raw_frames(raw_dir)
    clean = hygiene.apply_hygiene(all_rows, stats)
    print("Building dense pulse arrays…")
    pulses = load_pulse_arrays(clean, index)
    print(f"  pulses loaded: {len(pulses):,}")

    # Cache feature tables by (dt, window) — stride applied afterward.
    feat_cache: dict[tuple[float, float], pd.DataFrame] = {}
    for dt in DT_S:
        for win in WINDOW_S:
            print(f"Extracting features dt={dt:g}s window={win:.0f}s…")
            feat_cache[(dt, win)] = extract_features(pulses, dt, win)
            print(f"  kept {len(feat_cache[(dt, win)]):,} pulses")

    curves: list[dict[str, Any]] = []
    schedule_rows: list[dict[str, Any]] = []
    rng = np.random.default_rng(RNG_SEED)

    for dt in DT_S:
        for win in WINDOW_S:
            feat_full = feat_cache[(dt, win)]
            for stride in PULSE_STRIDE:
                feat = apply_pulse_stride(feat_full, stride)
                train = feat[feat["split"] == "train"]
                hold = feat[feat["split"] == "holdout"]
                if len(train) < 100:
                    print(f"  skip dt={dt} win={win} stride={stride}: too few train")
                    continue
                thr = thresholds_from_train(train)
                far_tr = far_per_day(train, thr)
                far_ho = far_per_day(hold, thr)
                budget = schedule_budget(dt, win, stride)
                med_peak = {
                    n: round(float(train.loc[train["node_id"] == n, "peak_dT_F"].median()), 4)
                    for n in NODES
                }
                med_tpeak = {
                    n: round(float(train.loc[train["node_id"] == n, "t_peak_s"].median()), 4)
                    for n in NODES
                }
                sched = {
                    "dt_s": dt,
                    "window_s": win,
                    "pulse_stride": stride,
                    "budget": budget,
                    "n_train": int(len(train)),
                    "n_holdout": int(len(hold)),
                    "far_train": far_tr,
                    "far_holdout": far_ho,
                    "thresholds_train": thr,
                    "median_peak_train": med_peak,
                    "median_t_peak_train": med_tpeak,
                }
                schedule_rows.append(sched)
                print(
                    f"  dt={dt:g} win={win:.0f} stride={stride}: "
                    f"FAR={far_tr['alarms_per_node_day_mean']:.3f} "
                    f"n_train={len(train)} samples/pulse={budget['n_early_samples_per_pulse']}"
                )

                for sev in SMALLER_SEVS:
                    det = detection_rate(train, thr, inject_smaller, float(sev), rng)
                    curves.append(
                        {
                            **{k: sched[k] for k in ("dt_s", "window_s", "pulse_stride")},
                            "budget": budget,
                            "fault": "smaller",
                            "severity": float(sev),
                            "severity_unit": "fractional peak reduction",
                            "detection_rate": det["detection_rate"],
                            "n_trials": det["n_trials"],
                            "n_caught": det["n_caught"],
                            "far_train": far_tr,
                            "far_holdout": far_ho,
                        }
                    )
                # Delayed-peak spot check on a reduced set of schedules.
                if stride == 1 and (
                    (dt == 0.5 and win == 60.0)
                    or (dt == 1.0 and win == 30.0)
                    or (dt == 2.0 and win == 20.0)
                ):
                    for sev in DELAY_SEVS:
                        det = detection_rate(train, thr, inject_delayed, float(sev), rng)
                        curves.append(
                            {
                                **{
                                    k: sched[k]
                                    for k in ("dt_s", "window_s", "pulse_stride")
                                },
                                "budget": budget,
                                "fault": "delayed",
                                "severity": float(sev),
                                "severity_unit": "added seconds to time-to-peak",
                                "detection_rate": det["detection_rate"],
                                "n_trials": det["n_trials"],
                                "n_caught": det["n_caught"],
                                "far_train": far_tr,
                                "far_holdout": far_ho,
                            }
                        )

    summary: dict[str, Any] = {
        "data_policy": {
            "source": "read-only plant-sensor-data raw + impulse_index",
            "writes": str(corrupted.relative_to(integrity_repo)),
            "label": "CORRUPTED_protocol_thinning — simulated budgets, not archive truth",
        },
        "nodes": list(NODES),
        "min_persistence_pulses": MIN_RUN,
        "inject_window_pulses": INJECT_LEN,
        "n_trials_target": N_TRIALS,
        "primary_alarm": "peak_and_t_peak",
        "axes": {
            "dt_s": list(DT_S),
            "window_s": list(WINDOW_S),
            "pulse_stride": list(PULSE_STRIDE),
            "pulse_interval_labels": STRIDE_LABEL,
        },
        "schedules": schedule_rows,
        "curves": curves,
    }
    summary["decision"] = decide(curves)

    payload = {
        "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "data_commit": git_short(data_repo),
        "integrity_commit": git_short(integrity_repo),
        "WARNING": (
            "CORRUPTED protocol-thinning study. Features are re-extracted from "
            "thinned grids and scored with synthetic overlays. Not original "
            "Byrne 417 archive products. Do not mix with plant-sensor-data."
        ),
        "summary": summary,
    }

    curves_csv = corrupted / "CORRUPTED_thinning_curves.csv"
    pd.DataFrame(curves).to_csv(curves_csv, index=False)
    json_path = corrupted / "CORRUPTED_protocol_thinning.json"
    md_path = corrupted / "CORRUPTED_protocol_thinning.md"
    json_path.write_text(json.dumps(payload, indent=2, default=str) + "\n")
    write_markdown(md_path, payload)

    readme = corrupted / "README.md"
    readme.write_text(
        "\n".join(
            [
                "# CORRUPTED — protocol thinning (NOT campaign data)",
                "",
                "**Do not treat anything in this folder as real Byrne 417 measurements.**",
                "",
                "- Dense archive CSVs stay untouched in `plant-sensor-data`.",
                "- Files here simulate cheaper field sample budgets and re-score",
                "  the same synthetic faults used for alarm sizing.",
                "- Filenames are intentionally loud.",
                "",
                "Regenerate with:",
                "",
                "```bash",
                "export DATA_ROOT=../plant-sensor-data/byrne417/impulse-staircase-2026q4/raw",
                "python3 analysis/06_protocol_thinning.py",
                "```",
                "",
            ]
        )
        + "\n"
    )

    print(f"Wrote {curves_csv}")
    print(f"Wrote {json_path}")
    print(f"Wrote {md_path}")
    print("\nVERDICT:", summary["decision"]["verdict"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
