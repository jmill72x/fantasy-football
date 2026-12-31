"""A digest that crashes, hangs or can't leave the mini (board 4e4ff354).

The scripts run for real in a scratch tree; python, the Jarvis command and
CBS are stand-ins. No test can send anything: the last script finds the real
Jarvis command only by its place beside the real repo.
"""

import os
import re
import shutil
import subprocess
import sys
import time

import pytest

from sffl import cli, last_resort, notify
from sffl.capture import CaptureError
from sffl.notify import JobAlert
from test_cli_alert import alert_env  # noqa: F401
from test_outside import home  # noqa: F401

HERE = os.path.dirname(os.path.abspath(__file__))
OPS = os.path.join(HERE, "..", "ops")

# ALERTS is what each `sffl alert` in the run does, in order: its outcome
# ("sent", "not-sent", "none") and its exit code, or "hang".
PY = r"""#!/bin/bash
[ "$2" = "-c" ] && { echo "16 16"; exit 0; }
echo "$3 ${*:4}" >> "$STUB_LOG"
[ "$3" = "sffl.last_resort" ] && { [ "$LAST" = hang ] && exec sleep 60; exit "${LAST:-0}"; }
file=""; prev=""
for a in "$@"; do
  case "$prev" in --outcome|--out) file="$a" ;; esac
  prev="$a"
done
case "$4" in
  rest) exit "${REST:-0}" ;;
  kickoffs) exit "${DUE:-0}" ;;
  injuries-fetch) [ -n "$NO_FEED" ] && exit 1; echo '{}' > "$file" ;;
  alert)
    [ -n "$file" ] && [ -e "$file" ] && echo "an old outcome was there" >> "$STUB_LOG"
    n=$(grep -c "^sffl.cli alert " "$STUB_LOG")
    set -- $ALERTS
    shift $((n - 1))
    case "$1" in
      hang) exec sleep 60 ;;
      hang-after-sent) echo sent > "$file"; exec sleep 60 ;;
      none:*) ;;
      sent:*) echo sent > "$file" ;;
      not-sent:*) echo "not sent" > "$file" ;;
    esac
    exit "${1#*:}" ;;
esac
exit 0
"""


