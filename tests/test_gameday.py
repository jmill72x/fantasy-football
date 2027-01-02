"""The CBS login check, the kickoff rule, and ops/run_gameday.sh.

Every page here is invented. `sffl.capture.capture` is a stand-in and
`sffl.notify`'s senders are recorded, so nothing reaches CBS, a browser or
Jeff. The shell script runs for real in a scratch tree with a stub python.
"""

import datetime
import os
import plistlib
import re
import shutil
import stat
import subprocess

import pytest

from sffl import cli, gameday
from sffl.capture import CaptureError, SessionExpired
from sffl.notify import JobAlert

HERE = os.path.dirname(os.path.abspath(__file__))
OPS = os.path.join(HERE, "..", "ops")

# Christmas week 2026: Friday games at 13:00 and 16:30, Saturday at 16:30.
CHRISTMAS = ("Thurs 8:15pm", "Fri 4:30pm", "Fri 1:00pm", "Sat 4:30pm",
             "Sun 1:00pm", "Sun 1:00pm", "Mon 8:15pm")
FRIDAY = datetime.datetime(2026, 12, 25, 9, 0)


def _page(times, week=16):
    rows = ["\tRB\tPlayer %d RB • AAA\t@BBB\n%s EST\nid=%d\t1.0\t2.0"
            % (i, t, i) for i, t in enumerate(times)]
    return "TRADES\nYEAR\n2026\nWEEK\n%d\nOVERVIEW\n%s\n" % (
        week, "\n".join(rows))


def _games(*times):
    return gameday.kickoffs(_page(times))


def _t(text):
    return datetime.datetime.strptime(text, "%H:%M").time()


# --- the page and the rule --------------------------------------------------

def test_kickoffs_are_read_in_playing_order_with_repeats():
    games = _games(*CHRISTMAS)
    assert [(gameday.DAY_NAMES[g.weekday], g.time.strftime("%H:%M"))
            for g in games] == [
        ("Thursday", "20:15"), ("Friday", "13:00"), ("Friday", "16:30"),
        ("Saturday", "16:30"), ("Sunday", "13:00"), ("Sunday", "13:00"),
        ("Monday", "20:15")]
    assert gameday.page_week(_page(CHRISTMAS)) == (2026, 16)


def test_noon_is_noon():
    assert _games("Sat 12:30pm")[0].time == _t("12:30")


def test_the_committed_team_page_has_a_kickoff_per_player_with_a_game():
    # The real layout, from the fixture every roster test uses.
    with open("tests/fixtures/cbs_team_page.txt") as fh:
        text = fh.read()
    assert len(gameday.kickoffs(text)) == len(
        re.findall(r"^\w+ \d+:\d\d[ap]m EDT$", text, re.M)) == 13


@pytest.mark.parametrize("day,times,slots", [
    # Christmas 2026: one for each window, the second since 12-31.
    (4, ("Fri 1:00pm", "Fri 4:30pm"), ["11:45 13:00", "15:15 16:30"]),
    (4, ("Fri 3:00pm",), ["11:45 15:00"]),         # Black Friday
    (4, ("Fri 8:15pm",), []),                      # the 16:45 digest is in time
    (4, ("Fri 8:15pm", "Fri 4:30pm"), ["15:15 16:30"]),
    # Week 17 of 2026.
    (5, ("Sat 4:30pm", "Sat 8:00pm", "Sat 8:00pm"),
     ["15:15 16:30", "18:45 20:00"]),
    (5, ("Sat 1:00pm", "Sat 4:30pm", "Sat 8:15pm"),
     ["11:45 13:00", "15:15 16:30", "18:45 20:15"]),
    (5, ("Sat 4:25pm", "Sat 4:05pm"), ["15:15 16:05"]),    # one window
    (5, ("Sat 8:20pm",), ["18:45 20:20"]),
    (5, ("Sat 1:00pm",), ["11:45 13:00"]),
    (3, ("Thurs 12:30pm", "Thurs 4:30pm", "Thurs 8:15pm"),  # Thanksgiving
     ["11:45 12:30", "15:15 16:30", "18:45 20:15"]),
    (3, ("Thurs 8:15pm",), []),                    # every week's game
    (2, ("Wed 1:00pm",), ["11:45 13:00"]),         # Christmas on a Wednesday
    (6, ("Sun 9:30am",), []),                      # out of scope, see gameday
    (0, ("Mon 5:00pm",), []),
    (5, ("Fri 1:00pm",), []),                      # nothing on this day
    (5, ("Sat 12:00pm",), []),                     # no slot leaves 45 minutes
    (5, ("Sat 12:00pm", "Sat 4:30pm"), ["15:15 16:30"]),
])
def test_which_days_get_extra_digests_and_when(day, times, slots):
    assert [" ".join(t.strftime("%H:%M") for t in extra) for extra
            in gameday.extra_digests(_games(*times), day)] == slots


