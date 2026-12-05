#!/usr/bin/env python3
"""Export humidity-channel figures and section into the Overleaf sibling.

Requires ``analysis/07_humidity_channel.py`` outputs in derived/.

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
SCRIPT_REL = "analysis/export_humidity_to_thesis.py"
HUMIDITY_REL = "analysis/07_humidity_channel.py"
CAMPAIGN = "byrne417/impulse-staircase-2026q4"
NODES = ("Byrne417_11", "Byrne417_12")
COLORS = {"Byrne417_11": "#1F8A65", "Byrne417_12": "#2E79B5"}
LABELS = {"Byrne417_11": "Sensor 11", "Byrne417_12": "Sensor 12"}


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


def resolve_paths() -> tuple[Path, Path, Path]:
    raw = os.environ.get("DATA_ROOT")
    if not raw or not Path(raw).is_dir():
        raise SystemExit(
            "Set DATA_ROOT to plant-sensor-data/.../impulse-staircase-2026q4/raw"
        )
    campaign = Path(raw).resolve().parent
    data_repo = campaign.parents[1]
    derived = campaign / "derived"
    payload = derived / "humidity_channel.json"
    if not payload.is_file():
        raise SystemExit(f"Missing {payload}; run {HUMIDITY_REL} first")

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
    return payload, data_repo, thesis


def style_axes(ax: plt.Axes, xlabel: str, ylabel: str) -> None:
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)
    ax.grid(True, alpha=0.3)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)


def plot_pulse_humidity(payload: dict, pdf: Path) -> None:
    grid = np.asarray(payload["grid_s"], dtype=float)
    fig, axes = plt.subplots(1, 2, figsize=(7.8, 3.4), sharey=True)
    for ax, node in zip(axes, NODES):
        curves = payload["median_curves_train"][node]
        ax.plot(
            grid,
            curves["d_rh"],
            color=COLORS[node],
            lw=1.8,
            label="Measured",
        )
        ax.plot(
            grid,
            curves["d_rh_pred"],
            color="0.45",
            lw=1.4,
            ls="--",
            label="Predicted if vapor pressure fixed",
        )
        ax.axhline(0, color="0.7", lw=0.8)
        ax.axvspan(0.0, 5.0, color="0.9", zorder=0)
        style_axes(ax, "Time after heater start (s)", "Humidity change (%RH)")
        ax.set_title(LABELS[node], fontsize=11)
        ax.set_xlim(0, 300)
        ax.legend(frameon=False, fontsize=8, loc="lower right")
    fig.tight_layout()
    fig.savefig(pdf, format="pdf", bbox_inches="tight")
    plt.close(fig)


def plot_agreement_over_time(payload: dict, pdf: Path) -> None:
    daily = pd.DataFrame(payload["daily"])
    daily = daily[daily["node_id"].isin(NODES)].copy()
    daily["impulse_date"] = pd.to_datetime(daily["impulse_date"])
    fig, ax = plt.subplots(figsize=(7.2, 3.5))
    for node in NODES:
        g = daily[daily["node_id"] == node].sort_values("impulse_date")
        ax.plot(
            g["impulse_date"],
            g["consistency_late"],
            color=COLORS[node],
            lw=1.6,
            label=LABELS[node],
        )
    ax.axhline(1.0, color="0.5", ls=":", lw=1)
    ax.text(daily["impulse_date"].min(), 1.05, "perfect agreement", fontsize=8, color="0.45")
    settled = pd.Timestamp("2026-10-16")
    ax.axvline(settled, color="0.5", ls="--", lw=1)
    ax.text(settled, 1.32, "  usual period begins", fontsize=8, color="0.45")
    style_axes(
        ax,
        "Date",
        "Measured ÷ predicted humidity drop\n(2–4 minutes after heater)",
    )
    ax.set_ylim(0.6, 1.4)
    ax.legend(frameon=False, loc="lower right")
    fig.autofmt_xdate()
    fig.tight_layout()
    fig.savefig(pdf, format="pdf", bbox_inches="tight")
    plt.close(fig)


def plot_speed_over_time(payload: dict, pdf: Path) -> None:
    daily = pd.DataFrame(payload["daily"])
    daily = daily[daily["node_id"].isin(NODES)].copy()
    daily["impulse_date"] = pd.to_datetime(daily["impulse_date"])
    fig, ax = plt.subplots(figsize=(7.2, 3.5))
    for node in NODES:
        g = daily[daily["node_id"] == node].sort_values("impulse_date")
        ax.plot(
            g["impulse_date"],
            g["consistency_mid"],
            color=COLORS[node],
            lw=1.6,
            label=LABELS[node],
        )
    settled = pd.Timestamp("2026-10-16")
    ax.axvline(settled, color="0.5", ls="--", lw=1)
    style_axes(
        ax,
        "Date",
        "How fast humidity follows the warming\n(measured ÷ predicted, 40–80 s)",
    )
    ax.set_ylim(0.3, 1.1)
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
%   derived:  {CAMPAIGN}/derived/humidity_channel.json
%   (built by plant-sensor-byrne-integrity/{HUMIDITY_REL})
%
% Analysis / export:
%   repo:     github.com/elandahl/plant-sensor-byrne-integrity @ {integrity_commit}
%   script:   {SCRIPT_REL}
%
% Thesis sink:
%   repo:     github.com/elandahl/plant-sensor-byrne-thesis @ {thesis_commit}
%   pdf:      figures/{pdf_name}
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


def write_section(path: Path, payload: dict) -> None:
    s11 = payload["summary"]["Byrne417_11"]["by_split"]
    s12 = payload["summary"]["Byrne417_12"]["by_split"]
    body = f"""% =============================================================================
