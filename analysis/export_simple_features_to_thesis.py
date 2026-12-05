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


SHORT_FEATURE = {
    "peak_dT_F": "Peak height",
    "t_peak_s": "Time to peak",
    "cool_drop_F": "Cool-down drop",
    "cool_rate_F_per_s": "Cool-down rate",
    "warmth_F_s": "Total warmth",
    "shape_mismatch_F": "Shape mismatch",
    "rh_dip_pct": "Humidity dip",
    "humidity_agreement": "Humidity agreement",
    "humidity_speed": "Humidity speed",
}


def style_axes(ax, xlabel, ylabel, *, grid_axis="y"):
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)
    ax.grid(True, axis=grid_axis, alpha=0.3)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)


def plot_steadiness(summary: dict, pdf: Path) -> None:
    # Steadiest at top: horizontal bars so short names stay readable.
    items = sorted(
        summary["steadiness"].items(),
        key=lambda kv: kv[1]["rel_iqr_mean"],
    )
    short = [SHORT_FEATURE[k] for k, _ in items]
    vals11 = [v["rel_iqr_by_node"]["Byrne417_11"] for _, v in items]
    vals12 = [v["rel_iqr_by_node"]["Byrne417_12"] for _, v in items]
    y = np.arange(len(short))
    h = 0.38
    fig, ax = plt.subplots(figsize=(6.8, 4.8))
    ax.barh(y - h / 2, vals11, h, color="#1F8A65", label="Sensor 11")
    ax.barh(y + h / 2, vals12, h, color="#2E79B5", label="Sensor 12")
    ax.set_yticks(y)
    ax.set_yticklabels(short, fontsize=9)
    ax.invert_yaxis()
    ax.set_xticks([0.0, 0.2, 0.4, 0.6, 0.8])
    style_axes(
        ax,
        "Spread on normal days (IQR ÷ |median|)",
        "Feature",
        grid_axis="x",
    )
    ax.legend(frameon=False, loc="upper right")
    fig.tight_layout()
    fig.savefig(pdf, format="pdf", bbox_inches="tight")
    plt.close(fig)


def plot_independence(summary: dict, pdf: Path) -> None:
    # Most independent of peak (lowest |r|) at top.
    items = sorted(
        summary["independence_from_peak"].items(),
        key=lambda kv: kv[1]["abs_spearman_vs_peak_mean"],
    )
    short = [SHORT_FEATURE[k] for k, _ in items]
    rvals = [v["abs_spearman_vs_peak_mean"] for _, v in items]
    y = np.arange(len(short))
    colors = ["#888888" if r >= 0.5 else "#1F8A65" for r in rvals]
    fig, ax = plt.subplots(figsize=(6.8, 4.4))
    ax.barh(y, rvals, color=colors)
    ax.axvline(0.5, color="0.5", ls="--", lw=1)
    ax.text(
        0.52,
        0.98,
        "mostly same as peak →",
        fontsize=8,
        color="0.45",
        ha="left",
        va="top",
        transform=ax.get_xaxis_transform(),
    )
    ax.set_yticks(y)
    ax.set_yticklabels(short, fontsize=9)
    ax.invert_yaxis()
    ax.set_xlim(0, 1.05)
    style_axes(
        ax,
        "How tightly tied to peak height (|rank correlation|)",
        "Feature",
        grid_axis="x",
    )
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


