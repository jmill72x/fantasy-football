"""Fantasy's line on the JarvisOS Overview (`sffl.outside`, board e06aac0a).

The folder is always a scratch one. The scripts run for real at the end, with
a scratch HOME, stand-in pages for CBS and a stand-in `job-alert`.
"""

import datetime
import errno
import json
import os
import shutil
import signal
import stat
import subprocess
import sys

import pytest

from sffl import cli, gameday, outside
from sffl.outside import Line
from test_cli_alert import (_EVAN_MCPHERSON_K_ROW, _PATRIOTS_DST_ROW,
                            BOWERS_ID, CHASE_ID, DST_FIXTURE, K_FIXTURE,
                            PROJECTIONS_FIXTURE, ROSTER_FIXTURE, TQB_FIXTURE,
                            _fixture_plus_row, _make_bye_projection,
                            _make_bye_roster_row)
from test_gameday import CHRISTMAS, STUB, _games, _page

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
WEEK1 = datetime.date(2026, 9, 9)
FRIDAY = datetime.datetime(2026, 12, 25, 16, 50)      # week 16
OK = Line("Week 16: lineup set.", None)


class _League(object):
    season, last_week = 2026, 17


def _lines(today=FRIDAY.date(), tuesday=False, week=16, played=15,
           rec=(4, 11, 0), before=(4, 10, 0), week1=WEEK1, last_week=17, **kw):
    lineup = dict(signed_out=False, unread=False, unchecked=False,
                  starters_set=(8, 8), out=[], bye=[], changes=0)
    lineup.update(kw)
    found = outside.lines_for(today, tuesday, week, played, 2026, week1,
                              last_week, rec, before, **lineup)
    outside.payload(found, FRIDAY, 1)         # every one keeps the contract
    return [tuple(line) for line in found]


def _texts(**kw):
    return [text for text, _to in _lines(**kw)]


END = "The season ends Tue, Jan 5."
RECORD = "Lost week 15. The record is 4-11."


# --- the words --------------------------------------------------------------

def test_an_ordinary_friday():
    assert _lines() == [("Week 16: lineup set. " + END, None), (RECORD, None)]


@pytest.mark.parametrize("lineup,words", [
    (dict(out=["Al Bee"]), "Al Bee won't play."),
    (dict(out=["Al Bee", "Cy Dee"]), "2 starters won't play."),
    (dict(starters_set=(7, 8)), "1 starting slot is open."),
    (dict(starters_set=(6, 8), out=["Al Bee"]),
     "2 starting slots are open and Al Bee won't play."),
    (dict(bye=["Al Bee"]), "Al Bee is on a bye."),
    (dict(bye=["Al Bee", "Cy Dee"]), "2 starters are on a bye."),
    (dict(starters_set=(7, 8), out=["Al Bee"], bye=["Cy Dee"]),
     "3 starting spots need a player."),
    # A name that would break the contract gives way to the count.
    (dict(starters_set=(6, 8), out=["A" * 30]),
     "3 starting spots need a player."),
    # One that does not look like a name is never shown.
    (dict(out=["A" * 30]), "A" * 30 + " won't play."),
    (dict(out=["A" * 31]), "1 starter won't play."),
    (dict(out=["<b>x</b>"]), "1 starter won't play."),
    (dict(bye=["<b>x</b>"]), "1 starter is on a bye."),
    (dict(out=["Al <b>Bee</b>"]), "1 starter won't play."),
    (dict(out=["Al x.test/a"]), "1 starter won't play."),
    (dict(out=["[Al Bee](https://x.test)"]), "1 starter won't play."),
    (dict(out=["https://x.test/a"]), "1 starter won't play."),
    (dict(out=["x.test"]), "1 starter won't play."),
    (dict(out=["Al Bee x.test"]), "1 starter won't play."),
    (dict(out=["A.J. Bee"]), "A.J. Bee won't play."),
    (dict(out=["Al `Bee`"]), "1 starter won't play."),
    (dict(out=["Al B\u00e9e"]), "1 starter won't play."),
    (dict(out=["Al\nBee"]), "1 starter won't play."),
    (dict(out=["Al Bee\n"]), "1 starter won't play."),
    (dict(out=[""]), "1 starter won't play."),
    (dict(out=["Ja'Al St. Bee-Cy Jr."]), "Ja'Al St. Bee-Cy Jr. won't play."),
    (dict(out=["49ers"]), "49ers won't play."),
])
def test_a_lineup_that_needs_him_comes_first_and_opens_chat(lineup, words):
    assert _lines(**lineup) == [
        ("Week 16: the lineup needs you. " + words, "chat"),
        (RECORD, None), (END, None)]
    # On a Tuesday nothing is late yet, so the result leads and nothing asks.
    lines = _lines(tuesday=True, **lineup)
    assert lines[:2] == [
        (RECORD, None), ("Week 16: lineup not set yet. " + words, None)]


