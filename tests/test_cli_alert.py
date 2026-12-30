"""`sffl alert` end to end, with the browser and the phone stubbed out.

WHY THIS FILE EXISTS. `_cmd_alert` is the one place every cross-module
contract in this pipeline meets - capture, roster parse, projections parse,
scoring, the injury feed, composition, delivery, exit code - and it had NO
tests at all: the whole suite passed with the function deleted. All three
Criticals from the final review lived in or were reachable through it.

WHAT IS STUBBED, AND ONLY WHAT IS STUBBED. `sffl.capture.capture` (it
launches a real browser and logs into CBS) and `sffl.notify`'s four
delivery functions (one runs the Jarvis command that reaches JarvisOS, one
reads the login Keychain, one POSTs to ntfy.sh, one runs the Jarvis poster
that posts to Discord). `notify.deliver`, which decides between them, runs
for real. NOTHING ELSE.
Every parser, the scorer, the optimizer and the composer run for real,
against the committed fixtures copied into tmp_path - so these are genuine
integration tests of everything between the two boundaries, and no test here
can reach the network, open a browser, call StatsDeck, send a push, or post
to Discord.

The fixtures are COPIED rather than read in place because `_cmd_alert` reads
file mtimes to compute the roster and injuries ages; a checked-out file's
mtime is an artifact of when git wrote it and would make those assertions
depend on the state of the working tree.

TASK 3 UPDATE. `_cmd_alert` used to capture exactly two pages (roster,
RB-WR-TE projections) in ONE `capture()` call keyed `{"roster":...,
"projections":...}`. It now captures the roster and all FOUR position-group
pages (RB-WR-TE, TQB, K, DST), each in its OWN `capture()` call - one
single-entry dict per call, never a combined one - so that a failure on any
one page cannot prevent the others from being attempted (see the
docstring in `_cmd_alert` and Task 3's report for why). `fake_capture` below
asserts exactly that shape (`len(urls) == 1`) so a regression back to one
combined call - which would silently defeat the per-page failure isolation
this file exists to pin - fails loudly here rather than only in production.
`alert_env.fail_group(group, exc)` lets a test fail exactly one page while
the rest still succeed; `alert_env.fail_capture(exc)` still fails EVERY
call, for the pre-existing "nothing could be verified at all" scenarios.

TASK 4 UPDATE. Four tasks after the "TQB/K/DST render UNFILLED" defect was
opened, this adds the regression guard the plan calls for: an end-to-end
test proving all EIGHT lineup slots fill from one alert run (not just a
count of eight - a count still passes if two flex slots double up while a
named position sits empty, so TQB/K/DST are each asserted BY NAME), plus a
scoring sanity check comparing our computed score against CBS's own FPTS
column on the same captured row for TQB and DST (both newly reachable and
banded, so a mis-mapped column would produce a plausible-but-wrong number,
not a crash). K is deliberately EXCLUDED from that sanity check and instead
has its divergence from CBS's FPTS pinned as expected: CBS pays a flat 1
point per made FG (verified 98/98 rows: FPTS == TOTAL_FG + XP_made) while
this league pays 2/3/4/5/8 by distance - see sources/cbs-weekly.yaml's K
group comment. Tolerances are not guesses: a prior review measured our
score minus CBS's FPTS across ALL 32 rows of a real 2026-08-30 capture at
-0.05 to +0.98 for TQB and 0.00 to +0.80 for DST; this file's fixtures are
a same-capture subset (see test_cbs_weekly_groups.py's module docstring),
so the same bounds must hold here.
"""

import http.client
import io
import json
import os
import shutil

import pytest

from sffl import capture as capture_module
from sffl import cli, gameday
from sffl.capture import CaptureError
from sffl.capture import SessionExpired
from sffl.notify import JobAlert

ROSTER_FIXTURE = "tests/fixtures/cbs_team_page.txt"
PROJECTIONS_FIXTURE = "tests/fixtures/cbs_weekly_tab_rbwrte.txt"
TQB_FIXTURE = "tests/fixtures/cbs_weekly_tqb.txt"
K_FIXTURE = "tests/fixtures/cbs_weekly_k.txt"
DST_FIXTURE = "tests/fixtures/cbs_weekly_dst.txt"
INJURIES_FIXTURE = "tests/fixtures/statsdeck_injuries.json"


class _Sent(object):
    actions = []

    """Records what `notify.send` was asked to deliver, so a test can prove
    a push was or was not attempted without one ever leaving the machine."""

    def __init__(self):
        self.calls = []

    def __call__(self, topic, title, body, dry_run=False, actions=None):
        # `actions` records the ntfy tap-buttons (added 2026-09-16 for
        # tap-to-claim). Captured rather than ignored so tests can assert
        # the deep links point where they claim to.
        self.calls.append((topic, title, body, dry_run))
        self.actions = list(actions or [])
        return False


class _DiscordSent(object):
    """Records what `notify.send_discord` was asked to post, so a test can
    prove a Discord post was or was not attempted without the Jarvis poster
    ever running."""

    def __init__(self):
        self.calls = []

    def __call__(self, title, body, dry_run=False, actions=None):
        self.calls.append((title, body, dry_run, list(actions or [])))
        return False


class _JobSent(object):
    """Records what `notify.job_alert` was asked to send. Answers `answer`:
    by default a passed dry run, which is what every run here is."""

    def __init__(self):
        self.calls = []
        self.answer = JobAlert(False, True, None)

    def __call__(self, kind, title, body, severity="warning", actions=None,
                 dry_run=False):
        self.calls.append({"kind": kind, "title": title, "body": body,
                           "severity": severity, "dry_run": dry_run,
                           "actions": list(actions or [])})
        return self.answer


@pytest.fixture
def alert_env(tmp_path, monkeypatch):
    """A stubbed run: real fixtures on disk, no browser, no push.

    Returns an object whose `.run(*extra_args)` invokes `sffl alert` exactly
    as launchd would and hands back (exit_code, printed_body).
    """
    roster = tmp_path / "roster.txt"
    rbwrte = tmp_path / "rbwrte.txt"
    tqb = tmp_path / "tqb.txt"
    k = tmp_path / "k.txt"
    dst = tmp_path / "dst.txt"
    shutil.copy(ROSTER_FIXTURE, str(roster))
    shutil.copy(PROJECTIONS_FIXTURE, str(rbwrte))
    shutil.copy(TQB_FIXTURE, str(tqb))
    shutil.copy(K_FIXTURE, str(k))
    # Rest-of-season pages, for the Friday trade block. Keyed "<group>-ROS"
    # exactly as `_cmd_alert` captures them; without these the block dies at
    # the capture and never reaches the code that first broke in production.
    ros_paths = {}
    for group, fixture in (("RB-WR-TE-ROS", "tests/fixtures/cbs_ros_rbwrte.txt"),
                           ("TQB-ROS", "tests/fixtures/cbs_ros_tqb.txt"),
                           ("K-ROS", "tests/fixtures/cbs_ros_k.txt"),
                           ("DST-ROS", "tests/fixtures/cbs_ros_dst.txt")):
        dest = tmp_path / (group + ".txt")
        shutil.copy(fixture, str(dest))
        ros_paths[group] = str(dest)
    shutil.copy(DST_FIXTURE, str(dst))

    sent = _Sent()
    monkeypatch.setattr("sffl.notify.send", sent)
    monkeypatch.setattr("sffl.notify.topic_from_keychain",
                        lambda *a, **k: "stub-topic")
    discord = _DiscordSent()
    monkeypatch.setattr("sffl.notify.send_discord", discord)
    job = _JobSent()
    monkeypatch.setattr("sffl.notify.job_alert", job)

    # "roster" and each of the four `sffl.cli.ALERT_GROUPS` names are the
    # only keys `_cmd_alert` ever calls `capture()` with - one at a time.
    state = {
        "capture_error": None,     # raised for EVERY capture() call
        "group_errors": {},        # name -> exception, for ONE page only
        "paths": dict({"roster": str(roster), "RB-WR-TE": str(rbwrte),
                       "TQB": str(tqb), "K": str(k), "DST": str(dst)},
                      **ros_paths),
    }

    def fake_capture(urls, out_dir, profile_dir, **kwargs):
        assert len(urls) == 1, (
            "_cmd_alert must capture exactly one page per capture() call "
            "(got %r) so a failure on one page cannot abort the others - "
            "see this file's module docstring" % (urls,))
        (name, url), = urls.items()
        if state["capture_error"] is not None:
            raise state["capture_error"]
        if name in state["group_errors"]:
            raise state["group_errors"][name]
        return {url: state["paths"][name]}

    monkeypatch.setattr("sffl.capture.capture", fake_capture)

    class _Env(object):
        tmp = tmp_path
        sent_calls = sent.calls
        discord_calls = discord.calls
        job_calls = job.calls

        def job_answers(self, told, discord_done, problem=None):
            """What the JarvisOS command answers, instead of a passed dry
            run: a live run's outcome, with nothing live about it."""
            job.answer = JobAlert(told, discord_done, problem)

        def fail_capture(self, exc):
            """Every capture() call fails - nothing at all is verified."""
            state["capture_error"] = exc

        def fail_group(self, name, exc):
            """Only the ONE named page ("roster", "RB-WR-TE", "TQB", "K",
            or "DST") fails; every other page still succeeds."""
            state["group_errors"][name] = exc

        def set_projections(self, path, group="RB-WR-TE"):
            state["paths"][group] = str(path)

        def set_roster(self, path):
            state["paths"]["roster"] = str(path)

        def run(self, capsys, *extra):
            argv = ["alert", "--kind", "friday", "--week", "1",
                    "--out-dir", str(tmp_path / "out"),
                    "--profile-dir", str(tmp_path / "profile"),
                    "--dry-run"] + list(extra)
            code = cli.main(argv)
            return code, capsys.readouterr().out

    return _Env()


def _injuries_file(tmp_path, name="injuries-friday.json"):
    path = tmp_path / name
    shutil.copy(INJURIES_FIXTURE, str(path))
    return path


# --- capture failure -------------------------------------------------------

def test_a_capture_failure_reports_it_exits_non_zero_and_shows_no_lineup(
        alert_env, capsys):
    # An expired CBS session returns a well-formed login page that parses to
    # an EMPTY roster - a valid-looking input meaning "Jeff owns nobody". A
    # lineup built from that is confidently, entirely wrong.
    alert_env.fail_capture(SessionExpired("CBS served its login page"))
    code, out = alert_env.run(capsys)
    assert code == 1
    assert "CAPTURE FAILED" in out
    assert "CBS served its login page" in out
    assert "BEST LINEUP" not in out
    assert "START / SIT" not in out


