"""A player who will not play is never a start, whatever CBS still projects for
him (board ec25415e, 2026-12-31).

CBS says it with an icon beside his name, and does not always zero his
projection. Doubtful and questionable are shown and stay Jeff's call; a label
nobody here can read is said. The week is tests/made_up_week.py, every player
invented; in it Ike Ivy (K, 8 points) and Jon Juniper (WR, 5.5) are better than
Fay Fir (K, 6) and Ben Birch (WR, 5), who start.
"""

import json
import os
import re

import pytest

import made_up_week as wk
from sffl import cbs_icons, cli
from sffl.league import load_league
from sffl.pool import score_week
from sffl.schema import PlayerProjection
from test_cli_alert import alert_env  # noqa: F401
from test_game_times import (FRIDAY, TUESDAY, _swaps, _week_moves,  # noqa: F401
                             _adds, _starts, digest, lineup, saved, week)

LG = load_league("leagues/sffl/2026.yaml")
IDS = dict((name, str(700001 + i)) for i, (name, _pos, _team) in enumerate(
    wk.STARTERS + wk.BENCH + wk.FREE))
OUT = "Injury Report: Knee: Out for Week 5 vs. Denver"
# Who is listed under WON'T PLAY (one line, with these tests' one bye).
ABSENT = re.compile(r"(?<=never a start:\n  ).*(?=\nCURRENT)")
WHOLE = [("Ben Birch", "Ike Ivy"), ("Fay Fir", "Jon Juniper")]


SATURDAY_NOON = "2026-10-10T15:15:00-04:00"        # 75 minutes before IND at CIN


def _label(folder, labels, stem="RB-WR-TE", rows=13, saved=SATURDAY_NOON, **more):
    """Write the labels file CBS's page `stem` was saved with."""
    path = os.path.join(str(folder), stem + ".icons.json")
    with open(path, "w") as fh:
        json.dump(dict({"rows_scanned": rows, "captured_at": saved, "icons": dict(
            (IDS[name], [{"icon": "icon-red_cross", "label": x} for x in (
                label if isinstance(label, list) else [label])])
            for name, label in labels.items())}, **more), fh)
    return path


def _all_labels(folder, labels, suffix="", **kw):
    for group in ("RB-WR-TE", "TQB", "K", "DST"):
        _label(folder, labels, group + suffix, **kw)


# --- `sffl lineup` ------------------------------------------------------------

@pytest.mark.parametrize("label,why", [
    (OUT, "Out (Knee; for week 5 vs. Denver)"),
    ("Injury Report: Knee: Injured Reserve. Expected Return - Week 9",
     "Injured Reserve (Knee; expected back week 9)"),
    ("Injury Report: Knee: Physically Unable to Perform",
     "Physically Unable to Perform (Knee)"),
    ("Suspension: Suspended for 3 games", "Suspended for 3 games"),
    ("Injury Report: Personal: Commissioner's exempt list for Week 5 at Denver",
     "Commissioner's exempt list (Personal; for week 5 at Denver)")])
def test_lineup_never_brings_in_a_player_cbs_has_out(lineup, label, why):
    assert _swaps(lineup(TUESDAY)[1]) == WHOLE
    code, out = lineup(TUESDAY, labels={"Ike Ivy": label})
    assert code == 0
    assert _swaps(out) == [("Ben Birch", "Jon Juniper")]
    assert "WON'T PLAY, so never a start:\n" in out
    assert "\n  Ike Ivy (K): %s\n" % why in out
    assert "Ike Ivy" not in out.split("OPTIMAL")[1]


def test_lineup_benches_a_starter_who_is_out_whatever_he_projects(lineup):
    # 9 points, the best of the backs.
    code, out = lineup(TUESDAY, labels={"Abe Alder": OUT})
    assert code == 0 and "Abe Alder" in [bench for bench, _s in _swaps(out)]
    assert "OPTIMAL (61.50 pts)" in out             # 66.50 with him