@pytest.mark.parametrize("lineup,words,to", [
    (dict(signed_out=True, unread=True),
     "CBS signed us out, so the lineup is not checked. Sign in on the Mac "
     "mini.", "chat"),
    (dict(unread=True), "the lineup could not be checked. The digest in the "
                        "Feed says why.", "chat"),
    (dict(unchecked=True), "the lineup could not be fully checked. The digest "
                           "says why.", "chat"),
    (dict(changes=1), "lineup set. The digest suggests 1 change.", None),
    (dict(changes=2), "lineup set. The digest suggests 2 changes.", None),
])
def test_the_other_things_it_can_say_about_the_lineup(lineup, words, to):
    assert _lines(**lineup)[0] == ("Week 16: " + words, to)


def test_only_a_digest_that_read_nothing_comes_before_tuesdays_result():
    assert _texts(tuesday=True, unchecked=True)[0] == RECORD
    assert _texts(tuesday=True, unread=True)[1] == RECORD
    assert _texts(tuesday=True, signed_out=True)[1] == RECORD


def test_a_problem_that_is_known_beats_one_that_is_not():
    assert "Al Bee won't play" in _texts(unchecked=True, out=["Al Bee"])[0]


TUESDAY = dict(today=datetime.date(2026, 12, 29), tuesday=True, week=17,
               played=16, before=(4, 11, 0))


@pytest.mark.parametrize("rec,first", [
    ((5, 11, 0), "Won week 16. The record is 5-11."),
    ((4, 12, 0), "Lost week 16. The record is 4-12."),
    ((4, 11, 1), "Tied week 16. The record is 4-11-1."),
])
def test_tuesday_opens_with_the_result(rec, first):
    assert _texts(rec=rec, **TUESDAY) == [
        first, "Week 17: lineup set. " + END]


def test_a_week_with_no_result():
    # The playoff games are entered by hand: 15 games after 16 weeks.
    assert _texts(rec=(4, 11, 0), **TUESDAY) == [
        "Week 16's result is not on CBS yet.", "Week 17: lineup set. " + END]
    # No record on the page at all: nothing is claimed.
    assert _texts(rec=None, **TUESDAY) == ["Week 17: lineup set. " + END]
    # The week before was never seen: the record, and no "Won".
    assert _texts(before=None) == [
        "Week 16: lineup set. " + END, "The record is 4-11."]
    # Two records more than a game apart say nothing about this week.
    assert _texts(before=(2, 12, 0))[1] == "The record is 4-11."
    # Before the first game there is no record to speak of.
    assert _texts(week=1, played=0, rec=(0, 0, 0), before=None,
                  today=datetime.date(2026, 9, 11)) == [
        "Week 1: lineup set. " + END]


@pytest.mark.parametrize("day,rec,lines", [
    ((2027, 1, 4), (5, 11, 0), None),
    ((2027, 1, 5), (6, 11, 0),
     ["Won week 17 and finished 6-11.",
      "The 2026 season is over. Next up: the 2027 draft."]),
    ((2027, 1, 8), (6, 11, 0),
     ["The 2026 season is over. You finished 6-11. Next up: the 2027 draft."]),
    ((2027, 2, 9), (6, 11, 0),
     ["The 2026 season is over. You finished 6-11. Next up: the 2027 draft."]),
    ((2027, 2, 9), None,
     ["The 2026 season is over. Next up: the 2027 draft."]),
])
def test_the_end_of_the_season_and_after(day, rec, lines):
    # Nothing about the lineup matters any more, a sign-out included.
    found = _texts(today=datetime.date(*day), week=17, rec=rec, played=17,
                   before=(5, 11, 0), signed_out=lines is not None)
    assert found == lines if lines else END in found[0]


def test_before_the_season_and_without_its_dates():
    assert _texts(today=datetime.date(2026, 9, 8)) == [
        "The 2026 season starts Wed, Sep 9."]
    for missing in (dict(week1=None), dict(last_week=None)):
        assert _texts(**missing) == ["Week 16: lineup set.", RECORD]
    with pytest.raises(ValueError):
        _lines(week1=datetime.date(2027, 9, 8))


def test_the_profile_ends_the_season_on_the_day_the_notes_give():
    from sffl.league import load_league
    lg = load_league(cli.DEFAULT_LEAGUE)
    assert outside.season_ends(WEEK1, lg.last_week) == datetime.date(2027, 1, 5)


