"""The flat-top gate (board 9a89dd35): tested, recorded, NOT in the rule.

Pre-registered in docs/superpowers/specs/2026-12-17-flat-top-gate.md: gate (a)
order tau no worse than starter's, gate (b) spread ratio within 0.5 to 2.0,
over the rule's own top ten. On a made-up top ten it does what it says. On
2026 it failed its acceptance (poc/flat_top_gate_check.py, NEXT.md "FLAT-TOP
GATE"): it rejects starter and passes the half-compressed board. So nothing
in the pipeline calls it. Also L3 of board 32d86573 (order_error rounds the
board to cents before ordering ties).
"""

import pytest

from sffl.fit import (SPREAD_BAND, flat_top_gate, order_error, order_tau,
                      spread_ratio)

# The same made-up top ten as tests/test_top10_terms.py. Mean 43.2.
PAID = [60.0, 55.0, 50.0, 45.0, 42.0, 40.0, 38.0, 36.0, 34.0, 32.0]
MEAN = sum(PAID) / len(PAID)


def pairs(model, paid=PAID):
    return list(zip(model, paid))


def scaled(f, shift=0.0):
    """The prices paid stretched by f about their mean, plus a shift."""
    return [MEAN + f * (a - MEAN) + shift for a in PAID]


TRUE = pairs(scaled(1.0, 5.0))      # right order, right spread, $5 high
FLAT = pairs([MEAN] * len(PAID))


def test_the_band_is_the_one_the_spec_fixed():
    assert SPREAD_BAND == (0.5, 2.0)


# Gate (a): order_tau

def test_tau_is_one_for_the_right_order_whatever_the_scale():
    assert order_tau(TRUE) == 1.0
    assert order_tau(pairs(scaled(3.0, -20.0))) == 1.0


def test_tau_is_minus_one_reversed_and_flat():
    assert order_tau(pairs(list(reversed(PAID)))) == -1.0
    # A tie on the board gets no credit: flat scores as badly as reversed.
    assert order_tau(FLAT) == -1.0


def test_one_swap_costs_one_pair_of_forty_five():
    model = PAID[:]
    model[0], model[1] = model[1], model[0]
    assert order_tau(pairs(model)) == pytest.approx(43.0 / 45.0)


def test_pairs_paid_the_same_are_left_out():
    paid = [50.0, 50.0, 40.0]
    # The board splits the two $50 players either way: no effect.
    assert order_tau(pairs([60.0, 55.0, 10.0], paid)) == 1.0
    assert order_tau(pairs([55.0, 60.0, 10.0], paid)) == 1.0


def test_tau_is_undefined_without_evidence():
    assert order_tau([]) is None
    assert order_tau(pairs([1.0, 2.0], [30.0, 30.0])) is None


def test_float_noise_on_the_board_is_a_tie_not_an_order():
    # 40 and 40 + 1e-9 are the same board price in cents: a tie, so the
    # pair is discordant (no credit), not concordant by accident.
    assert order_tau(pairs([40.0 + 1e-9, 40.0], [50.0, 45.0])) == -1.0


# Gate (b): spread_ratio

def test_spread_ratio_reads_the_stretch_only():
    assert spread_ratio(TRUE) == pytest.approx(1.0)
    assert spread_ratio(pairs(scaled(0.5))) == pytest.approx(0.5)
    assert spread_ratio(pairs(list(reversed(scaled(3.0))))) == pytest.approx(3.0)
    assert spread_ratio(FLAT) == pytest.approx(0.0, abs=1e-12)


def test_spread_ratio_is_undefined_without_evidence():
    assert spread_ratio([]) is None
    assert spread_ratio(pairs([1.0, 2.0], [30.0, 30.0])) is None


# The gate as a whole, on the made-up ten

def test_the_true_board_passes_against_itself():
    g = flat_top_gate(TRUE, TRUE)
    assert g["passed"] and g["order_ok"] and g["spread_ok"]


def test_a_flat_top_fails_both_gates():
    g = flat_top_gate(FLAT, TRUE)
    assert not g["order_ok"] and not g["spread_ok"] and not g["passed"]


def test_the_band_is_inclusive_and_bounded():
    assert flat_top_gate(pairs(scaled(0.5)), TRUE)["passed"]
    assert flat_top_gate(pairs(scaled(2.0)), TRUE)["passed"]
    assert not flat_top_gate(pairs(scaled(0.49)), TRUE)["passed"]
    assert not flat_top_gate(pairs(scaled(2.01)), TRUE)["passed"]


def test_a_reversed_board_fails_on_order_only():
    g = flat_top_gate(pairs(list(reversed(scaled(1.0)))), TRUE)
    assert g["spread_ok"] and not g["order_ok"] and not g["passed"]


def test_the_2026_failure_mode_a_steep_reference_admits_its_own_half():
    # What happened on 2026, on made-up numbers: starter too steep (ratio
    # 2.89 there) fails (b) itself, and its half (1.44) passes both gates,
    # because it keeps starter's order and lands in the band.
    steep = pairs(scaled(2.9))
    half = pairs(scaled(1.45))
    assert not flat_top_gate(steep, steep)["passed"]
    assert flat_top_gate(half, steep)["passed"]


def test_an_undefined_reference_fails_the_order_gate():
    g = flat_top_gate(TRUE, pairs([1.0, 2.0], [30.0, 30.0]))
    assert g["starter_tau"] is None and not g["order_ok"]


# L3 (board 32d86573): order_error rounds board $ to cents before ties

def test_order_error_treats_float_noise_as_a_tie():
    noisy = pairs([40.0 + 1e-9, 40.0], [45.0, 50.0])
    # Unrounded, the noise would put the $45 player first (the worst order
    # by chance); flipped, it would put the $50 player first and score 0.
    # Rounded, both are a tie and get the worst order either way.
    flipped = pairs([40.0, 40.0 + 1e-9], [45.0, 50.0])
    assert order_error(noisy) == pytest.approx(5.0)
    assert order_error(flipped) == pytest.approx(5.0)
