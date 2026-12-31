"""Nothing suggested may involve a player whose game has started, or a claim that
clears after the player's game (boards 05240972, 9ae5fd76, 2b5f9864).

The week is made up: tests/made_up_week.py. test_played_games.py has the first
half of this story, on the committed team page.
"""

import datetime
import os
import random
import re
import zoneinfo

import pytest

import made_up_week as wk
from made_up_week import at
from sffl import cbs_weekly, cli, gameday
from sffl.league import load_league
from sffl.lineup import HELD, SHUT, Candidate, best_add_drop, rank_adds
from sffl.lineup_write import LineupSlot
from test_cli_alert import alert_env  # noqa: F401

LG = load_league("leagues/sffl/2026.yaml")
PARSE = cbs_weekly.parse

TUESDAY, THURSDAY, FRIDAY, SATURDAY, SUNDAY, MONDAY = (
    "06 16:45", "08 21:00", "09 16:45", "10 15:15", "11 11:45", "12 21:00")


def _scored(monkeypatch, statuses=None):
    """The made-up points, and CBS's designations ({name: "O"})."""
    def parse(*a, **k):
        rows = PARSE(*a, **k)
        for p in rows:
            p.status = (statuses or {}).get(p.name, p.status)
        return rows
    monkeypatch.setattr("sffl.cbs_weekly.parse", parse)
    monkeypatch.setattr("sffl.pool.score_week",
                        lambda _lg, p, _curves=None: float(wk.POINTS[p.name]))


@pytest.fixture
def digest(alert_env, capsys, monkeypatch):
    """run(now, kind) -> the digest of the made-up week at that moment."""
    news = alert_env.tmp / "injuries.json"

    def run(now, kind="friday", tags=None, statuses=None, flags=(), **page):
        now = at(now)
        news.write_text('{"report": [], "intel": []}')
        _scored(monkeypatch, statuses)
        monkeypatch.setattr("sffl.cli._eastern_now", lambda: now)
        path = alert_env.tmp / "team.txt"
        path.write_text(wk.team_page(**page))
        alert_env.set_roster(path)
        for group, text in wk.projection_pages(
                now, page.get("games", wk.GAMES), tags).items():
            path = alert_env.tmp / ("%s-made-up.txt" % group)
            path.write_text(text)
            alert_env.set_projections(path, group)
        week = wk.WEEK - (kind == "tuesday")
        _code, out = alert_env.run(capsys, "--kind", kind, "--week", str(week),
                                   "--week1", "2026-09-09", "--no-trade",
                                   "--injuries", str(news), *flags)
        assert alert_env.job_calls[-1]["body"] in out       # always sent
        return alert_env.job_calls[-1]["body"]
    run.env = alert_env
    return run


def _adds(out):
    return re.findall(r"ADD  (\w+(?: \w+)?)", out)


def _starts(out):
    block = out[out.index("START / SIT"):].split("\n\n")[0]
    return [line[4:19].strip() for line in block.split("\n")[2:]]


# --- one free agent ---------------------------------------------------------

def _locks(now, games=(), week=wk.WEEK, shown=None, week1=wk.WEEK1):
    return gameday.read_locks(games, shown or (2026, week), week, 2026, week1,
                              now)


@pytest.mark.parametrize("now,reachable", [
    (TUESDAY, ["CHI", "CIN", "LAC", "CAR", "BUF"]),
    (THURSDAY, ["CIN", "LAC", "CAR", "BUF"]),
    (FRIDAY, ["CIN", "LAC", "CAR", "BUF"]),
    (SATURDAY, ["LAC", "CAR", "BUF"]),
    (SUNDAY, []),                       # the next claims run is on Tuesday
    (MONDAY, [])])
def test_a_free_agent_is_worth_a_claim_only_if_he_clears_before_his_game(
        now, reachable):
    # Not one of these teams is on the team page: the tag alone says it.
    now = at(now)
    locks = _locks(now, [("PHI", "HOU", gameday.Kickoff(
        3, datetime.time(20, 15)))])
    assert [t for t in ("CHI", "CIN", "LAC", "CAR", "BUF")
            if locks.in_time(t, wk.page_tag(t, now))] == reachable


def test_a_known_kickoff_overrules_a_tag_that_clears_too_late_for_it():
    saturday = gameday.Kickoff(5, datetime.time(16, 30))
    locks = _locks(at(FRIDAY), [("IND", "CIN", saturday)])
    assert locks.in_time("CIN", "W (10/10)") is True    # that very morning
    assert locks.in_time("CIN", "W (10/11)") is False