def test_a_capture_failure_still_produces_a_body_to_deliver(alert_env, capsys):
    # An absent push must mean a DEAD JOB, never a failed capture - the
    # digest always has a body, and delivery is still attempted.
    alert_env.fail_capture(SessionExpired("session expired"))
    alert_env.run(capsys)
    assert len(alert_env.sent_calls) == 1
    assert "CAPTURE FAILED" in alert_env.sent_calls[0][2]


def test_an_unreadable_roster_row_refuses_the_lineup_and_says_why(
        alert_env, capsys):
    # F4 for the team page (2026-11-24): a row the parser cannot read used to
    # be skipped, so that player silently left the lineup. Now the roster is
    # refused, and the digest says the page could not be read - not that the
    # login failed. Built by giving the fixture's first WR row a position
    # list the parser does not take ("WR/TE").
    with open(ROSTER_FIXTURE) as fh:
        text = fh.read()
    assert " WR • " in text
    roster = alert_env.tmp / "roster_unreadable.txt"
    roster.write_text(text.replace(" WR • ", " WR/TE • ", 1))
    alert_env.set_roster(roster)

    code, out = alert_env.run(capsys)
    assert code == 1
    assert "!! ROSTER PAGE UNREADABLE" in out
    assert "could not be read reliably" in out
    assert " WR/TE • " in out
    assert "cbs_login" not in out
    assert "BEST LINEUP" not in out
    assert "START / SIT" not in out
    assert "ROSTER PAGE UNREADABLE" in alert_env.sent_calls[0][2]


def _roster_without_bowers_starting(alert_env, footer, name):
    """The fixture with its TE starter moved to the bench and CBS's EMPTY
    TE row where he was: the 11-24 shape (board da76847f)."""
    with open(ROSTER_FIXTURE) as fh:
        lines = fh.read().split("\n")
    at = next(i for i, ln in enumerate(lines)
              if ln.startswith("\tTE\tBrock Bowers TE "))
    bowers = lines[at:at + 3]
    assert bowers[2].startswith("id=")
    lines[at:at + 3] = ["\tTE\tEMPTY" + "\t" * 12]
    reserves = lines.index("RESERVES")
    lines[reserves + 1:reserves + 1] = bowers
    lines = [footer if ln.startswith("ACTIVE:") else ln for ln in lines]
    roster = alert_env.tmp / name
    roster.write_text("\n".join(lines))
    alert_env.set_roster(roster)


def test_an_empty_row_beside_a_full_lineup_is_not_flagged(alert_env, capsys):
    # The 11-24 page: four WRs started, no TE, and CBS showed an EMPTY TE
    # row while its footer said ACTIVE: 8, the most it allows. The row marks
    # a position nobody starts at; it is not an open slot (board da76847f).
    # Here the fixture's three WRs plus Sutton would be four only if he
    # started, so a WR is promoted in Bowers' place to keep eight.
    with open(ROSTER_FIXTURE) as fh:
        lines = fh.read().split("\n")
    at = next(i for i, ln in enumerate(lines)
              if ln.startswith("\tTE\tBrock Bowers TE "))
    sutton = next(i for i, ln in enumerate(lines)
                  if ln.startswith("\tWR\tCourtland Sutton WR "))
    bowers, sutton_rows = lines[at:at + 3], lines[sutton:sutton + 3]
    assert bowers[2].startswith("id=") and sutton_rows[2].startswith("id=")
    lines[sutton:sutton + 3] = bowers
    lines[at:at + 3] = sutton_rows + ["\tTE\tEMPTY" + "\t" * 12]
    roster = alert_env.tmp / "roster_empty_te.txt"
    roster.write_text("\n".join(lines))
    alert_env.set_roster(roster)

    code, out = alert_env.run(capsys)
    assert code == 0
    assert "STARTING SLOT" not in out
    assert "EMPTY" not in out
    assert "BEST LINEUP" in out


def test_a_short_lineup_heads_the_digest(alert_env, capsys):
    # Board c44b2d8b: seven starters where the league starts eight. CBS
    # allows it (5 to 8 active), so only the digest can say the eighth slot
    # scores zero.
    _roster_without_bowers_starting(alert_env, "ACTIVE: 7 RESERVE: 6",
                                    "roster_short.txt")
    code, out = alert_env.run(capsys)
    assert code == 0
    assert ("!! 1 STARTING SLOT OPEN ON CBS: only 7 of 8 starters are set"
            in out)
    assert "Fill it" in out
    # Ahead of the lineup, and the lineup is still there.
    assert out.index("STARTING SLOT OPEN") < out.index("BEST LINEUP")
    assert "STARTING SLOT OPEN ON CBS" in alert_env.sent_calls[0][2]


def test_a_full_lineup_says_nothing_about_open_slots(alert_env, capsys):
    _code, out = alert_env.run(capsys)
    assert "EMPTY" not in out
    assert "STARTING SLOT" not in out


def test_a_failed_capture_still_names_the_login_fix(alert_env, capsys):
    alert_env.fail_capture(SessionExpired("CBS served its login page"))
    _code, out = alert_env.run(capsys)
    assert "ROSTER PAGE UNREADABLE" not in out
    assert "Fix: ./.venv/bin/python ops/cbs_login.py" in out


_REAL_CAPTURE = capture_module.capture


def test_a_dropped_network_still_sends_the_digest(alert_env, capsys,
                                                  monkeypatch):
    """Until 2026-12-23 Playwright's own error ended the run in a traceback:
    no digest and no alert. The real `capture` runs here; only the browser
    is a stand-in."""
    from playwright.sync_api import Error

    def no_network():
        raise Error("Page.goto: net::ERR_INTERNET_DISCONNECTED at "
                    "https://x.test/teams?s=SECRET\nCall log:\n  - x")

    monkeypatch.setattr("playwright.sync_api.sync_playwright", no_network)
    monkeypatch.setattr("sffl.capture.capture", _REAL_CAPTURE)
    (alert_env.tmp / "profile").mkdir()
    code, out, lines = _error_lines(alert_env, capsys, monkeypatch,
                                    "--kind", "sunday", "--game-day", "Friday")
    assert code == 1
    (call,) = alert_env.job_calls
    assert (call["kind"], call["title"], call["severity"]) == (
        "digest-failed", "SFFL Friday game day", "critical")
    assert call["body"] == (
        "Friday inactives\n"
        "What changed since the last report. Kickoff is close.\n\n"
        "!! CAPTURE FAILED: the browser could not read CBS. The network may "
        "be down, or another Chrome may be using the stored CBS login. "
        "(Page.goto: net::ERR_INTERNET_DISCONNECTED at https://x.test/teams)"
        "\n\n"
        "No roster could be read, so no lineup is shown below - an unverified "
        "capture parses to an EMPTY roster, and a lineup built from that "
        "would be confidently wrong.\n"
        "Check your lineup on CBS directly. CBS did not say you are signed "
        "out, so logging in again is unlikely to help.")
    assert len(lines) == 1 and "the browser could not read CBS" in lines[0]


# One plain line on stderr says why a run exits 1. On Sunday 2026-12-20 the
# job's .err showed "finished, exit 1" and nothing else: the reason was only in
# the digest text in the .log.

def _error_lines(alert_env, capsys, monkeypatch, *extra):
    err = io.StringIO()
    monkeypatch.setattr("sys.stderr", err)
    code, out = alert_env.run(capsys, *extra)
    return code, out, [l for l in err.getvalue().splitlines()
                       if l.startswith("ERROR: ")]


def test_a_signed_out_cbs_session_is_one_plain_line_on_stderr(
        alert_env, capsys, monkeypatch):
    alert_env.fail_capture(SessionExpired(
        "https://www.cbssports.com/login?xurl=x returned the CBS sign-in page"))
    code, _out, lines = _error_lines(alert_env, capsys, monkeypatch)
    assert code == 1
    assert lines == [
        "ERROR: friday alert: CBS signed us out, so the digest had no roster, "
        "lineup or start/sit advice. Fix: Jeff logs in again with "
        "./.venv/bin/python ops/cbs_login.py"]


def test_other_problems_share_the_one_stderr_line(
        alert_env, capsys, monkeypatch):
    alert_env.fail_group("K", CaptureError("K page\nreturned nothing"))
    code, out, lines = _error_lines(
        alert_env, capsys, monkeypatch,
        "--injuries", str(alert_env.tmp / "never-written.json"))
    assert code == 1
    assert "BEST LINEUP" in out
    assert lines == [
        "ERROR: friday alert: projections page not read: K; the injury file "
        "is missing, unreadable or old"]


def test_a_failed_capture_that_is_not_a_login_does_not_blame_the_login(
        alert_env, capsys, monkeypatch):
    alert_env.fail_capture(CaptureError(
        "https://x.test/teams returned\nan empty page"))
    code, _out, (line,) = _error_lines(alert_env, capsys, monkeypatch)
    assert code == 1
    assert line == ("ERROR: friday alert: the CBS pages could not be used: "
                    "https://x.test/teams returned an empty page")


def test_a_clean_run_puts_no_error_on_stderr(alert_env, capsys, monkeypatch):
    code, _out, lines = _error_lines(alert_env, capsys, monkeypatch)
    assert (code, lines) == (0, [])


def test_an_err_file_that_cannot_be_written_never_costs_the_alert(
        alert_env, monkeypatch):
    # Ultron, 12-23: the line used to be printed before the sends, so a full
    # disk on a run that already had a problem would have stopped the digest.
    class _FullDisk(io.StringIO):
        def write(self, text):
            if text.startswith("ERROR: "):
                raise OSError(28, "No space left on device")
            return len(text)

    alert_env.fail_capture(CaptureError("x"))
    monkeypatch.setattr("sys.stderr", _FullDisk())
    with pytest.raises(OSError):
        cli.main(["alert", "--kind", "friday", "--week", "1", "--dry-run",
                  "--out-dir", str(alert_env.tmp / "out")])
    assert len(alert_env.job_calls) == 1


def test_a_failed_delivery_is_named_on_stderr(alert_env, capsys, monkeypatch):
    alert_env.job_answers(False, True, "its Discord post failed")
    code, _out, lines = _error_lines(alert_env, capsys, monkeypatch)
    assert code == 1
    assert lines == ["ERROR: friday alert: delivery: its Discord post failed"]


@pytest.mark.parametrize("pages,rest", [
    (("K",), "projections page not read: K"),
    (("RB-WR-TE", "TQB", "K", "DST"), "no projections page could be used"),
])
def test_a_sign_out_after_the_roster_page_is_named(
        alert_env, capsys, monkeypatch, pages, rest):
    for group in pages:
        alert_env.fail_group(group, SessionExpired("the sign-in page"))
    code, out, (line,) = _error_lines(alert_env, capsys, monkeypatch)
    assert code == 1
    assert line == (
        "ERROR: friday alert: CBS signed us out after the roster page, so "
        "advice is missing. Fix: Jeff logs in again with "
        "./.venv/bin/python ops/cbs_login.py; " + rest)
    # The digest never says the login is fine when it is the fix.
    assert "NOT a login problem" not in out


