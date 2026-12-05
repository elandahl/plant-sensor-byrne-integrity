#!/usr/bin/env python3
"""Export room-effects section + figures to the Overleaf sibling.

Requires ``analysis/09_room_effects.py`` outputs in derived/.

Environment:
  DATA_ROOT   — path to impulse-staircase-2026q4/raw (required)
  THESIS_ROOT — path to plant-sensor-byrne-thesis (default: sibling)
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

INTEGRITY_ROOT = Path(__file__).resolve().parents[1]
SCRIPT_REL = "analysis/export_room_effects_to_thesis.py"
FEAT_REL = "analysis/09_room_effects.py"
CAMPAIGN = "byrne417/impulse-staircase-2026q4"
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
        raise SystemExit("Set DATA_ROOT to .../raw")
    campaign = Path(raw).resolve().parent
    data_repo = campaign.parents[1]
    payload = campaign / "derived" / "room_effects.json"
    if not payload.is_file():
        raise SystemExit(f"Missing {payload}; run {FEAT_REL} first")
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


def style_axes(ax, xlabel, ylabel, *, grid_axis="y"):
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)
    ax.grid(True, axis=grid_axis, alpha=0.3)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)


def plot_correlations(summary: dict, pdf: Path) -> None:
    cov = summary["correlations_train"]["peak_dT_F"]["by_covariate"]
    items = sorted(cov.items(), key=lambda kv: kv[1]["abs_spearman_mean"])
    labels = [v["label"].replace(" (°F)", "").replace(" (%RH)", "") for _, v in items]
    # Shorter axis labels
    short = []
    for lab in labels:
        short.append(
            lab.replace("Room temperature", "Room temperature")
            .replace("Room humidity", "Room humidity")
            .replace("Time of day (Chicago hour)", "Time of day")
            .replace("Room change over 30 min", "Room change (30 min)")
        )
    vals11 = [abs(v["spearman_by_node"]["Byrne417_11"]) for _, v in items]
    vals12 = [abs(v["spearman_by_node"]["Byrne417_12"]) for _, v in items]
    y = np.arange(len(short))
    h = 0.38
    fig, ax = plt.subplots(figsize=(6.6, 3.6))
    ax.barh(y - h / 2, vals11, h, color="#1F8A65", label="Sensor 11")
    ax.barh(y + h / 2, vals12, h, color="#2E79B5", label="Sensor 12")
    ax.set_yticks(y)
    ax.set_yticklabels(short, fontsize=9)
    ax.invert_yaxis()
    ax.set_xlim(0, 0.35)
    ax.axvline(0.25, color="0.55", ls="--", lw=1)
    ax.text(0.255, 0.02, "weak", fontsize=8, color="0.45", transform=ax.get_xaxis_transform())
    style_axes(
        ax,
        "How tightly peak height tracks the room\n(|rank correlation|)",
        "Room factor",
        grid_axis="x",
    )
    ax.legend(frameon=False, loc="lower right")
    fig.tight_layout()
    fig.savefig(pdf, format="pdf", bbox_inches="tight")
    plt.close(fig)


def plot_peak_vs_humidity(summary: dict, pdf: Path) -> None:
    bins = summary["binned_peak_vs_humidity"]["nodes"]
    fig, ax = plt.subplots(figsize=(6.6, 3.8))
    for node, color in (("Byrne417_11", "#1F8A65"), ("Byrne417_12", "#2E79B5")):
        rows = bins[node]
        x = [r["median_x"] for r in rows]
        y = [r["median_peak_F"] for r in rows]
        ax.plot(x, y, "o-", color=color, label=LABELS[node], lw=1.5, ms=5)
    # Typical peak levels as reference
    ax.axhline(1.22, color="#1F8A65", ls=":", lw=0.8, alpha=0.5)
    ax.axhline(1.11, color="#2E79B5", ls=":", lw=0.8, alpha=0.5)
    style_axes(
        ax,
        "Room humidity before the pulse (%RH)",
        "Typical peak temperature rise (°F)",
    )
    ax.legend(frameon=False)
    ax.set_ylim(1.0, 1.35)
    fig.tight_layout()
    fig.savefig(pdf, format="pdf", bbox_inches="tight")
    plt.close(fig)


def plot_peak_vs_time(summary: dict, pdf: Path) -> None:
    bins = summary["binned_peak_vs_time_of_day"]["nodes"]
    fig, ax = plt.subplots(figsize=(6.6, 3.6))
    for node, color in (("Byrne417_11", "#1F8A65"), ("Byrne417_12", "#2E79B5")):
        rows = bins[node]
        x = [r["bin_center"] for r in rows]
        y = [r["median_peak_F"] for r in rows]
        ax.plot(x, y, "o-", color=color, label=LABELS[node], lw=1.5, ms=5)
    style_axes(
        ax,
        "Time of day in Chicago (hour)",
        "Typical peak temperature rise (°F)",
    )
    ax.set_xticks([0, 6, 12, 18, 24])
    ax.set_xlim(0, 24)
    ax.set_ylim(1.0, 1.35)
    ax.legend(frameon=False)
    fig.tight_layout()
    fig.savefig(pdf, format="pdf", bbox_inches="tight")
    plt.close(fig)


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
    body = f"""% =============================================================================