def _exe(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    path.chmod(0o755)


@pytest.fixture
def job(tmp_path):
    root = tmp_path / "repo"
    for name in ("run_alert.sh", "run_gameday.sh", "digest_failed.sh"):
        _exe(root / "ops" / name, open(os.path.join(OPS, name)).read())
    _exe(root / ".venv" / "bin" / "python", PY)
    _exe(tmp_path / "bin" / "date", '#!/bin/bash\nif [ "$1" = "+%A" ]; then '
         'echo Saturday; else exec /bin/date "$@"; fi\n')
    log = tmp_path / "log"

    def run(script, *args, **env):
        log.write_text("")
        e = {k: v for k, v in os.environ.items()
             if not k.startswith("SFFL_") and k != "DRY_RUN"}
        e.update(STUB_LOG=str(log), SFFL_ALERT_GRACE_S="0",
                 SFFL_RESEND_WAITS_S="0 0 0", ALERTS="sent:0",
                 CLAUDE_BIN="/nonexistent/claude-must-not-run",
                 PATH="%s:/usr/bin:/bin" % (tmp_path / "bin"))
        e.update(env)
        r = subprocess.run(["/bin/bash", str(root / "ops" / script)]
                           + list(args), env=e, capture_output=True,
                           text=True, timeout=50)
        r.calls = log.read_text().splitlines()
        r.last = [c for c in r.calls if c.startswith("sffl.last_resort")]
        r.alerts = [c for c in r.calls if c.startswith("sffl.cli alert ")]
        return r

    run.root, run.tmp = root, tmp_path
    return run


# --- when the last resort goes out ------------------------------------------

@pytest.mark.parametrize("alerts,why", [
    ("none:1", "crashed"),              # a traceback
    ("none:2", "crashed"),              # code that would not load
    ("none:127", "crashed"),            # no python
    ("hang", "hung"),
])
def test_a_digest_that_never_went_out_is_said_once(job, alerts, why):
    t0 = time.time()
    r = job("run_alert.sh", "sunday", ALERTS=alerts, SFFL_ALERT_TIMEOUT_S="1")
    assert time.time() - t0 < 20
    assert r.last == ["sffl.last_resort --kind sunday --why " + why], r.stderr
    assert len(r.alerts) == 1           # neither one is tried again
    # Before the collection, which can take minutes.
    assert r.calls.index(r.last[0]) < [
        c.startswith("sffl.cli collect") for c in r.calls].index(True)
    assert r.returncode == (142 if why == "hung" else int(alerts[5:]))
    assert "finished, exit" in r.stderr


@pytest.mark.parametrize("alerts", [
    "sent:0", "sent:1",                 # 1: it went out and reports a problem
    "none:0",
    "hang-after-sent",
])
def test_a_digest_that_went_out_is_never_called_failed(job, alerts):
    r = job("run_alert.sh", "friday", ALERTS=alerts, SFFL_ALERT_TIMEOUT_S="1")
    assert r.last == [] and len(r.alerts) == 1


def test_an_old_outcome_never_passes_for_this_runs(job):
    path = job.root / "data" / "captures" / "alert-sunday.outcome"
    path.parent.mkdir(parents=True)
    path.write_text("sent\n")
    r = job("run_alert.sh", "sunday", ALERTS="none:1")
    assert len(r.last) == 1 and "an old outcome was there" not in r.calls


def test_a_rehearsal_and_a_resting_job_send_nothing(job):
    r = job("run_alert.sh", "sunday", "--dry-run", ALERTS="none:1")
    assert r.alerts and r.last == []
    r = job("run_alert.sh", "sunday", ALERTS="none:1", REST="10")
    assert r.alerts == r.last == []


def test_the_script_dying_on_its_own_is_said_too(job):
    path = job.root / "ops" / "run_alert.sh"
    text = path.read_text()
    anchor = 'INJURY_FEED="${SFFL_INJURY_FEED:-direct}"\n'
    assert anchor in text
    path.write_text(text.replace(anchor, anchor + ': "$NOT_SET_FOR_TEST"\n'))
    r = job("run_alert.sh", "friday")
    assert r.alerts == [] and r.returncode == 1
    assert r.last == ["sffl.last_resort --kind friday --why crashed"]


def test_a_stop_by_a_signal_sends_nothing(job):
    log = job.tmp / "log"
    log.write_text("")
    e = dict(os.environ, STUB_LOG=str(log), ALERTS="hang",
             CLAUDE_BIN="/nonexistent/claude-must-not-run")
    p = subprocess.Popen(
        ["/bin/bash", str(job.root / "ops" / "run_alert.sh"), "sunday"],
        env=e, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    deadline = time.time() + 20
    while time.time() < deadline and " alert " not in log.read_text():
        time.sleep(0.05)
    time.sleep(0.3)
    p.terminate()
    p.communicate(timeout=20)
    assert p.returncode == -15 and "last_resort" not in log.read_text()


def test_a_game_days_digest_is_named_for_its_day(job):
    r = job("run_gameday.sh", "digest", DUE="10", ALERTS="none:1")
    assert r.last == ["sffl.last_resort --kind sunday --why crashed "
                      "--game-day Saturday"]


@pytest.mark.parametrize("due,said", [
    ("0", False), ("4", False), ("1", True), ("2", True)])
def test_a_due_check_that_crashes_is_said(job, due, said):
    r = job("run_gameday.sh", "digest", DUE=due)
    assert r.alerts == [] and r.returncode == int(due)
    assert r.last == (["sffl.last_resort --kind sunday --why unsure "
                       "--game-day Saturday"] if said else [])
    assert job("run_gameday.sh", "digest", "--dry-run", DUE=due).last == []


# --- the second way out -----------------------------------------------------

@pytest.mark.parametrize("last,tried", [("0", False), ("1", True),
                                        ("127", True), ("hang", True)])
def test_the_jarvis_command_alone_when_the_first_way_fails(job, last, tried):
    _exe(job.tmp / ".worktrees/jarvis-release/bin/job-alert",
         '#!/bin/bash\n{ echo "$*"; cat; } > "%s/sent"\nexit 1\n' % job.tmp)
    r = job("run_alert.sh", "sunday", ALERTS="none:1", LAST=last,
            SFFL_LAST_RESORT_TIMEOUT_S="2")
    assert (job.tmp / "sent").exists() == tried
    if tried:
        args, body = (job.tmp / "sent").read_text().split("\n", 1)
        assert args == ("--channel john-madden --kind digest-failed --title "
                        "SFFL: digest failed --severity critical")
        assert body.startswith("A fantasy digest failed, so nothing checked")
        assert "may not have gone out" in r.stderr
    assert r.returncode == 1            # the alert's own


def test_a_failure_alert_that_hangs_everywhere_does_not_hold_the_job(job):
    _exe(job.tmp / ".worktrees/jarvis-release/bin/job-alert",
         "#!/bin/bash\nexec sleep 60\n")
    t0 = time.time()
    r = job("run_alert.sh", "sunday", ALERTS="none:1", LAST="hang",
            SFFL_LAST_RESORT_TIMEOUT_S="1")
    assert time.time() - t0 < 20
    assert any(c.startswith("sffl.cli collect") for c in r.calls)


# --- a digest that could not leave the mini ---------------------------------

def test_a_digest_that_could_not_leave_is_made_again_until_it_does(job):
    r = job("run_alert.sh", "sunday", ALERTS="not-sent:1 not-sent:1 sent:0")
    assert len(r.alerts) == 3 and r.last == []
    assert r.returncode == 0
    # The injury file of the first try is kept; every try is dated.
    assert sum("injuries-fetch" in c for c in r.calls) == 1
    assert len(re.findall(r"run_alert sunday \(live\) started \d", r.stdout)) == 3


def test_it_gives_up_after_three_more_and_says_so_in_the_log(job):
    r = job("run_alert.sh", "sunday", NO_FEED="1",
            ALERTS="not-sent:1 not-sent:1 not-sent:1 not-sent:1")
    assert len(r.alerts) == 4 and r.last == [] and r.returncode == 1
    assert "never left the mini" in r.stderr
    assert sum("injuries-fetch" in c for c in r.calls) == 4


def test_no_try_starts_later_than_half_an_hour_in(job):
    r = job("run_alert.sh", "sunday", ALERTS="not-sent:1",
            SFFL_RESEND_WAITS_S="1801")
    assert len(r.alerts) == 1


def test_a_try_that_crashes_is_said(job):
    r = job("run_alert.sh", "sunday", ALERTS="not-sent:1 none:1")
    assert len(r.alerts) == 2 and len(r.last) == 1


def test_the_real_waits_and_limits_end_before_a_kickoff():
    text = open(os.path.join(OPS, "run_alert.sh")).read()
    waits = re.search(r'SFFL_RESEND_WAITS_S:-([\d ]+)\}', text).group(1)
    assert sum(int(w) for w in waits.split()) <= 1800
    tue, rest = re.search(r"ALERT_LIMIT_S=(\d+); else ALERT_LIMIT_S=(\d+)",
                          text).groups()
    # A kickoff is at least 45 minutes after its digest starts; the fetch
    # before the alert has 5 of them.
    assert int(tue) == 1800 and int(rest) + 300 < 45 * 60


# --- what the alert says became of its digest -------------------------------

def _live(alert_env, monkeypatch, tmp_path, ntfy=True):  # noqa: F811
    path = tmp_path / "outcome"
    monkeypatch.setattr("sffl.notify.send", lambda *a, **k: ntfy)
    monkeypatch.setattr("sffl.notify.send_discord", lambda *a, **k: False)
    code = cli.main(["alert", "--kind", "friday", "--week", "1",
                     "--out-dir", str(tmp_path / "out"),
                     "--outcome", str(path)])
    return code, path.read_text() if path.exists() else None


@pytest.mark.parametrize("answer,ntfy,said", [
    (JobAlert(True, True, None, True), False, "sent\n"),
    (JobAlert(False, True, None, True), False, "sent\n"),    # Discord took it
    (JobAlert(False, True, None), True, "sent\n"),
    (JobAlert(False, True, None), False, "not sent\n"),
])
def test_the_outcome_is_whether_any_channel_took_it(
        alert_env, monkeypatch, tmp_path, answer, ntfy, said):  # noqa: F811
    monkeypatch.setattr("sffl.notify.job_alert", lambda *a, **k: answer)
    assert _live(alert_env, monkeypatch, tmp_path, ntfy)[1] == said


def test_a_digest_that_reports_a_failure_counts_as_sent(
        alert_env, monkeypatch, tmp_path):  # noqa: F811
    alert_env.fail_capture(CaptureError("CBS is down"))
    assert _live(alert_env, monkeypatch, tmp_path) == (1, "sent\n")


def test_a_crash_leaves_no_outcome_not_even_an_old_one(
        alert_env, monkeypatch, tmp_path):  # noqa: F811
    (tmp_path / "outcome").write_text("sent\n")
    alert_env.fail_capture(KeyError("nobody foresaw this"))
    with pytest.raises(KeyError):
        _live(alert_env, monkeypatch, tmp_path)
    assert not (tmp_path / "outcome").exists()


def test_a_dry_run_leaves_no_outcome(alert_env, capsys, tmp_path):  # noqa: F811
    alert_env.run(capsys, "--outcome", str(tmp_path / "outcome"))
    assert not (tmp_path / "outcome").exists()


def test_an_outcome_that_cannot_be_written_costs_nothing(
        alert_env, monkeypatch, tmp_path, capsys):  # noqa: F811
    monkeypatch.setattr("sffl.notify.send", lambda *a, **k: True)
    cli.main(["alert", "--kind", "friday", "--week", "1", "--out-dir",
              str(tmp_path), "--outcome", str(tmp_path / "no" / "such")])
    assert "outcome could not be written" in capsys.readouterr().err


# --- the words --------------------------------------------------------------

def test_the_exact_words():
    assert last_resort.words("sunday", "crashed") == (
        "SFFL Sunday: digest failed",
        "The Sunday digest failed, so nothing checked your lineup. Don't go "
        "by an older digest: players may have been ruled out since. Check "
        "your lineup on CBS before the next kickoff.\n\nIt stopped on an "
        "error nobody foresaw. It is not tried again. The job's log has the "
        "cause, for John.", "critical")
    title, body, _ = last_resort.words("sunday", "hung", "Saturday")
    assert title == "SFFL Saturday game day: digest failed"
    assert "The Saturday game-day digest failed" in body and "stuck" in body
    title, body, severity = last_resort.words("tuesday", "crashed")
    assert "Claims run tonight" in body and severity == "warning"
    assert "There may be no Saturday game-day digest" in last_resort.words(
        "sunday", "unsure", "Saturday")[1]


@pytest.mark.parametrize("ntfy,code", [(True, 0), (False, 1)])
def test_the_last_resort_says_whether_anything_took_it(monkeypatch, ntfy, code):
    seen = []
    monkeypatch.setattr(notify, "job_alert", lambda kind, title, body, **k: (
        seen.append((kind, k["severity"])) or JobAlert(False, True, None)))
    monkeypatch.setattr(notify, "topic_from_keychain", lambda: "stub-topic")
    monkeypatch.setattr(notify, "send", lambda *a, **k: ntfy)
    assert last_resort.main(["--kind", "friday", "--why", "hung"]) == code
    assert seen == [("digest-failed", "critical")]


def test_the_last_resort_needs_nothing_that_can_break_the_digest():
    code = ("import sys; sys.path.insert(0, sys.argv[1]); "
            "import sffl.last_resort, sffl.notify; "
            "print(sorted(m for m in sys.modules if m.startswith('sffl')))")
    out = subprocess.run(
        [sys.executable, "-I", "-B", "-c", code, os.path.join(HERE, "..", "src")],
        capture_output=True, text=True, timeout=60).stdout
    assert out.strip() == str(["sffl", "sffl.last_resort", "sffl.notify",
                               "sffl.shims"])


def test_a_keychain_that_never_answers_is_a_failure_not_a_hang(
        monkeypatch, tmp_path):
    _exe(tmp_path / "security", "#!/bin/bash\necho SECRET\nexec sleep 60\n")
    monkeypatch.setenv("PATH", str(tmp_path) + ":/usr/bin:/bin")
    monkeypatch.setattr(notify, "KEYCHAIN_TIMEOUT_S", 1)
    with pytest.raises(RuntimeError) as exc:
        notify.topic_from_keychain()
    assert "no answer in 1 s" in str(exc.value)
    assert "SECRET" not in repr(exc.value) and exc.value.__suppress_context__


# --- a real crash, from the script to the alert -----------------------------

LAST = r'''
import json, os, sys
sys.path.insert(0, json.load(open(os.environ["RIG"]))["src"])
from sffl import last_resort, notify
def send(*a, **k):
    raise AssertionError("the real ntfy was tried")
notify.send = send
notify.topic_from_keychain = lambda *a: "stub-topic"
sys.exit(last_resort.main(sys.argv[1:]))
'''


def test_a_real_crash_reaches_jeff(home, tmp_path):  # noqa: F811
    shutil.copy(os.path.join(OPS, "digest_failed.sh"), str(home.root / "ops"))
    (tmp_path / "last.py").write_text(LAST)
    py = home.root / ".venv" / "bin" / "python"
    py.write_text(py.read_text().replace(
        "#!/bin/bash\n", '#!/bin/bash\nif [ "$3" = sffl.last_resort ]; then '
        'shift 3; exec "$RIG_PY" -I -B "%s" "$@"; fi\n'
        % (tmp_path / "last.py"), 1))
    os.remove(str(home.root / "calibration" / "2025.yaml"))
    r = home("run_alert.sh", "friday")
    assert "FileNotFoundError" in r.stderr and r.returncode == 1
    sent = (home.home / "alerts.log").read_text()
    assert sent.count("--channel ") == 1
    assert "--kind digest-failed --title SFFL Friday: digest failed" in sent
    assert "nothing checked your lineup" in sent
    assert "2025.yaml" not in sent and "http" not in sent
