"""No advice about a player whose game has started (board 13979830).

On Saturday 2026-12-26 the digest advised swapping two kickers who had both
played on Friday. These run `sffl alert` on the committed team page with some
kickoffs moved, at a pinned moment of week 1 (Wed 2026-09-09 to Tue 09-15).
The page has the Patriots (DST, starting) and two backs on the bench on
Wednesday, the 49ers on the bench on Thursday, and Rico Dowdle, who projects
better than the starter Jameson Williams.
"""

import datetime
import itertools
import random
import re
import time

import pytest

from sffl import cli, gameday
from sffl.alert import _start_sit_diff
from sffl.cbs_roster import parse_games
from sffl.league import load_league
from sffl.lineup import (HELD, SHUT, Candidate, best_add_drop, best_lineup,
                         delta, eligible_positions)
from test_cli_alert import (ROSTER_FIXTURE, _icons_rule_out,  # noqa: F401
                            alert_env)

LG = load_league("leagues/sffl/2026.yaml")
WEEK1 = datetime.date(2026, 9, 9)
REAL_CLOCK = cli._eastern_now           # before conftest pins it

SATURDAY = "2026-09-12 15:15"
SWAP = "    Rico Dowdle     Jameson Williams\n"


def _at(text):
    return datetime.datetime.strptime(text, "%Y-%m-%d %H:%M")


def _page(env, week=1, year=2026, **times):
    """The team page with these players' game-time lines replaced (None drops
    the line). Names use "_" for a space."""
    with open(ROSTER_FIXTURE) as fh:
        lines = fh.read().replace(
            "YEAR\n2026\nWEEK\n1\n", "YEAR\n%d\nWEEK\n%d\n" % (year, week)
        ).split("\n")
    for name, when in times.items():
        i = next(i for i, x in enumerate(lines)
                 if "\t%s " % name.replace("_", " ") in x)
        assert "DT" in lines[i + 1]
        lines[i + 1:i + 2] = [] if when is None else [when]
    path = env.tmp / "moved.txt"
    path.write_text("\n".join(lines))
    env.set_roster(path)
    return str(path)


def _clears(env, date):
    """The committed projections pages, with free agents clearing on `date`."""
    for group, name in (("RB-WR-TE", "tab_rbwrte"), ("TQB", "tqb"),
                        ("K", "k"), ("DST", "dst")):
        with open("tests/fixtures/cbs_weekly_%s.txt" % name) as fh:
            text = fh.read()
        path = env.tmp / (group + "-clears.txt")
        path.write_text(text.replace("W (9/9)", "W (%s)" % date))
        env.set_projections(path, group)


@pytest.fixture
def digest(alert_env, capsys, monkeypatch):
    """run(now, *flags, kind=..., page_week=..., **kickoffs) -> the text."""
    def run(now, *extra, kind="sunday", page_week=1, page_year=2026, **times):
        monkeypatch.setattr("sffl.cli._eastern_now", lambda: _at(now))
        _page(alert_env, page_week, page_year, **times)
        _code, out = alert_env.run(capsys, "--kind", kind, "--week1",
                                   "2026-09-09", "--no-trade", *extra)
        assert alert_env.job_calls[-1]["body"] in out       # always sent
        return out
    run.env = alert_env
    return run


def _block(out, start, end="\n\n"):
    return out[out.index(start):].split(end)[0]


# --- the bug ----------------------------------------------------------------

def test_two_players_who_have_played_are_not_swapped(digest):
    played = dict(Rico_Dowdle="Fri 4:30pm EDT", Jameson_Williams="Fri 1:00pm EDT")
    assert SWAP in digest("2026-09-11 11:45", **played)     # both still to play
    out = digest(SATURDAY, **played)
    assert SWAP not in out
    assert "no changes to make among the players" in out
    assert ("LOCKED, can't be moved: Jameson Williams, Patriots (starting); "
            "49ers, Rico Dowdle, TreVeyon Henderson, Rhamondre Stevenson "
            "(bench). Their points are still projections.\n" in out)
    lineup = _block(out, "BEST LINEUP YOU CAN STILL SET")
    assert re.search(r"FLEX\d  Jameson Williams +3\.50   locked\n", lineup)
    assert re.search(r"RB +Rico Dowdle +4\.00  locked", _block(out, "BENCH"))


@pytest.mark.parametrize("who", ["Rico_Dowdle", "Jameson_Williams"])
def test_one_played_side_is_enough_to_stop_the_swap(digest, who):
    out = digest(SATURDAY, **{who: "Fri 1:00pm EDT"})
    assert SWAP not in out and "no changes to make" in out


def test_on_sunday_the_early_game_in_europe_is_locked(digest):
    out = digest("2026-09-13 11:45", Rico_Dowdle="Sun 9:30am EDT")
    assert SWAP not in out
    assert SWAP in digest("2026-09-13 11:45")


