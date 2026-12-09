"""Command line: ``python -m sandbox run --seed 42 --out out``."""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

from sandbox import backtest
from sandbox.generate import DEFAULT_ACCOUNTS, DEFAULT_SEED, generate
from sandbox.report import LABELS, write_all, write_renewals


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m sandbox", description="Renewal forecast sandbox (synthetic data)."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--seed", type=int, default=DEFAULT_SEED)
    common.add_argument("--accounts", type=int, default=DEFAULT_ACCOUNTS)
    common.add_argument("--out", type=Path, default=Path("out"))

    sub.add_parser("generate", parents=[common], help="write the synthetic book as CSV")
    run_p = sub.add_parser(
        "run", parents=[common], help="generate, backtest, and write report and charts"
    )
    run_p.add_argument("--warmup", type=int, default=backtest.DEFAULT_WARMUP)
    run_p.add_argument("--draws", type=int, default=2000, help="scenario simulations")
    run_p.add_argument("--no-charts", action="store_true")
    run_p.add_argument(
        "--docs",
        type=Path,
        default=None,
        help="also copy the page and charts here (the committed demo lives in docs/)",
    )
    run_p.add_argument(
        "--sweep-seeds",
        type=int,
        default=30,
        help="also backtest seeds 1..N to check the result is not one lucky seed (0 to skip)",
    )

    args = parser.parse_args(argv)
    rows = generate(seed=args.seed, n_accounts=args.accounts)

    if args.command == "generate":
        args.out.mkdir(parents=True, exist_ok=True)
        path = args.out / "renewals.csv"
        write_renewals(path, rows)
        print(f"wrote {len(rows)} renewals to {path.as_posix()}")
        return 0

    results = backtest.run(rows, warmup=args.warmup, draws=args.draws, seed=args.seed)
    summary = backtest.summarise(results)
    sweep = (
        backtest.sweep(range(1, args.sweep_seeds + 1), args.accounts, args.warmup)
        if args.sweep_seeds > 0
        else None
    )
    for path in write_all(
        args.out, args.seed, rows, results, summary, charts=not args.no_charts, sweep=sweep
    ):
        print(f"wrote {path.as_posix()}")
    if args.docs is not None:
        args.docs.mkdir(parents=True, exist_ok=True)
        for name in ("grr_forecast_vs_actual.png", "nrr_forecast_vs_actual.png"):
            if (args.out / name).exists():
                shutil.copyfile(args.out / name, args.docs / name)
        shutil.copyfile(args.out / "site" / "index.html", args.docs / "index.html")
        print(f"copied page and charts to {args.docs.as_posix()}")
    print()
    print("Walk-forward error, all segments (percentage points):")
    for s in backtest.overall(summary):
        print(
            f"  {LABELS[s.method]:<20} GRR MAE {s.grr_mae_pp:5.2f}  bias {s.grr_bias_pp:+5.2f}"
            f"   NRR MAE {s.nrr_mae_pp:5.2f}  bias {s.nrr_bias_pp:+5.2f}"
        )
    if sweep is not None:
        print(f"Across {sweep.seeds} seeds:")
        for s in sweep.summary:
            print(
                f"  {LABELS[s.method]:<20} GRR MAE {s.grr_mae_pp:5.2f}"
                f"  bias {s.grr_bias_pp:+5.2f}"
                f"   NRR MAE {s.nrr_mae_pp:5.2f}  bias {s.nrr_bias_pp:+5.2f}"
            )
        print(
            f"  Health-weighted beats naive on NRR MAE in "
            f"{sweep.health_beats_naive_nrr * 100:.0f}% of seeds"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