def test_the_record_is_read_from_the_header_only():
    live = "Team\nManager\n(4 - 11 - 0)\n \nTRADES\nYEAR\n2026\nWEEK\n16\n"
    assert outside.record(live) == (4, 11, 0)
    with open(ROSTER_FIXTURE) as fh:
        assert outside.record(fh.read()) == (0, 0, 0)
    assert outside.record("TRADES\nYEAR\n2026\n(4 - 11 - 0)\n") is None
    assert outside.record("(4 - 11 - 0)\n(1 - 2 - 0)\nYEAR\n") is None
    assert outside.record("") is None


# --- the file ---------------------------------------------------------------

@pytest.fixture
def folder(tmp_path, monkeypatch):
    path = tmp_path / "outside"
    path.mkdir()
    monkeypatch.setattr(outside, "FOLDER", str(path))
    monkeypatch.setattr(outside, "STATE", str(tmp_path / "cache" / "s.json"))
    monkeypatch.setattr(outside, "_now", lambda: FRIDAY)
    return path


def _file(folder):
    return json.loads((folder / outside.NAME).read_text())


def _alert(tmp_path, page=None, dry_run=False, **kw):
    path = tmp_path / "roster.txt"
    path.write_text("Team\nManager\n(4 - 11 - 0)\n" + _page(CHRISTMAS)
                    if page is None else page)
    args = dict(kind="friday", week=16, played=15, league=_League,
                week1=WEEK1, roster_path=str(path), changes=lambda: 0,
                signed_out=False, unread=False, unchecked=False,
                starters_set=(8, 8), out=[], bye=[])
    args.update(kw)
    outside.after_alert(dry_run, **args)


def test_the_file_is_the_contract_and_nothing_else(folder, tmp_path, capsys):
    os.umask(os.umask(0o022))
    _alert(tmp_path, out=["Al Bee"])
    assert _file(folder) == {
        "v": 1, "area": "Fantasy football",
        "at": int(FRIDAY.timestamp() * 1000),
        # The Saturday 16:30 game's own digest is next, at 15:15.
        "goodForHours": 24,
        "lines": [{"text": "Week 16: the lineup needs you. Al Bee won't "
                           "play.", "to": "chat"},
                  {"text": "The record is 4-11."}, {"text": END}]}
    path = folder / outside.NAME
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert os.listdir(str(folder)) == [outside.NAME]
    assert capsys.readouterr() == ("[JarvisOS Overview line written]\n", "")


def test_a_second_job_replaces_the_file_and_knows_the_result(
        folder, tmp_path, monkeypatch):
    _alert(tmp_path)
    monkeypatch.setattr(outside, "_now",
                        lambda: datetime.datetime(2026, 12, 29, 16, 50))
    _alert(tmp_path, page="(5 - 11 - 0)\n" + _page(CHRISTMAS, week=17),
           kind="tuesday", week=17, played=16)
    assert [x["text"] for x in _file(folder)["lines"]] == [
        "Won week 16. The record is 5-11.", "Week 17: lineup set. " + END]
    # Friday 11:45: the page already shows the coming week's early game.
    assert _file(folder)["goodForHours"] == 68


def test_the_off_season_keeps_the_final_record_when_cbs_shows_none(
        folder, tmp_path, monkeypatch):
    now = [datetime.datetime(2027, 1, 5, 16, 50)]
    monkeypatch.setattr(outside, "_now", lambda: now[0])
    _alert(tmp_path, page="(6 - 11 - 0)\nYEAR\n", kind="tuesday", week=18,
           played=17)
    now[0] = datetime.datetime(2027, 2, 9, 16, 50)
    for page in ("(0 - 0 - 0)\nYEAR\n", ""):
        _alert(tmp_path, page=page, kind="tuesday", week=18, played=18,
               unread=True, signed_out=True)
        assert _file(folder)["lines"] == [{"text":
            "The 2026 season is over. You finished 6-11. Next up: the 2027 "
            "draft."}]


def test_no_folder_means_no_file_no_state_and_no_word(
        folder, tmp_path, capsys):
    folder.rmdir()
    _alert(tmp_path)
    outside.after_login_check(False, False, list)
    assert not folder.exists() and not (tmp_path / "cache").exists()
    assert capsys.readouterr() == ("", "")


def test_a_dry_run_writes_nothing(folder, tmp_path, capsys):
    _alert(tmp_path, dry_run=True)
    outside.after_login_check(True, False, list)
    assert os.listdir(str(folder)) == [] and not (tmp_path / "cache").exists()
    assert capsys.readouterr() == ("", "")


def _one_log_line(capsys):
    out, err = capsys.readouterr()
    assert err == "" and out.count("\n") == 1, out
    assert out.startswith("[JarvisOS Overview line not written ("), out
    return out


