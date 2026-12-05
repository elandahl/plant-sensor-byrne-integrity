#!/usr/bin/env python3
"""Export Workstream H shape-score figures into the Overleaf sibling.

Writes PDF plots + ``.tex`` wrappers (with provenance) and a section include.

Requires ``analysis/02_shape_score.py`` outputs in derived/.

Environment:
  DATA_ROOT   — path to impulse-staircase-2026q4/raw (required)
  THESIS_ROOT — path to plant-sensor-byrne-thesis (default: sibling folder)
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
SCRIPT_REL = "analysis/export_shape_to_thesis.py"
SHAPE_REL = "analysis/02_shape_score.py"
HYGIENE_REL = "analysis/00_hygiene.py"
CAMPAIGN = "byrne417/impulse-staircase-2026q4"
# Thesis figures focus on Sensors 11 and 12.
NODES = ("Byrne417_11", "Byrne417_12")
COLORS = {
    "Byrne417_11": "#1F8A65",
    "Byrne417_12": "#2E79B5",
}
LABELS = {
    "Byrne417_11": "Sensor 11",
    "Byrne417_12": "Sensor 12",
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


def resolve_paths() -> tuple[Path, Path, Path, Path]:
    raw = os.environ.get("DATA_ROOT")
    if not raw or not Path(raw).is_dir():
        raise SystemExit(
            "Set DATA_ROOT to plant-sensor-data/.../impulse-staircase-2026q4/raw"
        )
    raw_dir = Path(raw).resolve()
    campaign = raw_dir.parent
    data_repo = campaign.parents[1]
    derived = campaign / "derived"
    scores_path = derived / "shape_scores.csv"
    tmpl_path = derived / "shape_templates.json"
    if not scores_path.is_file() or not tmpl_path.is_file():
        raise SystemExit(f"Missing shape outputs; run {SHAPE_REL} first")

    thesis_env = os.environ.get("THESIS_ROOT")
    thesis = (
        Path(thesis_env).resolve()
        if thesis_env
        else INTEGRITY_ROOT.parent / "plant-sensor-byrne-thesis"
    )
    if not thesis.is_dir():
        raise SystemExit(f"THESIS_ROOT not found: {thesis}")
    (thesis / "figures").mkdir(parents=True, exist_ok=True)
    (thesis / "sections").mkdir(parents=True, exist_ok=True)
    return scores_path, tmpl_path, data_repo, thesis


def style_axes(ax: plt.Axes, xlabel: str, ylabel: str) -> None:
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)
    ax.grid(True, alpha=0.3)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)


def plot_templates(tmpl: dict, pdf: Path) -> None:
    grid = np.asarray(tmpl["grid_s"], dtype=float)
    fig, ax = plt.subplots(figsize=(7.2, 3.6))
    for node in NODES:
        y = np.asarray(tmpl["nodes"][node]["median_dT_F"], dtype=float)
        ax.plot(grid, y, color=COLORS[node], lw=1.8, label=LABELS[node])
    ax.axvspan(0.0, 5.0, color="0.85", zorder=0)
    ymax = ax.get_ylim()[1]
    ax.text(2.5, ymax * 0.92, "heater on", ha="center", fontsize=8, color="0.4")
    style_axes(
        ax,
        "Time after heater start (seconds)",
        "Usual temperature rise (°F)",
    )
    ax.legend(frameon=False, loc="upper right")
    fig.tight_layout()
    fig.savefig(pdf, format="pdf", bbox_inches="tight")
    plt.close(fig)


def plot_daily_rms(scores: pd.DataFrame, pdf: Path) -> None:
    s = scores.copy()
    s["impulse_date"] = pd.to_datetime(s["impulse_date"])
    daily = (
        s.groupby(["impulse_date", "node_id"])["rms_to_train_template_F"]
        .median()
        .unstack()
    )
    fig, ax = plt.subplots(figsize=(7.2, 3.6))
    for node in NODES:
        ax.plot(
            daily.index,
            daily[node],
            color=COLORS[node],
            lw=1.5,
            label=LABELS[node],
        )
    settled = pd.Timestamp("2026-10-16")
    ax.axvline(settled, color="0.5", ls="--", lw=1)
    style_axes(
        ax,
        "Date",
        "How far from the usual warm-up (°F)",
    )
    ymax = ax.get_ylim()[1]
    ax.text(settled, ymax * 0.96, "  usual period begins", fontsize=8, color="0.45")
    ax.legend(frameon=False, loc="upper right")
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
%   derived:  {CAMPAIGN}/derived/shape_scores.csv
%             {CAMPAIGN}/derived/shape_templates.json
%   (built by plant-sensor-byrne-integrity/{SHAPE_REL})
%
% Analysis / export (regenerate figures from here):
%   repo:     github.com/elandahl/plant-sensor-byrne-integrity @ {integrity_commit}
%   script:   {SCRIPT_REL}
%   depends:  {SHAPE_REL} → shape_scores / shape_templates
%             {HYGIENE_REL} → impulse_index.csv
%
% Thesis sink (this Overleaf-thin repo):
%   repo:     github.com/elandahl/plant-sensor-byrne-thesis @ {thesis_commit}
%   pdf:      figures/{pdf_name}
%
% Regenerate (from plant-sensor-byrne-integrity):
%   export DATA_ROOT=../plant-sensor-data/{CAMPAIGN}/raw
%   export THESIS_ROOT=../plant-sensor-byrne-thesis
%   python3 {SHAPE_REL}
%   python3 {SCRIPT_REL}
%
% Exported (UTC): {exported_utc}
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


def write_section(path: Path, tmpl: dict, scores: pd.DataFrame) -> None:
    s11 = tmpl["nodes"]["Byrne417_11"]
    s12 = tmpl["nodes"]["Byrne417_12"]
    tr11 = scores.loc[
        (scores.node_id == "Byrne417_11") & (scores.split == "train"),
        "rms_to_train_template_F",
    ]
    tr12 = scores.loc[
        (scores.node_id == "Byrne417_12") & (scores.split == "train"),
        "rms_to_train_template_F",
    ]
    body = f"""% =============================================================================
