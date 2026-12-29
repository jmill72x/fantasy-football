"""Fantasy's own line on the JarvisOS Overview (board e06aac0a).

After an alert job has done its work, one small file goes into a folder the
Control Room reads: `{"v":1,"area":"Fantasy football","at":<ms>,
"goodForHours":<n>,"lines":[{"text":"...","to":"chat"}]}`, one to three lines
of at most 100 plain characters. `to` is "chat" on a line that needs Jeff, and
absent otherwise. The contract is "Build 53" in the jarvis designs folder.

- The Control Room makes the folder. Until it exists nothing here does
  anything, and nothing says so.
- Nothing here may fail or hold up an alert. `after_alert` and
  `after_login_check` run after the sends, and turn any problem into one log
  line.
- A line holds what the job already knew: the week, whether CBS has eight
  starters who will play, Jeff's own record off his team page, and the season's
  dates. Never a ranking, a projection or another manager. It can name one of
  Jeff's own starters who won't play.
- `goodForHours` runs to an hour past the next job that writes, so a missed
  job's line shows as old.

CBS prints the record, not the results. A win is the record going from one
week's games to the next, so the last records are kept in `STATE`
(gitignored). Without the week before, the line gives the record alone.
"""

import collections
import datetime
import fcntl
import json
import math
import os
import re
import stat

from sffl import gameday

AREA = "Fantasy football"
# Read when a call is made, so tests can point both elsewhere.
FOLDER = os.path.expanduser("~/.local/state/jarvis-os/outside")
STATE = "data/cache/outside-line.json"
NAME = "fantasy-football.json"

MAX_LINES = 3
MAX_CHARS = 100
MAX_BYTES = 4096
MAX_STATE_BYTES = 64 * 1024
_PLAIN = re.compile(r"[ -~]+\Z")
# The projections page's name cell can hold any text, so only what looks like a
# player's name is shown: no markup, no link. Two letters after a dot is a web
# address ("x.test"), never "A.J." or "St. Brown".
_NAME = re.compile(r"(?!.*\.[A-Za-z]{2})[A-Za-z0-9][A-Za-z0-9 .'-]{0,29}\Z")
_RECORD = re.compile(r"^\((\d+) ?- ?(\d+) ?- ?(\d+)\)\s*$", re.M)

# The login check's own time (ops/com.sffl.cbs-login.plist): a sign-out line
# is written again each morning until it is fixed.
LOGIN_CHECK = datetime.time(9, 0)

# A resting job's line holds for longer than the jobs are ever apart (Sunday
# noon to Tuesday's 16:45).
REST_HOURS = 72

Line = collections.namedtuple("Line", "text to")


def _now():
    """This moment. One seam, so a test can say when it is."""
    return datetime.datetime.now()


# --- what the lines say (pure) ----------------------------------------------

def record(page):
    """(won, lost, tied) from the header of a saved team page, or None."""
    header = page.split("\nYEAR", 1)[0]
    found = _RECORD.findall(header)
    return tuple(int(n) for n in found[0]) if len(found) == 1 else None


def outcome(before, after):
    """"Won", "Lost" or "Tied": the one game between two records, or None."""
    if not before or not after:
        return None
    steps = tuple(b - a for a, b in zip(before, after))
    return {(1, 0, 0): "Won", (0, 1, 0): "Lost",
            (0, 0, 1): "Tied"}.get(steps)


def season_ends(week1, last_week):
    """The Tuesday that closes the league's last week, or None."""
    if week1 is None or not last_week:
        return None
    return week1 + datetime.timedelta(days=7 * int(last_week) - 1)


def _day(date):
    return "%s, %s %d" % (date.strftime("%a"), date.strftime("%b"), date.day)


def _record_words(rec):
    return "%d-%d%s" % (rec[0], rec[1], "-%d" % rec[2] if rec[2] else "")


def _fits(text):
    return len(text) <= MAX_CHARS and bool(_PLAIN.match(text))


def _starters(names, one, many):
    """"<name> <one>" for a single starter, "<n> starters <many>" for more. A
    name that does not look like one is only counted."""
    if len(names) == 1:
        return "%s %s" % (names[0] if _NAME.match(names[0]) else "1 starter",
                          one)
    return "%d starters %s" % (len(names), many)