def test_lineup_leaves_a_starter_nobody_can_replace_and_says_so(lineup):
    code, out = lineup(TUESDAY, labels={"Ike Ivy": OUT, "Fay Fir": OUT})
    assert code == 0 and _swaps(out) == [("Ben Birch", "Jon Juniper")]
    assert ("  Fay Fir (K) STAYS IN and won't play: nobody on your bench can "
            "take his place. Pick somebody up." in out)
    assert "Fay Fir" not in re.search("OPTIMAL.*", out).group()
    assert "OPTIMAL (58.50 pts)" in out


@pytest.mark.parametrize("word", ["Questionable", "Doubtful"])
def test_lineup_shows_a_doubtful_player_and_leaves_him_to_jeff(lineup, word):
    label = "Injury Report: Hip: %s for Week 5 vs. Las Vegas" % word
    code, out = lineup(TUESDAY, labels={"Ike Ivy": label, "Fay Fir": label})
    assert code == 0 and _swaps(out) == WHOLE       # the plan does not change
    call = out.split("YOUR CALL, he may not play:")[1]
    said = "%s (Hip; for week 5 vs. Las Vegas). This plan " % word
    assert "Ike Ivy (K): " + said + "starts him." in call
    assert "Fay Fir (K): " + said + "benches him." in call
    assert ABSENT.findall(out) == ["Hal Hickory (RB): on a bye"]


@pytest.mark.parametrize("label,said", [
    ("Injury Report: Personal: Roster Exemption",
     "CBS's label for Ike Ivy is one this can't read: \"Injury Report: "
     "Personal: Roster Exemption\"."),
    (None, "CBS's label for Ike Ivy couldn't be read on the team page.")])
def test_lineup_says_when_it_cannot_tell(lineup, label, said):
    code, out = lineup(TUESDAY, labels={"Ike Ivy": label})
    assert code == 0 and _swaps(out) == WHOLE
    assert "CAN'T TELL: %s Check on CBS if he plays." % said in out


def test_lineup_ignores_a_label_for_another_week(lineup):
    code, out = lineup(TUESDAY, labels={"Ike Ivy": OUT.replace("5", "4")})
    assert _swaps(out) == WHOLE and "Ike Ivy (K)" not in out


def test_lineup_believes_the_saved_page_when_the_team_page_is_silent(
        lineup, saved):
    _all_labels(saved.tmp, {"Ike Ivy": OUT})
    code, out = lineup(TUESDAY)
    assert _swaps(out) == [("Ben Birch", "Jon Juniper")]
    assert ("Ike Ivy (K): Out on the saved projections page; the team page "
            "shows no label now. If he was cleared, save the projection pages "
            "again" in out)
    assert "team page only" not in out


def test_lineup_takes_the_team_page_over_an_older_saved_page(lineup, saved):
    _all_labels(saved.tmp, {"Ike Ivy": OUT})
    code, out = lineup(TUESDAY, labels={
        "Ike Ivy": "Injury Report: Knee: Questionable for Week 5 vs. Denver"})
    assert _swaps(out) == WHOLE
    assert ABSENT.findall(out) == ["Hal Hickory (RB): on a bye"]
    assert "Ike Ivy (K): Questionable (Knee; for week 5 vs. Denver)" in out


def test_lineup_says_when_the_saved_pages_have_no_labels(lineup):
    out = lineup(TUESDAY)[1]
    assert ("checked on CBS's team page only for: RB-WR-TE (no injury labels "
            "are saved beside RB-WR-TE), TQB (" in out)


def test_lineup_never_brings_in_a_player_on_a_bye(lineup, monkeypatch):
    monkeypatch.setitem(wk.POINTS, "Hal Hickory", 20)
    code, out = lineup(TUESDAY)
    assert _swaps(out) == WHOLE
    assert "Hal Hickory (RB): on a bye" in out


@pytest.mark.parametrize("name,swaps", [
    ("Ike Ivy", [("Ben Birch", "Jon Juniper")]), ("Fay Fir", WHOLE)])
