"""sffl.gamelogs: CBS results pages -> game-log CSVs.

Every page here is constructed: invented players, teams, ids and numbers, in
the layout of a real results page (tab rows with an `id=` prefix, the column
header the profile pins, FPTS AVG then FPTS TOTAL at the end).
"""

import csv
import os

import pytest

from sffl import cli, gamelogs
from sffl.league import load_league
from sffl.weekly import load_weekly

HEADERS = {
    "RB-WR-TE": "ACTION AVAIL PLAYER OPP OVP BYE ROST START EXPERT ATT YDS AVG "
                "TD TAR REC YDS AVG TD LOST AVG TOTAL",
    "TQB": "ACTION AVAIL PLAYER OPP OVP BYE ROST START EXPERT ATT COMP YDS TD "
           "INT ATT YDS AVG TD LOST AVG TOTAL",
    "DST": "ACTION AVAIL PLAYER OPP OVP BYE ROST START SACK FUM INT DWN TD STY "
           "AVG TOTAL AVG TOTAL AVG TOTAL",
    "K": "ACTION AVAIL PLAYER OPP OVP BYE ROST START EXPERT FG ATT FG ATT FG "
         "ATT FG ATT FG ATT FG ATT XP ATT AVG TOTAL",
}


def _page(group, rows, header=None):
    """A results page: nav text, the header labels one per line (as the
    capture saves them, with tab-only lines between), then the rows."""
    labels = (header or HEADERS[group]).split()
    lines = ["League", "Player Stats", "RUSHING", "FPTS", ""]
    for label in labels:
        lines += [label, "\t"]
    for pid, avail, cell, tokens in rows:
        prefix = "id=%s\t" % pid if pid else ""
        lines.append("%s\t%s\t%s\t%s" % (prefix, avail, cell,
                                         "\t".join(str(t) for t in tokens)))
    lines.append("REPORT UPDATED AS OF 12/15/26 4:40 PM EST")
    return "\n".join(lines) + "\n"


def _flex(opp, rush=(0, 0, "0.0", 0), rec=(0, 0, 0, "0.0", 0), lost=0,
          fpts=("0.00", 0)):
    return [opp, 10, 7, 50, 40, "N/R"] + list(rush) + list(rec) + [lost] \
        + list(fpts)


# Pat Example: 80 rush yds (3) + 1 rush TD (3) + 2 rec for 10 (0) = 6; CBS
# says 8 (a 3-35 yard TD's +2 bonus is not on the page): an "under".
# Lee Sample: 5 rec (2) for 60 yds (1) = 3, CBS 3: exact.
# Sam Bench: did not play ("-"). Ray Bye: his team's bye.
# Dee Zero: played, scored 0.00: kept.
FLEX_ROWS = [
    ("101", "W (12/16)", "Pat Example RB • AAA ",
     _flex("BBB", (14, 80, "5.7", 1), (3, 2, 10, "5.0", 0), 0, ("8.00", 8))),
    ("102", "Team Uno", "Lee Sample WR • BBB",
     _flex("@AAA", rec=(7, 5, 60, "12.0", 0), fpts=("3.00", 3))),
    ("103", "FA", "Sam Bench TE • AAA ", _flex("BBB", fpts=("-", 0))),
    ("104", "FA", "Ray Bye RB • CCC", _flex("BYE", fpts=("-", 0))),
    ("105", "FA", "Dee Zero WR • BBB", _flex("@AAA", fpts=("0.00", 0))),
    ("106", "FA", "Kim Dual RB,WR • BBB", _flex("@AAA", (3, 12, "4.0", 0),
                                                fpts=("0.00", 0))),
]

# 32 att, 21 cmp (3), 230 yds (2), 2 TD (10), 1 INT (-1), 20 rush yds = 14;
# CBS 15 (a long-TD bonus): under.
TQB_ROWS = [
    ("201", "Team Uno", "Alphas TQB • AAA ",
     ["BBB", "---", 7, 100, 90, "N/R", 32, 21, 230, 2, 1, 4, 20, "5.0", 0, 0,
      "15.00", 15]),
    ("202", "FA", "Gammas TQB • CCC", ["BYE", "---", 9, 0, 0, "N/R"]
     + [0] * 7 + ["0.0", 0, 0, "-", 0]),
]

# 4 sacks (4) + 1 fum (1) + 1 int (1), 230 yds (4), 9 pts (3) = 13: exact.
DST_ROWS = [
    ("301", "Team Uno", "Alphas DST • AAA",
     ["BBB", 20, 7, 90, 80, 4, 1, 1, 3, 0, 0, "230.00", 230, "9.00", 9,
      "13.00", 13]),
]

