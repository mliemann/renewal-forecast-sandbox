"""Build the self-contained front end: one HTML file, no server, no network.

The page inlines ``site/theme.css`` (the portfolio design tokens), ``site/app.js``
and the run's data as JSON, so it opens by double-click on any OS and can be
served as-is from GitHub Pages.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import asdict
from pathlib import Path

from sandbox.backtest import BacktestRow, SweepResult
from sandbox.generate import SEGMENTS, Renewal, quarter_label
from sandbox.metrics import ALL, by_quarter_segment

SITE_DIR = Path(__file__).resolve().parent / "site"
METHOD_ORDER = ("naive", "health_weighted", "scenario_p50")
LABELS = {
    "naive": "Recent quarters (naive)",
    "health_weighted": "Health-weighted",
    "scenario_p50": "Health simulation (P50)",
}


def _r(x: float | None) -> float | None:
    return None if x is None else round(x, 6)


def page_data(
    seed: int,
    rows: Sequence[Renewal],
    results: Sequence[BacktestRow],
    sweep: SweepResult | None,
) -> dict:
    quarters = sorted({r.quarter for r in results})
    segments = [ALL, *[s for s in SEGMENTS if any(r.segment == s for r in results)]]
    methods = [m for m in METHOD_ORDER if any(r.method == m for r in results)]
    actuals = by_quarter_segment(rows)
    index = {(r.method, r.segment, r.quarter): r for r in results}

    forecasts = {
        m: {
            seg: [
                {
                    "quarter": q,
                    "grr": _r(index[(m, seg, q)].forecast_grr),
                    "nrr": _r(index[(m, seg, q)].forecast_nrr),
                    "grr_low": _r(index[(m, seg, q)].grr_low),
                    "grr_high": _r(index[(m, seg, q)].grr_high),
                    "nrr_low": _r(index[(m, seg, q)].nrr_low),
                    "nrr_high": _r(index[(m, seg, q)].nrr_high),
                    "start": _r(index[(m, seg, q)].start),
                    "churn": _r(index[(m, seg, q)].churn),
                    "contraction": _r(index[(m, seg, q)].contraction),
                    "expansion": _r(index[(m, seg, q)].expansion),
                }
                for q in quarters
            ]
            for seg in segments
        }
        for m in methods
    }
    actual = {
        seg: [
            {"quarter": q, "grr": _r(actuals[(q, seg)].grr), "nrr": _r(actuals[(q, seg)].nrr)}
            for q in quarters
        ]
        for seg in segments
    }
    sweep_data = None
    if sweep is not None:
        sweep_data = {
            "seeds": sweep.seeds,
            "health_beats_naive_nrr": _r(sweep.health_beats_naive_nrr),
            "summary": [
                {k: (_r(v) if isinstance(v, float) else v) for k, v in asdict(s).items()}
                for s in sweep.summary
            ],
        }
    return {
        "seed": seed,
        "accounts": len({r.account_id for r in rows}),
        "renewals": len(rows),
        "quarters": quarters,
        "quarter_labels": [quarter_label(q) for q in quarters],
        "segments": segments,
        "methods": methods,
        "labels": {m: LABELS[m] for m in methods},
        "forecasts": forecasts,
        "actual": actual,
        "sweep": sweep_data,
    }


def render(data: dict) -> str:
    template = (SITE_DIR / "page.html").read_text(encoding="utf-8")
    theme = (SITE_DIR / "theme.css").read_text(encoding="utf-8")
    app = (SITE_DIR / "app.js").read_text(encoding="utf-8")
    payload = json.dumps(data, sort_keys=True, separators=(",", ":")).replace("</", "<\\/")
    return (
        template.replace("/*__THEME_CSS__*/", theme)
        .replace("/*__APP_JS__*/", app)
        .replace("/*__DATA__*/", payload)
    )


def write_page(
    path: Path,
    seed: int,
    rows: Sequence[Renewal],
    results: Sequence[BacktestRow],
    sweep: SweepResult | None,
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render(page_data(seed, rows, results, sweep)), encoding="utf-8", newline="\n")
    return path
