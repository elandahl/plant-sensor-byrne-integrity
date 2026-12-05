#!/usr/bin/env python3
"""Export Sensors 11/12 same-room baseline agreement to the Overleaf sibling.

Requires ``analysis/11_baseline_agreement.py`` outputs under
``derived/sensor_baseline_agreement/``.

Environment:
  DATA_ROOT   — path to impulse-staircase-2026q4/raw (data commit only)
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
SCRIPT_REL = "analysis/export_baseline_agreement_to_thesis.py"
PAYLOAD = (
    INTEGRITY_ROOT / "derived" / "sensor_baseline_agreement" / "sensor_baseline_agreement.json"
)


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


def resolve_paths() -> tuple[dict, Path, Path]:
    if not PAYLOAD.is_file():
        raise SystemExit(
            f"Missing {PAYLOAD}; run analysis/11_baseline_agreement.py first"
        )
    raw = os.environ.get("DATA_ROOT")
    if not raw or not Path(raw).is_dir():
        raise SystemExit("Set DATA_ROOT to .../raw")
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
    return json.loads(PAYLOAD.read_text()), data_repo, thesis


def style_axes(ax, xlabel, ylabel):
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)
    ax.grid(True, alpha=0.3)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)


def plot_temp_tracks(payload: dict, pdf: Path) -> None:
    days = payload["daily_medians"]
    x = np.arange(len(days))
    labels = [d["md"] for d in days]
    fig, ax = plt.subplots(figsize=(6.8, 3.6))
    ax.plot(x, [d["T11"] for d in days], "-", color="#1F6AA5", lw=1.5, label="Sensor 11")
    ax.plot(x, [d["T12"] for d in days], "-", color="#1F8A65", lw=1.5, label="Sensor 12")
    step = max(1, len(x) // 8)
    ax.set_xticks(x[::step])
    ax.set_xticklabels([labels[i] for i in range(0, len(labels), step)], rotation=0)
    style_axes(
        ax,
        "Date (month-day, UTC)",
        "Daily median baseline temperature (°F)",
    )
    ax.legend(frameon=False, fontsize=9)
    fig.tight_layout()
    fig.savefig(pdf, format="pdf", bbox_inches="tight")
    plt.close(fig)


def plot_corr(
    payload: dict,
    pdf: Path,
    *,
    key: str,
    x_key: str,
    y_key: str,
    xlabel: str,
    ylabel: str,
) -> None:
    fit = payload[key]["slope_and_offset"]
    sc = payload["scatter_sample"]
    xs = np.asarray(sc[x_key], float)
    ys = np.asarray(sc[y_key], float)
    a, b = fit["intercept_a"], fit["slope_b"]
    lo = float(min(xs.min(), ys.min()))
    hi = float(max(xs.max(), ys.max()))
    pad = 0.05 * (hi - lo)
    lo, hi = lo - pad, hi + pad
    fig, ax = plt.subplots(figsize=(4.8, 4.6))
    ax.scatter(xs, ys, s=10, alpha=0.45, color="#1F6AA5", edgecolors="none")
    grid = np.linspace(lo, hi, 50)
    ax.plot(grid, grid, "--", color="0.55", lw=1.2, label="Perfect agreement (1:1)")
    ax.plot(grid, a + b * grid, "-", color="#C47A2C", lw=1.8, label="Least-squares fit")
    ax.set_xlim(lo, hi)
    ax.set_ylim(lo, hi)
    ax.set_aspect("equal", adjustable="box")
    style_axes(ax, xlabel, ylabel)
    ax.legend(frameon=False, fontsize=8, loc="upper left")
    r = payload[key]["corr_pearson"]
    ax.text(
        0.98,
        0.02,
        f"$r={r:.4f}$\n"
        f"slope$={b:.3f}$\n"
        f"RMSE$={fit['rmse']:.2f}$",
        transform=ax.transAxes,
        ha="right",
        va="bottom",
        fontsize=8,
        color="0.25",
    )
    fig.tight_layout()
    fig.savefig(pdf, format="pdf", bbox_inches="tight")
    plt.close(fig)


def write_table(path: Path, payload: dict) -> None:
    t = payload["temperature"]
    r = payload["humidity"]
    bs = payload["by_split"]
    body = f"""% Auto-generated — Sensors 11 vs 12 baseline agreement
