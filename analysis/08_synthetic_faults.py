#!/usr/bin/env python3
"""Synthetic faults on quiet pulses — detection vs false-alarm curves.

IMPORTANT — data integrity
  • Never writes into plant-sensor-data.
  • Reads real derived features (read-only).
  • Writes ONLY under:
      plant-sensor-byrne-integrity/derived/CORRUPTED_synthetic_faults/
    which is explicitly labeled as corrupted / not campaign truth.

Method (feature-level overlay on real quiet pulses):
  1. Freeze odd/normal thresholds on settled training weeks (Sensors 11/12).
  2. Measure natural false-alarm rate of a ≥3-pulse persistence rule.
  3. On random quiet stretches, alter features to mimic smaller / delayed /
     slower / flatter / humidity-frozen pulses; sweep severity.
  4. Score peak height, time to peak, humidity agreement, humidity speed
     alone and in combinations; report catch rate vs FAR.

Decides: which alarm rule to prefer, and how large a lab disturbance must be.

Reads:   <campaign>/derived/simple_features.csv   (read-only)
Writes:  <integrity>/derived/CORRUPTED_synthetic_faults/*

Environment:
  DATA_ROOT — path to impulse-staircase-2026q4/raw (required; used only to
              locate the campaign derived/ folder)
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import numpy as np
import pandas as pd

NODES = ("Byrne417_11", "Byrne417_12")
LABELS = {"Byrne417_11": "Sensor 11", "Byrne417_12": "Sensor 12"}
MIN_RUN = 3
INJECT_LEN = 6  # plant a fault for 6 consecutive pulses (~3 h)
N_TRIALS = 250
RNG_SEED = 4172026

# Metrics from the simple-numbers decision (step 3), plus shape for comparison.
METRICS = (
    "peak_dT_F",
    "t_peak_s",
    "humidity_agreement",
    "humidity_speed",
    "shape_mismatch_F",
)
METRIC_LABEL = {
    "peak_dT_F": "Peak height",
    "t_peak_s": "Time to peak",
    "humidity_agreement": "Humidity agreement",
    "humidity_speed": "Humidity speed",
    "shape_mismatch_F": "Shape mismatch",
}

# Combinations to evaluate (names → metric lists).
COMBOS: dict[str, tuple[str, ...]] = {
    "peak_only": ("peak_dT_F",),
    "t_peak_only": ("t_peak_s",),
    "humidity_agreement_only": ("humidity_agreement",),
    "humidity_speed_only": ("humidity_speed",),
    "peak_and_t_peak": ("peak_dT_F", "t_peak_s"),
    "peak_and_humidity_agreement": ("peak_dT_F", "humidity_agreement"),
    "firmware_trio": ("peak_dT_F", "t_peak_s", "humidity_agreement"),
    "firmware_trio_plus_speed": (
        "peak_dT_F",
        "t_peak_s",
        "humidity_agreement",
        "humidity_speed",
    ),
    "shape_only": ("shape_mismatch_F",),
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


def out_dir(integrity_root: Path) -> Path:
    d = integrity_root / "derived" / "CORRUPTED_synthetic_faults"
    d.mkdir(parents=True, exist_ok=True)
    return d


def load_features(derived: Path) -> pd.DataFrame:
    path = derived / "simple_features.csv"
    if not path.is_file():
        raise SystemExit(f"Missing {path}; run analysis/03_simple_features.py first")
    df = pd.read_csv(path)
    df = df[df["node_id"].isin(NODES) & df["split"].isin(("train", "holdout"))].copy()
    df["heater_on_server_time"] = pd.to_datetime(
        df["heater_on_server_time"], utc=True, errors="coerce"
    )
    df["impulse_date"] = pd.to_datetime(df["impulse_date"]).dt.strftime("%Y-%m-%d")
    return df.sort_values(["node_id", "heater_on_server_time"]).reset_index(drop=True)


def thresholds_from_train(train: pd.DataFrame) -> dict[str, dict[str, float]]:
    """One-sided / two-sided odd rules matched to each metric's meaning."""
    thr: dict[str, dict[str, float]] = {}
    for node in NODES:
        g = train[train["node_id"] == node]
        thr[node] = {
            # Too-small peak (gain loss).
            "peak_dT_F_low": float(g["peak_dT_F"].quantile(0.05)),
            # Late peak.
            "t_peak_s_high": float(g["t_peak_s"].quantile(0.95)),
            # Humidity agreement far from ~1 (tight tails — P5/P95 was too chatty).
            "humidity_agreement_low": float(g["humidity_agreement"].quantile(0.01)),
            "humidity_agreement_high": float(g["humidity_agreement"].quantile(0.99)),
            # Slow humidity response.
            "humidity_speed_low": float(g["humidity_speed"].quantile(0.01)),
            # Large shape mismatch (offline comparator).
            "shape_mismatch_F_high": float(g["shape_mismatch_F"].quantile(0.99)),
        }
    return thr


