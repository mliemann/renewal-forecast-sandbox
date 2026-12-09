import csv

from sandbox.__main__ import main
from sandbox.generate import FIELDS


def test_run_writes_report_csv_and_charts(tmp_path, capsys):
    out = tmp_path / "out"
    assert (
        main(
            [
                "run",
                "--seed",
                "5",
                "--accounts",
                "150",
                "--draws",
                "50",
                "--sweep-seeds",
                "2",
                "--out",
                str(out),
            ]
        )
        == 0
    )
    names = sorted(p.name for p in out.iterdir())
    assert names == [
        "backtest.csv",
        "error_summary.csv",
        "grr_forecast_vs_actual.png",
        "nrr_forecast_vs_actual.png",
        "renewals.csv",
        "report.md",
        "site",
    ]
    assert (out / "site" / "index.html").is_file()
    for png in out.glob("*.png"):
        assert png.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    report = (out / "report.md").read_text(encoding="utf-8")
    assert "Forecast error" in report and "Robustness" in report
    assert "Walk-forward error" in capsys.readouterr().out


def test_docs_option_copies_page_and_charts(tmp_path):
    out, docs = tmp_path / "out", tmp_path / "docs"
    args = ["run", "--seed", "6", "--accounts", "120", "--draws", "20", "--sweep-seeds", "0"]
    assert main([*args, "--out", str(out), "--docs", str(docs)]) == 0
    assert sorted(p.name for p in docs.iterdir()) == [
        "grr_forecast_vs_actual.png",
        "index.html",
        "nrr_forecast_vs_actual.png",
    ]
    assert (docs / "index.html").read_bytes() == (out / "site" / "index.html").read_bytes()


def test_generate_is_deterministic_on_disk(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    main(["generate", "--seed", "11", "--accounts", "80", "--out", str(a)])
    main(["generate", "--seed", "11", "--accounts", "80", "--out", str(b)])
    data = (a / "renewals.csv").read_bytes()
    assert data == (b / "renewals.csv").read_bytes()
    assert b"\r\n" not in data  # same bytes on every OS
    with (a / "renewals.csv").open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert tuple(rows[0]) == FIELDS


def test_csv_round_trip(tmp_path):
    from sandbox.generate import from_dict, generate

    main(["generate", "--seed", "4", "--accounts", "60", "--out", str(tmp_path)])
    with (tmp_path / "renewals.csv").open(encoding="utf-8", newline="") as fh:
        parsed = [from_dict(r) for r in csv.DictReader(fh)]
    assert parsed == generate(seed=4, n_accounts=60)