def test_lineup_needs_no_projection_for_a_player_who_is_out(
        lineup, monkeypatch, name, swaps):
    from sffl import cbs_weekly
    real = cbs_weekly.parse

    def scored(patch, _statuses=None):
        patch.setattr("sffl.cbs_weekly.parse", lambda *a, **k: [
            p for p in real(*a, **k) if p.name != name])
        patch.setattr("sffl.pool.score_week",
                      lambda _lg, p, _c=None: float(wk.POINTS[p.name]))
    monkeypatch.setattr("test_game_times._scored", scored)
    code, out = lineup(TUESDAY)
    assert code == 1 and "REFUSING: 1 rostered player(s) have no proj" in out
    code, out = lineup(TUESDAY, labels={name: OUT})
    assert code == 0 and _swaps(out) == swaps


def test_a_locked_player_who_is_out_stays_and_is_named(lineup):
    code, out = lineup(FRIDAY, labels={"Ben Birch": OUT})
    assert code == 0 and _swaps(out) == [("Fay Fir", "Ike Ivy")]
    assert "LOCKED, can't be moved: Eagles, Ben Birch [Out] (starting)." in out
    assert ABSENT.findall(out) == ["Hal Hickory (RB): on a bye"]
    assert "STAYS IN" not in out


def test_lineup_refuses_a_plan_that_does_not_fit_the_page(lineup, monkeypatch):
    def no(*_a):
        raise ValueError("target lineup has 7 starters but the page shows 8")
    monkeypatch.setattr("sffl.lineup_write.plan_swaps", no)
    code, out = lineup(TUESDAY)
    assert code == 1 and "PLAN" not in out
    assert "REFUSING: target lineup has 7 starters" in out


def test_confirm_with_a_ruled_out_player_still_needs_a_person(
        lineup, monkeypatch):
    monkeypatch.setattr("sys.stdin.isatty", lambda: False, raising=False)
    code, out = lineup(TUESDAY, "--confirm", labels={"Ike Ivy": OUT})
    assert code == 1 and "not an interactive terminal" in out


# --- `sffl week` --------------------------------------------------------------

def test_week_reads_the_labels_saved_beside_its_pages(week, saved):
    assert _week_moves(week(TUESDAY)) == [
        ("Ike Ivy", "Ben Birch"), ("Jon Juniper", "Fay Fir")]
    _all_labels(saved.tmp, {"Ike Ivy": OUT, "Kit Katsura": OUT})
    out = week(TUESDAY)
    assert _week_moves(out) == [("Jon Juniper", "Ben Birch")]
    assert "Ike Ivy is O - excluded from the lineup, he will not play" in out
    assert "1 excluded from waivers, will not play: Kit Katsura (O)\n" in out
    assert "CAN'T TELL" not in out


def test_week_says_when_a_page_has_no_labels(week):
    assert ("CAN'T TELL WHO IS OUT on the K page: no injury labels are saved "
            "beside K. Check on CBS before you follow this." in week(TUESDAY))


def test_week_says_a_label_it_cannot_read(week, saved):
    _all_labels(saved.tmp, {"Ike Ivy": "Injury Report: Personal: Roster "
                            "Exemption", "Kit Katsura": "Injury Report: X: Y"})
    out = week(TUESDAY)
    assert "CAN'T READ CBS's label for Ike Ivy: \"Injury Report: Personal" \
        in out
    assert "label for Kit" not in out               # nobody of Jeff's


def test_week_never_starts_a_player_on_a_bye(week, monkeypatch):
    monkeypatch.setitem(wk.POINTS, "Hal Hickory", 20)
    out = week(TUESDAY)
    assert "Hal Hickory" not in [start for start, _bench in _week_moves(out)]
    assert "Hal Hickory is on a bye - excluded from the lineup" in out


