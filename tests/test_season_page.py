"""`sffl season-page`: an invented season of five weeks.

Every player, price and point here is made up, and so is the franchise. The
results pages have CBS's layout (built by `test_gamelogs`), the team pages and
the digests have the lines the code reads.
"""

import builtins
import datetime
import os
import subprocess
from types import SimpleNamespace

import pytest

from sffl import cli, gamelogs, season_page
from test_gamelogs import _flex, _page

WEEK1 = datetime.date(2026, 9, 9)
MINE = "The Made Up Team"

# id: (name, position, team, points in weeks 1 to 3; None: he did not play)
CAST = {
    "1": ("Eagles", "TQB", "PHI", (20, 10, 15)),
    "2": ("Abe Alder", "RB", "IND", (3, None, 2)),
    "3": ("Ben Birch", "WR", "HOU", (4, 6, 30)),
    "4": ("Cal Cedar", "WR", "DET", (8, 1, 0)),
    "5": ("Eli Elm", "TE", "MIA", (0, 2, 7)),
    "6": ("Fay Fir", "K", "CIN", (9, 6, 3)),
    "7": ("Broncos", "DST", "DEN", (5, 5, 5)),
    "8": ("Kit Katsura", "RB", "CHI", (50, 50, 12)),
    "9": ("Broncos", "TQB", "DEN", (1, 1, 1)),
    "10": ("Gil Gum", "K", "DAL", (2, 2, 2)),
}
PRICES = [("Quinn Quartz", 5), ("ABE ALDER", 20), ("Ben Birch", 12),
          ("Cal Cedar", 10), ("Eli Elm", 8), ("Fay Fir", 1), ("Broncos", 2)]
STARTERS, BENCH = ["1", "2", "3", "4", "6", "7"], ["5"]
SUN = "Sun 1:00pm EDT"
FIVE_SLOTS = [("TQB", ("TQB",)), ("FLEX1", ("RB", "WR", "TE")),
              ("FLEX2", ("RB", "WR", "TE")), ("K", ("K",)), ("DST", ("DST",))]


def _results(week):
    pages = {"RB-WR-TE": [], "TQB": [], "DST": [], "K": []}
    for pid, (name, pos, team, points) in CAST.items():
        got = points[week - 1]
        tail = ["%.2f" % got if got is not None else "-", got or 0]
        tokens = {
            "TQB": ["KC", "---", 7, 100, 90, "N/R"] + [0] * 7 + ["0.0", 0, 0],
            "DST": ["KC", 20, 7, 90, 80] + [0] * 6 + ["0.00", 0, "0.00", 0],
            "K": ["KC", 12, 7, 80, 70, 3] + [0] * 14,
        }.get(pos)
        row = _flex("KC", fpts=tail) if tokens is None else tokens + tail
        pages["RB-WR-TE" if tokens is None else pos].append(
            (pid, "FA", "%s %s • %s" % (name, pos, team), row))
    return dict((g, _page(g, rows)) for g, rows in pages.items())


def team_page(starters, bench, record=(2, 1, 0), kickoffs=None):
    out = [MINE, "(%d - %d - %d)" % record, "YEAR", "2026", "WEEK", "3", ""]
    for i, pid in enumerate(starters + bench):
        if i == len(starters):
            out.append("RESERVES")
        name, pos, team, _points = CAST[pid]
        out += ["\t%s\t%s %s • %s\tKC\t" % (pos, name, pos, team),
                (kickoffs or {}).get(pid, SUN), "id=%s\t\t7\t45" % pid, ""]
    out.append("ACTIVE: %d RESERVE: %d" % (len(starters), len(bench)))
    return "\n".join(out) + "\n"


def digest(best, bench, moves=(), day=None, title="Sunday inactives",
           locked=(), time="11:45"):
    """One run of the log. `day` None: one of the early runs without a date."""
    def rows(pids):
        return ["  %-6s %-20s 99.87%s" % (
            "FLEX1" if CAST[p][1] in ("RB", "TE") and pids is best
            else CAST[p][1], CAST[p][0], "  locked" if p in locked else "")
            for p in pids]
    table = ["  lineup is already optimal - no changes to make."]
    if moves:
        table = ["  START           SIT"] + [
            "    %-15s %s" % (CAST[a][0], CAST[b][0] if b else "")
            for a, b in moves]
    out = (["=== run_alert sunday (live) started %s %s:04 EST ==="
            % (day, time)] if day else [])
    out += [title, "", "START / SIT vs your current CBS lineup:"] + table
    out += ["", "BEST LINEUP (99.87 pts, this league's scoring):"]
    out += rows(best) + ["", "BENCH - rostered, not in the optimal lineup:"]
    return "\n".join(out + rows(bench) + ["", "[sent]", ""])


class Made(object):
    """The stored files, on disk."""

    def __init__(self, tmp_path):
        self.root = tmp_path
        self.season_dir = tmp_path / "archive" / "2026" / "cbs-weekly"
        self.logs = tmp_path / "logs"
        self.logs.mkdir()
        self.prices = tmp_path / "prices.csv"
        self.prices.write_text(
            "franchise,pick_order,player_as_written,price,season\n"
            + "".join("%s,%d,%s,%d,2026\n" % (MINE.upper(), i + 1, n, p)
                      for i, (n, p) in enumerate(PRICES))
            + "ANOTHER TEAM,1,Kit Katsura,30,2026\n")
        self.tqb = tmp_path / "tqb.yaml"
        self.tqb.write_text(
            "season: 2026\nstarters:\n  Quinn Quartz: PHI\n")
        for week in (1, 2, 3):
            unit = self._unit(week, "2026-09-%d-results" % (8 + 7 * week))
            for group, text in _results(week).items():
                (unit / gamelogs.results_file(group)).write_text(text)
        self.log("alert-sunday.log", "")
        self.log("gameday.log", "")
        self.log("alert-tuesday.log", "")

    def _unit(self, week, name):
        folder = self.season_dir / ("wk%02d" % week) / name
        folder.mkdir(parents=True)
        return folder

    def page(self, week, unit, *args, **kwargs):
        (self._unit(week, unit) / "roster.txt").write_text(
            team_page(*args, **kwargs))

    def log(self, name, text):
        (self.logs / name).write_text(text)

    def build(self, answers=None):
        lg = SimpleNamespace(season=2026, week1=WEEK1, last_week=5, starters=5,
                             lineup=FIVE_SLOTS)
        return season_page.build(lg, str(self.root / "archive"),
                                 str(self.logs), str(self.prices),
                                 str(self.tqb), answers=answers)

    def text(self, **kwargs):
        return season_page.render(self.build(**kwargs), 2026,
                                  datetime.date(2026, 10, 1))