% FIGURE PROVENANCE — {figure_id}
% =============================================================================
% What: {what}
% Data: plant-sensor-data @ {data_commit} / {CAMPAIGN}/derived/room_effects.json
% Export: plant-sensor-byrne-integrity @ {integrity_commit} / {SCRIPT_REL}
% Thesis: plant-sensor-byrne-thesis @ {thesis_commit}
% Exported (UTC): {exported_utc}
% =============================================================================

\\begin{{figure}}[htbp]
  \\centering
  \\includegraphics[width=\\linewidth]{{figures/{pdf_name}}}
  \\caption{{{caption}}}
  \\label{{{label}}}
\\end{{figure}}
"""
    path.write_text(body)


def write_decision_table(
    path: Path,
    *,
    data_commit: str,
    integrity_commit: str,
    thesis_commit: str,
    exported_utc: str,
    summary: dict,
) -> None:
    season = summary["humidity_season"]
    corr = summary["correction_peak_train"]
    peak = summary["correlations_train"]["peak_dT_F"]
    body = f"""% =============================================================================
% TABLE PROVENANCE — room-effects-decision
% =============================================================================
% What: Whether room state should correct the integrity pulse check.
% Data: plant-sensor-data @ {data_commit} / {CAMPAIGN}/derived/room_effects.json
% Export: plant-sensor-byrne-integrity @ {integrity_commit} / {SCRIPT_REL}
% Thesis: plant-sensor-byrne-thesis @ {thesis_commit}
% Exported (UTC): {exported_utc}
% =============================================================================

\\begin{{table}}[htbp]
  \\centering
  \\small
  \\caption{{Room-climate control for the early peak on Sensors~11 and~12
    (settled training weeks unless noted). Ordinary room factors are only
    weakly linked to peak height; a linear correction barely narrows the
    normal band. Holdout weeks are much drier, but the peak stays near its
    training value---the control passes.}}
  \\label{{tab:room-effects}}
  \\begin{{tabular}}{{@{{}}llll@{{}}}}
    \\toprule
    Check & Result & Detail & Action \\\\
    \\midrule
    Peak vs room temperature & Weak & $|r|\\approx{peak['by_covariate']['baseline_mean_F']['abs_spearman_mean']:.2f}$ & No correction \\\\
    Peak vs room humidity & Weak & $|r|\\approx{peak['by_covariate']['baseline_RH']['abs_spearman_mean']:.2f}$ & No correction \\\\
    Peak vs time of day & Weak & $|r|\\approx{peak['by_covariate']['hour_local']['abs_spearman_mean']:.2f}$ & No correction \\\\
    Peak vs 30-min room change & Largest, still weak & $|r|\\approx{peak['by_covariate']['abs_drift_F']['abs_spearman_mean']:.2f}$ & Optional host flag \\\\
    Room model on peak & Tiny & $R^2\\approx{100*(corr['mean_r2'] or 0):.1f}\\%$; band $\\approx{100*(corr['mean_iqr_ratio'] or 1):.0f}\\%$ of raw & Skip on device \\\\
    Winter humidity drop & Peak holds & RH $\\approx{season['mean_rh_holdout_over_train']:.2f}\\times$; peak $\\approx{season['mean_peak_holdout_over_train']:.2f}\\times$ & Season-robust \\\\
    \\bottomrule
  \\end{{tabular}}
