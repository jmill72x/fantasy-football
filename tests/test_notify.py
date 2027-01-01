import http.client
import json
import os
import subprocess
import sys
import time

import pytest

from sffl import notify

# Read at import, before tests/conftest.py points every test away from them.
REAL_DISCORD_POSTER = notify.DISCORD_POSTER
REAL_JOB_ALERT = notify.JOB_ALERT


def test_dry_run_sends_nothing_and_reports_it():
    assert notify.send("topic", "t", "body", dry_run=True) is False


def test_an_empty_topic_raises_rather_than_posting_nowhere():
    with pytest.raises(ValueError):
        notify.send("", "t", "body")


def test_an_empty_body_raises():
    # A push with no body is worse than none: it looks like the job ran.
    with pytest.raises(ValueError):
        notify.send("topic", "t", "   ")


def test_a_missing_keychain_entry_names_the_command_that_creates_it():
    with pytest.raises(RuntimeError) as exc:
        notify.topic_from_keychain("sffl-alert-does-not-exist-%s" % id(object()))
    assert "security add-generic-password" in str(exc.value)


def test_a_topic_with_a_space_is_refused():
    # NTFY_URL % topic interpolates straight into a URL path - a space
    # breaks the request rather than being silently swallowed.
    with pytest.raises(ValueError):
        notify.send("sffl notis", "t", "body")


def test_a_topic_with_a_slash_is_refused():
    # Worse than a space: a `/` would silently change the URL's TARGET
    # rather than merely malforming the request.
    with pytest.raises(ValueError):
        notify.send("sffl/notis", "t", "body")


def test_a_topic_of_only_letters_digits_underscore_and_hyphen_is_accepted():
    # Not a network assertion - dry_run=True never reaches urlopen. This
    # only proves the shape guard does not reject a legitimate topic.
    assert notify.send("sffl-alert-topic_9", "t", "body", dry_run=True) is False


def test_an_invalid_topic_error_never_echoes_the_offending_value():
    # The topic is a secret - anyone holding it can push to this user's
    # phone - and this exception can land in a launchd log file, which is a
    # place a secret must never reach. A distinctive sentinel makes an
    # accidental leak impossible to miss.
    sentinel = "SENTINEL-XYZ123 leak-check"
    with pytest.raises(ValueError) as exc:
        notify.send(sentinel, "t", "body")
    assert "SENTINEL-XYZ123" not in str(exc.value)


# --- I3: a locked keychain is not a missing entry --------------------------

class _FakeProc(object):
    def __init__(self, returncode, stderr):
        self.returncode = returncode
        self._stderr = stderr

    def communicate(self, timeout=None):
        return b"", self._stderr


def _stub_security(monkeypatch, returncode, stderr):
    monkeypatch.setattr(
        notify.subprocess, "Popen",
        lambda *a, **k: _FakeProc(returncode, stderr))


def test_a_missing_entry_suggests_the_runbook_command_with_the_U_flag(
        monkeypatch):
    # Without -U, `security` refuses to overwrite an existing item and
    # reports "already exists" - the reader then believes they set a new
    # topic while the OLD one is still in the Keychain. That mistake is
    # already recorded in this project's runbook as having happened.
    _stub_security(monkeypatch, 44,
                   b"security: SecKeychainSearchCopyNext: The specified item "
                   b"could not be found in the keychain.")
    with pytest.raises(RuntimeError) as exc:
        notify.topic_from_keychain("sffl-alert-test")
    msg = str(exc.value)
    assert "no Keychain entry" in msg
    assert "security add-generic-password" in msg
    assert "-U" in msg


def test_a_locked_keychain_is_not_reported_as_a_missing_entry(monkeypatch):
    # The whole finding: this failure used to be diagnosed as "no Keychain
    # entry" with a command to CREATE one - the wrong fix, confidently
    # given, for an entry that is present and fine.
    _stub_security(monkeypatch, 51,
                   b"security: SecKeychainItemCopyContent: User interaction "
                   b"is not allowed.")
    with pytest.raises(RuntimeError) as exc:
        notify.topic_from_keychain("sffl-alert-test")
    msg = str(exc.value)
    assert "no Keychain entry" not in msg
    assert "do not re-create it" in msg.lower()
    assert "unlock-keychain" in msg
    assert "User interaction is not allowed" in msg


