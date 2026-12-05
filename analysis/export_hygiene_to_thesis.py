#!/usr/bin/env python3
"""Export Byrne 417 hygiene figures into the thin Overleaf sibling repo.

Writes PDF plots + ``.tex`` figure wrappers (with provenance comments) into
``plant-sensor-byrne-thesis/figures/``.

Environment:
  DATA_ROOT   — path to impulse-staircase-2026q4/raw (required)
  THESIS_ROOT — path to plant-sensor-byrne-thesis (default: sibling folder)

Regenerate::

  export DATA_ROOT=../plant-sensor-data/byrne417/impulse-staircase-2026q4/raw
  export THESIS_ROOT=../plant-sensor-byrne-thesis
  python3 analysis/export_hygiene_to_thesis.py
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

INTEGRITY_ROOT = Path(__file__).resolve().parents[1]
SCRIPT_REL = "analysis/export_hygiene_to_thesis.py"
HYGIENE_REL = "analysis/00_hygiene.py"
CAMPAIGN = "byrne417/impulse-staircase-2026q4"


def git_short(repo: Path) -> str:
    try:
        out = subprocess.check_output(
            ["git", "-C", str(repo), "rev-parse", "--short", "HEAD"],
            text=True,
            stderr=subprocess.DEVNULL,
        )
        return out.strip()
    except (subprocess.CalledProcessError, FileNotFoundError):
        return "UNKNOWN"


def resolve_paths() -> tuple[Path, Path, Path, Path]:
    raw = os.environ.get("DATA_ROOT")
    if not raw or not Path(raw).is_dir():
        raise SystemExit(
            "Set DATA_ROOT to plant-sensor-data/.../impulse-staircase-2026q4/raw"
        )
    raw_dir = Path(raw).resolve()
    campaign = raw_dir.parent
    data_repo = campaign.parents[1]  # .../plant-sensor-data
    index_path = campaign / "derived" / "impulse_index.csv"
    if not index_path.is_file():
        raise SystemExit(f"Missing {index_path}; run analysis/00_hygiene.py first")

    thesis_env = os.environ.get("THESIS_ROOT")
    if thesis_env:
        thesis = Path(thesis_env).resolve()
    else:
        thesis = INTEGRITY_ROOT.parent / "plant-sensor-byrne-thesis"
    if not thesis.is_dir():
        raise SystemExit(f"THESIS_ROOT not found: {thesis}")

    fig_dir = thesis / "figures"
    fig_dir.mkdir(parents=True, exist_ok=True)
    return raw_dir, index_path, data_repo, thesis


def load_index(index_path: Path) -> pd.DataFrame:
    idx = pd.read_csv(index_path)
    c = idx.loc[idx["complete"]].copy()
    c["impulse_date"] = pd.to_datetime(c["impulse_date"])
    return c


def example_curves(raw_dir: Path) -> dict[str, dict[str, list[float]]]:
    """One shared heat pulse: 2026-11-01, firmware impulse_id 400."""
    import csv

    path = raw_dir / "2026-11-01.csv"
    wanted = {("Byrne417_10", 400), ("Byrne417_11", 400), ("Byrne417_12", 400)}
    curves: dict[str, list[tuple[float, float]]] = {
        "Byrne417_10": [],
        "Byrne417_11": [],
        "Byrne417_12": [],
    }
    with path.open() as f:
        for row in csv.DictReader(f):
            rj = json.loads(row["readings_json"])
            key = (row["node_id"], rj.get("impulse_id"))
            if key in wanted and "temperature_F" in rj:
                curves[row["node_id"]].append(
                    (float(rj["impulse_t_s"]), float(rj["temperature_F"]))
                )

    out: dict[str, dict[str, list[float]]] = {}
    for node, pts in curves.items():
        pts = sorted(set(pts), key=lambda p: p[0])
        base = [p[1] for p in pts if p[0] <= 0.0]
        b = sum(base) / len(base)
        t, dT = [], []
        for i, (tt, yy) in enumerate(pts):
            if tt > 120:
                break
            if tt <= 60 and (i % 2 == 0 or tt in (-2, 0, 0.5, 5, 7, 8, 15, 20, 30, 60)):
                t.append(tt)
                dT.append(yy - b)
            elif tt > 60:
                t.append(tt)
                dT.append(yy - b)
        out[node] = {"t": t, "dT": dT}
    return out


def style_axes(ax: plt.Axes, xlabel: str, ylabel: str) -> None:
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)
    ax.grid(True, alpha=0.3)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)


def plot_example_pulse(curves: dict, pdf: Path) -> None:
    fig, ax = plt.subplots(figsize=(7.2, 3.6))
    colors = {
        "Byrne417_11": "#1F8A65",
        "Byrne417_12": "#2E79B5",
        "Byrne417_10": "#C04848",
    }
    labels = {
        "Byrne417_11": "Sensor 11",
        "Byrne417_12": "Sensor 12",
        "Byrne417_10": "Sensor 10",
    }
    ax.axvspan(0.5, 5.0, color="0.85", zorder=0)
    for node in ("Byrne417_11", "Byrne417_12", "Byrne417_10"):
        ax.plot(
            curves[node]["t"],
            curves[node]["dT"],
            color=colors[node],
            lw=1.8,
            label=labels[node],
        )
    style_axes(
        ax,
        "Time after heater start (seconds)",
        "Temperature rise (°F)",
    )
    ax.set_xlim(-2, 120)
    ymax = ax.get_ylim()[1]
    ax.text(2.75, ymax * 0.92, "heater on", ha="center", fontsize=8, color="0.4")
    ax.legend(frameon=False, loc="upper right")
    fig.tight_layout()
    fig.savefig(pdf, format="pdf", bbox_inches="tight")
    plt.close(fig)


def plot_daily_peaks(complete: pd.DataFrame, pdf: Path) -> None:
    # Sensors 11 and 12 only — Sensor 10 is acknowledged in the example pulse, then dropped.
    daily = complete.groupby(["impulse_date", "node_id"])["peak_dT_F"].median().unstack()
    fig, ax = plt.subplots(figsize=(7.2, 3.6))
    colors = {"Byrne417_11": "#1F8A65", "Byrne417_12": "#2E79B5"}
    labels = {"Byrne417_11": "Sensor 11", "Byrne417_12": "Sensor 12"}
    for node in ("Byrne417_11", "Byrne417_12"):
        ax.plot(daily.index, daily[node], color=colors[node], lw=1.6, label=labels[node])
    settled = pd.Timestamp("2026-10-16")
    ax.axvline(settled, color="0.5", ls="--", lw=1)
    style_axes(ax, "Date", "Typical peak temperature rise (°F)")
    ymax = ax.get_ylim()[1]
    ax.text(settled, ymax * 0.96, "  usual period begins", fontsize=8, color="0.45")
    ax.legend(frameon=False, loc="center right")
    fig.autofmt_xdate()
    fig.tight_layout()
    fig.savefig(pdf, format="pdf", bbox_inches="tight")
    plt.close(fig)


def plot_peak_vs_room(complete: pd.DataFrame, pdf: Path) -> None:
    rows = []
    for node, label in (
        ("Byrne417_11", "Sensor 11"),
        ("Byrne417_12", "Sensor 12"),
    ):
        g = complete.loc[complete["node_id"] == node]
        rows.append(
            (
                label,
                float(g["peak_dT_F"].median()),
                float(g["drift_30min_F"].abs().median()),
            )
        )
    labels = [r[0] for r in rows]
    peaks = [r[1] for r in rows]
    rooms = [r[2] for r in rows]
    x = np.arange(len(labels))
    w = 0.36
    fig, ax = plt.subplots(figsize=(7.2, 3.4))
    ax.bar(x - w / 2, peaks, w, color="#1F8A65", label="Peak rise after heat pulse")
    ax.bar(x + w / 2, rooms, w, color="#888888", label="Room change over 30 minutes")
    ax.set_xticks(x)
    ax.set_xticklabels(labels)
    style_axes(ax, "Sensor", "Temperature change (°F)")
    ax.legend(frameon=False)
    fig.tight_layout()
    fig.savefig(pdf, format="pdf", bbox_inches="tight")
    plt.close(fig)


def provenance_block(
    *,
    figure_id: str,
    pdf_name: str,
    what: str,
    data_commit: str,
    integrity_commit: str,
    thesis_commit: str,
    exported_utc: str,
) -> str:
    return f"""% =============================================================================
