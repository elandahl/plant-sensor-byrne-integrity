#!/usr/bin/env python3
"""Export simple-feature decision section + bar charts to the Overleaf sibling.

Requires ``analysis/03_simple_features.py`` outputs in derived/.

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
SCRIPT_REL = "analysis/export_simple_features_to_thesis.py"
FEAT_REL = "analysis/03_simple_features.py"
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


def resolve_paths() -> tuple[Path, Path, Path]:
    raw = os.environ.get("DATA_ROOT")
    if not raw or not Path(raw).is_dir():
        raise SystemExit("Set DATA_ROOT to .../raw")
    campaign = Path(raw).resolve().parent
    data_repo = campaign.parents[1]
    payload = campaign / "derived" / "simple_features.json"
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


def style_axes(ax, xlabel, ylabel):
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)
    ax.grid(True, axis="y", alpha=0.3)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)


def plot_steadiness(summary: dict, pdf: Path) -> None:
    items = sorted(summary["steadiness"].items(), key=lambda kv: kv[1]["rel_iqr_mean"])
    labels = [v["label"] for _, v in items]
    # shorten labels for plot
    short = []
    for lab in labels:
        short.append(lab.replace(" (°F)", "").replace(" (%RH)", "").replace(", ", "\n"))
    vals11 = [v["rel_iqr_by_node"]["Byrne417_11"] for _, v in items]
    vals12 = [v["rel_iqr_by_node"]["Byrne417_12"] for _, v in items]
    x = np.arange(len(labels))
    w = 0.38
    fig, ax = plt.subplots(figsize=(7.8, 4.0))
    ax.bar(x - w / 2, vals11, w, color="#1F8A65", label="Sensor 11")
    ax.bar(x + w / 2, vals12, w, color="#2E79B5", label="Sensor 12")
    ax.set_xticks(x)
    ax.set_xticklabels(short, fontsize=7.5)
    style_axes(ax, "Feature", "Spread on normal days\n(IQR ÷ |median|)")
    ax.legend(frameon=False)
    fig.tight_layout()
    fig.savefig(pdf, format="pdf", bbox_inches="tight")
    plt.close(fig)


def plot_independence(summary: dict, pdf: Path) -> None:
    items = list(summary["independence_from_peak"].items())
    labels = [v["label"] for _, v in items]
    short = [
        lab.replace(" (°F)", "")
        .replace(" (%RH)", "")
        .replace(" (°F·s)", "")
        .replace(" (°F/s)", "")
        .replace(", ", "\n")
        for lab in labels
    ]
    rvals = [v["abs_spearman_vs_peak_mean"] for _, v in items]
    fig, ax = plt.subplots(figsize=(7.8, 3.8))
    x = np.arange(len(labels))
    colors = ["#888888" if r >= 0.5 else "#1F8A65" for r in rvals]
    ax.bar(x, rvals, color=colors)
    ax.axhline(0.5, color="0.5", ls="--", lw=1)
    ax.text(len(labels) - 0.5, 0.52, "mostly same as peak", fontsize=8, color="0.45", ha="right")
    ax.set_xticks(x)
    ax.set_xticklabels(short, fontsize=7.5)
    style_axes(ax, "Feature", "How tightly tied to peak height\n(|rank correlation|)")
    ax.set_ylim(0, 1.05)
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
% Data: plant-sensor-data @ {data_commit} / {CAMPAIGN}/derived/simple_features.json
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
    # Numbers are baked into prose from the decision already; summary kept for
    # future table expansion without forcing jargon into the narrative.
    _ = summary
    body = f"""% =============================================================================
% SECTION PROVENANCE
% =============================================================================
% Section: which simple per-pulse numbers firmware should report.
% Export: plant-sensor-byrne-integrity/{SCRIPT_REL}
% =============================================================================

\\section{{Which numbers should firmware report?}}