def test_an_unrecognized_failure_reports_securitys_own_message(monkeypatch):
    # Discarding stderr is what made every failure look like the same one.
    _stub_security(monkeypatch, 1, b"security: something nobody predicted")
    with pytest.raises(RuntimeError) as exc:
        notify.topic_from_keychain("sffl-alert-test")
    msg = str(exc.value)
    assert "something nobody predicted" in msg
    assert "NOT necessarily a missing entry" in msg
    assert "-U" in msg


def test_the_keychain_value_is_never_echoed_into_an_error(monkeypatch):
    # stdout is where `security` writes the topic. Even if a failing call
    # somehow produced one, no branch may put it in the message.
    sentinel = b"SENTINEL-TOPIC-9F2A"

    class _LeakyProc(object):
        returncode = 1

        def communicate(self, timeout=None):
            return sentinel, b"security: some failure"

    monkeypatch.setattr(notify.subprocess, "Popen",
                        lambda *a, **k: _LeakyProc())
    with pytest.raises(RuntimeError) as exc:
        notify.topic_from_keychain("sffl-alert-test")
    assert "SENTINEL-TOPIC-9F2A" not in str(exc.value)


def test_a_missing_security_binary_is_not_a_missing_entry(monkeypatch):
    def boom(*a, **k):
        raise OSError(2, "No such file or directory")

    monkeypatch.setattr(notify.subprocess, "Popen", boom)
    with pytest.raises(RuntimeError) as exc:
        notify.topic_from_keychain("sffl-alert-test")
    assert "PATH problem" in str(exc.value)
    assert "no Keychain entry" not in str(exc.value)


# ---------------------------------------------------------- tap-to-claim links
#
# Jeff's waiver targets get a link each, in the Feed and in Discord, opening
# CBS with the add already staged, so a claim can be made from the phone.

_LEAGUE = "https://stripesfantasyfootballleague.football.cbssports.com/x"


def test_only_a_league_url_is_offered():
    # A link is a thing Jeff TAPS on his phone. An attacker-chosen URL here is
    # a phishing link delivered by his own tooling.
    assert notify._allowed_actions(
        [("ADD Foo", _LEAGUE), ("Click", "https://evil.example.com/phish")]
    ) == [("ADD Foo", _LEAGUE)]
    assert notify._allowed_actions(None) == []


def test_at_most_three_links_are_offered():
    assert len(notify._allowed_actions(
        [("A%d" % i, _LEAGUE) for i in range(6)])) == notify.MAX_ACTIONS == 3


# ------------------------------------------------------------- Discord feed
#
# Each alert also goes to #john-madden through the Jarvis toolkit's poster.
# Every test hands `send_discord` a fake runner and a fake poster path: the
# real poster reads a webhook URL from the Keychain and posts to Discord,
# and no test may do either.

_FAKE_POSTER = "/fake/jarvis/bin/discord-post"
_CLAIM_URL = ("https://stripesfantasyfootballleague.football.cbssports.com"
              "/stats/stats-main?default_add=RB:1")


class _FakeRunner(object):
    """Stands in for `subprocess.run`, recording each poster invocation."""

    def __init__(self, returncode=0, raises=None):
        self.returncode = returncode
        self.raises = raises
        self.calls = []

    def __call__(self, argv, **kwargs):
        self.calls.append((argv, kwargs))
        if self.raises is not None:
            raise self.raises
        return subprocess.CompletedProcess(argv, self.returncode)


