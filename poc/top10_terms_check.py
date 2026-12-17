"""Spec tests 2 to 4 for the ladder and order terms (board 2c91eac2).

RESULT 2026-12-17: tests 2 and 3 FAILED (flat and half beat starter under
the candidate cost too), so the terms were not added to fit.top10_cost.

docs/superpowers/specs/2026-12-17-top10-ladder-order-terms.md. On the 2026
prices and current curves, scores both policies plus two boards built to game
the old cost, over the rule's own top ten (by price paid):

- flat: each of the ten set to their mean price paid;
- half: starter's ten compressed by half around their own mean, then moved so
  the bias is 0 (same order as starter).

PRINTS AGGREGATES ONLY (mae, bias, ladder, order, old and new cost). No names
or vendor values: the extract is licensed and gitignored, and this repo is
public.

Run from the repo root (needs the 2026 extract under data/extracts/):

    PYTHONPATH=src ./.venv/bin/python poc/top10_terms_check.py
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from sffl.calibrate import load_curves                               # noqa: E402
from sffl.fit import (POLICIES, ladder_error, load_prices,           # noqa: E402
                      order_error, score_fit)
from sffl.league import load_league                                  # noqa: E402
from sffl.pool import build_pool, score_season_calibrated            # noqa: E402

LEAGUE = "leagues/sffl/2026.yaml"
SOURCE = "sources/draftsharks.yaml"
EXTRACT = "data/extracts/Draft Sharks/2026/rankings-2026-08-23.csv"
CURVES = "calibration/2025.yaml"
PRICES = "data/league/auction-rosters-2026.csv"
TQB = "identity/tqb-2026-starters.yaml"


def figures(pairs):
    errs = [m - a for m, a in pairs]
    r = {"top10_mae": sum(abs(e) for e in errs) / len(errs),
         "top10_bias": sum(errs) / len(errs),
         "top10_ladder": ladder_error(pairs),
         "top10_order": order_error(pairs)}
    r["old"] = r["top10_mae"] + abs(r["top10_bias"])
    # The candidate cost the spec tested; NOT fit.top10_cost, which kept
    # mae + |bias| because this check failed (NEXT.md "LADDER AND ORDER TERMS").
    r["new"] = r["old"] + r["top10_ladder"] + r["top10_order"]
    return r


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
        report = score_fit(lg, pool, prices, policy)
        boards[policy] = top10_pairs(report)
    starter = boards["starter"]
    paid = [a for _, a in starter]
    a_bar = sum(paid) / len(paid)
    boards["flat"] = [(a_bar, a) for a in paid]
    m_bar = sum(m for m, _ in starter) / len(starter)
    half = [(m_bar + 0.5 * (m - m_bar), a) for m, a in starter]
    shift = sum(m - a for m, a in half) / len(half)
    boards["half"] = [(m - shift, a) for m, a in half]

    print("rule's top ten by price paid; cost = mae + |bias| + ladder + order")
    for name in ("starter", "draftable", "flat", "half"):
        r = figures(boards[name])
        print("  %-9s mae %5.2f bias %+6.2f ladder %5.2f order %5.2f  "
              "old cost %5.2f  new cost %5.2f"
              % (name, r["top10_mae"], r["top10_bias"], r["top10_ladder"],
                 r["top10_order"], r["old"], r["new"]))
    s = figures(starter)["new"]
    for name in ("draftable", "flat", "half"):
        n = figures(boards[name])["new"]
        print("  starter v %-9s: %s by %.2f" % (
            name, "starter" if s < n else name, abs(n - s)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