def pulse_odd(row: pd.Series, thr: dict[str, float], metrics: tuple[str, ...]) -> bool:
    flags = []
    if "peak_dT_F" in metrics:
        flags.append(float(row["peak_dT_F"]) < thr["peak_dT_F_low"])
    if "t_peak_s" in metrics:
        flags.append(float(row["t_peak_s"]) > thr["t_peak_s_high"])
    if "humidity_agreement" in metrics:
        v = float(row["humidity_agreement"])
        flags.append(v < thr["humidity_agreement_low"] or v > thr["humidity_agreement_high"])
    if "humidity_speed" in metrics:
        flags.append(float(row["humidity_speed"]) < thr["humidity_speed_low"])
    if "shape_mismatch_F" in metrics:
        flags.append(float(row["shape_mismatch_F"]) > thr["shape_mismatch_F_high"])
    return any(flags)


def persistence_alarms(
    df: pd.DataFrame, thr_by_node: dict[str, dict[str, float]], metrics: tuple[str, ...]
) -> pd.DataFrame:
    """Return one row per persistence alarm (run of ≥ MIN_RUN odd pulses)."""
    rows = []
    for node, g in df.groupby("node_id", sort=False):
        g = g.sort_values("heater_on_server_time").reset_index(drop=True)
        thr = thr_by_node[node]
        odd = g.apply(lambda r: pulse_odd(r, thr, metrics), axis=1).to_numpy()
        start = None
        for i, flag in enumerate(odd):
            if flag and start is None:
                start = i
            if (not flag or i == len(odd) - 1) and start is not None:
                end = i if flag else i - 1
                if end - start + 1 >= MIN_RUN:
                    rows.append(
                        {
                            "node_id": node,
                            "n_pulses": int(end - start + 1),
                            "t_start": g.loc[start, "heater_on_server_time"],
                            "t_end": g.loc[end, "heater_on_server_time"],
                            "date_start": g.loc[start, "impulse_date"],
                        }
                    )
                start = None
    return pd.DataFrame(rows)


def far_per_day(
    df: pd.DataFrame, thr_by_node: dict[str, dict[str, float]], metrics: tuple[str, ...]
) -> dict[str, Any]:
    alarms = persistence_alarms(df, thr_by_node, metrics)
    n_days = df.groupby(["node_id", "impulse_date"]).ngroups / max(len(NODES), 1)
    # Count unique calendar days with ≥1 alarm on either sensor (union), and per-node.
    if alarms.empty:
        return {
            "n_alarms_total": 0,
            "alarms_per_node_day_mean": 0.0,
            "by_node_alarms": {n: 0 for n in NODES},
            "by_node_rate": {n: 0.0 for n in NODES},
            "n_calendar_days_per_node": {
                n: int(df.loc[df["node_id"] == n, "impulse_date"].nunique()) for n in NODES
            },
        }
    by_node = alarms.groupby("node_id").size().to_dict()
    node_days = {
        n: float(df.loc[df["node_id"] == n, "impulse_date"].nunique()) for n in NODES
    }
    rates = {
        n: (by_node.get(n, 0) / node_days[n]) if node_days[n] else 0.0 for n in NODES
    }
    return {
        "n_alarms_total": int(len(alarms)),
        "alarms_per_node_day_mean": round(float(np.mean(list(rates.values()))), 4),
        "by_node_alarms": {n: int(by_node.get(n, 0)) for n in NODES},
        "by_node_rate": {n: round(rates[n], 4) for n in NODES},
        "n_calendar_days_per_node": {n: int(node_days[n]) for n in NODES},
    }


# --- Fault injectors: operate on a copy of feature rows (never on disk raw) ---

Injector = Callable[[pd.DataFrame, float], pd.DataFrame]