def _status(week, tuesday, signed_out, unread, unchecked, starters_set, out,
            bye, changes):
    """(line, urgent, settled) about the lineup for `week`."""
    head = "Week %d: " % week
    if signed_out:
        return Line(head + "CBS signed us out, so the lineup is not checked. "
                    "Sign in on the Mac mini.", "chat"), True, False
    if unread:
        return Line(head + "the lineup could not be checked. The digest in "
                    "the Feed says why.", "chat"), True, False
    short = max(0, starters_set[1] - starters_set[0])
    if short or out or bye:
        # On a Tuesday the lineup is normally unset, and nothing is late yet
        # (as in `alert.push_kind`).
        lead = head + ("lineup not set yet. " if tuesday
                       else "the lineup needs you. ")
        parts = []
        if short:
            parts.append("%d starting slot%s open"
                         % (short, " is" if short == 1 else "s are"))
        if out:
            parts.append(_starters(out, "won't play", "won't play"))
        if bye:
            parts.append(_starters(bye, "is on a bye", "are on a bye"))
        text = lead + " and ".join(parts) + "."
        if len(parts) > 2 or not _fits(text):
            # Too long, or everything at once: the count alone.
            n = short + len(out) + len(bye)
            text = lead + "%d starting spot%s need%s a player." % (
                n, "" if n == 1 else "s", "s" if n == 1 else "")
        return Line(text, None if tuesday else "chat"), not tuesday, False
    if unchecked:
        return Line(head + "the lineup could not be fully checked. The "
                    "digest says why.",
                    None if tuesday else "chat"), not tuesday, False
    if changes:
        return Line(head + "lineup set. The digest suggests %d change%s."
                    % (changes, "" if changes == 1 else "s"),
                    None), False, False
    return Line(head + "lineup set.", None), False, True


def lines_for(today, tuesday, week, played, season, week1, last_week, rec,
              before, **lineup):
    """The one to three lines, the most pressing first.

    `week` is the week the lineup is for, `played` the last week whose games
    are over, `rec` the record now and `before` the record one game earlier.
    `lineup` goes to `_status`.
    """
    ends = season_ends(week1, last_week)
    if week1 is not None and week1.year != season:
        raise ValueError("the week-1 date is not the league profile's season")
    if week1 is not None and today < week1:
        return [Line("The %d season starts %s." % (season, _day(week1)), None)]

    # A record counts only when it holds exactly the games played so far: a
    # playoff game the commissioner has not entered would shift every result.
    if rec is not None and sum(rec) != played:
        late, rec = sum(rec) < played, None
    else:
        late = False
    word = outcome(before, rec)

    if ends is not None and today >= ends:
        over = "The %d season is over." % season
        nxt = " Next up: the %d draft." % (season + 1)
        if today == ends and word:
            return [Line("%s week %d and finished %s."
                         % (word, played, _record_words(rec)), None),
                    Line(over + nxt, None)]
        if rec:
            over += " You finished %s." % _record_words(rec)
        return [Line(over + nxt, None)]

    status, urgent, settled = _status(week, tuesday, **lineup)
    end = "The season ends %s." % _day(ends) if ends else ""
    if end and settled:
        status, end = Line("%s %s" % (status.text, end), None), ""
    result = None
    if rec and played:
        result = Line("%sThe record is %s." % (
            "%s week %d. " % (word, played) if word else "",
            _record_words(rec)), None)
    elif late and tuesday:
        result = Line("Week %d's result is not on CBS yet." % played, None)
    lines = [status, result] if urgent or not tuesday else [result, status]
    if end:
        lines.append(Line(end, None))
    return [line for line in lines if line]


# --- the file ---------------------------------------------------------------

def hours_until(then, now):
    """Whole hours from `now` to an hour past `then`: the next job needs a few
    minutes. By the clock's own seconds, so a night the clocks change counts
    right."""
    return max(1, int(math.ceil(
        (then.timestamp() - now.timestamp()) / 3600.0 + 1)))


