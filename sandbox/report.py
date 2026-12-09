"""Write the run's outputs: CSVs, a markdown report and PNG charts."""

from __future__ import annotations

import csv
from collections.abc import Sequence
from dataclasses import asdict, fields
from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # non-interactive: same output on every OS, no display needed
import matplotlib.pyplot as plt  # noqa: E402

from sandbox.backtest import BacktestRow, ErrorSummary, SweepResult  # noqa: E402
from sandbox.generate import FIELDS, Renewal, quarter_label, to_dict  # noqa: E402
from sandbox.metrics import ALL, by_quarter  # noqa: E402
from sandbox.page import write_page  # noqa: E402

# Palette: the portfolio theme's light tokens (sandbox/site/theme.css).
SURFACE = "#FBF8F1"  # surface
INK = "#141A26"  # text
INK_2 = "#4A4F5C"  # text-secondary
MUTED = "#4A4F5C"
GRID = "#E4DCC8"  # separator, faded
AXIS = "#8A7440"  # separator
SERIES = {"naive": "#1F6F5C", "health_weighted": "#7A5C14"}  # accent-2, accent
LINESTYLE = {"naive": (0, (6, 4)), "health_weighted": "-"}
LABELS = {
    "naive": "Naive trailing rate",
    "health_weighted": "Health-weighted",
    "scenario_p50": "Scenario P50",
}


def _pct(x: float | None) -> str:
    return "n/a" if x is None else f"{x * 100:.1f}%"


def _pp(x: float) -> str:
    return f"{x:+.1f}" if x else "0.0"


def _fmt(v: object) -> object:
    return f"{v:.6f}" if isinstance(v, float) else ("" if v is None else v)


def write_csv(path: Path, header: Sequence[str], rows: Sequence[dict]) -> None:
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(header), lineterminator="\n")
        w.writeheader()
        for r in rows:
            w.writerow({k: _fmt(r[k]) for k in header})


def write_renewals(path: Path, rows: Sequence[Renewal]) -> None:
    write_csv(path, FIELDS, [to_dict(r) for r in rows])


def _style(ax: plt.Axes) -> None:
    ax.set_facecolor(SURFACE)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(AXIS)
    ax.tick_params(colors=MUTED, labelsize=9)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)


def chart(results: Sequence[BacktestRow], metric: str, path: Path, title: str) -> None:
    """Forecast vs actual for one metric (grr or nrr), all segments combined."""
    rows = [r for r in results if r.segment == ALL]
    quarters = sorted({r.quarter for r in rows})
    actual = {r.quarter: getattr(r, f"actual_{metric}") * 100 for r in rows}

    fig, ax = plt.subplots(figsize=(8, 4.2), dpi=150)
    fig.patch.set_facecolor(SURFACE)
    _style(ax)

    band = {r.quarter: r for r in rows if r.method == "scenario_p50"}
    if band:
        lo = [getattr(band[q], f"{metric}_low") * 100 for q in quarters]
        hi = [getattr(band[q], f"{metric}_high") * 100 for q in quarters]
        ax.fill_between(
            quarters,
            lo,
            hi,
            color=SERIES["health_weighted"],
            alpha=0.13,
            linewidth=0,
            label="Scenario band (P10 commit to P90 best case)",
        )

    for method, color in SERIES.items():
        ys = [
            getattr(r, f"forecast_{metric}") * 100
            for q in quarters
            for r in rows
            if r.method == method and r.quarter == q
        ]
        ax.plot(
            quarters,
            ys,
            color=color,
            linewidth=2,
            linestyle=LINESTYLE[method],
            marker="o",
            markersize=5,
            label=LABELS[method],
        )
        ax.annotate(
            LABELS[method],
            (quarters[-1], ys[-1]),
            xytext=(8, 0),
            textcoords="offset points",
            va="center",
            fontsize=8,
            color=INK_2,
        )

    ys = [actual[q] for q in quarters]
    ax.plot(quarters, ys, color=INK, linewidth=2, marker="s", markersize=6, label="Actual")
    ax.annotate(
        "Actual",
        (quarters[-1], ys[-1]),
        xytext=(8, 0),
        textcoords="offset points",
        va="center",
        fontsize=8,
        color=INK,
    )

    ax.set_xticks(quarters, [quarter_label(q) for q in quarters])
    ax.set_xlim(quarters[0] - 0.3, quarters[-1] + 1.1)
    ax.set_ylabel(f"{metric.upper()} (%)", color=INK_2, fontsize=9)
    ax.set_title(title, loc="left", color=INK, fontsize=11)
    ax.legend(loc="lower left", fontsize=8, frameon=False, labelcolor=INK_2)
    fig.tight_layout()
    fig.savefig(path, facecolor=SURFACE, metadata={"Software": None})
    plt.close(fig)


