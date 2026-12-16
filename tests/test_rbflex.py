"""sffl.rbflex: the RB/FLEX replacement test, on invented players and points.

The readings each function implements are the ones written down before the
first run (docs/superpowers/specs/2026-12-16-rb-flex-replacement-test.md);
these tests pin them so a later edit cannot quietly change the criterion.
"""

import csv

import pytest

from sffl import gamelogs, rbflex
from sffl.league import load_league
from sffl.weekly import WeeklyLine


@pytest.fixture(scope="module")
def lg():
    return load_league("leagues/sffl/2026.yaml")


def _line(pid, name, pos, team, week, pts):
    return WeeklyLine(player_id=pid, name=name, team=team, pos=pos,
                      week=week, cbs_fpts=float(pts), stats={})


def _rate(pos, per_week, games=4, per_game=None, name=None):
    return {"name": name or "%s %s" % (pos, per_week), "pos": pos,
            "team": "AAA", "total": per_week * 4, "games": games,
            "avail": 4, "per_week": per_week,
            "per_game": per_week if per_game is None else per_game}


def _pool():
    """40 WRs (20.0 down), 10 TEs (15.0 down), 30 RBs (10.0 down), 0.1 apart.

    Floors reserve RB 0-11 and WR 0-11; the 36 places left go to WR 12-39
    (28) and TE 0-7 (8). Best left out: TE 8 at 14.2; best RB left out is RB
    12 at 8.8.
    """
    rates = {}
    for pos, n, top in (("WR", 40, 20.0), ("TE", 10, 15.0), ("RB", 30, 10.0)):
        for i in range(n):
            rates["%s%d" % (pos, i)] = _rate(pos, round(top - 0.1 * i, 2))
    return rates


def test_player_rates_leave_out_the_bye_and_count_a_missed_game_as_zero():
    lines = [_line("1", "Pat Example", "RB", "AAA", 1, 10),
             _line("1", "Pat Example", "RB", "AAA", 3, 6),
             _line("2", "Lee Sample", "WR", "BBB", 1, 4),
             _line("2", "Lee Sample", "WR", "BBB", 9, 50)]  # not covered
    rates = rbflex.player_rates(lines, {"AAA": {2}, "BBB": {9}}, [1, 2, 3, 4])
    pat = rates["1"]
    assert (pat["games"], pat["avail"], pat["total"]) == (2, 3, 16.0)
    assert pat["per_week"] == pytest.approx(16.0 / 3)  # week 4 missed: 0
    assert pat["per_game"] == pytest.approx(8.0)
    lee = rates["2"]
    assert (lee["games"], lee["avail"], lee["total"]) == (1, 4, 4.0)


def test_realized_replacement_uses_the_leagues_floors(lg):
    rep = rbflex.realized_replacement(lg, _pool())
    assert rep["level"] == pytest.approx(14.2)
    assert rep["rb_left"] == pytest.approx(8.8)
    assert rep["wrte_left"] == pytest.approx(14.2)
    assert rep["starters"] == {"RB": 12, "WR": 40, "TE": 8}


def test_realized_replacement_per_game_drops_players_under_min_games(lg):
    rates = _pool()
    rates["one-game"] = _rate("WR", 1.0, games=1, per_game=99.0)
    rep = rbflex.realized_replacement(lg, rates, "per_game", min_games=2)
    assert rep["level"] == pytest.approx(14.2)
    with_him = rbflex.realized_replacement(lg, rates, "per_game")
    assert with_him["level"] == pytest.approx(14.3)


def test_realized_replacement_refuses_a_pool_too_small(lg):
    rates = {str(i): _rate("RB" if i % 2 else "WR", i) for i in range(60)}
    with pytest.raises(ValueError, match="only 60 FLEX players"):
        rbflex.realized_replacement(lg, rates)


def _board_row(name, pos, my, est, pts=80.0, vorp=0.0):
    return {"name": name, "team": "AAA", "pos": pos, "season_points": pts,
            "vorp": vorp, "dollars": my, "est_price": est}


def test_overpaid_rbs_reads_each_model_and_includes_the_edge():
    board = [_board_row("Pat Example", "RB", my=5.0, est=12.0),
             _board_row("Ray Runner", "RB", my=20.0, est=10.0),
             _board_row("Lee Sample", "WR", my=1.0, est=1.0),
             _board_row("Dee Unpriced", "RB", my=1.0, est=1.0)]
    prices = {"pat example": 22.0, "ray runner": 20.0, "lee sample": 30.0}
    est = rbflex.overpaid_rbs(board, prices, "est_price")
    assert [(r["name"], r["over"]) for r in est] == [("Pat Example", 10.0),
                                                     ("Ray Runner", 10.0)]
    my = rbflex.overpaid_rbs(board, prices, "dollars")
    assert [(r["name"], r["over"]) for r in my] == [("Pat Example", 17.0)]


@pytest.mark.parametrize("values, level, want", [
    ([], 5.0, "EMPTY"),
    ([4.0, 4.5, 6.0], 5.0, "FAIL"),      # mean 4.83 below
    ([6.0, 6.0, 4.0], 5.0, "CLEAR"),     # mean above, 2 of 3 above
    ([12.0, 4.0, 4.0], 5.0, "MIXED"),    # mean above, 1 of 3 above
    ([5.0, 5.0], 5.0, "MIXED"),          # mean equal
])
def test_verdict(values, level, want):
    assert rbflex.verdict(values, level) == want


