"""Send one alert to Jeff. THE ONLY MODULE THAT POSTS ANYWHERE.

`deliver` is the way in (since 2026-12-21): JarvisOS first, through the
Jarvis toolkit's `job-alert`, and ntfy whenever that does not exit 0.
Discord is the command's job now; `send_discord` stays for a command that
is missing or cannot run.

THE NTFY IS FIXED WORDS WITH NO LINK (since 2027-01-01, `fallback_words`).
ntfy.sh is somebody else's server, and none of Jeff's notifiers sends a link
there, so one that does is a forgery.

The topic is a secret - anyone holding it can push to Jeff's phone - so it
lives in the login Keychain and never in this public repo. `dry_run` is the
seam every ntfy test uses; nothing here is exercised against the network.

`PushNotification` IS DELIBERATELY NOT USED. It requires Remote Control to be
connected, and a launchd job at 4:45pm on a Friday cannot rely on that.

THE TOPIC IS INTERPOLATED STRAIGHT INTO A URL PATH (`NTFY_URL % topic`), so an
unvalidated topic is an injection surface even though the only person who can
ever WRITE the Keychain entry is Jeff himself: a stray space breaks the
request, and `/`, `?`, `#`, or `@` would silently change which URL gets hit.
`send()` validates the shape before it is ever used - see `_TOPIC_RE`. The
validation error NAMES THE PROBLEM ("contains a space") and NEVER THE VALUE:
this can land in a launchd log file, which is a place a secret must never
reach, so the offending topic is never echoed into the exception. The same
rule holds for `topic_from_keychain`, which reports `security`'s own stderr
verbatim: that stream carries diagnostics, never the stored value, which
`security` writes only to stdout and only on success.

DISCORD IS REACHED ONLY THROUGH THE JARVIS TOOLKIT'S POSTER (`DISCORD_POSTER`),
which reads #john-madden's webhook URL from the Keychain itself. That URL is
a secret too, and it never passes through this repo: `send_discord` hands the
poster a title and a body, never a URL. The poster's own output names neither
the URL nor the body, so it is left to reach the log, and the errors
`send_discord` raises carry only an exit status or the poster's path. Its
tests inject `runner` rather than lean on `dry_run`, because a Discord dry
run still runs the poster.
"""

import collections
import http.client
import json
import os
import re
import subprocess
import sys
import time
import urllib.request

from sffl.shims import child_env

LEAGUE_URL_PREFIX = (
    "https://stripesfantasyfootballleague.football.cbssports.com/")

NTFY_URL = "https://ntfy.sh/%s"
KEYCHAIN_ACCOUNT = "sffl-alert-ntfy-topic"
KEYCHAIN_TIMEOUT_S = 30

# What ntfy itself accepts in a topic name. Anything else either breaks the
# request (a space) or - worse - silently retargets it (a `/`, `?`, `#`, or
# `@` changes what the URL actually points at).
_TOPIC_RE = re.compile(r"^[A-Za-z0-9_-]+$")


# The exact command the runbook's first-time setup section gives, `-U` and
# all. Kept as one string so the two can be diffed by eye: a suggestion that
# drifts from the runbook sends the reader in a direction the runbook then
# contradicts.
_CREATE_CMD = ("security add-generic-password -a %s -s sffl "
               "-w <your-topic> -U")


