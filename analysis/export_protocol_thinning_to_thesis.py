#!/usr/bin/env python3
"""Export CORRUPTED protocol-thinning section to the Overleaf sibling.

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
SCRIPT_REL = "analysis/export_protocol_thinning_to_thesis.py"
CORRUPTED = INTEGRITY_ROOT / "derived" / "CORRUPTED_protocol_thinning"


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
    payload = CORRUPTED / "CORRUPTED_protocol_thinning.json"
    if not payload.is_file():
        raise SystemExit(f"Missing {payload}; run analysis/06_protocol_thinning.py first")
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


def lab_rows(curves: list[dict]) -> pd.DataFrame:
    rows = [
        c
        for c in curves
        if c["fault"] == "smaller" and abs(c["severity"] - 0.20) < 1e-9
    ]
    return pd.DataFrame(rows)


def plot_dense_heatmap(df: pd.DataFrame, pdf: Path) -> None:
    """Catch rate at 20% peak cut, 30-min cadence, by sample step × window."""
    dense = df[df["pulse_stride"] == 1].copy()
    dts = sorted(dense["dt_s"].unique())
    wins = sorted(dense["window_s"].unique())
    mat = np.full((len(wins), len(dts)), np.nan)
    for i, w in enumerate(wins):
        for j, d in enumerate(dts):
            hit = dense[(dense["window_s"] == w) & (dense["dt_s"] == d)]
            if len(hit):
                mat[i, j] = 100.0 * float(hit.iloc[0]["detection_rate"])
    fig, ax = plt.subplots(figsize=(6.6, 3.8))
    im = ax.imshow(mat, origin="lower", aspect="auto", cmap="YlGn", vmin=80, vmax=100)
    ax.set_xticks(range(len(dts)))
    ax.set_xticklabels([f"{d:g}" for d in dts])
    ax.set_yticks(range(len(wins)))
    ax.set_yticklabels([f"{w:.0f}" for w in wins])
    for i in range(len(wins)):
        for j in range(len(dts)):
            if np.isfinite(mat[i, j]):
                ax.text(
                    j,
                    i,
                    f"{mat[i, j]:.0f}%",
                    ha="center",
                    va="center",
                    fontsize=9,
                    color="0.15" if mat[i, j] >= 90 else "0.35",
                )
    style_axes(
        ax,
        "Sample step during the early warm-up (s)",
        "Analysis window after heater start (s)",
        grid_axis="both",
    )
    ax.grid(False)
    cbar = fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
    cbar.set_label("Fraction of 20% peak-cut faults caught (%)")
    fig.tight_layout()
    fig.savefig(pdf, format="pdf", bbox_inches="tight")
    plt.close(fig)


def plot_budget_scatter(df: pd.DataFrame, pdf: Path) -> None:
    """Catch vs early samples/day; marker encodes pulse interval."""
    fig, ax = plt.subplots(figsize=(6.6, 3.8))
    styles = {
        1: ("o", "~30 min between pulses"),
        2: ("s", "~1 h between pulses"),
        4: ("D", "~2 h between pulses"),
    }
    for stride, (marker, label) in styles.items():
        g = df[df["pulse_stride"] == stride]
        x = [r["budget"]["approx_early_samples_per_day"] for _, r in g.iterrows()]
        y = [100.0 * float(r["detection_rate"]) for _, r in g.iterrows()]
        ax.scatter(x, y, marker=marker, s=42, label=label, zorder=3)
    ax.axhline(90, color="0.55", ls="--", lw=1)
    x_all = [r["budget"]["approx_early_samples_per_day"] for _, r in df.iterrows()]
    ax.text(max(x_all), 91.2, "90% catch", fontsize=8, color="0.45", ha="right")
    ax.set_xscale("log")
    ax.set_ylim(80, 102)
    style_axes(
        ax,
        "Early warm-up samples per sensor per day (log scale)",
        "Fraction of 20% peak-cut faults caught (%)",
    )
    ax.legend(frameon=False, fontsize=8, loc="lower right")
    fig.tight_layout()
    fig.savefig(pdf, format="pdf", bbox_inches="tight")
    plt.close(fig)


def write_table_tex(path: Path, df: pd.DataFrame) -> None:
    dense = df[df["pulse_stride"] == 1].sort_values(["dt_s", "window_s"])
    rows = []
    for _, r in dense.iterrows():
        rows.append(
            f"{r['dt_s']:g} & {r['window_s']:.0f} & "
            f"{r['budget']['n_early_samples_per_pulse']} & "
            f"{100 * r['detection_rate']:.1f}\\% & "
            f"{r['far_train']['alarms_per_node_day_mean']:.3f} \\\\"
        )
    body = f"""% Auto-generated table — protocol thinning (30-min cadence)