def test_a_game_day_digest_is_titled_by_its_day(alert_env, capsys):
    code, out = alert_env.run(capsys, "--kind", "sunday",
                              "--game-day", "Friday")
    assert code == 0
    (call,) = alert_env.job_calls
    assert (call["kind"], call["title"], call["severity"]) == (
        "sunday", "SFFL Friday game day", "critical")
    assert call["body"].startswith("Friday inactives\n")


@pytest.mark.parametrize("extra,sources,said", [
    (("--game-day", "Friday"), {}, True),
    (("--game-day", "Friday"), {"espn": {"ok": True}}, False),   # it was read
    (("--game-day", "Saturday"), {}, False),       # no later digest that day
    ((), {}, False),                               # an ordinary digest
])
def test_an_extra_digest_says_which_one_has_espn(
        alert_env, capsys, monkeypatch, extra, sources, said):
    import datetime
    # From the schedule, not a fixed time.
    monkeypatch.setitem(gameday.DIGESTS, gameday.FRI, datetime.time(17, 5))
    path = alert_env.tmp / "inj.json"
    path.write_text(json.dumps({"report": [], "intel": [],
                                "meta": {"sources": sources}}))
    _code, out = alert_env.run(capsys, "--kind", "sunday",
                               "--injuries", str(path), *extra)
    assert ("\nESPN not read; the 17:05 digest has it.\n" in out) == said
    assert ("ESPN not read" in out) == said


@pytest.mark.parametrize("day,suggests", [
    ((2026, 12, 10), True), ((2026, 12, 11), False), ((2027, 1, 5), False)])
def test_trades_stop_after_the_deadline(alert_env, capsys, monkeypatch, day,
                                        suggests):
    # The 12-15 and 12-22 digests suggested trades nobody could make.
    import datetime
    monkeypatch.setattr("sffl.season.today", lambda: datetime.date(*day))
    urls = _record_capture_urls(monkeypatch)
    code, out = alert_env.run(capsys, "--kind", "tuesday")
    assert ("TRADE TARGETS" in out) == suggests
    assert any("restofseason" in u for u in urls) == suggests


# --- C2: the injuries file ------------------------------------------------

def test_a_missing_injuries_file_is_reported_not_rendered_as_a_quiet_week(
        alert_env, capsys):
    # THE C2 DEFECT: StatsDeck down or `claude -p` failing leaves no file,
    # `reports` stays [], and the digest printed "no designations on your
    # roster." and "nothing new." - byte-identical to a genuinely quiet
    # week - at exit 0, with the only warning on stderr, which never
    # reaches the phone.
    missing = alert_env.tmp / "injuries-friday.json"
    assert not os.path.exists(str(missing))
    code, out = alert_env.run(capsys, "--injuries", str(missing))
    assert code == 1
    assert "INJURY DATA UNAVAILABLE" in out
    assert "no designations on your roster" not in out
    assert "nothing new." not in out
    assert "NOT FETCHED" in out
    # The rest of the digest still went out - a lineup with no news beats
    # no digest at all.
    assert "BEST LINEUP" in out
    assert len(alert_env.sent_calls) == 1


def test_a_present_injuries_file_renders_its_rows_and_exits_zero(
        alert_env, capsys):
    path = _injuries_file(alert_env.tmp)
    code, out = alert_env.run(capsys, "--injuries", str(path))
    assert code == 0
    assert "INJURY DATA UNAVAILABLE" not in out
    # Ja'Marr Chase is on the fixture roster AND in the fixture feed.
    assert "Ja'Marr Chase" in out
    assert "Injury data fetched" in out


def test_an_unreadable_injuries_file_fails_loudly_without_killing_the_alert(
        alert_env, capsys):
    # A file that exists but is not JSON is the same class of failure as no
    # file at all, and must not surface as a traceback that takes the whole
    # digest down.
    path = alert_env.tmp / "injuries-friday.json"
    path.write_text("I could not complete that request.\n")
    code, out = alert_env.run(capsys, "--injuries", str(path))
    assert code == 1
    assert "INJURY DATA UNAVAILABLE" in out
    assert "could not be parsed" in out
    assert "BEST LINEUP" in out


def test_a_wrong_shape_payload_degrades_the_run_instead_of_ending_it(
        alert_env, capsys):
    """Well-formed JSON, wrong shape: a list of STRINGS under "report".

    `injuries.load` reaches `row.get(...)` on a string and raises
    AttributeError, which is neither ValueError nor OSError, so it used to
    escape every handler in the process: no digest composed, nothing pushed,
    a traceback in a log nobody reads - on a Sunday morning, silence ninety
    minutes before kickoff. That is precisely the outcome the injury-fetch
    degradation exists to prevent, so a malformed payload must degrade the
    same way a missing one does. ops/fetch_injuries.sh's shape check blocks
    the top-level case; it cannot vet each row inside the arrays.
    """
    path = alert_env.tmp / "injuries-friday.json"
    path.write_text(json.dumps({"report": ["some prose"], "intel": []}))
    code, out = alert_env.run(capsys, "--injuries", str(path))
    assert code == 1
    # The alert still composed, and still carries the half that works.
    assert "BEST LINEUP" in out
    assert "Ja'Marr Chase" in out
    # The problem is stated, and named as a PAYLOAD problem - a different
    # cause with a different fix from "the fetch produced no file".
    assert "INJURY DATA UNAVAILABLE" in out
    assert "could not be parsed" in out
    assert "AttributeError" in out
    assert "no designations on your roster" not in out
    # And it was actually delivered.
    assert len(alert_env.sent_calls) == 1


def test_a_dict_where_a_list_belongs_also_degrades(alert_env, capsys):
    # The other half of the same shape hazard: `{"report": {...}}` iterates
    # a dict's KEYS, handing `_row_to_report` a string again.
    path = alert_env.tmp / "injuries-friday.json"
    path.write_text(json.dumps({"report": {"player": "Nick Chubb"},
                                "intel": []}))
    code, out = alert_env.run(capsys, "--injuries", str(path))
    assert code == 1
    assert "BEST LINEUP" in out
    assert "could not be parsed" in out


def test_stale_injury_data_is_flagged_and_counts_as_a_degraded_run(
        alert_env, capsys):
    # Real rows, but from an earlier run - the failure mode fetch_injuries.sh
    # used to leave behind by never truncating its output file.
    from sffl.alert import STALE_INJURIES_MINUTES
    path = _injuries_file(alert_env.tmp)
    old = os.path.getmtime(str(path)) - (STALE_INJURIES_MINUTES + 10) * 60
    os.utime(str(path), (old, old))
    code, out = alert_env.run(capsys, "--injuries", str(path))
    assert code == 1
    assert "STALE INJURY DATA" in out
    # The rows are still shown; they are real, just old.
    assert "Ja'Marr Chase" in out


def test_no_injuries_argument_still_refuses_to_claim_a_clean_roster(
        alert_env, capsys):
    # Not a failed step - nobody asked for injury data - so it does NOT
    # make the run degraded. It still must not print "no designations".
    code, out = alert_env.run(capsys)
    assert code == 0
    assert "no --injuries file was given" in out
    assert "no designations on your roster" not in out


# --- C1: un-evaluated starters --------------------------------------------

def test_a_now_captured_tqb_starter_is_scored_not_left_unevaluated(
        alert_env, capsys):
    # UPDATED FOR TASK 3 - this used to be part of the C1 regression test
    # (`test_the_tqb_kicker_and_defense_are_named_not_listed_as_sits`):
    # before this task only RB-WR-TE was ever captured, so Chargers (the
    # fixture roster's current TQB starter) had no projection anywhere and
    # was reported as a SCOPE LIMIT (POSITION_NOT_CAPTURED), landing in
    # NOT EVALUATED rather than being scored. Now that `_cmd_alert` also
    # captures and merges the TQB page, and the real TQB fixture DOES carry
    # a "Chargers TQB" row, he is scored for real: he must fill the
    # optimal lineup's TQB slot and must no longer appear anywhere in NOT
    # EVALUATED - the exact gap this task exists to close.
    code, out = alert_env.run(capsys)
    assert code == 0
    assert "Chargers (TQB)" not in out
    slots_section = out[out.index("BEST LINEUP"):]
    assert "TQB    Chargers" in slots_section


def test_a_covered_positions_player_with_no_row_is_a_data_problem_not_a_scope_limit(
        alert_env, capsys):
    # Evan McPherson (K) and the Patriots (DST) are on the fixture roster's
    # current lineup, but neither name appears on the K/DST fixtures used
    # here. Their POSITIONS are captured (the K and DST pages both
    # succeeded this run - see `covered_positions` in `_cmd_alert`), so
    # their absence is a DATA PROBLEM (PROJECTION_MISSING), never a scope
    # limit (POSITION_NOT_CAPTURED) - and, either way, they must never
    # silently read as a SIT recommendation.
    code, out = alert_env.run(capsys)
    assert code == 0
    start = out.index("START / SIT vs your current CBS lineup:")
    sit_block = out[start:out.index("\n\n", start)]
    for name in ("Evan McPherson", "Patriots"):
        assert name not in sit_block
        assert name in out  # named, never silently dropped

    section = out[out.index("NOT EVALUATED for start/sit"):]
    # TIE EACH NAME TO ITS OWN HEADING, not just "somewhere in the
    # section" - a reviewer noted the substring-only version would still
    # pass if these two were mislabelled under a DIFFERENT heading while
    # "DATA PROBLEM" happened to appear for an unrelated reason. Slice the
    # section AT the DATA PROBLEM heading and confirm both names sit AFTER
    # it (there is no other heading in this section for this fixture, so
    # "after the heading, before the section ends" is the precise claim).
    data_problem_at = section.index("DATA PROBLEM")
    data_problem_block = section[data_problem_at:]
    assert "Evan McPherson (K)" in data_problem_block
    assert "Patriots (DST)" in data_problem_block
    # And neither name appears BEFORE that heading, under some other one.
    assert "Evan McPherson" not in section[:data_problem_at]
    assert "Patriots" not in section[:data_problem_at]
    assert "NOT recommendations to bench anyone" in out


