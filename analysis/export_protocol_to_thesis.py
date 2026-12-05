#!/usr/bin/env python3
"""Export Workstream A protocol-assessment figures into the Overleaf sibling.

Writes PDF plots + ``.tex`` figure wrappers (with provenance comments) into
``plant-sensor-byrne-thesis/figures/``, and a section include under ``sections/``.

Requires ``analysis/01_protocol_assessment.py`` outputs in derived/.

Environment:
  DATA_ROOT   — path to impulse-staircase-2026q4/raw (required)
  THESIS_ROOT — path to plant-sensor-byrne-thesis (default: sibling folder)

Regenerate::

  export DATA_ROOT=../plant-sensor-data/byrne417/impulse-staircase-2026q4/raw
  export THESIS_ROOT=../plant-sensor-byrne-thesis
  python3 analysis/01_protocol_assessment.py
  python3 analysis/export_protocol_to_thesis.py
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
SCRIPT_REL = "analysis/export_protocol_to_thesis.py"
ASSESS_REL = "analysis/01_protocol_assessment.py"
HYGIENE_REL = "analysis/00_hygiene.py"
CAMPAIGN = "byrne417/impulse-staircase-2026q4"
NODES = ("Byrne417_11", "Byrne417_12", "Byrne417_10")
COLORS = {
    "Byrne417_11": "#1F8A65",
    "Byrne417_12": "#2E79B5",
    "Byrne417_10": "#C04848",
}
LABELS = {
    "Byrne417_11": "Sensor 11",
    "Byrne417_12": "Sensor 12",
    "Byrne417_10": "Sensor 10",
}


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


def resolve_paths() -> tuple[Path, Path, Path, Path, Path]:
    raw = os.environ.get("DATA_ROOT")
    if not raw or not Path(raw).is_dir():
        raise SystemExit(
            "Set DATA_ROOT to plant-sensor-data/.../impulse-staircase-2026q4/raw"
        )
    raw_dir = Path(raw).resolve()
    campaign = raw_dir.parent
    data_repo = campaign.parents[1]
    derived = campaign / "derived"
    index_path = derived / "impulse_index.csv"
    assess_path = derived / "protocol_assessment.json"
    if not index_path.is_file():
        raise SystemExit(f"Missing {index_path}; run {HYGIENE_REL} first")
    if not assess_path.is_file():
        raise SystemExit(f"Missing {assess_path}; run {ASSESS_REL} first")

    thesis_env = os.environ.get("THESIS_ROOT")
    if thesis_env:
        thesis = Path(thesis_env).resolve()
    else:
        thesis = INTEGRITY_ROOT.parent / "plant-sensor-byrne-thesis"
    if not thesis.is_dir():
        raise SystemExit(f"THESIS_ROOT not found: {thesis}")

    (thesis / "figures").mkdir(parents=True, exist_ok=True)
    (thesis / "sections").mkdir(parents=True, exist_ok=True)
    return raw_dir, index_path, assess_path, data_repo, thesis


def style_axes(ax: plt.Axes, xlabel: str, ylabel: str) -> None:
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)
    ax.grid(True, alpha=0.3)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)


def plot_peak_distribution(complete: pd.DataFrame, pdf: Path) -> None:
    fig, axes = plt.subplots(1, 3, figsize=(8.5, 3.2), sharey=False)
    bins = {
        "Byrne417_11": np.linspace(0.5, 1.8, 27),
        "Byrne417_12": np.linspace(0.5, 1.8, 27),
        "Byrne417_10": np.linspace(-0.05, 0.35, 21),
    }
    for ax, node in zip(axes, NODES):
        vals = complete.loc[complete["node_id"] == node, "peak_dT_F"]
        ax.hist(vals, bins=bins[node], color=COLORS[node], edgecolor="white", lw=0.4)
        ax.axvline(float(vals.median()), color="0.2", ls="--", lw=1.2)
        style_axes(ax, "Peak temperature rise (°F)", "Number of heat pulses")
        ax.set_title(LABELS[node], fontsize=11)
    fig.tight_layout()
    fig.savefig(pdf, format="pdf", bbox_inches="tight")
    plt.close(fig)


def plot_peak_over_drift(assess: dict, pdf: Path) -> None:
    nodes = assess["per_node"]
    labels = [LABELS[n] for n in NODES]
    peaks = [nodes[n]["peak_median_F"] for n in NODES]
    drifts = [nodes[n]["drift_30min_abs_median_F"] for n in NODES]
    ratios = [nodes[n]["peak_over_drift"] for n in NODES]
    x = np.arange(len(labels))
    w = 0.36
    fig, ax = plt.subplots(figsize=(7.2, 3.5))
    ax.bar(x - w / 2, peaks, w, color="#1F8A65", label="Peak rise after heat pulse")
    ax.bar(x + w / 2, drifts, w, color="#888888", label="Room change over 30 minutes")
    for i, r in enumerate(ratios):
        top = max(peaks[i], drifts[i])
        ax.text(i, top + 0.04, f"peak/drift = {r:.2f}", ha="center", fontsize=8, color="0.35")
    ax.set_xticks(x)
    ax.set_xticklabels(labels)
    style_axes(ax, "Sensor", "Temperature change (°F)")
    ax.legend(frameon=False, loc="upper right")
    ax.set_ylim(0, max(peaks + drifts) * 1.25)
    fig.tight_layout()
    fig.savefig(pdf, format="pdf", bbox_inches="tight")
    plt.close(fig)


def plot_uptime(assess: dict, pdf: Path) -> None:
    """Daily complete counts through the archive end (including pull day)."""
    series = assess["series"]
    dates = pd.to_datetime(series["dates"])
    fig, ax = plt.subplots(figsize=(7.2, 3.4))
    for node in NODES:
        ax.plot(
            dates,
            series["daily_complete_count"][node],
            color=COLORS[node],
            lw=1.5,
            label=LABELS[node],
        )
    ax.axhline(48, color="0.6", ls=":", lw=1)
    ax.text(dates[1], 48.6, "target ~48 / day", fontsize=8, color="0.45")
    style_axes(ax, "Date (UTC)", "Complete heat-pulse cycles per day")
    ax.set_ylim(30, 52)
    ax.legend(frameon=False, loc="lower right")
    fig.autofmt_xdate()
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
%             {CAMPAIGN}/derived/protocol_assessment.json
%   (built by plant-sensor-byrne-integrity/{HYGIENE_REL} then {ASSESS_REL})
%
% Analysis / export (regenerate figures from here):
%   repo:     github.com/elandahl/plant-sensor-byrne-integrity @ {integrity_commit}
%   script:   {SCRIPT_REL}
%   depends:  {ASSESS_REL}  →  derived/protocol_assessment.json
%             {HYGIENE_REL}  →  derived/impulse_index.csv
%
% Thesis sink (this Overleaf-thin repo):
%   repo:     github.com/elandahl/plant-sensor-byrne-thesis @ {thesis_commit}
%   pdf:      figures/{pdf_name}
%
% Regenerate (from plant-sensor-byrne-integrity):
%   export DATA_ROOT=../plant-sensor-data/{CAMPAIGN}/raw
%   export THESIS_ROOT=../plant-sensor-byrne-thesis
%   python3 {ASSESS_REL}                 # if protocol_assessment.json is stale
%   python3 {SCRIPT_REL}
%
% Exported (UTC): {exported_utc}
% Change a label/format: edit {SCRIPT_REL} (or this wrapper), re-run export, commit thesis.
% Change the analysis: edit {ASSESS_REL} / {HYGIENE_REL}, rebuild, then export.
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


def write_section(path: Path, assess: dict) -> None:
    v = assess["verdict"]
    n10 = assess["per_node"]["Byrne417_10"]
    n11 = assess["per_node"]["Byrne417_11"]
    n12 = assess["per_node"]["Byrne417_12"]
    up = assess["uptime"]
    body = f"""% =============================================================================
