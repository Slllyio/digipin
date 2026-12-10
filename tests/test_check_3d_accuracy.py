"""Pure helpers of scripts/check_3d_accuracy.py (no network)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import check_3d_accuracy as acc  # noqa: E402


def test_hash01_matches_buildings_deck_js():
    # Values from js/buildings-deck.js _hash01 run under node.
    assert acc.hash01("75.857000,22.718000") == 0.72327
    assert acc.hash01("") == 0.36261
    assert acc.hash01("abc") == 0.20331


def test_stats_basic():
    s = acc.stats([1.0, -1.0, 2.0, -2.0, 0.0])
    assert s["n"] == 5 and s["bias"] == 0.0 and s["median"] == 0.0
    assert s["mae"] == 1.2 and s["rmse"] == 1.41
    assert acc.stats([]) == {"n": 0}


def test_app_height_prefers_overture_tags():
    assert acc.app_height({"height": 2}, "indore_pilot", 22.7, 75.8, "k") == (3.0, "overture")
    assert acc.app_height({"height": None, "floors": 4.6}, "indore_pilot", 22.7, 75.8, "k") == (4 * 3.6, "overture")


def test_tall_summary_bands():
    rows = [{"ref_m": 120, "baked_err_pct": -10, "app_err_pct": 5},
            {"ref_m": 60, "baked_err_pct": -50, "app_err_pct": None},
            {"ref_m": 40, "baked_err_pct": 0, "app_err_pct": 0}]
    t = acc.tall_summary(rows)
    assert t[">= 50 m"]["n"] == 2 and t[">= 50 m"]["baked_within_20pct"] == 50.0
    assert t[">= 100 m"]["app_within_20pct"] == 100.0
    assert t["30-50 m"]["n"] == 1
