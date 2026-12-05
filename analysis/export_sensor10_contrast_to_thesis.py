#!/usr/bin/env python3
"""Export Sensor 10 contrast figures: weak pulse, still tracks the room.

Writes thesis PDFs + wrappers. Does not rewrite plant-sensor-data.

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
import pandas as pd

INTEGRITY_ROOT = Path(__file__).resolve().parents[1]
SCRIPT_REL = "analysis/export_sensor10_contrast_to_thesis.py"
CAMPAIGN = "byrne417/impulse-staircase-2026q4"
NODES = ("Byrne417_10", "Byrne417_11", "Byrne417_12")
LABELS = {
    "Byrne417_10": "Sensor 10",
    "Byrne417_11": "Sensor 11",
    "Byrne417_12": "Sensor 12",
}
COLORS = {
    "Byrne417_10": "#C45C26",
    "Byrne417_11": "#1F8A65",
    "Byrne417_12": "#2E79B5",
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


def resolve() -> tuple[Path, Path, Path, Path]:
    raw = os.environ.get("DATA_ROOT")
    if not raw or not Path(raw).is_dir():
        raise SystemExit("Set DATA_ROOT to .../raw")
    campaign = Path(raw).resolve().parent
    index = campaign / "derived" / "impulse_index.csv"
    assess = campaign / "derived" / "protocol_assessment.json"
    if not index.is_file():
        raise SystemExit(f"Missing {index}")
    data_repo = campaign.parents[1]
    thesis_env = os.environ.get("THESIS_ROOT")
    thesis = (
        Path(thesis_env).resolve()
        if thesis_env
        else INTEGRITY_ROOT.parent / "plant-sensor-byrne-thesis"
    )
    (thesis / "figures").mkdir(parents=True, exist_ok=True)
    return index, assess, data_repo, thesis


def style(ax, xlabel, ylabel):
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)
    ax.grid(True, axis="y", alpha=0.3)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)


def write_fig_tex(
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
    path.write_text(
        f"""% =============================================================================
% FIGURE PROVENANCE — {figure_id}
% =============================================================================
% What: {what}
% Data: plant-sensor-data @ {data_commit} / impulse_index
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
    )


def match_pair(df: pd.DataFrame, a: str, b: str, col: str) -> pd.DataFrame:
    left = (
        df.loc[df["node_id"] == a, ["heater_on_server_time", col]]
        .rename(columns={col: "xa"})
        .sort_values("heater_on_server_time")
    )
    right = (
        df.loc[df["node_id"] == b, ["heater_on_server_time", col]]
        .rename(columns={col: "xb"})
        .sort_values("heater_on_server_time")
    )
    return pd.merge_asof(
        left,
        right,
        on="heater_on_server_time",
        tolerance=pd.Timedelta("15min"),
        direction="nearest",
    ).dropna()