def markdown(
    seed: int,
    rows: Sequence[Renewal],
    results: Sequence[BacktestRow],
    summary: Sequence[ErrorSummary],
    sweep: SweepResult | None = None,
) -> str:
    accounts = len({r.account_id for r in rows})
    lines = [
        "# Renewal forecast backtest",
        "",
        f"Synthetic book, seed {seed}: {accounts} fictional accounts, {len(rows)} renewals "
        f"over {len({r.quarter for r in rows})} quarters. All numbers are invented.",
        "",
        "## Actual retention by quarter",
        "",
        "| Quarter | Renewals | GRR | NRR |",
        "|---|---:|---:|---:|",
    ]
    counts: dict[int, int] = {}
    for r in rows:
        counts[r.quarter] = counts.get(r.quarter, 0) + 1
    for q, t in by_quarter(rows).items():
        lines.append(f"| {quarter_label(q)} | {counts[q]} | {_pct(t.grr)} | {_pct(t.nrr)} |")

    lines += [
        "",
        "## Forecast error (walk-forward, percentage points)",
        "",
        "Bias = forecast minus actual; positive means too optimistic. "
        "Band coverage = share of quarters where actual NRR fell inside P10..P90.",
        "",
        "| Method | Segment | Quarters | GRR MAE | GRR bias | NRR MAE | NRR bias | Band coverage |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for s in summary:
        cov = "" if s.nrr_band_coverage is None else f"{s.nrr_band_coverage * 100:.0f}%"
        lines.append(
            f"| {LABELS[s.method]} | {s.segment} | {s.quarters} | {s.grr_mae_pp:.2f} | "
            f"{_pp(s.grr_bias_pp)} | {s.nrr_mae_pp:.2f} | {_pp(s.nrr_bias_pp)} | {cov} |"
        )

    if sweep is not None:
        lines += [
            "",
            f"## Robustness: the same backtest on {sweep.seeds} other synthetic books",
            "",
            f"Seeds 1..{sweep.seeds}, all segments, errors pooled over every seed-quarter. "
            "One seed can be lucky or unlucky; this checks the method, not the draw.",
            "",
            "| Method | Seed-quarters | GRR MAE | GRR bias | NRR MAE | NRR bias |",
            "|---|---:|---:|---:|---:|---:|",
        ]
        for s in sweep.summary:
            lines.append(
                f"| {LABELS[s.method]} | {s.quarters} | {s.grr_mae_pp:.2f} | "
                f"{_pp(s.grr_bias_pp)} | {s.nrr_mae_pp:.2f} | {_pp(s.nrr_bias_pp)} |"
            )
        lines += [
            "",
            f"Health-weighted has the lower NRR error in "
            f"{sweep.health_beats_naive_nrr * 100:.0f}% of seeds.",
        ]

    lines += [
        "",
        "## Forecast vs actual, all segments",
        "",
        "| Quarter | Method | GRR forecast | GRR actual | NRR forecast | NRR actual |",
        "|---|---|---:|---:|---:|---:|",
    ]
    for r in results:
        if r.segment == ALL:
            lines.append(
                f"| {quarter_label(r.quarter)} | {LABELS[r.method]} | {_pct(r.forecast_grr)} | "
                f"{_pct(r.actual_grr)} | {_pct(r.forecast_nrr)} | {_pct(r.actual_nrr)} |"
            )
    lines += [
        "",
        "![GRR](grr_forecast_vs_actual.png)",
        "",
        "![NRR](nrr_forecast_vs_actual.png)",
        "",
    ]
    return "\n".join(lines)


def write_all(
    out_dir: Path,
    seed: int,
    rows: Sequence[Renewal],
    results: Sequence[BacktestRow],
    summary: Sequence[ErrorSummary],
    charts: bool = True,
    sweep: SweepResult | None = None,
) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    p = out_dir / "renewals.csv"
    write_renewals(p, rows)
    written.append(p)

    p = out_dir / "backtest.csv"
    write_csv(p, [f.name for f in fields(BacktestRow)], [asdict(r) for r in results])
    written.append(p)

    p = out_dir / "error_summary.csv"
    write_csv(p, [f.name for f in fields(ErrorSummary)], [asdict(s) for s in summary])
    written.append(p)

    p = out_dir / "report.md"
    p.write_text(markdown(seed, rows, results, summary, sweep), encoding="utf-8", newline="\n")
    written.append(p)

    if charts:
        for metric, title in (
            ("grr", "Gross revenue retention: forecast vs actual"),
            ("nrr", "Net revenue retention: forecast vs actual"),
        ):
            p = out_dir / f"{metric}_forecast_vs_actual.png"
            chart(results, metric, p, f"{title} (synthetic, seed {seed})")
            written.append(p)

    written.append(write_page(out_dir / "site" / "index.html", seed, rows, results, sweep))
    return written