def topic_from_keychain(account=KEYCHAIN_ACCOUNT):
    """The ntfy topic, read from the login Keychain.

    WHY `security`'s OWN MESSAGE IS CAPTURED AND REPORTED. This used to
    discard stderr (`stderr=subprocess.DEVNULL`) and report every failure as
    "no Keychain entry", suggesting a command to CREATE one. A LOCKED
    keychain and an SSH session with no window server both fail here too,
    and for both of those the suggested fix is wrong twice over: creating an
    entry is not what is needed, and the suggested command omitted `-U`,
    which is the exact mistake this project's runbook already records
    happening once - without it `security` refuses to overwrite an existing
    item and reports "the specified item already exists", leaving the OLD
    topic in place while the reader believes they just set a new one. A
    misdiagnosis with a confident fix attached is worse than a raw error.

    THE TOPIC CANNOT LEAK THROUGH THIS. `security` writes the value to
    STDOUT and only on success; stderr carries diagnostics only, and every
    branch below either raises before stdout is read or returns it to the
    caller. The value is never interpolated into any message here.
    """
    try:
        proc = subprocess.Popen(
            ["security", "find-generic-password", "-a", account, "-w"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            out, err = proc.communicate(timeout=KEYCHAIN_TIMEOUT_S)
        except subprocess.TimeoutExpired:
            # The one step of a delivery that had no limit of its own. `from
            # None`: the exception carries what `security` had printed.
            proc.kill()
            raise RuntimeError(
                "the Keychain gave no answer in %d s, so ntfy has no topic to "
                "send to" % KEYCHAIN_TIMEOUT_S) from None
    except OSError as exc:
        raise RuntimeError(
            "could not run `security` to read the Keychain: %s. It ships "
            "with macOS at /usr/bin/security; this is a PATH problem, not a "
            "missing entry." % exc)

    if proc.returncode == 0:
        return out.decode("utf-8").strip()

    detail = err.decode("utf-8", "replace").strip() or "no error output"
    lowered = detail.lower()

    if "could not be found" in lowered or "item cannot be found" in lowered:
        raise RuntimeError(
            "no Keychain entry for account %r. The ntfy topic is a secret "
            "and is never committed to this public repo. Create it once, at "
            "the machine (not over SSH), with:\n  %s\n(`security` said: %s)"
            % (account, _CREATE_CMD % account, detail))

    if "interaction is not allowed" in lowered or "user interaction" in lowered:
        raise RuntimeError(
            "the Keychain refused to release the entry for account %r "
            "because it could not prompt: the login keychain is locked, or "
            "this ran over SSH with no window server. THE ENTRY IS PROBABLY "
            "FINE - do not re-create it. Unlock it with `security "
            "unlock-keychain ~/Library/Keychains/login.keychain-db`, or run "
            "at the machine.\n(`security` said: %s)" % (account, detail))

    raise RuntimeError(
        "reading the Keychain entry for account %r failed with exit %d. "
        "This is NOT necessarily a missing entry - check the message before "
        "creating one, and note that re-creating it needs the `-U` flag "
        "(`%s`) or `security` will refuse and leave the old value in "
        "place.\n(`security` said: %s)"
        % (account, proc.returncode, _CREATE_CMD % account, detail))


# The Feed and Discord get at most three links, so callers must hand over the
# three that matter, already ranked, rather than everything they have.
MAX_ACTIONS = 3


# No space, line break, bracket or `|`: each could end the link, or the table
# cell it stands in.
_PLAIN_URL = re.compile(r"[A-Za-z0-9:/._?=&%+~-]+")


def allowed_actions(actions):
    """[(clean_label, url)] for the actions that may be offered at all.

    The Feed's and Discord's link lines both come from here, so the two
    channels can never disagree about what is safe to tap. URLs are accepted
    only when they point at the league host over https - an action is a
    thing Jeff taps on his phone, so an attacker-chosen URL here is a
    phishing link delivered by his own tooling. Labels are sanitised rather
    than trusted, because they are built from CBS player names, which are
    remote data: a line break would forge an extra line in the post. A label
    with nothing left after that is dropped, action and all. So is a URL
    that `_PLAIN_URL` refuses, since its end comes from a page too.
    """
    out = []
    for label, url in (actions or [])[:MAX_ACTIONS]:
        if (not url.startswith(LEAGUE_URL_PREFIX)
                or not _PLAIN_URL.fullmatch(url)):
            continue
        clean = "".join(ch for ch in str(label) if ch not in ",;\r\n").strip()
        if not clean:
            continue
        out.append((clean, url))
    return out


# The digests' own titles (`sffl.cli`, `sffl.last_resort`): they say which one
# it was, and hold no word from a page.
_DIGEST_TITLE = re.compile(
    r"SFFL (?:Tuesday|Friday|Sunday|"
    r"(?:Wednesday|Thursday|Friday|Saturday) game day)(?:: digest failed)?")

# --kind -> (the ntfy's title when the alert's own is not a digest's, its news).
_FALLBACK = {
    "tuesday": ("SFFL Tuesday", "Your waiver digest is ready."),
    "friday": ("SFFL Friday", "Your lineup digest is ready."),
    "sunday": ("SFFL Sunday", "Your game-day digest is ready."),
    "lineup-fix": ("SFFL lineup", "Your lineup needs a fix before kickoff."),
    "digest-failed": ("SFFL digest failed", "The digest failed or is missing "
                      "its advice. Check your team on CBS yourself."),
    "collect-failed": ("SFFL data", "Something went wrong with the fantasy "
                       "data copies. Nothing to do at once."),
    "season-sweep": ("SFFL season numbers",
                     "There is news of the season's last numbers."),
    "cbs-signed-out": ("SFFL: CBS is signed out",
                       "Sign in again before the next digest."),
}


def fallback_words(kind, title, reached=False, feed=None):
    """(title, body) of the ntfy: which alert, and where to read it.

    FIXED WORDS ONLY, never the alert's own text. Its title is kept only when
    it is one of the digests' own, letter for letter, because "lineup-fix" and
    "digest-failed" don't say which day's digest it was. `reached`: JarvisOS's
    push did land, and this is the second way a critical alert goes for now.
    `feed`: job-alert's own word for what its Feed holds. Anything but "kept"
    and "cut" means the log, which Jeff can't read on his phone.
    """
    own, news = _FALLBACK.get(kind, ("SFFL alert", "There is a new alert."))
    if _DIGEST_TITLE.fullmatch(title or ""):
        own = title
    how = ("JarvisOS sent it to your phone too." if reached
           else "JarvisOS may not have reached your phone.")
    where = {"kept": "All of it is in the Feed in JarvisOS.",
             "cut": "The start of it is in the Feed in JarvisOS, and all of "
                    "it is in the log on the mini.",
             }.get(feed, "All of it is in the log on the mini.")
    return own, "%s %s %s" % (news, how, where)


def send(topic, title, body, dry_run=False):
    """POST `body` to the topic. Returns True if a request was actually made.

    Validated here, not in `topic_from_keychain`, so the guard protects every
    caller regardless of where the topic came from. `deliver` gives it
    `fallback_words`, never an alert's own text.
    """
    if not topic:
        raise ValueError("empty ntfy topic - refusing to post nowhere")
    if not _TOPIC_RE.match(topic):
        # NEVER interpolate `topic` into this message - see the module
        # docstring. Name what's wrong, not what the value is.
        problem = ("contains a space" if " " in topic
                   else "contains a character outside [A-Za-z0-9_-]")
        raise ValueError(
            "invalid ntfy topic - %s. A valid ntfy topic uses only letters, "
            "digits, underscore, and hyphen (e.g. 'sffl-alerts-9f2a')."
            % problem)
    if not body or not body.strip():
        raise ValueError(
            "empty alert body - refusing to send. A push with no body looks "
            "like the job ran correctly, which is worse than no push at all")
    if dry_run:
        return False
    req = urllib.request.Request(
        NTFY_URL % topic, data=body.encode("utf-8"),
        headers={"Title": title, "Priority": "default"})
    urllib.request.urlopen(req, timeout=30).read()
    return True


# The Jarvis toolkit's poster: `discord-post --agent <slug> [--title T]
# [--dry-run]`, body on stdin. It exits 0 when it posted (or a dry run
# passed), 2 on a refusal or a configuration problem - an unknown feed, an
# empty or secret-shaped body, no webhook in the Keychain - and 3 when
# Discord or the network failed. It bounds its own network and Keychain
# calls, which is why nothing here adds a timeout of its own. "Not found"
# can also mean the poster IS there but its shebang interpreter is not:
# exec reports ENOENT for both, so that message names the poster's path
# either way - check its `#!` line before assuming the file is missing.
#
# THE PINNED RELEASE COPY, NOT THE JARVIS MAIN CHECKOUT: the launchd alert
# jobs run this, and `~/Projects/jarvis` is a dev checkout, so an uncommitted
# edit there would run inside them as Jeff. The release worktree moves only
# when Jarvis cuts a release (Jeff, 2026-12-02). Tests and callers override
# it per call with `poster=`. Read when a call is made, so the test suite can
# point every test away from the real one (tests/conftest.py).
DISCORD_POSTER = os.path.expanduser(
    "~/Projects/.worktrees/jarvis-release/bin/discord-post")


def send_discord(title, body, dry_run=False, actions=None,
                 runner=subprocess.run, poster=None):
    """Post `body` to #john-madden. Returns True if it was actually posted.

    A dry run still RUNS the poster, with `--dry-run`, rather than skipping
    it: the poster then makes the same input checks a real post does - the
    feed, the body, the secret scan - but never reads the Keychain or sends
    anything, so a rehearsal proves the body would be accepted. It returns
    False.

    `actions` are [(label, url)]. Each becomes a `<label>: <url>` line after
    a blank line, which Discord renders as a tappable link, vetted by
    `allowed_actions` as the Feed's are.

    THE BODY GOES ON STDIN AS UTF-8 BYTES, not text: launchd sets no LANG,
    so a text-mode pipe would encode with whatever the locale happened to
    be. NEITHER OUTPUT STREAM IS CAPTURED: the poster prints one line - how
    many messages it posted, or why it would not - naming neither the
    webhook URL nor the body, and that line belongs in this run's log.

    Raises ValueError for a blank body, before the poster is run. Raises
    RuntimeError when the poster is missing or exits non-zero, carrying
    only its path or its exit status - NEVER THE BODY. One reason the
    poster refuses a body is that it looks like it holds a secret, and an
    error quoting the body would print exactly that text wherever the error
    is shown. Any other OSError from starting the poster propagates.
    """
    # Refused HERE, not left to the poster: the poster does refuse an empty
    # body, but the claim links appended below make its stdin non-empty, so
    # a blank digest would post its links alone.
    if not body or not body.strip():
        raise ValueError(
            "empty alert body - refusing to post to Discord. A post with no "
            "body looks like the job ran correctly, which is worse than no "
            "post at all")
    if poster is None:
        poster = DISCORD_POSTER
    argv = [poster, "--agent", "john-madden", "--title", title]
    if dry_run:
        argv.append("--dry-run")
    text = _with_links(body, actions)
    # Flushed first: the poster writes straight to this process's stdout,
    # which under launchd is a log file Python buffers - unflushed, the
    # poster's line would land in the log ahead of the digest it reports on.
    sys.stdout.flush()
    try:
        # xcrun_nocache=1 (sffl.shims): the poster starts with
        # #!/usr/bin/python3, an xcrun shim whose lookup cache an agent could
        # rewrite.
        proc = runner(argv, input=text.encode("utf-8"), env=child_env())
    except FileNotFoundError:
        raise RuntimeError(
            "jarvis discord-post not found at %s" % poster) from None
    if proc.returncode != 0:
        raise RuntimeError("discord-post exited %d" % proc.returncode)
    return not dry_run


# JARVISOS IS THE FIRST CHANNEL (Jeff, 2026-12-21, board 3ca52078). The Jarvis
# toolkit's `job-alert --channel john-madden --kind K [--title T]
# [--severity S] [--dry-run]`, body on stdin, puts the whole alert in the Feed
# and pushes a FIXED title, picked by --kind, to Jeff's devices. Its exit code
# answers one question: does ntfy still have to go? Only 0 means no
# (docs/job-alerts.md in the jarvis repo), and here only together with its
# answer, one JSON line of fixed words, never the alert's own text. Until Jeff switches Discord off it posts
# to #john-madden itself and exits 1, which is why `deliver` does not.
#
# The pinned release copy, and read when a call is made, both for
# DISCORD_POSTER's reasons above.
JOB_ALERT = os.path.expanduser(
    "~/Projects/.worktrees/jarvis-release/bin/job-alert")
JOB_ALERT_TIMEOUT_S = 120

# `told`: JarvisOS has it all and a device took the push - send nothing more.
# `discord_done`: the command dealt with #john-madden, so posting there again
# would only double it. `problem`: why the command, or its Discord post,
# failed, or None. "Send your ntfy" on its own is an answer, not a problem.
# `left`: Discord or a device took it, so it is off the mini, whatever ntfy does.
# `reached`: a device took the push. `feed`: what the Feed holds, in the
# command's word, or None when its answer was not one to go by.
JobAlert = collections.namedtuple(
    "JobAlert", "told discord_done problem left reached feed",
    defaults=(False, False, None))

# The JSON line's `discord` values that mean the command got as far as the
# Discord step and settled it. "failed" is one: `discord-post` is the same code,
# so a second try here would fail the same way or post half of it twice.
_DISCORD_SETTLED = ("posted", "off", "failed")


def _job_answer(stdout):
    """The command's JSON line as a dict, or {} when it printed none."""
    try:
        found = json.loads(stdout.decode("utf-8").strip().splitlines()[-1])
    except (AttributeError, IndexError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}


def _with_links(body, actions):
    """`body`, then a `<label>: <url>` line per allowed action.

    Neither the Feed nor Discord has buttons; both turn a bare URL on its
    own line into a tappable link.
    """
    links = allowed_actions(actions)
    if not links:
        return body
    return body + "\n\n" + "\n".join("%s: %s" % link for link in links)


def _run_stamp():
    """This moment, to the second, e.g. "2026-12-20 11:45:20 EST"."""
    return time.strftime("%Y-%m-%d %H:%M:%S %Z").strip()


def job_alert(kind, title, body, severity="warning", actions=None,
              dry_run=False, runner=subprocess.run, command=None,
              timeout=JOB_ALERT_TIMEOUT_S, feed=None):
    """Hand one alert to JarvisOS. Returns a `JobAlert`. Starting the command
    never raises; `deliver` covers whatever else could.

    `told` NEEDS BOTH: exit 0 AND an answer whose `send_ntfy` is exactly
    false. An exit 0 without that is a command that is not what we think it
    is, and believing it would lose the alert on every channel. A missing
    command, a crash, a timeout, a refusal (2) or a dry run (3) all mean
    "send ntfy".

    `feed` is the same alert as the Feed's own Markdown, with its links where
    they belong (`sffl.feed_text`); given one, it goes out instead of `body`
    and `actions`.

    THE BODY ENDS WITH THE TIME IT WAS SENT. The command takes the same kind,
    title and body within ten minutes for one alert and pushes it once, so two
    real events that happen to read the same need something that differs.

    `discord_done` IS READ FROM THE JSON LINE, NOT THE EXIT CODE. A Python
    program that dies on start also exits 1, which is the code for "posted to
    Discord, now send your ntfy"; only the line tells the two apart. No line,
    and the caller posts to Discord itself. After a timeout that can double a
    post, which is the safe way to be wrong.

    `problem` never holds the title or the body: it lands in the log, like
    every error in this module.
    """
    if not body or not body.strip():
        # Refused here for the reason `send_discord` gives: with claim links
        # and a time appended, a blank digest would no longer look empty.
        return JobAlert(False, False, "empty alert body")
    argv = [JOB_ALERT if command is None else command,
            "--channel", "john-madden", "--kind", kind,
            "--title", title, "--severity", severity]
    if dry_run:
        argv.append("--dry-run")
    try:
        text = "%s\n\nSent %s" % (feed or _with_links(body, actions),
                                  _run_stamp())
        # The digest printed so far goes to the log before the command's own
        # stderr lines do. Only stdout is captured, to read the JSON line.
        sys.stdout.flush()
        proc = runner(argv, input=text.encode("utf-8"),
                      stdout=subprocess.PIPE, env=child_env(),
                      timeout=timeout)
    except FileNotFoundError:
        return JobAlert(False, False, "job-alert not found at %s" % argv[0])
    except subprocess.TimeoutExpired:
        return JobAlert(False, False, "job-alert gave no answer in %d s"
                        % timeout)
    except Exception as exc:  # the ntfy must go, whatever this was
        # The class alone: an encoding error's own text quotes the body.
        return JobAlert(False, False, "job-alert could not run (%s)"
                        % type(exc).__name__)
    found = _job_answer(proc.stdout)
    if found:
        print("[job-alert] %s" % json.dumps(found, sort_keys=True))
    code = proc.returncode
    if dry_run:
        # 3 is a passed rehearsal; anything else says the real one would fail.
        return JobAlert(False, code == 3,
                        None if code == 3 else "job-alert exited %d" % code)
    if code == 0 and found.get("send_ntfy") is False:
        return JobAlert(True, True, None, True, True)
    discord = found.get("discord")
    reached = found.get("reached") is True
    left = discord == "posted" or reached
    if code == 1 and discord == "off" and not reached:
        # A push was due and no device took it. Its own line in the log, so
        # the runs that ntfy saved can be counted before ntfy is retired.
        # Not printed while Discord is on: no push is even tried then.
        print("\n[JarvisOS reached no device]")
    if code == 1 and discord in _DISCORD_SETTLED:
        return JobAlert(False, True, "its Discord post failed"
                        if discord == "failed" else None, left, reached,
                        str(found.get("feed")))
    return JobAlert(False, False, "job-alert exited %d%s" % (
        code, " with no answer" if not found
        else " but did not say ntfy can stay home" if code == 0 else ""), left,
        reached)


def deliver(kind, title, body, severity="warning", actions=None,
            dry_run=False, on_sent=None, feed=None):
    """Send one alert to Jeff: JarvisOS first, ntfy unless that worked.

    Returns the list of delivery problems, empty when there were none, and
    prints a line for each step. THE ONE PLACE THE ORDER LIVES, for the
    digests and for a failed collection alike:

    1. `job_alert`. Told: done, and neither ntfy nor Discord is touched.
    2. Otherwise ntfy: fixed words that name the alert (`fallback_words`).
    3. And #john-madden, only when the command did not deal with it.

    Each step's failure is caught and none skips the next. A problem makes
    the caller exit non-zero even when another channel got through, as a
    Discord failure always has: a broken command that ntfy keeps covering for
    would otherwise never show. The command merely asking for the ntfy (the
    everyday answer while Discord is on, and for every critical alert until
    Jeff ends that) is not a problem.

    `feed` is the alert as JarvisOS should show it (`job_alert`). Discord gets
    `body`, since it draws no tables.

    `on_sent()` is called when a channel takes the alert, at once, so a later
    channel that hangs can't hide it. Never on a dry run. Not called at all
    means that the alert did not leave the mini.
    """
    problems = []
    on_sent = on_sent or (lambda: None)
    try:
        job = job_alert(kind, title, body, severity=severity, actions=actions,
                        dry_run=dry_run, feed=feed)
    except Exception:
        # Anything `job_alert` did not foresee, such as an answer nested so
        # deep that reading it raises RecursionError.
        job = JobAlert(False, False, "job-alert step failed")
    if job.problem:
        print("\n[JOB ALERT FAILED] %s" % job.problem)
        problems.append(job.problem)
    if (job.told or job.left) and not dry_run:
        on_sent()
    if job.told:
        print("\n[JarvisOS has it and a device took the push - no ntfy]")
        return problems

    # The topic is read only here, after the digest is composed and printed:
    # a correct alert that could not be pushed is still readable in the log.
    #
    # Caught rather than left as a traceback, which in a launchd log is a
    # puzzle and would also skip the Discord post. RuntimeError is the
    # Keychain (its message names the fix); ValueError a bad topic or body;
    # OSError covers `urllib.error.URLError`; HTTPException is ntfy.sh's
    # answer cut short or garbled, which is NOT an OSError.
    try:
        if not body or not body.strip():
            raise ValueError("empty alert body - there is nothing to read")
        words = fallback_words(kind, title, job.reached, job.feed)
        sent = send(topic_from_keychain(), *words, dry_run=dry_run)
        if sent:
            on_sent()
        print("\n[%s]" % ("sent" if sent else "dry run - nothing sent"))
    except (RuntimeError, ValueError, OSError,
            http.client.HTTPException) as exc:
        print("\n[DELIVERY FAILED] %s" % exc)
        problems.append("ntfy: %s" % exc)

    if job.discord_done:
        return problems
    try:
        sent = send_discord(title, body, dry_run=dry_run, actions=actions)
        if sent:
            on_sent()
        print("\n[%s]" % ("discord sent" if sent
                          else "discord dry run - nothing sent"))
    except (RuntimeError, ValueError, OSError) as exc:
        print("\n[DISCORD DELIVERY FAILED] %s" % exc)
        problems.append("discord: %s" % exc)
    return problems
