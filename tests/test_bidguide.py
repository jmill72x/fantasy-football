"""The bid guide: which dollar column a row's bid comes from, and its range.

The rule and the widths are docs/superpowers/specs/2026-12-16-bid-guide.md,
written before the 2026 board was measured. Invented numbers only.
"""

import pytest

from sffl import bidguide
from sffl.bidguide import BASELINE_HALF_WIDTH, HALF_WIDTH, bid


def test_round_one_takes_my_dollars():
    b = bid(41.6, 33.2)
    assert (b.value, b.source, b.band) == (42, "MY$", "$26+")
    assert (b.low, b.high) == (32, 52)


def test_the_round_one_edge_is_the_silent_floor_as_printed():
    # 25.5 prints as $26 (the sheet's own rounding), so it is round one.
    assert bid(25.6, 20.0).source == "MY$"
    assert bid(26.0, 20.0).value == 26
    # 25.4 prints as $25: not round one, so EST$ takes it.
    b = bid(25.4, 20.0)
    assert (b.value, b.source, b.band) == (20, "EST$", "$10-25")


def test_the_middle_takes_est_dollars():
    b = bid(18.0, 14.4)
    assert (b.value, b.source, b.band) == (14, "EST$", "$10-25")
    assert (b.low, b.high) == (6, 22)
    b = bid(5.0, 6.2)
    assert (b.value, b.source, b.band) == (6, "EST$", "$4-9")
    assert (b.low, b.high) == (2, 10)


def test_est_dollars_at_four_as_printed_is_still_the_middle():
    assert bid(3.0, 3.6).source == "EST$"
    assert bid(3.0, 3.4).source == "MY$"


def test_the_cheap_end_takes_my_dollars_and_never_bids_under_a_dollar():
    b = bid(2.2, 3.1)
    assert (b.value, b.source, b.band) == (2, "MY$", "$1-3")
    assert (b.low, b.high) == (1, 4)
    b = bid(0.0, 1.0)
    assert (b.value, b.low, b.high) == (1, 1, 3)
    b = bid(-3.0, 1.0)
    assert b.value == 1


def test_no_est_dollars_means_my_dollars():
    b = bid(12.0, None)
    assert (b.value, b.source, b.band) == (12, "MY$", "$10-25")
    assert bid(1.0, None).value == 1


def test_the_early_ranges_are_the_wide_ones():
    # The spec's table: wider the earlier, and never narrower than the
    # one-width baseline in the two early bands.
    assert HALF_WIDTH == {"$26+": 10, "$10-25": 8, "$4-9": 4, "$1-3": 2}
    assert HALF_WIDTH["$26+"] > HALF_WIDTH["$10-25"] > HALF_WIDTH["$4-9"]
    assert HALF_WIDTH["$4-9"] > HALF_WIDTH["$1-3"]
    assert BASELINE_HALF_WIDTH == 4
    assert set(HALF_WIDTH) == set(label for _, label in bidguide.BANDS)


def test_a_baseline_range_uses_one_width_for_every_row():
    lo, hi = bidguide.span(42, BASELINE_HALF_WIDTH)
    assert (lo, hi) == (38, 46)
    assert bidguide.span(2, BASELINE_HALF_WIDTH) == (1, 6)


def test_the_range_text_reads_low_to_high():
    assert bid(41.6, 33.2).range_text() == "32-52"
    assert bid(1.0, 1.0).range_text() == "1-3"


def test_every_band_has_a_rule_line_for_the_key():
    lines = bidguide.key_lines()
    assert len(lines) == len(HALF_WIDTH)
    joined = " ".join(lines)
    for amount in ("$10", "$8", "$4", "$2"):
        assert amount in joined
    assert lines[0] == "round one +/-$10" and lines[-1] == "below +/-$2"


@pytest.mark.parametrize("my,est", [(60.0, 40.0), (30.0, 22.0), (14.0, 12.0),
                                    (6.0, 7.0), (2.0, 3.0), (1.0, None)])
def test_bid_is_always_one_of_the_two_printed_columns(my, est):
    b = bid(my, est)
    printed = {int(round(my, 0))}
    if est is not None:
        printed.add(int(round(est, 0)))
    assert b.value in printed or b.value == 1
    assert b.low <= b.value <= b.high
    assert b.low >= 1


def test_score_counts_rules_errors_and_ranges_by_hand():
    rows = [
        # name, MY$, EST$, paid
        ("A", 40.0, 30.0, 36.0),   # BID 40 MY$ round one, 30-50: in; +/-4 36-44: in
        ("B", 30.0, 26.0, 42.0),   # BID 30, 20-40: out; 26-34: out
        ("C", 18.0, 14.0, 21.0),   # BID 14 EST$, 6-22: in; 10-18: out
        ("D", 2.0, 3.0, 1.0),      # BID 2 MY$ cheap, 1-4: in; 1-6: in
    ]
    r = bidguide.score(rows)
    assert r["n"] == 4
    assert r["rules"] == {"MY$ round one": 2, "EST$": 1, "MY$ cheap": 1}
    # BID diffs: +4, -12, -7, +1
    assert r["bid"]["mae"] == pytest.approx(6.0)
    assert r["bid"]["bias"] == pytest.approx(-3.5)
    assert r["inside"] == pytest.approx(0.75)
    assert r["inside_baseline"] == pytest.approx(0.5)
    bands = dict((b["label"], b) for b in r["bands"])
    # By price PAID: A and B are $26+, C is $10-25, D is $1-3.
    assert bands["$26+"]["n"] == 2 and bands["$26+"]["inside"] == pytest.approx(0.5)
    assert bands["$10-25"]["inside_baseline"] == pytest.approx(0.0)
    assert bands["$4-9"]["n"] == 0 and bands["$4-9"]["bid"] is None
    assert sum(b["n"] for b in r["bands"]) == r["n"]


def test_the_score_block_prints_every_band_and_dashes_for_an_empty_one():
    lines = bidguide.format_score(bidguide.score([("A", 40.0, 30.0, 36.0)]))
    assert lines[1].strip() == "rows by rule: MY$ round one 1, EST$ 0, MY$ cheap 0"
    labels = [l.split()[0] for l in lines[3:-1]]
    assert labels == ["all", "$26+", "$10-25", "$4-9", "$1-3"]
    empty = [l for l in lines if l.strip().startswith("$4-9")][0]
    assert "$0.00" not in empty and "0%" not in empty
