"""Is a policy's top-10 bias the board's, or the price-ranking lean?

Board d3cbb81b (2026-12-16). `fit.score_fit` takes its top 10 by PRICE PAID,
which leans every board negative at the top (winner's curse plus selection on
the overshoot; see `fit.top10_cost`). This reruns both policies' top-k error
with the k chosen instead by an order fixed before the auction and blind to
the policy: the vendor's overall rank, and the FantasyPros consensus rank.

PRINTS AGGREGATES ONLY: n, mae, signed bias, how many were under-priced, the
bias-penalised cost and the bias weight at which the two policies tie. No
names, ranks or vendor values: the extracts are licensed and gitignored, and
this repo is public. The ranks are read at run time and never written.

Run from the repo root (needs the 2026 extracts under data/extracts/):

    PYTHONPATH=src ./.venv/bin/python poc/policy_order_check.py

Same pool, curves, prices and TQB map as `sffl fit-market` for
market/2026.yaml. For another season, change the paths below.
"""

import csv
import os
import sys

import yaml

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from sffl.calibrate import load_curves                               # noqa: E402
from sffl.fit import (DEFAULT_ALIASES, POLICIES, load_prices,        # noqa: E402
                      order_check, score_fit, top10_cost)
from sffl.identity import Resolver, normalize_name                   # noqa: E402
from sffl.league import load_league                                  # noqa: E402
from sffl.pool import build_pool, score_season_calibrated            # noqa: E402

LEAGUE = "leagues/sffl/2026.yaml"
SOURCE = "sources/draftsharks.yaml"
EXTRACT = "data/extracts/Draft Sharks/2026/rankings-2026-08-23.csv"
CONSENSUS = "data/extracts/Fantasy Pros/2026/FantasyPros_2026_Draft_ALL_Rankings.csv"
CURVES = "calibration/2025.yaml"
PRICES = "data/league/auction-rosters-2026.csv"
TQB = "identity/tqb-2026-starters.yaml"
# fit-market's k table (fit.K_TABLE, board 342594d4), plus 20 from the
# 12-16 run this script was first written for.
KS = (10, 12, 16, 20, 24)


def _canon(aliases, name):
    n = normalize_name(name)
    return aliases.get(n, n)


def vendor_order(aliases):
    """The extract's own Rank column (0). A Team QB unit, which the pool
    names by team code, takes its team's best-ranked quarterback."""
    rank_of = {}
    with open(EXTRACT, newline="") as fh:
        rows = list(csv.reader(fh))[1:]
    for r in rows:
        try:
            rank = float(r[0])
        except (ValueError, IndexError):
            continue
        key = normalize_name(r[1]) if r[3] == "QB" else _canon(aliases, r[2])
        rank_of[key] = min(rank, rank_of.get(key, float("inf")))
    return rank_of


def consensus_order(aliases):
    """FantasyPros RK (column 0, name column 2). A quarterback maps to his
    Team QB unit through the season's starter map."""
    with open(TQB) as fh:
        starters = dict((normalize_name(k), normalize_name(v))
                        for k, v in (yaml.safe_load(fh)["starters"] or {}).items())
    rank_of = {}
    with open(CONSENSUS, newline="") as fh:
        reader = csv.reader(fh)
        next(reader)
        for r in reader:
            try:
                rank = float(r[0])
            except (ValueError, IndexError):
                continue
            key = _canon(aliases, r[2])
            key = starters.get(key, key)
            rank_of[key] = min(rank, rank_of.get(key, float("inf")))
    return rank_of


def main():
    lg = load_league(LEAGUE)
    pool = build_pool(lg, SOURCE, EXTRACT, 2026, None)
    curves = load_curves(CURVES)
    for p in pool:
        p.stats["_season_points"] = score_season_calibrated(lg, p, curves)
    pool.sort(key=lambda p: -p.stats["_season_points"])
    prices = load_prices(PRICES, tqb_starters_path=TQB, season=2026)
    aliases = Resolver(DEFAULT_ALIASES).aliases
    # By price, the way score_fit ranks: rank = minus the price paid.
    orders = [("price paid (score_fit)", dict((k, -v) for k, v in prices.items())),
              ("vendor overall rank", vendor_order(aliases)),
              ("consensus rank", consensus_order(aliases))]

    results = {}
    for policy in POLICIES:
        report = score_fit(lg, pool, prices, policy)   # values the pool
        print("%-9s n=%d mae=%.4f rmse=%.4f top10_mae=%.4f top10_bias=%+.4f "
              "top10_cost=%.4f" % (policy, report["n"], report["mae"],
                                   report["rmse"], report["top10_mae"],
                                   report["top10_bias"], top10_cost(report)))
        for name, rank_of in orders:
            for k in KS:
                results[(policy, name, k)] = order_check(pool, prices, rank_of, k)

    for name, _ in orders:
        print("\ntop-k by %s" % name)
        for k in KS:
            s = results[("starter", name, k)]
            d = results[("draftable", name, k)]
            cs, cd = s["mae"] + abs(s["bias"]), d["mae"] + abs(d["bias"])
            print("  k=%-2d starter mae %5.2f bias %+6.2f (%2d/%d under)  "
                  "draftable mae %5.2f bias %+6.2f (%2d/%d under)  "
                  "cost %.2f v %.2f -> %s; %s  (unranked priced: %d)"
                  % (k, s["mae"], s["bias"], s["under"], s["n"],
                     d["mae"], d["bias"], d["under"], d["n"], cs, cd,
                     "starter" if cs < cd else "draftable",
                     _weight_note(s, d), s["unranked"]))
    return 0


def _weight_note(s, d):
    """Which policy wins at which weight w on |bias| (cost = mae + w|bias|)."""
    ms, md, bs, bd = s["mae"], d["mae"], abs(s["bias"]), abs(d["bias"])
    if ms <= md and bs <= bd:
        return "starter at every weight"
    if md <= ms and bd <= bs:
        return "draftable at every weight"
    w = (ms - md) / (bd - bs)
    low_mae = "draftable" if md < ms else "starter"
    other = "starter" if low_mae == "draftable" else "draftable"
    return "%s for weight above %.2f, %s below" % (other, w, low_mae)


if __name__ == "__main__":
    sys.exit(main())