\\begin{{table}}[htbp]
  \\centering
  \\caption{{Cheaper early-window budgets at the campaign pulse cadence
    ($\\approx 30$~min). Catch rate is for a software-planted $20\\%$ smaller
    warm-up scored by peak + time-to-peak with $\\ge 3$-pulse persistence
    (CORRUPTED overlays; archive unchanged).}}
  \\label{{tab:protocol-thinning}}
  \\begin{{tabular}}{{rrrrr}}
    \\hline
    Sample step (s) & Window (s) & Early samples/pulse & Catch rate &
      FAR /sensor/day \\\\
    \\hline
    {chr(10).join("    " + row for row in rows)}
    \\hline
  \\end{{tabular}}
\\end{{table}}
"""
    path.write_text(body)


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
% WARNING: CORRUPTED protocol-thinning study — not campaign archive truth.
% Data read-only: plant-sensor-data @ {data_commit}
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
    dense = d.get("cheapest_ok_dense_cadence") or {}
    cheap = d.get("cheapest_ok") or {}
    base = d.get("baseline_20pct") or {}
    dt = dense.get("dt_s", 2.0)
    win = dense.get("window_s", 30.0)
    n_samp = (dense.get("budget") or {}).get("n_early_samples_per_pulse", 16)
    det = 100 * dense.get("detection_rate", 0.9)
    base_det = 100 * base.get("detection_rate", 0.92)
    cheap_int = (cheap.get("budget") or {}).get("pulse_interval_label", "~2 h")
    cheap_lat = (cheap.get("budget") or {}).get("approx_alarm_latency_h", 6.0)
    body = f"""% =============================================================================
% SECTION PROVENANCE
% =============================================================================
% Section: CORRUPTED protocol thinning — how little data still catches the lab fault.
% WARNING: simulated field budgets + synthetic overlays, not archive truth.
% Export: plant-sensor-byrne-integrity/{SCRIPT_REL}
% =============================================================================

\\section{{How little data is enough?}}

The campaign recorded densely: about every half second for the first minute
after each heater start, and a pulse about every thirty minutes. Field firmware
will want less---coarser samples, a shorter analysis window, or fewer pulses per
day---so the practical question is how much of that budget the persistence alarm
actually needs.

We answer it the same way as the alarm-sizing section: keep the Byrne archive
untouched, re-extract peak height and time-to-peak from thinned copies of the
dense pulses, refit the quiet-week thresholds, and plant the same CORRUPTED
$20\\%$ smaller-warm-up overlays. Every product lives under
\\texttt{{plant-sensor-byrne-integrity/derived/CORRUPTED\\_protocol\\_thinning/}}.

\\subsection*{{Sample step and analysis window}}

At the campaign's thirty-minute cadence, the baseline ($0.5$~s through $60$~s)
still catches about ${base_det:.0f}\\%$ of those lab-sized faults. Stopping the
analysis at $20$~s barely hurts, because the warm-up already peaks near
$7$--$8$~s. Coarser sampling does matter at the edge: $1$--$2$~s steps with a
$20$~s window dip a little under $90\\%$ catch, while
${dt:g}$~s sampling and a ${win:.0f}$~s window still clear the bar at about
${det:.0f}\\%$ with only ${n_samp}$ early samples per pulse
(Table~\\ref{{tab:protocol-thinning}}, Figure~\\ref{{fig:thin-dense}}).

\\subsection*{{Pulse interval}}

