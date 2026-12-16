"""The bid guide: one number per board row, and the range the room has paid around it.

WHY. The board prints two dollar columns and the 2026 auction showed neither is
right everywhere: EST$ is the better price from $4 to $25, but a floor in round
one (under on all sixteen prices), and MY$ misses less at $1 to $3 (NEXT.md,
"2026 PRICES - THE HOLDOUT RESULT"). The rule was known; the sheet never said
it. BID says it, row by row.

THE RULE AND THE WIDTHS are docs/superpowers/specs/2026-12-16-bid-guide.md,
written before they were applied to the 2026 board. Change a number here only
with a new measurement, and change the spec with it.

Both inputs are taken as PRINTED, i.e. rounded the way the sheet rounds them
(`round(x, 0)`), so the rule a reader can check against the row is the rule
that ran.
"""

from collections import namedtuple

from sffl.holdout import BANDS, band_of

# MY$ at or above this (as printed) is round one: the silent auction's floor and
# the holdout's "$26+ (round one)" band edge.
ROUND_ONE = 26
# EST$ at or above this (as printed) prices the middle of the board.
EST_FROM = 4
# The league's minimum bid.
MIN_BID = 1

# Half-width of the range around BID, by BID's band: the 2026 miss of the
# column BID uses there, rounded UP. $10-25 takes the early-pick miss (EST$ mae
# $7.23 on picks 2-3) rather than the band's $5.50, because the early picks are
# where the guide failed. See the spec's table.
HALF_WIDTH = {"$26+": 10, "$10-25": 8, "$4-9": 4, "$1-3": 2}

# The one-width-for-every-row baseline the widened ranges are measured against:
# the board's overall 2026 EST$ miss, $3.94, rounded up.
BASELINE_HALF_WIDTH = 4

# How each band is named on the Key & Intel page (short: that page has one
# printed page of rows and spends three on BID).
_KEY = (
    ("$26+", "round one"),
    ("$10-25", "$10-25"),
    ("$4-9", "$4-9"),
    ("$1-3", "below"),
)


class Bid(namedtuple("Bid", "value source band low high")):
    """value: whole dollars. source: "MY$" or "EST$". band: a holdout band label.
    low/high: the range around value, low never under MIN_BID."""

    __slots__ = ()

    def range_text(self):
        return "%d-%d" % (self.low, self.high)


def _printed(x):
    return int(round(x, 0))


def span(value, half_width):
    """(low, high) around value, the low end never under the minimum bid."""
    return max(MIN_BID, value - half_width), value + half_width


def bid(my_dollars, est_price):
    """The bid guide for one row. `est_price` may be None (no curve, or a
    flat-priced pool with no estimate)."""
    my = _printed(my_dollars)
    est = _printed(est_price) if est_price is not None else None
    if my >= ROUND_ONE:
        value, source = my, "MY$"
    elif est is not None and est >= EST_FROM:
        value, source = est, "EST$"
    else:
        value, source = max(MIN_BID, my), "MY$"
    band = band_of(value)
    low, high = span(value, HALF_WIDTH[band])
    return Bid(value, source, band, low, high)


def _inside(paid, low, high):
    return low <= paid <= high


def score(rows):
    """How BID did against real prices: `rows` is what `holdout.join` returns,
    (name, MY$, EST$, paid) tuples.

    Returns {"n", "rules": {"MY$ round one", "EST$", "MY$ cheap"}: count,
             "bid": errors, "inside": share, "inside_baseline": share,
             "bands": [{"label", "n", "bid", "inside", "inside_baseline"}]}
    with the bands by price PAID (holdout's convention), so a band's n is a
    fact about the auction. "inside" is the share of prices within BID's own
    range; "inside_baseline" within BASELINE_HALF_WIDTH of BID.
    """
    from sffl.holdout import errors

    scored = []
    rules = {"MY$ round one": 0, "EST$": 0, "MY$ cheap": 0}
    for _name, my, est, paid in rows:
        b = bid(my, est)
        if b.source == "EST$":
            rules["EST$"] += 1
        elif b.value >= ROUND_ONE:
            rules["MY$ round one"] += 1
        else:
            rules["MY$ cheap"] += 1
        lo, hi = span(b.value, BASELINE_HALF_WIDTH)
        scored.append((b, paid, _inside(paid, b.low, b.high),
                       _inside(paid, lo, hi)))

    def share(flags):
        return (sum(1 for f in flags if f) / float(len(flags))) if flags else None

    def summary(items):
        return {"n": len(items),
                "bid": errors([(b.value, paid) for b, paid, _, _ in items]),
                "inside": share([i for _, _, i, _ in items]),
                "inside_baseline": share([i for _, _, _, i in items])}

    out = summary(scored)
    out["rules"] = rules
    out["bands"] = []
    for _, label in BANDS:
        band = summary([s for s in scored if band_of(s[1]) == label])
        band["label"] = label
        out["bands"].append(band)
    return out


def _pct(share):
    return "-" if share is None else "%.0f%%" % (share * 100.0)


def format_score(report):
    """The bid-guide block `score-auction` prints under the holdout tables."""
    from sffl.holdout import _cells

    r = report["rules"]
    lines = ["bid guide (BID, docs/superpowers/specs/2026-12-16-bid-guide.md):",
             "  rows by rule: MY$ round one %d, EST$ %d, MY$ cheap %d"
             % (r["MY$ round one"], r["EST$"], r["MY$ cheap"]),
             "  %-7s %4s | %8s %8s %8s | %9s %9s"
             % ("band", "n", "BID mae", "BID rmse", "BID bias",
                "in range", "in +/-$%d" % BASELINE_HALF_WIDTH)]
    for b in [dict(report, label="all")] + report["bands"]:
        lines.append("  %-7s %4d | %8s %8s %8s | %9s %9s"
                     % ((b["label"], b["n"]) + _cells(b["bid"])
                        + (_pct(b["inside"]), _pct(b["inside_baseline"]))))
    lines.append("  (bands by price paid; BID's range is +/-$%s by BID's own band)"
                 % "/".join(str(HALF_WIDTH[label]) for _, label in BANDS))
    return lines


def key_lines():
    """One line per band, top band first, for the Key & Intel page."""
    assert [b for b, _ in _KEY] == [label for _, label in BANDS]
    return ["%s +/-$%d" % (what, HALF_WIDTH[band]) for band, what in _KEY]