@pytest.fixture
def made(tmp_path, monkeypatch):
    monkeypatch.setattr(season_page, "UNDATED", {})
    # These pages are too small for the page check (test_offseason has it).
    monkeypatch.setattr(gamelogs, "unit_doubts", lambda *a, **k: {})
    # Never this machine's own answers file.
    monkeypatch.setattr(cli, "SEASON_PAGE_DIR", str(tmp_path / "private"))
    real = cli.load_league

    def five_starters(path):
        lg = real(path)
        lg.starters, lg.lineup = 5, FIVE_SLOTS
        return lg
    monkeypatch.setattr(cli, "load_league", five_starters)
    made = Made(tmp_path)
    # Ben Birch leaves after week 2, Kit Katsura comes in week 3.
    made.page(1, "2026-09-13-sunday", STARTERS, BENCH, (0, 0, 0))
    made.page(2, "2026-09-20-sunday", STARTERS, BENCH, (1, 0, 0))
    made.page(3, "2026-09-27-sunday", ["1", "8", "4", "6", "7"], ["2", "5"],
              (2, 0, 0))
    made.page(3, "2026-09-29-tuesday", ["1", "8", "4", "6", "7"], ["2", "5"],
              (2, 1, 0))
    return made


def section(text, title):
    return text.split("\n## %s\n" % title, 1)[1].split("\n## ", 1)[0]


# --- the auction buys -----------------------------------------------------------

def test_points_for_each_dollar(made):
    s = made.build()
    rated = [(made_name(b.player), points, rate)
             for rate, points, b in s.rated_buys()]
    assert rated == [("Fay Fir", 18, 18.0), ("Eagles", 45, 9.0),
                     ("Broncos", 15, 7.5), ("Eli Elm", 9, 1.125),
                     ("Cal Cedar", 9, 0.9), ("Ben Birch", 10, 10 / 12),
                     ("Abe Alder", 5, 0.25)]
    text = made.text()
    assert "- Eagles Team QB, $5: 45 points in 3 games, 9 for each dollar\n" \
        in section(text, "Best buys")
    # A week he did not play is no game.
    assert "- Abe Alder, $20: 5 points in 2 games, 0.2 for each dollar\n" \
        in section(text, "Worst buys")


def made_name(pid):
    return CAST[pid][0]


def test_a_buy_is_never_among_the_best_and_the_worst(made):
    text = made.text()
    best, worst = section(text, "Best buys"), section(text, "Worst buys")
    names = [n for n, _pos, _team, _points in CAST.values() if n != "Broncos"]
    assert not [n for n in names if n in best and n in worst]


def test_a_player_bought_and_dropped_keeps_only_his_weeks_here(made):
    """Ben Birch scored 30 in week 3, for somebody else."""
    s = made.build()
    assert s.held("3") == [1, 2]
    assert s.points_for_us("3") == 10
    assert "0.8 for each dollar (gone after week 2)" in made.text()


def test_a_buy_cbs_does_not_list_is_named(made):
    with open(str(made.prices), "a") as fh:
        fh.write("%s,8,NOBODY ATALL,7,2026\n" % MINE.upper())
    assert "- Nobody Atall: bought, but not found on CBS's results pages." \
        in section(made.text(), "Missing")


def test_another_franchises_buy_is_not_his(made):
    assert "8" not in [b.player for b in made.build().buys]


# --- weeks that are not there -----------------------------------------------------

def test_a_week_without_results_is_named_and_adds_nothing(made):
    made.page(4, "2026-10-04-sunday", STARTERS, BENCH, (2, 1, 0))
    s = made.build()
    assert s.points.weeks == [1, 2, 3]
    assert s.points.get("1", 4) is None
    assert s.points_for_us("1") == 45
    text = made.text()
    assert "Covers weeks 1 to 3." in text
    assert "- Results of weeks 4 and 5. No points from them are counted." \
        in section(text, "Missing")


def test_a_week_with_nothing_about_the_team_is_named(made):
    os.remove(str(made.season_dir / "wk02" / "2026-09-20-sunday"
                  / "roster.txt"))
    s = made.build()
    assert s.roster[2] is None
    assert s.points_for_us("1") == 35
    assert "- Who was on your team in week 2." in section(made.text(),
                                                          "Missing")


def test_the_tuesday_after_stands_in_for_a_missing_page(made):
    """It is saved before Wednesday's claims, so it still shows that week."""
    os.remove(str(made.season_dir / "wk02" / "2026-09-20-sunday"
                  / "roster.txt"))
    # Filed under week 3, as the Tuesday job does; the date decides.
    made.page(3, "2026-09-22-tuesday", STARTERS, BENCH, (1, 1, 0))
    assert "3" in made.build().roster[2]
    assert "3" not in made.build().roster[3]


def test_an_unreadable_team_page_is_named(made):
    (made.season_dir / "wk02" / "2026-09-20-sunday" / "roster.txt").write_text(
        "\tWR\tEMPTY\n")
    assert "- Team page 2026-09-20-sunday could not be read." \
        in section(made.text(), "Missing")


def test_a_player_off_a_weeks_results_page_is_named_not_given_a_zero(made):
    path = (made.season_dir / "wk02" / "2026-09-22-results"
            / gamelogs.results_file("K"))
    path.write_text(path.read_text().replace("id=6\t", "id=66\t"))
    text = section(made.text(), "Missing")
    assert ("- Fay Fir (K): not on CBS's results page for week 2, so no "
            "points then.") in text
    # Not on any page at all: named by his number, and nothing breaks.
    made.page(3, "2026-09-28-sunday", ["1", "8", "4", "6", "7"], ["5"])
    folder = made.season_dir / "wk03" / "2026-09-28-sunday" / "roster.txt"
    folder.write_text(folder.read_text().replace("id=5\t", "id=555\t"))
    assert "- CBS player 555: not on CBS's results page for week 3" \
        in made.text()