@pytest.mark.parametrize("mode,ok", [
    (0o700, True), (0o755, True), (0o770, False), (0o775, False),
    (0o702, False), (0o777, False)])
def test_a_folder_others_can_write_to_is_refused(folder, tmp_path, capsys,
                                                 mode, ok):
    folder.chmod(mode)
    _alert(tmp_path)
    assert os.listdir(str(folder)) == ([outside.NAME] if ok else [])
    if not ok:
        assert "others can write to the folder" in _one_log_line(capsys)


@pytest.mark.parametrize("how", ["link", "dangling link", "a file",
                                 "someone else's"])
def test_a_folder_that_is_not_his_own_real_one_is_refused(
        folder, tmp_path, capsys, monkeypatch, how):
    real = tmp_path / "elsewhere"
    if how == "someone else's":
        monkeypatch.setattr(outside.os, "getuid", lambda: 12345)
        real = folder
    else:
        folder.rmdir()
        if how == "a file":
            folder.write_text("")
        else:
            folder.symlink_to(real)
        if how == "link":
            real.mkdir()
    _alert(tmp_path)
    _one_log_line(capsys)
    if real.exists():
        assert os.listdir(str(real)) == []


@pytest.mark.parametrize("step", ["write", "fsync", "rename"])
def test_a_full_disk_keeps_the_old_file_whole(folder, tmp_path, capsys,
                                              monkeypatch, step):
    _alert(tmp_path)
    old = (folder / outside.NAME).read_bytes()
    capsys.readouterr()

    def full(*a, **k):
        raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))

    if step == "write":
        real = os.fdopen

        def fdopen(fd, mode):
            fh = real(fd, mode)

            class Full(object):
                fileno, write = fh.fileno, staticmethod(full)
                __enter__ = lambda self: self
                __exit__ = lambda self, *a: fh.close()
            return Full()
        monkeypatch.setattr(outside.os, "fdopen", fdopen)
    else:
        monkeypatch.setattr(outside.os, step, full)
    _alert(tmp_path, out=["Al Bee"])
    assert "No space left on device" in _one_log_line(capsys)
    assert (folder / outside.NAME).read_bytes() == old
    assert os.listdir(str(folder)) == [outside.NAME]


def test_a_folder_that_refuses_the_write(folder, tmp_path, capsys):
    folder.chmod(0o500)
    try:
        _alert(tmp_path)
    finally:
        folder.chmod(0o700)
    assert "Permission denied" in _one_log_line(capsys)
    assert os.listdir(str(folder)) == []


def test_a_link_in_the_files_place_is_replaced_not_followed(folder, tmp_path):
    other = tmp_path / "other"
    other.write_text("mine")
    (folder / outside.NAME).symlink_to(other)
    (folder / (".%s.tmp" % outside.NAME)).symlink_to(other)   # and a leftover
    _alert(tmp_path)
    assert other.read_text() == "mine"
    assert not (folder / outside.NAME).is_symlink()
    assert os.listdir(str(folder)) == [outside.NAME]