def test_a_covered_position_with_no_projection_reads_as_a_data_problem(
        alert_env, capsys):
    # Distinct from the scope limit above: Jameson Williams is a WR, the
    # projections page DOES carry WRs, so his absence from it is a data
    # problem worth chasing - not a limit of the tool, and not bench advice.
    trimmed = alert_env.tmp / "projections_no_williams.txt"
    with open(PROJECTIONS_FIXTURE) as fh:
        kept = [l for l in fh if "Jameson Williams" not in l]
    trimmed.write_text("".join(kept))
    alert_env.set_projections(trimmed)

    code, out = alert_env.run(capsys)
    assert code == 0
    section = out[out.index("NOT EVALUATED for start/sit"):]
    assert "Jameson Williams (WR)" in section
    assert "DATA PROBLEM" in section
    # And he is NOT in the SIT column.
    start = out.index("START / SIT vs your current CBS lineup:")
    assert "Jameson Williams" not in out[start:out.index("\n\n", start)]


def test_a_raw_roster_team_code_does_not_double_list_a_starter(
        alert_env, capsys):
    """Task 3b minor (a). The roster fixture's Chargers TQB row carries
    team "LAC" already, so this substitutes the OLD San Diego code CBS's
    own `identity.TEAM_ALIASES` still maps ("SD" -> "LAC") to prove the
    fix holds even when the roster page's raw code is not the canonical
    one `cbs_weekly.parse` always normalizes projections to. Before the
    fix (`current_starters` built from the RAW `RosterRow.team`), "SD" !=
    "LAC" would make `_start_sit_diff` treat the Chargers TQB as BOTH a
    START (the optimal LAC pick) and a SIT (the un-normalized SD one) -
    the same real, single-slot starter recommended against himself.
    """
    with open(ROSTER_FIXTURE) as fh:
        text = fh.read()
    assert "Chargers TQB • LAC" in text
    roster = alert_env.tmp / "roster_sd_code.txt"
    roster.write_text(text.replace("Chargers TQB • LAC", "Chargers TQB • SD"))
    alert_env.set_roster(roster)

    code, out = alert_env.run(capsys)
    assert code == 0
    slots_section = out[out.index("BEST LINEUP"):]
    assert "TQB    Chargers" in slots_section
    # The core assertion: never in BOTH columns of the diff. Unconditional -
    # `sit_sit_block.split("SIT", 1)` always returns two pieces (the second
    # is "" when "SIT" is absent, which trivially satisfies the assertion
    # rather than skipping it), so this no longer needs to be guarded behind
    # "did both column headers even appear".
    start = out.index("START / SIT vs your current CBS lineup:")
    sit_sit_block = out[start:out.index("\n\n", start)]
    start_col, sit_col = sit_sit_block.split("SIT", 1)
    assert "Chargers" not in start_col or "Chargers" not in sit_col
    # And no phantom recommendation to bench/start the same real player.
    assert sit_sit_block.count("Chargers") <= 1


# --- delivery and exit codes ----------------------------------------------

def test_the_body_is_printed_before_delivery_is_attempted(alert_env, capsys):
    # A run that produced a correct alert but could not push it must leave
    # the alert readable in the log.
    path = _injuries_file(alert_env.tmp)
    code, out = alert_env.run(capsys, "--injuries", str(path))
    assert code == 0
    assert out.index("BEST LINEUP") < out.index("[dry run - nothing sent]")


