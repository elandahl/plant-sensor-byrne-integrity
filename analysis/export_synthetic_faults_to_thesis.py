#!/usr/bin/env python3
"""Export CORRUPTED synthetic-fault section to the Overleaf sibling.

Reads only integrity-local CORRUPTED outputs (never writes plant-sensor-data).

Environment:
  DATA_ROOT   — path to impulse-staircase-2026q4/raw (locates data commit only)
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
import pandas as pd

INTEGRITY_ROOT = Path(__file__).resolve().parents[1]
SCRIPT_REL = "analysis/export_synthetic_faults_to_thesis.py"
CORRUPTED = INTEGRITY_ROOT / "derived" / "CORRUPTED_synthetic_faults"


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
    payload = CORRUPTED / "CORRUPTED_synthetic_faults.json"
    if not payload.is_file():
        raise SystemExit(f"Missing {payload}; run analysis/08_synthetic_faults.py first")
    raw = os.environ.get("DATA_ROOT")
    if not raw or not Path(raw).is_dir():
        raise SystemExit("Set DATA_ROOT to .../raw (read-only; used for data commit)")
    data_repo = Path(raw).resolve().parents[2]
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


def plot_far(summary: dict, pdf: Path) -> None:
    order = [
        ("peak_only", "Peak only"),
        ("t_peak_only", "Time to peak"),
        ("peak_and_t_peak", "Peak + time to peak"),
        ("humidity_agreement_only", "Humidity agreement"),
        ("firmware_trio", "Firmware trio (OR)"),
        ("shape_only", "Shape only"),
    ]
    labels = [lab for _, lab in order]
    vals = [
        summary["false_alarm_rates"][k]["alarms_per_node_day_mean"] for k, _ in order
    ]
    y = np.arange(len(labels))
    fig, ax = plt.subplots(figsize=(6.6, 3.6))
    ax.barh(y, vals, color="#C47A2C")
    ax.set_yticks(y)
    ax.set_yticklabels(labels, fontsize=9)
    ax.invert_yaxis()
    style_axes(
        ax,
        "False alarms per sensor per day\n(quiet training weeks)",
        "Alarm rule",
        grid_axis="x",
    )
    fig.tight_layout()
    fig.savefig(pdf, format="pdf", bbox_inches="tight")
    plt.close(fig)


def plot_detection(summary: dict, pdf: Path, *, fault: str, combo: str, xlabel: str) -> None:
    rows = [
        c
        for c in summary["detection_curves"]
        if c["fault"] == fault and c["combo"] == combo
    ]
    rows = sorted(rows, key=lambda c: c["severity"])
    x = [c["severity"] for c in rows]
    y = [c["detection_rate"] for c in rows]
    fig, ax = plt.subplots(figsize=(6.6, 3.6))
    ax.plot(x, y, "o-", color="#1F8A65", lw=1.6, ms=5)
    ax.axhline(0.9, color="0.55", ls="--", lw=1)
    ax.text(x[-1], 0.91, "90% catch", fontsize=8, color="0.45", ha="right")
    ax.set_ylim(0, 1.05)
    style_axes(ax, xlabel, "Fraction of planted faults caught")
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
% WARNING: CORRUPTED synthetic-fault overlay — not campaign archive truth.
% Data read-only: plant-sensor-data @ {data_commit} / simple_features.csv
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


def write_section(path: Path, summary: dict) -> None:
    d = summary["decision"]
    lab = d.get("lab_staging_hint") or {}
    far_tr = d.get("far_peak_and_t_peak_train", {})
    far = far_tr.get("alarms_per_node_day_mean", float("nan"))
    n_al = far_tr.get("n_alarms_total", "?")
    days = far_tr.get("n_calendar_days_per_node", {})
    n_days = next(iter(days.values()), 30) if isinstance(days, dict) else 30
    far_ho = summary.get("false_alarm_rates_holdout", {}).get("peak_and_t_peak", {})
    far_hold = far_ho.get("alarms_per_node_day_mean", float("nan"))
    n_al_ho = far_ho.get("n_alarms_total", "?")
    days_ho = far_ho.get("n_calendar_days_per_node", {})
    n_days_ho = next(iter(days_ho.values()), 20) if isinstance(days_ho, dict) else 20
    sev = 100 * lab.get("severity_fractional_peak_cut", 0.2)
    det = 100 * lab.get("detection_rate", 0.92)
    body = f"""% =============================================================================