def test_the_record_and_the_finish(made):
    text = made.text()
    assert "- 2-1 after 3 games." in text
    assert "- Where you finished: not known." in text
    assert "- Where you finished: 3rd" in season_page.render(
        made.build(), 2026, WEEK1, "3rd")


# --- the pickups --------------------------------------------------------------------

def test_a_pickup_counts_the_weeks_he_started(made):
    """Kit Katsura scored 50 a week before he came."""
    made.log("alert-sunday.log", digest(["1", "8", "4", "6", "7"],
                                        ["2", "5"], day="2026-09-27"))
    assert made.build().pickups() == [(12, [3], [3], "8")]
    assert ("- Kit Katsura: 12 points in your lineup, 1 start (on your team "
            "week 3)") in made.text()


# --- the digests ----------------------------------------------------------------------

def moves(made):
    return [(x.week, x.start, x.sit, x.gain, x.why)
            for x in made.build().swaps]


WEEK3 = (["1", "8", "5", "6", "7"], ["2", "4"], [("5", "4")])


def test_a_move_not_made_says_which_scored_more(made):
    made.log("alert-sunday.log", digest(*WEEK3, day="2026-09-27"))
    assert moves(made) == [(3, "Eli Elm", "Cal Cedar", 7, "")]
    text = section(made.text(), "You and the digest")
    assert "- Week 3: it said Eli Elm, you had Cal Cedar. Its pick scored " \
        "7 more." in text
    assert "Added up: 7 points for the digest." in text


def test_his_lineup_is_the_digests_with_its_moves_undone(made):
    made.log("alert-sunday.log", digest(*WEEK3, day="2026-09-27"))
    s = made.build()
    assert s.lineup[3] == {"1", "8", "4", "6", "7"}


def test_the_same_lineup_is_a_week_without_a_difference(made):
    made.log("alert-sunday.log", digest(["1", "8", "4", "6", "7"],
                                        ["2", "5"], day="2026-09-27"))
    assert moves(made) == []
    assert "In week 3 your lineup was the digest's." in made.text()


def test_a_move_in_place_on_tuesday_is_not_counted(made):
    made.page(2, "2026-09-22-tuesday", ["1", "2", "5", "4", "6", "7"], ["3"])
    made.log("alert-sunday.log", digest(
        ["1", "2", "5", "4", "6", "7"], ["3"], [("5", "3")],
        day="2026-09-20"))
    assert moves(made) == [(2, "Eli Elm", "Ben Birch", -4, "maybe taken")]
    text = section(made.text(), "You and the digest")
    assert "Added up" not in text
    assert "so you may have made it." in text


def test_of_two_moves_the_one_made_later_is_told_apart(made):
    """The digest lists Alder for Birch and Elm for Cedar. On Tuesday Elm was
    in and Birch out, so that is the move he may have made."""
    made.page(2, "2026-09-20-gameday", ["1", "3", "4", "6", "7"], ["2", "5"])
    made.page(2, "2026-09-22-tuesday", ["1", "5", "4", "6", "7"], ["2", "3"])
    made.log("alert-sunday.log", digest(
        ["1", "2", "5", "6", "7"], ["3", "4"], [("2", "3"), ("5", "4")],
        day="2026-09-20"))
    assert moves(made) == [
        (2, "Eli Elm", "Ben Birch", -4, "maybe taken"),
        (2, "Abe Alder", "Cal Cedar", -1, "")]


def test_a_move_after_kickoff_is_not_counted(made):
    made.page(3, "2026-09-28-sunday", ["1", "8", "4", "6", "7"], ["2", "5"],
              kickoffs={"5": "Thurs 8:15pm EDT"})
    made.log("alert-sunday.log", digest(*WEEK3, day="2026-09-27"))
    assert moves(made) == [(3, "Eli Elm", "Cal Cedar", 7, "too late")]


def test_a_move_without_a_kickoff_time_is_not_counted(made):
    made.page(3, "2026-09-28-sunday", ["1", "8", "4", "6", "7"], ["2", "5"],
              kickoffs={"5": "Time to be announced"})
    made.log("alert-sunday.log", digest(*WEEK3, day="2026-09-27"))
    assert moves(made) == [(3, "Eli Elm", "Cal Cedar", 7, "no kickoff")]


def test_a_saturday_move_that_a_kickoff_closed_is_kept(made):
    """Sunday's digest no longer names it: both players are locked."""
    made.page(3, "2026-09-28-sunday", ["1", "8", "4", "6", "7"], ["2", "5"],
              kickoffs={"5": "Sat 4:30pm EDT", "4": "Sat 4:30pm EDT"})
    made.log("gameday.log", digest(*WEEK3, day="2026-09-26", time="15:15",
                                   title="Saturday inactives"))
    made.log("alert-sunday.log", digest(
        ["1", "8", "4", "6", "7"], ["2", "5"], day="2026-09-27",
        locked=("4", "5")))
    assert moves(made) == [(3, "Eli Elm", "Cal Cedar", 7, "")]


def test_a_move_in_a_week_without_results_has_no_points(made):
    made.page(4, "2026-10-04-sunday", ["1", "8", "4", "6", "7"], ["2", "5"])
    made.log("alert-sunday.log", digest(*WEEK3, day="2026-10-04"))
    text = made.text()
    assert "- Week 4: it said Eli Elm, you had Cal Cedar. No points yet." \
        in text
    assert "Added up" not in text


def test_a_team_qb_and_a_defense_of_one_nickname(made):
    made.page(3, "2026-09-28-sunday", ["1", "8", "4", "6", "7"], ["9", "5"])
    made.log("alert-sunday.log", digest(
        ["9", "8", "4", "6", "7"], ["1", "5"], [("9", "1")],
        day="2026-09-27"))
    assert moves(made) == [
        (3, "Broncos Team QB", "Eagles Team QB", -14, "")]