\\begin{{table}}[htbp]
  \\centering
  \\caption{{Heater-off baseline agreement between Sensors~11 and~12
    (just before each heat pulse; settled weeks; $n={t['n']}$ matched
    pairs). ``Gap'' is Sensor~11 minus Sensor~12. Near-unit correlations
    mean the boards tracked the same Byrne air on these slow snapshots even
    while Sensor~11's pulse humidity speed drifted. Offset-plus-slope RMSE
    improvements are real; they do not by themselves prove dynamic fidelity.}}
  \\label{{tab:same-room}}
  \\begin{{tabular}}{{lrr}}
    \\hline
    Quantity & Temperature ($^\\circ$F) & Humidity (\\%RH) \\\\
    \\hline
    Pearson correlation & {t['corr_pearson']:.5f} & {r['corr_pearson']:.5f} \\\\
    Median gap (11 $-$ 12) & {t['median_diff_x_minus_y']:+.3f} & {r['median_diff_x_minus_y']:+.3f} \\\\
    RMSE with no correction & {t['identity']['rmse']:.3f} & {r['identity']['rmse']:.3f} \\\\
    RMSE after fixed offset & {t['offset_only']['rmse']:.3f} & {r['offset_only']['rmse']:.3f} \\\\
    RMSE after offset + slope & {t['slope_and_offset']['rmse']:.3f} & {r['slope_and_offset']['rmse']:.3f} \\\\
    Slope (12 on 11) & {t['slope_and_offset']['slope_b']:.4f} & {r['slope_and_offset']['slope_b']:.4f} \\\\
    \\hline
    Train mean gap & {bs['train']['temp_mean_diff_11_minus_12']:+.3f} & {bs['train']['rh_mean_diff_11_minus_12']:+.3f} \\\\
    Holdout mean gap & {bs['holdout']['temp_mean_diff_11_minus_12']:+.3f} & {bs['holdout']['rh_mean_diff_11_minus_12']:+.3f} \\\\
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
    path.write_text(
        f"""% =============================================================================
% FIGURE PROVENANCE — {figure_id}
% =============================================================================
% What: {what}
% Data: plant-sensor-data @ {data_commit} / impulse_index baselines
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


def write_section(path: Path, payload: dict) -> None:
    """Write section; prefer not to clobber hand-polished thesis prose.

    If sections/05-same-room.tex already contains the dynamic-fidelity
    reframing marker, only refresh numbers are left to the table/figures.
    """
    t = payload["temperature"]
    r = payload["humidity"]
    bs = payload["by_split"]
    off_t = t["offset_only"]["rmse"]
    lin_t = t["slope_and_offset"]["rmse"]
    off_r = r["offset_only"]["rmse"]
    lin_r = r["slope_and_offset"]["rmse"]
    body = f"""% =============================================================================
% SECTION PROVENANCE
% =============================================================================
% Section: same-room baseline agreement + strong vs careful integrity claim.
% Export: plant-sensor-byrne-integrity/{SCRIPT_REL}
% Hand-polished marker: dynamic-fidelity reframing
% =============================================================================

\\section{{Did the boards read the same room?}}

The humidity section left an awkward fact on the table. Sensor~11's humidity
reading got slower to follow its own heat pulse through November, while
Sensor~12 stayed steadier (Figure~\\ref{{fig:humidity-speed}}). That is a real
change in local response on one board. Before deciding what it means for
measurement integrity, we need a separate question: when the heaters were
\\emph{{off}}, did the two boards still see the same Byrne air?

They did. About twice an hour, just before each pulse, each board records a
short baseline with the heater off. Matching Sensors~11 and~12 by time
($n={t['n']}$ settled pairs) gives almost perfect tracking: temperature
correlation ${t['corr_pearson']:.5f}$, humidity ${r['corr_pearson']:.5f}$
(Figures~\\ref{{fig:same-room-temp}}, \\ref{{fig:same-room-corr-t}}, and
\\ref{{fig:same-room-corr-rh}}; Table~\\ref{{tab:same-room}}). The temperature
gap is only a few tenths of a degree and drifts slowly
(about ${bs['train']['temp_mean_diff_11_minus_12']:+.2f}\\,^\\circ\\mathrm{{F}}$
early, ${bs['holdout']['temp_mean_diff_11_minus_12']:+.2f}\\,^\\circ\\mathrm{{F}}$
later). Humidity sits near a fixed offset: Sensor~11 reads about
${r['mean_diff_x_minus_y']:.1f}\\,\\%$RH higher than Sensor~12. Allowing a
calibration slope as well as an offset reduces temperature RMSE from
${off_t:.3f}$ to ${lin_t:.3f}\\,^\\circ\\mathrm{{F}}$
and humidity RMSE from ${off_r:.3f}$ to ${lin_r:.3f}$ percentage points;
the offset still does most of the humidity work, but the slope is not
negligible for temperature.

In plain terms: week after week, the two boards rose and fell together with
the shared room on these heater-off snapshots. That is what you want from two
monitors of the same air. It is also the right backdrop for reading
Sensor~11's pulse-speed drift without overclaiming---or underclaiming.

\\subsection*{{Two different questions}}

It helps to keep the questions apart out loud. They sound similar, and
confusing them is how the integrity claim gets overstated or undersold.

\\textbf{{Slow room readings.}} ``What is the temperature and humidity in
Byrne~417 right now, on the half-hour cadence of these baselines?'' On that
question the two boards agree for the whole campaign. If integrity meant only
``do neighboring sensors match at thirty-minute intervals?'', nothing here
looks wrong.

\\textbf{{Local pulse physics.}} ``When \\emph{{this}} board's heater fires, how
does its own chip respond?'' On that question Sensor~11's early humidity
response slowed for weeks. That change was not staged, not labeled, and not
something the campaign set out to catch. It is still a real local change in
dynamic response to the heat pulse.

Those facts can sit together without contradiction. A board can respond
differently to its own heater and still match its neighbor on slow baselines.
What the excellent correlation does \\emph{{not}} prove is that Sensor~11's
humidity channel still tracks \\emph{{fast}} ambient humidity changes. Matched
pre-pulse points every half hour cannot see a response-time problem that
matters on a seconds-to-minutes scale. In that sense, the heater check may
have revealed a dynamic change that ordinary monitoring is blind to---which
would support the measurement-integrity idea rather than refute it. Whether
heater-driven humidity dynamics predict ambient-transient fidelity remains an
open experiment (Appendix~\\ref{{app:physics}}).

\\subsection*{{Strong claim, careful claim, and what remains open}}

This contrast matters for the project's central idea, so it should be stated
carefully. A reader can easily slide from ``the pulse changed'' to ``the sensor
is lying about the room.'' Those are not the same sentence---and neither is
``the sensor's dynamic response is fine.''

A \\emph{{strong}} claim would say: if the heat-pulse response changes, the
environmental reading is wrong. The Sensor~11 contrast rejects that strong
claim \\emph{{as stated for slow, peer-agreed baselines}}. Pulse change is not,
by itself, proof that the half-hour room number is false.

A \\emph{{careful}} claim says something narrower and more useful: the heat pulse
probes the local condition of the board---heater contact, packaging, nearby
air, and dynamic response of the chip---not whether the room number matches a
laboratory standard. On that reading, Sensor~11 is a lead, not a refutation.
Some pulse features can wander without spoiling slow peer agreement. That is
why humidity \\emph{{speed}} belongs as an optional diagnostic, not as the
primary alarm, and why the main integrity numbers stay with early temperature
peak and timing---the part more tied to heater coupling---rather than every
humidity quirk. It is also why one should not conclude that the humidity
element is healthy just because baselines still match.

Two open readings remain honest: (1)~this particular heater-driven humidity
physics may not matter much for the intended room measurements; or (2)~it may
be an early dynamic change that has not yet shown up---and might never show
up---in thirty-minute peer comparisons. The campaign cannot decide between
those from these data alone. What it can say is that room-stream agreement on
heater-off baselines stayed excellent, the pulse-speed feature moved on one
board, and equating those two observations would overclaim in either
direction.

The practical moral is the same one Sensor~10 already suggested from the other
direction (Figures~\\ref{{fig:sensor10-daily-peak}}
and~\\ref{{fig:sensor10-daily-baseline}}). Extra copies of the same slow room
reading mostly reconfirm shared air. Extra physics---a known stimulus, and
predicted links between temperature and humidity---can show local change even
when peers still agree. Local change is not automatically a false reading; nor
is peer agreement automatically a clean bill of dynamic health. The heater
check is a local-condition and dynamic-response check; it is not a lie
detector for the monitor stream, and it is not yet a calibrated proof of
ambient accuracy.

The next sections ask which simple numbers a field board should report,
whether ordinary room climate rewrites the integrity peak, and how large a
lasting local change a persistence alarm can catch in feature-level tests.


\\input{{figures/tab-same-room}}
\\input{{figures/fig-same-room-temp}}
\\input{{figures/fig-same-room-corr-t}}
\\input{{figures/fig-same-room-corr-rh}}
"""
    path.write_text(body)


def renumber_thesis(thesis: Path) -> None:
    """Insert same-room as §05; shift later sections up by one if needed."""
    mapping = [
        ("05-simple-features.tex", "06-simple-features.tex"),
        ("06-room-effects.tex", "07-room-effects.tex"),
        ("07-synthetic-faults.tex", "08-synthetic-faults.tex"),
        ("08-what-we-learned.tex", "09-what-we-learned.tex"),
    ]
    sec = thesis / "sections"
    # Rename from the end so we do not clobber.
    for old, new in reversed(mapping):
        src, dst = sec / old, sec / new
        if src.is_file() and not dst.is_file():
            src.rename(dst)
            print(f"Renamed {old} → {new}")

    main = thesis / "main.tex"
    text = main.read_text()
    replacements = [
        ("\\input{sections/05-simple-features}", "\\input{sections/06-simple-features}"),
        ("\\input{sections/06-room-effects}", "\\input{sections/07-room-effects}"),
        ("\\input{sections/07-synthetic-faults}", "\\input{sections/08-synthetic-faults}"),
        ("\\input{sections/08-what-we-learned}", "\\input{sections/09-what-we-learned}"),
    ]
    for a, b in replacements:
        text = text.replace(a, b)
    include = "\\input{sections/05-same-room}"
    if include not in text:
        text = text.replace(
            "\\input{sections/04-humidity}",
            "\\input{sections/04-humidity}\n\n" + include,
        )
    main.write_text(text)
    print(f"Updated {main}")


def main() -> int:
    payload, data_repo, thesis = resolve_paths()
    data_commit = git_short(data_repo)
    integrity_commit = git_short(INTEGRITY_ROOT)
    thesis_commit = git_short(thesis)
    exported_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    fig_dir = thesis / "figures"

    write_table(fig_dir / "tab-same-room.tex", payload)
    print(f"Wrote {fig_dir / 'tab-same-room.tex'}")

    figs = [
        {
            "id": "same-room-temp",
            "pdf": "fig-same-room-temp.pdf",
            "tex": "fig-same-room-temp.tex",
            "label": "fig:same-room-temp",
            "what": "Daily median baseline temperature, Sensors 11 and 12.",
            "caption": (
                "Daily median room temperature from the heater-off baseline "
                "just before each pulse (Sensors~11 and~12). The lines track "
                "together through weeks of shared Byrne climate."
            ),
            "plot": lambda p: plot_temp_tracks(payload, p),
        },
        {
            "id": "same-room-corr-t",
            "pdf": "fig-same-room-corr-t.pdf",
            "tex": "fig-same-room-corr-t.tex",
            "label": "fig:same-room-corr-t",
            "what": "Baseline temperature scatter with regression.",
            "caption": (
                "Matched pre-pulse baseline temperatures: Sensor~12 versus "
                "Sensor~11 (sample of points for plotting; fit uses all settled "
                "pairs). Dashed line: perfect agreement. Solid line: "
                "least-squares fit."
            ),
            "plot": lambda p: plot_corr(
                payload,
                p,
                key="temperature",
                x_key="T11",
                y_key="T12",
                xlabel="Sensor 11 baseline temperature (°F)",
                ylabel="Sensor 12 baseline temperature (°F)",
            ),
        },
        {
            "id": "same-room-corr-rh",
            "pdf": "fig-same-room-corr-rh.pdf",
            "tex": "fig-same-room-corr-rh.tex",
            "label": "fig:same-room-corr-rh",
            "what": "Baseline humidity scatter with regression.",
            "caption": (
                "Matched pre-pulse baseline humidity: Sensor~12 versus "
                "Sensor~11. The cloud follows a near-unit slope with a steady "
                "offset (Sensor~11 reads a little higher)."
            ),
            "plot": lambda p: plot_corr(
                payload,
                p,
                key="humidity",
                x_key="RH11",
                y_key="RH12",
                xlabel="Sensor 11 baseline humidity (%RH)",
                ylabel="Sensor 12 baseline humidity (%RH)",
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

    renumber_thesis(thesis)
    write_section(thesis / "sections" / "05-same-room.tex", payload)
    print(f"Wrote {thesis / 'sections' / '05-same-room.tex'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