% SECTION PROVENANCE
% =============================================================================
% Section: CORRUPTED synthetic faults — what size we can catch; next lab test.
% WARNING: results are software-altered overlays, not archive truth.
% Export: plant-sensor-byrne-integrity/{SCRIPT_REL}
% =============================================================================

\\section{{Simulated faults: what size can we catch?}}

One awkward fact about this campaign is that we still lack a clean, labeled
physical fault with known size and timing. Sensor~10's weak pulse after the
first science days, and the abrupt mid-October change on all three boards, are
real observations---but we do not know exactly what moved, how much, or whether
either event is the held-out disturbance. They must not be treated as calibrated
detection results. To decide an alarm rule, and to choose what to stage next in
the lab, we need faults whose severity we control.

Those faults are \\emph{{synthetic}}, and at \\emph{{feature level}} only. On
quiet Sensors~11 and~12 pulses we alter the already-computed integrity numbers
in software: make the warm-up smaller, push the peak later, stretch or blunt
the early rise, or freeze the humidity channel. That tests the thresholding and
persistence math. It does \\emph{{not}} yet test whether a physical change would
move the raw waveforms the same way, nor whether the instrument can catch a
real mechanical fault. The Byrne archive in \\texttt{{plant-sensor-data}} is
never rewritten. Every corrupted product lives under
\\texttt{{plant-sensor-byrne-integrity/derived/CORRUPTED\\_synthetic\\_faults/}},
named so it cannot be mistaken for campaign truth.

\\subsection*{{How the test works}}

Each trial plants a change for six consecutive pulses (about three hours) and
asks whether a persistence rule would alarm. ``Odd'' for temperature means a
peak below the training 5th percentile or a time-to-peak above the 95th;
for humidity, agreement outside the training 1st--99th band. By construction
each single temperature band flags about five percent of quiet training
pulses; the OR of the two flags about eight percent. An \\emph{{alarm}} is
stricter: at least three odd pulses in a row. Brief odd pulses almost never
last that long on quiet weeks, so the persistence rule is built to catch
\\emph{{lasting}} local changes, not one-off puffs---and it will miss short
disturbances on purpose. The odd-pulse rate and the alarm rate are different
numbers; they must not be conflated.

Severity then steps from mild to severe. For each size we record how often the
planted fault is caught, and how often the same rule alarms on quiet weeks
with no injection (Figures~\\ref{{fig:syn-far}},
\\ref{{fig:syn-smaller}}, and~\\ref{{fig:syn-delayed}}).

\\subsection*{{What the curves say}}

\\textbf{{Primary temperature alarm.}} Peak height plus time-to-peak, with
$\\ge 3$ odd pulses in a row, is the best temperature rule in this sweep.
On quiet training weeks that rule produced {n_al} alarms over
$2\\times{n_days}$ sensor-days
(${far:.2f}$ alarms per sensor per day). On the independent holdout weeks it
produced {n_al_ho} alarms over $2\\times{n_days_ho}$ sensor-days
(${far_hold:.2f}$ per sensor per day). With so few events the rate is still
uncertain, and whether ${far:.2f}$/day is ``low'' depends on the deployment:
a twenty-five-sensor network at that training rate would see tens of alarms
per month if the same rate applied everywhere. Zero-height bars in the FAR
figure mean no events in this sample, not a proof of a zero rate. A warm-up
cut by about ${sev:.0f}\\%$ is caught roughly ${det:.0f}\\%$ of the time in
these feature-level trials; cuts near $10$--$15\\%$ are only partly caught.
Delays need several extra seconds of time-to-peak before the same rule is
reliable---not a sample or two.

\\textbf{{Humidity stays separate.}} OR-ing humidity agreement into the same
primary alarm raises false alarms without helping much on temperature faults.
Keep humidity as a second self-check on the chip. A frozen humidity channel is
invisible to the temperature rule; humidity speed notices a partial freeze
sooner than agreement alone.