% SECTION PROVENANCE
% =============================================================================
% Section: humidity as a second heat-pulse check (Sensors 11 and 12).
% Export: plant-sensor-byrne-integrity/{SCRIPT_REL}
% =============================================================================

\\section{{Humidity as a second check}}

Warming air without adding water lowers its relative humidity by a predictable
amount. For each heat pulse we compare the measured humidity drop with the drop
predicted from the same chip's temperature reading. A ratio of 1.0 means
temperature and humidity tell the same physical story.

The humidity reading responds more slowly than temperature. On a typical pulse
it ticks up briefly, then falls, bottoming out near sixty seconds---so a
twenty-second window is too short. From about two to four minutes after the
heater, measured and predicted drops agree closely: on Sensors~11 and~12 the
ratio sits near
${s11['train']['consistency_late_median']:.2f}$--${s12['holdout']['consistency_late_median']:.2f}$
across the settled weeks, even while room humidity fell from the mid-$50$s to
under $20\\%$. The raw dip size shrinks with the drier air; the physics ratio
does not.

That makes humidity a \\emph{{different}} check from the temperature pulse. It
holds whether the pulse is strong or weak, and it held even on the settling
days when placement looked different. So it will not catch a move or bad
contact. It can catch the temperature and humidity readings disagreeing---for
example a failing humidity element, condensation, or trapped moist air.

One gradual change does appear: Sensor~11's humidity reading got slower to
follow the warming from late October to late November (the early-window ratio
fell), then partly recovered in early December. Sensor~12 stayed steadier. The
later agreement ratio stayed near 1.0 on each chip. Temperature warm-ups showed
no matching slow drift. Whether that slowdown is harmless heater-local physics
or a change in dynamic humidity fidelity is left open on purpose; the next
section asks whether the two boards still agreed on slow heater-off room
readings while it was happening (Appendix~\\ref{{app:physics}}).

A side finding from the same curves: when sampling slows from every
$0.5\\,\\mathrm{{s}}$ to every $10\\,\\mathrm{{s}}$ at sixty seconds, both
sensors drop by about an extra $0.03\\,^\\circ\\mathrm{{F}}$ beyond the normal
cool-down. The fast burst itself warms the chip a little. That is a small bias
on a $\\sim 1.2\\,^\\circ\\mathrm{{F}}$ pulse, but it is worth accounting for in
future protocols.