def test_a_player_who_is_out_still_takes_up_a_place_on_the_team(week, saved):
    # 13 of 13: a pickup needs a drop, also with one of them out.
    _all_labels(saved.tmp, {"Ike Ivy": OUT})
    out = week(TUESDAY)
    assert "(open spot)" not in out
    assert "Hal Hickory is on a bye - excluded from the lineup" in out


def test_week_names_only_the_best_of_the_free_agents_who_are_out(
        week, saved, monkeypatch):
    names = ["Oak %s" % c for c in "Ash Bay Cob Dew Elk Fig Gem".split()]
    monkeypatch.setattr(wk, "FREE", wk.FREE + [(n, "RB", "CIN") for n in names])
    for i, name in enumerate(names):
        monkeypatch.setitem(wk.POINTS, name, i)
        monkeypatch.setitem(IDS, name, str(700019 + i))
    _all_labels(saved.tmp, dict((n, OUT) for n in names))
    assert ("  7 excluded from waivers, will not play: Oak Gem (O), Oak Fig "
            "(O), Oak Elk (O), Oak Dew (O), Oak Cob (O) and 2 more\n" in week(TUESDAY))


# --- the digest ---------------------------------------------------------------

def _digest(digest, labels, roster=None, saved=SATURDAY_NOON):
    folder = digest.env.tmp
    _all_labels(folder, labels, "-made-up", saved=saved)
    _label(folder, labels if roster is None else roster, "team", saved=saved)
    return digest(TUESDAY, "friday", flags=("--cbs-designations",))


def test_the_digest_never_starts_a_reserve_who_is_out_or_on_a_bye(
        digest, monkeypatch):
    monkeypatch.setitem(wk.POINTS, "Hal Hickory", 20)
    assert _starts(_digest(digest, {})) == ["Ike Ivy", "Jon Juniper"]
    out = _digest(digest, {"Ike Ivy": OUT})
    assert _starts(out) == ["Jon Juniper"]
    assert "  - Ike Ivy (O)" in out


def test_a_pickup_is_worth_what_he_adds_when_the_starter_is_out(
        digest, monkeypatch):
    # The Broncos are out with 5 points still on the page: the Bills' 7 are
    # all gain, not 2.
    out = _digest(digest, {"Broncos": OUT})
    assert re.search(r"\+7\.00 +ADD  Bills", out)


def test_the_team_pages_label_counts_when_the_projections_pages_is_lost(digest):
    folder = digest.env.tmp
    out = _digest(digest, {}, roster={"Ike Ivy": OUT})
    assert _starts(out) == ["Jon Juniper"]
    os.remove(str(folder / "K-made-up.icons.json"))
    out = digest(TUESDAY, "friday", flags=("--cbs-designations",))
    assert _starts(out) == ["Jon Juniper"]
    assert "CBS DESIGNATIONS UNAVAILABLE on 1 page(s)" in out
    assert "no injury labels are saved beside K-made-up" in out


# --- the pieces they share ----------------------------------------------------

def test_a_defense_on_a_bye_scores_nothing():
    # CBS's bye row is all zeros, which the bands read as a shutout.
    def dst(opp):
        return PlayerProjection(
            name="Lions", team="DET", pos="DST", source="cbs", opp=opp,
            source_year=2026, games=1,
            stats={"def_pa": 0.0, "def_ya": 0.0})
    from sffl.calibrate import load_curves
    for curves in (None, load_curves("calibration/2025.yaml")):
        assert score_week(LG, dst("BYE"), curves) == 0.0
        assert score_week(LG, dst("@CHI"), curves) > 5


def _page(tmp_path, labels, **kw):
    text = tmp_path / "RB-WR-TE.txt"
    text.write_text("a page")
    side = _label(tmp_path, labels, **kw)
    return str(text), side


def _row(name="Abe Alder", status=""):
    return PlayerProjection(name=name, team="IND", pos="RB", source="cbs",
                            source_year=2026, games=1, player_id=IDS[name],
                            status=status)