@pytest.mark.parametrize("tag", ["W", "", "FA", "W (soon)", "W (13/45)",
                                 "W (10/9)", "W (10/2)"])     # today, last week
def test_a_missing_or_stale_tag_is_unknown_never_in_time(tag):
    locks = _locks(at(FRIDAY), [("PHI", "HOU", gameday.Kickoff(
        3, datetime.time(20, 15)))])
    assert locks.in_time("CAR", tag) is None
    assert locks.in_time("PHI", tag) is False           # known to have played


def test_a_true_free_agent_needs_only_a_game_still_ahead():
    sunday = gameday.Kickoff(6, datetime.time(13, 0))
    locks = _locks(at(FRIDAY), [("MIA", "LAC", sunday)])
    assert locks.in_time("LAC", "FA") is True
    assert locks.in_time("LAC", "W") is None            # clears, but when?


def test_before_the_week_starts_nobody_has_played():
    locks = _locks(at(TUESDAY), shown=(2026, 4))
    assert locks.problem is None and locks.locked("CAR") is False
    assert locks.in_time("CAR", "W") is True
    # CBS already says so when a claim would come after his Thursday game.
    assert locks.in_time("CHI", "W (10/14)") is False


def test_the_tag_needs_the_date_of_week_one_and_nothing_else_of_the_page():
    for kw in (dict(week1=None), dict(week1=datetime.date(2025, 9, 3))):
        locks = _locks(at(FRIDAY), **kw)
        assert locks.problem and locks.in_time("CAR", "W (10/10)") is None
        assert locks.locked("CAR") is None


@pytest.mark.parametrize("tag,ok", [("W (1/2)", True), ("W (1/6)", False),
                                    ("W (12/31)", None)])
def test_a_tag_in_january_is_read_across_the_new_year(tag, ok):
    locks = _locks(datetime.datetime(2027, 1, 1, 16, 45), week=17)
    assert locks.in_time("CAR", tag) is ok


# --- the digest: pickups ----------------------------------------------------

def test_friday_offers_only_pickups_who_can_still_play_for_him(digest):
    out = digest(FRIDAY)
    assert _adds(out) == ["Lee Larch", "Max Maple", "Ned Nutmeg"]
    assert "Kit Katsura" not in out             # played on Thursday
    assert "Kickoff not known" not in out and "check on CBS" not in out


def test_on_saturday_that_days_game_is_out_of_reach_too(digest):
    # He plays at 16:30; the next claims run that night.
    assert _adds(digest(SATURDAY)) == ["Max Maple", "Ned Nutmeg", "Bills"]


def test_tuesday_still_offers_thursdays_players(digest):
    assert _adds(digest(TUESDAY, "tuesday")) == [
        "Kit Katsura", "Lee Larch", "Max Maple"]


def test_a_claim_that_clears_after_his_game_is_left_out(digest):
    out = digest(FRIDAY, tags={"Lee Larch": "W (10/11)"})   # plays Saturday
    assert _adds(out) == ["Max Maple", "Ned Nutmeg", "Bills"]


def test_with_everybody_out_of_reach_the_digest_says_that(digest):
    tags = dict((name, "W (10/14)") for name, _pos, _team in wk.FREE)
    out = digest(FRIDAY, tags=tags)
    assert ("WAIVER TARGETS: no free agent would improve this\n"
            "  week's lineup and clear before his game.\n" in out)


@pytest.mark.parametrize("tag", ["W", "W (10/2)"])
def test_a_pickup_that_cannot_be_checked_is_named_not_offered(digest, tag):
    out = digest(FRIDAY, tags={"Ned Nutmeg": tag})
    assert _adds(out) == ["Lee Larch", "Max Maple", "Bills"]
    assert ("  Left out, as CBS didn't say if he clears in time: Ned Nutmeg\n"
            in out)
    # One who would not make the list is not worth a line.
    out = digest(FRIDAY, tags={"Bills": tag})
    assert _adds(out) == ["Lee Larch", "Max Maple", "Ned Nutmeg"]
    assert "Left out" not in out


def test_no_tag_can_be_read_at_all(digest):
    tags = dict((name, "W") for name, _pos, _team in wk.FREE)
    out = digest(FRIDAY, tags=tags)
    assert _adds(out) == []
    assert ("WAIVER TARGETS: none that could be checked.\n"
            "  Left out, as CBS didn't say if they clear in time: Kit Katsura, "
            "Lee Larch, Max Maple and more\n" in out)