% SECTION PROVENANCE
% =============================================================================
% Section: usual heat-pulse shape over time (Sensors 11 and 12).
% Export: plant-sensor-byrne-integrity/{SCRIPT_REL}
% =============================================================================

\\section{{Did the warm-up stay the same over the weeks?}}

For each sensor we learn what a typical early warm-up looks like from the
settled weeks (16~October through 14~November): the median temperature rise
over the first sixty seconds after the heater starts. Every later pulse is
then scored by how far it sits from that usual curve (in
$^\\circ\\mathrm{{F}}$; smaller means closer to usual). The first
two science days are scored for comparison but are not used to learn the
usual curve, because their warm-ups were different, as noted above.

On Sensor~11 the usual curve peaks near ${s11['median_peak_F']:.2f}\\,^\\circ\\mathrm{{F}}$
at about ${s11['t_peak_s']:.1f}\\,\\mathrm{{s}}$. On Sensor~12 it peaks near
${s12['median_peak_F']:.2f}\\,^\\circ\\mathrm{{F}}$ at about
${s12['t_peak_s']:.1f}\\,\\mathrm{{s}}$. During the settled training weeks a
typical pulse sits only about ${tr11.median():.3f}\\,^\\circ\\mathrm{{F}}$
(Sensor~11) or ${tr12.median():.3f}\\,^\\circ\\mathrm{{F}}$ (Sensor~12) away from
that curve.

After mid-October the day-by-day mismatch stays low and flat: there is no
slow climb that would look like aging, and no multi-day plateau that would
look like a lasting change in how the sensors sit. Small bumps on a few days
come from a handful of odd pulses, not from every pulse looking different.
Those bumps matter for the alarm design later: under the peak and
time-to-peak percentile bands used for temperature alarming, about eight
pulses in a hundred look briefly odd on quiet training weeks (each single
band is about five percent by construction; the OR rate is a little higher).
Brief odd pulses almost never last three cycles in a row, which is why later
rules insist on persistence rather than a single odd pulse---and why the
odd-pulse rate must not be confused with the much smaller persistence-alarm
rate. The next section asks what humidity adds as a second look at the same
chip.

\\input{{figures/fig-shape-templates}}
\\input{{figures/fig-shape-daily-rms}}
"""
    path.write_text(body)


def main() -> int:
    scores_path, tmpl_path, data_repo, thesis = resolve_paths()
    scores = pd.read_csv(scores_path)
    tmpl = json.loads(tmpl_path.read_text())

    data_commit = git_short(data_repo)
    integrity_commit = git_short(INTEGRITY_ROOT)
    thesis_commit = git_short(thesis)
    exported_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    fig_dir = thesis / "figures"

    figs = [
        {
            "id": "shape-templates",
            "pdf": "fig-shape-templates.pdf",
            "tex": "fig-shape-templates.tex",
            "label": "fig:shape-templates",
            "what": "Median early temperature-rise template (0–60 s) for Sensors 11/12 from settled training weeks.",
            "caption": (
                "Usual heat-pulse warm-up for Sensors~11 and~12, learned as the median "
                "temperature-rise curve over the first sixty seconds from the settled "
                "training weeks (16~October -- 14~November). The shaded band marks when "
                "the heater is on."
            ),
            "plot": lambda p: plot_templates(tmpl, p),
        },
        {
            "id": "shape-daily-rms",
            "pdf": "fig-shape-daily-rms.pdf",
            "tex": "fig-shape-daily-rms.tex",
            "label": "fig:shape-daily-rms",
            "what": "Daily median shape mismatch (°F) to train template for Sensors 11/12.",
            "caption": (
                "Day-by-day how far each sensor’s pulses sit from its usual warm-up "
                "(daily median mismatch in $^\\circ\\mathrm{F}$). The first "
                "two science days sit far from the later usual curve; from 16~October "
                "(dashed line) the mismatch stays low and flat through the archive pull "
                "on 4~December."
            ),
            "plot": lambda p: plot_daily_rms(scores, p),
        },
    ]

    written: list[str] = []
    for fig in figs:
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

    write_section(thesis / "sections" / "03-shape-score.tex", tmpl, scores)

    main_tex = thesis / "main.tex"
    text = main_tex.read_text()
    include = "\\input{sections/03-shape-score}"
    if include not in text:
        if "\\input{sections/02-protocol-assessment}" in text:
            text = text.replace(
                "\\input{sections/02-protocol-assessment}",
                "\\input{sections/02-protocol-assessment}\n\n" + include,
            )
        else:
            text = text.replace("\\end{document}", include + "\n\n\\end{document}")
        main_tex.write_text(text)
        print(f"Updated {main_tex}")

    (fig_dir / "SHAPE_EXPORT_MANIFEST.txt").write_text(
        "\n".join(
            [
                f"% Auto-generated by plant-sensor-byrne-integrity/{SCRIPT_REL}",
                f"% exported_utc: {exported_utc}",
                f"% plant-sensor-data: {data_commit}",
                f"% plant-sensor-byrne-integrity: {integrity_commit}",
                f"% figures: {', '.join(written)}",
                "",
            ]
        )
    )
    print(f"Wrote {thesis / 'sections' / '03-shape-score.tex'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