def test_mark_page_sets_the_status_and_reports_what_it_cannot_read(tmp_path):
    text, _side = _page(tmp_path, {
        "Abe Alder": OUT, "Gus Gum": "Injury Report: Personal: Roster Exemption"})
    rows = [_row(), _row("Gus Gum")]
    got = cbs_icons.mark_page(rows, text, 5, {})
    assert got.problem is None and [p.status for p in rows] == ["O", ""]
    assert got.unreadable == [
        ("Gus Gum", "Injury Report: Personal: Roster Exemption")]


def test_labels_older_than_their_page_are_not_used(tmp_path):
    text, side = _page(tmp_path, {"Abe Alder": OUT})
    os.utime(side, (os.path.getmtime(text) - 3600,) * 2)
    row = _row()
    assert cbs_icons.mark_page([row], text, 5, {}).problem == \
        "the labels are older than the page"
    assert row.status == ""


@pytest.mark.parametrize("change,problem", [
    ({"rows_scanned": 300, "icons": {}}, "300 rows but no designation icon"),
    ({"rows_skipped": 7}, "the labels on 7 of 13 rows can't be told apart"),
    ({"icons": []}, "is not a CBS icon sidecar")])
def test_mark_page_says_when_the_labels_cannot_be_relied_on(
        tmp_path, change, problem):
    text, side = _page(tmp_path, {"Abe Alder": OUT})
    with open(side) as fh:
        data = dict(json.load(fh), **change)
    with open(side, "w") as fh:
        json.dump(data, fh)
    assert problem in cbs_icons.mark_page([_row()], text, 5, {}).problem


def test_tags_in_the_pages_own_text_need_no_labels_file(tmp_path):
    text = tmp_path / "copied.txt"
    text.write_text("a page")
    assert cbs_icons.mark_page([_row(status="Q")], str(text), 5, {}).problem is None
    assert "no injury labels are saved beside copied.txt" == \
        cbs_icons.mark_page([_row()], str(text), 5, {}).problem


def test_the_live_page_tells_no_label_from_one_it_cannot_place():
    labels, unclear = cbs_icons.live_labels([
        {"id": "1", "text": "a", "icons": []},
        {"id": "2", "text": "b", "icons": None},
        {"id": "3", "text": "c", "icons": [{"icon": "icon-red_cross",
                                            "label": OUT}]}])
    assert unclear == {"2"} and sorted(labels) == ["1", "3"]
    assert labels["1"] == [] and labels["3"][0].tag == "O"


def test_of_two_who_are_out_the_drop_is_the_one_cbs_rates_lower(
        digest, week, saved, monkeypatch):
    # Both count 0; Ike Ivy (8) stands above Jon Juniper (5.5) on the page.
    monkeypatch.setitem(wk.POINTS, "Hal Hickory", 20)
    labels = {"Ike Ivy": OUT, "Jon Juniper": OUT}
    out = _digest(digest, labels)
    assert "DROP Jon Juniper" in out and "DROP Ike Ivy" not in out
    _all_labels(saved.tmp, labels)
    # The last column of its pickup table.
    drops = set(re.findall(r"(?m)^ +\d+\.\d\d +\S+ +.+ \(\S+\) +(\S.*)$",
                           week(TUESDAY)))
    assert drops == {"Jon Juniper (out this week)"}


@pytest.mark.parametrize("where", ["projections", "team"])
def test_the_digest_says_a_label_it_cannot_read(digest, where):
    label = {"Ike Ivy": "Injury Report: Personal: Roster Exemption",
             "Kit Katsura": "Injury Report: X: Y"}
    out = _digest(digest, label if where == "projections" else {},
                  roster=label if where == "team" else {})
    assert _starts(out) == ["Ike Ivy", "Jon Juniper"]
    assert ("!! CAN'T READ CBS's label for Ike Ivy: \"Injury Report: Personal: "
            "Roster Exemption\". Check on CBS if he plays." in out)
    assert "label for Kit" not in out               # nobody of Jeff's
    assert "UNAVAILABLE" not in out