def test_an_extra_digest_is_due_only_at_a_look_with_a_window():
    games = _games(*CHRISTMAS)

    def due(day):
        at = [datetime.datetime.combine(day, s) for s in gameday.SLOTS]
        return [t.strftime("%H:%M") for t in at if gameday.is_due(games, t)]

    assert due(datetime.date(2026, 12, 25)) == ["11:45", "15:15"]
    assert due(datetime.date(2026, 12, 26)) == ["15:15"]
    assert due(datetime.date(2026, 12, 24)) == []
    friday = datetime.date(2026, 12, 25)
    late = datetime.datetime.combine(friday, _t("12:29"))
    too_late = datetime.datetime.combine(friday, _t("12:30"))
    assert gameday.is_due(games, late) and not gameday.is_due(games, too_late)


def test_a_page_counts_only_once_it_shows_this_week():
    def ok(saved):
        return gameday.is_this_week(saved, FRIDAY)
    assert ok(datetime.datetime(2026, 12, 22, 16, 46))          # Tuesday's run
    assert not ok(datetime.datetime(2026, 12, 22, 9, 0))        # last week's yet
    assert not ok(datetime.datetime(2026, 12, 20, 11, 46))
    assert not ok(datetime.datetime(2026, 12, 25, 9, 1))        # the future


@pytest.mark.parametrize("now,games,expected", [
    ("2026-12-25 09:00", CHRISTMAS, "today at 11:45 AM"),
    ("2026-12-25 11:46", CHRISTMAS, "today at 3:15 PM"),
    ("2026-12-25 15:16", CHRISTMAS, "today at 4:45 PM"),
    ("2026-12-25 09:00", (), "today at 4:45 PM"),
    ("2026-12-26 09:00", CHRISTMAS, "today at 3:15 PM"),
    ("2026-12-27 09:00", CHRISTMAS, "today at 11:45 AM"),
    ("2026-12-28 09:00", CHRISTMAS, "tomorrow at 4:45 PM"),
    # This week's Friday game is over: next Friday's digest is the regular one.
    ("2026-12-29 17:00", CHRISTMAS, "Friday at 4:45 PM"),
])
def test_the_alert_names_the_next_digest(now, games, expected):
    _title, body = gameday.signed_out_alert(
        _games(*games), datetime.datetime.strptime(now, "%Y-%m-%d %H:%M"))
    assert "The next alert is %s." % expected in body


def test_the_alerts_exact_words():
    title, body = gameday.signed_out_alert(_games(*CHRISTMAS), FRIDAY)
    assert title == "CBS is signed out"
    assert body == (
        "CBS has signed us out. Until you sign in again, the fantasy alerts "
        "can't read your team, so they come without lineup advice.\n"
        "\n"
        "The next alert is today at 11:45 AM.\n"
        "\n"
        "To sign in, on the Mac mini's own screen: paste the line below into "
        "Terminal, log in to CBS in the window that opens, then press Return "
        "in Terminal.\n"
        "\n"
        "cd ~/Projects/fantasy-football && "
        "./.venv/bin/python ops/cbs_login.py")


def test_the_words_once_the_season_is_over():
    # No "next alert": Sunday's and the game days' have stopped by then.
    title, body = gameday.signed_out_alert([], FRIDAY, season_over=True)
    assert title == "CBS is signed out"
    assert body == (
        "CBS has signed us out. No lineup depends on it any more, but the "
        "season's last numbers can't come in until you sign in again.\n"
        "\n"
        "To sign in, on the Mac mini's own screen: paste the line below into "
        "Terminal, log in to CBS in the window that opens, then press Return "
        "in Terminal.\n"
        "\n"
        "cd ~/Projects/fantasy-football && "
        "./.venv/bin/python ops/cbs_login.py")


# --- sffl login-check -------------------------------------------------------