\\textbf{{What this is not.}} These curves are Level~1 fault injection: they
resize already-extracted features. They are not a claim that ordinary room
weather hides faults---the room-climate control already showed the early peak
barely tracks Byrne's shared air. Nor do they promote Sensor~10 or the
mid-October step as proof of detection power. They answer a narrower question:
\\emph{{if}} the local pulse features were smaller, later, or humidity-broken
by a known amount for several cycles, how often would this persistence rule
notice? Waveform-level and physical fault tests remain ahead.

\\subsection*{{What to stage next in the lab}}

The practical target is a \\emph{{deliberate, logged}} disturbance that cuts the
early peak by about one-fifth and lasts for several pulses---for example a
controlled change in heater seating, orientation, or local airflow at the
board---not a giant HVAC event and not a one-pulse bump. At that size, the
peak + time-to-peak rule is in its reliable range in these software trials;
smaller changes would need a quieter metric or a higher false-alarm budget.
The lab run should record what was changed and when, so the synthetic severity
scale can be checked against a real, labeled physical effect.


\\input{{figures/fig-syn-far}}
\\input{{figures/fig-syn-smaller}}
\\input{{figures/fig-syn-delayed}}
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
            "id": "syn-far",
            "pdf": "fig-syn-far.pdf",
            "tex": "fig-syn-far.tex",
            "label": "fig:syn-far",
            "what": "Natural FAR by alarm combo on training weeks.",
            "caption": (
                "How often each alarm rule cries wolf on quiet training weeks "
                "(persistence $\\ge 3$ odd pulses; no synthetic injection). "
                "Peak + time-to-peak stays low; OR-ing humidity into the same "
                "alarm gets noisier."
            ),
            "plot": lambda p: plot_far(summary, p),
        },
        {
            "id": "syn-smaller",
            "pdf": "fig-syn-smaller.pdf",
            "tex": "fig-syn-smaller.tex",
            "label": "fig:syn-smaller",
            "what": "Detection vs fractional peak reduction.",
            "caption": (
                "Software-planted smaller warm-ups on quiet pulses (CORRUPTED "
                "overlay; archive unchanged): fraction caught by peak + "
                "time-to-peak with persistence, versus how much the peak was "
                "reduced. Around a $20\\%$ cut the catch rate crosses $90\\%$. "
                "This sets a lab staging size; it does not score Sensor~10 or "
                "the mid-October step."
            ),
            "plot": lambda p: plot_detection(
                summary,
                p,
                fault="smaller",
                combo="peak_and_t_peak",
                xlabel="How much smaller the warm-up is (fractional peak cut)",
            ),
        },
        {
            "id": "syn-delayed",
            "pdf": "fig-syn-delayed.pdf",
            "tex": "fig-syn-delayed.tex",
            "label": "fig:syn-delayed",
            "what": "Detection vs added time-to-peak delay.",
            "caption": (
                "Software-planted delayed peaks (CORRUPTED overlay): fraction "
                "caught versus added seconds of time-to-peak. Several seconds "
                "of delay are needed before the rule is reliable."
            ),
            "plot": lambda p: plot_detection(
                summary,
                p,
                fault="delayed",
                combo="peak_and_t_peak",
                xlabel="Added delay to time to peak (s)",
            ),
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

    section_rel = "sections/08-synthetic-faults"
    write_section(thesis / f"{section_rel}.tex", summary)

    main_tex = thesis / "main.tex"
    text = main_tex.read_text()
    text = text.replace(
        "\\input{sections/08-what-we-learned}",
        "\\input{sections/09-what-we-learned}",
    )
    include = f"\\input{{{section_rel}}}"
    if include not in text:
        if "\\input{sections/09-what-we-learned}" in text:
            text = text.replace(
                "\\input{sections/09-what-we-learned}",
                include + "\n\n\\input{sections/09-what-we-learned}",
            )
        elif "\\input{sections/07-room-effects}" in text:
            text = text.replace(
                "\\input{sections/07-room-effects}",
                "\\input{sections/07-room-effects}\n\n" + include,
            )
        print(f"Updated {main_tex}")
    main_tex.write_text(text)
    print(f"Wrote {thesis / f'{section_rel}.tex'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