# --- CBS's plain "Inactive" ---------------------------------------------------
#
# It names no week. Abe Alder (IND) and Fay Fir (CIN) play on Saturday at 16:30,
# Ike Ivy (KC) on Sunday at 16:25.

SATURDAY = "10 15:15"


def test_an_inactive_starter_is_out_on_game_day(lineup, week, saved):
    code, out = lineup(SATURDAY, labels={"Abe Alder": "Inactive"})
    assert "Abe Alder" in [bench for bench, _s in _swaps(out)]
    assert "\n  Abe Alder (RB): Inactive\n" in out
    _all_labels(saved.tmp, {"Abe Alder": "Inactive"})
    assert "Abe Alder is O - excluded" in week(SATURDAY)


def test_the_digest_leaves_an_inactive_starter_out(digest):
    folder = digest.env.tmp
    for stem in ("RB-WR-TE-made-up", "team"):
        _label(folder, {"Abe Alder": "Inactive"}, stem)
    for stem in ("TQB", "K", "DST"):
        _label(folder, {}, stem + "-made-up")
    out = digest(SATURDAY, "sunday", flags=("--cbs-designations",))
    assert "  - Abe Alder (O)" in out and "CAN'T READ" not in out
    assert "Abe Alder (IND) Inactive" in out            # INTEL
    # Next to a label that gives the reason, one line is enough.
    why = "Injury Report: Coach's Decision: Inactive for Week 5 at Cincinnati"
    _label(folder, {"Abe Alder": ["Inactive", why]}, "team")
    out = digest(SATURDAY, "sunday", flags=("--cbs-designations",))
    assert out.count("Abe Alder (IND) Inactive") == 1
    assert "Abe Alder (IND) Inactive / Coach's Decision" in out


def test_an_inactive_that_may_be_last_weeks_rules_nobody_out(
        lineup, week, saved, digest):
    said = ("CBS's label for Ike Ivy is one this can't read: \"Inactive (maybe "
            "from last week)\". Check on CBS if he plays.")
    # The day before his game.
    code, out = lineup(SATURDAY, labels={"Ike Ivy": "Inactive"})
    assert "Ike Ivy (K)" not in out and "CAN'T TELL: " + said in out
    _all_labels(saved.tmp, {"Ike Ivy": "Inactive"})
    out = week(SATURDAY)
    assert "Ike Ivy is O" not in out and "CAN'T READ CBS's label for Ike" in out
    folder = digest.env.tmp
    _all_labels(folder, {}, "-made-up")
    _label(folder, {"Ike Ivy": "Inactive"}, "team")
    out = digest(SATURDAY, "sunday", flags=("--cbs-designations",))
    assert "Ike Ivy (O)" not in out and "CAN'T READ CBS's label for Ike" in out
    # And on the Tuesday, when nobody has played.
    out = _digest(digest, {"Ike Ivy": "Inactive"},
                  saved="2026-10-06T16:45:00-04:00")
    assert "Ike Ivy (O)" not in out and "CAN'T READ CBS's label for Ike" in out


def test_when_an_inactive_counts():
    def tag(saved, *labels, **kw):
        icons = [cbs_icons.parse_icon("icon-news-inactives", x) for x in labels]
        found = cbs_icons.designation(
            cbs_icons.settle_inactive(icons, 5, saved, **kw), 5)
        return found.tag if found else None
    noon = wk.at("11 11:45")
    one = wk.at("11 13:00")
    assert tag(noon, "Inactive", kickoff=one) == "O"
    assert tag(noon, "Inactive") == "O"                     # kickoff not known
    assert tag(wk.at("12 23:00"), "Inactive", kickoff=one) == "O"   # played
    assert tag(noon, "Inactive", kickoff=wk.at("11 20:20")) == ""
    assert tag(noon, "Inactive", kickoff="BYE") == ""
    assert tag(wk.at("06 16:45"), "Inactive") == ""         # Tuesday
    assert tag(None, "Inactive", kickoff=one) == ""         # saved when?
    last = "Injury Report: Knee: Inactive for Week 4 at Denver"
    assert tag(noon, "Inactive", last, kickoff=one) == ""
    doubtful = "Injury Report: Ill: Doubtful for Week 5 vs. Denver"
    assert tag(noon, doubtful, "Inactive", kickoff=one) == "O"


