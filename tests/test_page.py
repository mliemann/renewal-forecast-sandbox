import json
import re

import pytest

from sandbox import backtest
from sandbox.generate import generate
from sandbox.page import page_data, render

ALLOWED_HOSTS = {"marlonliemann.com"}


@pytest.fixture(scope="module")
def built():
    rows = generate(seed=42, n_accounts=200)
    results = backtest.run(rows, warmup=2, draws=100, seed=42)
    sweep = backtest.sweep([1, 2], n_accounts=120)
    data = page_data(42, rows, results, sweep)
    return data, render(data)


def embedded(html):
    m = re.search(r'<script type="application/json" id="data">(.*?)</script>', html, re.S)
    assert m, "data block missing"
    return json.loads(m.group(1))


def test_page_is_self_contained(built):
    _, html = built
    assert "/*__" not in html  # every placeholder filled
    assert "<link" not in html and " src=" not in html  # no external css, js or images
    hosts = {h.lower() for h in re.findall(r"https?://([^/\"'\s)<>]+)", html)}
    hosts.discard("www.w3.org")  # SVG namespace identifier, not a request
    assert hosts <= ALLOWED_HOSTS, hosts


def test_page_has_every_quarter_method_and_segment(built):
    data, html = built
    payload = embedded(html)
    assert payload == json.loads(json.dumps(data))
    assert payload["quarters"] == [3, 4, 5, 6, 7, 8]
    for method in ("naive", "health_weighted", "scenario_p50"):
        for seg in payload["segments"]:
            points = payload["forecasts"][method][seg]
            assert [p["quarter"] for p in points] == payload["quarters"]
            assert all(p["grr"] <= 1.0 and p["start"] > 0 for p in points)
    for seg in payload["segments"]:
        assert [p["quarter"] for p in payload["actual"][seg]] == payload["quarters"]
    assert payload["sweep"]["seeds"] == 2


def test_page_uses_portfolio_theme_and_is_accessible(built):
    _, html = built
    for token in (
        "--background: #F6F1E7",
        "--background: #0E1726",
        "--accent: #7A5C14",
        "prefers-color-scheme: dark",
        "prefers-reduced-motion",
    ):
        assert token in html
    assert '<html lang="en">' in html
    for label_for in ("method", "compare", "segment", "stress", "haircut"):
        assert f'<label for="{label_for}">' in html
    assert 'class="skip" href="#main"' in html
    assert 'href="https://marlonliemann.com"' in html


def test_page_render_is_deterministic(built):
    data, html = built
    assert render(data) == html
    assert "\r\n" not in html


def test_page_explains_itself_in_plain_language(built):
    _, html = built
    for heading in ("What you're looking at", "Why it matters", "What it solves"):
        assert f"<h2>{heading}</h2>" in html
    assert "What the numbers mean" in html
    assert "<dl>" in html and "<dt>GRR" in html and "<dt>NRR" in html
    assert "not real company or customer figures" in html