# --- the digest: his own players --------------------------------------------

def test_the_week_locks_day_by_day(digest):
    # Jon Juniper (Sunday) outscores Ben Birch, who played on Thursday, and
    # Ike Ivy (Sunday) outscores Fay Fir, who plays on Saturday.
    moves = dict((now, _starts(digest(now, "sunday"))) for now in (
        THURSDAY, FRIDAY, SATURDAY, SUNDAY, MONDAY)
        if "no changes" not in digest(now, "sunday"))
    assert moves == {THURSDAY: ["Ike Ivy"], FRIDAY: ["Ike Ivy"],
                     SATURDAY: ["Ike Ivy"]}
    assert _starts(digest(TUESDAY, "tuesday")) == ["Ike Ivy", "Jon Juniper"]


def test_a_postponed_game_follows_the_page(digest):
    # The Broncos were due on Saturday; the page now says Monday night.
    out = digest(SUNDAY, "sunday")
    locked = [line for line in out.split("\n") if line.startswith("LOCKED")]
    assert "Fay Fir" in locked[0] and "Broncos" not in locked[0]
    assert "Broncos" in digest(MONDAY, "sunday").split("LOCKED")[1][:120]


@pytest.mark.parametrize("line", [None, "PPD", "TBD"])
def test_a_kickoff_that_cannot_be_read_is_not_taken_as_not_started(
        digest, line):
    # The starter in the best swap, and the teammate's opponent who would
    # otherwise give his kickoff: both are left where they are.
    out = digest(FRIDAY, kickoffs={"Fay Fir": line, "Abe Alder": line})
    assert ("Couldn't read the kickoff for Abe Alder, Fay Fir, so no move is "
            "suggested. Check on CBS.\n" in out)
    assert "no changes to make" in out
    assert re.search(r"  K +Fay Fir +6\.00   kickoff not known\n", out)
    # And the reserve in it.
    out = digest(FRIDAY, kickoffs={"Ike Ivy": line, "Jon Juniper": line})
    assert "no changes to make" in out
    assert re.search(r"  K +Ike Ivy +8\.00  kickoff not known", out)


def test_the_opponents_kickoff_is_his_too(digest):
    out = digest(FRIDAY, kickoffs={"Fay Fir": None})        # IND at CIN
    assert "Couldn't" not in out and _starts(out) == ["Ike Ivy"]


def test_one_with_an_unreadable_kickoff_is_never_the_drop(digest):
    # Hal Hickory, on a bye, is the cheapest drop, then Gus Gum.
    games = dict(wk.GAMES, SEA=("LAR", None))
    assert "DROP Hal Hickory" in digest(FRIDAY)
    out = digest(FRIDAY, games=games)
    assert "DROP Hal Hickory" not in out and "DROP Gus Gum" in out


def test_an_unreadable_kickoff_never_hides_a_starter_who_is_out(digest):
    out = digest(FRIDAY, kickoffs={"Broncos": None}, statuses={"Broncos": "O"})
    assert "Couldn't read the kickoff for Broncos [Out], so no move" in out
    assert digest.env.job_calls[-1]["kind"] == "lineup-fix"


def test_an_open_slot_is_not_called_hopeless_over_an_unreadable_kickoff(digest):
    starters = [s for s in wk.STARTERS if s[1] != "K"]
    out = digest(FRIDAY, starters=starters,
                 kickoffs={"Ike Ivy": None, "Jon Juniper": None})
    assert "Couldn't read the kickoff for Ike Ivy" in out
    assert "1 STARTING SLOT OPEN" in out
    assert "only a pickup can" not in out


@pytest.mark.parametrize("page,why", [
    (dict(week=4), "the team page shows week 4 of 2026, not week 5"),
    (dict(kickoffs=dict((n, None) for n, _p, _t in wk.STARTERS + wk.BENCH),
          games=dict(wk.GAMES, SEA=("LAR", None))),
     "no kickoff time could be read on the team page"),
])
def test_when_no_kickoff_can_be_trusted_no_move_is_suggested(digest, page, why):
    out = digest(FRIDAY, **page)
    assert ("Couldn't tell which games have started (%s), so no moves or "
            "pickups are suggested. Check on CBS before you move anyone.\n"
            % why) in out
    assert "START / SIT" not in out and "WAIVER TARGETS" not in out
    assert "BEST LINEUP IF NO GAME HAS STARTED (" in out    # still useful