The earlier sections showed that the early temperature warm-up is clear and
steady, that the usual curve barely drifts after mid-October, and that humidity
adds a second, physics-based check. A field board cannot ship every offline
score. This section asks a practical question: of the simple numbers one could
compute after each pulse, which ones are steady on ordinary days, which ones
add new information rather than repeating the peak height, and which ones still
make sense when the room dries out in winter?

We compared nine candidates on Sensors~11 and~12: peak height, time to peak,
cool-down drop and cool-down rate, total warmth over the first minute, shape
mismatch to the usual curve, raw humidity dip, humidity agreement with the
fixed-water prediction (about two to four minutes after the heater), and
humidity response speed (same idea, earlier window). Training weeks are the
settled stretch from 16~October through 14~November; the later weeks are a
holdout for season drift.

\\textbf{{What should go on the device.}} Three numbers earn a place in the
first firmware cut:
\\begin{{itemize}}
  \\item \\textbf{{Peak temperature rise}} --- the steadiest useful temperature
        check and the primary integrity channel.
  \\item \\textbf{{Time to peak}} --- fairly steady and mostly independent of
        peak height; a cheap timing check.
  \\item \\textbf{{Humidity agreement}} (measured $\\div$ predicted drop over
        about two to four minutes) --- almost independent of the temperature
        peak, and stable across the dry season.
\\end{{itemize}}

Humidity response speed is a useful \\emph{{optional}} field: it is also
independent of peak height and is where Sensor~11's gradual humidity slowdown
appeared, but it is noisier than the later agreement ratio.

\\textbf{{What can wait.}} Total warmth and cool-down look steady, but they
mostly move with the peak (rank correlation near $0.8$). Once peak height is
reported, they add little new integrity information on this campaign. The raw
humidity dip shrinks when the room dries out, so it should not be reported
alone. Shape mismatch remains useful offline---it needs a stored template and
shows more pulse-to-pulse scatter by design---but peak height plus time to peak
cover the first on-device temperature cut.

\\input{{figures/fig-features-steadiness}}
\\input{{figures/fig-features-independence}}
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
            "id": "features-steadiness",
            "pdf": "fig-features-steadiness.pdf",
            "tex": "fig-features-steadiness.tex",
            "label": "fig:features-steadiness",
            "what": "Relative IQR of each simple feature on training weeks.",
            "caption": (
                "How steady each simple number is on normal training weeks "
                "(interquartile range divided by the absolute median; smaller is "
                "steadier). Peak height and total warmth are the steadiest "
                "temperature numbers; raw humidity dip and shape mismatch vary more."
            ),
            "plot": lambda p: plot_steadiness(summary, p),
        },
        {
            "id": "features-independence",
            "pdf": "fig-features-independence.pdf",
            "tex": "fig-features-independence.tex",
            "label": "fig:features-independence",
            "what": "Absolute Spearman correlation of each feature vs peak height.",
            "caption": (
                "How tightly each number tracks peak height on training weeks "
                "(absolute rank correlation). Warmth and cool-down sit with the peak; "
                "time to peak and the humidity checks mostly do not."
            ),
            "plot": lambda p: plot_independence(summary, p),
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

    section_rel = "sections/05-simple-features"
    write_section(thesis / f"{section_rel}.tex", summary)

    main_tex = thesis / "main.tex"
    text = main_tex.read_text()
    include = f"\\input{{{section_rel}}}"
    # Migrate older filenames if a prior export left them behind.
    text = text.replace("\\input{sections/06-simple-features}", include)
    text = text.replace(
        "\\input{sections/05-what-we-learned}",
        "\\input{sections/06-what-we-learned}",
    )
    if include not in text:
        if "\\input{sections/06-what-we-learned}" in text:
            text = text.replace(
                "\\input{sections/06-what-we-learned}",
                include + "\n\n\\input{sections/06-what-we-learned}",
            )
        else:
            text = text.replace("\\end{document}", include + "\n\n\\end{document}")
        print(f"Updated {main_tex}")
    main_tex.write_text(text)

    print(f"Wrote {thesis / f'{section_rel}.tex'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
