"""The ladder and rank-order terms (board 2c91eac2): tested, recorded, NOT in
the rule.

Pre-registered in docs/superpowers/specs/2026-12-17-top10-ladder-order-terms.md:
weight 1 each, in dollars, over the rule's own top ten. Test 1 of that spec
(made-up flat, compressed and reversed boards) lives here and passes for the
candidate cost. Tests 2 and 3 on the 2026 prices failed (poc/top10_terms_check.py,
NEXT.md "LADDER AND ORDER TERMS"), so fit.top10_cost stays mae + |bias| and the
terms are only recorded in diagnostics.policies.
"""

import pytest

from sffl.fit import ladder_error, order_error, top10_cost

# A made-up top ten of prices paid, highest first. Mean 43.2; mean absolute
# deviation 7.44.
PAID = [60.0, 55.0, 50.0, 45.0, 42.0, 40.0, 38.0, 36.0, 34.0, 32.0]
MEAN = sum(PAID) / len(PAID)
MAD = sum(abs(a - MEAN) for a in PAID) / len(PAID)


def _report_for(model, paid=PAID):
    """A score_fit-shaped report built from (model, paid) pairs."""
    pairs = list(zip(model, paid))
    errs = [m - a for m, a in pairs]
    return {"top10_mae": sum(abs(e) for e in errs) / len(errs),
            "top10_bias": sum(errs) / len(errs),
            "top10_ladder": ladder_error(pairs),
            "top10_order": order_error(pairs)}


def candidate(r):
    """The cost the spec tested: the rule's cost plus both terms."""
    return top10_cost(r) + r["top10_ladder"] + r["top10_order"]


def shifted(s):
    return [a + s for a in PAID]


FLAT = [MEAN] * len(PAID)
HALF = [MEAN + 0.5 * (a - MEAN) for a in PAID]


def test_the_rule_does_not_include_the_terms():
    # Spec tests 2 and 3 failed on 2026, so by the spec the terms were not
    # adopted. If they are ever added, it is a rule change: new spec first.
    r = {"top10_mae": 9.0, "top10_bias": -4.0, "top10_ladder": 6.0,
         "top10_order": 3.0}
    assert top10_cost(r) == 13.0


def test_the_terms_are_zero_for_the_prices_plus_a_constant():
    for s in (0.0, 4.0, -7.5):
        r = _report_for(shifted(s))
        assert r["top10_ladder"] == pytest.approx(0.0)
        assert r["top10_order"] == pytest.approx(0.0)


def test_a_flat_board_scores_the_spread_on_the_ladder():
    assert MAD == pytest.approx(7.44)
    assert ladder_error(list(zip(FLAT, PAID))) == pytest.approx(MAD)


def test_ties_are_scored_in_the_worst_order_whatever_the_input_order():
    reversed_board = list(reversed(PAID))
    worst = order_error(list(zip(reversed_board, PAID)))
    assert worst == pytest.approx(14.4)
    pairs = list(zip(FLAT, PAID))
    assert order_error(pairs) == pytest.approx(worst)
    assert order_error(list(reversed(pairs))) == pytest.approx(worst)


def test_order_ignores_the_scale_of_the_board():
    pairs = list(zip([3 * a - 50 for a in PAID], PAID))
    assert order_error(pairs) == pytest.approx(0.0)
    one_swap = PAID[:]
    one_swap[0], one_swap[1] = one_swap[1], one_swap[0]
    # The two most expensive players swapped: $5 wrong on each of two.
    assert order_error(list(zip(one_swap, PAID))) == pytest.approx(1.0)


def test_the_terms_are_infinite_with_no_pairs():
    assert ladder_error([]) == float("inf")
    assert order_error([]) == float("inf")


# Spec test 1, with the amendment: one shift per case. These pass; it is
# the 2026 prices (bunched at the top) where the candidate fails.

def test_a_flat_top_beats_a_shifted_board_under_the_rule_and_loses_under_the_candidate():
    good, flat = _report_for(shifted(5.0)), _report_for(FLAT)
    assert top10_cost(flat) < top10_cost(good)        # the hole
    assert candidate(good) == pytest.approx(10.0)
    assert candidate(flat) == pytest.approx(MAD + MAD + 14.4)
    assert candidate(good) < candidate(flat)


def test_a_half_compressed_top_beats_a_shifted_board_under_the_rule_only():
    good, half = _report_for(shifted(3.0)), _report_for(HALF)
    assert half["top10_bias"] == pytest.approx(0.0)
    assert top10_cost(half) < top10_cost(good)
    assert candidate(good) < candidate(half)


def test_the_candidate_charges_compression_twice_like_bias():
    # At equal mae a compressed board and a shifted board cost the same:
    # bias and shape errors both charged twice, noise once (the spec's
    # amendment). A compressed board wins only when it is the more accurate.
    half = _report_for(HALF)
    s = half["top10_mae"]
    assert candidate(half) == pytest.approx(2 * s)
    assert candidate(_report_for(shifted(s))) == pytest.approx(2 * s)


def test_a_reversed_board_loses_under_both():
    good, rev = _report_for(shifted(5.0)), _report_for(list(reversed(PAID)))
    assert top10_cost(good) < top10_cost(rev)
    assert candidate(good) < candidate(rev)