def test_a_delivery_failure_exits_non_zero_without_a_traceback(
        alert_env, capsys, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("no Keychain entry for account 'x'")

    monkeypatch.setattr("sffl.notify.topic_from_keychain", boom)
    path = _injuries_file(alert_env.tmp)
    code, out = alert_env.run(capsys, "--injuries", str(path))
    assert code == 1
    assert "[DELIVERY FAILED]" in out
    assert "BEST LINEUP" in out


def test_an_alert_jarvisos_took_sends_no_ntfy_and_no_discord(
        alert_env, capsys):
    alert_env.job_answers(True, True)
    path = _injuries_file(alert_env.tmp)
    code, out = alert_env.run(capsys, "--injuries", str(path))
    assert code == 0
    assert alert_env.sent_calls == []
    assert alert_env.discord_calls == []
    assert out.index("BEST LINEUP") < out.index("no ntfy]")


def test_jarvisos_gets_the_digest_its_kind_and_the_claim_links(
        alert_env, capsys):
    alert_env.job_answers(True, True)
    alert_env.run(capsys, "--kind", "tuesday")
    (call,) = alert_env.job_calls
    assert (call["kind"], call["title"]) == ("tuesday", "SFFL Tuesday")
    assert "WAIVER TARGETS" in call["body"]
    assert call["dry_run"] is True      # `run` always passes --dry-run
    assert call["actions"]
    for label, url in call["actions"]:
        assert label.startswith("ADD ")
        assert "default_add=" in url


def test_when_jarvisos_wants_the_ntfy_it_goes_with_its_buttons(
        alert_env, capsys):
    # Exit 1 with Discord settled: every alert until the Discord switch, and
    # every critical one for now. Ordinary, so the run still exits 0 on this
    # account, and #john-madden is not posted to a second time.
    alert_env.job_answers(False, True)
    path = _injuries_file(alert_env.tmp)
    code, _ = alert_env.run(capsys, "--injuries", str(path))
    assert code == 0
    assert len(alert_env.sent_calls) == 1
    assert "BEST LINEUP" in alert_env.sent_calls[0][2]
    assert alert_env.discord_calls == []


def test_a_command_that_cannot_run_falls_back_to_ntfy_and_discord(
        alert_env, capsys):
    # What went out before JarvisOS goes out again, claim links included, and
    # launchd's log sees that something needs fixing.
    alert_env.job_answers(False, False, "job-alert not found at /x")
    path = _injuries_file(alert_env.tmp, "injuries-tuesday.json")
    code, out = alert_env.run(capsys, "--kind", "tuesday",
                              "--injuries", str(path))
    assert code == 1
    assert "[JOB ALERT FAILED] job-alert not found at /x" in out
    assert len(alert_env.sent_calls) == 1
    (title, body, _dry, actions), = alert_env.discord_calls
    assert title == "SFFL Tuesday"
    assert "WAIVER TARGETS" in body
    assert actions


# --- how urgent each digest is ---------------------------------------------

def _icons_rule_out(alert_env, monkeypatch, name):
    """Make the scorer see `name` as Out, wherever his row is."""
    from sffl import cbs_weekly
    real = cbs_weekly.parse

    def parse(*a, **k):
        rows = real(*a, **k)
        for p in rows:
            if p.name == name:
                p.status = "O"
        return rows

    monkeypatch.setattr("sffl.cbs_weekly.parse", parse)


def _severity(alert_env, capsys, kind):
    alert_env.run(capsys, "--kind", kind)
    return alert_env.job_calls[-1]["severity"]


def _score_every_starter(alert_env):
    """The committed K and DST pages lack Jeff's two; add a row for each."""
    for group, base, row in (("K", K_FIXTURE, _EVAN_MCPHERSON_K_ROW),
                             ("DST", DST_FIXTURE, _PATRIOTS_DST_ROW)):
        alert_env.set_projections(_fixture_plus_row(
            alert_env.tmp, group + "_plus.txt", base, row), group=group)


def test_an_ordinary_week_is_critical_on_sunday_only(alert_env, capsys):
    _score_every_starter(alert_env)
    assert [_severity(alert_env, capsys, k)
            for k in ("tuesday", "friday", "sunday")] == [
                "warning", "warning", "critical"]


def test_a_starter_who_is_out_makes_friday_critical_not_tuesday(
        alert_env, capsys, monkeypatch):
    _score_every_starter(alert_env)
    _icons_rule_out(alert_env, monkeypatch, "Cam Skattebo")
    code, out = alert_env.run(capsys, "--kind", "friday")
    assert "EXCLUDED from the lineup" in out
    assert alert_env.job_calls[-1]["severity"] == "critical"
    assert _severity(alert_env, capsys, "tuesday") == "warning"


def test_a_benched_player_who_is_out_leaves_friday_a_warning(
        alert_env, capsys, monkeypatch):
    _score_every_starter(alert_env)
    _icons_rule_out(alert_env, monkeypatch, "Rico Dowdle")
    code, out = alert_env.run(capsys, "--kind", "friday")
    assert "EXCLUDED from the lineup" in out
    assert alert_env.job_calls[-1]["severity"] == "warning"


def test_a_sunday_that_read_nothing_is_still_critical(alert_env, capsys):
    # Kickoff is 75 minutes away and Jeff has to look at CBS himself.
    alert_env.fail_capture(SessionExpired("session expired"))
    assert _severity(alert_env, capsys, "sunday") == "critical"


def test_a_friday_that_read_nothing_is_critical_too(alert_env, capsys):
    # Nobody checked the starters, which is not the same as nobody being out.
    alert_env.fail_capture(SessionExpired("session expired"))
    assert _severity(alert_env, capsys, "friday") == "critical"
    assert _severity(alert_env, capsys, "tuesday") == "warning"


def test_a_friday_with_every_projections_page_down_is_critical(
        alert_env, capsys):
    for group in cli.ALERT_GROUPS:
        alert_env.fail_group(group, SessionExpired("down"))
    assert _severity(alert_env, capsys, "friday") == "critical"


def test_a_friday_with_one_starter_unscored_is_critical(alert_env, capsys):
    # The K page as committed has no row for his kicker, so nobody saw a
    # designation for him either.
    _score_every_starter(alert_env)
    alert_env.set_projections(K_FIXTURE, group="K")
    assert _severity(alert_env, capsys, "friday") == "critical"
    assert _severity(alert_env, capsys, "tuesday") == "warning"


def test_a_friday_whose_designations_could_not_be_read_is_critical(
        alert_env, capsys):
    # Every starter is scored, but the fixtures have no icon files, so none
    # of the Out labels were seen.
    _score_every_starter(alert_env)
    code, out = alert_env.run(capsys, "--kind", "friday",
                              "--cbs-designations")
    assert "CBS DESIGNATIONS UNAVAILABLE" in out
    assert "NOT EVALUATED" not in out
    assert alert_env.job_calls[-1]["severity"] == "critical"


# --- what the lock screen says ---------------------------------------------

_ALL_KINDS = ("tuesday", "friday", "sunday")


def _push_kinds(alert_env, capsys):
    """The push kind each digest went out with, and its Feed title."""
    for kind in _ALL_KINDS:
        alert_env.run(capsys, "--kind", kind)
    # The Feed entry keeps the digest's own name whatever the push says.
    assert [c["title"] for c in alert_env.job_calls] == [
        "SFFL Tuesday", "SFFL Friday", "SFFL Sunday"]
    return [c["kind"] for c in alert_env.job_calls]


def test_an_ordinary_digest_is_pushed_as_its_own_kind(alert_env, capsys):
    # The fixture digest does advise a START/SIT change: that is not a fix.
    assert _push_kinds(alert_env, capsys) == list(_ALL_KINDS)


def test_a_digest_that_read_no_roster_is_pushed_as_failed(alert_env, capsys):
    alert_env.fail_capture(SessionExpired("session expired"))
    assert _push_kinds(alert_env, capsys) == ["digest-failed"] * 3


def test_a_digest_with_no_projections_is_pushed_as_failed(alert_env, capsys):
    for group in cli.ALERT_GROUPS:
        alert_env.fail_group(group, SessionExpired("down"))
    assert _push_kinds(alert_env, capsys) == ["digest-failed"] * 3


def test_a_digest_without_the_rb_wr_te_page_is_pushed_as_failed(
        alert_env, capsys):
    # Even with an open slot: the worse news names the push.
    _roster_without_bowers_starting(alert_env, "ACTIVE: 7", "short.txt")
    alert_env.fail_group("RB-WR-TE", SessionExpired("down"))
    assert _push_kinds(alert_env, capsys) == ["digest-failed"] * 3


def test_a_digest_missing_one_page_is_not_a_failed_one(alert_env, capsys):
    alert_env.fail_group("K", SessionExpired("down"))
    assert _push_kinds(alert_env, capsys) == list(_ALL_KINDS)


def test_a_starter_who_is_out_is_pushed_as_a_lineup_to_fix(
        alert_env, capsys, monkeypatch):
    _icons_rule_out(alert_env, monkeypatch, "Cam Skattebo")
    assert _push_kinds(alert_env, capsys) == [
        "tuesday", "lineup-fix", "lineup-fix"]


def test_an_open_slot_is_pushed_as_a_lineup_to_fix(alert_env, capsys):
    _roster_without_bowers_starting(alert_env, "ACTIVE: 7", "short.txt")
    assert _push_kinds(alert_env, capsys) == [
        "tuesday", "lineup-fix", "lineup-fix"]


def test_nothing_in_this_module_can_reach_the_network(alert_env, capsys):
    # Belt and braces on the stubbing contract this file promises: --dry-run
    # is passed on every run, so even the stub is told not to send.
    path = _injuries_file(alert_env.tmp)
    alert_env.run(capsys, "--injuries", str(path))
    assert alert_env.sent_calls
    for _topic, _title, _body, dry_run in alert_env.sent_calls:
        assert dry_run is True


def test_the_injuries_fixture_is_the_shape_fetch_injuries_writes():
    # The whole C2 chain assumes ops/fetch_injuries.sh produces exactly
    # this: the two arrays StatsDeck returns, lifted out of `data`.
    with open(INJURIES_FIXTURE) as fh:
        raw = json.load(fh)
    assert isinstance(raw["report"], list)
    assert isinstance(raw["intel"], list)


# --- TASK 4: the all-eight-slots regression guard --------------------------

# The fixture roster's own current K and DST starters (see
# tests/fixtures/cbs_team_page.txt) - the fixture's CBS player ids
# (constructed since 2026-10-19, consistent across every CBS fixture). Neither name is on
# the committed K_FIXTURE/DST_FIXTURE (those two fixtures were captured with
# only 3 rows each - see test_cbs_weekly_groups.py), which is WHY every
# other test in this file (e.g.
# test_a_covered_positions_player_with_no_row_is_a_data_problem_not_a_scope_
# limit) sees them as a DATA PROBLEM rather than a filled slot. This test
# needs them actually filled, so it adds one real-shaped row for each,
# cloned from an existing fixture row (same tab count, so `expect_tokens`
# still accepts it) with only the id/name/team substituted - never a
# hand-invented row shape.
_EVAN_MCPHERSON_K_ROW = (
    "id=9939336\t\tTeam C...\tEvan McPherson K • CIN \tTB\t16\t6\t77\t77\t18"
    "\t2.2\t2.8\t0.0\t0.0\t0.4\t0.6\t0.6\t0.8\t0.8\t0.8\t0.4\t0.6\t3.4\t3.8"
    "\t5.60\n")
_PATRIOTS_DST_ROW = (
    "id=8100\t\tTeam A...\tPatriots DST • NE\t@SEA\t31\t10\t93\t93\t4.2"
    "\t0.4\t0.9\t0.6\t0.1\t0.0\t229.00\t229\t18.80\t18.8\t9.99\n")


def _fixture_plus_row(tmp_path, name, base_fixture, extra_row):
    path = tmp_path / name
    with open(base_fixture) as fh:
        text = fh.read()
    path.write_text(text + extra_row)
    return str(path)


def test_all_eight_slots_fill_with_a_tqb_a_k_and_a_dst_on_the_roster(
        alert_env, capsys):
    """THE deliverable this task exists to pin: with all four projection
    pages present and a roster carrying a TQB, a K and a DST, every one of
    the league's eight lineup slots (leagues/sffl/2026.yaml: TQB, RB,
    WR, FLEX1-3, K, DST) fills - none renders `-- UNFILLED`.

    A bare count of eight would be a WEAKER guard than this: it would still
    pass if, say, K and DST both stayed empty while two RBs doubled up
    across FLEX1 and FLEX2. So TQB, K and DST are each asserted BY NAME,
    not just counted - the exact three positions this whole branch exists
    to make reachable (see docs/superpowers/specs/
    2026-08-30-full-position-coverage.md).

    The fixture roster (tests/fixtures/cbs_team_page.txt) already starts a
    TQB (Chargers), a K (Evan McPherson) and a DST (Patriots) - see
    test_a_now_captured_tqb_starter_is_scored_not_left_unevaluated and
    test_a_covered_positions_player_with_no_row_is_a_data_problem_not_a_
    scope_limit above. The committed K/DST fixtures don't carry those two
    names (they're 3-row samples), which is exactly why THAT test sees them
    as unfilled data problems - so this test adds one real-shaped row for
    each (see _EVAN_MCPHERSON_K_ROW/_PATRIOTS_DST_ROW above) to prove the
    FULL pipeline, not just the three already-covered positions, actually
    fills all eight when the data is there.
    """
    k_path = _fixture_plus_row(alert_env.tmp, "k_plus.txt", K_FIXTURE,
                               _EVAN_MCPHERSON_K_ROW)
    dst_path = _fixture_plus_row(alert_env.tmp, "dst_plus.txt", DST_FIXTURE,
                                 _PATRIOTS_DST_ROW)
    alert_env.set_projections(k_path, group="K")
    alert_env.set_projections(dst_path, group="DST")

    code, out = alert_env.run(capsys)
    assert code == 0

    slots_section = out[out.index("BEST LINEUP"):out.index("[dry run")]
    # No slot anywhere renders as unfilled - the failure mode being guarded
    # against is exactly one quietly reverting to this, at exit 0.
    assert "UNFILLED" not in slots_section
    # And the three previously-broken positions are named, not merely
    # counted - see the docstring above for why a count of eight is weaker.
    assert "TQB    Chargers" in slots_section
    assert "K      Evan McPherson" in slots_section
    assert "DST    Patriots" in slots_section
    # All eight slot labels from the league file are present in the
    # section at all (belt and braces on the "eight slots" claim itself).
    for slot in ("TQB", "RB", "WR", "FLEX1", "FLEX2", "FLEX3", "K",
                "DST"):
        assert ("\n  %-6s " % slot) in slots_section
    # Bonus: Evan McPherson and the Patriots are no longer DATA PROBLEMs
    # now that their positions have real rows for them.
    assert "NOT EVALUATED for start/sit" not in out or (
        "Evan McPherson" not in out[out.index("NOT EVALUATED"):]
        and "Patriots" not in out[out.index("NOT EVALUATED"):])


# --- TASK 4: scoring sanity, TQB/DST against CBS's own FPTS ----------------

def _rows_with_cbs_fpts(path, group):
    """Parse `path` and pair each row with CBS's own trailing FPTS column
    from that SAME raw line. These fixtures are pure one-row-per-team text
    (no header, no blank lines - see test_cbs_weekly_groups.py), so
    parse-order and file-order line up 1:1; asserting the lengths match
    before zipping catches it if that ever stops being true."""
    from sffl.cbs_weekly import parse as parse_weekly
    rows = parse_weekly(path, group=group, week=1)
    with open(path) as fh:
        lines = [line for line in fh if line.strip()]
    assert len(rows) == len(lines)
    return [(row, float(line.rstrip("\n").split("\t")[-1]))
            for row, line in zip(rows, lines)]


def test_tqb_score_agrees_with_cbs_fpts_within_the_measured_tolerance():
    """TQB is banded and newly reachable - a mis-mapped column would give a
    PLAUSIBLE but wrong number, not a crash, so this checks the actual
    magnitude against CBS's own FPTS column on the same captured row.

    Tolerance -0.05 to +0.98 is measured, not guessed: a prior review
    checked our score minus CBS's FPTS across ALL 32 TQB rows of the real
    2026-08-30 capture and found exactly that range (see
    test_cbs_weekly_groups.py's Chargers reconciliation, 18.40 vs 18.45 on
    the real capture, for one row of the same measurement). This fixture's
    4 rows keep that capture's layout and league scores; since 2026-10-19
    their FPTS is constructed inside these same bounds.
    """
    from sffl.league import load_league
    from sffl.pool import score_week
    lg = load_league("leagues/sffl/2026.yaml")
    pairs = _rows_with_cbs_fpts(TQB_FIXTURE, "TQB")
    assert len(pairs) == 4
    for row, cbs_fpts in pairs:
        ours = score_week(lg, row, None)
        diff = ours - cbs_fpts
        assert -0.05 <= diff <= 0.98, (
            "%s: ours=%.2f cbs=%.2f diff=%.2f outside the measured "
            "[-0.05, +0.98] TQB tolerance" % (row.name, ours, cbs_fpts, diff))


def test_dst_score_agrees_with_cbs_fpts_within_the_measured_tolerance():
    """Same check as TQB's, for DST - also banded, also newly reachable.

    Tolerance 0.00 to +0.80 is measured the same way: a prior review
    checked our score minus CBS's FPTS across ALL 32 DST rows of the real
    2026-08-30 capture and found exactly that range.
    """
    from sffl.league import load_league
    from sffl.pool import score_week
    lg = load_league("leagues/sffl/2026.yaml")
    pairs = _rows_with_cbs_fpts(DST_FIXTURE, "DST")
    assert len(pairs) == 3
    for row, cbs_fpts in pairs:
        ours = score_week(lg, row, None)
        diff = ours - cbs_fpts
        assert 0.00 <= diff <= 0.80, (
            "%s: ours=%.2f cbs=%.2f diff=%.2f outside the measured "
            "[0.00, +0.80] DST tolerance" % (row.name, ours, cbs_fpts, diff))


def test_k_score_deliberately_diverges_from_cbs_fpts_by_roughly_2x():
    """NOT a bug, and must never be "fixed" to match CBS: CBS's FPTS column
    for kickers pays a flat 1 point per made field goal, verified on 98/98
    rows of the real 2026-08-30 capture to equal exactly TOTAL_FG +
    XP_made. This league instead pays 2/3/4/5/8 points by distance (see
    sources/cbs-weekly.yaml's K group comment and poc/validate_k_weekly.py,
    exact on 17/17 real scored weeks), so our score legitimately runs
    roughly double CBS's FPTS. K is deliberately excluded from the
    agrees-with-CBS checks above; this test asserts the divergence itself,
    so nobody mistakes it for the same class of bug those checks catch.
    """
    from sffl.league import load_league
    from sffl.pool import score_week
    lg = load_league("leagues/sffl/2026.yaml")
    pairs = _rows_with_cbs_fpts(K_FIXTURE, "K")
    assert len(pairs) == 3
    for row, cbs_fpts in pairs:
        ours = score_week(lg, row, None)
        ratio = ours / cbs_fpts
        assert 1.5 <= ratio <= 2.5, (
            "%s: ours=%.2f cbs=%.2f ratio=%.2f is no longer ~2x - if this "
            "moved toward 1x, someone may have 'fixed' the kicker table to "
            "match CBS's flat convention, which would be wrong"
            % (row.name, ours, cbs_fpts, ratio))



def test_every_projections_url_asks_for_more_than_one_page_of_rows():
    # NOT cosmetic. CBS's default page size is 100 rows; without
    # `print_rows` every rostered player outside CBS's top 100 comes back
    # with no projection at all and the digest reports a "data problem"
    # whose real cause is a page-size cap. Three of Jeff's thirteen were in
    # exactly that state on 2026-08-30. Pinned for all four groups, not
    # just the big one: K sits at 98 rows, two under the cap.
    from sffl.cli import ALERT_GROUPS, _projections_url
    for group in ALERT_GROUPS:
        url = _projections_url(group, 1)
        assert "print_rows=" in url, group
        rows = int(url.split("print_rows=")[1].split("&")[0])
        assert rows > 100, (group, rows)


def test_the_projections_url_still_carries_scope_and_week():
    # The row-count parameter must not have displaced anything: a URL that
    # asks for 9999 rows of the WRONG WEEK is worse than a truncated one.
    from sffl.cli import _projections_url
    url = _projections_url("RB-WR-TE", 7)
    assert "all:RB:WR:TE" in url
    assert "/7:p/" in url


def test_the_friday_trade_block_never_reports_a_python_error(alert_env, capsys):
    """The block may fail; it may not fail because of a NAME it never bound.

    The first live Friday run printed "TRADE TARGETS unavailable: NameError:
    name 'owner_codes' is not defined" - a reference to a local that exists
    only in `_cmd_week`/`_cmd_trade`. The whole suite passed both before and
    after the fix, because nothing exercised this path at all.

    A stubbed run cannot produce real rest-of-season pages, so the block is
    still expected to fail here. What it must never do is fail with an error
    that means the code is wrong rather than the data is missing.
    """
    rc, out = alert_env.run(capsys)
    for wrong in ("NameError", "AttributeError", "TypeError",
                  "UnboundLocalError"):
        assert wrong not in out, (
            "the Friday trade block failed with %s, which is a bug in the "
            "code rather than a problem with the data:\n%s" % (wrong, out))


def test_the_trade_block_cannot_take_the_alert_down(alert_env, capsys):
    # It is bolted onto a job whose real purpose is injury news. Whatever it
    # does, the digest still goes out with its lineup and its news.
    rc, out = alert_env.run(capsys)
    assert "BEST LINEUP" in out
    assert "OFFICIAL STATUS" in out or "PRACTICE / STATUS" in out


def test_no_trade_skips_the_block_entirely(alert_env, capsys):
    rc, out = alert_env.run(capsys, "--no-trade")
    assert "TRADE TARGETS" not in out


def test_a_mistyped_league_file_does_not_stop_the_tuesday_digest(
        alert_env, capsys):
    # A trade deadline in quotes did: it is compared with today's date.
    text = open("leagues/sffl/2026.yaml").read()
    for key, value in (("week1", "2026-09-09"), ("last_week", "17"),
                       ("trade_deadline", "2026-12-10")):
        old = "%s: %s" % (key, value)
        assert text.count(old) == 1
        text = text.replace(old, '%s: "%s"' % (key, value))
    path = alert_env.tmp / "league.yaml"
    path.write_text(text)
    _rc, good = alert_env.run(capsys, "--kind", "tuesday", "--week1",
                              "2026-09-09")
    _rc, out = alert_env.run(capsys, "--kind", "tuesday", "--week1",
                             "2026-09-09", "--league", str(path))
    assert "BEST LINEUP" in out
    # Word for word the same but for the trade block.
    before, block = good.split("TRADE TARGETS")
    assert out == before + NO_TRADES + block[block.index("\n\n"):]


NO_TRADES = ("TRADE TARGETS unavailable: the trade deadline in the league file "
             "can't be read, so trades may have closed")


def test_no_trade_is_suggested_on_a_deadline_that_cannot_be_read(
        alert_env, capsys, monkeypatch):
    # Low 1 of 12-30: the real deadline has passed, and the digest had tips.
    import datetime
    monkeypatch.setattr("sffl.season.today",
                        lambda: datetime.date(2026, 12, 15))
    path = alert_env.tmp / "league.yaml"
    path.write_text(open("leagues/sffl/2026.yaml").read().replace(
        "trade_deadline: 2026-12-10", 'trade_deadline: "2026-12-10"'))
    for group in ("RB-WR-TE-ROS", "TQB-ROS", "K-ROS", "DST-ROS"):
        alert_env.fail_group(group, AssertionError("read for nothing"))

    def digest(*extra):
        return alert_env.run(capsys, "--league", str(path), *extra)[1]

    lines = digest("--kind", "tuesday").splitlines()
    assert [x for x in lines if "TRADE" in x] == [NO_TRADES]
    # Friday's has no trade block, and `--no-trade` asked for none.
    assert "TRADE" not in digest()
    assert "TRADE" not in digest("--kind", "tuesday", "--no-trade")


def test_the_alert_command_accepts_all_three_scheduled_kinds():
    # ops/ ships a plist per kind; a kind the CLI rejects is a job that fails
    # every week at 16:45 with a usage error nobody sees.
    import subprocess, sys, os, glob, re
    kinds = set()
    for p in glob.glob("ops/com.sffl.alert.*.plist"):
        m = re.match(r"com\.sffl\.alert\.([a-z]+)\.plist", os.path.basename(p))
        if m: kinds.add(m.group(1))
    assert kinds == {"tuesday", "friday", "sunday"}, kinds
    from sffl.cli import main
    import argparse
    # the parser's own choices must cover every shipped plist
    import sffl.cli as cli
    src = open(cli.__file__).read()
    m = re.search(r'--kind", choices=\[([^\]]+)\]', src)
    assert m, "could not find --kind choices"
    declared = set(re.findall(r'"([a-z]+)"', m.group(1)))
    assert kinds <= declared, "plists exist for kinds the CLI rejects: %s" % (kinds - declared)


def test_the_tuesday_waiver_block_never_reports_a_python_error(alert_env, capsys):
    """The waiver block must fail on DATA, never on a name it never bound.

    This is the SECOND time that exact bug shipped. The Friday trade block
    printed "NameError: name 'owner_codes' is not defined" on its first live
    run; two weeks later the Tuesday waiver block printed "NameError: name
    'delta' is not defined" on ITS first live run - both because a local of
    `_cmd_week` was referenced from `_cmd_alert`, and both times the whole
    suite stayed green because nothing executed the block.

    The fixture pool carries real free agents ("W (9/9)" rows), so this
    reaches the ranking code rather than dying at the capture.
    """
    rc, out = alert_env.run(capsys, "--kind", "tuesday")
    for wrong in ("NameError", "AttributeError", "TypeError",
                  "UnboundLocalError", "KeyError"):
        assert wrong not in out, (
            "the Tuesday waiver block failed with %s - a bug in the code, "
            "not a problem with the data:\n%s" % (wrong, out))


def test_tuesday_actually_produces_waiver_targets_from_the_fixture(alert_env, capsys):
    # Not just "no error" - the block must reach an answer. The fixture has
    # free agents that beat an all-TE roster, so a silent empty result here
    # means the ranking never ran.
    rc, out = alert_env.run(capsys, "--kind", "tuesday")
    assert "WAIVER TARGETS" in out
    assert "unavailable" not in out.split("WAIVER TARGETS", 1)[1][:40]


def test_stale_intel_is_dropped_and_fresh_intel_kept_end_to_end(alert_env, capsys):
    """Drives the real _cmd_alert path, not just compose.

    Dates are computed from today so this cannot itself go stale - the very
    failure it guards against. The two NameErrors this file already pins
    shipped because a new digest block was only ever tested through compose.
    """
    import datetime, json
    today = datetime.date.today()
    fresh = (today - datetime.timedelta(days=1)).isoformat()
    old = (today - datetime.timedelta(days=20)).isoformat()
    path = alert_env.tmp / "injuries-friday.json"
    path.write_text(json.dumps({"report": [], "intel": [
        {"player": "Courtland Sutton", "team": "DEN", "source": "web_digest",
         "status": "Questionable", "notes": "FRESH NOTE", "reported_date": fresh},
        {"player": "Courtland Sutton", "team": "DEN", "source": "web_digest",
         "status": "Out", "notes": "STALE NOTE", "reported_date": old},
    ]}))
    code, out = alert_env.run(capsys, "--injuries", str(path))
    assert "FRESH NOTE" in out
    assert "STALE NOTE" not in out
    assert "1 older item(s) hidden" in out


def test_friday_produces_waiver_targets_end_to_end(alert_env, capsys):
    # The harness default kind is Friday. Executes the real block - the two
    # NameErrors this file pins both shipped from blocks tested only via
    # compose.
    rc, out = alert_env.run(capsys)
    assert "WAIVER TARGETS" in out
    head = out.split("WAIVER TARGETS", 1)[1][:60]
    assert "unavailable" not in head
    for wrong in ("NameError", "TypeError", "KeyError", "IndexError"):
        assert wrong not in out, wrong


def test_sunday_still_has_no_waiver_block(alert_env, capsys):
    rc, out = alert_env.run(capsys, "--kind", "sunday")
    assert "WAIVER TARGETS" not in out


# --- CBS's own designations (--cbs-designations, 2026-10-20) ---------------
#
# CBS draws a designation as an icon whose label never reaches the page text,
# so `is_out` had nothing to act on. With the flag, each page's icon sidecar
# (sffl.cbs_icons) sets the designation. The fixtures' ids are invented.

BOWERS_ID = "92503346"   # Brock Bowers, a starter on the constructed roster


def _write_sidecars(tmp, labels):
    """An icon sidecar beside every stubbed page. `labels` maps a page's file
    stem to {cbs_id: label}; pages not named get a sidecar with no icons."""
    for stem in ("roster", "rbwrte", "tqb", "k", "dst"):
        icons = dict((cid, [{"icon": "icon-red_cross", "label": label,
                             "subtab": "Injury Report"}])
                     for cid, label in labels.get(stem, {}).items())
        (tmp / (stem + ".icons.json")).write_text(json.dumps(
            {"url": "u", "captured_at": "t", "rows_scanned": 10,
             "icons": icons}))


def _record_capture_kwargs(monkeypatch):
    import sffl.capture

    seen = []
    inner = sffl.capture.capture

    def recording(urls, out_dir, profile_dir, **kwargs):
        seen.append(kwargs)
        return inner(urls, out_dir, profile_dir, **kwargs)

    monkeypatch.setattr("sffl.capture.capture", recording)
    return seen


def test_without_the_flag_no_capture_is_asked_for_icons(
        alert_env, capsys, monkeypatch):
    seen = _record_capture_kwargs(monkeypatch)
    alert_env.run(capsys, "--injuries", str(_injuries_file(alert_env.tmp)))
    assert seen and all("icons" not in kw for kw in seen)


def test_a_cbs_out_label_takes_a_starter_out_of_the_lineup(
        alert_env, capsys, monkeypatch):
    seen = _record_capture_kwargs(monkeypatch)
    label = "Injury Report: Knee: Out for Week 1 at Miami"
    _write_sidecars(alert_env.tmp, {"rbwrte": {BOWERS_ID: label},
                                    "roster": {BOWERS_ID: label}})
    code, out = alert_env.run(capsys, "--injuries",
                              str(_injuries_file(alert_env.tmp)),
                              "--cbs-designations")
    assert all(kw.get("icons") is True for kw in seen)
    assert "EXCLUDED from the lineup - will not play:" in out
    assert "  - Brock Bowers (O)" in out
    assert "Brock Bowers" not in out.split("BEST LINEUP")[1].split("\n\n")[0]
    # The roster's label joins the injury block as CBS intel.
    assert "Brock Bowers (LV) Out / Knee; for week 1 at Miami" in out
    assert "via cbs]" in out
    assert "CBS DESIGNATIONS UNAVAILABLE" not in out


def test_a_label_for_another_week_benches_nobody(alert_env, capsys):
    label = "Injury Report: Knee: Questionable for Week 2 at Miami"
    _write_sidecars(alert_env.tmp, {"rbwrte": {BOWERS_ID: label}})
    code, out = alert_env.run(capsys, "--injuries",
                              str(_injuries_file(alert_env.tmp)),
                              "--cbs-designations")
    assert "EXCLUDED from the lineup" not in out


def test_a_missing_sidecar_is_said_in_the_message_and_degrades_the_run(
        alert_env, capsys):
    code, out = alert_env.run(capsys, "--injuries",
                              str(_injuries_file(alert_env.tmp)),
                              "--cbs-designations")
    assert "!! CBS DESIGNATIONS UNAVAILABLE on 5 page(s)" in out
    assert code == 1


def test_a_direct_feed_file_is_matched_by_cbs_id(alert_env, capsys):
    # A row whose name is spelled differently still lands on the rostered
    # player, because its CBS id matches (the direct fetcher's crosswalk).
    path = alert_env.tmp / "injuries-friday.direct.json"
    path.write_text(json.dumps({"report": [{
        "player": "Brock R. Bowers", "team": "LV", "position": "TE",
        "status": "Questionable", "practice": "Limited Participation in Practice",
        "detail": "Knee", "reported_date": "2026-10-23", "source": "nflverse",
        "as_of": "2026-10-23 08:41 EDT", "cbs_id": BOWERS_ID}],
        "intel": [], "meta": {"sources": {"nflverse": {"ok": True},
                                          "espn": {"ok": False,
                                                   "error": "HTTP 403"}}}}))
    code, out = alert_env.run(capsys, "--injuries", str(path))
    assert ("Brock R. Bowers (LV) Questionable / practice: Limited "
            "Participation in Practice / Knee "
            "[official as of 2026-10-23 08:41 EDT, via nflverse]") in out
    assert "!! espn unavailable this run: HTTP 403" in out


# --- bye-week starters (2026-10-20) ----------------------------------------
#
# On the live team page a player ON BYE is a single line (opponent BYE, then
# his stat block); the roster parser used to drop that shape, so a starter on
# bye vanished from the digest. These rewrite one constructed fixture row into
# that shape, and mark the same player BYE on his projections page.

CHASE_ID = "9845591"        # a WR starter on the constructed roster
MCPHERSON_ID = "9939336"    # the roster's only K, a starter


def _make_bye_roster_row(path, player_id):
    """Rewrite `player_id`'s three-line row into the one-line bye shape.

    The fixture is in the live capture's shape: the row line, the kickoff
    time, then the stats line, which carries the row's id. A bye row is one
    line with the id on it."""
    lines = path.read_text().split("\n")
    at = next(i for i, line in enumerate(lines)
              if line.startswith("id=%s\t" % player_id))
    f = lines[at - 2].split("\t")         # "", slot, name, opp, ""
    lines[at - 2:at + 1] = ["\t".join(
        ["id=%s" % player_id] + f[:3] + ["BYE", "", "6", "", "---", "",
                                        "85%", "85%", "0.00", "1.00", "0.00"])]
    path.write_text("\n".join(lines))


def _bye_projection(line, player_id=None, name=None):
    """A projections row turned into a bye row: opponent BYE, every stat 0."""
    f = line.split("\t")       # id, "", avail, name, OPP, OVP, BYE, ROST, START, EXPERT, stats...
    if player_id is not None:
        f[0] = "id=%s" % player_id
    if name is not None:
        f[3] = name
    f[4] = "BYE"
    f[10:] = ["0.0"] * len(f[10:])
    return "\t".join(f)


def _make_bye_projection(path, player_id):
    lines = path.read_text().split("\n")
    path.write_text("\n".join(_bye_projection(l) if l.startswith("id=%s\t" % player_id)
                              else l for l in lines))


def _sit_column(out):
    block = out.split("START / SIT vs your current CBS lineup:")[1].split("\n\n")[0]
    return [l[20:].strip() for l in block.splitlines()[2:]]


def test_a_starter_on_bye_stays_on_the_roster_and_is_told_to_sit(alert_env, capsys):
    _make_bye_roster_row(alert_env.tmp / "roster.txt", CHASE_ID)
    _make_bye_projection(alert_env.tmp / "rbwrte.txt", CHASE_ID)
    code, out = alert_env.run(capsys, "--injuries",
                              str(_injuries_file(alert_env.tmp)))
    assert "Ja'Marr Chase" in _sit_column(out)
    bench = out.split("BENCH")[1]
    chase = [l for l in bench.splitlines() if "Ja'Marr Chase" in l]
    assert chase and "BYE" in chase[0]


def test_a_bye_starter_nobody_can_replace_gets_the_on_bye_warning(alert_env, capsys):
    _make_bye_roster_row(alert_env.tmp / "roster.txt", MCPHERSON_ID)
    k = alert_env.tmp / "k.txt"
    template = next(l for l in k.read_text().split("\n") if l.startswith("id="))
    k.write_text(k.read_text().rstrip("\n") + "\n" + _bye_projection(
        template, MCPHERSON_ID, "Evan McPherson K • CIN ") + "\n")
    code, out = alert_env.run(capsys, "--injuries",
                              str(_injuries_file(alert_env.tmp)))
    warning = out.split("!! ON BYE BUT STILL IN YOUR LINEUP - these score ZERO:")[1]
    assert "Evan McPherson" in warning.split("\n\n")[0]
    lineup = out.split("BEST LINEUP")[1].split("\n\n")[0]
    assert [l for l in lineup.splitlines() if "Evan McPherson" in l][0].endswith("BYE")


# --- the week each kind of run projects (2026-10-20) -----------------------
#
# A Tuesday run falls in the week just played (run_alert.sh's weeks run
# Wednesday to Tuesday) but is the claim run for the COMING week, so it
# projects week+1. Friday and Sunday project the week they fall in.

def _record_capture_urls(monkeypatch):
    import sffl.capture

    urls = []
    inner = sffl.capture.capture

    def recording(pages, out_dir, profile_dir, **kwargs):
        urls.extend(pages.values())
        return inner(pages, out_dir, profile_dir, **kwargs)

    monkeypatch.setattr("sffl.capture.capture", recording)
    return urls


@pytest.mark.parametrize("kind,week,projected", [
    ("tuesday", 6, 7),
    ("friday", 7, 7),
    ("sunday", 7, 7),
    ("tuesday", 7, 8),
    ("tuesday", 18, 18),      # no week 19: clamped like run_alert.sh's week
])
def test_each_kind_of_run_projects_its_own_week(alert_env, capsys, monkeypatch,
                                                kind, week, projected):
    urls = _record_capture_urls(monkeypatch)
    alert_env.run(capsys, "--kind", kind, "--week", str(week), "--injuries",
                  str(_injuries_file(alert_env.tmp, "injuries-%s.json" % kind)))
    weekly = [u for u in urls if "/standard/projections" in u
              and "restofseason" not in u]
    assert len(weekly) == 4
    assert all("/%d:p/standard/projections" % projected in u for u in weekly)


def test_the_projected_week_around_the_tuesday_to_wednesday_boundary():
    """run_alert.sh's own anchor and formula (its weeks start on a
    Wednesday), then the week each kind of run projects. Results stay on the
    week just played: the script's Tuesday results week is its own week."""
    import datetime
    import re

    here = os.path.dirname(os.path.abspath(__file__))
    text = open(os.path.join(here, "..", "ops", "run_alert.sh")).read()
    # The anchor is the script's WEEK1 (2026-10-21; it was an inline
    # datetime.date(...) before), handed to the formula as its argument.
    y, m, d = map(int, re.search(
        r'^WEEK1="(\d{4})-(\d\d)-(\d\d)"$', text, re.M).groups())
    start = datetime.date(y, m, d)
    assert "start = datetime.date.fromisoformat(sys.argv[1])" in text

    def run_week(day):
        return min(18, max(1, (day - start).days // 7 + 1))

    def day_of(week, offset):          # 0 = that week's Wednesday
        return start + datetime.timedelta(days=7 * (week - 1) + offset)

    cases = [
        (day_of(6, 6), "tuesday", 6, 7),     # the Tuesday ending week 6
        (day_of(7, 0), None, 7, None),       # the Wednesday after: week 7
        (day_of(7, 2), "friday", 7, 7),
        (day_of(7, 4), "sunday", 7, 7),
        (day_of(7, 6), "tuesday", 7, 8),
    ]
    for day, kind, week, projected in cases:
        assert run_week(day) == week, day
        if kind:
            assert cli._projection_week(kind, week) == projected, (day, kind)
    assert 'tuesday) RESULTS_WEEK="$WEEK"' in text


def test_a_long_page_with_no_designation_icon_is_said_in_the_message(alert_env, capsys):
    # 1,700 RB/WR/TE rows and not one designation means the markup moved, not
    # that the league is healthy.
    _write_sidecars(alert_env.tmp, {})
    side = alert_env.tmp / "rbwrte.icons.json"
    data = json.loads(side.read_text())
    data["rows_scanned"] = 1714
    side.write_text(json.dumps(data))
    code, out = alert_env.run(capsys, "--injuries",
                              str(_injuries_file(alert_env.tmp)),
                              "--cbs-designations")
    assert "!! CBS DESIGNATIONS UNAVAILABLE on 1 page(s)" in out
    assert "1714 rows but no designation icon at all" in out
    assert code == 1


# --- season-bound values (2026-10-21) --------------------------------------
#
# The league profile and the week-1 date ops/run_alert.sh passes as --week1,
# against the season of today's date (sffl.season). Silent for the whole 2026
# season, January 2027 included; a run in the 2027 season on 2026's values
# opens the PUSHED body with a banner and exits non-zero. `today` is stubbed.

def _on(monkeypatch, day):
    import datetime
    monkeypatch.setattr("sffl.season.today", lambda: datetime.date(*day))


@pytest.mark.parametrize("day", [(2026, 10, 21), (2027, 1, 5), (2027, 1, 12)])
def test_a_2026_season_run_with_its_week1_carries_no_season_banner(
        alert_env, capsys, monkeypatch, day):
    _on(monkeypatch, day)
    code, out = alert_env.run(capsys, "--week1", "2026-09-09", "--injuries",
                              str(_injuries_file(alert_env.tmp)))
    assert code == 0
    assert "SEASON VALUE" not in out
    assert not alert_env.sent_calls[0][2].startswith("!!")


def test_a_2027_run_on_2026_values_opens_the_digest_with_the_banner(
        alert_env, capsys, monkeypatch):
    _on(monkeypatch, (2027, 9, 15))
    code, out = alert_env.run(capsys, "--week1", "2026-09-09", "--injuries",
                              str(_injuries_file(alert_env.tmp)))
    assert code == 1
    body = alert_env.sent_calls[0][2]
    assert body.startswith("!! STALE SEASON VALUES - this run is for the 2027 "
                           "season (by today's date, 2027-09-15), but:")
    head = body.split("\n\n")[0]
    assert ("the league profile leagues/sffl/2026.yaml is the 2026 season's"
            in head)
    assert ("the week-1 date 2026-09-09 (ops/run_alert.sh, WEEK1) is the 2026 "
            "season's: the week number is wrong" in head)
    assert "BEST LINEUP" in body           # the digest still goes out
    assert alert_env.job_calls[0]["body"] == body
    assert "** STALE SEASON VALUE **" in out   # and the log has the fixes


def test_the_banner_rides_on_a_capture_failure_too(alert_env, capsys,
                                                   monkeypatch):
    _on(monkeypatch, (2027, 9, 15))
    alert_env.fail_capture(SessionExpired("CBS served its login page"))
    code, _out = alert_env.run(capsys, "--week1", "2026-09-09")
    body = alert_env.sent_calls[0][2]
    assert code == 1
    assert body.startswith("!! STALE SEASON VALUES")
    assert "CAPTURE FAILED" in body


def test_next_seasons_week1_in_a_january_run_is_from_another_season(
        alert_env, capsys, monkeypatch):
    # The 2027 date put in early, while the 2026 season's results still run.
    _on(monkeypatch, (2027, 1, 12))
    code, _out = alert_env.run(capsys, "--week1", "2027-09-08", "--injuries",
                               str(_injuries_file(alert_env.tmp)))
    body = alert_env.sent_calls[0][2]
    assert code == 1
    assert body.startswith("!! SEASON VALUES FROM ANOTHER SEASON - this run is "
                           "for the 2026 season")
    assert "the week-1 date 2027-09-08" in body
    assert "league profile" not in body.split("\n\n")[0]


def test_without_week1_only_the_profile_is_checked(alert_env, capsys,
                                                   monkeypatch):
    _on(monkeypatch, (2027, 9, 15))
    code, _out = alert_env.run(capsys, "--injuries",
                               str(_injuries_file(alert_env.tmp)))
    head = alert_env.sent_calls[0][2].split("\n\n")[0]
    assert code == 1
    assert "league profile" in head and "week-1 date" not in head


# --- the official report's week (board c9c9c5ea, 2026-11-19) ---------------
#
# On a Tuesday nflverse's newest report is the week just played, and the
# digest showed it as "official as of <today>" with no week (11-10, 11-17).
# The heading now carries the report's week, and says when those games are
# over. Display only: everything else in the message is unchanged.

def _direct_file(tmp, week, status="Doubtful"):
    path = tmp / ("injuries-direct-%s.json" % week)
    meta = {"sources": {"nflverse": {"ok": True}}}
    if week is not None:
        meta["week"] = week
    path.write_text(json.dumps({"report": [{
        "player": "Brock Bowers", "team": "LV", "position": "TE",
        "status": status, "practice": "", "detail": "Knee",
        "reported_date": "2026-11-16", "source": "nflverse",
        "as_of": "2026-11-17 08:41 EST", "cbs_id": BOWERS_ID}],
        "intel": [], "meta": meta}))
    return path


def test_tuesday_names_the_played_week_of_the_official_report(
        alert_env, capsys):
    code, out = alert_env.run(capsys, "--kind", "tuesday", "--injuries",
                              str(_direct_file(alert_env.tmp, 1)))
    assert ("OFFICIAL STATUS on your roster (week 1 report - those games "
            "are played):") in out
    assert "Brock Bowers (LV) Doubtful" in out


def test_friday_names_the_current_week_of_the_official_report(
        alert_env, capsys):
    code, out = alert_env.run(capsys, "--injuries",
                              str(_direct_file(alert_env.tmp, 1)))
    assert "PRACTICE / STATUS on your roster (week 1 report):" in out
    assert "games are played" not in out


def test_a_file_without_a_week_keeps_the_old_heading(alert_env, capsys):
    # StatsDeck's files, and anything with no usable meta.week.
    code, out = alert_env.run(capsys, "--kind", "tuesday", "--injuries",
                              str(_direct_file(alert_env.tmp, None)))
    assert "OFFICIAL STATUS on your roster:\n" in out
    assert "week 1 report" not in out


def test_the_report_week_changes_only_the_heading(alert_env, capsys):
    # Lineup gating, the best lineup, waivers and every row are untouched:
    # the same run with and without meta.week differs in one line only.
    # `Out` is used so a gate reading this file would show up in the diff.
    _, with_week = alert_env.run(capsys, "--kind", "tuesday", "--injuries",
                                 str(_direct_file(alert_env.tmp, 1, "Out")))
    _, without = alert_env.run(capsys, "--kind", "tuesday", "--injuries",
                               str(_direct_file(alert_env.tmp, None, "Out")))
    a = [l for l in with_week.splitlines() if "minute" not in l]
    b = [l for l in without.splitlines() if "minute" not in l]
    diff = [(x, y) for x, y in zip(a, b) if x != y]
    assert len(a) == len(b)
    assert diff == [("OFFICIAL STATUS on your roster (week 1 report - those "
                     "games are played):",
                     "OFFICIAL STATUS on your roster:")]


# --- report_week lows (board 5ddee12f, Ultron 2026-11-19) -------------------

def test_friday_says_when_the_report_is_from_an_earlier_week(
        alert_env, capsys):
    # nflverse not yet updated: a week-1 report on a week-2 Friday.
    code, out = alert_env.run(capsys, "--week", "2", "--injuries",
                              str(_direct_file(alert_env.tmp, 1)))
    assert ("PRACTICE / STATUS on your roster (week 1 report - an earlier "
            "week):") in out
    assert "Brock Bowers (LV) Doubtful" in out


def test_tuesday_never_calls_the_played_week_earlier(alert_env, capsys):
    code, out = alert_env.run(capsys, "--kind", "tuesday", "--week", "2",
                              "--injuries",
                              str(_direct_file(alert_env.tmp, 1)))
    assert ("OFFICIAL STATUS on your roster (week 1 report - those games "
            "are played):") in out
    assert "an earlier week" not in out


def test_a_week_past_the_season_is_not_printed(alert_env, capsys):
    code, out = alert_env.run(capsys, "--kind", "tuesday", "--injuries",
                              str(_direct_file(alert_env.tmp, 10 ** 40)))
    assert "OFFICIAL STATUS on your roster:\n" in out
    assert "report" not in out.split("OFFICIAL STATUS")[1].splitlines()[0]


def test_the_injuries_file_is_parsed_once(alert_env, capsys, monkeypatch):
    # It used to be opened and parsed three times (load, source_notes,
    # report_week). Count every json.load of that file during the run.
    real = json.load
    parsed = []

    def counting(fh, *a, **k):
        parsed.append(getattr(fh, "name", None))
        return real(fh, *a, **k)

    path = str(_direct_file(alert_env.tmp, 1))
    monkeypatch.setattr(json, "load", counting)
    code, out = alert_env.run(capsys, "--injuries", path)
    assert "PRACTICE / STATUS on your roster (week 1 report):" in out
    assert parsed.count(path) == 1


# --- 2026-11-24: the waiver block when the RB-WR-TE page failed -------------

def test_a_failed_flex_page_names_itself_in_the_waiver_block(alert_env, capsys):
    """The 11-24 Tuesday digest said "WAIVER TARGETS unavailable: KeyError:
    'RB-WR-TE'": the block looked up that page's path after the page had
    already been refused. A knock-on of the refusal, not a second fault in
    the ranking, but the line has to say what happened."""
    alert_env.fail_group("RB-WR-TE", ValueError("unreadable flex page"))
    code, out = alert_env.run(capsys, "--kind", "tuesday", "--no-trade")
    assert code == 1
    assert "PROJECTIONS DEGRADED" in out
    assert "KeyError" not in out
    assert ("WAIVER TARGETS unavailable: the RB-WR-TE projections page "
            "failed this run" in out)
