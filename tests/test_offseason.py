"""After the season the jobs rest by themselves, and the last sweeps run by
themselves (`sffl.offseason`, `sffl rest`, `sffl sweep`).

The job scripts run for real on a scratch home (the `home` rig of
test_outside). CBS, the Pi and the private data repo are stand-ins, and every
figure on a page is made up.
"""

import copy
import datetime
import json
import os
import shutil
import subprocess

import pytest
import yaml

from sffl import cli, gamelogs, offseason, outside
from sffl.league import LeagueProfile
from test_gamelogs import _page
from test_outside import _exe, home  # noqa: F401  (a fixture)

LINEUP = ("gameday", "sunday")
DATA = ("tuesday", "friday", "login")
SWEEPS = {"2027-01-13": "2027-01-13", "2027-01-20": "2027-01-20"}
OVER = "The season is over. The jobs rest until August."


def _day(text):
    return datetime.date.fromisoformat(text)


def _raw():
    with open(cli.DEFAULT_LEAGUE) as fh:
        return yaml.safe_load(fh)


def _league(change=lambda raw: None):
    raw = copy.deepcopy(_raw())
    change(raw)
    return LeagueProfile(raw)


# --- the dates in the league profile ----------------------------------------

def test_the_dates_in_the_profile():
    lg = _league()
    ends = outside.season_ends(lg.week1, lg.last_week)
    assert set(lg.raw["rest"]["last_day"]) == set(offseason.JOBS)
    for job in LINEUP:
        assert offseason.rest_dates(job, lg) == (ends, _day("2027-08-01"))
    for job in DATA:
        assert offseason.rest_dates(job, lg) == (_day("2027-01-31"),
                                                 _day("2027-08-01"))
    assert [(s.day, list(s.weeks)) for s in offseason.sweeps(lg)] == [
        (_day("2027-01-13"), list(range(1, 19))),
        (_day("2027-01-20"), [17, 18])]


def test_no_job_rests_on_any_day_of_the_season():
    # Every record says "done", so only the dates can hold a rest back.
    lg = _league()
    day = _day("2026-08-01")
    while day <= _day("2027-01-05"):
        for job in offseason.JOBS:
            assert offseason.resting(job, day, lg, SWEEPS) is None, (job, day)
        day += datetime.timedelta(days=1)


def _set(path, value):
    def change(raw):
        for key in path[:-1]:
            raw = raw[key]
        if value is None:
            del raw[path[-1]]
        else:
            raw[path[-1]] = value
    return change


LAST = ("rest", "last_day", "sunday")
ODD = {
    "no date": _set(LAST, None),
    "text": _set(LAST, "2027-01-05"),
    "a time too": _set(LAST, datetime.datetime(2027, 1, 5, 9)),
    "a number": _set(LAST, 20270105),
    "a year too early": _set(LAST, _day("2026-01-05")),
    "one day too early": _set(LAST, _day("2027-01-04")),
    "after until": _set(LAST, _day("2027-08-02")),
    "no until": _set(("rest", "until"), None),
    "until a year late": _set(("rest", "until"), _day("2028-08-01")),
    "until before": _set(("rest", "until"), _day("2027-01-05")),
    "no last_day": _set(("rest", "last_day"), None),
    "a word": _set(("rest",), "yes"),
    "a list": _set(("rest",), [1]),
    "no week1": _set(("week1",), None),
    "week1 as text": _set(("week1",), "2026-09-09"),
    "no last week": _set(("last_week",), None),
    "last week as text": _set(("last_week",), "17"),
}


@pytest.fixture
def rest(tmp_path, monkeypatch, capsys):
    """rest(job, day, change=...) -> (exit code, out, err) of `sffl rest`."""
    def run(job, day, change=None, *extra):
        path = tmp_path / "2026.yaml"
        raw = _raw()
        (change or (lambda _raw: None))(raw)
        path.write_text(yaml.safe_dump(raw))
        monkeypatch.setattr("sffl.season.today", lambda: _day(day))
        rc = cli.main(["rest", "--job", job, "--league", str(path)]
                      + list(extra))
        return (rc,) + tuple(capsys.readouterr())
    return run


@pytest.mark.parametrize("why", sorted(ODD))
@pytest.mark.parametrize("day", ["2026-12-30", "2027-01-10"])
def test_dates_that_cannot_be_right_never_rest_a_job(rest, why, day):
    rc, out, err = rest("sunday", day, ODD[why])
    assert (rc, out) == (0, "")
    assert err.startswith("WARN: can't tell whether the sunday job rests (")
    assert err.count("\n") == 1 and err.endswith("; it works as always\n")


def test_without_the_block_every_job_runs_all_year(rest):
    for job in offseason.JOBS:
        assert rest(job, "2027-02-15", _set(("rest",), None)) == (0, "", "")


def test_a_profile_that_cannot_be_read_never_rests_a_job(tmp_path, capsys,
                                                         monkeypatch):
    monkeypatch.setattr("sffl.season.today", lambda: _day("2027-01-10"))
    broken = tmp_path / "broken.yaml"
    broken.write_text("rest: {last_day: [")
    for path in (broken, tmp_path / "gone.yaml", tmp_path):
        assert cli.main(["rest", "--job", "sunday", "--league",
                         str(path)]) == 0
        out, err = capsys.readouterr()
        assert out == "" and err.startswith("WARN: ") and err.count("\n") == 1


def test_in_season_it_says_nothing_at_all(rest):
    for job in offseason.JOBS:
        assert rest(job, "2026-12-30") == (0, "", "")


def test_a_profile_copied_for_2027_and_one_with_its_own_dates(rest):
    def copied(raw):
        raw.update(season=2027, week1=_day("2027-09-08"))

    def own(raw):
        copied(raw)
        raw["rest"] = {"until": _day("2028-08-01"), "last_day": {
            job: _day("2028-01-04") for job in offseason.JOBS}}
        raw["sweeps"] = []

    # 2026's dates under a new season can't be right, so nothing rests.
    for day in ("2027-06-01", "2027-10-10", "2028-01-09"):
        rc, out, err = rest("sunday", day, copied)
        assert (rc, out) == (0, "") and err.startswith("WARN: ")
    assert rest("sunday", "2028-01-04", own) == (0, "", "")
    assert rest("sunday", "2028-01-05", own)[0] == 10
    assert rest("sunday", "2028-08-01", own) == (0, "", "")


def test_the_data_jobs_never_rest_early_on_a_list_that_says_nothing():
    for change in (_set(("sweeps",), None), _set(("sweeps",), [])):
        lg = _league(change)
        for job in DATA:
            assert offseason.resting(job, _day("2027-01-21"), lg, SWEEPS) \
                is None
            assert offseason.resting(job, _day("2027-02-01"), lg)


@pytest.mark.parametrize("entry", [
    {"day": "2027-01-13", "weeks": [1, 18]}, {"weeks": [1, 18]},
    {"day": _day("2026-01-13"), "weeks": [1, 18]},
    {"day": _day("2027-01-05"), "weeks": [1, 18]},
    {"day": _day("2027-01-13")}, {"day": _day("2027-01-13"), "weeks": [1]},
    {"day": _day("2027-01-13"), "weeks": [0, 18]},
    {"day": _day("2027-01-13"), "weeks": [1, 19]},
    {"day": _day("2027-01-13"), "weeks": [18, 1]},
    {"day": _day("2027-01-13"), "weeks": "1-18"}, "2027-01-13", 5])
def test_a_sweep_that_cannot_be_right_is_refused(entry):
    lg = _league(_set(("sweeps",), [entry]))
    with pytest.raises(ValueError):
        offseason.sweeps(lg)
    with pytest.raises(ValueError):         # and `sffl rest` lets the job work
        offseason.resting("tuesday", _day("2027-01-25"), lg, SWEEPS)


@pytest.mark.parametrize("text", ["{", "[]", "3", "[" * 30000])
def test_a_record_that_is_no_use_counts_nothing_as_done(tmp_path, monkeypatch,
                                                        text):
    path = tmp_path / "sweeps.json"
    path.write_text(text)
    monkeypatch.setattr(offseason, "STATE", str(path))
    assert offseason.load_done() == {}


def test_a_pipe_in_the_records_place_does_not_hold_up_a_job(tmp_path,
                                                            monkeypatch):
    os.mkfifo(str(tmp_path / "pipe"))
    monkeypatch.setattr(offseason, "STATE", str(tmp_path / "pipe"))
    assert offseason.load_done() == {}


# --- the job scripts, day by day --------------------------------------------

SCRIPT = {"gameday": ("run_gameday.sh", "digest"),
          "login": ("run_gameday.sh", "login"),
          "sunday": ("run_alert.sh", "sunday"),
          "tuesday": ("run_alert.sh", "tuesday"),
          "friday": ("run_alert.sh", "friday")}
WORK = {"gameday": "alert", "login": "login-check", "sunday": "alert",
        "tuesday": "alert", "friday": "alert"}


def _record(home, done):
    path = home.root / "data" / "cache" / "season-sweeps.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(done))


def _at(day, time="16:50"):
    return datetime.datetime.fromisoformat("%s %s" % (day, time))


def _light(home, tmp_path, job, day, **env):
    """(result, what the job went on to do) with only `sffl rest` real. A game
    day's digest is always due."""
    log = tmp_path / "stub.log"
    if log.exists():
        log.unlink()
    r = home(*SCRIPT[job], now=_at(day), RIG_LIGHT="1", DUE_RC="10",
             FAKE_DAY="Saturday", STUB_LOG=str(log), **env)
    calls = log.read_text().splitlines() if log.exists() else []
    return r, [line.split()[3] for line in calls]


DAYS = ("2027-01-05", "2027-01-06", "2027-01-09", "2027-01-10", "2027-01-13",
        "2027-01-20", "2027-01-21", "2027-01-31", "2027-02-01", "2027-03-01",
        "2027-07-31", "2027-08-01")


@pytest.mark.parametrize("jobs,done,rests", [
    (LINEUP, {}, ("2027-01-06", "2027-07-31")),
    (DATA, SWEEPS, ("2027-01-21", "2027-07-31")),
    # A sweep that never worked keeps them on, up to the last date.
    (DATA, {"2027-01-13": "2027-01-13"}, ("2027-02-01", "2027-07-31")),
], ids=["lineup", "swept", "not-swept"])
@pytest.mark.parametrize("day", DAYS)
def test_what_each_job_does_on_each_day(home, tmp_path, jobs,  # noqa: F811
                                        done, rests, day):
    _record(home, done)
    for job in jobs:
        r, calls = _light(home, tmp_path, job, day)
        assert r.returncode == 0, r.stderr
        written = home.folder / outside.NAME
        if rests[0] <= day <= rests[1]:
            assert calls == [], (job, day)
            line = json.loads(written.read_text())
            assert line["lines"][0] == {"text": OVER}
            written.unlink()
        else:
            assert WORK[job] in calls, (job, day)
            assert "rests" not in r.stdout
            assert not written.exists()
        assert "can't tell" not in r.stderr, r.stderr


@pytest.mark.parametrize("job", sorted(SCRIPT))
@pytest.mark.parametrize("code", ["0", "1", "2", "99", "137"])
def test_any_other_answer_than_10_lets_the_job_work(home, tmp_path, job, code):
    _r, calls = _light(home, tmp_path, job, "2027-02-15", REST_RC=code)
    assert WORK[job] in calls


def _alerts(home):
    path = home.home / "alerts.log"
    if not path.exists():
        return []
    text = path.read_text()
    path.unlink()
    return [part for part in text.split("--channel ")[1:]]


def _plain(text):
    """A script's own lines, less the dated first and last."""
    return [line for line in text.splitlines()
            if line and not line.startswith("=== ")]