def test_the_pages_own_time_is_read_as_eastern(tmp_path):
    path = _label(tmp_path, {}, saved="2026-10-11T08:45:00-07:00")
    assert cbs_icons.read_sidecar(path).saved == wk.at("11 11:45")
    for bad in (None, "", "yesterday", 7):
        path = _label(tmp_path, {}, saved=bad)
        assert cbs_icons.read_sidecar(path).saved is None


def test_an_icon_nobody_knows_is_said_not_dropped(tmp_path, lineup):
    icon = cbs_icons.parse_icon("icon-new-thing", "Load Management")
    assert cbs_icons.unread_labels([icon], 5) == ["Load Management"]
    assert cbs_icons.unread_labels([cbs_icons.parse_icon("icon-x", "")], 5) == [
        "icon-x"]
    # Beside a label that can be read too, unless that one has him out.
    q, out = (cbs_icons.parse_icon("icon-red_cross", x) for x in (
        "Injury Report: Hip: Questionable for Week 5 vs. Denver", OUT))
    assert cbs_icons.unread_labels([q, icon], 5) == ["Load Management"]
    assert cbs_icons.unread_labels([out, icon], 5) == []
    # News and trends say nothing about playing.
    assert cbs_icons.unread_labels(
        [cbs_icons.parse_icon("icon-news-note-hot", "Status: Hot Player"),
         cbs_icons.parse_icon("icon-news-note-recent", "Update: X")], 5) == []
    code, said = lineup(TUESDAY, labels={"Ike Ivy": "Load Management"})
    assert _swaps(said) == WHOLE
    assert "one this can't read: \"Load Management\"" in said
    # A page full of them is still a page without designations.
    side = cbs_icons.read_sidecar(_label(tmp_path, {"Ike Ivy": "New"},
                                         rows=300))
    assert side.designations == 1                   # icon-red_cross is known
    assert cbs_icons._parsed({"rows_scanned": 1, "icons": {"1": [
        {"icon": "icon-x", "label": "New"}]}}, "p").designations == 0


# --- the review's other points ------------------------------------------------

def test_lineup_says_when_the_team_page_has_no_icons_at_all(
        lineup, monkeypatch):
    assert "no icon beside anybody" not in lineup(TUESDAY)[1]
    real = cbs_icons.live_labels
    monkeypatch.setattr(cbs_icons, "live_labels", lambda rows: real(
        [dict(r, icons=[]) for r in rows]))
    code, out = lineup(TUESDAY)
    assert code == 0
    assert ("CAN'T TELL: the team page shows no icon beside anybody, so CBS "
            "may have changed it. Check on CBS who plays." in out)


def test_a_few_unclear_rows_dont_spoil_the_page(
        digest, week, saved, lineup, monkeypatch):
    folder = digest.env.tmp
    _all_labels(folder, {"Ike Ivy": OUT}, "-made-up", rows_skipped=1)
    _label(folder, {}, "team", rows_skipped=1)
    codes, run = [], digest.env.run
    monkeypatch.setattr(digest.env, "run", lambda *a: codes.append(run(*a))
                        or codes[-1])
    out = digest(TUESDAY, "friday", flags=("--cbs-designations",))
    assert codes[0][0] == 0
    assert digest.env.job_calls[-1]["severity"] == "warning"
    assert _starts(out) == ["Jon Juniper"]              # the rest still counts
    assert ("!! SOME LABELS on CBS's K page can't be told apart (1 of 13 rows)"
            in out)
    assert "SOME LABELS on CBS's roster page" in out
    assert "UNAVAILABLE" not in out
    _all_labels(saved.tmp, {"Ike Ivy": OUT}, rows_skipped=1)
    out = week(TUESDAY)
    assert "SOME LABELS on the K page can't be told apart (1 of 13" in out
    assert "CAN'T TELL" not in out and "Ike Ivy is O" in out
    out = lineup(TUESDAY)[1]
    assert "Some labels can't be told apart on the saved pages: RB-WR-TE (1" \
        in out
    assert "team page only" not in out