\\end{{table}}
"""
    path.write_text(body)


def write_section(path: Path, summary: dict) -> None:
    season = summary["humidity_season"]
    max_r = summary["correlations_train"]["peak_dT_F"]["max_abs_spearman_mean"]
    r2_pct = 100 * (summary["correction_peak_train"]["mean_r2"] or 0)
    iqr_pct = 100 * (summary["correction_peak_train"]["mean_iqr_ratio"] or 1)
    body = f"""% =============================================================================
% SECTION PROVENANCE
% =============================================================================
% Section: room-climate control — does ordinary climate rewrite the pulse?
% Export: plant-sensor-byrne-integrity/{SCRIPT_REL}
% =============================================================================

\\section{{Does the room change the pulse?}}

The integrity claim is that a short heater pulse probes the sensor's
\\emph{{local}} coupling---heater contact, enclosure, orientation, nearby
airflow---not the shared weather of the room. That claim needs a control.
Byrne~417 is a realistic, uncontrolled indoor room: over this campaign the
temperature at the boards still swings several degrees on a typical day, the
air dried out through the heating season, and HVAC sometimes moves the
baseline quickly.
If those ordinary swings also rewrote the early warm-up, the ``integrity''
number would partly be a climate number, and we would have to correct for the
room before judging a pulse normal or odd.

So we treat room climate as a negative control for the peak-height check. On
Sensors~11 and~12 we ask whether peak height (and, secondarily, time to peak
and shape mismatch) depends on room temperature, humidity, Chicago time of
day, or how fast the room changed over the following thirty minutes. The
holdout weeks are the seasonal stress test: room humidity fell to about
${season['mean_rh_holdout_over_train']:.2f}\\times$ its training median while
the heater schedule stayed the same. If the peak were secretly a humidity or
HVAC story, it should have moved with that drop.

\\textbf{{The control passes.}} Peak height is only weakly linked to any room
factor on the training weeks (largest mean $|r|\\approx{max_r:.2f}$;
Figure~\\ref{{fig:room-correlations}}). A linear model using room temperature,
humidity, thirty-minute room change, and time of day explains only about
${r2_pct:.1f}\\%$ of peak variance and leaves the interquartile peak band at
roughly ${iqr_pct:.0f}\\%$ of its raw width---essentially unchanged. Across the
dry holdout weeks the peak stays near
${season['mean_peak_holdout_over_train']:.2f}\\times$ its training value, while
humidity does not (Figure~\\ref{{fig:room-peak-vs-humidity}}). Time of day shows
no strong diurnal cycle either (Figure~\\ref{{fig:room-peak-vs-time}}).
Table~\\ref{{tab:room-effects}} collects the decision.

That is a positive result for the method, not a null aside. Under normal Byrne
conditions the early pulse behaves like a local board check, not a weather
report. The first firmware cut therefore does not need an on-device room-state
correction. Optional host-side review can still note unusually fast room
change when an odd shape score needs context, but everyday climate is not
what sets the integrity signature.

The next section asks a different question: if something \\emph{{local}} did
change the pulse by a known amount for several cycles, how large would that
change need to be before a persistence alarm notices---without treating
Sensor~10 or the mid-October step as scored detection.