% SECTION PROVENANCE
% =============================================================================
% Section: Workstream A protocol assessment figures and short verdict.
%
% Upstream plan: plant-sensor-byrne-integrity/protocols/PLAN.md §2 (Workstream A)
% Data: plant-sensor-data {CAMPAIGN}/derived/protocol_assessment.json
% Export: plant-sensor-byrne-integrity/{SCRIPT_REL}
% Canvas (interactive twin): ~/.cursor/projects/.../canvases/byrne-protocol-assessment.canvas.tsx
%   (Cursor project store — not synced to Overleaf)
% =============================================================================

\\section{{Protocol assessment}}

{v['summary']}

Acquisition coverage is high: complete-cycle fraction
{up['complete_fraction']:.4f} over {up['science_days']} science days with no
missing calendar days.
Sensor~11 mean peak rise is
${n11['peak_mean_F']:.2f}\\pm{n11['peak_std_F']:.2f}\\,^\\circ\\mathrm{{F}}$
(median ${n11['peak_median_F']:.2f}$; peak/drift
${n11['peak_over_drift']:.1f}$); Sensor~12 is
${n12['peak_mean_F']:.2f}\\pm{n12['peak_std_F']:.2f}\\,^\\circ\\mathrm{{F}}$
(median ${n12['peak_median_F']:.2f}$; peak/drift
${n12['peak_over_drift']:.1f}$). Sensor~10 remains weakly coupled
(${n10['peak_mean_F']:.3f}\\pm{n10['peak_std_F']:.3f}\\,^\\circ\\mathrm{{F}}$,
median ${n10['peak_median_F']:.3f}$; peak/drift
${n10['peak_over_drift']:.2f}$) and should be re-placed before PRBS scoring.

\\input{{figures/fig-protocol-peak-distribution}}
\\input{{figures/fig-protocol-peak-over-drift}}
\\input{{figures/fig-protocol-uptime}}

\\subsection*{{Why some days fall below 48 pulses}}

Most small dips on the daily count chart are not failures.
The heaters run about every thirty minutes on a fixed schedule.
Depending on how that schedule lines up with the calendar day, a
UTC day can land 47 pulses instead of 48 even when nothing was
offline. That is expected software timing, not a dropout. It can
look like ``only one sensor dipped'' on a given day simply because
the three sensors are slightly out of step with each other.