def test_a_long_name_runs_into_the_next_column(made, monkeypatch):
    monkeypatch.setitem(CAST, "5", ("Bartholomew Elmswood-Example", "TE",
                                    "MIA", (0, 2, 7)))
    line = "    Bartholomew Elmswood-Example Cal Cedar"
    text = digest(*WEEK3, day="2026-09-27")
    assert line in text
    found, problems = season_page.read_digests(text, WEEK1, season_page.SUN)
    assert problems == []
    assert found[0].swaps == [
        (("RB/WR/TE", "Bartholomew Elmswood-Example"),
         ("RB/WR/TE", "Cal Cedar"))]


def test_a_digest_that_cannot_be_read_is_named(made):
    made.log("alert-sunday.log", digest(*WEEK3, day="2026-09-27").replace(
        "    Eli Elm", "    Eli Oak"))
    text = made.text()
    assert "- Week 3: a digest could not be read" in section(text, "Missing")
    assert "A game-day digest with a lineup for weeks 1 to 3" in text


def test_early_digests_take_their_week_from_the_table(made, monkeypatch):
    monkeypatch.setattr(season_page, "UNDATED",
                        {2026: {"sunday": (None, 1, 3)}})
    text = "".join([digest(STARTERS, BENCH), digest(STARTERS, BENCH),
                    digest(*WEEK3)])
    made.log("alert-sunday.log", text)
    assert sorted(made.build().digests) == [1, 3]
    assert moves(made) == [(3, "Eli Elm", "Cal Cedar", 7, "")]


def test_early_digests_that_do_not_fit_the_table_are_left_out(made,
                                                              monkeypatch):
    """A log that was cut or added to would put them in the wrong week."""
    monkeypatch.setattr(season_page, "UNDATED",
                        {2026: {"sunday": (None, 1, 3)}})
    made.log("alert-sunday.log", digest(STARTERS, BENCH) + digest(*WEEK3))
    assert made.build().digests == {}
    assert "- 2 early digests carry no date and are not used." in made.text()


def test_no_log_is_named(made):
    os.remove(str(made.logs / "gameday.log"))
    assert "- No digest log gameday.log." in made.text()


# --- the page and the command -------------------------------------------------------------