% FIGURE PROVENANCE — {figure_id}
% =============================================================================
% What: {what}
%
% Data (immutable archive):
%   repo:     github.com/elandahl/plant-sensor-data @ {data_commit}
%   campaign: {CAMPAIGN}/
%   derived:  {CAMPAIGN}/derived/impulse_index.csv
%   (built by plant-sensor-byrne-integrity/{HYGIENE_REL})
%
% Analysis / export (regenerate figures from here):
%   repo:     github.com/elandahl/plant-sensor-byrne-integrity @ {integrity_commit}
%   script:   {SCRIPT_REL}
%   depends:  {HYGIENE_REL}  →  derived/impulse_index.csv
%
% Thesis sink (this Overleaf-thin repo):
%   repo:     github.com/elandahl/plant-sensor-byrne-thesis @ {thesis_commit}
%   pdf:      figures/{pdf_name}
%
% Regenerate (from plant-sensor-byrne-integrity):
%   export DATA_ROOT=../plant-sensor-data/{CAMPAIGN}/raw
%   export THESIS_ROOT=../plant-sensor-byrne-thesis
%   python3 {HYGIENE_REL}          # if impulse_index.csv is stale
%   python3 {SCRIPT_REL}
%
% Exported (UTC): {exported_utc}
% Change a label/format: edit {SCRIPT_REL} (or this wrapper), re-run export, commit thesis.
% Change the analysis: edit {HYGIENE_REL} / upstream scripts, rebuild index, then export.
% =============================================================================
"""


def write_figure_tex(
    path: Path,
    *,
    figure_id: str,
    pdf_name: str,
    caption: str,
    label: str,
    what: str,
    data_commit: str,
    integrity_commit: str,
    thesis_commit: str,
    exported_utc: str,
) -> None:
    body = provenance_block(
        figure_id=figure_id,
        pdf_name=pdf_name,
        what=what,
        data_commit=data_commit,
        integrity_commit=integrity_commit,
        thesis_commit=thesis_commit,
        exported_utc=exported_utc,
    )
    body += f"""