def test_a_second_writer_at_the_same_moment_gives_up(folder, tmp_path, capsys):
    import fcntl
    fd = os.open(str(folder), os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        _alert(tmp_path)
    finally:
        os.close(fd)
    _one_log_line(capsys)
    assert os.listdir(str(folder)) == []


@pytest.mark.parametrize("lines,ok", [
    ([Line("x" * 100, None)], True), ([Line("x" * 101, None)], False),
    ([], False), ([OK] * 3, True), ([OK] * 4, False),
    ([Line("", None)], False), ([Line("tab\there", None)], False),
    ([Line("line\n", None)], False), ([Line("caf\u00e9", None)], False),
])
def test_a_line_that_breaks_the_contract_writes_nothing(folder, lines, ok):
    if ok:
        outside.write(lines, FRIDAY, 5)
        assert (folder / outside.NAME).stat().st_size <= 4096
    else:
        with pytest.raises(ValueError):
            outside.write(lines, FRIDAY, 5)
        assert os.listdir(str(folder)) == []


def test_any_other_surprise_is_one_log_line(folder, tmp_path, capsys,
                                            monkeypatch):
    def broken():
        raise KeyError("x")
    _alert(tmp_path, changes=broken)
    _one_log_line(capsys)
    outside.after_login_check(False, False, broken)
    _one_log_line(capsys)
    _alert(tmp_path, roster_path=str(tmp_path / "gone"))
    _one_log_line(capsys)

    def no_log(*a, **k):
        raise OSError(errno.ENOSPC, "x")
    monkeypatch.setattr("builtins.print", no_log)
    _alert(tmp_path, changes=broken)                 # not even the log
    _alert(tmp_path)
    assert os.listdir(str(folder)) == [outside.NAME]


@pytest.mark.parametrize("text", [
    "{", "[]", "{}", '{"season": 2026, "records": []}',
    '{"season": 2026, "records": {"14": [4]}}',
    '{"season": 2026, "records": {"14": ["4", "10", "0"]}}',
    '{"season": 2025, "records": {"14": [4, 10, 0]}}'])
def test_a_record_file_that_is_no_use_is_ignored(folder, tmp_path, text):
    (tmp_path / "cache").mkdir()
    (tmp_path / "cache" / "s.json").write_text(text)
    _alert(tmp_path)
    assert _file(folder)["lines"][1]["text"] == "The record is 4-11."


@pytest.mark.parametrize("what", ["pipe", "full pipe", "link", "huge",
                                  "deep", "folder"])
def test_a_planted_record_file_never_holds_up_the_line(folder, tmp_path, what):
    good = {"season": 2026, "records": {"14": [4, 10, 0]}}
    cache = tmp_path / "cache"
    cache.mkdir()
    state = cache / "s.json"
    writer = None
    if "pipe" in what:
        os.mkfifo(str(state))
        if what == "full pipe":
            writer = os.open(str(state), os.O_RDWR)
            os.write(writer, json.dumps(good).encode())
    elif what == "folder":
        state.mkdir()
    elif what == "link":
        (tmp_path / "real.json").write_text(json.dumps(good))
        state.symlink_to(tmp_path / "real.json")
    elif what == "huge":
        state.write_text(json.dumps(good) + " " * 64 * 1024)
    else:
        state.write_text('{"records": ' + "[" * 30000 + "]" * 30000 + "}")

    def too_long(*_a):
        pytest.fail("the job waited on the record file")
    old = signal.signal(signal.SIGALRM, too_long)
    signal.alarm(5)
    try:
        assert outside._load_state() == {}
        _alert(tmp_path)
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, old)
        if writer is not None:
            os.close(writer)
    # Not "Lost week 15": nothing in that file was believed.
    assert _file(folder)["lines"][1]["text"] == "The record is 4-11."
    if what != "folder":              # and the next run finds a good one
        assert outside._load_state()["records"] == {"15": [4, 11, 0]}


def test_an_ordinary_record_file_is_believed(folder, tmp_path):
    (tmp_path / "cache").mkdir()
    (tmp_path / "cache" / "s.json").write_text(
        '{"season": 2026, "records": {"14": [4, 10, 0]}}')
    _alert(tmp_path)
    assert _file(folder)["lines"][1]["text"] == RECORD


def test_a_record_that_cannot_be_kept_costs_only_that(folder, tmp_path,
                                                      capsys):
    (tmp_path / "cache").write_text("not a folder")
    _alert(tmp_path)
    assert _file(folder)["lines"][0]["text"] == "Week 16: lineup set. " + END
    out, _err = capsys.readouterr()
    assert out.startswith("[JarvisOS Overview line record not kept (")
    assert out.endswith("[JarvisOS Overview line written]\n")


@pytest.mark.parametrize("now,times,hours", [
    # An hour past the next job, to the whole hour above it.
    ("2026-12-22 16:50", (), 73),                # Tuesday to Friday 16:45
    ("2026-12-25 16:50", (), 44),                # Friday to Sunday 11:45
    ("2026-12-27 11:50", (), 54),                # Sunday to Tuesday 16:45
    ("2026-12-22 16:50", CHRISTMAS, 68),         # to Friday 11:45
    ("2026-12-25 11:50", CHRISTMAS, 6),          # to that day's 16:45
    ("2026-10-30 16:50", (), 45),                # the clocks go back
])
def test_the_line_is_good_until_an_hour_past_the_next_job(
        folder, tmp_path, monkeypatch, now, times, hours):
    at = datetime.datetime.strptime(now, "%Y-%m-%d %H:%M")
    monkeypatch.setattr(outside, "_now", lambda: at)
    kind = {1: "tuesday", 4: "friday", 6: "sunday"}[at.weekday()]
    _alert(tmp_path, page=_page(times), kind=kind)
    assert _file(folder)["goodForHours"] == hours


def test_another_weeks_kickoffs_say_nothing_about_the_next_job(
        folder, tmp_path):
    _alert(tmp_path, page=_page(CHRISTMAS, week=15))
    assert _file(folder)["goodForHours"] == 44


# --- the login check --------------------------------------------------------

def _login(monkeypatch, now, signed_in):
    monkeypatch.setattr(outside, "_now", lambda: datetime.datetime.strptime(
        now, "%Y-%m-%d %H:%M"))
    outside.after_login_check(False, signed_in, lambda: _games(*CHRISTMAS))