def payload(lines, now, good_for):
    """The file's bytes. Raises ValueError rather than break the contract: the
    Control Room leaves a wrong file out whole."""
    if not 1 <= len(lines) <= MAX_LINES:
        raise ValueError("%d lines" % len(lines))
    for n, line in enumerate(lines, 1):
        if len(line.text) > MAX_CHARS:
            raise ValueError("line %d has %d characters" % (n, len(line.text)))
        if not _PLAIN.match(line.text):
            raise ValueError("line %d is not plain text" % n)
    data = json.dumps(
        {"v": 1, "area": AREA, "at": int(now.timestamp() * 1000),
         "goodForHours": good_for,
         "lines": [{"text": x.text, "to": x.to} if x.to else {"text": x.text}
                   for x in lines]}).encode("ascii")
    if len(data) > MAX_BYTES:
        raise ValueError("%d bytes" % len(data))
    return data


def _put(folder_fd, name, data):
    """Write `name` whole or not at all: a temporary file beside it, then a
    rename. Mode 0600."""
    temp = ".%s.tmp" % name
    try:
        os.unlink(temp, dir_fd=folder_fd)     # one a killed job left behind
    except FileNotFoundError:
        pass
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                 0o600, dir_fd=folder_fd)
    try:
        with os.fdopen(fd, "wb") as fh:
            os.fchmod(fh.fileno(), 0o600)
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())             # a full disk says so here
        os.rename(temp, name, src_dir_fd=folder_fd, dst_dir_fd=folder_fd)
    except BaseException:
        try:
            os.unlink(temp, dir_fd=folder_fd)
        except OSError:
            pass                              # the reason below matters more
        raise