def test_discord_poster_is_the_pinned_release_copy():
    # The launchd jobs run this poster, so it must be the release worktree,
    # never the jarvis main checkout, where an uncommitted edit would run
    # inside the jobs (Jeff, 2026-12-02).
    home = os.path.expanduser("~")
    assert REAL_DISCORD_POSTER == os.path.join(
        home, "Projects", ".worktrees", "jarvis-release", "bin",
        "discord-post")
    assert "/Projects/jarvis/" not in REAL_DISCORD_POSTER
    # The default is what `send_discord` uses when no `poster=` is passed.
    run = _FakeRunner()
    notify.send_discord("SFFL Tuesday", "body", dry_run=True, runner=run)
    (argv, _kwargs), = run.calls
    assert argv[0] == notify.DISCORD_POSTER


def test_send_discord_dry_run_passes_flag():
    # The poster is TOLD it is a dry run rather than skipped, so a dry run
    # still proves it exists and accepts the body - it runs every input
    # check, but never reads the Keychain and never sends.
    run = _FakeRunner()
    assert notify.send_discord("SFFL Tuesday", "body", dry_run=True,
                               runner=run, poster=_FAKE_POSTER) is False
    (argv, kwargs), = run.calls
    assert argv == [_FAKE_POSTER, "--agent", "john-madden",
                    "--title", "SFFL Tuesday", "--dry-run"]
    # Neither stream is captured: the poster's one value-free line ("dry
    # run: N message(s)", or why it refused) belongs in the alert's log.
    for key in ("stdout", "stderr", "capture_output"):
        assert key not in kwargs, key
    # Only a real run omits the flag, and only a real run reports a post.
    assert notify.send_discord("SFFL Tuesday", "body", runner=run,
                               poster=_FAKE_POSTER) is True
    assert run.calls[1][0] == argv[:-1]


def test_send_discord_drops_non_league_actions():
    # The same rule as the Feed's links, through the same filter: a link in
    # the alert is a thing Jeff taps, so only the league's own https pages
    # are offered. The off-site link and the plain-http one both vanish.
    run = _FakeRunner()
    notify.send_discord(
        "SFFL Tuesday", "WAIVER TARGETS • Foo",
        actions=[("Click", "https://evil.example.com/phish"),
                 ("ADD Foo", _CLAIM_URL),
                 ("Plain", "http://stripesfantasyfootballleague.football."
                           "cbssports.com/x")],
        runner=run, poster=_FAKE_POSTER)
    stdin = run.calls[0][1]["input"]
    # Bytes, encoded here as UTF-8: launchd sets no LANG, so a text-mode
    # pipe would encode with whatever the locale happened to be.
    assert isinstance(stdin, bytes)
    assert stdin.decode("utf-8") == (
        "WAIVER TARGETS • Foo\n\nADD Foo: " + _CLAIM_URL)


def test_send_discord_strips_line_breaks_from_labels():
    # Labels are built from CBS player names - remote data. A line break in
    # one would forge an extra line in the Discord post, reading as an
    # instruction of its own. The poster turns a lone "\r" into a line break
    # as well, so both are stripped.
    run = _FakeRunner()
    notify.send_discord("SFFL Tuesday", "body",
                        actions=[("ADD Foo\nDROP Bar", _CLAIM_URL),
                                 ("ADD Baz\rDROP Qux", _CLAIM_URL)],
                        runner=run, poster=_FAKE_POSTER)
    assert run.calls[0][1]["input"].decode("utf-8") == (
        "body\n\nADD FooDROP Bar: %s\nADD BazDROP Qux: %s"
        % (_CLAIM_URL, _CLAIM_URL))


def test_send_discord_refuses_a_blank_body_even_with_links():
    # The poster refuses an empty body itself, but the claim links make its
    # stdin non-empty, so a blank digest would post the links alone - a post
    # that looks like the job ran. Refused before the poster is ever run,
    # on a dry run as well as a real one.
    run = _FakeRunner()
    for blank, dry_run in (("", False), ("  \n\t", True)):
        with pytest.raises(ValueError) as exc:
            notify.send_discord("SFFL Tuesday", blank, dry_run=dry_run,
                                actions=[("ADD Foo", _CLAIM_URL)],
                                runner=run, poster=_FAKE_POSTER)
        assert "empty alert body" in str(exc.value)
    assert run.calls == []