@pytest.mark.parametrize("page,unchecked,changes", [
    ({}, False, 1), (dict(week=4), True, 0),
    (dict(kickoffs={"Broncos": None}), True, 1)])
def test_the_overview_line_agrees_with_the_digest(
        digest, monkeypatch, page, unchecked, changes):
    calls = []
    monkeypatch.setattr("sffl.outside.after_alert", lambda *a, **k: calls.append(
        (k["unchecked"], k["changes"]())))
    for stem in ("team",) + tuple(g + "-made-up" for g in (
            "RB-WR-TE", "TQB", "K", "DST")):
        (digest.env.tmp / (stem + ".icons.json")).write_text(
            '{"rows_scanned": 10, "icons": {}}')
    digest(FRIDAY, flags=("--cbs-designations",), **page)
    assert calls == [(unchecked, changes)]


def test_tuesdays_advice_needs_no_kickoff(digest):
    out = digest(TUESDAY, "tuesday", week=4)
    assert "Couldn't" not in out and len(_adds(out)) == 3
    assert _starts(out) == ["Ike Ivy", "Jon Juniper"]


def test_the_profile_holds_the_same_week_one_date_as_the_job():
    with open("ops/run_alert.sh") as fh:
        assert 'WEEK1="%s"\n' % LG.week1.isoformat() in fh.read()
    assert LG.week1 == wk.WEEK1


# --- the commands run by hand ------------------------------------------------

@pytest.fixture
def saved(tmp_path, monkeypatch, capsys):
    """setup(now, **page) -> the arguments naming the saved projection pages."""
    def setup(now, tags=None, statuses=None, saved_at=None, **page):
        now, when = at(now), at(saved_at or now).replace(
            tzinfo=zoneinfo.ZoneInfo("America/New_York")).timestamp()
        _scored(monkeypatch, statuses)
        monkeypatch.setattr("sffl.cli._eastern_now", lambda: now)
        setup.page = wk.team_page(**page)
        (tmp_path / "team.txt").write_text(setup.page)
        os.utime(str(tmp_path / "team.txt"), (when, when))
        for name, players in (("mine", wk.STARTERS + wk.BENCH),
                              ("current", wk.STARTERS)):
            (tmp_path / name).write_text("\n".join(p[0] for p in players))
        argv = ["--week", str(wk.WEEK)]
        for group, text in wk.projection_pages(
                now, page.get("games", wk.GAMES), tags).items():
            (tmp_path / group).write_text(text)
            argv += ["--projections" + {"RB-WR-TE": ""}.get(
                group, "-" + group.lower()), str(tmp_path / group)]
        return argv
    setup.tmp = tmp_path
    return setup


@pytest.fixture
def week(saved, capsys):
    """run(now, *flags) -> what `sffl week` prints for the made-up week."""
    def run(now, *flags, page="team.txt", current=True, **kw):
        argv = saved(now, **kw)
        flags = flags or ("--waivers", "--start-sit")
        if current:
            flags += ("--current", str(saved.tmp / "current"))
        assert cli.main(["week", "--roster", str(saved.tmp / "mine"),
                         "--team-page", str(saved.tmp / page)]
                        + argv + list(flags)) == 0
        return capsys.readouterr().out
    return run


def _week_adds(out):
    return re.findall(r"^    \d+\.\d\d +\w+ +(\w+(?: \w+)?) \(", out, re.M)


def _week_moves(out):
    return re.findall(r"^    (\w+ \w+) +(\w+ \w+)$",
                      out[out.index("START           SIT"):], re.M)


def test_week_gives_the_digests_advice(week):
    out = week(FRIDAY)
    assert _week_adds(out) == ["Lee Larch", "Max Maple", "Ned Nutmeg", "Bills"]
    assert "Kit Katsura" not in out
    assert "  1 more left out: they play before a claim would clear" in out
    assert _week_moves(out) == [("Ike Ivy", "Fay Fir")]
    assert "LOCKED, can't be moved: Eagles, Ben Birch (starting)." in out
    assert "best lineup you can still set: 66.00 pts" in out
    assert re.search(r"FLEX\d  Ben Birch   locked\n", out)


