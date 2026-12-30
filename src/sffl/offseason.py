"""When a scheduled job rests, and which last sweep of the season is due.

A rest in season would silence real alerts, so a job rests only on a date
written in the league profile (`rest:`), never on a week number. The season's
computed end only ever vetoes: a date before it, one that is missing, or one
that is not a plain date raises ValueError, and the caller lets the job work.

Game day and Sunday stop with the league's last week. The other three stop once
every sweep (`sweeps:`) is recorded as done, and at the latest after their own
`last_day`. From `until` on everything works again, so a profile nobody moved
to the new season is as loud as ever (`sffl.season`).
"""

import datetime
from collections import namedtuple

from sffl import outside, season

JOBS = ("gameday", "sunday", "tuesday", "friday", "login")
# {a sweep's day: when it was finished}, "said": what the last note about an
# unfinished sweep was, "backups": {a week damaged on the mini: where a good
# copy last was}, "blank": the first morning on which CBS looked rolled over,
# and "mistyped": what the last note about the league file named. Losing it
# costs one more look at the archive, one more note and one more morning, never
# the numbers.
STATE = "data/cache/season-sweeps.json"

Sweep = namedtuple("Sweep", "day weeks")


def _date(value, what):
    if type(value) is not datetime.date:        # a datetime is no plain date
        raise ValueError("%s is not a date" % what)
    return value


def _season_end(lg):
    """The last day of the league's last week."""
    week1 = _date(lg.week1, "week1")
    if type(lg.last_week) is not int or week1.year != lg.season:
        raise ValueError("week1 and last_week don't give the season's end")
    return outside.season_ends(week1, lg.last_week)


def rest_dates(job, lg):
    """(the last day `job` works, the day it works again), or None when the
    profile has no `rest:`. ValueError when they can't be right."""
    block = lg.raw.get("rest")
    if block is None:
        return None
    try:
        last, until = block["last_day"][job], block["until"]
    except (KeyError, TypeError):
        raise ValueError("rest: has no dates for the %s job" % job)
    last = _date(last, "rest: last_day of the %s job" % job)
    until = _date(until, "rest: until")
    if last < _season_end(lg):
        raise ValueError("rest: the %s job would stop before the season ends"
                         % job)
    if not last < until <= datetime.date(lg.season + 1, 8, 31):
        raise ValueError("rest: until is not between the last day and the "
                         "next season")
    return last, until


def sweeps(lg):
    """The profile's sweeps, by day. ValueError when one can't be right."""
    found = []
    for entry in lg.raw.get("sweeps") or []:
        try:
            day, (first, last) = entry["day"], entry["weeks"]
        except (KeyError, TypeError, ValueError):
            raise ValueError("sweeps: each needs a day and [first, last] week")
        day = _date(day, "sweeps: a day")
        if type(first) is not int or type(last) is not int \
                or not 1 <= first <= last <= 18:
            raise ValueError("sweeps: weeks are not [first, last] in 1 to 18")
        if day <= _season_end(lg):
            raise ValueError("sweeps: %s is before the season ends" % day)
        found.append(Sweep(day, range(first, last + 1)))
    return sorted(found)


def resting(job, today, lg, done=()):
    """The day `job` works again, or None when it works today. `done`: the days
    of the sweeps that are finished."""
    dates = rest_dates(job, lg)
    if dates is None:
        return None
    last, until = dates
    if today >= until or today <= _season_end(lg):
        return None
    if today > last:
        return until
    todo = sweeps(lg)
    if todo and today > todo[-1].day and all(
            s.day.isoformat() in done for s in todo):
        return until
    return None


def due(today, lg, done):
    """The sweeps to do today: their day has come, they aren't done, and it is
    still this season (from March on CBS may serve the next one)."""
    if season.season_for(today) != lg.season:
        return []
    return [s for s in sweeps(lg)
            if s.day <= today and s.day.isoformat() not in done]


def load_done():
    """The recorded sweeps. {} when there are none or the record is no use:
    then nothing counts as done."""
    try:
        done = outside.read_json(STATE)
    except (OSError, ValueError, RecursionError):
        return {}
    return done if isinstance(done, dict) else {}


def save_done(done):
    outside.write_json(STATE, done)
