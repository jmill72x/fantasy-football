"""Board 342594d4: both policies at several k, round one apart, the flip flag.

Reporting only: none of this changes what choose_policy picks. Invented rows
throughout; the real 2026 figures live in market/2026.yaml.
"""

import pytest
import yaml

from sffl.fit import (K_TABLE, POLICIES, format_policy_k, load_prices,
                      policy_k_record, score_fit, top_by_price)
from sffl.league import load_league
from sffl.schema import PlayerProjection

LG = load_league("leagues/sffl/2026.yaml")


def _prices_csv(tmp_path, rows, header="franchise,pick_order,player_as_written,price"):
    p = tmp_path / "prices.csv"
    p.write_text(header + "\n" + "\n".join(rows) + "\n")
    return str(p)


# ---- load_prices: which prices are round-one slot bids ----

def test_round_one_is_the_pick_order_1_rows(tmp_path):
    prices = load_prices(_prices_csv(tmp_path, [
        "A,1,ALPHA ONE,40", "A,2,BRAVO TWO,30", "B,1,CHARLIE THREE,27",
        "B,4,DELTA FOUR,5"]))
    assert prices.round_one == {"alpha one", "charlie three"}


def test_round_one_follows_the_row_that_holds_the_price(tmp_path):
    # Two rows for one key (a Team QB unit can carry a slot bid and a
    # backup): the key is round one only if its kept price is the slot bid.
    prices = load_prices(_prices_csv(tmp_path, [
        "A,1,ALPHA ONE,40", "C,6,ALPHA ONE,3",
        "B,7,BRAVO TWO,2", "D,1,BRAVO TWO,29"]))
    assert prices["alpha one"] == 40 and prices["bravo two"] == 29
    assert prices.round_one == {"alpha one", "bravo two"}
    prices = load_prices(_prices_csv(tmp_path, [
        "D,1,BRAVO TWO,26", "B,7,BRAVO TWO,31"]))
    assert prices["bravo two"] == 31
    assert prices.round_one == set()


def test_no_pick_order_column_means_unknown_not_none_were_round_one(tmp_path):
    prices = load_prices(_prices_csv(
        tmp_path, ["ALPHA ONE,40"], header="player_as_written,price"))
    assert prices.round_one is None


def test_the_tracked_2026_prices_have_twelve_slot_bids_at_the_floor_or_above():
    # One per franchise, each at least the $26 silent-auction floor.
    prices = load_prices("data/league/auction-rosters-2026.csv",
                         tqb_starters_path="identity/tqb-2026-starters.yaml",
                         season=2026)
    assert len(prices.round_one) == 12
    assert all(prices[k] >= 26 for k in prices.round_one)


# ---- top_by_price ----

def test_top_by_price_keeps_every_tie_at_the_cutoff():
    rows = [("a", 0, 40.0), ("b", 0, 30.0), ("c", 0, 30.0), ("d", 0, 30.0),
            ("e", 0, 20.0)]
    top, cutoff = top_by_price(rows, 2)
    assert cutoff == 30.0
    assert set(r[0] for r in top) == {"a", "b", "c", "d"}


def test_top_by_price_does_not_depend_on_row_order():
    rows = [("a", 0, 40.0), ("b", 0, 30.0), ("c", 0, 30.0), ("e", 0, 20.0)]
    for order in (rows, list(reversed(rows))):
        top, _ = top_by_price(order, 2)
        assert set(r[0] for r in top) == {"a", "b", "c"}


def test_top_by_price_with_fewer_rows_than_k_takes_them_all():
    rows = [("a", 0, 40.0), ("b", 0, 3.0)]
    top, cutoff = top_by_price(rows, 10)
    assert len(top) == 2 and cutoff == 3.0
    assert top_by_price([], 10) == ([], None)


# ---- policy_k_record ----

def _reports(starter_err, draftable_err, paid):
    """Two score_fit-shaped reports; err[i] is model minus paid for key i."""
    out = []
    for policy, errs in (("starter", starter_err), ("draftable", draftable_err)):
        rows = [("p%d" % i, paid[i] + e, paid[i]) for i, e in enumerate(errs)]
        out.append({"policy": policy, "rows": rows})
    return out


def test_the_pick_at_each_k_and_the_flip_flag():
    # Prices high to low. At the very top starter is close and draftable
    # far; lower down starter is far and draftable close, so the pick moves
    # from starter (small k) to draftable (large k).
    paid = [40.0, 38.0, 36.0, 30.0, 20.0, 18.0, 16.0, 14.0]
    s_err = [1, -1, 1, -1, 12, 12, 12, 12]
    d_err = [-5, -5, -5, -5, 1, -1, 1, -1]
    rec = policy_k_record(_reports(s_err, d_err, paid), "starter", None,
                          ks=(2, 4, 8))
    picks = [e["pick"] for e in rec["all"]]
    assert picks == ["starter", "starter", "draftable"]
    assert rec["pick_flips"] is True
    assert rec["rule_pick"] == "starter"
    k2 = rec["all"][0]
    assert k2["n"] == 2 and k2["cutoff"] == 38.0
    assert k2["starter"] == {"n": 2, "mae": 1.0, "bias": 0.0, "cost": 1.0,
                             "under": 1}
    assert k2["draftable"]["bias"] == -5.0 and k2["draftable"]["under"] == 2
    assert k2["margin"] == 9.0
    # No pick_order: the split cannot be made, and says so.
    assert rec["open_auction"] is None and rec["round_one"] is None
    assert "round_one" not in k2
    text = "\n".join(format_policy_k(rec))
    assert "PICK FLIPS ACROSS K" in text
    assert "cannot be told apart" in text


