"""When a game day needs a digest of its own, and the words of the CBS
sign-out alert. PURE: no I/O, no network, no clock (the caller passes `now`).

THE SCHEDULE. This repo holds no NFL schedule. CBS's team page does the job:
it prints every rostered player's kickoff ("Fri 1:00pm EST"), so the page the
last alert saved says when Jeff's own games start, moved games included, with
nothing to keep up by hand. A game with none of his players in it is not seen,
and does not need a lineup.

THE RULE (board 16e1b6e7). The regular digests (Tuesday and Friday 16:45,
Sunday 11:45) come before the usual games: Thursday night, Sunday afternoon,
Monday night. A holiday or Saturday game can start before the day's digest, or
on a day with none, so from Wednesday to Saturday every kickoff of his that no
regular digest of that day precedes gets an extra one. It goes out at the last
of `SLOTS` that leaves `LEAD` before that kickoff: the slots sit 75 minutes
ahead of the NFL's usual 13:00, 16:30 and 20:00 starts, just after the
inactives. Kickoffs with the same slot (16:05 and 16:25) are one window and
share a digest, so a day gets one per window with a player of his in it (board
4e4ff354; until 2026-12-31 only the day's first).

Left out on purpose: a Thursday with night games only, which is every week's
game and Tuesday's digest covers it (on Thanksgiving the night game is a window
like the others), and Sunday, whose one digest is the 11:45 one: a player in a
Sunday-morning, late-afternoon or night game, or on Monday, gets no digest of
his own. The game-day job doesn't run on those days.

Times are the Mac's own, which is Eastern, like CBS's.

LOCKS (board 13979830). The same kickoffs say who can't be moved any more:
CBS locks a player five minutes before his own game, and one whose team has
played stays locked, for the lineup and for adds and drops, until the week is
over (the league's /rules page). `read_locks` works that out per NFL team.

PICKUPS (board 05240972). A free agent is worth a claim only if he clears
before his own game. The team page can't say that for a game Jeff has nobody
in, but CBS's own tag on the player does, for all 32 teams: `Locks.in_time`.
What neither can say is unknown, and unknown is never "not started".
"""

import datetime
import re
from collections import namedtuple

WED, THU, FRI, SAT = 2, 3, 4, 5
DAY_NAMES = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday",
             "Saturday", "Sunday")

# weekday -> the regular digest's time (ops/com.sffl.alert.*.plist).
DIGESTS = {1: datetime.time(16, 45), FRI: datetime.time(16, 45),
           6: datetime.time(11, 45)}

# When the game-day job looks. Its LaunchAgent must fire at exactly these.
SLOTS = (datetime.time(11, 45), datetime.time(15, 15), datetime.time(18, 45))
LEAD = datetime.timedelta(minutes=45)
# How late a slot may still act. No longer than LEAD, so never past kickoff.
GRACE = datetime.timedelta(minutes=45)

_THURSDAY_NIGHT = datetime.time(17, 0)
_ANY_DAY = datetime.date(2000, 1, 1)      # a time needs a date to subtract from

# The team page shows the coming week by Tuesday 16:45 (checked on every
# archived page), and its bare weekdays mean nothing without their week.
_PAGE_TURNS = datetime.time(16, 0)

_WEEK = re.compile(r"^YEAR\s*\n\s*(\d{4})\s*\n\s*WEEK\s*\n\s*(\d{1,2})\s*$",
                   re.M)
_KICKOFF = re.compile(
    r"^\s*(Mon|Tue|Wed|Thu|Fri|Sat|Sun)[a-z]* (\d{1,2}):(\d\d) ?([ap])m "
    r"E[SD]T\s*$", re.M | re.I)

Kickoff = namedtuple("Kickoff", "weekday time")

# How long before his kickoff CBS locks a player (/rules, "Lineup Deadline").
LOCK = datetime.timedelta(minutes=5)
BYE = "BYE"


_CLEARS = re.compile(r"^W \((\d{1,2})/(\d{1,2})\)$")


def _tag_date(tag, today):
    """The date in CBS's tag ("W (12/30)"), or None. It has no year; the one
    nearest to `today` is meant."""
    m = _CLEARS.match(tag.strip())
    if not m:
        return None
    try:
        days = [datetime.date(today.year + n, int(m.group(1)), int(m.group(2)))
                for n in (-1, 0, 1)]
    except ValueError:
        return None
    return min(days, key=lambda d: abs((d - today).days))