def write(lines, now, good_for):
    """Leave the file in `FOLDER`, which must be a real folder of this user's
    own. Everything goes through the one opened folder, so nothing can swap it
    for a link halfway."""
    data = payload(lines, now, good_for)
    folder = os.open(FOLDER, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        info = os.fstat(folder)
        if info.st_uid != os.getuid():
            raise PermissionError("the folder belongs to someone else")
        if info.st_mode & 0o022:
            raise PermissionError("others can write to the folder")
        # Two jobs at once would share the temporary file. The second gives up.
        fcntl.flock(folder, fcntl.LOCK_EX | fcntl.LOCK_NB)
        _put(folder, NAME, data)
    finally:
        os.close(folder)


# --- what is remembered between jobs ----------------------------------------

def read_json(path):
    """What a small file of ours holds; raises when it isn't one. Never waits:
    a named pipe in its place would hold up the job."""
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NONBLOCK
                           | os.O_NOFOLLOW), "rb") as fh:
        info = os.fstat(fh.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size >= MAX_STATE_BYTES:
            raise ValueError("not a small plain file")
        return json.loads(fh.read(MAX_STATE_BYTES))


def write_json(path, value):
    """Replace a small file of ours whole, making its folder if need be."""
    parent = os.path.dirname(path)
    os.makedirs(parent, exist_ok=True)
    folder = os.open(parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        _put(folder, os.path.basename(path), json.dumps(value).encode())
    finally:
        os.close(folder)


def _load_state():
    """The saved state, or {} when there is none or it can't be trusted."""
    try:
        state = read_json(STATE)
        records = state["records"]
        if not all(len(r) == 3 and all(type(n) is int for n in r)
                   for r in records.values()):
            return {}
        return state
    except (OSError, ValueError, KeyError, TypeError, AttributeError,
            RecursionError):
        return {}


def _save_state(state):
    """Keep `state`. The line is already out, so a failure here is its own
    log line and costs only the next run's "Won" or "Lost"."""
    try:
        write_json(STATE, state)
    except Exception as exc:
        _log("record not kept", exc)


# --- the three ways in ------------------------------------------------------

def _log(what, exc=None):
    """One line in the job's log; a log that can't be written is no matter."""
    if exc is not None:
        words = getattr(exc, "strerror", None) or str(exc)
        what += " (%s: %s)" % (type(exc).__name__,
                               " ".join(words.split())[:120])
    try:
        print("[JarvisOS Overview line %s]" % what)
    except Exception:
        pass


def _guarded(step):
    """Run `step`, which returns True when it wrote. Any problem is one log
    line, and never the caller's."""
    try:
        if os.path.lexists(FOLDER) and step():
            _log("written")
    except Exception as exc:
        _log("not written", exc)


def after_alert(dry_run, kind, week, played, league, week1, roster_path,
                changes, **lineup):
    """Leave the line for a digest that has just gone out. Never raises.

    `changes` is a function: how many starters the digest suggests. `lineup`
    is what `_status` needs besides. `week1` None (a run by hand without it)
    leaves the season's dates out.
    """
    if dry_run:
        return

    def step():
        now = _now()
        page = ""
        if roster_path is not None:
            with open(roster_path) as fh:
                page = fh.read()
        rec = record(page)
        state = _load_state()
        if state.get("season") != league.season:
            state = {"season": league.season, "records": {}}
        records = state["records"]
        if rec is not None:
            records[str(sum(rec))] = list(rec)
        ends = season_ends(week1, league.last_week)
        over = ends is not None and now.date() >= ends
        if over:
            # CBS may drop or roll the page over; the last record stands.
            played_now = league.last_week
            rec = records.get(str(played_now)) or rec
        else:
            played_now = played
        lines = lines_for(
            now.date(), kind == "tuesday", week, played_now, league.season,
            week1, league.last_week, tuple(rec) if rec else None,
            records.get(str(played_now - 1)), changes=changes(), **lineup)

        shown = gameday.page_week(page)
        games = (gameday.kickoffs(page)
                 if shown and shown[1] == week else [])
        # Tuesday's page already shows the coming week, which starts tomorrow.
        start = (datetime.datetime.combine(
            now.date() + datetime.timedelta(days=1), datetime.time())
            if now.weekday() == 1 and kind == "tuesday" else now)
        write(lines, now, hours_until(gameday.next_digest(games, start), now))
        state.update(signed_out=lineup["signed_out"],
                     ends=ends.isoformat() if ends else None)
        _save_state(state)
        return True

    _guarded(step)


def after_login_check(dry_run, signed_in, games):
    """Leave the line after the morning's login check. Never raises.

    `games` is a function: this week's kickoffs. Only a change is news: a
    sign-out, or the first sign-in after one. Every other morning the last
    digest's line stands, and after the season so does the quiet one.
    """
    if dry_run:
        return

    def step():
        now = _now()
        state = _load_state()
        ends = state.get("ends")
        if ends and now.date().isoformat() >= ends:
            return None
        if signed_in and not state.get("signed_out"):
            return None
        digest = gameday.next_digest(games(), now)
        when = "%s %s" % (digest.strftime("%a"), digest.strftime("%-I:%M %p"))
        until = digest
        if signed_in:
            lines = [Line("CBS is signed in again. The lineup is checked next "
                          "at %s." % when, None)]
        else:
            lines = [Line("CBS signed us out. Sign in on the Mac mini before "
                          "the next digest, %s." % when, "chat")]
            until = min(digest, datetime.datetime.combine(
                now.date() + datetime.timedelta(days=1), LOGIN_CHECK))
        if ends:
            lines.append(Line("The season ends %s." % _day(
                datetime.date.fromisoformat(ends)), None))
        write(lines, now, hours_until(until, now))
        state.setdefault("records", {})
        state["signed_out"] = not signed_in
        _save_state(state)
        return True

    _guarded(step)


def at_rest(dry_run, league, until, others_run):
    """Leave the line of a job that rests until `until` (sffl.offseason).
    Never raises, and says nothing in the log unless it fails: the resting run
    has its one line. `others_run`: the Tuesday and Friday jobs still work."""
    if dry_run:
        return

    def step():
        state = _load_state()
        rec = (state["records"].get(str(league.last_week))
               if state.get("season") == league.season else None)
        lines = [Line("The season is over. The jobs rest until %s."
                      % until.strftime("%B"), None)]
        if rec:
            lines.append(Line("You finished %s." % _record_words(rec), None))
        if others_run:
            lines.append(Line("Tuesday and Friday still run, until the "
                              "season's last numbers are in.", None))
        write(lines, _now(), REST_HOURS)

    _guarded(step)