The next section compares the ordinary, heater-off room readings on
Sensors~11 and~12---and uses that contrast to state carefully what a pulse
change does and does not prove.

\\input{{figures/fig-humidity-pulse}}
\\input{{figures/fig-humidity-agreement}}
\\input{{figures/fig-humidity-speed}}
"""
    path.write_text(body)


def main() -> int:
    payload_path, data_repo, thesis = resolve_paths()
    payload = json.loads(payload_path.read_text())
    data_commit = git_short(data_repo)
    integrity_commit = git_short(INTEGRITY_ROOT)
    thesis_commit = git_short(thesis)
    exported_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    fig_dir = thesis / "figures"

    figs = [
        {
            "id": "humidity-pulse",
            "pdf": "fig-humidity-pulse.pdf",
            "tex": "fig-humidity-pulse.tex",
            "label": "fig:humidity-pulse",
            "what": "Median measured vs predicted humidity change over 0–300 s after heater.",
            "caption": (
                "Median humidity change after a heat pulse on Sensors~11 and~12 "
                "(settled training weeks). The dashed curve is the drop predicted "
                "if vapor partial pressure stays roughly fixed while temperature rises. "
                "Humidity lags at first and catches the prediction after about two minutes."
            ),
            "plot": lambda p: plot_pulse_humidity(payload, p),
        },
        {
            "id": "humidity-agreement",
            "pdf": "fig-humidity-agreement.pdf",
            "tex": "fig-humidity-agreement.tex",
            "label": "fig:humidity-agreement",
            "what": "Daily median measured/predicted humidity ratio at 120–240 s.",
            "caption": (
                "Day-by-day agreement between measured and predicted humidity drop, "
                "two to four minutes after the heater. A value of 1.0 means perfect "
                "agreement. The ratio stays near one through the whole campaign, "
                "including dry weeks and the first two science days."
            ),
            "plot": lambda p: plot_agreement_over_time(payload, p),
        },
        {
            "id": "humidity-speed",
            "pdf": "fig-humidity-speed.pdf",
            "tex": "fig-humidity-speed.tex",
            "label": "fig:humidity-speed",
            "what": "Daily median measured/predicted humidity ratio at 40–80 s (response speed).",
            "caption": (
                "How quickly the humidity reading follows the warming "
                "(same measured-to-predicted ratio, but earlier: 40--80~seconds). "
                "Lower means slower. Sensor~12 stays fairly steady; Sensor~11 "
                "slowed from late October to late November, then partly recovered."
            ),
            "plot": lambda p: plot_speed_over_time(payload, p),
        },
    ]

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
        print(f"Wrote {pdf_path}")

    write_section(thesis / "sections" / "04-humidity.tex", payload)

    main_tex = thesis / "main.tex"
    text = main_tex.read_text()
    include = "\\input{sections/04-humidity}"
    if include not in text:
        if "\\input{sections/03-shape-score}" in text:
            text = text.replace(
                "\\input{sections/03-shape-score}",
                "\\input{sections/03-shape-score}\n\n" + include,
            )
        else:
            text = text.replace("\\end{document}", include + "\n\n\\end{document}")
        main_tex.write_text(text)
        print(f"Updated {main_tex}")

    manifest = [
        "% Auto-generated by export_humidity_to_thesis.py",
        f"% exported_utc: {exported_utc}",
        f"% plant-sensor-data: {data_commit}",
        f"% plant-sensor-byrne-integrity: {integrity_commit}",
        f"% figures: {', '.join(f['pdf'] for f in figs)}",
        "",
    ]
    (fig_dir / "HUMIDITY_EXPORT_MANIFEST.txt").write_text("\n".join(manifest))
    print(f"Wrote {thesis / 'sections' / '04-humidity.tex'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