def test_no_flip_when_every_k_agrees_with_the_rule():
    paid = [40.0, 30.0, 20.0, 10.0]
    rec = policy_k_record(_reports([1, 1, 1, 1], [5, 5, 5, 5], paid),
                          "starter", None, ks=(2, 4))
    assert [e["pick"] for e in rec["all"]] == ["starter", "starter"]
    assert rec["pick_flips"] is False
    assert "pick holds at every k: starter" in "\n".join(format_policy_k(rec))


def test_a_k_pick_that_differs_from_the_rule_is_a_flip_even_if_all_k_agree():
    paid = [40.0, 30.0]
    rec = policy_k_record(_reports([5, 5], [1, 1], paid), "starter", None,
                          ks=(1, 2))
    assert rec["pick_flips"] is True


def test_round_one_is_reported_apart_from_the_open_auction():
    paid = [40.0, 35.0, 30.0, 28.0, 20.0, 10.0]
    s_err = [0, 0, 0, -8, -8, -8]
    d_err = [-6, -6, -6, 0, 0, 0]
    reports = _reports(s_err, d_err, paid)
    round_one = {"p0", "p1", "p2"}
    rec = policy_k_record(reports, "starter", round_one, ks=(2, 4))
    assert rec["round_one"]["n"] == 3
    assert rec["round_one"]["pick"] == "starter"
    assert rec["round_one"]["draftable"]["bias"] == -6.0
    assert [e["round_one"] for e in rec["all"]] == [2, 3]
    # The open auction never holds a slot bid, and here it picks draftable.
    opens = rec["open_auction"]
    assert [e["n"] for e in opens] == [2, 3]
    assert all("round_one" not in e for e in opens)
    assert all(e["pick"] == "draftable" for e in opens)
    text = "\n".join(format_policy_k(rec))
    assert "round-one slot bids" in text and "open auction (round 2+)" in text


def test_the_bias_weight_at_which_the_pick_flips():
    # starter: mae 4, |bias| 0 -> cost 4.  draftable: mae 2.5, |bias| 2.5
    # -> cost 5, so starter wins at w = 1. They tie at w = (4 - 2.5) / 2.5
    # = 0.6; draftable wins below it.
    paid = [40.0, 30.0]
    rec = policy_k_record(_reports([4, -4], [-3, -2], paid), "starter",
                          None, ks=(2,))
    e = rec["all"][0]
    assert e["pick"] == "starter"
    assert e["flip_weight"] == pytest.approx(0.6)
    assert e["flips_when"] == "below"
    assert "draftable if the |bias| weight is below 0.60" in "\n".join(
        format_policy_k(rec))
    # Ahead on both: no flip weight.
    rec = policy_k_record(_reports([1, -1], [-3, -3], paid), "starter",
                          None, ks=(2,))
    assert rec["all"][0]["flip_weight"] is None


def test_an_exact_cost_tie_goes_to_the_first_policy():
    paid = [40.0, 30.0]
    rec = policy_k_record(_reports([2, -2], [-1, -1], paid), "starter", None,
                          ks=(2,))
    e = rec["all"][0]
    assert e["starter"]["cost"] == e["draftable"]["cost"] == 2.0
    assert e["pick"] == POLICIES[0] and e["margin"] == 0.0


def test_score_fit_hands_the_rows_it_scored():
    pool = [PlayerProjection(name=n, team="XXX", pos=pos, source="t",
                             source_year=2026, games=17,
                             stats={"_season_points": float(pts)}, raw_name=n)
            for n, pos, pts in (("Ja'Marr Chase", "WR", 200),
                                ("Chase Brown", "RB", 120),
                                ("Filler Quarterback", "TQB", 50),
                                ("Filler Kicker", "K", 50),
                                ("Filler Defense", "DST", 50))]
    prices = load_prices("tests/fixtures/prices_sample.csv")
    rep = score_fit(LG, pool, prices, "starter")
    assert len(rep["rows"]) == rep["n"] == 2
    for key, model, paid in rep["rows"]:
        assert paid == prices[key]
        assert isinstance(model, float)


# ---- the persisted record ----

def test_the_persisted_2026_record_reports_on_the_persisted_pick():
    """market/2026.yaml's diagnostics.policy_k: the rule's own pick copied in,
    the four k, both policies at each, round one apart, and a flag that
    agrees with the picks it summarises."""
    with open("market/2026.yaml") as fh:
        doc = yaml.safe_load(fh)
    rec = doc["diagnostics"]["policy_k"]
    assert rec["rule_pick"] == doc["policy"]
    assert rec["ks"] == list(K_TABLE)
    assert [e["k"] for e in rec["all"]] == list(K_TABLE)
    for e in rec["all"] + rec["open_auction"]:
        assert e["n"] >= e["k"]
        for p in POLICIES:
            s = e[p]
            assert abs(s["cost"] - (s["mae"] + abs(s["bias"]))) < 2e-4
    assert rec["round_one"]["n"] == 12
    picks = set(e["pick"] for e in rec["all"])
    assert rec["pick_flips"] == bool(picks - {doc["policy"]})