def test_week_before_the_first_game_is_as_it_was(week):
    # Tuesday: the saved page is last week's, or there is none.
    out = week(TUESDAY, week=4)
    assert out == week(TUESDAY, page="none")
    assert "LOCKED" not in out and "Couldn't" not in out
    assert "team page" not in out and "left out" not in out
    assert "best legal lineup: 66.50 pts" in out
    assert _week_adds(out)[0] == "Kit Katsura"


@pytest.mark.parametrize("kw,why", [
    (dict(page="none"), "there is no saved team page at "),
    (dict(week=4), "the team page shows week 4 of 2026, not week 5")])
def test_week_without_kickoffs_suggests_no_move(week, kw, why):
    out = week(FRIDAY, **kw)
    assert "Couldn't tell which games have started (" + why in out
    assert "so no moves or pickups are suggested" in out
    assert "WAIVER TARGETS" not in out and "START  " not in out
    assert "best lineup if no game has started: " in out


def _broken(*_a, **_k):
    raise zoneinfo.ZoneInfoNotFoundError("a made-up time zone")


CLOCK = "the clock can't be used: ZoneInfoNotFoundError"
BAD_DATE = "the season's week-1 date is missing or can't be read"


def _profile(tmp_path, week1):
    """The league profile with its week-1 line written as `week1`."""
    with open("leagues/sffl/2026.yaml") as fh:
        text, n = re.subn(r"(?m)^week1:.*$", week1, fh.read())
    assert n == 1
    (tmp_path / "league.yaml").write_text(text)
    return str(tmp_path / "league.yaml")


@pytest.mark.parametrize("now", [TUESDAY, FRIDAY])
@pytest.mark.parametrize("line,why", [
    ('week1: "2026-09-09"', BAD_DATE), ("week1: 20260909", BAD_DATE),
    ("week1: soon", BAD_DATE), ("week1: [2026, 9, 9]", BAD_DATE),
    ("week1: 2026-09-09 13:00:00", BAD_DATE), ("", BAD_DATE),
    ("week1: 2025-09-03", "the week-1 date is from another season"),
    ("week1: 0001-01-01", "the week-1 date is from another season")])
def test_week_without_a_usable_week_one_date_still_gives_a_lineup(
        week, tmp_path, now, line, why):
    # The free agents' tags are still read, and nothing may fall over there.
    for flags in ((), ("--waivers",), ("--start-sit",)):
        out = week(now, "--league", _profile(tmp_path, line), *flags)
        assert "Couldn't tell which games have started (%s), so no moves or " \
            "pickups are suggested. Check on CBS" % why in out
        assert "best lineup if no game has started: 66.50 pts" in out
        assert "WAIVER TARGETS" not in out and "START  " not in out


@pytest.mark.parametrize("broken,why", [
    ("sffl.cli._eastern_now", CLOCK),
    ("sffl.gameday.read_locks",
     "reading the kickoffs failed: ZoneInfoNotFoundError")])
def test_week_without_a_usable_clock_still_gives_a_lineup(
        week, saved, monkeypatch, capsys, broken, why):
    week(FRIDAY)
    argv = saved(FRIDAY)
    monkeypatch.setattr(broken, _broken)            # `saved` pinned the clock
    assert cli.main(["week", "--roster", str(saved.tmp / "mine"),
                     "--team-page", str(saved.tmp / "team.txt")] + argv) == 0
    out = capsys.readouterr().out
    assert "Couldn't tell which games have started (%s), so no moves" % why \
        in out
    assert "best lineup if no game has started: 66.50 pts" in out
    assert "WAIVER TARGETS" not in out


def test_week_takes_the_starters_from_the_page_without_a_current_file(week):
    out = week(FRIDAY, current=False)
    assert "Eagles, Ben Birch (starting)" in out
    assert "printing the optimum only" in out
    # A lineup changed on CBS since then isn't seen, so it says where from.
    assert ("  kickoffs and starters from the team page saved Fri 10-09 16:45\n"
            in out)


def test_week_leaves_an_unreadable_kickoff_where_it_is(week):
    out = week(FRIDAY, kickoffs={"Ike Ivy": None, "Jon Juniper": None},
               tags={"Bills": "W"})
    assert "Couldn't read the kickoff for Ike Ivy, Jon Juniper" in out
    assert "lineup is already optimal" in out
    assert "  1 more left out: CBS didn't say if they clear in time" in out


def test_week_says_how_old_the_kickoffs_are(week):
    assert ("  kickoffs from the team page saved Fri 10-09 16:45\n"
            in week(FRIDAY))
    assert ("  kickoffs from the team page saved Wed 10-07 09:00: a game moved "
            "since then would be missed\n" in week(FRIDAY, saved_at="07 09:00"))