class _BufferedStdout(object):
    """Stands in for sys.stdout as launchd leaves it - a file Python
    buffers - recording whether everything written to it was flushed."""

    def __init__(self):
        self.flushed = True

    def write(self, text):
        self.flushed = False
        return len(text)

    def flush(self):
        self.flushed = True


def test_send_discord_flushes_stdout_before_the_poster_runs(monkeypatch):
    # The poster writes straight to the stdout it inherits. Under launchd
    # that is a log file Python buffers, so without a flush first the
    # poster's line would land in the log ahead of the digest printed
    # before it.
    out = _BufferedStdout()
    monkeypatch.setattr(sys, "stdout", out)
    print("the digest")
    flushed_when_run = []

    def runner(argv, **kwargs):
        flushed_when_run.append(out.flushed)
        return subprocess.CompletedProcess(argv, 0)

    notify.send_discord("SFFL Tuesday", "the digest", runner=runner,
                        poster=_FAKE_POSTER)
    assert flushed_when_run == [True], (
        "the poster ran with the digest still in stdout's buffer")


def test_send_discord_error_hides_body():
    # These messages land in the alert's launchd log. One reason the poster
    # refuses a body is that it looks like it holds a secret, so an error
    # quoting the body would print exactly what was refused. A distinctive
    # sentinel makes a leak impossible to miss.
    sentinel = "SENTINEL-BODY-7Q4 leak-check"
    with pytest.raises(RuntimeError) as exited:
        notify.send_discord("SFFL Tuesday", sentinel,
                            runner=_FakeRunner(returncode=2),
                            poster=_FAKE_POSTER)
    no_poster = _FakeRunner(raises=FileNotFoundError(
        2, "No such file or directory", _FAKE_POSTER))
    with pytest.raises(RuntimeError) as missing:
        notify.send_discord("SFFL Tuesday", sentinel, runner=no_poster,
                            poster=_FAKE_POSTER)
    assert str(exited.value) == "discord-post exited 2"
    assert str(missing.value) == (
        "jarvis discord-post not found at %s" % _FAKE_POSTER)
    # Raised `from None`: if it ever escapes, the log gets one traceback,
    # not the FileNotFoundError's as well.
    assert missing.value.__suppress_context__
    for exc in (exited, missing):
        assert "SENTINEL-BODY-7Q4" not in str(exc.value)


# ------------------------------------------------------- JarvisOS, then ntfy
#
# The stub is a real program, started the real way, because what matters here
# is how a child process ends: its exit code, a crash, a hang, no such file.
# Nothing in it can reach JarvisOS, ntfy or Discord.

_ACTIONS = [("ADD Foo", _CLAIM_URL), ("Click", "https://evil.example.com/x")]
_CLAIM_LINE = "ADD Foo: " + _CLAIM_URL


def _told():
    return _answer(send_ntfy=False, reached=True, devices=2,
                   discord="off", feed="kept")


def _answer(**found):
    base = {"send_ntfy": True, "reached": False, "devices": 0,
            "discord": "not tried", "feed": "not tried", "why": "stub"}
    return json.dumps(dict(base, **found))


class _Leg(object):
    """Stands in for one of ntfy and Discord inside `deliver`."""

    def __init__(self, raises=None):
        self.calls, self.raises = [], raises

    def __call__(self, *args, **kwargs):
        self.calls.append((args, kwargs))
        if self.raises:
            raise self.raises
        return True


@pytest.fixture
def legs(monkeypatch):
    ntfy, discord = _Leg(), _Leg()
    monkeypatch.setattr(notify, "topic_from_keychain", lambda: "stub-topic")
    monkeypatch.setattr(notify, "send", ntfy)
    monkeypatch.setattr(notify, "send_discord", discord)
    return ntfy, discord