@pytest.mark.parametrize("now,swap", [("2026-09-14 20:09", True),
                                      ("2026-09-14 20:10", False),
                                      ("2026-09-15 09:00", False)])
def test_monday_night_locks_five_minutes_before_its_kickoff(digest, now, swap):
    out = digest(now, Rico_Dowdle="Mon 8:15pm EDT",
                 Jameson_Williams="Mon 8:15pm EDT")
    assert (SWAP in out) == swap


def test_a_tuesday_digest_is_about_a_week_with_no_game_played(digest):
    # Tuesday's page shows the coming week, so Wednesday's kickoff is ahead.
    out = digest("2026-09-15 16:45", kind="tuesday", page_week=2)
    assert SWAP in out
    assert "LOCKED" not in out and "Couldn't" not in out


def test_a_player_on_a_bye_can_still_be_moved():
    games = [("NE", gameday.BYE, None)]
    locks = gameday.read_locks(games, (2026, 1), 1, 2026, WEEK1, _at(SATURDAY))
    assert locks.problem is None and locks.locked("NE") is False


# --- when it can't tell -----------------------------------------------------

@pytest.mark.parametrize("line", [None, "TBD", "Fri 1:00pm PDT", "Final 24-10"])
def test_one_unreadable_kickoff_is_named_and_he_is_not_moved(digest, line):
    out = digest(SATURDAY, Rico_Dowdle=line)
    assert ("Couldn't read the kickoff for Rico Dowdle, so no move is "
            "suggested. Check on CBS.\n" in out)
    assert SWAP not in out
    assert "Patriots (starting)" in out         # the others are still locked


@pytest.mark.parametrize("kw,why", [
    (dict(page_week=16), "the team page shows week 16 of 2026, not week 1"),
    (dict(page_year=2025), "the team page shows week 1 of 2025, not week 1"),
])
def test_a_page_of_another_week_locks_nobody_and_says_so(digest, kw, why):
    out = digest(SATURDAY, Rico_Dowdle="Fri 1:00pm EDT", **kw)
    assert "Couldn't tell which games have started (%s), so no moves" % why in out
    assert SWAP not in out and "LOCKED" not in out


def test_a_run_without_the_week1_date_takes_it_from_the_league_file(
        alert_env, capsys, monkeypatch):
    monkeypatch.setattr("sffl.cli._eastern_now", lambda: _at(SATURDAY))
    _code, out = alert_env.run(capsys)
    assert "LOCKED, can't be moved: Patriots (starting)" in out

    def without(path):
        lg = load_league(path)
        lg.week1 = None
        return lg
    monkeypatch.setattr("sffl.league.load_league", without)
    _code, out = alert_env.run(capsys)
    assert ("started (the season's week-1 date is missing or can't be read), "
            "so no moves" in out)
    assert SWAP not in out


@pytest.mark.parametrize("broken", ["sffl.cbs_roster.parse_games",
                                    "sffl.gameday.read_locks",
                                    "sffl.cli._eastern_now"])
def test_a_crash_in_the_lock_code_costs_the_moves(digest, monkeypatch, broken):
    def crash(*_a, **_k):
        raise KeyError("x")
    good = digest(SATURDAY)
    monkeypatch.setattr(broken, crash)
    # Not through `digest`, which would pin the clock again.
    env = digest.env
    code = cli.main(["alert", "--kind", "sunday", "--week", "1", "--week1",
                     "2026-09-09", "--dry-run", "--out-dir", str(env.tmp),
                     "--profile-dir", str(env.tmp)])
    assert code == 0
    out = env.job_calls[-1]["body"]
    assert "LOCKED" in good and "LOCKED" not in out
    why = ("the clock can't be used" if broken.endswith("_eastern_now")
           else "reading the kickoffs failed")
    assert "(%s: KeyError), so no moves" % why in out
    assert "BEST LINEUP IF NO GAME HAS STARTED" in out and SWAP not in out


def test_no_kickoff_at_all_is_one_line_not_thirteen_names():
    locks = gameday.read_locks([("NE", "SEA", None)], (2026, 1), 1, 2026,
                               WEEK1, _at(SATURDAY))
    assert locks.problem == "no kickoff time could be read on the team page"
    assert locks.locked("NE") is None


# --- pickups and drops ------------------------------------------------------