def main() -> int:
    index_path, assess_path, data_repo, thesis = resolve()
    idx = pd.read_csv(index_path)
    c = idx.loc[idx["complete"]].copy()
    c["impulse_date"] = pd.to_datetime(c["impulse_date"])
    c["heater_on_server_time"] = pd.to_datetime(
        c["heater_on_server_time"], utc=True, errors="coerce"
    )
    assess = json.loads(assess_path.read_text()) if assess_path.is_file() else {}

    settled = c[c["impulse_date"] >= "2026-10-16"].copy()
    stats = {}
    for a, b in (("Byrne417_10", "Byrne417_11"), ("Byrne417_10", "Byrne417_12")):
        m = match_pair(settled, a, b, "baseline_mean_F")
        stats[f"{a}_vs_{b}_T"] = {
            "n": int(len(m)),
            "corr": round(float(m["xa"].corr(m["xb"])), 5) if len(m) else None,
        }
        m_rh = match_pair(settled, a, b, "baseline_RH")
        stats[f"{a}_vs_{b}_RH"] = {
            "n": int(len(m_rh)),
            "corr": round(float(m_rh["xa"].corr(m_rh["xb"])), 5) if len(m_rh) else None,
        }

    out_dir = INTEGRITY_ROOT / "derived" / "sensor10_contrast"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "sensor10_contrast.json").write_text(
        json.dumps(
            {
                "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "baseline_agreement_settled": stats,
                "protocol_peaks": {
                    n: assess.get("per_node", {}).get(n, {})
                    for n in NODES
                },
            },
            indent=2,
        )
        + "\n"
    )

    data_commit = git_short(data_repo)
    integrity_commit = git_short(INTEGRITY_ROOT)
    thesis_commit = git_short(thesis)
    exported_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    fig_dir = thesis / "figures"

    # Daily median peak
    fig, ax = plt.subplots(figsize=(7.0, 3.6))
    for node in NODES:
        g = c[c["node_id"] == node]
        daily = g.groupby(g["impulse_date"].dt.date)["peak_dT_F"].median()
        ax.plot(
            pd.to_datetime(list(daily.index)),
            daily.values,
            color=COLORS[node],
            lw=1.6,
            label=LABELS[node],
        )
    ax.axvline(pd.Timestamp("2026-10-16"), color="0.5", ls="--", lw=1)
    ax.text(
        pd.Timestamp("2026-10-16"),
        ax.get_ylim()[1] * 0.92 if ax.get_ylim()[1] else 1.0,
        "settled",
        fontsize=8,
        color="0.45",
        ha="left",
    )
    style(ax, "Date", "Daily median temperature rise after heat pulse (°F)")
    ax.legend(frameon=False, fontsize=9)
    fig.tight_layout()
    pdf_peak = "fig-sensor10-daily-peak.pdf"
    fig.savefig(fig_dir / pdf_peak, bbox_inches="tight")
    plt.close(fig)
    write_fig_tex(
        fig_dir / "fig-sensor10-daily-peak.tex",
        figure_id="sensor10-daily-peak",
        pdf_name=pdf_peak,
        caption=(
            "Daily median heat-pulse temperature rise for Sensors~10, 11, and~12. "
            "After mid-October, Sensor~10's peak stays tiny while 11 and~12 remain "
            "near $1\\,^\\circ\\mathrm{F}$."
        ),
        label="fig:sensor10-daily-peak",
        what="Daily median peak rise, all three sensors.",
        data_commit=data_commit,
        integrity_commit=integrity_commit,
        thesis_commit=thesis_commit,
        exported_utc=exported_utc,
    )

    # Daily median baseline temperature
    fig, ax = plt.subplots(figsize=(7.0, 3.6))
    for node in NODES:
        g = c[c["node_id"] == node]
        daily = g.groupby(g["impulse_date"].dt.date)["baseline_mean_F"].median()
        ax.plot(
            pd.to_datetime(list(daily.index)),
            daily.values,
            color=COLORS[node],
            lw=1.6,
            label=LABELS[node],
        )
    style(
        ax,
        "Date",
        "Daily median heater-off room temperature (°F)",
    )
    ax.legend(frameon=False, fontsize=9)
    fig.tight_layout()
    pdf_base = "fig-sensor10-daily-baseline.pdf"
    fig.savefig(fig_dir / pdf_base, bbox_inches="tight")
    plt.close(fig)
    write_fig_tex(
        fig_dir / "fig-sensor10-daily-baseline.tex",
        figure_id="sensor10-daily-baseline",
        pdf_name=pdf_base,
        caption=(
            "Daily median heater-off baseline temperature for Sensors~10, 11, and~12. "
            "Sensor~10's ordinary room stream still tracks its neighbors even while "
            "its heat-pulse response is weak "
            f"(settled baseline correlations "
            f"$r\\approx{stats['Byrne417_10_vs_Byrne417_11_T']['corr']:.3f}$ "
            f"vs~11 and "
            f"$r\\approx{stats['Byrne417_10_vs_Byrne417_12_T']['corr']:.3f}$ "
            f"vs~12)."
        ),
        label="fig:sensor10-daily-baseline",
        what="Daily median baseline temperature, all three sensors.",
        data_commit=data_commit,
        integrity_commit=integrity_commit,
        thesis_commit=thesis_commit,
        exported_utc=exported_utc,
    )

    print(f"Wrote {fig_dir / pdf_peak}")
    print(f"Wrote {fig_dir / pdf_base}")
    print(f"Wrote {out_dir / 'sensor10_contrast.json'}")
    print("baseline stats:", json.dumps(stats, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