@pytest.fixture
def command(tmp_path, monkeypatch):
    """command(code, line) installs a stub job-alert that keeps its argv and
    stdin, prints `line` and exits `code`. `tail` replaces the exit."""
    def install(code=0, line="", tail=None):
        path = tmp_path / "job-alert"
        path.write_text(
            "#!/bin/bash\nprintf '%s\\n' \"$@\" > \"{0}/argv\"\n"
            "cat > \"{0}/stdin\"\ncat <<'LINE'\n{1}\nLINE\n{2}\n".format(
                tmp_path, line, tail or "exit %d" % code))
        path.chmod(0o755)
        monkeypatch.setattr(notify, "JOB_ALERT", str(path))
    install.dir = tmp_path
    return install


def _deliver(**kw):
    return notify.deliver("tuesday", "SFFL Tuesday", "the digest • here",
                          actions=_ACTIONS, **kw)


def test_the_job_alert_command_is_the_pinned_release_copy():
    assert REAL_JOB_ALERT == os.path.expanduser(
        "~/Projects/.worktrees/jarvis-release/bin/job-alert")


def test_no_test_can_reach_a_real_command_by_forgetting_a_stub(monkeypatch):
    # Both Jarvis commands left unstubbed, on a live (not dry) delivery.
    monkeypatch.setattr(notify, "topic_from_keychain", lambda: "stub-topic")
    monkeypatch.setattr(notify, "send", _Leg())
    assert notify.deliver("sunday", "t", "b") == [
        "job-alert not found at /nonexistent/job-alert",
        "discord: jarvis discord-post not found at /nonexistent/discord-post"]


@pytest.mark.parametrize("code,found,printed", [
    (1, dict(discord="off"), True),                  # the push reached nobody
    (1, dict(discord="off", reached=True), False),   # critical: it landed
    (1, dict(discord="posted"), False),              # Discord on: none tried
    (1, dict(discord="failed"), False),
    (0, dict(discord="off", reached=True, send_ntfy=False), False),
])
def test_a_push_that_reached_no_device_has_its_own_log_line(
        legs, command, capsys, code, found, printed):
    ntfy, _ = legs
    command(code, _answer(**found))
    problems = _deliver()
    lines = capsys.readouterr().out.splitlines()
    assert ("[JarvisOS reached no device]" in lines) is printed
    if printed:
        assert problems == []        # ntfy covered it; the run is not a failure
        assert len(ntfy.calls) == 1


def test_exit_0_sends_nothing_else(legs, command, capsys):
    ntfy, discord = legs
    command(0, _told())
    assert _deliver() == []
    assert ntfy.calls == [] and discord.calls == []
    out = capsys.readouterr().out
    assert '"devices": 2' in out        # its line is in the log
    assert "no ntfy" in out


def test_what_the_command_is_given(legs, command):
    command(0, _told())
    _deliver(severity="critical")
    assert (command.dir / "argv").read_text().splitlines() == [
        "--channel", "john-madden", "--kind", "tuesday",
        "--title", "SFFL Tuesday", "--severity", "critical"]
    body = (command.dir / "stdin").read_text(encoding="utf-8")
    assert body.startswith("the digest • here\n\n")
    # The claim link alone on its line; the off-league one is dropped.
    assert _CLAIM_LINE in body.splitlines()
    assert "evil.example.com" not in body
    assert body.splitlines()[-1].startswith("Sent 20")


def test_two_events_with_the_same_words_are_two_alerts(
        legs, command, monkeypatch):
    # The command pushes the same kind, title and body once in ten minutes.
    command(0, _told())
    bodies = []
    for when in ("2026-12-20 11:45:20 EST", "2026-12-20 11:45:21 EST"):
        monkeypatch.setattr(notify, "_run_stamp", lambda when=when: when)
        _deliver()
        bodies.append((command.dir / "stdin").read_text(encoding="utf-8"))
    assert bodies[0] != bodies[1]


@pytest.mark.parametrize("discord_word", ["posted", "off"])
def test_exit_1_sends_the_fixed_ntfy_and_no_second_discord_post(
        legs, command, discord_word):
    # "posted" is every alert until the Discord switch; "off" is one no
    # device took, or a critical one. Neither is a failure of this run.
    ntfy, discord = legs
    command(1, _answer(discord=discord_word))
    assert _deliver() == []
    (args, kwargs), = ntfy.calls
    assert args == (
        "stub-topic", "SFFL Tuesday",
        "Your waiver digest is ready. JarvisOS may not have reached your phone. "
        "All of it is in the log on the mini.")
    assert kwargs == {"dry_run": False}
    assert discord.calls == []


