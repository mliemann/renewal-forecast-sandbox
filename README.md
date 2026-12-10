# Renewal forecast sandbox

[![CI](https://github.com/mliemann/renewal-forecast-sandbox/actions/workflows/ci.yml/badge.svg)](https://github.com/mliemann/renewal-forecast-sandbox/actions/workflows/ci.yml)

**Live demo:** <https://mliemann.github.io/renewal-forecast-sandbox/> ·
**Repository:** <https://github.com/mliemann/renewal-forecast-sandbox>

Where will retention land this quarter? This project forecasts it three ways,
then scores every forecast against what actually renewed, misses included.

**What you're looking at.** A made-up book of 1,000 software customers (plus new
ones won along the way) renewing over eight quarters. Three methods forecast how
much renewal revenue is kept, using only earlier quarters, and each forecast is
compared with the real result.

**Why it matters.** Retention forecasts set targets, hiring and what leaders
promise. A forecast nobody checks can run too high or too low for quarters before
anyone notices.

**What it solves.** It shows which forecast to trust, how far off it usually is,
and whether it tends to run high or low.

**Key result.** Forecasting from each account's health score missed the money
kept from renewals (GRR) by 0.90 percentage points on average, against 1.33 for
simply repeating recent quarters. On NRR (upsells included) the two were about
level on this book (2.91 against 2.88). Rerun on 30 other made-up books, the
health-based forecast had the smaller NRR miss in 73% of them.

All data is synthetic, generated from a fixed seed. Shows the method, not real
company or customer figures.

![The sandbox front end: forecast vs actual GRR and NRR per quarter](docs/page-screenshot.png)

## The problem

Retention forecasts are noisy. A quarter's number swings on a handful of large
renewals, health scores see some risk but not all of it, and a forecast that is
never compared with the actual quietly drifts into optimism or doom. A Customer
Success leader needs more than a forecast: a **forecast-vs-actual discipline**
that shows which method to trust, how far off it usually is, and in which
direction.

## What it does

1. **Generates a synthetic renewal book** (`sandbox/generate.py`): 1,000 fictional
   accounts ("Account 0001", ...) in SMB, Mid-Market and Enterprise segments, renewing
   over eight calendar quarters (2025-Q1 to 2026-Q4), plus the new accounts won in
   2025 that renew for the first time in 2026. Each renewal has pre-renewal signals (health 0-100, usage
   trend, support load) and an actual outcome: churn, contraction, flat or
   expansion. Outcomes depend on a hidden risk that health only sees through
   noise, plus quarterly market shocks that no signal can see.
2. **Defines the metrics** (`sandbox/metrics.py`), dollar-weighted over the ARR up
   for renewal in the period:
   - **GRR** = (start - churn - contraction) / start, capped at 100%
   - **NRR** = (start - churn - contraction + expansion) / start
3. **Forecasts each quarter three ways** (`sandbox/forecast.py`):
   - **Naive trailing rate**: last four quarters' churn, contraction and
     expansion rates per segment, applied to the upcoming ARR.
   - **Health-weighted bottom-up**: each account gets a probability of churn,
     contraction and expansion from its segment and health band, calibrated on
     past quarters only and smoothed when a cell is thin; expected dollars are
     summed.
   - **Scenario bands**: Monte Carlo on the health-weighted probabilities,
     reported as P10 (commit), P50 (most likely) and P90 (best case).
4. **Backtests walk-forward** (`sandbox/backtest.py`): for every quarter after a
   two-quarter warm-up, forecast with only the past, then score against the
   actual. Reports mean absolute error and bias (forecast minus actual, in
   percentage points) per method and segment, and how often the actual landed
   inside the scenario band.
5. **Checks robustness**: repeats the backtest on 30 other synthetic books, so
   one lucky or unlucky seed cannot tell the story.

## Results (seed 42, synthetic)

What the numbers below say: how much money was kept each quarter, and how far each
forecast missed it. MAE is the average miss; bias is whether it ran high (+) or low (-).

Actual retention of the whole book, per quarter:

| Quarter | Renewals | GRR | NRR |
|---|---:|---:|---:|
| 2025-Q1 | 245 | 94.2% | 109.0% |
| 2025-Q2 | 236 | 95.5% | 107.5% |
| 2025-Q3 | 263 | 92.1% | 101.6% |
| 2025-Q4 | 256 | 95.4% | 107.2% |
| 2026-Q1 | 253 | 93.1% | 111.7% |
| 2026-Q2 | 240 | 92.8% | 110.1% |
| 2026-Q3 | 263 | 94.1% | 106.3% |
| 2026-Q4 | 267 | 94.7% | 108.8% |

Walk-forward forecast error, 2025-Q3 to 2026-Q4 (the first two quarters are
warm-up), all segments, in percentage points:

| Method | GRR MAE | GRR bias | NRR MAE | NRR bias |
|---|---:|---:|---:|---:|
| Naive trailing rate | 1.33 | +0.4 | 2.88 | -0.3 |
| Health-weighted | 0.90 | +0.1 | 2.91 | +0.3 |
| Scenario P50 | 1.05 | +0.5 | 3.04 | +0.5 |

Across 30 other books (seeds 1-30, 180 seed-quarters):

| Method | GRR MAE | GRR bias | NRR MAE | NRR bias |
|---|---:|---:|---:|---:|
| Naive trailing rate | 2.20 | -0.0 | 3.68 | -0.3 |
| Health-weighted | 2.04 | +0.1 | 3.23 | -0.1 |

Health-weighted has the lower NRR error in 73% of seeds.

**Read this honestly.** Neither method is biased: over many books both land
within a few tenths of a point on average. Health-weighted is the better
forecaster, but by a modest margin. On this book it is clearly closer on GRR and
about level on NRR. NRR is harder because a handful of large Enterprise
expansions move it, and no health score predicts how big an expansion will be.
It loses to the naive baseline in about a quarter of books. That is the point of
the backtest: one quarter, or one book, is an anecdote. The scenario band held
actual NRR in 4 of 6 quarters, short of its 80% label, because it models outcome
luck and not the quarter-level shocks a health score cannot see. A band that
looks more precise than it is, is exactly what a forecast review should surface.

![GRR forecast vs actual](docs/grr_forecast_vs_actual.png)

![NRR forecast vs actual](docs/nrr_forecast_vs_actual.png)

## The front end

`python -m sandbox run` also writes `out/site/index.html`: one self-contained
page (inline CSS, vanilla JavaScript, inline SVG charts, the run's data as
JSON). No server, no network, no build step; open it by double-clicking on
Windows, macOS or Linux. A seed-42 copy is committed as `docs/index.html`, ready
for GitHub Pages from `/docs`.

- Pick the forecast method, a method to compare with, and the segment.
- Stress the forecast: scale churn and contraction up, or haircut expansion, and
  watch the charts and the error table move.
- Hover a chart, or focus it and use the arrow keys, to read each quarter.
  Every chart has a "Show the numbers" table.
- Light and dark follow the system, with a toggle. Styling comes from
  `sandbox/site/theme.css`, the portfolio's shared design tokens.

Rebuild the committed demo with
`python -m sandbox run --seed 42 --out out --docs docs`.

## What it shows about the method

In short: anyone can rebuild every number, and no forecast gets to see the answer.

- **Reproducible.** One seed builds the whole book. No data file is committed;
  regenerate it and get the same bytes every time (LF line endings and fixed
  number formatting, so output does not depend on the OS).
- **No lookahead, enforced in code.** A forecast receives the upcoming cohort as
  a type that has no outcome fields, and history strictly before the quarter. A
  test rewrites every future outcome and checks that the forecast does not move.
- **Backtested, not asserted.** Every method is scored the same way, error and
  bias side by side, per segment.
- **Not one cherry-picked seed.** The robustness sweep runs by default.
- **Governed.** Synthetic data only, a privacy scan on every commit and before
  every push, and tests for the scanner itself.
- **Portable.** Standard library plus matplotlib, `pathlib` paths, UTF-8 files
  with LF line endings, and a non-interactive chart backend: the same commands
  on Windows, macOS and Linux.

## How to run

Python 3.10 or newer.

Windows (PowerShell):

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
python -m sandbox run --seed 42 --out out
```

macOS / Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
python -m sandbox run --seed 42 --out out
```

`out/` then holds `report.md`, `renewals.csv`, `backtest.csv`,
`error_summary.csv`, the two charts and the front end (`site/index.html`). Other commands and options:

```
python -m sandbox generate --seed 7 --accounts 1000 --out out   # just the book
python -m sandbox run --seed 7 --draws 5000 --sweep-seeds 100    # bigger run
python -m sandbox run --help
```

## Tests

```
pytest
ruff check .
```

The suite covers generator determinism (same seed, same book; same bytes on
disk), metric math on a hand-made four-account book, forecast bounds (GRR never
above 100%, NRR at least GRR), the no-lookahead guarantees, the CLI end to end,
the generated page (self-contained, every quarter present, no outside URLs), and
the privacy scanner (each kind of personal value planted at run time, caught and
masked).

CI (`.github/workflows/ci.yml`) runs the same check on three operating systems
for every pull request and every push to `main`: Linux and Windows on
GitHub-hosted runners, and macOS on a self-hosted runner, each with Python
3.10 and 3.13. On the self-hosted runner Python comes from uv
(astral-sh/setup-uv, `uv python install`), because setup-python needs root
there; on GitHub-hosted runners it comes from setup-python. Each job runs ruff,
pytest, rebuilds the seed-42 demo and checks it matches `docs/index.html`, and
runs the privacy scan in pattern-only mode (the personal terms list stays on the
owner's machine). The self-hosted job never runs for pull requests from forks.

Where jobs run is set by the repository variable `CI_RUNNERS`
(Settings > Secrets and variables > Actions > Variables):

| `CI_RUNNERS` | macOS job | Linux and Windows jobs |
|---|---|---|
| unset (private repos) | self-hosted, `[self-hosted, macOS, ARM64, ci-macos]` | GitHub-hosted for now; self-hosted `ci-linux` / `ci-windows` once the workflow moves to them |
| `hosted` (public repos) | GitHub-hosted `macos-latest` | GitHub-hosted |

## Privacy guard

A check that stops personal details from ever being committed.

`tools/privacy_scan.py` (standard library only) scans staged files, tracked files
or the full git history for email addresses, IP addresses, home-folder paths,
key and token shapes, and every term in a personal terms list kept outside the
repo (`PRIVACY_TERMS_FILE`). It masks what it finds and never prints a term.
`python tools/install_git_hooks.py` installs it as a pre-commit hook.

## Data note

Every account, amount and outcome is synthetic, generated from a fixed seed by
`sandbox/generate.py`. Names are placeholders, segments are generic, and dollar
amounts are random draws, not modelled on any real company or book of business.

The generator is tuned to look like a plausible B2B book. These are synthetic
assumptions, checked by tests, not benchmarks:

| Segment | Share of accounts | Starting ARR | GRR (pooled) | NRR (pooled) |
|---|---:|---|---|---|
| SMB | 55% | 5k-30k | ~82-88% | ~90-100% |
| Mid-Market | 30% | 30k-150k | ~88-93% | ~98-108% |
| Enterprise | 15% | 150k-1M | ~92-97% | ~105-115% |
| Blended | | | ~88-94% | ~100-110% |

- Churn removes the whole ARR. Contraction removes 10-35% of it. Expansion adds
  15-45% (20-50% for Enterprise).
- Each quarter's renewal cohort is about the same size (roughly 240-270 renewals).
  No five accounts make up more than about a quarter of a cohort's ARR.
- Health predicts outcomes but imperfectly. Across the book, churn runs at about
  27% in the "at risk" band (health under 40) and about 2-3% in the "strong" band
  (80 and up).
- Each quarter gets a small drift that health can see and a small market shock it
  cannot. Quarter-to-quarter GRR moves by a few points, not tens.

## About

Part of a portfolio series on governed AI and data systems for Customer Success:
[marlonliemann.com](https://marlonliemann.com).

MIT licensed.
