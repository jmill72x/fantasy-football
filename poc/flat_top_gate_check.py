"""Acceptance check for the flat-top gate (board 9a89dd35).

RESULT 2026-12-17: acceptance FAILED (starter rejected, spread ratio 2.89;
half passed, 1.44), so the gate was recorded, not adopted.

docs/superpowers/specs/2026-12-17-flat-top-gate.md, written before this ran.
On the 2026 prices and current curves, runs fit.flat_top_gate over the rule's
own top ten (by price paid) for both policies and the two boards built to game
the old cost (the same boards as poc/top10_terms_check.py):

- flat: each of the ten set to their mean price paid;
- half: starter's ten compressed by half around their own mean, then moved so
  the bias is 0 (same order as starter).

Acceptance: flat and half rejected, starter and draftable passed.

PRINTS AGGREGATES ONLY (tau, spread ratio, pass/fail). No names or vendor
values: the extract is licensed and gitignored, and this repo is public.

Run from the repo root (needs the 2026 extract under data/extracts/):

    PYTHONPATH=src ./.venv/bin/python poc/flat_top_gate_check.py
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from sffl.calibrate import load_curves                               # noqa: E402
from sffl.fit import (POLICIES, SPREAD_BAND, flat_top_gate,          # noqa: E402
                      load_prices, score_fit)
from sffl.league import load_league                                  # noqa: E402
from sffl.pool import build_pool, score_season_calibrated            # noqa: E402

LEAGUE = "leagues/sffl/2026.yaml"
SOURCE = "sources/draftsharks.yaml"
EXTRACT = "data/extracts/Draft Sharks/2026/rankings-2026-08-23.csv"
CURVES = "calibration/2025.yaml"
PRICES = "data/league/auction-rosters-2026.csv"
TQB = "identity/tqb-2026-starters.yaml"

EXPECT = {"starter": True, "draftable": True, "flat": False, "half": False}


def top10_pairs(report):
    """The rule's ten: score_fit's own cut (by price paid, first ten)."""
    pairs = [(m, a) for _, m, a in report["rows"]]
    return sorted(pairs, key=lambda t: -t[1])[:10]


def main():
    lg = load_league(LEAGUE)
    pool = build_pool(lg, SOURCE, EXTRACT, 2026, None)
    curves = load_curves(CURVES)
    for p in pool:
        p.stats["_season_points"] = score_season_calibrated(lg, p, curves)
    pool.sort(key=lambda p: -p.stats["_season_points"])
    prices = load_prices(PRICES, tqb_starters_path=TQB, season=2026)

    boards = {}
    for policy in POLICIES:
        boards[policy] = top10_pairs(score_fit(lg, pool, prices, policy))
    starter = boards["starter"]
    paid = [a for _, a in starter]
    a_bar = sum(paid) / len(paid)
    boards["flat"] = [(a_bar, a) for a in paid]
    m_bar = sum(m for m, _ in starter) / len(starter)
    half = [(m_bar + 0.5 * (m - m_bar), a) for m, a in starter]
    shift = sum(m - a for m, a in half) / len(half)
    boards["half"] = [(m - shift, a) for m, a in half]

    print("flat-top gate over the rule's top ten by price paid; "
          "spread band %.1f to %.1f" % SPREAD_BAND)
    ok = True
    for name in ("starter", "draftable", "flat", "half"):
        g = flat_top_gate(boards[name], starter)
        want = EXPECT[name]
        hit = g["passed"] == want
        ok = ok and hit
        tau = "  n/a" if g["order_tau"] is None else "%+.3f" % g["order_tau"]
        ratio = "  n/a" if g["spread_ratio"] is None else "%.3f" % g["spread_ratio"]
        print("  %-9s tau %s (starter %+.3f) %s  spread %s %s  gate %s  "
              "wanted %s  %s"
              % (name, tau, g["starter_tau"],
                 "ok" if g["order_ok"] else "FAIL", ratio,
                 "ok" if g["spread_ok"] else "FAIL",
                 "pass" if g["passed"] else "reject",
                 "pass" if want else "reject",
                 "as wanted" if hit else "NOT AS WANTED"))
    print("acceptance: %s" % ("PASSED" if ok else "FAILED"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