def test_a_discord_post_the_command_lost_is_a_problem_but_not_retried(
        legs, command):
    ntfy, discord = legs
    command(1, _answer(discord="failed"))
    assert _deliver() == ["its Discord post failed"]
    assert len(ntfy.calls) == 1 and discord.calls == []


def test_the_ntfy_says_when_jarvisos_reached_the_phone_too(legs, command):
    # A critical alert goes both ways for now.
    command(1, _answer(discord="off", reached=True))
    _deliver(severity="critical")
    assert "JarvisOS sent it to your phone too." in legs[0].calls[0][0][2]


_LOG = "All of it is in the log on the mini."


@pytest.mark.parametrize("code,found,where", [
    (1, dict(discord="off", feed="kept"), "All of it is in the Feed in JarvisOS."),
    (1, dict(discord="off", feed="cut"),
     "The start of it is in the Feed in JarvisOS, and all of it is in the log "
     "on the mini."),
    (1, dict(discord="off", feed="lost"), _LOG),
    (1, dict(discord="posted", feed="unknown"), _LOG),
    (1, dict(discord="off", feed=["kept"]), _LOG),
    # Not an answer to go by: the log is the one place it surely is.
    (0, dict(discord="off", feed="kept"), _LOG),
    (2, dict(feed="kept"), _LOG),
])
@pytest.mark.parametrize("reached", [True, False])
def test_the_ntfy_says_where_the_whole_text_is(legs, command, code, found,
                                               where, reached):
    command(code, _answer(reached=reached, **found))
    _deliver(severity="critical")
    assert legs[0].calls[0][0][2].endswith("phone%s. %s" % (
        " too" if reached else "", where))


def test_without_an_answer_the_ntfy_names_the_log(legs):
    _deliver()                              # no such command
    assert legs[0].calls[0][0][2].endswith(
        "JarvisOS may not have reached your phone. " + _LOG)


_KINDS = ["tuesday", "friday", "sunday", "lineup-fix", "digest-failed",
          "collect-failed", "season-sweep", "cbs-signed-out"]


@pytest.mark.parametrize("kind", _KINDS + ["a-new-one"])
@pytest.mark.parametrize("reached", [True, False])
def test_the_ntfy_never_holds_the_alerts_own_text(kind, reached):
    title, body = notify.fallback_words(kind, "SENTINEL-4C https://x.test/a",
                                        reached)
    assert title.startswith("SFFL") and "log on the mini" in body
    assert "SENTINEL" not in title + body
    assert "http" not in title + body and "www." not in title + body
    (title + body).encode("ascii")          # the title is an HTTP header
    assert (kind in notify._FALLBACK) is (kind != "a-new-one")


@pytest.mark.parametrize("title,kept", [
    ("SFFL Friday", True),
    ("SFFL Saturday game day", True),
    ("SFFL Sunday: digest failed", True),
    ("SFFL Thursday game day: digest failed", True),
    ("SFFL Friday https://x.test", False),
    ("SFFL Friday\n", False),
    ("SFFL Friday: Madeup Player is out", False),
])
def test_the_ntfy_names_the_digest_by_its_own_title(title, kept):
    # These two kinds replace the day's own, so only the title says which.
    for kind in ("lineup-fix", "digest-failed"):
        assert (notify.fallback_words(kind, title)[0] == title) is kept


def test_what_reaches_ntfy_has_no_link_and_no_button(monkeypatch):
    # The whole way to the request itself. No command, so ntfy must go.
    asked = []

    class Answer(object):
        def read(self):
            return b""

    monkeypatch.setattr(notify, "topic_from_keychain", lambda: "stub-topic")
    monkeypatch.setattr(notify, "send_discord", _Leg())
    monkeypatch.setattr(notify.urllib.request, "urlopen",
                        lambda req, timeout: asked.append(req) or Answer())
    _deliver()
    req, = asked
    assert sorted(req.headers) == ["Priority", "Title"]
    assert req.headers["Title"] == "SFFL Tuesday"
    assert b"http" not in req.data and b"the digest" not in req.data