def test_a_saturday_and_a_sunday_after_the_season_send_nothing(home):
    cache = home.root / "data" / "cache"
    cache.mkdir(parents=True)
    (cache / "outside-line.json").write_text(
        '{"season": 2026, "records": {"17": [3, 14, 0]}}')
    for job, day, time in (("gameday", "2027-01-09", "15:15"),
                           ("sunday", "2027-01-10", "11:45")):
        r = home(*SCRIPT[job], week=18, now=_at(day, time), DUE_RC="10",
                 out=True, FAKE_DAY="Saturday")
        assert r.returncode == 0
        assert _plain(r.stdout) == [
            "The season is over: the %s job rests until 2027-08-01. Nothing "
            "is sent." % job]
        assert _plain(r.stderr) == []
        assert "finished, exit 0" in r.stdout
        assert _alerts(home) == []
        line = json.loads((home.folder / outside.NAME).read_text())
        assert line == {
            "v": 1, "area": "Fantasy football", "goodForHours": 72,
            "at": int(_at(day, time).timestamp() * 1000),
            "lines": [{"text": OVER}, {"text": "You finished 3-14."},
                      {"text": "Tuesday and Friday still run, until the "
                               "season's last numbers are in."}]}


def test_the_line_once_every_job_rests_and_in_a_rehearsal(home):
    _record(home, SWEEPS)
    now = _at("2027-01-21", "09:00")
    r = home(*SCRIPT["login"], "--dry-run", now=now)
    assert "the login job rests until 2027-08-01" in r.stdout
    assert os.listdir(str(home.folder)) == []
    r = home(*SCRIPT["login"], now=now)
    line = json.loads((home.folder / outside.NAME).read_text())
    assert line["lines"] == [{"text": OVER}]
    assert not (home.home / "cbs.log").exists()


def test_a_line_that_cannot_be_written_changes_nothing_else(home):
    home.folder.rmdir()
    home.folder.symlink_to(home.root)
    r = home(*SCRIPT["sunday"], now=_at("2027-01-10"))
    assert r.returncode == 0 and _alerts(home) == []
    assert "[JarvisOS Overview line not written (" in r.stdout


def test_a_sign_out_after_the_season_names_no_next_digest(home):
    home(*SCRIPT["login"], signed_out=True, now=_at("2027-01-05", "09:00"))
    (before,) = _alerts(home)
    assert "The next alert is" in before
    r = home(*SCRIPT["login"], signed_out=True, now=_at("2027-01-09", "09:00"))
    assert r.returncode == 3
    (after,) = _alerts(home)
    assert "season's last numbers can't come in" in after
    assert "next alert" not in after


# --- the sweeps -------------------------------------------------------------

TEAMS = ["T" + chr(65 + i) if i < 26 else "U" + chr(39 + i) for i in range(32)]
RESULTS = ["results-%s.txt" % g for g in ("RB-WR-TE", "TQB", "DST", "K")]