@pytest.fixture
def check(tmp_path, monkeypatch, capsys):
    """Run `sffl login-check` against a stand-in CBS; `answer` is the page
    text it serves or the exception it raises."""
    alerts = []

    def job_alert(kind, title, body, severity="warning", actions=None,
                  dry_run=False, feed=None):
        alerts.append((kind, title, body, severity, dry_run))
        return JobAlert(True, True, None)

    monkeypatch.setattr("sffl.notify.job_alert", job_alert)

    def run(answer, *extra):
        def capture(urls, out_dir, profile_dir, **kw):
            (name, url), = urls.items()
            assert (name, url) == ("roster", cli.DEFAULT_TEAM_URL)
            if isinstance(answer, Exception):
                raise answer
            os.makedirs(out_dir, exist_ok=True)
            path = os.path.join(out_dir, name + ".txt")
            with open(path, "w") as fh:
                fh.write(answer)
            return {url: path}

        monkeypatch.setattr("sffl.capture.capture", capture)
        rc = cli.main(["login-check", "--captures", str(tmp_path / "captures")]
                      + list(extra))
        out = capsys.readouterr()
        return rc, out.out, out.err

    run.alerts = alerts
    run.captures = tmp_path / "captures"
    return run


def test_signed_in_is_silent_and_keeps_its_page_apart(check):
    rc, out, err = check(_page(CHRISTMAS))
    assert (rc, err, check.alerts) == (0, "", [])
    assert out == "CBS is signed in (the team page shows week 16).\n"
    # The alert's own page, which `sffl collect` files by age, is untouched.
    assert not (check.captures / "roster.txt").exists()
    assert (check.captures / "login-check" / "roster.txt").exists()


def test_signed_out_sends_one_alert_and_has_its_own_exit_code(check):
    rc, out, err = check(SessionExpired(
        "https://www.cbssports.com/login?token=SECRET returned the sign-in"))
    assert rc == 3
    (kind, title, body, severity, dry_run), = check.alerts
    assert (kind, title, severity, dry_run) == (
        "cbs-signed-out", "CBS is signed out", "warning", False)
    assert "ops/cbs_login.py" in body
    assert err == "ERROR: login check: CBS has signed us out\n"
    assert "SECRET" not in out + err + body


@pytest.mark.parametrize("answer", [
    CaptureError("timed out navigating to https://x.test/teams?s=SECRET"),
    RuntimeError("net::ERR_INTERNET_DISCONNECTED at https://x.test/?s=SECRET"),
    "We'll be right back. " * 100,             # a page, but not the team page
])
def test_no_usable_answer_is_not_called_a_sign_out(check, answer):
    rc, out, err = check(answer)
    assert rc == 4
    assert check.alerts == []
    assert err.startswith("ERROR: login check: no usable answer from CBS (")
    assert "signed" not in out + err and "SECRET" not in out + err


def test_a_dry_run_passes_the_dry_run_on(check, monkeypatch):
    check(SessionExpired("x"), "--dry-run")
    assert [a[-1] for a in check.alerts] == [True]


def test_a_failed_send_is_said_and_keeps_the_exit_code(check, monkeypatch):
    monkeypatch.setattr("sffl.notify.deliver", lambda *a, **k: ["ntfy: down"])
    rc, _out, err = check(SessionExpired("x"))
    assert rc == 3
    assert err.endswith("CBS has signed us out; delivery: ntfy: down\n")


# --- sffl kickoffs ----------------------------------------------------------

def _save(path, text, when):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    stamp = when.timestamp()
    os.utime(str(path), (stamp, stamp))


def _kickoffs(tmp_path, capsys, now, *extra):
    rc = cli.main(["kickoffs", "--captures", str(tmp_path), "--now", now]
                  + list(extra))
    return rc, capsys.readouterr()


def test_kickoffs_on_christmas(tmp_path, capsys):
    # Signed out since Tuesday's digest: its saved page still answers.
    _save(tmp_path / "roster.txt", _page(CHRISTMAS),
          datetime.datetime(2026, 12, 22, 16, 46))
    rc, out = _kickoffs(tmp_path, capsys, "2026-12-25T11:45", "--due")
    assert rc == 10
    assert out.out == (
        "Week 16 kickoffs for your players (team page saved Tue 12-22 16:46):\n"
        "  Thu 20:15  1 player\n"
        "  Fri 13:00  1 player\n"
        "  Fri 16:30  1 player\n"
        "  Sat 16:30  1 player\n"
        "  Sun 13:00  2 players\n"
        "  Mon 20:15  1 player\n"
        "Extra digest today at 11:45, for the 13:00 kickoff.\n"
        "Extra digest today at 15:15, for the 16:30 kickoff.\n")
    rc, _out = _kickoffs(tmp_path, capsys, "2026-12-25T15:15", "--due")
    assert rc == 10
    rc, _out = _kickoffs(tmp_path, capsys, "2026-12-25T18:45", "--due")
    assert rc == 0
    rc, _out = _kickoffs(tmp_path, capsys, "2026-12-25T11:45")
    assert rc == 0                          # asking is not starting


