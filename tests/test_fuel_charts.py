"""Local unit tests: fuel tab SVG chart helpers + month grouping (display-only).

Gitignored local test — not part of the deployed gate.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.fleet.routes import _fuel_bars_svg, _fuel_rate_svg, _fmt_k  # noqa: E402


def _months():
    return [
        {"key": "2026-07", "label": "Jul 2026", "spend": 9343.36, "gallons": 577.0, "rate": 16.193},
        {"key": "2026-08", "label": "Aug 2026", "spend": 18600.25, "gallons": 1145.0, "rate": 16.245},
        {"key": "2026-09", "label": "Sep 2026", "spend": 15650.07, "gallons": 911.0, "rate": 17.179},
    ]


def test_fmt_k():
    assert _fmt_k(0) == "0"
    assert _fmt_k(999) == "999"
    assert _fmt_k(9343.36) == "9.3k"
    assert _fmt_k(1250000) == "1.2M"  # .1f rounds 1.25 → 1.2


def test_bar_svg_basic():
    svg = _fuel_bars_svg(_months(), current_key="2026-09")
    assert svg.startswith("<svg")
    assert svg.endswith("</svg>")
    assert svg.count("<rect") == 3  # one bar per month
    assert "#E6871F" in svg  # current month highlighted orange
    assert "#0f2740" in svg  # normal bars navy
    assert "Sep 2026: AED 15,650.07" in svg  # hover tooltip has real total
    assert "18.6k" in svg  # peak bar value label


def test_bar_svg_empty_and_zero():
    assert _fuel_bars_svg([]) == ""
    zero = [{"key": "2026-09", "label": "Sep 2026", "spend": 0, "gallons": 0, "rate": 0}]
    assert _fuel_bars_svg(zero) == ""  # no data → no chart


def test_rate_svg_basic():
    svg = _fuel_rate_svg(_months(), current_key="2026-09")
    assert svg.startswith("<svg")
    assert "<polyline" in svg
    assert "fuelRateGrad" in svg  # area gradient
    assert svg.count("<circle") == 3
    assert "17.179" in svg  # last point value label
    assert "Sep 2026: AED 17.179/GLN" in svg


def test_rate_svg_single_point():
    single = [{"key": "2026-09", "label": "Sep 2026", "spend": 100, "gallons": 10, "rate": 10.0}]
    svg = _fuel_rate_svg(single)
    assert "<circle" in svg
    assert "<polyline" not in svg  # line needs >=2 points


def test_rate_svg_no_data():
    empty = [{"key": "2026-09", "label": "Sep 2026", "spend": 100, "gallons": 0, "rate": 0}]
    assert _fuel_rate_svg([]) == ""
    assert _fuel_rate_svg(empty) == ""  # rate 0 → no chart