def clear_date(tag, today):
    """The day a free agent clears waivers, from CBS's own tag ("W (12/30)").

    None when the tag has no readable date, or one that isn't after `today`: a
    page from before the last claims run says nothing about the next one.
    """
    day = _tag_date(tag, today)
    return day if day and day > today else None


def clear_date_passed(tag, today):
    """Whether the tag has a date that isn't after `today`, so its page may be
    from before the last claims run."""
    day = _tag_date(tag, today)
    return day is not None and day <= today


class Locks(namedtuple("Locks", "times now start problem")):
    """Which NFL teams' players are locked at `now`.

    `times` is {team: its kickoff as a datetime, or BYE}; a team that is not
    in it is unknown. `start` is the week's Wednesday, or None when the week
    has no date; before it nobody can be locked. `problem` is why no kickoff at
    all could be told, or None. `now` is None when the clock can't be used, and
    then there is always a `problem`.
    """

    __slots__ = ()

    @property
    def begun(self):
        """False only when it is certain that no game has been played."""
        return self.start is None or self.now >= self.start

    def locked(self, team):
        """True, False, or None for "can't tell"."""
        if not self.begun:
            return False
        at = self.times.get(team)
        if self.problem or at is None:
            return None
        return at != BYE and self.now >= at - LOCK

    def in_time(self, team, tag):
        """Can a free agent on `team` still play for Jeff this week? True,
        False, or None for "can't tell". `tag` is CBS's availability cell.

        CBS holds a claim until after the player's game, and its tag says so:
        once his game comes before the next claims run, he clears on the
        Wednesday after the week. (On the 29 days archived by 2026-12-26 that
        held for all 23,303 rows of teams whose kickoff was known.) So the tag
        covers all 32 teams, where the team page has only the games Jeff has a
        player in.
        """
        locked = self.locked(team)
        if locked or self.start is None:
            return False if locked else None
        clears = clear_date(tag, self.now.date())
        if clears is None:
            if not self.begun:
                return True
            return True if locked is False and tag.strip() == "FA" else None
        at = self.times.get(team)
        return (clears < (self.start + datetime.timedelta(weeks=1)).date()
                and (at in (None, BYE) or clears <= at.date()))


def shows(shown, season, week, now):
    """Is `shown`, a team page's own (year, week), that week of that season?
    Nobody has seen the year it prints in January, so either one will do."""
    return shown in ((season, week), (now.year, week))


def read_locks(games, shown, week, season, week1, now):
    """The `Locks` for one team page.

    `games` is [(team, opponent, Kickoff or None)], one per rostered player,
    `opponent` BYE on a bye. `shown` is the page's own (year, week), `week` the
    one the digest is for. The page prints weekdays only, so the dates come from
    `week1`, the season's week-1 date, and never from when the page was saved.
    """
    if week1 is None:                   # or mistyped (`LeagueProfile`)
        return Locks({}, now, None,
                     "the season's week-1 date is missing or can't be read")
    if week1.year != season:
        return Locks({}, now, None, "the week-1 date is from another season")

    # An NFL week runs Wednesday to Tuesday.
    start = datetime.datetime.combine(
        week1 - datetime.timedelta(days=(week1.weekday() - WED) % 7)
        + datetime.timedelta(weeks=week - 1), datetime.time())
    times, unsure, problem = {}, set(), None
    if not shows(shown, season, week, now):
        games = []                      # another week's kickoffs
        problem = ("the team page doesn't say which week it shows"
                   if shown is None else
                   "the team page shows week %d of %d, not week %d"
                   % (shown[1], shown[0], week))
    for team, opponent, kickoff in games:
        if opponent == BYE:
            found = {team: BYE}
        elif kickoff is None:
            continue
        else:
            at = datetime.datetime.combine(
                start.date() + datetime.timedelta(
                    days=(kickoff.weekday - WED) % 7), kickoff.time)
            found = {team: at, opponent: at}
        for key, value in found.items():
            if times.setdefault(key, value) != value:
                unsure.add(key)
    for key in unsure:                  # two rows disagree: not a fact
        del times[key]
    if not times and not problem:
        problem = "no kickoff time could be read on the team page"
    # On Tuesday the page still shows last week, and no kickoff is needed.
    return Locks(times, now, start, problem if now >= start else None)