def test_a_sign_out_and_the_sign_in_after_it(folder, tmp_path, monkeypatch):
    _alert(tmp_path)
    before = _file(folder)
    _login(monkeypatch, "2026-12-26 09:01", True)
    assert _file(folder) == before               # an ordinary morning
    _login(monkeypatch, "2026-12-26 09:01", False)
    assert _file(folder)["lines"] == [
        {"text": "CBS signed us out. Sign in on the Mac mini before the next "
                 "digest, Sat 3:15 PM.", "to": "chat"}, {"text": END}]
    assert _file(folder)["goodForHours"] == 8
    _login(monkeypatch, "2026-12-27 09:01", True)
    assert _file(folder)["lines"] == [
        {"text": "CBS is signed in again. The lineup is checked next at Sun "
                 "11:45 AM."}, {"text": END}]
    said = _file(folder)
    _login(monkeypatch, "2026-12-28 09:01", True)
    assert _file(folder) == said                 # said once
    # The records outlive it.
    monkeypatch.setattr(outside, "_now", lambda: FRIDAY)
    _alert(tmp_path, page="(4 - 12 - 0)\nYEAR\n", played=16)
    assert _file(folder)["lines"][1]["text"] == \
        "Lost week 16. The record is 4-12."


def test_a_digest_that_found_the_sign_out_is_answered_too(
        folder, tmp_path, monkeypatch):
    _alert(tmp_path, signed_out=True, unread=True)
    _login(monkeypatch, "2026-12-27 09:01", True)
    assert "signed in again" in _file(folder)["lines"][0]["text"]


def test_a_sign_out_is_good_until_the_next_morning(folder, monkeypatch):
    _login(monkeypatch, "2026-12-30 09:01", False)      # next digest: Friday
    assert _file(folder)["goodForHours"] == 25


def test_after_the_season_the_quiet_line_stands(folder, tmp_path, monkeypatch):
    _alert(tmp_path)
    before = _file(folder)
    _login(monkeypatch, "2027-01-05 09:01", False)
    assert _file(folder) == before


# --- the scripts themselves, on a scratch home ------------------------------
#
# run_alert.sh and run_gameday.sh run for real, and so do `sffl alert`,
# `sffl login-check`, `sffl rest` and `sffl sweep` inside them. Only these are
# stand-ins: the week number, the injury fetch, collect, the pages CBS serves,
# the clock, and `job-alert`. RIG_LIGHT=1 keeps only `rest` real; the calls
# that were not run are in $STUB_LOG.

RIG = r'''
import copy, datetime, functools, json, os, re, shutil, sys, time
import yaml
rig = json.load(open(os.environ["RIG"]))
sys.path.insert(0, rig["src"])
from sffl import capture, cli, notify, outside, season
# The column maps are read again for every page: 95% of a sweep's time here.
parsed = functools.lru_cache(None)(yaml.safe_load)
yaml.safe_load = lambda s: copy.deepcopy(
    parsed(s.read() if hasattr(s, "read") else s))
now = datetime.datetime.fromisoformat(rig["now"])
outside._now = cli._eastern_now = lambda: now
season.today = lambda: now.date()
if rig.get("broken"):
    outside.lines_for = lambda *a, **k: 1 / 0
notify.topic_from_keychain = lambda *a: "stub-topic"
real_send = notify.send
def send(*a, **k):
    assert k["dry_run"], "the real ntfy was tried"
    return real_send(*a, **k)
notify.send = send
def fake(urls, out_dir, profile_dir, **kw):
    (name, url), = urls.items()
    if rig["signed_out"]:
        raise capture.SessionExpired("the sign-in page")
    with open(os.path.expanduser("~/cbs.log"), "a") as fh:
        fh.write(url + "\n")
    if re.search(os.environ.get("RIG_FAIL") or "^$", url):
        raise capture.CaptureError("a slow page")
    if re.search(os.environ.get("RIG_HANG") or "^$", url):
        time.sleep(60)
    os.makedirs(out_dir, exist_ok=True)
    dest = os.path.join(out_dir, name + ".txt")
    week = re.search(r"/(\d+):p/standard/stats", url)
    own = os.path.join(rig["pages"], "wk" + week.group(1) if week else "",
                       name + ".txt")
    shutil.copy(own if os.path.exists(own)
                else os.path.join(rig["pages"], name + ".txt"), dest)
    if kw.get("icons"):
        shutil.copy(os.path.join(rig["pages"], name + ".icons.json"),
                    dest[:-4] + ".icons.json")
    return {url: dest}
capture.capture = fake
if "RIG_SWEEP_S" in os.environ:
    cli.SWEEP_READING_S = float(os.environ["RIG_SWEEP_S"])
sys.exit(cli.main(sys.argv[1:]))
'''