def inject_smaller(chunk: pd.DataFrame, severity: float) -> pd.DataFrame:
    """Reduce temperature rise amplitude (weaker coupling). severity in [0,1)."""
    out = chunk.copy()
    scale = max(0.0, 1.0 - severity)
    out["peak_dT_F"] = out["peak_dT_F"] * scale
    out["cool_drop_F"] = out["cool_drop_F"] * scale
    out["warmth_F_s"] = out["warmth_F_s"] * scale
    # Shape looks more wrong as the peak collapses.
    out["shape_mismatch_F"] = out["shape_mismatch_F"] + severity * out["peak_dT_F"].clip(lower=0) * 0.5
    return out


def inject_delayed(chunk: pd.DataFrame, severity: float) -> pd.DataFrame:
    """Add seconds to time-to-peak. severity is delay in seconds."""
    out = chunk.copy()
    out["t_peak_s"] = out["t_peak_s"] + severity
    out["shape_mismatch_F"] = out["shape_mismatch_F"] + 0.01 * severity
    return out


def inject_slower(chunk: pd.DataFrame, severity: float) -> pd.DataFrame:
    """Stretch time-to-peak. severity is fractional stretch (0.5 → 1.5×)."""
    out = chunk.copy()
    out["t_peak_s"] = out["t_peak_s"] * (1.0 + severity)
    out["shape_mismatch_F"] = out["shape_mismatch_F"] + 0.02 * severity
    return out


def inject_flatter(chunk: pd.DataFrame, severity: float) -> pd.DataFrame:
    """Blunt the early rise: lower peak a bit, inflate shape mismatch."""
    out = chunk.copy()
    out["peak_dT_F"] = out["peak_dT_F"] * (1.0 - 0.4 * severity)
    out["shape_mismatch_F"] = out["shape_mismatch_F"] + severity * 0.15
    out["t_peak_s"] = out["t_peak_s"] + severity * 2.0
    return out


def inject_rh_freeze(chunk: pd.DataFrame, severity: float) -> pd.DataFrame:
    """Freeze / break humidity channel: push agreement and speed toward 0."""
    out = chunk.copy()
    out["humidity_agreement"] = out["humidity_agreement"] * (1.0 - severity)
    out["humidity_speed"] = out["humidity_speed"] * (1.0 - severity)
    out["rh_dip_pct"] = out["rh_dip_pct"] * (1.0 - severity)
    return out


FAULTS: dict[str, dict[str, Any]] = {
    "smaller": {
        "label": "Smaller warm-up (gain loss)",
        "plain": "Make the temperature rise smaller, as if heater coupling weakened.",
        "injector": inject_smaller,
        "severities": [0.10, 0.15, 0.20, 0.25, 0.30, 0.40, 0.50, 0.60],
        "severity_unit": "fractional peak reduction",
    },
    "delayed": {
        "label": "Delayed peak",
        "plain": "Push the temperature peak later in time.",
        "injector": inject_delayed,
        "severities": [1.0, 2.0, 3.0, 4.0, 6.0, 8.0, 10.0],
        "severity_unit": "added seconds to time-to-peak",
    },
    "slower": {
        "label": "Slower warm-up",
        "plain": "Stretch time-to-peak as if the board warmed more sluggishly.",
        "injector": inject_slower,
        "severities": [0.25, 0.50, 0.75, 1.00, 1.50, 2.00],
        "severity_unit": "fractional stretch of time-to-peak",
    },
    "flatter": {
        "label": "Flatter shape",
        "plain": "Blunt the early rise and make the curve look unlike the usual template.",
        "injector": inject_flatter,
        "severities": [0.25, 0.50, 0.75, 1.00, 1.50, 2.00],
        "severity_unit": "flattening strength (unitless scale)",
    },
    "rh_freeze": {
        "label": "Frozen / broken humidity",
        "plain": "Keep temperature intact but drive humidity agreement and speed toward zero.",
        "injector": inject_rh_freeze,
        "severities": [0.20, 0.40, 0.60, 0.80, 1.00],
        "severity_unit": "fractional collapse of humidity ratios",
    },
}


def sample_windows(
    g: pd.DataFrame, n_trials: int, length: int, rng: np.random.Generator
) -> list[np.ndarray]:
    """Indices of consecutive pulse windows within one sensor's timeline."""
    n = len(g)
    if n < length + 2:
        return []
    max_start = n - length
    starts = rng.choice(max_start, size=min(n_trials, max_start), replace=False)
    return [np.arange(s, s + length) for s in starts]