def test_model_flex_replacement():
    board = [_board_row("A", "RB", 1, 1, pts=90.0, vorp=25.4),
             _board_row("B", "WR", 1, 1, pts=70.0, vorp=5.41),
             _board_row("C", "WR", 1, 1, pts=50.0, vorp=0.0),
             _board_row("D", "TQB", 1, 1, pts=300.0, vorp=60.0)]
    assert rbflex.model_flex_replacement(board) == pytest.approx(64.595)
    board.append(_board_row("E", "TE", 1, 1, pts=80.0, vorp=10.0))
    with pytest.raises(ValueError, match="not one level"):
        rbflex.model_flex_replacement(board)


def test_match_rates_by_normalized_name():
    rates = {"1": _rate("RB", 5.0, name="Pat Example Jr."),
             "2": _rate("WR", 5.0, name="Lee Sample"),
             "3": _rate("WR", 5.0, name="Lee Sample"),
             "4": _rate("TQB", 5.0, name="Kim Q")}
    assert rbflex.match_rates("Pat Example", rates)[0]["name"] == \
        "Pat Example Jr."
    assert rbflex.match_rates("Lee Sample", rates) == (None, "ambiguous")
    assert rbflex.match_rates("Kim Q", rates) == (None, "no rows")


def _write_logs(folder, rates_by_pos, weeks, byes=()):
    """Game logs where each player scores `per_week` every covered week."""
    folder.mkdir()
    pid = 1000
    for pos in gamelogs.POSITIONS:
        with open(str(folder / ("%s.csv" % pos)), "w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(gamelogs.COLUMNS)
            for name, pts in rates_by_pos.get(pos, []):
                pid += 1
                for week in weeks:
                    w.writerow([pid, name, "AAA", pos, week, pts]
                               + [0] * len(gamelogs.STAT_COLUMNS))
    with open(str(folder / "byes.csv"), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(("team", "week"))
        for team, week in byes:
            w.writerow((team, week))
    with open(str(folder / "weeks.csv"), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(("week", "unit", "played_rows"))
        for week in weeks:
            w.writerow((week, "2026-01-01-results", 0))


def test_run_end_to_end(lg, tmp_path):
    # Distinct points so no two players tie: 40 WRs, 10 TEs, 30 RBs as in
    # _pool, plus three RBs the room overpaid: two well above the 14.2 bar,
    # one at round-one price below it, one never in the logs.
    by_pos = {"WR": [("WR%d" % i, 20.0 - 0.1 * i) for i in range(40)],
              "TE": [("TE%d" % i, 15.0 - 0.1 * i) for i in range(10)],
              "RB": [("RB%d" % i, 10.0 - 0.1 * i) for i in range(30)]
              + [("Pat Example", 30.0), ("Ray Runner", 25.0),
                 ("Bo Bust", 1.0)]}
    logs = tmp_path / "logs"
    _write_logs(logs, by_pos, [1, 2, 3, 4])
    board = [_board_row("Pat Example", "RB", my=5.0, est=8.0),
             _board_row("Ray Runner", "RB", my=6.0, est=9.0),
             _board_row("Bo Bust", "RB", my=20.0, est=20.0),
             _board_row("Nobody Played", "RB", my=1.0, est=1.0),
             _board_row("WR0", "WR", my=40.0, est=40.0, pts=81.0,
                        vorp=16.4)]
    prices = {"pat example": 20.0, "ray runner": 19.0, "bo bust": 30.0,
              "nobody played": 12.0}
    text = "\n".join(rbflex.run(lg, board, prices, str(logs)))
    assert "weeks covered: 1-4 (4)" in text
    # Pat and Ray take two of the twelve RB floor places, so RB10 is the
    # best RB left out (9.00); the bar is still TE8 at 14.20.
    assert "realized, per available week   14.20   (best RB left out 9.00, " \
        "best WR/TE left out 14.20; starters RB 12 TE 8 WR 40)" in text
    assert "model (board FLEX / 17 games)   3.80" in text
    assert "RBs paid >= $10 over EST$: 4" in text
    assert "RBs paid >= $10 over MY$: 4" in text
    assert "no rows" in text and "round one" in text
    est_block = text.split("over EST$")[1].split("over MY$")[0]
    # every RB in the set: 30, 25, 1 and 0 (no rows) -> mean 14.0, two above
    assert "n=4  mean  14.00" in est_block
    # without round one: 30, 25, 0 -> mean 18.33, above the bar, 2 of 3
    assert "n=3  mean  18.33" in est_block
    assert "-> CLEAR" in est_block


def test_rates_with_a_bye_week(lg, tmp_path):
    logs = tmp_path / "logs"
    _write_logs(logs, {"RB": [("Pat Example", 6.0)]}, [1, 2, 3],
                byes=[("AAA", 2)])
    assert gamelogs.read_byes(str(logs)) == {"AAA": {2}}
    from sffl.weekly import load_weekly
    lines = load_weekly(str(logs / "RB.csv"))
    rates = rbflex.player_rates(lines, gamelogs.read_byes(str(logs)),
                                gamelogs.read_weeks(str(logs)))
    (rec,) = rates.values()
    # he "played" all three rows here, but week 2 is his bye: avail is 2
    assert rec["avail"] == 2
    assert rec["per_week"] == pytest.approx(9.0)