def test_week_never_starts_a_locked_player_marked_questionable(week):
    out = week(FRIDAY, statuses={"Ben Birch": "Q", "Cal Cedar": "Q"})
    assert "Cal Cedar is questionable - ranked as if he plays" in out
    assert "Ben Birch is questionable" not in out


def test_week_keeps_a_locked_player_with_no_projection_in_his_slot(
        week, saved, monkeypatch):
    def parse(*a, **k):
        return [p for p in PARSE(*a, **k) if p.name != "Ben Birch"]
    real = _scored

    def scored(patch, statuses=None):
        real(patch, statuses)
        patch.setattr("sffl.cbs_weekly.parse", parse)
    monkeypatch.setattr("test_game_times._scored", scored)
    out = week(FRIDAY)
    assert re.search(r"FLEX\d  Ben Birch   locked\n", out)
    assert _week_moves(out) == [("Ike Ivy", "Fay Fir")]


@pytest.fixture
def lineup(saved, capsys, monkeypatch):
    """run(now) -> (exit code, text) of a dry `sffl lineup`, with no browser:
    its page is the made-up team page."""
    class _Browser(object):
        def __enter__(self):
            return self

        def __exit__(self, *_exc):
            return False

        new_page = close = lambda self: None

    def never(*_a, **_k):
        raise AssertionError("a dry run must not change the lineup")

    monkeypatch.setattr("playwright.sync_api.sync_playwright", _Browser)
    monkeypatch.setattr("sffl.capture.launch_profile",
                        lambda pw, *_a, **_k: pw)
    monkeypatch.setattr("sffl.cbs_lineup.apply_swaps", never)
    monkeypatch.setattr("sffl.cbs_lineup.open_edit_mode", lambda _page: [
        LineupSlot(str(700001 + i), name, pos, i < len(wk.STARTERS))
        for i, (name, pos, _team) in enumerate(wk.STARTERS + wk.BENCH)])

    def run(now, *flags, labels=None, **kw):
        """`labels` is {name: CBS's label on the team page now}, None for one
        that can't be told apart."""
        argv = saved(now, **kw)
        page_rows = [
            {"id": str(700001 + i), "text": name, "icons":
             None if (labels or {}).get(name, "") is None else
             [{"icon": "icon-red_cross", "label": labels[name]}]
             if name in (labels or {}) else
             [{"icon": "icon-news-note-hot", "label": "Status: Hot Player"}]}
            for i, (name, _pos, _team) in enumerate(wk.STARTERS + wk.BENCH)]
        monkeypatch.setattr("sffl.cbs_lineup.read_team_page",
                            lambda _page: (saved.page, page_rows))
        code = cli.main(["lineup"] + argv + list(flags))
        return code, capsys.readouterr().out
    return run


def _swaps(out):
    return list(zip(re.findall(r"BENCH +(\w+ \w+)", out),
                    re.findall(r"START +(\w+ \w+)", out)))


def test_lineup_plans_no_swap_with_a_player_who_has_played(lineup):
    before = [("Ben Birch", "Ike Ivy"), ("Fay Fir", "Jon Juniper")]
    assert _swaps(lineup(TUESDAY)[1]) == before
    code, out = lineup(FRIDAY)
    assert code == 0 and _swaps(out) == [("Fay Fir", "Ike Ivy")]
    assert "LOCKED, can't be moved: Eagles, Ben Birch (starting)." in out
    assert "DRY RUN" in out
    assert _swaps(lineup(SUNDAY)[1]) == []          # his kicker played


def test_lineup_leaves_an_unreadable_kickoff_where_it_is(lineup):
    code, out = lineup(FRIDAY, kickoffs={"Ike Ivy": None, "Jon Juniper": None})
    assert code == 0 and _swaps(out) == []
    assert "Couldn't read the kickoff for Ike Ivy, Jon Juniper" in out


@pytest.mark.parametrize("now", [TUESDAY, FRIDAY])
def test_lineup_refuses_a_page_of_another_week(lineup, now):
    # Even before the week starts: the swaps would go into that other week.
    code, out = lineup(now, week=4)
    assert code == 1 and "PLAN" not in out
    assert "REFUSING: the team page shows week 4 of 2026, not week 5" in out