def write_decision_table_tex(path: Path, *, data_commit: str, integrity_commit: str,
                             thesis_commit: str, exported_utc: str) -> None:
    """Human decision table (qualitative synthesis of the bake-off)."""
    body = f"""% =============================================================================
% TABLE PROVENANCE — features-decision
% =============================================================================
% What: Firmware recommendation for simple per-pulse numbers (Sensors 11/12).
% Data: plant-sensor-data @ {data_commit} / {CAMPAIGN}/derived/simple_features.json
% Export: plant-sensor-byrne-integrity @ {integrity_commit} / {SCRIPT_REL}
% Thesis: plant-sensor-byrne-thesis @ {thesis_commit}
% Exported (UTC): {exported_utc}
% =============================================================================

\\begin{{table}}[htbp]
  \\centering
  \\small
  \\caption{{Which simple numbers belong in the first firmware report.
    Steadiness is judged on settled training weeks (16~October--14~November).
    Humidity agreement uses a two-to-four-minute window; humidity speed uses
    40--80~s. ``Vs peak'' asks whether the number mostly duplicates the early
    temperature peak. ``Dry weeks'' compares later holdout medians to training
    (near $1$ is stable; raw humidity dip falls to about $0.63\\times$).}}
  \\label{{tab:features-decision}}
  \\begin{{tabular}}{{@{{}}lllll@{{}}}}
    \\toprule
    Number & Steadiness & Vs peak & Dry weeks & Firmware \\\\
    \\midrule
    Peak height & Excellent & --- & Stable & Report \\\\
    Time to peak & Good & Mostly new & Stable & Report \\\\
    Humidity agreement & Fair & Independent & Stable & Report \\\\
    Humidity speed & Fair (Sensor~12); drifts on 11 & Independent & Mixed by sensor & Optional / offline \\\\
    Total warmth & Excellent & Same as peak & Stable & Offline retain \\\\
    Cool-down drop / rate & Good / fair & Correlated on quiet weeks & Stable & Offline retain \\\\
    Humidity dip (raw) & Poor & Independent & Breaks & Skip \\\\
    Shape mismatch & Small median, wide fraction & Mostly new & Stable & Offline retain \\\\
    \\bottomrule
  \\end{{tabular}}
\\end{{table}}
"""
    path.write_text(body)


def write_section(path: Path, summary: dict) -> None:
    _ = summary  # figures carry quantitative detail; table carries the decision
    body = f"""% =============================================================================
% SECTION PROVENANCE
% =============================================================================
% Section: which simple per-pulse numbers firmware should report.
% Export: plant-sensor-byrne-integrity/{SCRIPT_REL}
% =============================================================================

\\section{{Which numbers should firmware report?}}

The earlier sections showed a clear, steady early warm-up, a useful humidity
self-check, and---when one pulse feature drifted---excellent heater-off
agreement between the two boards. A field board still cannot ship every
offline score. On Sensors~11 and~12 we compared nine simple numbers after each
pulse---peak height, time to peak, cool-down drop and rate, total warmth,
shape mismatch, raw humidity dip, humidity agreement (about two to four
minutes), and humidity response speed (earlier window)---asking which are
steadiest on the settled training weeks (16~October--14~November), which
merely repeat the peak height, and which still hold into the drier holdout
weeks.

Table~\\ref{{tab:features-decision}} is a \\emph{{first-cut report}} list, not a
claim that discarded fields lack diagnostic value. Report peak temperature
rise, time to peak, and humidity agreement on the device. Treat humidity
response speed as optional: Sensor~12 looks steadier while Sensor~11 drifts,
so a campaign-wide ``mostly stable'' label would mislead. Keep warmth,
cool-down, and shape mismatch in the offline analysis even when they correlate
with peak height on quiet weeks---correlation in normal operation does not
prove they are useless under physical faults, and fractional spread is a poor
score for a near-zero mismatch metric. Skip only the raw humidity dip for the
first on-device list (it breaks in dry weeks). Reporting a number is not the
same as using it in the primary alarm---that distinction is made with
feature-level synthetic faults after the room-climate control. The bar charts
below show the steadiness and independence numbers behind the table.

\\input{{figures/tab-features-decision}}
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

    write_decision_table_tex(
        fig_dir / "tab-features-decision.tex",
        data_commit=data_commit,
        integrity_commit=integrity_commit,
        thesis_commit=thesis_commit,
        exported_utc=exported_utc,
    )
    print(f"Wrote {fig_dir / 'tab-features-decision.tex'}")

    section_rel = "sections/06-simple-features"
    write_section(thesis / f"{section_rel}.tex", summary)

    main_tex = thesis / "main.tex"
    text = main_tex.read_text()
    include = f"\\input{{{section_rel}}}"
    # Migrate older filenames if a prior export left them behind.
    text = text.replace("\\input{sections/06-simple-features}", include)
    text = text.replace(
        "\\input{sections/05-what-we-learned}",
        "\\input{sections/07-what-we-learned}",
    )
    text = text.replace(
        "\\input{sections/06-what-we-learned}",
        "\\input{sections/07-what-we-learned}",
    )
    if include not in text:
        if "\\input{sections/07-what-we-learned}" in text:
            text = text.replace(
                "\\input{sections/07-what-we-learned}",
                include + "\n\n\\input{sections/07-what-we-learned}",
            )
        else:
            text = text.replace("\\end{document}", include + "\n\n\\end{document}")
        print(f"Updated {main_tex}")
    main_tex.write_text(text)

    print(f"Wrote {thesis / f'{section_rel}.tex'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