# 20-29 1 of 1 (2), 30-39 1 of 2 (3, one sub-50 miss -1), 50+ 0 of 1 (no
# penalty), XP 2 of 2 (2) = 6: exact.
K_ROWS = [
    ("401", "Team Uno", "Kai Kicker K • AAA ",
     ["BBB", 12, 7, 80, 70, 3, 2, 4, 0, 0, 1, 1, 1, 2, 0, 0, 0, 1, 2, 2,
      "6.00", 6]),
]

PAGES = {"RB-WR-TE": FLEX_ROWS, "TQB": TQB_ROWS, "DST": DST_ROWS,
         "K": K_ROWS}


def _unit(season_dir, week, unit, pages=PAGES, skip=()):
    folder = season_dir / ("wk%02d" % week) / unit
    folder.mkdir(parents=True)
    for group, rows in pages.items():
        if group in skip:
            continue
        (folder / gamelogs.results_file(group)).write_text(_page(group, rows))
    return folder


def _read(path):
    with open(path, newline="") as fh:
        return list(csv.DictReader(fh))


def test_the_latest_complete_unit_wins_and_an_incomplete_one_is_skipped(
        tmp_path):
    season = tmp_path / "cbs-weekly"
    _unit(season, 1, "2026-09-15-results")
    _unit(season, 1, "2026-09-18-results")
    _unit(season, 1, "2026-09-20-sweep", skip=("K",))
    _unit(season, 2, "2026-09-22-results", skip=("DST",))
    (season / "wk02" / "2026-09-22-tuesday").mkdir()
    units, doubtful = gamelogs.find_results_units(str(season), 2026)
    assert sorted(units) == [1] and doubtful == []
    assert units[1].endswith("2026-09-18-results")


def test_build_writes_the_2025_format_played_rows_only(tmp_path):
    season = tmp_path / "cbs-weekly"
    _unit(season, 3, "2026-09-29-results")
    out = tmp_path / "logs"
    summary = gamelogs.build(str(season), str(out), weeks=[3, 4])
    assert summary["missing"] == [4]
    assert summary["weeks"] == {3: "2026-09-29-results"}
    assert summary["rows"] == {"RB": 2, "WR": 2, "TE": 0, "TQB": 1,
                               "DST": 1, "K": 1}
    assert summary["skipped"] == 3

    with open(str(out / "RB.csv")) as fh:
        assert fh.readline().strip() == ",".join(gamelogs.COLUMNS)
    rb = _read(str(out / "RB.csv"))
    assert [r["name"] for r in rb] == ["Pat Example", "Kim Dual"]
    pat = rb[0]
    assert (pat["player_id"], pat["team"], pat["week"], pat["cbs_fpts"]) == \
        ("101", "AAA", "3", "8")
    assert (pat["rush_yds"], pat["rush_td"], pat["rec_ct"],
            pat["rec_yds"]) == ("80", "1", "2", "10")
    wr = {r["name"]: r for r in _read(str(out / "WR.csv"))}
    assert set(wr) == {"Lee Sample", "Dee Zero"}  # a played zero is kept
    k = _read(str(out / "K.csv"))[0]
    assert (k["fg_u30"], k["fg_30_39"], k["fg_50_59"], k["fg_missed"],
            k["xp_made"]) == ("1", "1", "0", "1", "2")
    dst = _read(str(out / "DST.csv"))[0]
    assert (dst["def_sack"], dst["def_ya"], dst["def_pa"]) == \
        ("4", "230", "9")
    assert gamelogs.read_byes(str(out)) == {"CCC": {3}}
    assert gamelogs.read_weeks(str(out)) == [3]


def test_the_output_loads_and_the_engine_never_scores_over_cbs(tmp_path):
    season = tmp_path / "cbs-weekly"
    _unit(season, 3, "2026-09-29-results")
    out = tmp_path / "logs"
    gamelogs.build(str(season), str(out))
    lines = []
    for pos in gamelogs.POSITIONS:
        lines.extend(load_weekly(str(out / ("%s.csv" % pos))))
    lg = load_league("leagues/sffl/2026.yaml")
    check = gamelogs.score_check(lg, lines)
    assert check["RB"] == {"n": 2, "exact": 1, "under": 1, "over": 0}
    assert check["WR"] == {"n": 2, "exact": 2, "under": 0, "over": 0}
    assert check["TQB"] == {"n": 1, "exact": 0, "under": 1, "over": 0}
    assert check["DST"]["exact"] == 1
    assert check["K"]["exact"] == 1