def test_the_newest_page_wins(tmp_path, capsys):
    _save(tmp_path / "roster.txt", _page(("Sun 1:00pm",)),
          datetime.datetime(2026, 12, 22, 16, 46))
    _save(tmp_path / "login-check" / "roster.txt", _page(CHRISTMAS),
          datetime.datetime(2026, 12, 25, 9, 1))
    rc, out = _kickoffs(tmp_path, capsys, "2026-12-25T11:45", "--due")
    assert rc == 10


def test_last_weeks_page_is_never_read_as_this_weeks(tmp_path, capsys):
    _save(tmp_path / "roster.txt", _page(CHRISTMAS, week=15),
          datetime.datetime(2026, 12, 20, 11, 46))
    rc, out = _kickoffs(tmp_path, capsys, "2026-12-25T11:45", "--due")
    assert rc == 4
    assert out.out == ""
    assert "no team page of this week is saved" in out.err


# --- ops/run_gameday.sh, run for real ---------------------------------------

STUB = r"""#!/bin/bash
if [ "$1" != "-I" ] || [ "$xcrun_nocache" != "1" ]; then exit 99; fi
if [ "$2" = "-c" ]; then echo "16 16"; exit 0; fi
echo "$*" >> "$STUB_LOG"
if [ "$4" = "login-check" ]; then exit "${LOGIN_RC:-0}"; fi
if [ "$4" = "sweep" ]; then exit "${SWEEP_RC:-0}"; fi
if [ "$4" = "kickoffs" ]; then exit "${DUE_RC:-0}"; fi
if [ "$4" = "injuries-fetch" ]; then exit 1; fi
if [ "$4" = "alert" ]; then exit "${ALERT_RC:-0}"; fi
exit 0
"""


@pytest.fixture
def script(tmp_path):
    root = tmp_path / "repo"
    (root / "ops").mkdir(parents=True)
    (root / ".venv" / "bin").mkdir(parents=True)
    for name in ("run_gameday.sh", "run_alert.sh"):
        shutil.copy(os.path.join(OPS, name), str(root / "ops" / name))
    py = root / ".venv" / "bin" / "python"
    py.write_text(STUB)
    py.chmod(py.stat().st_mode | stat.S_IXUSR)
    # `date` answers a Friday for the one question the script asks of it.
    fake = tmp_path / "bin" / "date"
    fake.parent.mkdir()
    fake.write_text('#!/bin/bash\nif [ "$1" = "+%A" ]; then '
                    'echo "${FAKE_DAY:-Friday}"; else exec /bin/date "$@"; fi\n')
    fake.chmod(0o755)
    log = tmp_path / "stub.log"

    def run(*args, **env):
        e = {k: v for k, v in os.environ.items()
             if not k.startswith("SFFL_") and k not in ("DRY_RUN",
                                                        "xcrun_nocache")}
        e.update(STUB_LOG=str(log), PATH="%s:/usr/bin:/bin" % fake.parent,
                 CLAUDE_BIN="/nonexistent/claude-must-not-run", **env)
        if log.exists():
            log.unlink()
        r = subprocess.run(["/bin/bash", str(root / "ops" / "run_gameday.sh")]
                           + list(args), env=e, capture_output=True, text=True,
                           timeout=60)
        calls = [line.split() for line in log.read_text().splitlines()]
        return r, dict((c[3], c[4:]) for c in calls)

    return run


@pytest.mark.parametrize("rc", [0, 3, 4])
def test_the_login_job_runs_the_check_and_keeps_its_exit_code(script, rc):
    r, calls = script("login", LOGIN_RC=str(rc))
    assert r.returncode == rc, r.stderr
    assert calls == {"rest": ["--job", "login"], "login-check": [],
                     "sweep": ["--check-rc", str(rc)]}
    assert "=== run_gameday login finished, exit %d " % rc in r.stderr
    _r, calls = script("login", "--dry-run")
    assert calls == {"rest": ["--job", "login", "--dry-run"],
                     "login-check": ["--dry-run"],
                     "sweep": ["--check-rc", "0", "--dry-run"]}