JOB_ALERT = '''#!/bin/bash
{ echo "$*"; cat; echo; } >> "$HOME/alerts.log"
echo '{"send_ntfy": false, "discord": "off", "reached": true}'
case "$*" in *--dry-run*) exit 3 ;; esac
'''


def _exe(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    path.chmod(0o755)


@pytest.fixture
def home(tmp_path):
    """A scratch home and repo. Returns run(script, *args, now=...)."""
    root = tmp_path / "repo"
    for name in ("run_alert.sh", "run_gameday.sh"):
        _exe(root / "ops" / name, open(os.path.join(REPO, "ops", name)).read())
    for name in ("leagues", "sources", "calibration", "identity"):
        shutil.copytree(os.path.join(REPO, name), str(root / name))
    _exe(tmp_path / "rig.py", RIG)
    _exe(root / ".venv" / "bin" / "python", STUB.replace(
        'echo "16 16"', 'echo "$RIG_WEEK $RIG_WEEK"').replace(
        'echo "$*" >> "$STUB_LOG"',
        'if [ "$4" = rest ] && [ -n "$REST_RC" ]; then exit "$REST_RC"; fi\n'
        'case "$4/$RIG_LIGHT" in rest/*|alert/|login-check/|sweep/) shift 3; '
        # Python keeps no compiled copy of the modules here, and compiling them
        # was two thirds of every start. The tests of one run share theirs.
        'exec "$RIG_PY" -I -X pycache_prefix="$RIG_PYC" "$RIG_MAIN" "$@" ;; '
        'esac\n'
        'echo "$*" >> "${STUB_LOG:-/dev/null}"'))
    _exe(tmp_path / "bin" / "date", '#!/bin/bash\nif [ "$1" = "+%A" ]; then '
         'echo "${FAKE_DAY:-Friday}"; else exec /bin/date "$@"; fi\n')
    where = tmp_path / "home"
    _exe(where / "Projects/.worktrees/jarvis-release/bin/job-alert", JOB_ALERT)
    folder = where / ".local/state/jarvis-os/outside"
    folder.mkdir(parents=True)
    pages = tmp_path / "pages"
    pages.mkdir()

    def run(script, *args, week=16, record="4 - 11 - 0", now=FRIDAY, out=False,
            shown=None, signed_out=False, broken=False, swap=False,
            bye=False, **env):
        with open(ROSTER_FIXTURE) as fh:
            roster = fh.read().replace("(0-0-0)", "(%s)" % record).replace(
                "WEEK\n1\n", "WEEK\n%d\n" % (shown or week))
        if swap:            # Dowdle starts, and Williams projects better
            rows = roster.split("\n")
            a, b = (next(i for i, x in enumerate(rows) if n in x)
                    for n in ("Jameson Williams", "Rico Dowdle"))
            rows[a:a + 3], rows[b:b + 3] = rows[b:b + 3], rows[a:a + 3]
            roster = "\n".join(rows)
        (pages / "roster.txt").write_text(roster)
        for group, base, row in (("K", K_FIXTURE, _EVAN_MCPHERSON_K_ROW),
                                 ("DST", DST_FIXTURE, _PATRIOTS_DST_ROW)):
            shutil.copy(str(_fixture_plus_row(tmp_path, group + ".tmp", base,
                                              row)), str(pages / (group + ".txt")))
        shutil.copy(PROJECTIONS_FIXTURE, str(pages / "RB-WR-TE.txt"))
        shutil.copy(TQB_FIXTURE, str(pages / "TQB.txt"))
        if bye:
            _make_bye_roster_row(pages / "roster.txt", CHASE_ID)
            _make_bye_projection(pages / "RB-WR-TE.txt", CHASE_ID)
        for name in ("roster", "RB-WR-TE", "TQB", "K", "DST"):
            icons = {BOWERS_ID: [{"icon": "icon-red_cross", "subtab": "Injury "
                                  "Report", "label": "Injury Report: Knee: Out "
                                  "for Week %d at Miami" % week}]}
            (pages / (name + ".icons.json")).write_text(json.dumps(
                {"url": "u", "captured_at": "t", "rows_scanned": 10,
                 "icons": icons if out and name == "RB-WR-TE" else {}}))
        rig = tmp_path / "rig.json"
        rig.write_text(json.dumps({
            "src": os.path.join(REPO, "src"), "now": now.isoformat(),
            "pages": str(pages), "signed_out": signed_out, "broken": broken}))
        e = {k: v for k, v in os.environ.items()
             if not k.startswith("SFFL_") and k not in ("DRY_RUN",
                                                        "xcrun_nocache")}
        e.update(HOME=str(where), RIG=str(rig), RIG_PY=sys.executable,
                 RIG_MAIN=str(tmp_path / "rig.py"), RIG_WEEK=str(week),
                 RIG_PYC=str(tmp_path.parent / "pyc"),
                 PATH="%s:/usr/bin:/bin" % (tmp_path / "bin"),
                 CLAUDE_BIN="/nonexistent/claude-must-not-run", **env)
        return subprocess.run(
            ["/bin/bash", str(root / "ops" / script)] + list(args), env=e,
            capture_output=True, text=True, timeout=60)

    run.folder = folder
    run.root = root
    run.home = where
    run.pages = pages
    run.bin = tmp_path / "bin"
    return run


def _said(home):
    return [x["text"] for x in _file(home.folder)["lines"]]


def test_the_scripts_leave_the_line(home):
    r = home("run_alert.sh", "friday")
    assert "[JarvisOS Overview line written]" in r.stdout, r.stdout + r.stderr
    # The page's Wednesday and Thursday games are over by this Friday.
    assert "LOCKED, can't be moved: Patriots (starting); 49ers, TreVeyon " \
        in r.stdout
    assert "no changes to make - this is the best lineup you can still set" \
        in r.stdout
    assert _said(home) == ["Week 16: lineup set. " + END, "The record is 4-11."]
    r = home("run_alert.sh", "friday", swap=True)
    assert "    Jameson Williams Rico Dowdle\n" in r.stdout
    assert _said(home) == ["Week 16: lineup set. The digest suggests 1 change.",
                           "The record is 4-11.", END]
    home("run_alert.sh", "friday", bye=True)
    assert _said(home)[0] == \
        "Week 16: the lineup needs you. Ja'Marr Chase is on a bye."
    home("run_alert.sh", "friday", SFFL_CBS_DESIGNATIONS="0")
    assert _said(home)[0].startswith(
        "Week 16: the lineup could not be fully checked.")
    home("run_alert.sh", "friday", signed_out=True)
    assert _said(home) == [
        "Week 16: CBS signed us out, so the lineup is not checked. Sign in on "
        "the Mac mini.", END]
    # The holiday digest, started by the other script.
    home("run_gameday.sh", "digest", DUE_RC="10", out=True)
    assert _said(home) == [
        "Week 16: the lineup needs you. Brock Bowers won't play.",
        "The record is 4-11.", END]
    home("run_alert.sh", "tuesday", shown=17, record="5 - 11 - 0",
         now=datetime.datetime(2026, 12, 29, 16, 50))
    assert _said(home)[0] == "Won week 16. The record is 5-11."
    assert _said(home)[1].startswith("Week 17: lineup set.")
    home("run_gameday.sh", "login", signed_out=True,
         now=datetime.datetime(2026, 12, 30, 9, 1))
    assert _said(home)[0].startswith("CBS signed us out.")
    home("run_gameday.sh", "login", now=datetime.datetime(2026, 12, 31, 9, 1))
    assert _said(home)[0].startswith("CBS is signed in again.")
    home("run_alert.sh", "tuesday", week=18, signed_out=True,
         now=datetime.datetime(2027, 1, 12, 16, 50))
    assert _said(home) == ["The 2026 season is over. Next up: the 2027 draft."]
    # From the day after the last sweep the job rests (test_offseason.py).


def test_the_scripts_exit_and_print_the_same_whatever_the_line_does(home):
    def run(**kw):
        r = home("run_alert.sh", "friday", **kw)
        keep = [l for l in r.stdout.splitlines() if not l.startswith(
            ("=== run_alert", "[JarvisOS Overview line"))]
        return r.returncode, keep, r.stdout.count("[JarvisOS Overview line")

    code, digest, said = run()
    assert said == 1 and _file(home.folder)
    assert run(broken=True) == (code, digest, 1)
    shutil.rmtree(str(home.folder))
    assert run() == (code, digest, 0)
    home.folder.symlink_to(home.root)
    assert run() == (code, digest, 1)
    assert not (home.root / outside.NAME).exists()


@pytest.mark.parametrize("script,args", [
    ("run_alert.sh", ("friday", "--dry-run")),
    ("run_gameday.sh", ("digest", "--dry-run")),
    ("run_gameday.sh", ("login", "--dry-run"))])
def test_a_rehearsal_of_either_script_leaves_nothing(home, script, args):
    # A live one would write: the same run without --dry-run does, above.
    r = home(script, *args, DUE_RC="10", signed_out="login" in args)
    assert "[dry run - nothing sent]" in r.stdout, r.stdout + r.stderr
    assert "Traceback" not in r.stderr
    assert "Overview line" not in r.stdout + r.stderr
    assert os.listdir(str(home.folder)) == []
    assert not (home.root / "data" / "cache").exists()