def detection_rate(
    df: pd.DataFrame,
    thr_by_node: dict[str, dict[str, float]],
    metrics: tuple[str, ...],
    injector: Injector,
    severity: float,
    rng: np.random.Generator,
) -> dict[str, Any]:
    """Fraction of planted fault windows caught by persistence (≥ MIN_RUN odd)."""
    caught = 0
    trials = 0
    for node in NODES:
        g = df[df["node_id"] == node].sort_values("heater_on_server_time").reset_index(drop=True)
        thr = thr_by_node[node]
        windows = sample_windows(g, N_TRIALS // len(NODES), INJECT_LEN, rng)
        for idxs in windows:
            chunk = injector(g.iloc[idxs].copy(), severity)
            odd = chunk.apply(lambda r: pulse_odd(r, thr, metrics), axis=1).to_numpy()
            # Persistence inside the planted window.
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


def choose_operating_point(curves: list[dict[str, Any]]) -> dict[str, Any]:
    """Prefer high detection with FAR ≤ ~0.05 alarms/node/day when possible."""
    far_cap = 0.05
    viable = [
        c
        for c in curves
        if c["far_train"]["alarms_per_node_day_mean"] <= far_cap
        and c["detection_rate"] >= 0.8
    ]
    if viable:
        # Smallest severity among high-detection / low-FAR points.
        viable.sort(key=lambda c: (c["severity"], -c["detection_rate"]))
        best = viable[0]
        return {
            "rule": best["combo"],
            "fault": best["fault"],
            "severity": best["severity"],
            "detection_rate": best["detection_rate"],
            "far_alarms_per_node_day": best["far_train"]["alarms_per_node_day_mean"],
            "note": (
                f"Earliest severity with ≥80% catch and ≤{far_cap} alarms/node/day "
                f"on training weeks."
            ),
        }
    # Fallback: best detection among firmware_trio curves with lowest FAR.
    trio = [c for c in curves if c["combo"] == "firmware_trio"]
    if not trio:
        trio = curves
    trio.sort(
        key=lambda c: (
            -c["detection_rate"],
            c["far_train"]["alarms_per_node_day_mean"],
            c["severity"],
        )
    )
    best = trio[0]
    return {
        "rule": best["combo"],
        "fault": best["fault"],
        "severity": best["severity"],
        "detection_rate": best["detection_rate"],
        "far_alarms_per_node_day": best["far_train"]["alarms_per_node_day_mean"],
        "note": "No point met the 80% catch / 0.05 FAR target; reporting best firmware_trio tradeoff.",
    }


def decide(summary: dict[str, Any]) -> dict[str, Any]:
    far = summary["false_alarm_rates"]
    # Primary temperature rule: peak (+ optional time-to-peak) keeps FAR low.
    temp_curves = [
        c
        for c in summary["detection_curves"]
        if c["fault"] == "smaller" and c["combo"] in ("peak_only", "peak_and_t_peak")
    ]
    op = choose_operating_point(temp_curves) if temp_curves else {}

    peak_gain = [
        c
        for c in summary["detection_curves"]
        if c["fault"] == "smaller" and c["combo"] == "peak_and_t_peak"
    ]
    lab = None
    for c in sorted(peak_gain, key=lambda x: x["severity"]):
        if (
            c["detection_rate"] >= 0.9
            and c["far_train"]["alarms_per_node_day_mean"] <= 0.1
        ):
            lab = {
                "fault": "smaller",
                "severity_fractional_peak_cut": c["severity"],
                "approx_peak_remaining": round(1.0 - c["severity"], 2),
                "detection_rate": c["detection_rate"],
                "far_alarms_per_node_day": c["far_train"]["alarms_per_node_day_mean"],
                "plain": (
                    f"Stage a lab disturbance that cuts peak height by about "
                    f"{100 * c['severity']:.0f}% (leaving ~{100 * (1 - c['severity']):.0f}% "
                    f"of normal). At that size, peak + time-to-peak with ≥{MIN_RUN}-pulse "
                    f"persistence caught {100 * c['detection_rate']:.0f}% of synthetic "
                    f"trials at ~{c['far_train']['alarms_per_node_day_mean']:.2f} "
                    f"false alarms per sensor per day on quiet training weeks."
                ),
            }
            break

    rh_far = far.get("humidity_agreement_only", {}).get("alarms_per_node_day_mean")
    temp_far = far.get("peak_and_t_peak", {}).get("alarms_per_node_day_mean")
    verdict = (
        f"Use a persistence rule of ≥{MIN_RUN} consecutive odd pulses. "
        "Make the primary alarm temperature-based: peak height below the training "
        "5th percentile and/or time-to-peak above the 95th (peak + time-to-peak). "
        "Keep humidity agreement as a separate self-check (outside the training "
        "1st–99th band), not OR-ed into the primary temperature alarm—combining "
        "them inflates false alarms. "
    )
    if lab:
        verdict += lab["plain"]
    verdict += (
        f" Quiet-week FAR is ~{temp_far} alarms/sensor/day for peak+time-to-peak "
        f"versus ~{rh_far} for humidity agreement alone."
    )

    return {
        "persistence_min_pulses": MIN_RUN,
        "recommended_primary_combo": "peak_and_t_peak",
        "recommended_primary_metrics": list(COMBOS["peak_and_t_peak"]),
        "recommended_humidity_combo": "humidity_agreement_only",
        "operating_point_gain": op,
        "lab_staging_hint": lab,
        "far_peak_and_t_peak_train": far.get("peak_and_t_peak", {}),
        "far_humidity_agreement_train": far.get("humidity_agreement_only", {}),
        "verdict": verdict,
    }


def write_markdown(path: Path, payload: dict[str, Any]) -> None:
    s = payload["summary"]
    d = s["decision"]
    lines = [
        "# CORRUPTED — synthetic faults (NOT campaign data)",
        "",
        "**This file summarizes software-altered pulses. It is not Byrne archive truth.**",
        "",
        f"Generated (UTC): `{payload['generated_utc']}`  ",
        f"plant-sensor-data commit (read-only source): `{payload['data_commit']}`  ",
        f"plant-sensor-byrne-integrity commit: `{payload['integrity_commit']}`",
        "",
        f"Trials per fault/severity/combo cell: ~{N_TRIALS} windows of {INJECT_LEN} pulses; "
        f"persistence ≥ {MIN_RUN} odd pulses.",
        "",
        "## Verdict",
        "",
        d["verdict"],
        "",
        "## Natural false alarms (no injection)",
        "",
        "| Rule | Train alarms/node/day | Holdout alarms/node/day |",
        "|------|-----------------------|-------------------------|",
    ]
    for combo, far in s["false_alarm_rates"].items():
        ho = s["false_alarm_rates_holdout"].get(combo, {})
        lines.append(
            f"| {combo} | {far.get('alarms_per_node_day_mean', float('nan')):.4f} | "
            f"{ho.get('alarms_per_node_day_mean', float('nan')):.4f} |"
        )

    lines += [
        "",
        "## Detection vs severity (peak + time-to-peak)",
        "",
        "| Fault | Severity | Detection rate | Train FAR /node/day |",
        "|-------|----------|----------------|---------------------|",
    ]
    for c in s["detection_curves"]:
        if c["combo"] != "peak_and_t_peak":
            continue
        lines.append(
            f"| {c['fault']} | {c['severity']} | {c['detection_rate']:.3f} | "
            f"{c['far_train']['alarms_per_node_day_mean']:.4f} |"
        )
    lines += [
        "",
        "## Detection vs severity (humidity agreement alone)",
        "",
        "| Fault | Severity | Detection rate | Train FAR /node/day |",
        "|-------|----------|----------------|---------------------|",
    ]
    for c in s["detection_curves"]:
        if c["combo"] != "humidity_agreement_only":
            continue
        lines.append(
            f"| {c['fault']} | {c['severity']} | {c['detection_rate']:.3f} | "
            f"{c['far_train']['alarms_per_node_day_mean']:.4f} |"
        )
    lines += ["", "## Lab staging hint", ""]
    if d.get("lab_staging_hint"):
        lines.append(d["lab_staging_hint"]["plain"])
    else:
        lines.append("See detection curves for the smallest reliable severity.")
    lines.append("")
    path.write_text("\n".join(lines) + "\n")


def main() -> int:
    raw = os.environ.get("DATA_ROOT")
    if not raw or not Path(raw).is_dir():
        print("Set DATA_ROOT to plant-sensor-data/.../raw", file=sys.stderr)
        return 1
    raw_dir = Path(raw).resolve()
    campaign = raw_dir.parent
    derived_src = campaign / "derived"
    data_repo = campaign.parents[1]
    integrity_repo = Path(__file__).resolve().parents[1]
    corrupted = out_dir(integrity_repo)

    # Loud banner so logs cannot be mistaken for archive writes.
    print("=" * 72)
    print("CORRUPTED SYNTHETIC FAULTS — read-only on plant-sensor-data")
    print(f"Writing ONLY to: {corrupted}")
    print("=" * 72)

    df = load_features(derived_src)
    train = df[df["split"] == "train"].copy()
    hold = df[df["split"] == "holdout"].copy()
    thr = thresholds_from_train(train)
    rng = np.random.default_rng(RNG_SEED)

    print("Computing natural false-alarm rates…")
    far_train: dict[str, Any] = {}
    far_hold: dict[str, Any] = {}
    for name, metrics in COMBOS.items():
        far_train[name] = far_per_day(train, thr, metrics)
        far_hold[name] = far_per_day(hold, thr, metrics)
        print(
            f"  FAR {name}: train={far_train[name]['alarms_per_node_day_mean']:.4f}/node/day"
        )

    print("Sweeping synthetic faults (feature overlays on real quiet pulses)…")
    curves: list[dict[str, Any]] = []
    # Focus combos for full sweep; still include singles for the thesis table.
    sweep_combos = [
        "peak_only",
        "t_peak_only",
        "humidity_agreement_only",
        "humidity_speed_only",
        "peak_and_t_peak",
        "firmware_trio",
        "firmware_trio_plus_speed",
        "shape_only",
    ]
    for fault_key, fault in FAULTS.items():
        for sev in fault["severities"]:
            for combo in sweep_combos:
                metrics = COMBOS[combo]
                det = detection_rate(
                    train, thr, metrics, fault["injector"], float(sev), rng
                )
                curves.append(
                    {
                        "fault": fault_key,
                        "fault_label": fault["label"],
                        "severity": float(sev),
                        "severity_unit": fault["severity_unit"],
                        "combo": combo,
                        "metrics": list(metrics),
                        "detection_rate": det["detection_rate"],
                        "n_trials": det["n_trials"],
                        "n_caught": det["n_caught"],
                        "far_train": far_train[combo],
                        "far_holdout": far_hold[combo],
                    }
                )
            trio = next(
                c
                for c in reversed(curves)
                if c["fault"] == fault_key
                and c["severity"] == float(sev)
                and c["combo"] == "firmware_trio"
            )
            print(
                f"  {fault_key} sev={sev}: firmware_trio detect={trio['detection_rate']:.3f}"
            )

    summary: dict[str, Any] = {
        "data_policy": {
            "source": "read-only plant-sensor-data derived/simple_features.csv",
            "writes": str(corrupted.relative_to(integrity_repo)),
            "label": "CORRUPTED_synthetic_faults — not campaign truth",
        },
        "nodes": list(NODES),
        "min_persistence_pulses": MIN_RUN,
        "inject_window_pulses": INJECT_LEN,
        "n_trials_target": N_TRIALS,
        "thresholds_train": thr,
        "false_alarm_rates": far_train,
        "false_alarm_rates_holdout": far_hold,
        "detection_curves": curves,
        "fault_types": {
            k: {
                "label": v["label"],
                "plain": v["plain"],
                "severities": v["severities"],
                "severity_unit": v["severity_unit"],
            }
            for k, v in FAULTS.items()
        },
        "combos": {k: list(v) for k, v in COMBOS.items()},
    }
    summary["decision"] = decide(summary)

    payload = {
        "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "data_commit": git_short(data_repo),
        "integrity_commit": git_short(integrity_repo),
        "WARNING": (
            "CORRUPTED synthetic-fault results. Not original Byrne 417 data. "
            "Do not mix with plant-sensor-data archive products."
        ),
        "summary": summary,
    }

    curves_df = pd.DataFrame(curves)
    curves_csv = corrupted / "CORRUPTED_detection_curves.csv"
    curves_df.to_csv(curves_csv, index=False)
    json_path = corrupted / "CORRUPTED_synthetic_faults.json"
    md_path = corrupted / "CORRUPTED_synthetic_faults.md"
    json_path.write_text(json.dumps(payload, indent=2, default=str) + "\n")
    write_markdown(md_path, payload)

    # Thresholds sidecar for reproducibility.
    (corrupted / "CORRUPTED_thresholds_train.json").write_text(
        json.dumps(
            {
                "WARNING": "Thresholds fit on real train features; used only to score CORRUPTED trials.",
                "thresholds": thr,
                "rules": {
                    "peak_dT_F": "odd if < train 5th percentile",
                    "t_peak_s": "odd if > train 95th percentile",
                    "humidity_agreement": "odd if outside train 1st–99th",
                    "humidity_speed": "odd if < train 1st percentile",
                    "shape_mismatch_F": "odd if > train 99th percentile",
                    "persistence": f">= {MIN_RUN} consecutive odd pulses",
                },
            },
            indent=2,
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