@pytest.mark.parametrize("rc,sweep_rc,code", [(0, 1, 1), (3, 1, 3), (4, 0, 4)])
def test_a_failed_sweep_shows_unless_the_check_failed_first(script, rc,
                                                            sweep_rc, code):
    r, _calls = script("login", LOGIN_RC=str(rc), SWEEP_RC=str(sweep_rc))
    assert r.returncode == code


@pytest.mark.parametrize("rc", [0, 4])
def test_no_digest_starts_unless_one_is_due(script, rc):
    r, calls = script("digest", DUE_RC=str(rc))
    assert r.returncode == rc, r.stderr
    assert calls == {"rest": ["--job", "gameday"], "kickoffs": ["--due"]}


def test_a_due_digest_is_the_sunday_one_under_todays_name(script):
    r, calls = script("digest", DUE_RC="10")
    assert r.returncode == 0, r.stderr
    alert = calls["alert"]
    assert alert[alert.index("--kind") + 1] == "sunday"
    assert alert[alert.index("--game-day") + 1] == "Friday"
    # Friday's 16:45 digest needs ESPN's one call per 12 hours.
    assert "--no-espn" in calls["injuries-fetch"]
    assert calls["collect"][:2] == ["--kind", "sunday"]


def test_a_saturday_digest_keeps_espn_and_a_dry_run_stays_dry(script):
    r, calls = script("digest", "--dry-run", DUE_RC="10", FAKE_DAY="Saturday")
    assert r.returncode == 0, r.stderr
    assert "--no-espn" not in calls["injuries-fetch"]
    assert "--dry-run" in calls["alert"] and "collect" not in calls


def test_a_failed_game_day_digest_names_the_jobs_own_log(script):
    r, _calls = script("digest", DUE_RC="10", ALERT_RC="1")
    assert r.returncode == 1
    assert "logs/gameday.log" in r.stderr
    assert "alert-sunday" not in r.stderr


def test_an_unknown_mode_starts_nothing(tmp_path):
    root = tmp_path / "ops"
    root.mkdir()
    shutil.copy(os.path.join(OPS, "run_gameday.sh"), str(root))
    r = subprocess.run(["/bin/bash", str(root / "run_gameday.sh"), "both"],
                       capture_output=True, text=True, timeout=30)
    assert r.returncode == 2
    assert "unknown mode 'both'" in r.stderr


# --- the two LaunchAgents ---------------------------------------------------

REPO = "/Users/jeff/Projects/fantasy-football"


def _digest_fires():
    # launchd counts Sunday as 0, Python counts Monday as 0.
    return [{"Weekday": day + 1, "Hour": t.hour, "Minute": t.minute}
            for day in (gameday.WED, gameday.THU, gameday.FRI, gameday.SAT)
            for t in gameday.SLOTS]


@pytest.mark.parametrize("name,mode,when", [
    ("cbs-login", "login", {"Hour": 9, "Minute": 0}),
    ("gameday", "digest", _digest_fires()),
])
def test_each_launchagent_is_exactly_this(name, mode, when):
    # The whole file, so an added key (KeepAlive, a DRY_RUN) fails too. The
    # digest's times come from SLOTS: a slot the job doesn't fire at is a
    # digest that never goes out.
    with open(os.path.join(OPS, "com.sffl.%s.plist" % name), "rb") as fh:
        assert plistlib.load(fh) == {
            "Label": "com.sffl.%s" % name,
            "EnvironmentVariables": {"xcrun_nocache": "1"},
            "ProgramArguments": [REPO + "/ops/run_gameday.sh", mode],
            "StartCalendarInterval": when,
            "WorkingDirectory": REPO,
            "StandardOutPath": "%s/logs/%s.log" % (REPO, name),
            "StandardErrorPath": "%s/logs/%s.err" % (REPO, name),
            "RunAtLoad": False,
        }


@pytest.mark.parametrize("day,at", sorted(gameday.DIGESTS.items()))
def test_the_regular_digest_times_match_their_launchagents(day, at):
    kind = gameday.DAY_NAMES[day].lower()
    with open(os.path.join(OPS, "com.sffl.alert.%s.plist" % kind), "rb") as fh:
        when = plistlib.load(fh)["StartCalendarInterval"]
    assert when == {"Weekday": (day + 1) % 7, "Hour": at.hour,
                    "Minute": at.minute}


def test_the_script_is_executable():
    # launchd runs it by path, like run_alert.sh.
    assert os.access(os.path.join(OPS, "run_gameday.sh"), os.X_OK)