def test_a_blank_alert_sends_no_ntfy(legs):
    assert notify.deliver("sunday", "SFFL Sunday", " \n")[1] == (
        "ntfy: empty alert body - there is nothing to read")
    assert legs[0].calls == []


_NOT_SURE = "job-alert exited 0 but did not say ntfy can stay home"


@pytest.mark.parametrize("code,line,why", [
    # Exit 0 is believed only with an answer that says send_ntfy is false.
    (0, "", "job-alert exited 0 with no answer"),
    (0, "ok", "job-alert exited 0 with no answer"),
    (0, _answer(discord="off", reached=True), _NOT_SURE),
    (0, _answer(send_ntfy=0), _NOT_SURE),           # false, not merely falsy
    (0, _answer(send_ntfy=None), _NOT_SURE),
    (0, '{"why": "no send_ntfy at all"}', _NOT_SURE),
    # Nested so deep that json.loads raises RecursionError.
    (0, "[" * 100000, "job-alert step failed"),
    (1, "", "job-alert exited 1 with no answer"),   # Python died on start
    (1, "Traceback, not JSON", "job-alert exited 1 with no answer"),
    (1, "[1]", "job-alert exited 1 with no answer"),
    (1, _answer(discord="unknown"), "job-alert exited 1"),
    (2, "", "job-alert exited 2 with no answer"),   # a bad option
    (2, _answer(), "job-alert exited 2"),           # an empty body
    (3, _answer(), "job-alert exited 3"),           # a dry run nobody asked for
    (127, "", "job-alert exited 127 with no answer"),
])
def test_any_other_ending_sends_ntfy_and_discord_and_is_a_problem(
        legs, command, code, line, why):
    ntfy, discord = legs
    command(code, line)
    assert _deliver() == [why]
    assert len(ntfy.calls) == 1
    (args, kwargs), = discord.calls
    assert args == ("SFFL Tuesday", "the digest • here")
    assert kwargs["actions"] == _ACTIONS


def test_a_command_killed_by_a_signal_sends_ntfy_and_discord(legs, command):
    ntfy, discord = legs
    command(tail="kill -KILL $$")
    assert _deliver() == ["job-alert exited -9 with no answer"]
    assert len(ntfy.calls) == 1 and len(discord.calls) == 1


def test_a_missing_command_sends_ntfy_and_discord(legs):
    # The suite's own default path does not exist (tests/conftest.py).
    ntfy, discord = legs
    assert _deliver() == ["job-alert not found at /nonexistent/job-alert"]
    assert len(ntfy.calls) == 1 and len(discord.calls) == 1


def test_a_command_that_cannot_be_started_sends_ntfy_and_discord(
        legs, command):
    ntfy, discord = legs
    command(0)
    (command.dir / "job-alert").chmod(0o644)
    assert _deliver() == ["job-alert could not run (PermissionError)"]
    assert len(ntfy.calls) == 1 and len(discord.calls) == 1


def test_a_command_that_hangs_is_stopped_and_sends_ntfy_and_discord(
        legs, command, monkeypatch):
    ntfy, discord = legs
    # `exec`, so the sleep IS the command and dies with it. It has already
    # printed a good answer, which a timeout must not believe.
    command(line=_answer(send_ntfy=False, discord="off"), tail="exec sleep 60")
    monkeypatch.setattr(notify.job_alert, "__defaults__", tuple(
        1 if d == notify.JOB_ALERT_TIMEOUT_S else d
        for d in notify.job_alert.__defaults__))
    began = time.monotonic()
    assert _deliver() == ["job-alert gave no answer in 1 s"]
    assert time.monotonic() - began < 20
    assert len(ntfy.calls) == 1 and len(discord.calls) == 1