Keeping every second or fourth pulse ($\\approx 1$--$2$~h) does not rewrite the
features on the pulses you keep. What changes is the sample bill and the
wall-clock time to accumulate three odd pulses. The cheapest schedule that still
meets $\\ge 90\\%$ catch with low false alarms uses pulses about every
{cheap_int} at $2$~s / $20$~s---but persistence then takes on the order of
${cheap_lat:.0f}$~hours to alarm (Figure~\\ref{{fig:thin-budget}}). For a field
watch that should notice a lasting local change within a couple of hours, stay
near the thirty-minute cadence and spend the savings on coarser samples and a
shorter window instead.

\\subsection*{{What this recommends}}

A practical first field cut is: sample the early warm-up at $1$--$2$~s, stop
analyzing by about $30$~s (or keep $0.5$~s if you insist on a $20$~s window),
and keep pulses near half-hourly if alarm latency matters. Humidity checks still
need the longer recover window; this thinning study budgets only the early
temperature alarm. As with the synthetic-fault curves, none of these numbers
score Sensor~10 or the mid-October step---they only say how little of the dense
campaign record the frozen persistence rule needs to keep catching a lasting
one-fifth peak cut.


\\input{{figures/tab-protocol-thinning}}
\\input{{figures/fig-thin-dense}}
\\input{{figures/fig-thin-budget}}
"""
    path.write_text(body)


def main() -> int:
    payload_path, data_repo, thesis = resolve_paths()
    payload = json.loads(payload_path.read_text())
    summary = payload["summary"]
    df = lab_rows(summary["curves"])
    data_commit = git_short(data_repo)
    integrity_commit = git_short(INTEGRITY_ROOT)
    thesis_commit = git_short(thesis)
    exported_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    fig_dir = thesis / "figures"

    write_table_tex(fig_dir / "tab-protocol-thinning.tex", df)
    print(f"Wrote {fig_dir / 'tab-protocol-thinning.tex'}")

    figs = [
        {
            "id": "thin-dense",
            "pdf": "fig-thin-dense.pdf",
            "tex": "fig-thin-dense.tex",
            "label": "fig:thin-dense",
            "what": "20% peak-cut catch rate vs sample step and window (30-min cadence).",
            "caption": (
                "How often a software-planted $20\\%$ smaller warm-up is caught "
                "when the early pulse is thinned in sample step and analysis "
                "window, keeping the campaign's $\\approx 30$-minute pulse "
                "cadence (CORRUPTED overlays; Sensors 11/12). Numbers inside "
                "cells are catch rates (\\%)."
            ),
            "plot": lambda p: plot_dense_heatmap(df, p),
        },
        {
            "id": "thin-budget",
            "pdf": "fig-thin-budget.pdf",
            "tex": "fig-thin-budget.tex",
            "label": "fig:thin-budget",
            "what": "Catch rate vs early samples/day for three pulse intervals.",
            "caption": (
                "Catch rate for a $20\\%$ peak cut versus early warm-up samples "
                "per sensor per day. Marker shape is the pulse interval "
                "($\\approx 30$~min, $1$~h, or $2$~h). Lengthening the interval "
                "mainly reduces the daily sample bill and slows persistence; "
                "it does not improve detection of the planted fault."
            ),
            "plot": lambda p: plot_budget_scatter(df, p),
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

    # Rename conclusions 08 → 09 if needed, then insert thinning as 08.
    learned_08 = thesis / "sections" / "08-what-we-learned.tex"
    learned_09 = thesis / "sections" / "09-what-we-learned.tex"
    if learned_08.is_file() and not learned_09.is_file():
        learned_08.rename(learned_09)
        print(f"Renamed {learned_08.name} → {learned_09.name}")

    section_rel = "sections/08-protocol-thinning"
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
        elif "\\input{sections/07-synthetic-faults}" in text:
            text = text.replace(
                "\\input{sections/07-synthetic-faults}",
                "\\input{sections/07-synthetic-faults}\n\n" + include,
            )
        print(f"Updated {main_tex}")
    main_tex.write_text(text)
    print(f"Wrote {thesis / f'{section_rel}.tex'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
