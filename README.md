# Renewal forecast sandbox

[![CI](https://github.com/public-builds-lab/renewal-forecast-sandbox/actions/workflows/ci.yml/badge.svg)](https://github.com/public-builds-lab/renewal-forecast-sandbox/actions/workflows/ci.yml)

Forecast gross and net revenue retention (GRR, NRR) from upcoming renewals, then
hold every forecast to account against what actually happened. Runs end to end on
a synthetic book of accounts, so anyone can reproduce every number here.

![The sandbox front end: forecast vs actual GRR and NRR per quarter](docs/page-screenshot.png)

## The problem

Retention forecasts are noisy. A quarter's number swings on a handful of large
renewals, health scores see some risk but not all of it, and a forecast that is
never compared with the actual quietly drifts into optimism or doom. A Customer
Success leader needs more than a forecast: a **forecast-vs-actual discipline**
that shows which method to trust, how far off it usually is, and in which
direction.

## What it does

1. **Generates a synthetic renewal book** (`sandbox/generate.py`): 500 fictional
   accounts ("Account 0001", ...) in SMB, Mid-Market and Enterprise segments over
   eight quarters. Each renewal has pre-renewal signals (health 0-100, usage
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

Walk-forward, quarters 3-8, all segments, percentage points:

| Method | GRR MAE | GRR bias | NRR MAE | NRR bias |
|---|---:|---:|---:|---:|
| Naive trailing rate | 4.78 | -3.4 | 6.66 | -5.5 |
| Health-weighted | 4.78 | -4.6 | 7.57 | -7.6 |
| Scenario P50 | 4.44 | -4.1 | 7.22 | -7.2 |

Across 30 other books (seeds 1-30, 180 seed-quarters):

| Method | GRR MAE | GRR bias | NRR MAE | NRR bias |
|---|---:|---:|---:|---:|
| Naive trailing rate | 5.01 | -0.9 | 6.92 | -1.0 |
| Health-weighted | 3.88 | -0.5 | 4.97 | -0.5 |

Health-weighted has the lower NRR error in 93% of seeds.

**Read this honestly.** On the default seed the health-weighted method does *not*
beat the naive baseline: quarter 3 took a market shock that health could not see,
the model calibrated on it, and both methods spent the next quarters too
pessimistic. Over many books the health-weighted method is clearly better and
close to unbiased. That is the point of the backtest: one quarter, or one book,
is an anecdote. The scenario band also covers the actual NRR in only 2 of 6
quarters, far less often than its 80% label promises, because it models outcome
luck, not shocks. A band that looks precise and is not is exactly what a forecast
review should surface.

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
| unset (private repos) | self-hosted mini, `[self-hosted, macOS, ARM64, mini-macos]` | GitHub-hosted for now; self-hosted `4070-linux` / `4070-windows` once those runners are live |
| `hosted` (public repos) | GitHub-hosted `macos-latest` | GitHub-hosted |

## Privacy guard

`tools/privacy_scan.py` (standard library only) scans staged files, tracked files
or the full git history for email addresses, IP addresses, home-folder paths,
key and token shapes, and every term in a personal terms list kept outside the
repo (`PRIVACY_TERMS_FILE`). It masks what it finds and never prints a term.
`python tools/install_git_hooks.py` installs it as a pre-commit hook.

## Data note

Every account, amount and outcome is synthetic, generated from a fixed seed by
`sandbox/generate.py`. Names are placeholders, segments are generic, and dollar
amounts are random draws, not modelled on any real company or book of business.

## About

Part of a portfolio series on governed AI and data systems for Customer Success:
[marlonliemann.com](https://marlonliemann.com).

MIT licensed.