def test_a_pickup_whose_game_has_started_is_not_offered(digest):
    # Harold Fannin's Browns play the Jaguars; nobody on this team does.
    friday = "2026-09-11 16:45"
    _clears(digest.env, "9/12")
    out = _block(digest(friday, kind="friday"), "WAIVER TARGETS")
    assert "ADD  Harold Fannin Jr." in out
    # The same week with one of Jeff's players in that game, on Thursday.
    path = _page(digest.env, Rico_Dowdle="Thurs 8:15pm EDT")
    text = open(path).read()
    assert "Rico Dowdle RB • PIT\tATL\t" in text
    with open(path, "w") as fh:
        fh.write(text.replace("Rico Dowdle RB • PIT\tATL\t",
                              "Rico Dowdle RB • PIT\t@CLE\t"))
    digest.env.job_calls.clear()
    cli.main(["alert", "--kind", "friday", "--week", "1", "--week1",
              "2026-09-09", "--dry-run", "--no-trade", "--out-dir",
              str(digest.env.tmp), "--profile-dir", str(digest.env.tmp)])
    out = digest.env.job_calls[0]["body"]
    assert "WAIVER TARGETS" in out and "Fannin" not in out


def test_a_locked_starter_nobody_scored_still_holds_his_place(digest):
    # The fixture pages have no projection for the Patriots, so the digest
    # wanted another defense for a slot CBS will not open.
    _clears(digest.env, "9/11")
    before = digest("2026-09-09 11:45", kind="friday")
    after = digest("2026-09-10 16:45", kind="friday")
    assert "ADD  Dolphins" in before and "ADD  Dolphins" not in after
    assert re.search(r"  DST +Patriots +--   locked\n", after)
    assert "DST    -- UNFILLED" not in after


def c(name, pos, points, lock="", positions=()):
    return Candidate(name, pos, float(points), "", positions, lock)


def test_a_locked_player_is_never_the_drop():
    roster = [c("p%d" % i, pos, 10 - i * .1) for i, pos in enumerate(
        ["TQB", "RB", "WR", "WR", "TE", "TE", "K", "DST"])]
    bench = [c("b%d" % i, "RB", 1 + i) for i in range(5)]
    new = c("new", "WR", 20)
    assert best_add_drop(LG, roster + bench, new)[0].name == "b0"
    shut = [bench[0]._replace(lock=SHUT)] + bench[1:]
    assert best_add_drop(LG, roster + shut, new)[0].name == "b1"
    everyone = [x._replace(lock=HELD) for x in roster] + [
        x._replace(lock=SHUT) for x in bench]
    assert best_add_drop(LG, everyone, new) == (None, None)
    assert best_add_drop(LG, everyone[:-1], new) == (None, 0.0)   # open spot


# --- the lineup -------------------------------------------------------------

def _legal(players):
    """Can these players fill the league's slots, one each?"""
    slots = [e for _s, e in LG.lineup]

    def place(i, free):
        if i == len(players):
            return True
        return any(set(eligible_positions(players[i])) & set(slots[j])
                   and place(i + 1, free - {j}) for j in free)
    return place(0, frozenset(range(len(slots))))


def test_the_best_reachable_lineup_matches_brute_force():
    rng = random.Random(1226)
    for n in range(60):
        pool = [c("q%d" % i, p, rng.randint(-3, 25), positions=(
                    ("RB", "WR") if p == "RB" and n % 3 == 0 and i % 2 else ()))
                for i, p in enumerate(
                    ["TQB", "TQB", "K", "K", "DST", "RB", "RB", "RB", "WR",
                     "WR", "WR", "TE", "TE"])]
        lineups = [s for s in itertools.combinations(range(13), 8)
                   if _legal([pool[i] for i in s])]
        now = set(rng.choice(lineups))                  # what CBS has set
        locked = set(i for i in range(13) if rng.random() < rng.random())
        reachable = [s for s in lineups if set(s) & locked == now & locked]
        want = max(sum(pool[i].points for i in s) for s in reachable)
        got = best_lineup(LG, [
            x._replace(lock="" if i not in locked else
                       HELD if i in now else SHUT)
            for i, x in enumerate(pool)])
        assert got.total == pytest.approx(want)
        names = [x.name for _s, x in got.slots]
        assert all(pool[i].name in names for i in now & locked)
        assert not any(pool[i].name in names for i in locked - now)


def test_the_gain_of_a_pickup_counts_only_the_slots_still_open():
    roster = [c("k", "K", 2, HELD), c("d", "DST", 5), c("q", "TQB", 15)]
    assert delta(LG, roster, c("k2", "K", 9)) == 0.0
    assert delta(LG, roster, c("d2", "DST", 9)) == 4.0


def test_the_diff_leaves_locked_players_out_under_either_spelling():
    result = best_lineup(LG, [c("JaMarr Chase", "WR", 9, HELD)])
    current = [("Ja'Marr Chase", "WR", "")]
    assert _start_sit_diff(result, current, [], [],
                           {("Ja'Marr Chase", "WR", "")}) == ([], [])


# --- a locked starter who is out, and an open slot --------------------------