def digest_time(day_name):
    """That day's regular digest time ("16:45" for Friday), or None."""
    if day_name is None:
        return None
    at = DIGESTS.get(DAY_NAMES.index(day_name))
    return at.strftime("%H:%M") if at else None


def page_week(text):
    """(year, week) from a saved team page's header, or None: not that page."""
    m = _WEEK.search(text)
    return (int(m.group(1)), int(m.group(2))) if m else None


def kickoffs(text):
    """Every rostered player's kickoff on a saved team page, in the order the
    games are played (an NFL week runs Wednesday to Tuesday). One per player,
    so a time can repeat."""
    found = []
    short = [name[:3].lower() for name in DAY_NAMES]
    for day, hour, minute, half in _KICKOFF.findall(text):
        found.append(Kickoff(
            short.index(day.lower()),
            datetime.time(int(hour) % 12 + (12 if half.lower() == "p" else 0),
                          int(minute))))
    return sorted(found, key=lambda k: ((k.weekday - WED) % 7, k.time))


def is_this_week(saved_at, now):
    """Was a page saved at `saved_at` already showing `now`'s NFL week?"""
    tuesday = now.date() - datetime.timedelta(days=(now.weekday() - WED) % 7 + 1)
    return datetime.datetime.combine(tuesday, _PAGE_TURNS) <= saved_at <= now


def extra_digests(games, weekday):
    """[(slot, its window's first kickoff)] for the digests of its own that
    weekday needs, in order; empty on most days."""
    if weekday not in (WED, THU, FRI, SAT):
        return []
    times = sorted(k.time for k in games if k.weekday == weekday)
    if weekday == THU and times and times[0] >= _THURSDAY_NIGHT:
        return []
    found = {}
    for time in times:
        latest = (datetime.datetime.combine(_ANY_DAY, time) - LEAD).time()
        slots = [s for s in SLOTS if s <= latest]
        if slots and not (weekday in DIGESTS and DIGESTS[weekday] <= latest):
            found.setdefault(slots[-1], time)
    return sorted(found.items())


def is_due(games, now):
    """Should the job that woke at `now` send an extra digest? True only at
    a slot that has one, within GRACE of it, so once a window."""
    return any(
        datetime.timedelta() <= now - datetime.datetime.combine(
            now.date(), slot) < GRACE
        for slot, _kickoff in extra_digests(games, now.weekday()))


def next_digest(games, now):
    """When the next digest goes out, regular or extra. `games` is this
    week's, so it counts only up to the coming Tuesday."""
    for ahead in range(8):
        day = now.date() + datetime.timedelta(days=ahead)
        times = [DIGESTS[day.weekday()]] if day.weekday() in DIGESTS else []
        if ahead <= (1 - now.weekday()) % 7:
            times += [slot for slot, _kickoff
                      in extra_digests(games, day.weekday())]
        for time in sorted(times):
            at = datetime.datetime.combine(day, time)
            if at > now:
                return at
    raise AssertionError("a week always holds a digest")


def signed_out_alert(games, now, season_over=False):
    """(title, body) of the alert that says CBS has signed us out. Once the
    season is over no lineup hangs on it, only the last sweeps."""
    if season_over:
        words = ["CBS has signed us out. No lineup depends on it any more, but "
                 "the season's last numbers can't come in until you sign in "
                 "again."]
    else:
        at = next_digest(games, now)
        ahead = (at.date() - now.date()).days
        day = {0: "today", 1: "tomorrow"}.get(ahead, DAY_NAMES[at.weekday()])
        words = ["CBS has signed us out. Until you sign in again, the fantasy "
                 "alerts can't read your team, so they come without lineup "
                 "advice.",
                 "",
                 "The next alert is %s at %s."
                 % (day, at.strftime("%-I:%M %p"))]
    return ("CBS is signed out", "\n".join(words + [
        "",
        "To sign in, on the Mac mini's own screen: paste the line below into "
        "Terminal, log in to CBS in the window that opens, then press Return "
        "in Terminal.",
        "",
        "cd ~/Projects/fantasy-football && "
        "./.venv/bin/python ops/cbs_login.py"]))