\\input{{figures/tab-room-effects}}
\\input{{figures/fig-room-correlations}}
\\input{{figures/fig-room-peak-vs-humidity}}
\\input{{figures/fig-room-peak-vs-time}}
"""
    path.write_text(body)


def main() -> int:
    payload_path, data_repo, thesis = resolve_paths()
    payload = json.loads(payload_path.read_text())
    summary = payload["summary"]
    data_commit = git_short(data_repo)
    integrity_commit = git_short(INTEGRITY_ROOT)
    thesis_commit = git_short(thesis)
    exported_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    fig_dir = thesis / "figures"

    figs = [
        {
            "id": "room-correlations",
            "pdf": "fig-room-correlations.pdf",
            "tex": "fig-room-correlations.tex",
            "label": "fig:room-correlations",
            "what": "Absolute Spearman correlation of peak height vs room factors.",
            "caption": (
                "Room-climate control: how tightly peak temperature rise tracks "
                "room conditions on training weeks (absolute rank correlation). "
                "All links are weak; the largest is the thirty-minute "
                "room-temperature change. Weak bars are the desired outcome."
            ),
            "plot": lambda p: plot_correlations(summary, p),
        },
        {
            "id": "room-peak-vs-humidity",
            "pdf": "fig-room-peak-vs-humidity.pdf",
            "tex": "fig-room-peak-vs-humidity.tex",
            "label": "fig:room-peak-vs-humidity",
            "what": "Binned median peak height vs baseline room humidity.",
            "caption": (
                "Seasonal stress test for the integrity peak: typical peak "
                "temperature rise versus room humidity before the pulse (bin "
                "medians, Sensors~11 and~12, settled weeks). Humidity spans a "
                "wide seasonal range; the peak stays flat."
            ),
            "plot": lambda p: plot_peak_vs_humidity(summary, p),
        },
        {
            "id": "room-peak-vs-time",
            "pdf": "fig-room-peak-vs-time.pdf",
            "tex": "fig-room-peak-vs-time.tex",
            "label": "fig:room-peak-vs-time",
            "what": "Binned median peak height vs Chicago hour of day.",
            "caption": (
                "Typical peak temperature rise versus time of day in Chicago "
                "(three-hour bins). There is no strong diurnal swing in the "
                "integrity peak."
            ),
            "plot": lambda p: plot_peak_vs_time(summary, p),
        },
    ]

    for fig in figs:
        pdf = fig_dir / fig["pdf"]
        fig["plot"](pdf)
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
        print(f"Wrote {pdf}")

    write_decision_table(
        fig_dir / "tab-room-effects.tex",
        data_commit=data_commit,
        integrity_commit=integrity_commit,
        thesis_commit=thesis_commit,
        exported_utc=exported_utc,
        summary=summary,
    )
    print(f"Wrote {fig_dir / 'tab-room-effects.tex'}")

    section_rel = "sections/07-room-effects"
    write_section(thesis / f"{section_rel}.tex", summary)

    # Keep conclusions last: features → room → conclusions.
    main_tex = thesis / "main.tex"
    text = main_tex.read_text()
    # Migrate older conclusions filename if needed.
    text = text.replace(
        "\\input{sections/06-what-we-learned}",
        "\\input{sections/07-what-we-learned}",
    )
    include = f"\\input{{{section_rel}}}"
    if include not in text:
        if "\\input{sections/07-what-we-learned}" in text:
            text = text.replace(
                "\\input{sections/07-what-we-learned}",
                include + "\n\n\\input{sections/07-what-we-learned}",
            )
        elif "\\input{sections/06-simple-features}" in text:
            text = text.replace(
                "\\input{sections/06-simple-features}",
                "\\input{sections/06-simple-features}\n\n" + include,
            )
        else:
            text = text.replace("\\end{document}", include + "\n\n\\end{document}")
        print(f"Updated {main_tex}")
    main_tex.write_text(text)
    print(f"Wrote {thesis / f'{section_rel}.tex'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