def _results(week, points=None, opponents=None, rows=None):
    """{group: page text} of an invented week. Every week has its own
    opponents and points, and about one player in nine sits out.
    `points="season"` gives every player's total so far, "early" points that
    were not final, "none" a week nobody has played; `opponents` another week's
    games, `rows` only that many rows."""
    games = opponents or week

    def line(n, pos, middle):
        i = n % 32
        j = (games - i) % 32
        name = "Al %s%s" % (chr(65 + n // 26), chr(97 + n % 26))
        fpts = (n * 7 + week * 5) % 23
        if points == "season":
            fpts = 100 + n
        elif points == "none" or (n + week) % 9 == 0:
            fpts = None
        elif points == "early":
            fpts += 1
        return (str(1000 + n), "FA", "%s %s • %s" % (name, pos, TEAMS[i]),
                ["BYE" if i == j else TEAMS[j]] + middle
                + ["-" if fpts is None else "%d.00" % fpts, fpts or 0])

    zero = "0.0"
    groups = {
        "RB-WR-TE": (160, "RB", [10, 7, 50, 40, "N/R", 0, 0, zero, 0, 0, 0, 0,
                                 zero, 0, 0]),
        "TQB": (32, "TQB", ["---", 7, 100, 90, "N/R"] + [0] * 7 + [zero, 0, 0]),
        "DST": (32, "DST", [20, 7, 90, 80, 4, 1, 1, 3, 0, 0, "230.00", 230,
                            "9.00", 9]),
        "K": (32, "K", [12, 7, 80, 70, 3] + [0] * 14)}
    return {g: _page(g, [line(n, pos, middle) for n in range(count)][:rows])
            for g, (count, pos, middle) in groups.items()}


@pytest.fixture
def january(home, tmp_path):  # noqa: F811
    """The rig with results pages, a Pi and a private data repo of its own.
    CBS serves every week its own pages, and the archive holds the copy each
    week's own job made. run(day, ...) is that morning's sign-in job; it
    returns the result and the CBS addresses it read, the check's own page left
    out."""
    weeks = home.home / "Archive/fantasy-football-data/2026/cbs-weekly"

    def put(folder, pages):
        folder.mkdir(parents=True, exist_ok=True)
        for group, text in pages.items():
            (folder / ("results-%s.txt" % group)).write_text(text)

    def serve(week, **odd):
        put(home.pages / ("wk%d" % week), _results(week, **odd))

    for week in range(1, 19):
        serve(week)
        put(weeks / ("wk%02d" % week) / "2027-01-12-results", _results(week))
    # `pi-copy`: what it says about a unit whose copy on the mini is damaged.
    _exe(home.bin / "ssh", '#!/bin/bash\n[ ! -e "$HOME/pi-down" ] || exit 255\n'
         'case "$*" in *"ls -d /srv"*) echo /srv/disk/Documents ;; '
         '*"test -e"*) echo NEW ;; '
         '*"echo GOOD"*) cat "$HOME/pi-copy" 2>/dev/null || echo GOOD ;; esac\n')
    _exe(home.bin / "scp", "#!/bin/bash\nexit 0\n")

    def git(*args):
        return subprocess.run(["git"] + [str(a) for a in args], check=True,
                              capture_output=True, text=True).stdout.strip()

    bare = tmp_path / "remote.git"
    repo = home.home / "Projects" / "fantasy-football-data"
    git("init", "-q", "--bare", "-b", "main", bare)
    git("clone", "-q", bare, repo)
    for key, value in (("user.name", "Test"),
                       ("user.email", "test@example.invalid")):
        git("-C", repo, "config", key, value)
    git("-C", repo, "checkout", "-q", "-b", "main")
    (repo / "MANIFEST.sha256").write_text("")
    git("-C", repo, "add", ".")
    git("-C", repo, "commit", "-q", "-m", "init")
    git("-C", repo, "push", "-q", "-u", "origin", "main")

    def run(day, *args, **env):
        r = home(*(SCRIPT["login"] + args), week=18, now=_at(day, "09:00"),
                 **env)
        log = home.home / "cbs.log"
        urls = log.read_text().splitlines() if log.exists() else []
        if log.exists():
            log.unlink()
        return r, [u for u in urls if "/stats/" in u]

    run.home = home
    run.weeks = weeks
    run.serve = serve
    run.commits = lambda: int(git("--git-dir", bare, "rev-list", "--count",
                                  "main")) - 1
    return run


def _units(january, week):
    """The names of the week's units, less the copy its own job made."""
    folder = january.weeks / ("wk%02d" % week)
    names = sorted(os.listdir(str(folder))) if folder.is_dir() else []
    return [n for n in names if n != "2027-01-12-results"]


def _nothing_filed(january):
    return not any(_units(january, week) for week in range(1, 19))


def _said(home):
    """What the one alert sent says: (kind, title, severity, its text)."""
    (sent,) = _alerts(home)
    head, body = sent.split("\n", 1)
    kind = head.split("--kind ")[1].split(" ")[0]
    title = head.split("--title ")[1].split(" --severity")[0]
    return (kind, title, head.split("--severity ")[1].split()[0],
            body.split("\n\nSent ")[0])


AGAIN = (" It tries again each morning at 9:00 AM. You hear from it when that "
         "changes.")
REST = AGAIN.replace("tries again", "tries the rest again")
# Only backup copies are left to make, and no note follows when they are.
QUIET = " It tries the rest again each morning at 9:00 AM."
LAST = " That was the last try by itself; John takes it by hand."
LAST_NUMBERS = "The season's last numbers"
COPY_FAILED = "A copy of the season's numbers failed"
MINI = " The Mac mini couldn't file or check every page."
DAMAGED = (" The Mac mini's own copy of week %d is damaged; John puts it back "
           "from the private repo.")
UNKNOWN = (" The Mac mini's own copy of week %d is damaged; whether there is a "
           "good backup couldn't be checked, so John looks for one.")
GONE = (" The Mac mini's own copy of week %d is damaged, and neither the Pi nor "
        "the private repo has a good one. John takes it from CBS again while "
        "CBS still has it.")
BLANK = "CBS shows nobody as having played in weeks 17 and 18."
ROLLED = ("CBS has rolled over to the next season. The earlier copies of weeks "
          "17 and 18 stay, so nothing is missing.")


def test_both_sweeps_run_once_and_then_the_jobs_rest(january):
    r, urls = january("2027-01-12")
    assert (r.returncode, urls, _alerts(january.home)) == (0, [], [])

    r, urls = january("2027-01-13")
    assert r.returncode == 0, r.stdout + r.stderr
    assert len(urls) == 18 * 8
    assert _said(january.home) == (
        "season-sweep", "The season's last numbers", "info",
        "Weeks 1 to 18 are in: 18 of 18 results.")
    assert january.commits() == 1
    unit = january.weeks / "wk18" / "2027-01-13-backfill"
    assert len(os.listdir(str(unit))) == 8 + 2     # and its note and manifest

    # The same day again, and the days after: nothing is read or said.
    for day in ("2027-01-13", "2027-01-14", "2027-01-19"):
        r, urls = january(day)
        assert (r.returncode, urls, _alerts(january.home)) == (0, [], [])
        assert _plain(r.stdout) == [
            "CBS is signed in (the team page shows week 18)."]

    r, urls = january("2027-01-20")
    assert r.returncode == 0 and len(urls) == 2 * 8
    assert _said(january.home)[-1] == "Weeks 17 to 18 are in: 2 of 2 results."
    assert _units(january, 18) == ["2027-01-13-backfill",
                                   "2027-01-20-backfill"]
    assert _units(january, 16) == ["2027-01-13-backfill"]
    r, urls = january("2027-01-20")
    assert (r.returncode, urls, _alerts(january.home)) == (0, [], [])

    r, urls = january("2027-01-21")
    assert "the login job rests" in r.stdout and urls == []


def test_a_sweep_takes_the_first_run_after_its_day(january):
    # The mini was off on both days: one pass covers both sweeps.
    r, urls = january("2027-01-22")
    assert r.returncode == 0 and len(urls) == 18 * 8
    assert _said(january.home)[-1] == "Weeks 1 to 18 are in: 18 of 18 results."
    assert "the login job rests" in january("2027-01-23")[0].stdout


def test_a_week_that_failed_is_said_and_tried_again_alone(january):
    r, urls = january("2027-01-13", RIG_FAIL="K/7:p/standard/stats")
    assert r.returncode == 1
    assert _said(january.home) == (
        "collect-failed", "Season numbers missing", "info",
        "Weeks 1 to 18 are not all in: 17 of 18 results. CBS didn't give every "
        "page." + AGAIN)
    assert "SWEEP week 7 not in: results-K.txt: a slow page\n" in r.stdout
    assert "ERROR: sweep: Weeks 1 to 18 are not all in" in r.stderr
    assert _units(january, 7) == []             # never a half-filled week
    r, urls = january("2027-01-14")
    assert r.returncode == 0 and len(urls) == 8
    assert all("/7:p/" in u for u in urls)
    assert _said(january.home)[-1] == "Weeks 1 to 18 are in: 18 of 18 results."
    assert _units(january, 7) == ["2027-01-14-backfill"]
    assert _units(january, 6) == ["2027-01-13-backfill"]


def test_a_copy_that_failed_is_made_again_without_cbs(january):
    down = january.home.home / "pi-down"
    down.write_text("")
    r, _urls = january("2027-01-13")
    assert r.returncode == 1
    # Nothing is missing, so the title doesn't say so.
    assert _said(january.home) == (
        "collect-failed", COPY_FAILED, "info",
        "Weeks 1 to 18 are in on the Mac mini, but not every backup copy "
        "could be made or checked." + AGAIN)
    down.unlink()
    r, urls = january("2027-01-14")
    assert (r.returncode, urls) == (0, [])
    assert _said(january.home)[-1] == "Weeks 1 to 18 are in: 18 of 18 results."
    assert _units(january, 3) == ["2027-01-13-backfill"]


def test_projections_cbs_no_longer_serves_do_not_fail_a_sweep(january):
    r, _urls = january("2027-01-13", RIG_FAIL="projections")
    assert r.returncode == 0
    assert _said(january.home)[-1] == "Weeks 1 to 18 are in: 18 of 18 results."
    note = january.weeks / "wk01" / "2027-01-13-backfill" / "COLLECTED.txt"
    assert "not_refreshed_this_run: RB-WR-TE.txt" in note.read_text()


def test_pages_of_the_next_season_are_never_filed(january):
    # Rolled over: every page reads well, and nobody has played.
    for week in range(1, 19):
        january.serve(week, points="none")
    r, _urls = january("2027-01-13")
    assert r.returncode == 1 and _nothing_filed(january)
    assert "week 4 not in: results-K.txt: nobody on it has played" in r.stdout
    assert _said(january.home)[-1].startswith(
        "Weeks 1 to 18 are not all in: 0 of 18 results.")


def test_a_cbs_that_serves_nothing_is_not_asked_144_times(january):
    r, urls = january("2027-01-13", RIG_FAIL="/stats/")
    assert r.returncode == 1 and len(urls) == 4
    assert "SWEEP stopped" in r.stdout
    assert "0 of 18" in _said(january.home)[-1]


def test_a_sign_out_waits_and_its_own_alert_is_the_only_one(january):
    r, urls = january("2027-01-13", signed_out=True)
    assert r.returncode == 3 and urls == []
    assert _said(january.home)[0] == "cbs-signed-out"
    assert "Weeks 1 to 18 wait: CBS is signed out." in r.stdout
    r, _urls = january("2027-01-14")
    assert r.returncode == 0
    assert _said(january.home)[-1] == "Weeks 1 to 18 are in: 18 of 18 results."


def test_the_last_try_says_so(january):
    r, _urls = january("2027-01-31", RIG_FAIL="/stats/")
    assert r.returncode == 1
    assert _said(january.home)[-1] == (
        "Weeks 1 to 18 are not all in: 0 of 18 results. CBS didn't give every "
        "page. Still missing: weeks 1 to 18. That was the last try by itself; John takes it by hand.")
    r, _urls = january("2027-01-31", signed_out=True)
    assert [a.split("--kind ")[1].split()[0] for a in _alerts(january.home)] \
        == ["cbs-signed-out", "collect-failed"]


def test_the_last_try_names_the_weeks_that_are_missing(january):
    r, _urls = january("2027-01-31",
                       RIG_FAIL="K/(7|11|12):p/standard/stats")
    assert r.returncode == 1
    assert _said(january.home)[-1] == (
        "Weeks 1 to 18 are not all in: 15 of 18 results. CBS didn't give every "
        "page. Still missing: weeks 7, 11 and 12. That was the last try by itself; John takes it by hand.")


def test_a_team_page_that_shows_no_week_does_not_stop_a_sweep(january):
    # The sign-in check exits 4, and the results pages load as ever.
    r, urls = january("2027-01-13", RIG_FAIL="/teams$")
    assert r.returncode == 4 and len(urls) == 18 * 8
    assert _said(january.home)[-1] == "Weeks 1 to 18 are in: 18 of 18 results."


def test_a_cbs_that_is_down_is_given_up_after_one_week(january):
    down = dict(RIG_FAIL="/teams$|/stats/")
    r, urls = january("2027-01-13", **down)
    assert r.returncode == 4 and len(urls) == 4
    assert "0 of 18 results. CBS didn't give" in _said(january.home)[-1]
    # Still down: tried again, and not said again. Another reason is.
    r, urls = january("2027-01-14", **down)
    assert r.returncode == 4 and len(urls) == 4
    assert _alerts(january.home) == []
    assert "SWEEP: the same as the last note, so nothing was sent" in r.stdout
    for week in range(1, 19):
        january.serve(week, points="none")
    january("2027-01-15")
    assert _said(january.home)[-1].endswith(
        "0 of 18 results. CBS shows nobody as having played in weeks 1 to 18."
        + AGAIN)


def test_a_rehearsal_reads_and_sends_nothing(january):
    r, urls = january("2027-01-13", "--dry-run")
    assert r.returncode == 0 and urls == []
    assert "dry run: Weeks 1 to 18 are due; nothing was read or sent" \
        in r.stdout
    assert _alerts(january.home) == [] and _nothing_filed(january)


# CBS's results pages don't name their week, so a wrong one reads well. Each
# case is what CBS would serve at week 7's address.
WRONG = {
    "another week": (dict(opponents=18), "another week's page: "),
    "season totals": (dict(points="season"), "players have other points than"),
    "nobody": (dict(points="none"), "nobody on it has played"),
    "100 rows": (dict(rows=100), "players on it have played, "),
}


@pytest.mark.parametrize("why", sorted(WRONG))
@pytest.mark.parametrize("copy", [True, False], ids=["copy", "no-copy"])
def test_a_page_that_cannot_be_the_weeks_is_never_filed(january, why, copy):
    odd, words = WRONG[why]
    if not copy:
        shutil.rmtree(str(january.weeks / "wk07"))
        words = {"another week": "it has week 18's opponents",
                 "season totals": "its points are more than twice any other "
                                  "week's"}.get(why, words)
    january.serve(7, **odd)
    r, _urls = january("2027-01-13")
    assert r.returncode == 1 and _units(january, 7) == []
    assert "SWEEP week 7 not in: results-RB-WR-TE.txt: " in r.stdout
    assert words in r.stdout
    assert _said(january.home) == (
        "collect-failed", "Season numbers missing", "info",
        "Weeks 1 to 18 are not all in: 17 of 18 results. %s%s" % (
            "CBS shows nobody as having played in week 7." if why == "nobody"
            else "What CBS shows for week 7 can't be right.", AGAIN))
    january.serve(7)                          # and the right one is taken
    r, urls = january("2027-01-14")
    assert r.returncode == 0 and len(urls) == 8


@pytest.mark.parametrize("copies", ["all", "18 only", "none"])
def test_one_page_for_every_week_is_never_18_of_18(january, copies):
    if copies == "none":
        shutil.rmtree(str(january.weeks))
    elif copies == "18 only":
        for week in range(1, 18):
            shutil.rmtree(str(january.weeks / ("wk%02d" % week)))
    for week in range(1, 19):
        shutil.rmtree(str(january.home.pages / ("wk%d" % week)))
    for group, text in _results(18).items():
        (january.home.pages / ("results-%s.txt" % group)).write_text(text)
    r, _urls = january("2027-01-13")
    assert r.returncode == 1
    assert ": %d of 18 results. What CBS shows" % (copies != "none") \
        in _said(january.home)[-1]
    record = january.home.root / "data/cache/season-sweeps.json"
    assert list(json.loads(record.read_text())) == ["said"]     # none is done


def test_two_weeks_with_the_same_opponents_are_both_refused(january):
    # Neither has a copy, and CBS serves week 18's page at both addresses.
    for week in (17, 18):
        shutil.rmtree(str(january.weeks / ("wk%d" % week)))
    january.serve(17, opponents=18)
    r, _urls = january("2027-01-13")
    assert r.returncode == 1
    assert "SWEEP week 17 not in: results-K.txt: it has week 18's opponents\n" \
        in r.stdout
    assert "SWEEP week 18 not in: results-K.txt: it has week 17's opponents\n" \
        in r.stdout
    assert _units(january, 17) == _units(january, 18) == []
    assert "16 of 18 results. What CBS shows" in _said(january.home)[-1]
    january.serve(17)                           # and the right ones are taken
    r, urls = january("2027-01-14")
    assert r.returncode == 0 and len(urls) == 2 * 8


def test_a_bad_first_copy_does_not_refuse_the_right_page(january):
    # Week 7's first copy came before the points were final.
    unit = january.weeks / "wk07" / "2027-01-11-results"
    unit.mkdir()
    for group, text in _results(7, points="early").items():
        (unit / ("results-%s.txt" % group)).write_text(text)
    r, _urls = january("2027-01-13")
    assert r.returncode == 0, r.stdout
    assert _units(january, 7) == ["2027-01-11-results", "2027-01-13-backfill"]


def test_a_good_copy_filed_by_hand_ends_the_refusals(january, collect):
    shutil.rmtree(str(january.weeks / "wk07"))
    unit = january.weeks / "wk07" / "2026-10-27-results"
    unit.mkdir(parents=True)
    for group, text in _results(7, points="early").items():
        (unit / ("results-%s.txt" % group)).write_text(text)
    r, _urls = january("2027-01-13")
    assert r.returncode == 1 and _units(january, 7) == ["2026-10-27-results"]
    # Kept, though the one copy on file speaks against it.
    _rc, out = collect("--results-week", "7", "--date", "2027-01-13")
    assert "results-RB-WR-TE.txt: kept, but" in out
    r, _urls = january("2027-01-14")
    assert r.returncode == 0, r.stdout


@pytest.mark.parametrize("first,used", [
    (dict(rows=130), "2026-10-30"),     # half drawn, or two games postponed
    (dict(), "2026-10-27")], ids=["fuller", "poorer"])
def test_the_fuller_weekly_copy_is_used(january, collect, first, used):
    shutil.rmtree(str(january.weeks / "wk07"))
    unit = january.weeks / "wk07" / "2026-10-27-results"
    unit.mkdir(parents=True)
    for group, text in _results(7, **first).items():
        (unit / ("results-%s.txt" % group)).write_text(text)
    # In season the earlier weeks are there, dated before it.
    for week in range(1, 19):
        if week != 7:
            old = january.weeks / ("wk%02d" % week)
            os.rename(str(old / "2027-01-12-results"),
                      str(old / "2026-10-19-backfill"))
    january.serve(7, **({} if first else dict(rows=130)))
    rc, out = collect("--results-week", "7", "--date", "2026-10-30")
    assert (rc, "kept, but" in out) == ((0, False) if first else (1, True))
    units, _doubtful = gamelogs.find_results_units(str(january.weeks), 2026)
    assert os.path.basename(units[7]) == used + "-results"


def test_a_wrong_page_does_not_discredit_the_week_it_shows(january, collect):
    # CBS serves week 15's page for week 16, which has no copy yet.
    for week in (16, 17, 18):
        shutil.rmtree(str(january.weeks / ("wk%d" % week)))
    for week in range(1, 16):
        old = january.weeks / ("wk%02d" % week)
        os.rename(str(old / "2027-01-12-results"),
                  str(old / "2026-12-22-results"))
    january.serve(16, opponents=15)
    rc, out = collect("--results-week", "16", "--date", "2026-12-29")
    assert rc == 1 and "it has week 15's opponents" in out
    assert "no good copy on file for week 16; John" in out
    units, _doubtful = gamelogs.find_results_units(str(january.weeks), 2026)
    assert sorted(units) == list(range(1, 16))
    january.serve(16)                           # and Friday brings the right one
    rc, out = collect("--results-week", "16", "--date", "2027-01-01")
    assert rc == 0, out


def test_a_later_good_copy_clears_a_week_that_had_a_wrong_one(january):
    # Week 16's first copy was week 17's page. Its second one shows that week
    # 17's own copy, made after the wrong one, is not another week's.
    unit = january.weeks / "wk16" / "2027-01-02-results"
    unit.mkdir()
    for group, text in _results(17).items():
        (unit / ("results-%s.txt" % group)).write_text(text)
    units, _doubtful = gamelogs.find_results_units(str(january.weeks), 2026)
    assert sorted(units) == list(range(1, 19))


def _blank_out(january):
    """Full player lists, and nobody has played: CBS after it has rolled over,
    or with its statistics down."""
    for week in range(1, 19):
        january.serve(week, points="none")


def _saved(january):
    return json.loads((january.home.root / "data/cache/season-sweeps.json")
                      .read_text())


@pytest.mark.parametrize("day", [20, 23])
def test_a_rolled_over_cbs_is_said_once_and_ends_the_sweeps(january, day):
    assert january("2027-01-13")[0].returncode == 0
    _alerts(january.home)
    if day != 20:                           # CBS was slow until it rolled over
        january("2027-01-20", RIG_FAIL="/stats/")
        assert "0 of 2 results. CBS didn't" in _said(january.home)[-1]
    _blank_out(january)
    # The first blank morning is said as what it is, and asking twice that day
    # doesn't make it two.
    r, _urls = january("2027-01-%d" % day)
    assert r.returncode == 1
    assert "SWEEP week 18 not in: results-K.txt: nobody on it has" in r.stdout
    assert _said(january.home)[-1] == (
        "Weeks 17 to 18 are not all in: 0 of 2 results. " + BLANK + AGAIN)
    r, _urls = january("2027-01-%d" % day)
    assert r.returncode == 1 and _alerts(january.home) == []
    r, urls = january("2027-01-%d" % (day + 1))
    assert r.returncode == 0 and len(urls) == 2 * 4
    assert _said(january.home) == (
        "season-sweep", "The season's last numbers", "info", ROLLED)
    assert sorted(_saved(january)) == ["2027-01-13", "2027-01-20"]
    r, urls = january("2027-01-%d" % (day + 2))
    assert "the login job rests" in r.stdout
    assert urls == [] and _alerts(january.home) == []


def test_one_blank_morning_does_not_end_the_last_sweep(january):
    assert january("2027-01-13")[0].returncode == 0
    _blank_out(january)                         # for this one morning
    r, _urls = january("2027-01-20")
    assert r.returncode == 1 and "2027-01-20" not in _saved(january)
    _alerts(january.home)
    for week in range(1, 19):
        january.serve(week)
    r, urls = january("2027-01-21")
    assert r.returncode == 0 and len(urls) == 2 * 8
    assert _said(january.home)[-1] == "Weeks 17 to 18 are in: 2 of 2 results."
    assert _units(january, 17)[-1] == "2027-01-21-backfill"
    assert sorted(_saved(january)) == ["2027-01-13", "2027-01-20"]


# What the morning between two blank ones shows, and whether the second blank
# one is then believed.
BETWEEN = {"signed out": True, "down": True, "a lost page": True,
           "a lost week": True, "a wrong page": False, "half a page": False}


@pytest.mark.parametrize("what", sorted(BETWEEN))
def test_a_morning_that_shows_something_else_starts_again(january, what):
    assert january("2027-01-13")[0].returncode == 0
    _blank_out(january)
    january("2027-01-20")
    _alerts(january.home)
    if what == "a wrong page":
        january.serve(18, opponents=3)
    elif what == "half a page":             # three of its four pages are right
        january.serve(18)
    r, _urls = january("2027-01-21", signed_out=what == "signed out",
                       RIG_FAIL={"down": "/stats/",
                                 "a lost page": "K/18:p/standard/stats",
                                 "a lost week": "/17:p/standard/stats",
                                 "half a page": "K/18:p/standard/stats",
                                 }.get(what, "never"))
    assert r.returncode != 0
    if what in ("a lost page", "a lost week"):      # no other news either
        assert _alerts(january.home) == []
    _blank_out(january)
    r, _urls = january("2027-01-22")
    assert (r.returncode == 0) == BETWEEN[what], r.stdout
    if not BETWEEN[what]:
        assert january("2027-01-23")[0].returncode == 0
    assert ROLLED in _alerts(january.home)[-1]


def test_a_lost_page_among_blank_ones_does_not_start_the_count(january):
    assert january("2027-01-13")[0].returncode == 0
    _alerts(january.home)
    _blank_out(january)
    january("2027-01-20", RIG_FAIL="K/18:p/standard/stats")
    assert _said(january.home)[-1] == (
        "Weeks 17 to 18 are not all in: 0 of 2 results. " + BLANK + AGAIN)
    assert "blank" not in _saved(january)
    r, _urls = january("2027-01-21")
    assert r.returncode == 1 and _alerts(january.home) == []
    assert _saved(january)["blank"] == "2027-01-21"
    assert january("2027-01-22")[0].returncode == 0


def test_a_morning_that_was_killed_starts_the_count_again(january):
    assert january("2027-01-13")[0].returncode == 0
    _blank_out(january)
    january("2027-01-21")
    assert _saved(january)["blank"] == "2027-01-21"
    # Week 17 comes in, so CBS had not rolled over, and then week 18 hangs.
    january.serve(17)
    january("2027-01-22", RIG_HANG="/18:p/standard/stats",
            SFFL_SWEEP_GRACE_S="0", SFFL_SWEEP_TIMEOUT_S="8")
    assert _units(january, 17)[-1] == "2027-01-22-backfill"
    _alerts(january.home)
    r, _urls = january("2027-01-23")
    assert r.returncode == 1 and "2027-01-20" not in _saved(january)
    assert "rolled over" not in _said(january.home)[-1]
    assert january("2027-01-24")[0].returncode == 0
    assert "The earlier copies of week 18 stay" in _said(january.home)[-1]


def test_a_record_that_cannot_be_written_never_costs_a_week(january):
    assert january("2027-01-13")[0].returncode == 0
    _blank_out(january)
    january("2027-01-20")
    for week in (17, 18):
        january.serve(week)
    cache = january.home.root / "data" / "cache"
    cache.chmod(0o500)
    try:
        r, _urls = january("2027-01-21")
    finally:
        cache.chmod(0o700)
    assert "WARN: sweep: the blank morning stays on record" in r.stderr
    for week in (17, 18):
        assert _units(january, week)[-1] == "2027-01-21-backfill"


def test_a_week_that_came_in_says_cbs_had_not_rolled_over(january):
    # On 01-20 week 17 comes in and week 18 is blank, so that morning can't be
    # the first of a rollover.
    assert january("2027-01-13")[0].returncode == 0
    january.serve(18, points="none")
    for day in ("2027-01-20", "2027-01-21"):
        assert january(day)[0].returncode == 1, day
        assert "2027-01-20" not in _saved(january)
    _alerts(january.home)
    assert january("2027-01-22")[0].returncode == 0
    assert "The earlier copies of week 18 stay" in _said(january.home)[-1]


@pytest.mark.parametrize("first", ["2026-01-21", "2027-01-19", "2027-02-20",
                                   "", 3, None, ["2027-01-20"]])
def test_a_blank_morning_that_is_not_this_sweeps_does_not_count(january,
                                                                first):
    assert january("2027-01-13")[0].returncode == 0
    _record(january.home, dict(_saved(january), blank=first))
    _blank_out(january)
    assert january("2027-01-21")[0].returncode == 1
    assert _saved(january)["blank"] == "2027-01-21"
    assert january("2027-01-22")[0].returncode == 0


def test_a_rollover_with_a_copy_missing_is_no_success(january):
    down = january.home.home / "pi-down"
    down.write_text("")
    january("2027-01-13")
    _blank_out(january)
    january("2027-01-20")
    _alerts(january.home)
    january("2027-01-21")
    # Nothing came in, so it doesn't say that anything did.
    assert _said(january.home) == (
        "collect-failed", COPY_FAILED, "info",
        "CBS has rolled over to the next season. The earlier copies of weeks "
        "17 and 18 stay on the Mac mini, but not every backup copy could be "
        "made or checked." + AGAIN)
    down.unlink()
    r, _urls = january("2027-01-22")
    assert r.returncode == 0
    assert "CBS has rolled over" in _said(january.home)[-1]


@pytest.mark.parametrize("pi", ["down", "up"])
def test_a_sign_out_on_the_last_day_never_hides_a_missing_copy(january, pi):
    # Every week is in the archive, and the Pi has none of them.
    down = january.home.home / "pi-down"
    down.write_text("")
    for day in ("2027-01-13", "2027-01-20"):
        assert january(day)[0].returncode == 1
    _alerts(january.home)
    if pi == "up":
        down.unlink()
    r, urls = january("2027-01-31", signed_out=True)
    assert r.returncode == 3 and urls == []
    first, last = _alerts(january.home)
    assert "--kind cbs-signed-out" in first
    assert ("2027-01-20" in _saved(january)) == (pi == "up")
    assert ("Weeks 1 to 18 are in: 18 of 18 results." if pi == "up" else
            "Weeks 1 to 18 are in on the Mac mini, but not every backup copy "
            "could be made or checked." + LAST) in last


@pytest.mark.parametrize("last", ["signed out", "blank", "stopped"])
@pytest.mark.parametrize("back", [False, True], ids=["away", "back"])
@pytest.mark.parametrize("where", ["pi", "repo"])
def test_the_last_morning_makes_or_names_a_missing_copy(january, where, back,
                                                        last):
    # Weeks 17 and 18 are only on the mini, from 01-13, and CBS shows nobody as
    # having played: a copy that no later morning makes.
    down = january.home.home / "pi-down"
    repo = january.home.home / "Projects" / "fantasy-football-data"
    aside = repo.with_name("aside")
    if where == "pi":
        down.write_text("")
    else:
        repo.rename(aside)
    january("2027-01-13")
    _blank_out(january)
    if last != "blank":                     # else the first one is the last day
        january("2027-01-20")
    _alerts(january.home)
    if back and where == "pi":
        down.unlink()
    elif back:
        aside.rename(repo)
    env = dict(RIG_HANG="/stats/", SFFL_SWEEP_GRACE_S="0",
               SFFL_SWEEP_TIMEOUT_S="8") if last == "stopped" else {}
    r, _urls = january("2027-01-31", signed_out=last == "signed out", **env)
    note = _alerts(january.home)[-1]
    made = [line for line in r.stdout.splitlines()
            if line.startswith("COLLECT OK %s 2027-01-13-backfill" % where)]
    for week in ("/wk17/", "/wk18/"):
        assert any(week in line for line in made) == back
    assert "Season numbers missing" not in note and "Still missing" not in note
    assert ("--title %s --" % (LAST_NUMBERS if back else COPY_FAILED)) in note
    assert (" The earlier copies of weeks 17 and 18 stay" + (
        "." if back else " on the Mac mini, but not every backup copy could "
        "be made or checked.") + LAST) in note


def test_a_pi_that_is_down_only_on_the_last_day_is_no_news(january):
    # The first sweep is recorded, and it is only once every copy was made.
    assert january("2027-01-13")[0].returncode == 0
    _alerts(january.home)
    _blank_out(january)
    (january.home.home / "pi-down").write_text("")
    january("2027-01-31")
    assert _said(january.home)[1:] == (
        LAST_NUMBERS, "info", "Weeks 17 to 18 are not all in: 0 of 2 results. "
        + BLANK + " The earlier copies of weeks 17 and 18 stay." + LAST)


def test_the_last_note_names_a_missing_week_and_a_missing_copy(january):
    (january.home.home / "pi-down").write_text("")
    january("2027-01-13", RIG_FAIL="K/3:p/standard/stats")
    # Until the last day the next morning makes the copy, so it isn't said.
    assert _said(january.home)[-1] == (
        "Weeks 1 to 18 are not all in: 17 of 18 results. CBS didn't give every "
        "page." + AGAIN)
    january("2027-01-31", RIG_FAIL="K/(3|18):p/standard/stats")
    assert _said(january.home)[1:] == (
        "Season numbers missing", "info",
        "Weeks 1 to 18 are not all in: 16 of 18 results. CBS didn't give every "
        "page. Still missing: week 3. The earlier copies of week 18 stay on "
        "the Mac mini, but not every backup copy could be made or checked."
        + LAST)


def test_copies_that_break_off_on_the_last_morning_are_said(monkeypatch):
    # What ended the sweep can be the copying itself, and then it breaks twice.
    lg, said = _league(), []

    def broken(*_args):
        raise RuntimeError

    since = {17: _day("2027-01-20"), 18: _day("2027-01-20")}
    monkeypatch.setattr(cli, "_sweep_plan", lambda args: (
        lg, _day("2027-01-31"), {}, [], since, True))
    monkeypatch.setattr(cli, "_weeks_left", lambda *a: [17, 18])
    monkeypatch.setattr(cli, "_earlier_copies", lambda *a: {
        17: "2027-01-13-backfill", 18: "2027-01-13-backfill"})
    monkeypatch.setattr(cli, "_copy_swept", broken, raising=False)
    monkeypatch.setattr(cli, "_say_failed_sweep",
                        lambda *a, **kw: said.append(a))
    cli._say_stopped(None)
    assert said[0][:2] == (COPY_FAILED, _stopped(
        ": 0 of 2 results are in. The earlier copies of weeks 17 and 18 stay "
        "on the Mac mini, but not every backup copy could be made or checked."
        + LAST)[-1])


def test_a_note_is_in_the_log_before_it_goes_out(monkeypatch, capsys):
    # The backup push can send Jeff to the log for it (`sffl.notify`).
    monkeypatch.setattr("sffl.notify.deliver",
                        lambda *a, **kw: said.append(capsys.readouterr().out))
    said = []
    cli._tell_once("said", "x", "A title", "All the words.")
    assert said == ["NOTE: A title. All the words.\n"]


# A failure on the mini itself is not a backup's (board 1b263a12).

def _damage(january, week, day="2027-01-13"):
    """One file of the mini's own copy no longer matches its checksum."""
    with open(str(january.weeks / ("wk%02d" % week) / (day + "-backfill")
                  / "COLLECTED.txt"), "a") as fh:
        fh.write("damaged\n")


def _put_back(january, week, day="2027-01-13"):
    path = str(january.weeks / ("wk%02d" % week) / (day + "-backfill")
               / "COLLECTED.txt")
    with open(path) as fh:
        text = fh.read()
    with open(path, "w") as fh:
        fh.write(text.replace("damaged\n", ""))


def test_pages_the_mini_cannot_file_are_said_as_that(january):
    # The last morning: CBS gives good pages, and the disk takes none of them.
    assert january("2027-01-13")[0].returncode == 0
    _alerts(january.home)
    folders = [january.weeks / "wk17", january.weeks / "wk18"]
    for folder in folders:
        folder.chmod(0o500)
    try:
        r, _urls = january("2027-01-31")
    finally:
        for folder in folders:
            folder.chmod(0o700)
    assert "COLLECT FAILED archive 2027-01-31-backfill" in r.stdout
    assert _said(january.home)[1:] == (
        COPY_FAILED, "info", "Weeks 17 to 18 are not all in: 0 of 2 results."
        + MINI + " The earlier copies of weeks 17 and 18 stay." + LAST)


@pytest.mark.parametrize("pi", ["down", "up"])
def test_a_damaged_copy_on_the_mini_is_no_failed_backup(january, pi):
    down = january.home.home / "pi-down"
    down.write_text("")                     # so that the sweep stays open
    january("2027-01-13")
    _alerts(january.home)
    _damage(january, 3)
    if pi == "up":
        down.unlink()
    r, urls = january("2027-01-14")
    assert r.returncode == 1 and urls == []
    assert "COLLECT FAILED archive 2027-01-13-backfill: checksum" in r.stdout
    # Trying again mends the backups only, so nothing else is said to.
    assert _said(january.home)[1:] == (
        COPY_FAILED, "info", "Weeks 1 to 18 are in, but t" + (DAMAGED % 3)[2:]
        + ("" if pi == "up" else
           " Not every backup copy could be made or checked." + QUIET))
    assert _saved(january).get("2027-01-13") is None
    # The same damage is no other news, and once it is put back all is well.
    r, _urls = january("2027-01-15")
    assert r.returncode == 1 and _alerts(january.home) == []
    down.unlink() if pi == "down" else None
    _put_back(january, 3)
    r, urls = january("2027-01-16")
    assert (r.returncode, urls) == (0, [])
    assert _said(january.home)[-1] == "Weeks 1 to 18 are in: 18 of 18 results."


def test_a_note_promises_news_only_where_news_will_come(january):
    # Beside week 3's damaged copy and the Pi: a copy the mini can't check.
    down = january.home.home / "pi-down"
    down.write_text("")                     # so that the sweep stays open
    january("2027-01-13")
    _alerts(january.home)
    _damage(january, 3)
    closed = january.weeks / "wk05" / "2027-01-13-backfill" / "MANIFEST.sha256"
    closed.chmod(0)
    january("2027-01-14")
    words = DAMAGED % 3 + " Not every backup copy could be made or checked."
    assert _said(january.home)[-1] == (
        "Weeks 1 to 18 are in, but t" + MINI[2:] + words + REST)
    closed.chmod(0o600)
    january("2027-01-15")                   # the news it promised
    assert _said(january.home)[-1] == (
        "Weeks 1 to 18 are in, but t" + words[2:] + QUIET)
    down.unlink()                           # and what comes without any
    r, _urls = january("2027-01-16")
    assert r.returncode == 1 and _alerts(january.home) == []


def test_two_damaged_copies_and_a_week_that_is_missing(january):
    down = january.home.home / "pi-down"
    down.write_text("")
    january("2027-01-13", RIG_FAIL="K/7:p/standard/stats")
    down.unlink()
    _alerts(january.home)
    for week in (3, 5):
        _damage(january, week)
    # The missing week is tried again; the damaged ones are not, and are named.
    january("2027-01-14", RIG_FAIL="K/7:p/standard/stats")
    assert _said(january.home) == (
        "collect-failed", "Season numbers missing", "info",
        "Weeks 1 to 18 are not all in: 17 of 18 results. CBS didn't give every "
        "page. The Mac mini's own copies of weeks 3 and 5 are damaged; John "
        "puts them back from the private repo." + REST)
    # One of them put back is news.
    _put_back(january, 5)
    january("2027-01-15", RIG_FAIL="K/7:p/standard/stats")
    assert (DAMAGED % 3) + REST in _said(january.home)[-1]


@pytest.mark.parametrize("weeks", [[17], [17, 18]])
def test_a_rollover_over_damaged_copies_never_says_they_stay(january, weeks):
    # Before the last morning, with nothing left that a later one could mend.
    assert january("2027-01-13")[0].returncode == 0
    _blank_out(january)
    january("2027-01-20")
    _alerts(january.home)
    for week in weeks:
        _damage(january, week)
    r, _urls = january("2027-01-21")
    assert r.returncode == 1 and "2027-01-20" not in _saved(january)
    assert _said(january.home) == (
        "collect-failed", COPY_FAILED, "info",
        "CBS has rolled over to the next season." + (
            DAMAGED % 17 + " The earlier copies of week 18 stay."
            if len(weeks) == 1 else
            " The Mac mini's own copies of weeks 17 and 18 are damaged; John "
            "puts them back from the private repo."))


def _spoil(january, week, how, day="2027-01-13"):
    """What became of the private repo's own copy."""
    unit = (january.home.home / "Projects/fantasy-football-data/2026/cbs"
            / "weekly" / ("wk%02d" % week) / (day + "-backfill"))
    if how == "gone":
        shutil.rmtree(str(unit))
    elif how == "changed":
        (unit / "K.txt").write_text("damaged")
    else:                                   # a copy that was cut off
        (unit / "MANIFEST.sha256").write_bytes(
            {"no list": b"\xff", "empty list": b""}[how])


@pytest.mark.parametrize("repo,pi,words", [
    ("gone", "GOOD", (DAMAGED % 3).replace("the private repo", "the Pi")),
    ("gone", "NONE", GONE % 3), ("changed", "BAD", GONE % 3),
    ("no list", "NONE", GONE % 3), ("empty list", "NONE", GONE % 3),
    # Nobody can tell: the Pi says nothing that can be used, or is down.
    ("gone", "", UNKNOWN % 3), ("gone", None, UNKNOWN % 3)])
def test_the_note_names_the_backup_that_has_a_damaged_week(january, repo, pi,
                                                           words):
    down = january.home.home / "pi-down"
    down.write_text("")                     # so that the sweep stays open
    january("2027-01-13")
    _alerts(january.home)
    if pi is not None:
        down.unlink()
        (january.home.home / "pi-copy").write_text(pi)
    _damage(january, 3)
    _spoil(january, 3, repo)
    r, _urls = january("2027-01-14")
    assert r.returncode == 1
    assert _said(january.home)[1:] == (
        COPY_FAILED, "info", "Weeks 1 to 18 are in, but t" + words[2:]
        + ("" if pi is not None else
           " Not every backup copy could be made or checked." + QUIET))
    where = ("the Pi" if pi == "GOOD" else
             "none" if words == GONE % 3 else "not known")
    assert "COLLECT FAILED archive 2027-01-13-backfill: checksum mismatch in" \
        in r.stdout and "; good backup: %s\n" % where in r.stdout


def test_a_week_taken_again_ends_a_damage_no_backup_can_mend(january, collect):
    down = january.home.home / "pi-down"
    down.write_text("")
    january("2027-01-13")
    down.unlink()
    (january.home.home / "pi-copy").write_text("NONE")
    _damage(january, 3)
    _spoil(january, 3, "gone")
    january("2027-01-14")
    _alerts(january.home)
    # What the runbook says to do, on a later day than the damaged copy.
    rc, _out = collect("--backfill-weeks", "3", "--date", "2027-01-14")
    assert rc == 0 and _units(january, 3) == ["2027-01-13-backfill",
                                              "2027-01-14-backfill"]
    r, urls = january("2027-01-15")
    assert (r.returncode, urls) == (0, [])
    assert _said(january.home)[-1] == "Weeks 1 to 18 are in: 18 of 18 results."


def test_two_damaged_weeks_one_with_a_backup_and_one_without(january):
    lost = dict(RIG_FAIL="K/7:p/standard/stats")
    january("2027-01-13", **lost)
    _alerts(january.home)
    (january.home.home / "pi-copy").write_text("NONE")
    for week in (3, 5):
        _damage(january, week)
    _spoil(january, 3, "gone")
    january("2027-01-14", **lost)
    assert _said(january.home)[-1] == (
        "Weeks 1 to 18 are not all in: 17 of 18 results. CBS didn't give every "
        "page." + GONE % 3 + DAMAGED % 5 + REST)
    # That the other backup is gone too is other news, and then it is not.
    _spoil(january, 5, "gone")
    january("2027-01-15", **lost)
    assert (" The Mac mini's own copies of weeks 3 and 5 are damaged, and "
            "neither the Pi nor the private repo has good ones. John takes "
            "them from CBS again while CBS still has them." + REST) \
        in _said(january.home)[-1]
    january("2027-01-16", **lost)
    assert _alerts(january.home) == []


def test_after_a_rollover_no_week_is_promised_from_cbs(january):
    assert january("2027-01-13")[0].returncode == 0
    _blank_out(january)
    january("2027-01-20")
    _alerts(january.home)
    (january.home.home / "pi-copy").write_text("NONE")
    _damage(january, 17)
    _spoil(january, 17, "gone")
    january("2027-01-21")
    assert _said(january.home)[-1] == (
        "CBS has rolled over to the next season. The Mac mini's own copy of "
        "week 17 is damaged, and neither the Pi nor the private repo has a "
        "good one. John saves what can still be read. The earlier copies of "
        "week 18 stay.")


def _backup(weeks, state):
    """A backup's folder of the weeks, as it was found: `good`, or what is
    wrong with it. Returns the folder whose rights to give back, if any."""
    from sffl import collect as col
    unit = weeks / "wk04" / "u"
    unit.mkdir(parents=True)
    (unit / "K.txt").write_text("page")
    col.write_manifest(str(unit))
    what, _, where = state.partition(" ")
    place = {"unit": unit, "week": unit.parent, "folder": weeks,
             "page": unit / "K.txt"}.get(where)
    if what == "no":
        shutil.rmtree(str(place))
    elif what == "empty":
        shutil.rmtree(str(place))
        place.mkdir()
    elif what == "closed":
        place.chmod(0)
        return place
    elif what == "changed":
        (unit / "K.txt").write_text("damaged")
    return None


@pytest.mark.parametrize("asked", ["the private repo", "the Pi"])
@pytest.mark.parametrize("state,answer", [
    ("good", True), ("changed", ""), ("no unit", ""), ("empty unit", ""),
    ("no week", ""), ("empty folder", ""),
    # Low 2 of 12-30: here nobody can say that it has none.
    ("no folder", None), ("closed folder", None), ("closed week", None),
    ("closed unit", None), ("closed page", None)])
def test_where_a_good_copy_is_looked_for(tmp_path, asked, state, answer):
    # The Pi gets the real shell line, with a folder in the place of its own.
    from sffl import collect as col
    pi, repo = tmp_path / "p i", tmp_path / "repo"
    states = {"the private repo": "no unit", "the Pi": "no unit", asked: state}

    def ssh(argv, **kw):
        assert argv[0] == "ssh"
        if "ls -d /srv" in argv[-1]:
            return subprocess.CompletedProcess(argv, 0, "/srv/x y/Documents\n",
                                               "")
        line = argv[-1].replace("/srv/x y/Documents/fantasy-football-data",
                                str(pi))
        return subprocess.run(["/bin/sh", "-c", line], **kw)

    closed = [_backup(pi / "2026" / "cbs-weekly", states["the Pi"]),
              _backup(repo / "2026/cbs/weekly", states["the private repo"])]
    step = col.Step("archive", "u", col.FAILED, "why", 4)
    try:
        col.find_backups([step], 2026, str(repo), "pi", ssh)
    finally:
        for path in closed:
            if path is not None:
                path.chmod(0o700)
    assert step.backup == (asked if answer is True else answer)
    # Told not to ask one of the two, nobody can say that neither has it.
    col.find_backups([step], 2026, None, None, ssh)
    assert step.backup is None


@pytest.mark.parametrize("answers,worst", [
    (["the Pi", ""], ""), (["the Pi", None], None), ([None, ""], ""),
    (["the Pi", None, ""], ""), (["the Pi", "the Pi"], "the Pi"),
    (["the Pi", "the private repo"], "the Pi and the private repo")])
def test_two_damaged_copies_of_one_week_say_the_worst(answers, worst):
    from sffl import collect as col
    for order in (answers, answers[::-1]):
        steps = [col.Step("archive", "u", col.FAILED, "why", 5)]
        steps[0].backup = "the private repo"
        for backup in order:
            steps.append(col.Step("archive", "u", col.FAILED, "why", 4))
            steps[-1].backup = backup
        assert cli._copy_trouble(steps).damaged == {
            4: worst, 5: "the private repo"}


def test_the_note_names_both_places_of_two_damaged_copies():
    assert cli._damage({3: "the Pi and the private repo", 5: "the Pi"}) == (
        " The Mac mini's own copies of week 3 are damaged; John puts them back "
        "from the Pi and the private repo."
        + (DAMAGED % 5).replace("the private repo", "the Pi"))


@pytest.mark.parametrize("mornings", [
    # {a damaged week: where its good copy is}, and whether Jeff hears of it.
    [("the Pi", True), (None, False), ("the Pi", False), ("", True),
     (None, False), ("", False), (None, False), ("the private repo", True)],
    [(None, True), ("the Pi", False), (None, False), ("", True)],
    # Straight from "couldn't be checked" to none: said, and said once.
    [(None, True), (None, False), ("", True), (None, False), ("", False)],
    [(None, True), ("", "fails"), ("", True), ("", False)],
    # A note that didn't go out is tried again.
    [("the Pi", True), ("", "fails"), ("", True), (None, False)]])
def test_only_another_answer_about_a_backup_is_news(tmp_path, monkeypatch,
                                                    mornings):
    monkeypatch.setattr(offseason, "STATE", str(tmp_path / "s.json"))
    sent, problems = [], []
    monkeypatch.setattr("sffl.notify.deliver", lambda *a, **_k: (
        sent.append(a) or list(problems)))
    for n, (backup, news) in enumerate(mornings):
        del sent[:]
        problems[:] = ["down"] if news == "fails" else []
        assert cli._say_failed_sweep("t", "w", "the same", [], False,
                                     {3: backup, 5: "the Pi"}) == problems
        assert bool(sent) == bool(news), n
    # With nothing damaged any more the answers are forgotten.
    assert cli._say_failed_sweep("t", "w", "the same", [], False, {}) == []
    assert "backups" not in offseason.load_done()


def test_an_answer_from_last_january_silences_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(offseason, "STATE", str(tmp_path / "s.json"))
    sent = []
    monkeypatch.setattr("sffl.notify.deliver",
                        lambda *a, **_k: sent.append(a) or [])
    for day, backup, notes in (("2027-01-14", "", 1), ("2028-01-13", None, 2),
                               ("2028-01-14", "", 3), ("2028-01-15", "", 3)):
        today = datetime.date.fromisoformat(day)
        monkeypatch.setattr("sffl.season.today", lambda today=today: today)
        cli._say_failed_sweep("t", "w", "the same", [], False, {3: backup})
        assert len(sent) == notes, day


def test_that_neither_place_has_a_good_copy_is_said_once_it_is_known(january):
    # Week 3 is damaged on the mini, the private repo has no copy of it, and
    # the Pi is down on the first morning.
    down = january.home.home / "pi-down"
    down.write_text("")                     # so that the sweep stays open
    january("2027-01-13")
    _alerts(january.home)
    _damage(january, 3)
    _spoil(january, 3, "gone")
    (january.home.home / "pi-copy").write_text("NONE")
    january("2027-01-14")
    assert (UNKNOWN % 3)[2:] in _said(january.home)[-1]
    down.unlink()
    january("2027-01-15")
    assert _said(january.home) == (
        "collect-failed", COPY_FAILED, "info",
        "Weeks 1 to 18 are in, but t" + (GONE % 3)[2:])
    for day in ("2027-01-16", "2027-01-17"):
        january(day)
        assert _alerts(january.home) == [], day


def test_a_pi_that_comes_and_goes_sends_no_note_each_time(january):
    # Low 4 of 12-30: week 3 is damaged on the mini, and only the Pi has it.
    down, copy_is = (january.home.home / name for name in ("pi-down",
                                                           "pi-copy"))
    down.write_text("")                     # so that the sweep stays open
    january("2027-01-13")
    _alerts(january.home)
    _damage(january, 3)
    _spoil(january, 3, "gone")
    for day, pi, note in (
            ("14", "GOOD", (DAMAGED % 3).replace("the private repo", "the Pi")),
            ("15", None, ""), ("16", "GOOD", ""), ("17", "NONE", GONE % 3),
            ("18", None, "")):
        if pi is None:
            down.write_text("")
        else:
            copy_is.write_text(pi)
            if down.exists():
                down.unlink()
        r, _urls = january("2027-01-" + day)
        assert r.returncode == 1, day
        if note:
            assert _said(january.home)[-1] == (
                "Weeks 1 to 18 are in, but t" + note[2:]), day
        else:
            assert _alerts(january.home) == [], day
            assert "SWEEP: the same as the last note" in r.stdout, day


@pytest.mark.parametrize("how", ["gone", "garbled"])
def test_a_copy_without_a_usable_checksum_list_is_damaged_too(tmp_path, how):
    from sffl import collect as col
    unit = tmp_path / "2026" / "cbs-weekly" / "wk04" / "2027-01-13-backfill"
    unit.mkdir(parents=True)
    if how == "garbled":
        (unit / col.MANIFEST).write_bytes(b"\xff no list\n")
    step, path = col.to_archive({}, "", str(tmp_path), 2026, 4,
                                "2027-01-13-backfill")
    assert (step.status, step.damaged, path) == (col.FAILED, 4, None)
    assert col.MANIFEST in step.detail and str(unit) in step.detail
    # A page that can't be filed is not damage, and trying again can mend it.
    step, _path = col.to_archive({"K.txt": str(tmp_path / "none")}, "",
                                 str(tmp_path), 2026, 5, "2027-01-13-backfill")
    assert (step.status, step.damaged) == (col.FAILED, None)


def test_the_weekly_note_does_not_offer_a_rerun_for_a_damaged_copy(monkeypatch):
    from argparse import Namespace
    from sffl import collect as col
    said = []
    monkeypatch.setattr("sffl.notify.deliver",
                        lambda _kind, _title, words, **_kw: said.append(words))
    for damaged in (None, 4):
        step = col.Step("archive", "2026-10-06-results", col.FAILED, "why",
                        damaged)
        step.backup = "the Pi"
        cli._notify_collect_failure([step], Namespace(alert_rc=0))
    assert "Rerunning the same collect" in said[0]
    assert said[1].endswith(
        "- archive 2026-10-06-results: why\nNothing was overwritten."
        + (DAMAGED % 4).replace("the private repo", "the Pi"))


@pytest.mark.parametrize("copy_is", ["good", "damaged"])
def test_a_rollover_confirmed_on_the_last_morning(january, copy_is):
    # The first sweep is on record, so the Pi being down is no news, but the
    # mini's own copies are checked before "nothing is missing" is said.
    assert january("2027-01-13")[0].returncode == 0
    _blank_out(january)
    january("2027-01-30")
    _alerts(january.home)
    (january.home.home / "pi-down").write_text("")
    if copy_is == "damaged":
        _damage(january, 17)
    r, _urls = january("2027-01-31")
    if copy_is == "good":
        assert r.returncode == 0
        assert _said(january.home) == (
            "season-sweep", LAST_NUMBERS, "info", ROLLED)
        assert sorted(_saved(january)) == ["2027-01-13", "2027-01-20"]
        return
    assert r.returncode == 1 and "2027-01-20" not in _saved(january)
    assert _said(january.home) == (
        "collect-failed", COPY_FAILED, "info",
        "CBS has rolled over to the next season." + DAMAGED % 17
        + " The earlier copies of week 18 stay." + LAST)


def test_a_sweep_that_broke_on_the_last_morning_checks_the_mini_too(january):
    assert january("2027-01-13")[0].returncode == 0
    _alerts(january.home)
    _damage(january, 18)
    january("2027-01-31", RIG_HANG="/stats/", SFFL_SWEEP_GRACE_S="0",
            SFFL_SWEEP_TIMEOUT_S="8")
    assert _said(january.home) == _stopped(
        ": 0 of 2 results are in." + DAMAGED % 18
        + " The earlier copies of week 17 stay." + LAST, COPY_FAILED)


def test_with_everything_in_and_copied_john_has_nothing_to_take(january):
    cache = january.home.root / "data" / "cache"
    cache.parent.mkdir(exist_ok=True)
    cache.write_text("not a folder")        # it breaks on writing the record
    r, _urls = january("2027-01-31")
    assert r.returncode == 1 and _said(january.home) == _stopped(
        ": 18 of 18 results are in. That was the last try by itself, and "
        "nothing is left to do.", LAST_NUMBERS)


def test_only_weeks_that_cbs_showed_are_called_blank(january):
    assert january("2027-01-13")[0].returncode == 0
    _alerts(january.home)
    _blank_out(january)
    # On this day week 18 is read first, and then none of week 17's pages load.
    january("2027-01-21", RIG_FAIL="/17:p/standard/stats")
    assert _said(january.home)[-1] == (
        "Weeks 17 to 18 are not all in: 0 of 2 results. CBS shows nobody as "
        "having played in week 18. CBS didn't give every page." + AGAIN)
    # When it gives week 17's too and they are as blank, that is no other news.
    r, _urls = january("2027-01-22")
    assert r.returncode == 1 and _alerts(january.home) == []


def test_only_a_week_with_a_wrong_page_is_called_wrong(january):
    # Week 17's pages are right, and the mini can't file them.
    assert january("2027-01-13")[0].returncode == 0
    _alerts(january.home)
    january.serve(18, opponents=3)
    folder = january.weeks / "wk17"
    folder.chmod(0o500)
    try:
        r, _urls = january("2027-01-20")
    finally:
        folder.chmod(0o700)
    assert "COLLECT FAILED archive 2027-01-20-backfill" in r.stdout
    assert _said(january.home)[-1] == (
        "Weeks 17 to 18 are not all in: 0 of 2 results. What CBS shows for "
        "week 18 can't be right." + MINI + AGAIN)


def test_a_sign_out_does_not_hold_up_a_missing_copy(january):
    # The last sweep has both weeks, and the private repo was away that day.
    assert january("2027-01-13")[0].returncode == 0
    repo = january.home.home / "Projects" / "fantasy-football-data"
    aside = repo.with_name("aside")
    repo.rename(aside)
    assert january("2027-01-20")[0].returncode == 1
    _alerts(january.home)
    r, urls = january("2027-01-21", signed_out=True)    # and still is
    assert r.returncode == 3 and urls == []
    assert "Weeks 17 to 18 wait: CBS is signed out." in r.stdout
    assert _said(january.home)[0] == "cbs-signed-out"
    # Once the copies are made nothing is left to sign in for.
    aside.rename(repo)
    r, urls = january("2027-01-22", signed_out=True)
    assert r.returncode == 3 and urls == [] and january.commits() == 2
    first, last = _alerts(january.home)
    assert "--kind cbs-signed-out" in first
    assert "Weeks 17 to 18 are in: 2 of 2 results." in last
    r, _urls = january("2027-01-23", signed_out=True)
    assert "the login job rests" in r.stdout and _alerts(january.home) == []


@pytest.mark.parametrize("how", ["blank", "signed out", "down"])
def test_the_last_note_calls_no_week_missing_that_is_on_file(january, how):
    # One blank morning, and CBS gives no second one before the jobs rest.
    assert january("2027-01-13")[0].returncode == 0
    _blank_out(january)
    if how != "blank":                      # else the first one is the last day
        january("2027-01-20")
    _alerts(january.home)
    january("2027-01-31", signed_out=how == "signed out",
            RIG_FAIL="/stats/" if how == "down" else "never")
    note = _alerts(january.home)[-1]
    assert "Season numbers missing" not in note and "Still missing" not in note
    assert "--title The season's last numbers" in note
    why = {"blank": " " + BLANK, "down": " CBS didn't give every page."}
    assert ("Weeks 17 to 18 are not all in: 0 of 2 results." + why.get(how, "")
            + " The earlier copies of weeks 17 and 18 stay. That was the last "
            "try by itself; John takes it by hand.") in note


@pytest.mark.parametrize("how", ["down", "stopped", "odd profile"])
def test_last_januarys_note_does_not_silence_this_ones_first(january, how):
    env = {"down": dict(RIG_FAIL="/stats/"),
           "stopped": dict(RIG_HANG="/stats/", SFFL_SWEEP_GRACE_S="0",
                           SFFL_SWEEP_TIMEOUT_S="4")}.get(how, {})
    if how == "odd profile":                # so what is due can't be told
        path = january.home.root / "leagues" / "sffl" / "2026.yaml"
        path.write_text(path.read_text().replace("login: 2027-01-31",
                                                 "login: soon"))
    january("2027-01-13", **env)
    note = _said(january.home)
    january("2027-01-14", **env)
    assert _alerts(january.home) == []      # the same, in the same January
    # The record as the same January a year earlier would have left it.
    text = json.dumps(_saved(january))
    _record(january.home, json.loads(
        text.replace("2026", "2025").replace("2027", "2026")))
    january("2027-01-13", **env)
    assert _said(january.home) == note


def test_when_the_second_sweep_comes_due_it_is_said_again(january):
    down = dict(RIG_FAIL="/stats/")
    for day, notes in (("13", 1), ("19", 0), ("20", 1), ("21", 0)):
        january("2027-01-" + day, **down)
        assert len(_alerts(january.home)) == notes, day


def test_a_record_of_the_first_kind_still_works(january):
    # As 12354d5 wrote it: no season in the note, and no blank morning.
    assert january("2027-01-13")[0].returncode == 0
    _alerts(january.home)
    _record(january.home, {
        "2027-01-13": "2027-01-13",
        "said": "Weeks 17 to 18 are not all in: 0 of 2 results. CBS didn't "
                "give every page. [17, 18]"})
    r, urls = january("2027-01-21", RIG_FAIL="/stats/")
    assert r.returncode == 1 and len(urls) == 4     # sweep 1 stays done
    assert "0 of 2 results" in _said(january.home)[-1]      # one note more
    january("2027-01-22", RIG_FAIL="/stats/")
    assert _alerts(january.home) == []
    r, urls = january("2027-01-23")
    assert r.returncode == 0 and len(urls) == 2 * 8
    assert sorted(_saved(january)) == ["2027-01-13", "2027-01-20"]


@pytest.mark.parametrize("odd", ["one empty week", "one empty page"])
def test_less_than_a_rollover_is_not_called_one(january, odd):
    assert january("2027-01-13")[0].returncode == 0
    _alerts(january.home)
    if odd == "one empty week":             # and week 17 is as it was
        january.serve(18, points="none")
    else:
        for week in (17, 18):
            page = january.home.pages / ("wk%d" % week) / "results-K.txt"
            page.write_text(_results(week, points="none")["K"])
    r, _urls = january("2027-01-20")
    assert r.returncode == 1
    text = _said(january.home)[-1]
    assert "are not all in: " in text and "rolled over" not in text
    assert ("having played in week 18." in text) == (odd == "one empty week")
    if odd == "one empty page":             # nor on the mornings after
        assert january("2027-01-21")[0].returncode == 1


def test_another_weeks_page_as_a_weekly_copy_speaks_for_nothing(january,
                                                                collect):
    # CBS has rolled over: the last weekly copy and the last sweep get the
    # same wrong page.
    assert january("2027-01-13")[0].returncode == 0
    _alerts(january.home)
    january.serve(18, opponents=3)
    _rc, out = collect("--results-week", "18", "--date", "2027-01-19")
    assert "another week's page: " in out
    r, _urls = january("2027-01-20")
    assert r.returncode == 1
    assert _said(january.home)[-1] == (
        "Weeks 17 to 18 are not all in: 1 of 2 results. What CBS shows for "
        "week 18 can't be right." + AGAIN)
    for day in ("2027-01-21", "2027-01-30"):    # said once, and on the last day
        r, _urls = january(day)
        assert r.returncode == 1 and _alerts(january.home) == []
    january("2027-01-31")
    assert _said(january.home)[-1].endswith(
        "What CBS shows for week 18 can't be right. The earlier copies of week 18 stay. "
        "That was the last try by itself; John takes it by hand.")
    assert _units(january, 18) == ["2027-01-13-backfill", "2027-01-19-results"]


def test_stat_corrections_are_taken(january):
    # A tenth of the players get other points: still the same week.
    page = january.home.pages / "wk7" / "results-RB-WR-TE.txt"
    lines = page.read_text().split("\n")
    lines = [x[:x.rindex("\t")] + "\t99" if x.startswith("id=") and i % 10 == 0
             and "\t-\t" not in x else x for i, x in enumerate(lines)]
    page.write_text("\n".join(lines))
    r, _urls = january("2027-01-13")
    assert r.returncode == 0, r.stdout


def test_an_archived_sweep_with_the_wrong_page_does_not_count(january):
    # As filed by hand before the check: week 7 holds week 18's page.
    unit = january.weeks / "wk07" / "2027-01-13-backfill"
    unit.mkdir()
    for group, text in _results(7, opponents=18).items():
        (unit / ("results-%s.txt" % group)).write_text(text)
    r, urls = january("2027-01-14")
    assert r.returncode == 0 and any("/7:p/" in u for u in urls)
    assert "2027-01-14-backfill" in _units(january, 7)


def test_a_page_that_cannot_be_read_is_named_without_its_words(january):
    page = january.home.pages / "wk7" / "results-K.txt"
    page.write_text(page.read_text().replace("Al Aa K", "Secret Row"))
    r, _urls = january("2027-01-13")
    assert ("SWEEP week 7 not in: results-K.txt: it doesn't read as a results "
            "page (ValueError)\n") in r.stdout
    assert "Secret Row" not in r.stdout + r.stderr


def _stopped(rest, title="Season numbers missing"):
    return ("collect-failed", title, "info",
            "The sweep for the season's last numbers stopped before it "
            "finished" + rest)


def test_a_crash_is_said_and_tried_again(january):
    cache = january.home.root / "data" / "cache"
    cache.parent.mkdir(exist_ok=True)
    cache.write_text("not a folder")            # so no record can be kept
    r, _urls = january("2027-01-13")
    assert r.returncode == 1 and _said(january.home) == _stopped(
        ": 18 of 18 results are in." + AGAIN, LAST_NUMBERS)
    assert "ERROR: sweep: stopped by FileExistsError\n" in r.stderr
    cache.unlink()
    r, urls = january("2027-01-14")
    assert (r.returncode, urls) == (0, [])
    assert _said(january.home)[-1] == "Weeks 1 to 18 are in: 18 of 18 results."


def test_a_wrong_date_for_the_check_is_said(january):
    path = january.home.root / "leagues" / "sffl" / "2026.yaml"
    path.write_text(path.read_text().replace("login: 2027-01-31",
                                             "login: soon"))
    r, _urls = january("2027-01-13")
    assert r.returncode == 1 and _said(january.home) == _stopped(
        ". It tries again each morning at 9:00 AM until the jobs rest; after "
        "that John takes it by hand.")
    january("2027-01-13", "--dry-run")
    assert _alerts(january.home) == []


def test_a_page_that_hangs_each_morning_costs_only_its_own_week(january):
    hang = dict(RIG_HANG="/3:p/standard/stats", SFFL_SWEEP_GRACE_S="0")
    r, _urls = january("2027-01-13", SFFL_SWEEP_TIMEOUT_S="6", **hang)
    assert r.returncode == 1 and _said(january.home) == _stopped(
        ": 2 of 18 results are in." + AGAIN)
    assert "ERROR: the sweep ran too long and was killed\n" in r.stderr
    assert _units(january, 2) == ["2027-01-13-backfill"]
    assert january.commits() == 0
    # The next morning makes their copies first, and starts past week 3.
    r, _urls = january("2027-01-14", SFFL_SWEEP_TIMEOUT_S="15", **hang)
    assert _said(january.home) == _stopped(
        ": 17 of 18 results are in." + AGAIN)
    assert january.commits() == 1
    january("2027-01-15", SFFL_SWEEP_TIMEOUT_S="4", **hang)
    assert _alerts(january.home) == []          # the same again
    # The last day. Weeks 17 and 18 are due again since 01-20; it starts at 18.
    r, _urls = january("2027-01-31", SFFL_SWEEP_TIMEOUT_S="6", **hang)
    assert _said(january.home) == _stopped(
        ": 16 of 18 results are in. Still missing: week 3. The earlier copies "
        "of week 17 stay. That was the last try by itself; John takes it by "
        "hand.")


def test_a_slow_sweep_files_what_it_has(january):
    r, urls = january("2027-01-13", RIG_SWEEP_S="0")
    assert r.returncode == 1 and urls == []
    assert "SWEEP stopped: out of time before week 1\n" in r.stdout
    assert "0 of 18 results. It tries again" in _said(january.home)[-1]


@pytest.fixture
def collect(january, monkeypatch, capsys):
    """`sffl collect` in the rig, without the Pi and the repo: (exit, text)."""
    def cbs(urls, out_dir, profile_dir, **kw):
        (name, url), = urls.items()
        week = url.split(":p/")[0].rsplit("/", 1)[1]
        os.makedirs(out_dir, exist_ok=True)
        dest = os.path.join(out_dir, name + ".txt")
        if name.startswith("results-"):
            shutil.copy(str(january.home.pages / ("wk" + week)
                            / (name + ".txt")), dest)
        else:
            open(dest, "w").close()
        return {url: dest}

    monkeypatch.setattr("sffl.capture.capture", cbs)

    def run(*args):
        rc = cli.main(["collect", "--archive", str(january.weeks.parents[1]),
                       "--no-repo", "--no-pi"] + list(args))
        return rc, capsys.readouterr().out

    return run


def test_a_doubtful_weekly_copy_is_said_and_the_game_logs_skip_it(
        january, collect, tmp_path, capsys):
    january.serve(18, points="none")            # CBS has rolled over
    # In season it is a failure. After it nothing is lost: the log says it.
    january.serve(17, points="none")
    rc, out = collect("--results-week", "17", "--date", "2027-01-05")
    assert rc == 1
    assert "COLLECT FAILED check wk17/2027-01-05-results results-K.txt" in out
    rc, out = collect("--results-week", "18", "--date", "2027-01-19")
    assert rc == 0
    assert ("COLLECT SKIPPED check wk18/2027-01-19-results results-K.txt: kept"
            ", but it may not be this week's: nobody on it has played") in out
    assert "no good copy on file" not in out
    assert _units(january, 18) == ["2027-01-19-results"]
    rc = cli.main(["gamelogs", "--archive", str(january.weeks.parents[1]),
                   "--season", "2026", "--out", str(tmp_path / "logs")])
    out = capsys.readouterr().out
    assert rc == 0 and "week 18  2027-01-12-results\n" in out
    assert ("SKIPPED wk18/2027-01-19-results results-K.txt: nobody on it has "
            "played\n") in out


def test_a_good_weekly_copy_is_filed_without_a_word(january, collect):
    rc, out = collect("--results-week", "18", "--date", "2027-01-15")
    assert rc == 0 and "FAILED" not in out
    assert _units(january, 18) == ["2027-01-15-results"]


def test_the_tuesday_job_names_a_week_with_no_good_results(january, collect):
    # 2027-01-12 after 16:45: week 18's results come in, 16's never did.
    for week in (16, 18):
        shutil.rmtree(str(january.weeks / ("wk%d" % week)))
    rc, out = collect("--results-week", "18", "--date", "2027-01-12")
    assert rc == 1
    assert ("COLLECT FAILED check results: no good copy on file for week 16; "
            "John takes it by hand") in out
    assert collect("--results-week", "16", "--date", "2027-01-12")[0] == 0


@pytest.mark.parametrize("day", ["2026-12-29", "2027-01-19"])
def test_the_note_opens_with_a_week_that_has_no_good_copy(
        january, collect, monkeypatch, day):
    # Also after the season: without a good copy nothing is excused.
    shutil.rmtree(str(january.weeks / "wk16"))
    january.serve(16, points="none")
    notes = []
    monkeypatch.setattr("sffl.notify.deliver",
                        lambda kind, title, body, **kw: notes.append(body))
    rc, out = collect("--results-week", "16", "--date", day, "--notify")
    assert rc == 1 and out.count("COLLECT FAILED check wk16/") == 4
    (note,) = notes
    lines = note.splitlines()
    assert lines[1].startswith("- check results: no good copy on file for week "
                               "16; John takes it by hand")
    assert lines[-1] == "Nothing was overwritten."


def test_before_week_1_an_unplayed_week_is_no_failure(january, collect):
    shutil.rmtree(str(january.weeks))
    january.serve(1, points="none")
    rc, out = collect("--results-week", "1", "--date", "2026-09-08")
    assert rc == 0, out


def test_a_backfill_by_hand_refuses_two_weeks_with_the_same_opponents(
        january, collect):
    for week in (17, 18):
        shutil.rmtree(str(january.weeks / ("wk%d" % week)))
    january.serve(17, opponents=18)
    rc, out = collect("--backfill-weeks", "16-18", "--date", "2027-01-16")
    assert rc == 1 and "it has week 17's opponents" in out
    assert [_units(january, w) for w in (16, 17, 18)] == [
        ["2027-01-16-backfill"], [], []]


def test_a_backfill_by_hand_makes_the_same_check(january, collect):
    january.serve(7, opponents=18)
    rc, out = collect("--backfill-weeks", "6-8", "--date", "2027-01-16")
    assert rc == 1
    assert ("COLLECT FAILED check wk07/2027-01-16-backfill results-K.txt: the "
            "week was not filed: another week's page: ") in out
    assert [_units(january, w) for w in (6, 7, 8)] == [
        ["2027-01-16-backfill"], [], ["2027-01-16-backfill"]]


# --- a date typed wrong in the league file (board c2e043e5) ------------------

def _typing(what):
    return ("collect-failed", "The league file has a typing mistake", "info",
            "In the 2026 league file %s can't be read, so for now the jobs "
            "work without it. CBS's weekly pages are still collected. John "
            "corrects it; there is nothing for you to do." % what)


def _mistype(january, old, new):
    path = january.home.root / "leagues" / "sffl" / "2026.yaml"
    text = path.read_text()
    assert text.count(old) == 1
    path.write_text(text.replace(old, new))
    return str(path)


def test_jeff_hears_of_a_mistyped_date_once_from_all_the_jobs(
        january, collect, monkeypatch):
    path = _mistype(january, "week1: 2026-09-09", 'week1: "2026-09-09"')
    r, urls = january("2026-12-30")             # a morning with nothing due
    assert r.returncode == 1 and urls == []
    assert "ERROR: sweep" not in r.stderr and "Traceback" not in r.stderr
    assert "week1 can't be read and counts as missing" in r.stderr
    assert _said(january.home) == _typing("the week-1 date")
    # Not the next morning, not in January, and not from `collect`.
    for day in ("2026-12-31", "2027-01-13"):
        r, _urls = january(day)
        assert r.returncode == 1 and _alerts(january.home) == [], day
        assert "week1 can't be read" in r.stderr
    said = []
    monkeypatch.setattr("sffl.notify.deliver",
                        lambda *a, **_k: said.append(a) or [])
    monkeypatch.setattr(offseason, "STATE", str(
        january.home.root / "data/cache/season-sweeps.json"))
    assert collect("--results-week", "18", "--date", "2027-01-15",
                   "--league", path, "--notify")[0] == 0
    assert said == []
    # Another mistake is news. Once all is right the sweeps run as always.
    _mistype(january, 'week1: "2026-09-09"', "week1: soon")
    january("2027-01-14")
    assert _said(january.home) == _typing("the week-1 date")
    _mistype(january, "week1: soon", "week1: 2026-09-09")
    r, urls = january("2027-01-15")
    assert r.returncode == 0 and len(urls) == 18 * 8
    assert _said(january.home)[-1] == "Weeks 1 to 18 are in: 18 of 18 results."


@pytest.mark.parametrize("job", ["the 09:00 job", "collect"])
def test_the_same_mistake_after_a_clean_run_is_said_again(
        january, collect, monkeypatch, job):
    # Low 5 of 12-30: quoted, put right, and quoted the same way again.
    right, wrong = "week1: 2026-09-09", 'week1: "2026-09-09"'
    record = january.home.root / "data/cache/season-sweeps.json"
    path = str(january.home.root / "leagues" / "sffl" / "2026.yaml")
    monkeypatch.setattr(offseason, "STATE", str(record))
    said = []
    monkeypatch.setattr("sffl.notify.deliver", lambda *a, **k: said.append(
        (a[0], a[1], k["severity"], a[2])) or [])

    def run(*extra):
        if job == "collect":
            collect("--results-week", "18", "--date", "2027-01-15",
                    "--league", path, *(extra or ["--notify"]))
        else:
            january("2026-12-30", *(["--dry-run"] if extra else []))
            for sent in _alerts(january.home):
                said.append(sent)
        notes = len(said)
        del said[:]
        return notes

    assert run() == 0 and not record.exists()   # all is right: not a word
    _mistype(january, right, wrong)
    assert run() == 1 and run() == 0
    _mistype(january, wrong, right)
    held = record.read_text()
    assert run("--no-repo") == 0 and record.read_text() == held     # by hand
    _record(january.home, dict(json.loads(held), said="as it was"))
    assert run() == 0 and _saved(january) == {"said": "as it was"}
    _mistype(january, right, wrong)
    assert run() == 1 and run() == 0


def test_a_record_that_cannot_be_cleared_stops_no_job(january):
    _record(january.home, {"mistyped": "2026 [('week1', 'soon')]"})
    cache = january.home.root / "data" / "cache"
    cache.chmod(0o500)
    try:
        r, _urls = january("2027-01-12")
    finally:
        cache.chmod(0o700)
    assert (r.returncode, _alerts(january.home)) == (0, [])
    assert "WARN: the note was not recorded (PermissionError)" in r.stderr


def test_a_mistyped_trade_deadline_stops_no_sweep(january):
    _mistype(january, "trade_deadline: 2026-12-10",
             'trade_deadline: "2026-12-10"')
    assert january("2027-01-13")[0].returncode == 0
    assert _said(january.home)[-1] == "Weeks 1 to 18 are in: 18 of 18 results."


def test_a_note_about_a_mistyped_date_that_did_not_go_out_is_sent_again(
        january, collect, monkeypatch, tmp_path):
    path = _mistype(january, "last_week: 17", 'last_week: "17"')
    monkeypatch.setattr(offseason, "STATE", str(tmp_path / "c" / "s.json"))
    said, answers = [], [["ntfy: down"], [], []]
    monkeypatch.setattr("sffl.notify.deliver", lambda *a, **k: (
        said.append((a[0], a[1], k["severity"], a[2])) or answers.pop(0)))
    for day, notes in (("15", 1), ("19", 2), ("22", 2)):
        assert collect("--results-week", "18", "--date", "2027-01-" + day,
                       "--league", path, "--notify")[0] == 0
        assert len(said) == notes, day
    assert said[-1] == _typing("the last week")


@pytest.mark.parametrize("typed", [
    "week1: 2026-09-09", 'week1: "2026-09-09"', "week1: 2026-09-09 13:00:00",
    "week1: soon", "week1: 20260909", ""])
def test_the_weekly_check_starts_with_week_one_however_it_is_typed(
        january, collect, typed):
    # The Tuesday before week 1 nobody has played, and that is no failure. A
    # week later it is one, and the page is on file all the same.
    path = _mistype(january, "week1: 2026-09-09", typed or "# no date:")
    january.serve(1, points="none")
    shutil.rmtree(str(january.weeks / "wk01"))
    for day, rc in (("2026-09-08", 0), ("2026-09-15", 1)):
        code, out = collect("--results-week", "1", "--date", day,
                            "--league", path)
        assert code == rc, out
        assert ("no good copy on file for week 1" in out) == bool(rc)
        assert _units(january, 1)[-1] == day + "-results"


def test_from_march_on_nothing_is_swept():
    lg = _league()
    assert len(offseason.due(_day("2027-02-28"), lg, {})) == 2
    assert offseason.due(_day("2027-03-01"), lg, {}) == []
    assert offseason.due(_day("2027-01-12"), lg, {}) == []