def test_the_command_gets_120_seconds():
    seen = {}

    def runner(argv, **kw):
        seen.update(kw)
        return subprocess.CompletedProcess(argv, 0, _told().encode("utf-8"))

    assert notify.job_alert("friday", "t", "b", runner=runner).told is True
    assert seen["timeout"] == 120


@pytest.mark.parametrize("code,problems", [
    (3, []), (0, ["job-alert exited 0"]), (2, ["job-alert exited 2"])])
def test_a_dry_run_passes_the_flag_and_never_counts_as_told(
        legs, command, code, problems):
    ntfy, discord = legs
    command(code, _answer())
    assert _deliver(dry_run=True) == problems
    assert (command.dir / "argv").read_text().splitlines()[-1] == "--dry-run"
    assert ntfy.calls[0][1]["dry_run"] is True
    assert [kw["dry_run"] for _, kw in discord.calls] == [True] * len(problems)


def test_a_failed_ntfy_does_not_stop_the_discord_fallback(
        legs, monkeypatch, capsys):
    # `urlopen(...).read()` can raise http.client errors that are NOT
    # OSErrors - a response cut short is `IncompleteRead`.
    _, discord = legs
    monkeypatch.setattr(notify, "send",
                        _Leg(http.client.IncompleteRead(b"partial")))
    problems = _deliver()
    assert len(problems) == 2 and problems[1].startswith("ntfy: ")
    assert "[DELIVERY FAILED] IncompleteRead" in capsys.readouterr().out
    assert len(discord.calls) == 1


def test_a_failed_discord_fallback_is_a_problem(legs, monkeypatch, capsys):
    monkeypatch.setattr(notify, "send_discord",
                        _Leg(RuntimeError("discord-post exited 2")))
    assert _deliver()[-1] == "discord: discord-post exited 2"
    assert "[DISCORD DELIVERY FAILED]" in capsys.readouterr().out


def test_a_blank_body_never_reaches_the_command(legs, command):
    command(0, _told())
    for blank in ("", " \n\t"):
        answer = notify.job_alert("sunday", "t", blank, actions=_ACTIONS)
        assert answer == notify.JobAlert(False, False, "empty alert body")
    assert not (command.dir / "argv").exists()


def test_job_alert_errors_never_quote_the_body(legs):
    # A lone surrogate cannot be encoded, and that error's own text would
    # quote the string around it.
    answer = notify.job_alert("sunday", "t", "SENTINEL-4C \ud800")
    assert answer == notify.JobAlert(
        False, False, "job-alert could not run (UnicodeEncodeError)")


@pytest.mark.parametrize("code,found,ntfy_down,sent", [
    (0, dict(discord="off", reached=True, send_ntfy=False), True, True),
    (1, dict(discord="off", reached=True), True, True),    # critical: a push
    (1, dict(discord="posted"), True, True),
    (1, dict(discord="off"), True, False),                 # only in the Feed
    (1, dict(discord="failed"), True, False),
    (1, dict(discord="off"), False, True),
])
def test_on_sent_is_called_when_a_channel_took_it(legs, command, code, found,
                                                  ntfy_down, sent):
    if ntfy_down:
        legs[0].raises = OSError("no route to host")
    command(code, _answer(**found))
    seen = []
    _deliver(on_sent=lambda: seen.append(1))
    assert bool(seen) == sent


def test_on_sent_is_called_for_discord_alone_and_never_on_a_dry_run(
        legs, command, monkeypatch):
    legs[0].raises = OSError("no route to host")
    seen = []
    command(2)                              # refused: Discord is tried here
    _deliver(on_sent=lambda: seen.append(1))
    assert seen == [1]
    command(3, _answer(discord="posted", reached=True))
    legs[1].raises = OSError("x")
    _deliver(on_sent=lambda: seen.append(2), dry_run=True)
    assert seen == [1]
    # Not even when the command's step says a channel took it.
    monkeypatch.setattr(notify, "job_alert", lambda *a, **k: notify.JobAlert(
        True, True, None, True))
    _deliver(on_sent=lambda: seen.append(3), dry_run=True)
    assert seen == [1]