The clear real outage is 24~October (the deeper dip near late
October). Overnight, all three sensors stopped posting together for
roughly an hour, then came back together. That pattern points to
something shared in the room---for example the Wi-Fi, the Raspberry~Pi
that collects the data, or a brief power blip---not a single bad
sensor board. The archive does not record which of those it was.

The archive ends on 4~December when the files were copied from the lab
Pi; that day therefore shows fewer pulses than a full 48-cycle day. That
is simply when data collection for this archive stopped---not a hygiene
or uptime fault.
"""
    path.write_text(body)


def main() -> int:
    _raw, index_path, assess_path, data_repo, thesis = resolve_paths()
    assess = json.loads(assess_path.read_text())
    idx = pd.read_csv(index_path)
    complete = idx.loc[idx["complete"]].copy()

    data_commit = git_short(data_repo)
    integrity_commit = git_short(INTEGRITY_ROOT)
    thesis_commit = git_short(thesis)
    exported_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    fig_dir = thesis / "figures"

    figures = [
        {
            "id": "protocol-peak-distribution",
            "pdf": "fig-protocol-peak-distribution.pdf",
            "tex": "fig-protocol-peak-distribution.tex",
            "label": "fig:protocol-peak-distribution",
            "what": "Histograms of early-window peak temperature rise (°F) for Sensors 10/11/12; dashed line = median.",
            "caption": (
                "Distribution of early-window peak temperature rise after each heat pulse. "
                "Dashed lines mark the median. Sensors~11 and~12 cluster near "
                "$1.1$--$1.2\\,^\\circ\\mathrm{F}$; Sensor~10 sits near $0.08\\,^\\circ\\mathrm{F}$."
            ),
            "plot": lambda p: plot_peak_distribution(complete, p),
        },
        {
            "id": "protocol-peak-over-drift",
            "pdf": "fig-protocol-peak-over-drift.pdf",
            "tex": "fig-protocol-peak-over-drift.tex",
            "label": "fig:protocol-peak-over-drift",
            "what": "Median peak rise vs median |30-min room drift| with peak/drift ratio annotation per sensor.",
            "caption": (
                "Typical peak temperature rise after a heat pulse versus typical absolute "
                "room temperature change over thirty minutes. Integrity scoring needs the "
                "peak to exceed room drift; Sensor~10 fails that test."
            ),
            "plot": lambda p: plot_peak_over_drift(assess, p),
        },
        {
            "id": "protocol-uptime",
            "pdf": "fig-protocol-uptime.pdf",
            "tex": "fig-protocol-uptime.tex",
            "label": "fig:protocol-uptime",
            "what": (
                "Daily complete heat-pulse cycle counts per sensor (uptime / cadence), "
                "through the archive pull on 4 December."
            ),
            "caption": (
                "Complete heat-pulse cycles recorded each day for the three Byrne Hall~417 "
                "sensors. The dotted line marks the nominal cadence of about 48 cycles per "
                "sensor per day. 4~December is shorter because the archive pull ended that "
                "afternoon---not because of an uptime fault."
            ),
            "plot": lambda p: plot_uptime(assess, p),
        },
    ]

    written: list[str] = []
    for fig in figures:
        pdf_path = fig_dir / fig["pdf"]
        fig["plot"](pdf_path)
        write_figure_tex(
            fig_dir / fig["tex"],
            figure_id=fig["id"],
            pdf_name=fig["pdf"],
            caption=fig["caption"],
            label=fig["label"],
            what=fig["what"],
            data_commit=data_commit,
            integrity_commit=integrity_commit,
            thesis_commit=thesis_commit,
            exported_utc=exported_utc,
        )
        written.append(fig["pdf"])
        print(f"Wrote {pdf_path}")

    write_section(thesis / "sections" / "02-protocol-assessment.tex", assess)

    # Ensure main.tex includes the new section once.
    main_tex = thesis / "main.tex"
    text = main_tex.read_text()
    include = "\\input{sections/02-protocol-assessment}"
    if include not in text:
        if "\\input{sections/01-hygiene-figures}" in text:
            text = text.replace(
                "\\input{sections/01-hygiene-figures}",
                "\\input{sections/01-hygiene-figures}\n\n" + include,
            )
        else:
            text = text.replace("\\end{document}", include + "\n\n\\end{document}")
        main_tex.write_text(text)
        print(f"Updated {main_tex}")

    manifest = thesis / "figures" / "PROTOCOL_EXPORT_MANIFEST.txt"
    manifest.write_text(
        "\n".join(
            [
                f"% Auto-generated by plant-sensor-byrne-integrity/{SCRIPT_REL}",
                "% Do not hand-edit; re-run the export script.",
                f"% exported_utc: {exported_utc}",
                f"% plant-sensor-data: {data_commit}",
                f"% plant-sensor-byrne-integrity: {integrity_commit}",
                f"% figures: {', '.join(written)}",
                "",
            ]
        )
    )
    print(f"Wrote {manifest}")
    print(f"Wrote {thesis / 'sections' / '02-protocol-assessment.tex'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