def test_a_made_field_goal_under_20_yards_scores_what_cbs_pays(tmp_path):
    """Invented row: 1-19 1 of 1 (1), 40-49 1 of 1 (4), XP 3 of 3 (3) = 8.
    Summed into the 20-29 band it scored 9, one over CBS."""
    rows = [("402", "FA", "Sho Tkick K • BBB",
             ["@AAA", 12, 7, 80, 70, 3, 2, 2, 1, 1, 0, 0, 0, 0, 1, 1, 0, 0,
              3, 3, "8.00", 8])]
    season = tmp_path / "cbs-weekly"
    _unit(season, 3, "2026-09-29-results", pages=dict(PAGES, K=rows))
    out = tmp_path / "logs"
    gamelogs.build(str(season), str(out))
    k = _read(str(out / "K.csv"))[0]
    assert (k["fg_u20"], k["fg_u30"], k["fg_40_49"], k["fg_missed"]) == \
        ("1", "0", "1", "0")
    check = gamelogs.score_check(load_league("leagues/sffl/2026.yaml"),
                                 load_weekly(str(out / "K.csv")))
    assert check["K"] == {"n": 1, "exact": 1, "under": 0, "over": 0}


def test_a_swapped_column_header_is_refused(tmp_path):
    swapped = HEADERS["RB-WR-TE"].replace("TAR REC", "REC TAR")
    page = tmp_path / "results-RB-WR-TE.txt"
    page.write_text(_page("RB-WR-TE", FLEX_ROWS, header=swapped))
    with pytest.raises(ValueError, match="columns are not the ones"):
        gamelogs.parse_results_page(str(page), "RB-WR-TE", 3)


def test_a_missing_header_is_refused(tmp_path):
    page = tmp_path / "results-K.txt"
    page.write_text(_page("K", K_ROWS).replace("ACTION", "ACT"))
    with pytest.raises(ValueError, match=r"\(none\)"):
        gamelogs.parse_results_page(str(page), "K", 3)


def test_a_played_row_without_an_id_is_refused(tmp_path):
    rows = [("",) + FLEX_ROWS[0][1:]]
    page = tmp_path / "results-RB-WR-TE.txt"
    page.write_text(_page("RB-WR-TE", rows))
    with pytest.raises(ValueError, match="carries no CBS id"):
        gamelogs.parse_results_page(str(page), "RB-WR-TE", 3)


def test_a_repeated_id_is_refused(tmp_path):
    rows = [FLEX_ROWS[0], ("101",) + FLEX_ROWS[1][1:]]
    page = tmp_path / "results-RB-WR-TE.txt"
    page.write_text(_page("RB-WR-TE", rows))
    with pytest.raises(ValueError, match="appears twice"):
        gamelogs.parse_results_page(str(page), "RB-WR-TE", 3)


def test_a_shifted_row_is_refused_by_the_column_count(tmp_path):
    bad = list(FLEX_ROWS[0])
    bad[3] = bad[3][:-1]  # one column short
    page = tmp_path / "results-RB-WR-TE.txt"
    page.write_text(_page("RB-WR-TE", [tuple(bad)]))
    with pytest.raises(ValueError, match="tokens after the team code"):
        gamelogs.parse_results_page(str(page), "RB-WR-TE", 3)


def test_the_profile_header_matches_its_stat_maps():
    """Each group's header has one label per token the map reads after the
    team (OPP onward), plus ACTION, AVAIL and PLAYER."""
    import yaml
    with open(gamelogs.RESULTS_PROFILE) as fh:
        groups = yaml.safe_load(fh)["groups"]
    assert sorted(groups) == sorted(gamelogs.GROUPS)
    for name, g in groups.items():
        assert len(g["expect_header"]) == g["expect_tokens"] + 3, name
        assert g["expect_header"][-2:] == ["AVG", "TOTAL"], name
        assert " ".join(g["expect_header"]) == HEADERS[name], name


def test_the_cli_refuses_a_tracked_output_folder(tmp_path):
    with pytest.raises(ValueError, match="public"):
        cli._private_out_dir("docs/gamelogs")
    with pytest.raises(ValueError, match="public"):
        cli._private_out_dir(".")
    assert cli._private_out_dir("data/weekly/2026").endswith(
        os.path.join("data", "weekly", "2026"))
    assert cli._private_out_dir(str(tmp_path)) == os.path.realpath(
        str(tmp_path))


def test_the_cli_builds_and_reports(tmp_path, capsys):
    archive = tmp_path / "archive"
    _unit(archive / "2026" / "cbs-weekly", 3, "2026-09-29-results")
    out = tmp_path / "logs"
    rc = cli.main(["gamelogs", "--archive", str(archive), "--season", "2026",
                   "--out", str(out)])
    text = capsys.readouterr().out
    assert rc == 0
    assert "week  3  2026-09-29-results" in text
    assert "RB   n=2     exact 1     under 1     over 0" in text
    rc = cli.main(["gamelogs", "--archive", str(archive), "--season", "2026",
                   "--weeks", "3-4", "--out", str(out)])
    assert rc == 1
    assert "NO COMPLETE RESULTS UNIT for week(s) 4" in capsys.readouterr().out