def test_lineup_refuses_when_no_kickoff_can_be_read(lineup):
    code, out = lineup(FRIDAY, games=dict(wk.GAMES, SEA=("LAR", None)),
                       kickoffs=dict((n, None) for n, _p, _t
                                     in wk.STARTERS + wk.BENCH))
    assert code == 1 and "PLAN" not in out
    assert "REFUSING: no kickoff time could be read on the team page" in out


@pytest.mark.parametrize("flags", [(), ("--confirm",)])
def test_lineup_without_a_usable_clock_refuses(lineup, saved, monkeypatch,
                                               capsys, flags):
    lineup(FRIDAY)
    argv = saved(FRIDAY)
    monkeypatch.setattr("sffl.cli._eastern_now", _broken)
    # At a terminal too: `lineup` makes any change to CBS an error here.
    monkeypatch.setattr("sys.stdin.isatty", lambda: True, raising=False)
    assert cli.main(["lineup"] + argv + list(flags)) == 1
    out = capsys.readouterr().out
    assert out == ("REFUSING: %s, so this can't tell which games have started. "
                   "Nothing was changed.\n" % CLOCK)


@pytest.mark.parametrize("now", [TUESDAY, FRIDAY])
def test_lineup_without_a_usable_week_one_date_refuses(lineup, tmp_path, now):
    code, out = lineup(now, "--league", _profile(
        tmp_path, 'week1: "2026-09-09"'), "--confirm")
    assert code == 1 and "PLAN" not in out
    assert "REFUSING: %s, so this can't tell" % BAD_DATE in out


def test_lineup_confirm_still_needs_a_person(lineup, monkeypatch):
    monkeypatch.setattr("sys.stdin.isatty", lambda: False, raising=False)
    code, out = lineup(FRIDAY, "--confirm")
    assert code == 1 and "not an interactive terminal" in out


def test_lineup_needs_no_projection_for_a_locked_player(lineup, monkeypatch):
    real = _scored

    def scored(patch, statuses=None):
        real(patch, statuses)
        patch.setattr("sffl.cbs_weekly.parse", lambda *a, **k: [
            p for p in PARSE(*a, **k) if p.name != "Ben Birch"])
    monkeypatch.setattr("test_game_times._scored", scored)
    code, out = lineup(TUESDAY)
    assert code == 1 and "REFUSING: 1 rostered player(s) have no proj" in out
    code, out = lineup(FRIDAY)
    assert code == 0 and _swaps(out) == [("Fay Fir", "Ike Ivy")]


def test_lineup_refuses_a_form_without_the_locked_players(lineup, monkeypatch):
    from sffl import cbs_lineup
    form = cbs_lineup.open_edit_mode(None)
    monkeypatch.setattr("sffl.cbs_lineup.open_edit_mode", lambda _page: [
        s for s in form if s.name != "Ben Birch"])
    code, out = lineup(FRIDAY)
    assert code == 1 and "REFUSING: CBS's lineup form shows other" in out
    assert "PLAN" not in out


def test_the_live_team_page_is_read_like_a_saved_one():
    from sffl.cbs_lineup import TEAM_URL, read_team_page
    calls = []

    class _Page(object):
        def goto(self, url, **_k):
            calls.append(url)

        def wait_for_timeout(self, _ms):
            pass

        def evaluate(self, _js, with_icons):
            assert with_icons is True           # who is out is only an icon
            return {"full": "\tK\tFay Fir K • CIN\tIND\t\nSat 4:30pm EDT\n\t\t7\n",
                    "rows": []}

    text, rows = read_team_page(_Page())
    assert "Sat 4:30pm EDT" in text and rows == []
    assert calls == [TEAM_URL]


# --- Ultron's three points on the first half (board 2b5f9864) ----------------

def test_a_locked_starter_who_is_out_says_so_at_the_top(digest, week):
    out = digest(FRIDAY, statuses={"Ben Birch": "O", "Hal Hickory": "IR"})
    top = "LOCKED, can't be moved: Eagles, Ben Birch [Out] (starting)."
    assert top in out
    assert "Hal Hickory [" not in out               # not locked: EXCLUDED
    assert top in week(FRIDAY, statuses={"Ben Birch": "O"})
    assert "Ben Birch [IR]" in digest(FRIDAY, statuses={"Ben Birch": "IR"})


def _cand(name, pos, points, lock=""):
    return Candidate(name, pos, float(points), "", (), lock)