def test_nothing_of_a_vendors_or_a_projection_is_read_or_printed(
        made, monkeypatch):
    """The archive holds projections and the extracts beside the results."""
    unit = made.season_dir / "wk03" / "2026-09-27-sunday"
    for name in ("RB-WR-TE.txt", "K-ROS.txt", "injuries-sunday.json"):
        (unit / name).write_text("not to be read")
    made.log("alert-sunday.log", digest(*WEEK3, day="2026-09-27"))
    opened, real = [], builtins.open

    def spy(path, *args, **kwargs):
        opened.append(str(path))
        return real(path, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", spy)
    text = made.text()
    monkeypatch.undo()
    from_archive = {os.path.basename(p) for p in opened if "archive" in p}
    assert from_archive == {"roster.txt"} | {
        gamelogs.results_file(g) for g in gamelogs.GROUPS}
    assert not [p for p in opened if "extracts" in p]
    assert "99.87" not in text


def test_the_page_is_lists_without_a_table(made):
    made.log("alert-sunday.log", digest(*WEEK3, day="2026-09-27"))
    text = made.text()
    assert "|" not in text
    assert len([line for line in section(text, "For the 2027 auction")
                .splitlines() if line.startswith("- ")]) <= 3


def test_a_tuesday_belongs_to_the_week_that_ended():
    day = datetime.date(2026, 9, 15)
    assert season_page.week_of(day, WEEK1) == 1
    assert season_page.week_of(day + datetime.timedelta(days=1), WEEK1) == 2


@pytest.mark.parametrize("weeks, text", [
    ([3], "week 3"), ([1, 2], "weeks 1 and 2"),
    ([1, 2, 3, 5], "weeks 1 to 3 and 5"),
    ([1, 3, 5, 6], "weeks 1, 3, 5 and 6")])
def test_weeks_in_words(weeks, text):
    assert season_page.weeks_text(weeks) == text


def _args(made, out):
    return ["season-page", "--archive", str(made.root / "archive"),
            "--logs", str(made.logs), "--prices", str(made.prices),
            "--tqb-starters", str(made.tqb), "--out", str(out)]


def test_the_command_writes_the_page(made, capsys):
    out = made.root / "reports"
    assert cli.main(_args(made, out) + ["--finish", "3rd"]) == 0
    assert os.listdir(str(out)) == ["season-2026.md"]
    text = (out / "season-2026.md").read_text(encoding="utf-8")
    assert text.startswith("# Your 2026 season, on one page\n")
    assert "- Where you finished: 3rd" in text
    assert "- Results of weeks 4 to 17." in capsys.readouterr().out


@pytest.mark.parametrize("old,new", [
    ("week1: 2026-09-09", 'week1: "2026-09-09"'),
    ("week1: 2026-09-09", "week1: 2026-09-09 13:00:00"),
    ("last_week: 17", 'last_week: "17"')])
def test_the_command_refuses_a_mistyped_date(made, capsys, old, new):
    with open("leagues/sffl/2026.yaml") as fh:
        text = fh.read()
    assert text.count(old) == 1
    league = made.root / "league.yaml"
    league.write_text(text.replace(old, new))
    out = made.root / "reports"
    assert cli.main(_args(made, out) + ["--league", str(league)]) == 1
    printed, err = capsys.readouterr()
    assert printed == "" and not out.exists()
    assert err == ("error: %s needs week1 (a date, without quotes or a time) "
                   "and last_week (a number)\n" % league)


def test_the_command_refuses_a_folder_in_this_public_repo(made, capsys):
    assert cli.main(_args(made, "docs")) == 1
    assert "refusing --out docs" in capsys.readouterr().err
    assert not os.path.exists("docs/season-2026.md")


def test_a_franchise_the_pages_do_not_name_is_an_error(made):
    made.prices.write_text(made.prices.read_text().replace(
        MINE.upper(), "SOMEBODY ELSE"))
    with pytest.raises(ValueError, match="cannot tell whose season"):
        made.build()


# --- after Ultron's review (2026-12-28) --------------------------------------------------

SAT = dict((pid, "Sat 1:00pm EDT") for pid in CAST)
SAT_LOG = {"day": "2026-09-26", "time": "11:45", "title": "Saturday inactives"}
# The lineup of week 3 with Elm for Cedar not done, everything locked.
UNMADE = (["1", "8", "4", "6", "7"], ["2", "5"])


def test_a_locked_player_with_a_status_is_locked(made):
    """The digest prints `locked (Questionable)`, and two spaces on the bench."""
    made.log("gameday.log", digest(*WEEK3, **SAT_LOG))
    text = digest(*UNMADE, day="2026-09-27", locked=("4", "5"))
    text = "\n".join(
        line + (" (Questionable)" if "Cedar" in line else "  (Questionable)")
        if line.endswith("locked") else line for line in text.split("\n"))
    made.log("alert-sunday.log", text)
    assert "locked (Questionable)" in text
    assert [m[:4] for m in moves(made)] == [(3, "Eli Elm", "Cal Cedar", 7)]
    assert "your lineup was the digest's" not in made.text()


NO_PROJECTION = """
NOT EVALUATED for start/sit - these are NOT recommendations to bench anyone:
  CBS's projections page did not list them.
    - Cal Cedar (WR)

BEST LINEUP"""


def test_a_starter_without_a_projection_is_not_an_open_slot(made):
    made.log("alert-sunday.log", digest(
        ["1", "8", "5", "6", "7"], ["2", "4"], [("5", None)],
        day="2026-09-27").replace("\nBEST LINEUP", NO_PROJECTION))
    s = made.build()
    assert s.swaps == []
    assert s.lineup[3] == {"1", "8", "4", "6", "7"}
    text = made.text()
    assert "an open slot" not in text and "Added up" not in text
    assert "your lineup was the digest's" not in text
    assert "- What you had against the digest in week 3: it had no " \
        "projection for one of your starters" in section(text, "Missing")


def test_a_real_open_slot_still_counts(made):
    made.log("alert-sunday.log", digest(
        ["1", "8", "5", "6", "7"], ["2"], [("5", None)], day="2026-09-27"))
    assert moves(made) == [(3, "Eli Elm", "an open slot", 7, "")]


def test_nobodys_points_count_twice_in_a_week_of_several_digests(made):
    """Friday: Alder for Katsura. Saturday, before every kickoff: Alder for
    Cedar and Elm for Katsura. None was made. Saturday's word counts."""
    made.page(3, "2026-09-28-sunday", *UNMADE, kickoffs=SAT)
    first = digest(["1", "2", "4", "6", "7"], ["8", "5"], [("2", "8")],
                   day="2026-09-25", title="Friday inactives")
    second = digest(["1", "2", "5", "6", "7"], ["8", "4"],
                    [("2", "4"), ("5", "8")], **SAT_LOG)
    made.log("gameday.log", first + second)
    made.log("alert-sunday.log", digest(*UNMADE, day="2026-09-27",
                                        locked=tuple(CAST)))
    assert sorted(moves(made)) == [(3, "Abe Alder", "Cal Cedar", 2, ""),
                                   (3, "Eli Elm", "Kit Katsura", -5, "")]


def test_a_move_the_next_digest_took_back_is_not_its_advice(made):
    made.page(3, "2026-09-28-sunday", *UNMADE, kickoffs=SAT)
    first = digest(*WEEK3, day="2026-09-25", title="Friday inactives")
    made.log("gameday.log", first + digest(*UNMADE, **SAT_LOG))
    made.log("alert-sunday.log", digest(*UNMADE, day="2026-09-27",
                                        locked=tuple(CAST)))
    assert moves(made) == []


def test_a_digest_after_the_game_does_not_replace_the_one_before(made):
    """Until 2026-12-26 a digest repeated a move after both had played."""
    made.page(3, "2026-09-28-sunday", *UNMADE, kickoffs=SAT)
    made.log("gameday.log", digest(*WEEK3, **SAT_LOG)
             + digest(*WEEK3, day="2026-09-26", time="18:45",
                      title="Saturday inactives"))
    made.log("alert-sunday.log", digest(*UNMADE, day="2026-09-27",
                                        locked=tuple(CAST)))
    assert moves(made) == [(3, "Eli Elm", "Cal Cedar", 7, "")]


def test_both_in_the_next_lineup_is_not_counted(made):
    """He may have started both and sat somebody else."""
    made.page(2, "2026-09-22-tuesday", ["1", "2", "3", "5", "6", "7"], ["4"])
    made.log("alert-sunday.log", digest(
        ["1", "2", "5", "4", "6", "7"], ["3"], [("5", "3")],
        day="2026-09-20"))
    assert moves(made) == [(2, "Eli Elm", "Ben Birch", -4, "beside")]
    assert "Added up" not in made.text()


def test_a_name_cbs_spells_two_ways_keeps_its_kickoff(made):
    page = made.season_dir / "wk03" / "2026-09-27-sunday" / "roster.txt"
    page.write_text(page.read_text().replace("Eli Elm", "E'li Elm"))
    made.log("alert-sunday.log", digest(*WEEK3, day="2026-09-27"))
    assert moves(made) == [(3, "Eli Elm", "Cal Cedar", 7, "")]


@pytest.mark.parametrize("old, new", [
    ("  DST    Broncos              99.87", "  DST    Broncos              ???"),
    ("  K      Fay Fir ", "  ?      Fay Fir ")])
def test_a_lineup_row_that_cannot_be_read_is_not_skipped(made, old, new):
    text = digest(*WEEK3, day="2026-09-27")
    assert old in text
    made.log("alert-sunday.log", text.replace(old, new))
    assert "- Week 3: a digest could not be read" in made.text()


def test_a_negative_projection_is_a_player(made):
    made.log("alert-sunday.log", digest(*WEEK3, day="2026-09-27").replace(
        "Broncos              99.87", "Broncos              -0.50"))
    assert "7" in made.build().lineup[3]


def test_a_week_without_a_sunday_digest_says_whose_lineup_it_is(made):
    made.log("gameday.log", digest(*WEEK3, **SAT_LOG))
    assert "- A Sunday digest with a lineup for week 3. Your lineup there " \
        "is Saturday's." in section(made.text(), "Missing")


def test_a_buy_left_out_is_said_beside_the_shares(made):
    with open(str(made.prices), "a") as fh:
        fh.write("%s,8,NOBODY ATALL,70,2026\n" % MINE.upper())
    assert "7 buys (1 more could not be matched and is left out)" \
        in section(made.text(), "For the 2027 auction")


def test_a_name_cell_with_markdown_is_not_put_on_the_page(made):
    for week in (1, 2, 3):
        path = (made.season_dir / ("wk%02d" % week)
                / ("2026-09-%d-results" % (8 + 7 * week))
                / gamelogs.results_file("TQB"))
        path.write_text(path.read_text().replace(
            "Eagles", "[Tap here](https://x.test)"))
    text = made.text()
    assert "x.test" not in text
    assert "- (a name not shown) Team QB, $5: 45 points" in text


def test_no_logs_at_all_stops_the_command(made, capsys):
    out = made.root / "reports"
    out.mkdir()
    (out / "season-2026.md").write_text("the good page")
    args = _args(made, out)
    args[args.index("--logs") + 1] = str(made.root / "nowhere")
    assert cli.main(args) == 1
    assert "no digest log in" in capsys.readouterr().err
    assert (out / "season-2026.md").read_text() == "the good page"


@pytest.mark.parametrize("marker", ["folder", "file"])
def test_the_command_refuses_a_folder_in_any_git_repo(made, capsys, marker):
    """The main checkout from a worktree, and the reverse (a .git file)."""
    repo = made.root / "other"
    (repo / "docs").mkdir(parents=True)
    init = ["git", "init", "-q"]
    if marker == "file":
        init += ["--separate-git-dir", str(made.root / "elsewhere")]
    subprocess.run(init + [str(repo)], check=True)
    assert (repo / ".git").is_dir() == (marker == "folder")
    assert cli.main(_args(made, repo / "docs" / "new")) == 1
    assert "refusing --out" in capsys.readouterr().err
    assert os.listdir(str(repo / "docs")) == []
    weekly = _args(made, repo / "data" / "weekly" / "2026")
    assert cli.main(weekly) == 1, "that repo does not ignore data/weekly"
    assert not (repo / "data").exists()
    (repo / ".gitignore").write_text("data/weekly\n")
    assert cli.main(weekly) == 0


# --- the lineups Jeff gave ----------------------------------------------------------------

def answer(made, text):
    path = made.root / "season-2026-answers.yaml"
    path.write_text(text)
    return str(path)


GIVEN = "season: 2026\nweeks:\n  3: [%s]\n"
FIVE = "Eagles Team QB, Abe Alder, Kit Katsura, fay fir, Broncos"


def test_a_lineup_jeff_gave_is_compared_player_by_player(made):
    """The digest said Elm for Cedar. He started Alder and sat Cedar, so the
    difference is Elm against Alder, whatever Tuesday's page shows."""
    made.log("alert-sunday.log", digest(*WEEK3, day="2026-09-27"))
    path = answer(made, GIVEN % FIVE)
    s = made.build(answers=path)
    assert [tuple(x) for x in s.swaps] == [
        (3, "Eli Elm", "Abe Alder", 5, "")]
    assert s.lineup[3] == {"1", "2", "8", "6", "7"}
    text = made.text(answers=path)
    assert "- Week 3 (lineup from you): it said Eli Elm, you had Abe Alder. " \
        "Its pick scored 5 more." in text
    assert "The lineup of week 3 is the one you gave." in text


def test_a_lineup_jeff_gave_that_is_the_digests(made):
    made.log("alert-sunday.log", digest(*WEEK3, day="2026-09-27"))
    path = answer(made, GIVEN % FIVE.replace("Abe Alder", "Eli Elm"))
    assert made.build(answers=path).swaps == []
    assert "In week 3 your lineup was the digest's." in made.text(answers=path)


def test_a_lineup_jeff_gave_keeps_a_move_a_kickoff_closed(made):
    made.page(3, "2026-09-28-sunday", *UNMADE, kickoffs=SAT)
    made.log("gameday.log", digest(*WEEK3, **SAT_LOG))
    made.log("alert-sunday.log", digest(*UNMADE, day="2026-09-27",
                                        locked=tuple(CAST)))
    path = answer(made, GIVEN % FIVE.replace("Abe Alder", "Cal Cedar"))
    assert [tuple(x) for x in made.build(answers=path).swaps] == [
        (3, "Eli Elm", "Cal Cedar", 7, "")]


def test_a_lineup_for_a_week_without_a_digest_gives_the_starts(made):
    path = answer(made, GIVEN % FIVE)
    assert made.build(answers=path).pickups()[0] == (12, [3], [3], "8")
    assert "for week 3, so there is nothing to compare your lineup with." \
        in made.text(answers=path)


@pytest.mark.parametrize("text, why", [
    ("season: 2026\nweeks: [", "is not valid YAML"),
    ("", "needs `season` and `weeks`"),
    (GIVEN % FIVE + "note: hello\n", "needs `season` and `weeks`"),
    ((GIVEN % FIVE).replace("2026", "2025"), "is for season 2025, not 2026"),
    ("season: 2026\nweeks: 3\n", "`weeks` must be"),
    ((GIVEN % FIVE).replace("  3:", "  three:"), "is not a week number"),
    ("season: 2026\nweeks:\n  3: Abe Alder\n", "must be a list of names"),
    ((GIVEN % FIVE).replace("  3:", "  9:"), "nothing says who was on"),
    (GIVEN % FIVE.replace("Abe Alder", "Ben Birch"), "'Ben Birch' is not one"),
    (GIVEN % FIVE.replace("Abe Alder", "Nobody"), "'Nobody' is not one"),
    (GIVEN % FIVE.replace(", Broncos", ""), "4 different starters, not 5"),
    (GIVEN % FIVE.replace("Abe Alder", "Kit Katsura"),
     "4 different starters, not 5"),
    ((GIVEN % FIVE) + "  3: [Abe Alder]\n", "has '3' twice"),
    (GIVEN % FIVE.replace("Broncos", "Cal Cedar"), "3 RB/WR/TE, not 2")])
def test_an_answer_that_does_not_fit_stops_the_command(made, capsys, text,
                                                       why):
    out = made.root / "reports"
    assert cli.main(_args(made, out) + ["--answers",
                                        answer(made, text)]) == 1
    assert why in capsys.readouterr().err
    assert not out.exists()


def test_an_answers_file_that_is_named_must_exist(made, capsys):
    assert cli.main(_args(made, made.root / "reports")
                    + ["--answers", str(made.root / "none.yaml")]) == 1
    assert "cannot be read" in capsys.readouterr().err


def test_the_command_says_when_there_are_no_answers(made, capsys):
    assert cli.main(_args(made, made.root / "reports")) == 0
    out = capsys.readouterr().out
    assert "no lineups from Jeff" in out and "\nMissing:\n- Results of" in out


# --- after the second review: say what can't be settled ---------------------------------

def unsettled(made, **kwargs):
    text = made.text(**kwargs)
    assert "your lineup was the digest's" not in text
    return "- What came of every move in week 3: an earlier digest there " \
        "advised one that a later one no longer shows" \
        in section(text, "Missing")


def test_a_move_whose_partner_is_used_by_a_later_one_is_named(made):
    """Saturday: Alder for Katsura, Elm for Cedar. Alder plays that day.
    Sunday: Elm for Katsura, so Alder has nobody left to be set against."""
    made.page(3, "2026-09-28-sunday", *UNMADE, kickoffs={"2": SAT["2"]})
    made.log("gameday.log", digest(
        ["1", "2", "5", "6", "7"], ["8", "4"], [("2", "8"), ("5", "4")],
        **SAT_LOG))
    made.log("alert-sunday.log", digest(
        ["1", "5", "4", "6", "7"], ["8", "2"], [("5", "8")],
        day="2026-09-27", locked=("2",)))
    assert moves(made) == [(3, "Eli Elm", "Kit Katsura", -5, "")]
    assert unsettled(made)


def test_a_move_whose_sit_was_replaced_is_named(made):
    """Saturday: Elm for Cedar. By Sunday Elm has played and Alder is in for
    Cedar."""
    made.page(3, "2026-09-28-sunday", ["1", "8", "2", "6", "7"], ["4", "5"],
              kickoffs={"5": SAT["5"]})
    made.log("gameday.log", digest(*WEEK3, **SAT_LOG))
    made.log("alert-sunday.log", digest(
        ["1", "8", "2", "6", "7"], ["4", "5"], day="2026-09-27",
        locked=("5",)))
    assert moves(made) == []
    assert unsettled(made)


def test_a_move_into_an_open_slot_that_was_not_made_is_named(made):
    made.page(3, "2026-09-28-sunday", ["1", "8", "6", "7"], ["5"],
              kickoffs={"5": SAT["5"]})
    made.log("gameday.log", digest(
        ["1", "8", "5", "6", "7"], [], [("5", None)], **SAT_LOG))
    made.log("alert-sunday.log", digest(
        ["1", "8", "6", "7"], ["5"], day="2026-09-27", locked=("5",)))
    assert moves(made) == []
    assert unsettled(made)


def test_a_dropped_move_without_a_kickoff_time_is_named(made):
    """It was closed or taken back: the pages can't say which."""
    made.page(3, "2026-09-28-sunday", *UNMADE,
              kickoffs={"5": "Time to be announced"})
    made.log("gameday.log", digest(*WEEK3, **SAT_LOG))
    made.log("alert-sunday.log", digest(*UNMADE, day="2026-09-27"))
    assert moves(made) == []
    assert unsettled(made)


def test_a_saturday_move_that_was_made_leaves_nothing_open(made):
    made.page(3, "2026-09-28-sunday", ["1", "8", "5", "6", "7"], ["2", "4"],
              kickoffs={"5": SAT["5"]})
    made.log("gameday.log", digest(*WEEK3, **SAT_LOG))
    made.log("alert-sunday.log", digest(
        ["1", "8", "5", "6", "7"], ["2", "4"], day="2026-09-27",
        locked=("5",)))
    text = made.text()
    assert "In week 3 your lineup was the digest's." in text
    assert "What came of every move" not in text


def gap(made, path):
    s = made.build(answers=path)
    text = made.text(answers=path)
    assert "an open slot" not in text and "Added up" not in text
    assert "your lineup was the digest's" not in text
    assert "- What you had against the digest in week 3: it had no " \
        "projection for one of your starters, it left a slot open, or a " \
        "player was not matched" \
        in section(text, "Missing")
    return s.swaps


def test_an_unscored_starter_in_a_week_jeff_gave_is_not_an_open_slot(made):
    made.log("alert-sunday.log", digest(
        ["8", "5", "6", "7"], ["2", "4"], [("5", "4")],
        day="2026-09-27").replace("\nBEST LINEUP", NO_PROJECTION.replace(
            "Cal Cedar (WR)", "Eagles (TQB)")))
    assert gap(made, answer(made, GIVEN % FIVE)) == []


def test_an_unmatched_player_in_a_week_jeff_gave_is_not_an_open_slot(made):
    made.log("alert-sunday.log", digest(*WEEK3, day="2026-09-27").replace(
        "Kit Katsura", "Kit Nobodys"))
    assert gap(made, answer(made, GIVEN % FIVE)) == []


def test_an_unmatched_start_of_an_earlier_digest_does_not_crash(made):
    made.page(3, "2026-09-28-sunday", *UNMADE, kickoffs=SAT)
    made.log("gameday.log", digest(*WEEK3, **SAT_LOG).replace(
        "Eli Elm", "Eli Oak"))
    made.log("alert-sunday.log", digest(
        *UNMADE, day="2026-09-27", locked=tuple(CAST)).replace(
            "Eli Elm", "Eli Oak"))
    path = answer(made, GIVEN % FIVE.replace("Abe Alder", "Cal Cedar"))
    assert gap(made, path) == []


def test_a_week_jeff_gave_without_a_kickoff_time_is_not_counted(made):
    """His word settles the lineup, not whether the advice came in time."""
    made.page(3, "2026-09-28-sunday", *UNMADE,
              kickoffs={"5": "Time to be announced"})
    made.log("alert-sunday.log", digest(*WEEK3, day="2026-09-27"))
    path = answer(made, GIVEN % FIVE)
    assert [tuple(x) for x in made.build(answers=path).swaps] == [
        (3, "Eli Elm", "Abe Alder", 5, "no kickoff")]
    text = made.text(answers=path)
    assert "Added up" not in text and "may have come too late" in text


def test_the_digests_own_pairs_are_kept_in_a_week_jeff_gave(made):
    """Saturday: Alder for Katsura, both played. Sunday: Elm for Cedar. By
    name it would be Alder against Cedar."""
    made.page(3, "2026-09-28-sunday", *UNMADE,
              kickoffs={"2": SAT["2"], "8": SAT["8"]})
    made.log("gameday.log", digest(
        ["1", "2", "4", "6", "7"], ["8", "5"], [("2", "8")], **SAT_LOG))
    made.log("alert-sunday.log", digest(
        ["1", "8", "5", "6", "7"], ["2", "4"], [("5", "4")],
        day="2026-09-27", locked=("2", "8")))
    path = answer(made, GIVEN % FIVE.replace("Abe Alder", "Cal Cedar"))
    assert sorted(tuple(x) for x in made.build(answers=path).swaps) == [
        (3, "Abe Alder", "Kit Katsura", -10, ""),
        (3, "Eli Elm", "Cal Cedar", 7, "")]


@pytest.mark.parametrize("locked, who", [
    (("4",), "Cal Cedar had already played when the digest of Sunday 11:45 "
             "came, and it had him in the lineup"),
    (("2",), "Abe Alder had already played when the digest of Sunday 11:45 "
             "came, and it had him on the bench")])
def test_an_answer_against_a_locked_lineup_stops(made, locked, who):
    made.log("alert-sunday.log", digest(*UNMADE, day="2026-09-27",
                                        locked=locked))
    with pytest.raises(ValueError, match=who):
        made.build(answers=answer(made, GIVEN % FIVE))


# --- after the third review --------------------------------------------------------------

def test_a_pair_of_two_positions_is_no_pair_in_a_week_jeff_gave(made):
    """The table goes by lineup order: Elm is beside the kicker he can't
    replace, and the other kicker beside the open slot."""
    made.page(3, "2026-09-28-sunday", ["1", "8", "6", "7"], ["2", "5", "10"])
    made.log("alert-sunday.log", digest(
        ["1", "8", "5", "10", "7"], ["2", "6"], [("5", "6"), ("10", None)],
        day="2026-09-27"))
    path = answer(made, GIVEN % FIVE)
    assert [tuple(x) for x in made.build(answers=path).swaps] == [
        (3, "Eli Elm", "Abe Alder", 5, ""),
        (3, "Gil Gum (K)", "Fay Fir (K)", -1, "")]


def test_a_slot_the_digest_could_not_fill_is_not_its_advice(made):
    text = digest(["1", "8", "6", "7"], ["2"], day="2026-09-27").replace(
        "\n\nBENCH", "\n  FLEX2  -- UNFILLED\n\nBENCH")
    assert "UNFILLED" in text
    made.log("alert-sunday.log", text)
    assert gap(made, answer(made, GIVEN % FIVE)) == []


@pytest.mark.parametrize("given", [True, False])
def test_a_starter_on_a_bye_is_never_too_late(made, given):
    made.page(3, "2026-09-28-sunday", *UNMADE, kickoffs={"4": ""})
    page = made.season_dir / "wk03" / "2026-09-28-sunday" / "roster.txt"
    text = page.read_text()
    assert "Cal Cedar WR • DET\tKC\t" in text
    page.write_text(text.replace("• DET\tKC\t", "• DET\tBYE\t"))
    made.log("alert-sunday.log", digest(*WEEK3, day="2026-09-27"))
    path = answer(made, GIVEN % FIVE.replace("Abe Alder", "Cal Cedar"))
    s = made.build(answers=path if given else None)
    assert [tuple(x) for x in s.swaps] == [(3, "Eli Elm", "Cal Cedar", 7, "")]


@pytest.mark.parametrize("bench, sit, given, move", [
    (["2", "8"], "8", "Kit Katsura", ("Eli Elm", "Kit Katsura", -5, "")),
    (["2"], None, "Abe Alder", ("Eli Elm", "Abe Alder", 5, ""))])
def test_an_unscored_starter_who_had_played_hides_nothing(made, bench, sit,
                                                          given, move):
    """The digest holds him in its best lineup, so there is no gap."""
    made.log("alert-sunday.log", digest(
        ["1", "5", "4", "6", "7"], bench, [("5", sit)], day="2026-09-27",
        locked=("4",)).replace("\nBEST LINEUP", NO_PROJECTION))
    path = answer(made, GIVEN % FIVE.replace(
        "Abe Alder, Kit Katsura", "Cal Cedar, " + given))
    s = made.build(answers=path)
    assert [tuple(x) for x in s.swaps] == [(3,) + move]
    assert not s.unclear


@pytest.mark.parametrize("trouble", [
    FileNotFoundError("no git"), subprocess.TimeoutExpired("git", 60),
    SimpleNamespace(returncode=128)])
def test_a_git_that_cannot_answer_is_said(made, capsys, monkeypatch, trouble):
    repo = made.root / "other"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    (repo / ".gitignore").write_text("data/weekly\n")

    def broken(*args, **kwargs):
        if isinstance(trouble, Exception):
            raise trouble
        return trouble
    monkeypatch.setattr(subprocess, "run", broken)
    assert cli.main(_args(made, repo / "data" / "weekly" / "2026")) == 1
    err = capsys.readouterr().err
    assert "git could not confirm that it ignores this folder" in err
    assert "Use data/weekly" not in err
    assert not (repo / "data").exists()