\\begin{{figure}}[htbp]
  \\centering
  \\includegraphics[width=\\linewidth]{{figures/{pdf_name}}}
  \\caption{{{caption}}}
  \\label{{{label}}}
\\end{{figure}}
"""
    path.write_text(body)


def write_manifest(
    thesis: Path,
    *,
    data_commit: str,
    integrity_commit: str,
    exported_utc: str,
    figures: list[str],
) -> None:
    lines = [
        "% Auto-generated by plant-sensor-byrne-integrity/analysis/export_hygiene_to_thesis.py",
        "% Do not hand-edit; re-run the export script.",
        f"% exported_utc: {exported_utc}",
        f"% plant-sensor-data: {data_commit}",
        f"% plant-sensor-byrne-integrity: {integrity_commit}",
        f"% figures: {', '.join(figures)}",
        "",
    ]
    (thesis / "figures" / "EXPORT_MANIFEST.txt").write_text("\n".join(lines))


def main() -> int:
    raw_dir, index_path, data_repo, thesis = resolve_paths()
    complete = load_index(index_path)
    curves = example_curves(raw_dir)

    data_commit = git_short(data_repo)
    integrity_commit = git_short(INTEGRITY_ROOT)
    thesis_commit = git_short(thesis)
    exported_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    fig_dir = thesis / "figures"
    specs = [
        {
            "id": "example-heat-pulse",
            "pdf": "fig-example-heat-pulse.pdf",
            "tex": "fig-example-heat-pulse.tex",
            "label": "fig:example-heat-pulse",
            "caption": (
                "Temperature rise after one ordinary heat pulse (1~November~2026). "
                "The shaded band marks when the heater was on. Sensors~11 and~12 "
                "warm by about $1\\,^\\circ\\mathrm{F}$. Sensor~10 barely moves; "
                "after this figure we set it aside."
            ),
            "what": (
                "Example heat-pulse temperature-rise curves (baseline-subtracted) "
                "for Byrne417_10/11/12 on 2026-11-01, firmware impulse_id 400; "
                "first 120 s. Sensor 10 shown once, then dropped from later figures."
            ),
            "plot": lambda pdf: plot_example_pulse(curves, pdf),
        },
        {
            "id": "daily-peak-rise",
            "pdf": "fig-daily-peak-rise.pdf",
            "tex": "fig-daily-peak-rise.tex",
            "label": "fig:daily-peak-rise",
            "caption": (
                "Day-by-day typical peak temperature rise in the first twenty seconds "
                "after each heat pulse, for Sensors~11 and~12. The first two science "
                "days sit lower; from 16~October (dashed line) the warm-up stays steady "
                "through the archive pull on 4~December."
            ),
            "what": (
                "Daily median early-window peak temperature rise (°F) for Sensors 11 "
                "and 12 from complete cycles in derived/impulse_index.csv."
            ),
            "plot": lambda pdf: plot_daily_peaks(complete, pdf),
        },
        {
            "id": "peak-vs-room",
            "pdf": "fig-peak-vs-room.pdf",
            "tex": "fig-peak-vs-room.tex",
            "label": "fig:peak-vs-room",
            "caption": (
                "Typical peak temperature rise after a heat pulse compared with how "
                "much the room itself usually changes over a full thirty minutes. "
                "On Sensors~11 and~12 the early peak is several times larger than "
                "that room drift, which is why integrity checks use the early window."
            ),
            "what": (
                "Median early peak ΔT vs median |30-min baseline-to-end drift| "
                "for Sensors 11 and 12 from complete cycles."
            ),
            "plot": lambda pdf: plot_peak_vs_room(complete, pdf),
        },
    ]

    written: list[str] = []
    for spec in specs:
        pdf_path = fig_dir / spec["pdf"]
        tex_path = fig_dir / spec["tex"]
        spec["plot"](pdf_path)
        write_figure_tex(
            tex_path,
            figure_id=spec["id"],
            pdf_name=spec["pdf"],
            caption=spec["caption"],
            label=spec["label"],
            what=spec["what"],
            data_commit=data_commit,
            integrity_commit=integrity_commit,
            thesis_commit=thesis_commit,
            exported_utc=exported_utc,
        )
        written.append(spec["pdf"])
        print(f"wrote {pdf_path.name} + {tex_path.name}")

    write_manifest(
        thesis,
        data_commit=data_commit,
        integrity_commit=integrity_commit,
        exported_utc=exported_utc,
        figures=written,
    )
    print(f"thesis figures → {fig_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