def test_a_readable_label_counts_beside_an_unclear_row():
    clear = {"id": "1", "text": "a", "icons": [{"icon": "icon-red_cross",
                                                "label": OUT}]}
    blur = {"id": "1", "text": "a", "icons": None}
    labels, unclear = cbs_icons.live_labels([blur, clear])
    assert labels["1"][0].tag == "O" and unclear == set()
    # A second row without any label settles nothing.
    assert cbs_icons.live_labels([blur, dict(clear, icons=[])])[1] == {"1"}


@pytest.mark.parametrize("bad", [7, ["Out"], {"a": 1}, True])
def test_a_label_that_is_not_text_stops_nothing(tmp_path, digest, bad):
    text, _side = _page(tmp_path, {"Abe Alder": [bad]})
    assert "is not text" in cbs_icons.mark_page([_row()], text, 5, {}).problem
    out = _digest(digest, {"Ike Ivy": [bad]})
    assert "CBS DESIGNATIONS UNAVAILABLE on 5 page(s)" in out


def test_a_drop_who_only_misses_this_week_is_marked(digest, week, saved):
    out = _digest(digest, {"Gus Gum": OUT})
    assert "DROP Hal Hickory (on a bye this week)" in out
    out = week(TUESDAY)
    assert "Hal Hickory (on a bye this week)" in out
    assert cli._drop_name("Gus Gum", _row("Gus Gum", "IR")) == \
        "Gus Gum (out this week)"
    assert cli._drop_name("Gus Gum", _row("Gus Gum", "Q")) == "Gus Gum"
    assert cli._drop_name("Gus Gum", None) == "Gus Gum"


def test_the_defense_page_says_which_team_qb_is_on_a_bye():
    from sffl.cbs_weekly import settle_team_qb_byes

    def row(pos, team, opp):
        return PlayerProjection(name=team, team=team, pos=pos, source="cbs",
                                source_year=2026, games=1, opp=opp)
    rows = [row("TQB", "IND", "DET"), row("DST", "IND", "BYE"),
            row("TQB", "CHI", "BYE"), row("DST", "CHI", "@GB"),
            row("TQB", "MIA", "BUF"), row("DST", "MIA", "@NYJ"),
            row("TQB", "SEA", "BYE"), row("RB", "IND", "DET")]
    settle_team_qb_byes(rows)
    assert [r.opp for r in rows if r.pos != "DST"] == [
        "BYE", "@GB", "BUF", "BYE", "DET"]


def test_a_team_qb_on_a_bye_is_no_start_anywhere(
        digest, week, lineup, monkeypatch):
    # The Team QB page still gives the Eagles a game; the defense page doesn't.
    from sffl import cbs_weekly
    real = cbs_weekly.parse

    def parse(*a, **kw):
        rows = real(*a, **kw)
        if kw.get("group") == "DST":
            rows.append(PlayerProjection(
                name="Philly", team="PHI", pos="DST", source="cbs", opp="BYE",
                source_year=2026, games=1, player_id="799999", avail="Owner"))
        return rows
    monkeypatch.setattr("test_game_times._scored", lambda patch, _s=None: (
        patch.setattr("sffl.cbs_weekly.parse", parse),
        patch.setattr("sffl.pool.score_week", lambda _lg, p, _c=None: 0.0
                      if p.on_bye() else float(wk.POINTS[p.name]))))
    out = lineup(TUESDAY)[1]
    assert "Eagles (TQB): on a bye" in out
    assert "BENCH   Eagles" in out and "START   Lions" in out
    assert "Lions" in _starts(digest(TUESDAY))
    assert "Eagles is on a bye" in week(TUESDAY)