def test_pickups_are_ordered_by_the_number_shown():
    # A receiver fills an empty slot for 5, but the drop he needs costs 4. The
    # new kicker replaces the old one for 2.
    lg = load_league("leagues/sffl/2026.yaml")
    lg.roster_size = 3
    roster = [_cand("k", "K", 4), _cand("d", "DST", 5), _cand("r", "RB", 1, HELD)]
    adds = rank_adds(lg, roster, [_cand("w", "WR", 5), _cand("k2", "K", 6)], 2)
    assert [(a.player.name, a.net, a.gain, a.drop.name) for a in adds] == [
        ("k2", 2.0, 2.0, "k"), ("w", 1.0, 5.0, "k")]


def test_the_ranking_matches_trying_everybody():
    rng = random.Random(1226)
    positions = ["TQB", "RB", "WR", "WR", "TE", "TE", "K", "DST"]
    for _ in range(60):
        roster = [_cand("p%d" % i, pos, rng.randint(0, 12),
                        HELD if rng.random() < .8 else "")
                  for i, pos in enumerate(positions) if rng.random() < .85]
        roster += [_cand("b%d" % i, "RB", rng.randint(0, 5),
                         SHUT if rng.random() < .8 else "")
                   for i in range(13 - len(roster))]
        pool = [_cand("n%d" % i, rng.choice(positions), rng.randint(0, 16))
                for i in range(12)]
        want = sorted(((best_add_drop(LG, roster, x)[1] or 0.0) for x in pool),
                      reverse=True)[:4]
        assert [a.net or 0.0 for a in rank_adds(LG, roster, pool, 4)] \
            == pytest.approx(want)


def test_nobody_left_to_drop_has_its_own_sentence(digest, week):
    # Everybody played on Thursday, and a slot is still empty.
    mine = [team for _n, _p, team in wk.STARTERS + wk.BENCH]
    page = dict(games=dict(wk.GAMES, **dict((t, ("GB", wk.THU)) for t in mine)),
                starters=[p for p in wk.STARTERS if p[0] != "Dan Dogwood"],
                bench=wk.BENCH + [("Dan Dogwood", "WR", "LAC")])
    out = digest(FRIDAY, **page)
    assert ("WAIVER TARGETS: none. The players you could drop for one have\n"
            "  already played, or are worth more.\n" in out)
    out = week(FRIDAY, current=False, **page)
    assert "The players you could drop for one have already played" in out
    assert "(nobody can be dropped)" in out and "(open spot)" not in out


def test_week_with_nobody_to_claim_says_so(week):
    out = week(SUNDAY)
    assert "WAIVER TARGETS: none can be had before his game." in out
    assert "top 0 of 0" not in out


def test_week_says_when_the_projection_pages_are_too_old(week):
    # Thursday's pages on Friday: the claims have run since.
    old = dict((name, wk.page_tag(team, at("08 16:45")))
               for name, _pos, team in wk.FREE)
    out = week(FRIDAY, tags=old)
    assert ("  4 more left out: the day they clear has passed, so the "
            "projection pages may be older than the last claims run. Save them "
            "again.\n" in out)
    assert "CBS didn't say" not in out and "none can be had" not in out
    assert "WAIVER TARGETS: none that could be checked." in out


def test_week_does_not_call_an_unreadable_tag_out_of_reach(week):
    out = week(SUNDAY, tags={"Ned Nutmeg": "W"})
    assert "WAIVER TARGETS: none that could be checked." in out
    assert "none can be had" not in out


def test_a_tag_in_a_new_shape_is_not_taken_for_a_team_in_silence(digest, week):
    tags = dict((name, "Waivers (10/10)") for name, _pos, _team in wk.FREE)
    why = "no player on CBS's pages reads as a free agent"
    out = digest(FRIDAY, tags=tags)
    assert "WAIVER TARGETS unavailable: " + why in out
    assert "no free agent would improve" not in out
    out = week(FRIDAY, tags=tags)
    assert "WAIVER TARGETS: the pickups could not be checked: " + why in out
    assert "top 0 of 0" not in out


def test_in_january_the_page_may_name_either_year():
    for year in (2026, 2027):
        locks = gameday.read_locks(
            [("CAR", "TB", gameday.Kickoff(6, datetime.time(13, 0)))],
            (year, 17), 17, 2026, wk.WEEK1, datetime.datetime(2027, 1, 1, 16))
        assert locks.problem is None and locks.locked("CAR") is False
    assert gameday.read_locks([], (2027, 5), 5, 2026, wk.WEEK1,
                              at(FRIDAY)).problem