def test_a_locked_starter_who_is_out_is_nothing_left_to_fix(
        digest, monkeypatch):
    _icons_rule_out(digest.env, monkeypatch, "Jameson Williams")
    flags = ("--cbs-designations",)
    digest("2026-09-11 11:45", *flags, kind="friday",
           Jameson_Williams="Fri 1:00pm EDT")
    assert digest.env.job_calls[-1]["kind"] == "lineup-fix"
    out = digest("2026-09-11 16:45", *flags, kind="friday",
                 Jameson_Williams="Fri 1:00pm EDT")
    assert digest.env.job_calls[-1]["kind"] == "friday"
    assert "EXCLUDED" not in out
    assert re.search(r"Jameson Williams +0\.00   locked \(", out)


def test_an_open_slot_the_bench_cannot_fill_any_more_says_so():
    from sffl.alert import BoardRow, Locked, compose
    result = best_lineup(LG, [c("d", "DST", 5, HELD), c("k", "K", 5, SHUT)])
    kw = dict(starters_set=(1, 2), current_starters=[("d", "DST", "")],
              locked=Locked(keys={("d", "DST", ""), ("k", "K", "")}))
    gone = "Nobody on your bench can still fill it: only a pickup can."
    assert gone in compose("sunday", 0, [], result, [], **kw)
    # A reserve with no projection might still fill it.
    unscored = BoardRow("w", "WR", "", None, "", "projection-missing", False)
    assert gone not in compose("sunday", 0, [], result, [],
                               roster_board=[unscored], **kw)
    out = compose("sunday", 0, [], best_lineup(LG, [c("d", "DST", 5, HELD),
                                                    c("k", "K", 5)]),
                  [], starters_set=(1, 2), locked=Locked(
                      keys={("d", "DST", "")}))
    assert "Set the lineup on CBS before kickoff" in out


# --- the page and the clock -------------------------------------------------

def test_every_row_of_the_committed_page_gets_its_own_kickoff():
    games = parse_games(ROSTER_FIXTURE)
    assert len(games) == 13
    opponent, kickoff = games[("Patriots", "DST", "NE")]
    assert opponent == "SEA"
    assert kickoff == gameday.Kickoff(2, datetime.time(20, 20))
    assert games[("49ers", "TQB", "SF")][1].weekday == 3


def test_a_missing_time_is_never_the_next_players(tmp_path):
    path = tmp_path / "p.txt"
    path.write_text("\tWR\tPat One WR • SEA\t@MIA\t\n"
                    "\tWR\tPat Two WR • LAC\tBYE\t\t7\t\t---\n"
                    "\tK\tPat Three K • DEN\tBUF\t\n"
                    "Fri 4:30pm EST\nid=9\t\t10\t53\nRESERVES\n")
    assert [g[1] and g[1].weekday for g in parse_games(str(path)).values()] \
        == [None, None, 4]


def test_a_kickoff_covers_both_teams_and_two_that_disagree_cover_none():
    fri, sat = (gameday.Kickoff(d, datetime.time(13, 0)) for d in (4, 5))

    def locks(*games):
        return gameday.read_locks(games, (2026, 1), 1, 2026, WEEK1,
                                  _at("2026-09-12 09:00"))
    one = locks(("DEN", "BUF", fri), ("SF", "KC", sat))
    assert [one.locked(t) for t in ("DEN", "BUF", "SF", "KC", "GB")] == [
        True, True, False, False, None]
    two = locks(("DEN", "BUF", fri), ("DEN", "BUF", sat), ("SF", "KC", sat))
    assert two.locked("DEN") is None and two.locked("SF") is False


def test_the_date_comes_from_the_week_not_from_todays_weekday():
    # Week 16: Friday is Christmas. A page saved on Thursday and read on
    # Saturday, or on Tuesday before the next week's page, gives one answer.
    def friday_game(now):
        return gameday.read_locks(
            [("DEN", "BUF", gameday.Kickoff(4, datetime.time(16, 30)))],
            (2026, 16), 16, 2026, WEEK1, _at(now)).locked("DEN")
    assert [friday_game(t) for t in (
        "2026-12-22 16:45", "2026-12-24 09:00", "2026-12-25 16:24",
        "2026-12-25 16:25", "2026-12-26 15:15", "2026-12-29 09:00")] == [
        False, False, False, True, True, True]


@pytest.mark.parametrize("zone", ["Asia/Tokyo", "America/Los_Angeles"])
def test_the_clock_is_eastern_wherever_the_mini_thinks_it_is(monkeypatch, zone):
    monkeypatch.setenv("TZ", zone)
    time.tzset()
    try:
        behind = datetime.datetime.utcnow() - REAL_CLOCK()
    finally:
        monkeypatch.undo()
        time.tzset()
    assert round(behind.total_seconds() / 3600, 2) in (4, 5)
