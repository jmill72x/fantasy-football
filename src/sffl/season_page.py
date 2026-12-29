"""The season on one page: `sffl season-page` (board 335a05a2).

It reads only what is already stored: the auction prices, the CBS pages
`sffl collect` archived, and the digests in `logs/`. A week or a number that is
not there is named on the page, never filled in. THE PAGE HOLDS CBS DATA and
the league's results: it goes outside this public repo and is not published.

WHO WAS ON THE TEAM, week by week, is the first of these that exists:
  1. the team page saved from Thursday to Monday of that week (the last one);
  2. the week's last game-day digest, which lists starters and bench;
  3. the team page, or the digest, of the Tuesday after. It is saved at 16:45,
     before Wednesday's claims, so it still shows that week's team.

WHAT THE DIGEST ADVISED is its own START / SIT table, not a rerun of today's
code. The lineup Jeff had set is the digest's best lineup with those moves
undone. A move he made after the digest cannot be seen directly, so a move
that is in place on Tuesday's page is reported apart and not counted. When Jeff
gives a week's lineup himself (`read_answers`), that one is used instead.

THE FIRST DIGESTS CARRY NO DATE (before 2026-10-20). `UNDATED` says which week
each one is; see there.
"""

import collections
import csv
import datetime
import itertools
import os
import re

import yaml

from sffl import cbs_roster, cbs_weekly, fit, gameday, gamelogs, outside
from sffl.identity import Resolver, normalize_name

FLEX = "RB/WR/TE"
TOP = 5

# {season: {kind: week of each undated digest, in the order of the log}}; None
# is a trial run before the season. Found 2026-12-28 by scoring the archived
# projections of weeks 1 to 7 and comparing them with the points printed in
# each digest: the right week is within 0.05 a player, the next best 1.13 or
# more. The Sunday log has no week 2. If a log does not hold exactly this many
# undated digests, none of them is used.
UNDATED = {2026: {"sunday": (None, None, 1, 3, 4, 5, 6),
                  "tuesday": (2, 3, 4, 5)}}

# The game-day digests (Sunday's, and the extra ones for a Friday or Saturday
# game) and Tuesday's. Friday's is left out: a lineup can still change twice.
SUN, TUE = 6, 1

_TITLE = re.compile(
    r"^(?:Mon|Tues|Wednes|Thurs|Fri|Satur|Sun)day "
    r"(?:inactives|practice report|waiver window)$", re.M)
_STARTED = re.compile(
    r"^=== run_alert \w+ \(live\) started (\d{4}-\d\d-\d\d) (\d\d:\d\d)", re.M)
_UNIT = re.compile(
    r"^COLLECT OK archive (\d{4}-\d\d-\d\d)-(?:sunday|friday|tuesday):", re.M)
_ROW = re.compile(
    r"^  (TQB|K|DST|FLEX\d|(?:RB|WR|TE)(?:[,/](?:RB|WR|TE))*) +"
    r"(\S.*?) +(?:-?\d+\.\d\d|--)(?: +(.*))?$")
_NOBODY = re.compile(r"^  (?:\S+ +-- UNFILLED|none - all .*)$")
_UNSCORED = re.compile(r"^    - (\S.*) \(([^()]+)\)$", re.M)

Player = collections.namedtuple("Player", "pid name pos")
# `unscored`: starters the digest had no projection for. It leaves them out of
# its table, so a start beside a blank SIT may stand for one of them.
Digest = collections.namedtuple(
    "Digest", "when week best bench swaps locked unscored")
Page = collections.namedtuple("Page", "when starters reserves games record")
Buy = collections.namedtuple("Buy", "player price")
Swap = collections.namedtuple("Swap", "week start sit gain why")
NOBODY = "an open slot"


def kind_of(pos):
    """The part of the lineup a position competes for."""
    return pos if pos in ("TQB", "K", "DST") else FLEX


def week_of(date, week1):
    """The NFL week a date belongs to: Wednesday to Tuesday."""
    return (date - week1).days // 7 + 1


# --- points ------------------------------------------------------------------

class Points(object):
    """CBS's own FPTS from the archived results pages.

    `get(pid, week)` is 0.0 for a player the page lists as not having played,
    and None when the week was not collected or he is not on its pages.
    """

    def __init__(self, season_dir, weeks, season):
        units, _doubtful = gamelogs.find_results_units(season_dir, season)
        self.weeks = [w for w in weeks if w in units]
        self.missing = [w for w in weeks if w not in units]
        self.players = {}
        self._points = {}
        self._played = set()
        self._by_name = {}
        for week in self.weeks:
            for group in gamelogs.GROUPS:
                path = os.path.join(units[week], gamelogs.results_file(group))
                rows, _byes, _skipped = gamelogs.parse_results_page(
                    path, group, week, season=season)
                played = {row["player_id"]: row["cbs_fpts"] for row in rows}
                self._played.update((pid, week) for pid in played)
                for p in cbs_weekly.parse(path, group, week,
                                          profile_path=gamelogs.RESULTS_PROFILE,
                                          season=season):
                    if not p.player_id:
                        continue
                    self._points[p.player_id, week] = played.get(
                        p.player_id, 0.0)
                    self.players[p.player_id] = Player(p.player_id, p.name,
                                                       p.pos)
                    self._by_name.setdefault(
                        (kind_of(p.pos), normalize_name(p.name)),
                        set()).add(p.player_id)
                    if p.pos in ("TQB", "DST"):
                        self._by_name.setdefault(
                            (p.pos, p.team.lower()), set()).add(p.player_id)

    def get(self, pid, week):
        return self._points.get((pid, week))

    def played(self, pid, week):
        return (pid, week) in self._played

    def find(self, kind, name):
        """The one player of that name, or None: not there, or two of them."""
        found = self._by_name.get((kind, normalize_name(name)), ())
        return next(iter(found)) if len(found) == 1 else None


# --- the auction --------------------------------------------------------------

def read_buys(prices_path, franchise, season, tqb_starters_path, points,
              alias_path=fit.DEFAULT_ALIASES):
    """([Buy], [name as written that no saved page has]) for one franchise."""
    # The season guard for the prices and the Team QB map lives there.
    fit.load_prices(prices_path, alias_path=alias_path,
                    tqb_starters_path=tqb_starters_path, season=season)
    aliases = Resolver(alias_path).aliases
    qbs = fit._load_tqb_starters(tqb_starters_path)
    buys, unknown = [], []
    with open(prices_path, newline="") as fh:
        for row in csv.DictReader(fh):
            if row["franchise"].strip().lower() != franchise.lower():
                continue
            written = normalize_name(row["player_as_written"])
            pid = None
            # The aliases hold the vendors' spellings; CBS sometimes keeps the
            # one on the sheet.
            for name in (aliases.get(written, written), written):
                if name in qbs:
                    pid = points.find("TQB", qbs[name])
                else:
                    pid = (points.find(FLEX, name) or points.find("K", name)
                           or points.find("DST", name)
                           or points.find("DST", name.split(" ")[-1]))
                if pid:
                    break
            if pid is None:
                unknown.append(row["player_as_written"].strip())
            else:
                buys.append(Buy(pid, float(row["price"])))
    return buys, unknown


def franchises(prices_path):
    with open(prices_path, newline="") as fh:
        return sorted({row["franchise"].strip() for row in csv.DictReader(fh)})


# --- the saved team pages -----------------------------------------------------

def read_pages(season_dir):
    """([Page] by date, [unit that could not be read], the pages' texts)."""
    pages, bad, texts = [], [], []
    for folder, _dirs, files in sorted(os.walk(season_dir)):
        if "roster.txt" not in files:
            continue
        unit = os.path.basename(folder)
        path = os.path.join(folder, "roster.txt")
        when = datetime.datetime.strptime(unit[:10], "%Y-%m-%d").date()
        try:
            starters, reserves = cbs_roster.parse_lineup_rows(path)
            games = cbs_roster.parse_games(path)
        except ValueError:
            bad.append(unit)
            continue
        with open(path) as fh:
            text = fh.read()
        texts.append(text)
        pages.append(Page(when, starters, reserves, games,
                          outside.record(text)))
    pages.sort(key=lambda p: p.when)
    return pages, bad, texts


def own_franchise(names, texts):
    """The franchise whose team pages these are, from the pages' own header."""
    found = set()
    for text in texts:
        lines = {line.strip().lower()
                 for line in text.split("\nYEAR", 1)[0].splitlines()}
        found.update(n for n in names if n.lower() in lines)
    if len(found) != 1:
        raise ValueError(
            "cannot tell whose season this is: the saved team pages name %s "
            "of the franchises in the prices file. Pass --franchise."
            % (" and ".join(sorted(found)) or "none"))
    return found.pop()


# --- the digests ---------------------------------------------------------------

def _pick(rows, name, kind=None):
    """The one row of that name; `kind` settles a Team QB and a defense that
    share a nickname."""
    found = [key for key in rows if key[1] == name]
    if len(found) > 1:
        found = [key for key in found if key[0] == kind]
    if len(found) != 1:
        raise ValueError("a move names nobody in its lineup or bench")
    return found[0]


def _split_move(line, best, bench):
    """(start, sit) keys from one line of the START / SIT table. The columns
    run together after a long name, so the digest's own lists split them."""
    text = line.strip()
    found = set()
    for _kind, start in best:
        rest = text[len(start):].strip()
        if text.startswith(start) and (
                not rest or any(rest == name for _k, name in bench)):
            found.add((start, rest))
    if len(found) != 1:
        raise ValueError("a move names nobody in its lineup or bench")
    start, sit = found.pop()
    if not sit:
        return _pick(best, start), None
    sit = _pick(bench, sit)
    return _pick(best, start, sit[0]), sit


def _read_digest(body, when, week):
    """A Digest, or None when the digest printed no lineup."""
    if "\nBEST LINEUP" not in body or "START / SIT" not in body:
        return None
    best, bench, locked = [], [], set()
    for block, into in (("\nBEST LINEUP", best), ("\nBENCH", bench)):
        if block not in body:
            continue
        for line in body.split(block, 1)[1].split("\n")[1:]:
            if not line.startswith("  "):
                break
            if _NOBODY.match(line):
                continue
            m = _ROW.match(line)
            if not m:
                raise ValueError("a line of its lineup is not a player")
            key = (kind_of(m.group(1)), m.group(2))
            into.append(key)
            # A status can follow: "locked (Questionable)".
            if (m.group(3) or "").strip().startswith("locked"):
                locked.add(key)
    if len(set(best + bench)) != len(best + bench):
        raise ValueError("two players of one name in the digest")
    swaps = []
    table = body.split("START / SIT", 1)[1].split("\n\n", 1)[0].split("\n")[1:]
    if table and table[0].split() == ["START", "SIT"]:
        swaps = [_split_move(line, best, bench) for line in table[1:]]
    unscored = []
    if "\nNOT EVALUATED for start/sit" in body:
        block = body.split("\nNOT EVALUATED for start/sit", 1)[1]
        unscored = [(kind_of(pos), name) for name, pos in
                    _UNSCORED.findall(block.split("\n\n", 1)[0])]
    return Digest(when, week, best, bench, swaps, locked, unscored)


def read_digests(text, week1, weekday, undated=()):
    """([Digest], [problem]) from one log, oldest first. `weekday` is the day
    that log's job runs, for a digest without a date."""
    titles = list(_TITLE.finditer(text))
    runs = []
    for i, m in enumerate(titles):
        before = text[titles[i - 1].end() if i else 0:m.start()]
        body = text[m.end():titles[i + 1].start() if i + 1 < len(titles)
                    else len(text)]
        started = _STARTED.findall(before)
        unit = _UNIT.search(body)
        when = None
        if started:
            when = datetime.datetime.strptime(" ".join(started[-1]),
                                              "%Y-%m-%d %H:%M")
        elif unit:
            day = datetime.datetime.strptime(unit.group(1), "%Y-%m-%d")
            when = datetime.datetime.combine(
                day, gameday.DIGESTS.get(day.weekday(), datetime.time(16, 45)))
        runs.append((when, body))

    problems = []
    n = sum(1 for when, _body in runs if when is None)
    weeks = iter(undated)
    if n != len(undated):
        problems.append("%d early digests carry no date and are not used" % n)
        weeks = iter([None] * n)
    out = []
    for when, body in runs:
        week = week_of(when.date(), week1) if when else next(weeks)
        if week is None or week < 1:
            continue
        if when is None:
            # The job says the day: that week's Sunday, or its last Tuesday.
            ends = week1 + datetime.timedelta(days=7 * week - 1)
            day = ends - datetime.timedelta(
                days=(ends.weekday() - weekday) % 7)
            when = datetime.datetime.combine(day, gameday.DIGESTS[weekday])
        try:
            digest = _read_digest(body, when, week)
        except ValueError as e:
            problems.append("week %d: a digest could not be read (%s)"
                            % (week, e))
            continue
        if digest:
            out.append(digest)
    return out, problems


def lineup_at(digest):
    """The lineup CBS had when the digest was written: its best lineup with
    its own moves undone."""
    now = set(digest.best) - {start for start, _sit in digest.swaps}
    return (now | {sit for _start, sit in digest.swaps if sit}
            | set(digest.unscored))


def _hidden(digest):
    """The starters without a projection that its best lineup leaves out. One
    who had already played is in it, so he hides nothing."""
    return set(digest.unscored) - set(digest.best)


# --- the season ----------------------------------------------------------------

def _same(key):
    """A key to compare by: CBS's pages can spell one name two ways."""
    return key and (key[0], normalize_name(key[1]))


def _page_keys(rows):
    return {_same((kind_of(r.slot), r.name)) for r in rows}


class _OneOfEach(yaml.SafeLoader):
    """YAML keeps the last of two equal keys, so a week typed twice would
    lose a lineup without a word."""

    def construct_mapping(self, node, deep=False):
        keys = [key.value for key, _value in node.value]
        for key in keys:
            if keys.count(key) > 1:
                raise ValueError("has %r twice" % key)
        return super(_OneOfEach, self).construct_mapping(node, deep)


def read_answers(path, season):
    """{week: [names]}: the lineups Jeff gave himself, for a week the saved
    pages cannot settle. The file (the runbook has an example):

        season: 2026
        weeks:
          3: [First Starter, Second Starter, ...]
    """
    def refuse(why):
        raise ValueError("%s: %s" % (path, why))

    try:
        with open(path) as fh:
            raw = yaml.load(fh, Loader=_OneOfEach)
    except OSError:
        refuse("cannot be read")
    except ValueError as e:
        refuse(e)
    except yaml.YAMLError:
        refuse("is not valid YAML")
    if not isinstance(raw, dict) or set(raw) != {"season", "weeks"}:
        refuse("needs `season` and `weeks`, and nothing else")
    if raw["season"] != season:
        refuse("is for season %s, not %d" % (raw["season"], season))
    if not isinstance(raw["weeks"], dict):
        refuse("`weeks` must be a week number and its list of starters")
    for week, names in raw["weeks"].items():
        if type(week) is not int:
            refuse("%r is not a week number" % (week,))
        if not isinstance(names, list) or not all(
                isinstance(name, str) for name in names):
            refuse("week %d must be a list of names" % week)
    return raw["weeks"]


_LABEL = {"TQB": " Team QB", "DST": " defense", "K": " (K)"}


def shown(name):
    """A name off a page, or a stand-in: a name cell can hold any text, and
    the page is Markdown."""
    return name if outside._NAME.match(name) else "(a name not shown)"


def label(player):
    return shown(player.name) + _LABEL.get(player.pos, "")


def _key_label(key):
    return shown(key[1]) + _LABEL.get(key[0], "") if key else NOBODY


class Season(object):
    """Everything the page says, worked out once."""

    def __init__(self, lg, points, buys, unknown, pages, sundays, tuesdays,
                 problems=(), answers=None):
        self.points, self.buys, self.unknown = points, buys, unknown
        self.problems = list(problems)
        self.weeks = range(1, lg.last_week + 1)
        self.pages = pages
        self.week1, self.starters = lg.week1, lg.starters
        self.digests = {}
        for d in sorted(sundays, key=lambda d: d.when):
            self.digests.setdefault(d.week, []).append(d)
        self.in_week, self.after = {}, {}
        for p in pages:
            week = week_of(p.when, lg.week1)
            if p.when.weekday() == 1:
                self.after.setdefault(week, p)
            elif p.when.weekday() != 2:
                self.in_week[week] = p
        self.after_digest = {d.week: d for d in tuesdays}
        self.unmatched = set()
        self.roster = {w: self._roster(w) for w in self.weeks}
        self.lineup = {w: self._ids(lineup_at(self.digests[w][-1]))
                       for w in self.weeks if w in self.digests}
        self.told = {w: self._answer(w, names, lg)
                     for w, names in sorted((answers or {}).items())}
        self.lineup.update(self.told)
        # Weeks where a starter without a projection or a match on the results
        # pages hides one half of a move, and weeks where an earlier digest's
        # move can't be settled. The page names both.
        self.unclear, self.unsettled = set(), set()
        self.swaps = [s for w in self.weeks if w in self.digests
                      for s in self._swaps(w)]

    def _answer(self, week, names, lg):
        """The ids of a lineup Jeff gave: players of that week's team only."""
        where = "your lineup for week %d" % week
        if week not in self.weeks or not self.roster[week]:
            raise ValueError("%s: nothing says who was on the team" % where)
        found = []
        for name in names:
            mine = [pid for pid in self.roster[week]
                    if pid in self.points.players and normalize_name(name) in
                    (normalize_name(self.points.players[pid].name),
                     normalize_name(label(self.points.players[pid])))]
            if len(mine) != 1:
                raise ValueError(
                    "%s: %r is %s of that week's team (a Team QB is \"Name "
                    "Team QB\", a defense \"Name defense\")" % (
                        where, name, "more than one" if mine else "not one"))
            found += mine
        if len(set(found)) != lg.starters or len(found) != lg.starters:
            raise ValueError("%s: %d different starters, not %d"
                             % (where, len(set(found)), lg.starters))
        slots = [kind_of(eligible[0]) for _slot, eligible in lg.lineup]
        kinds = [kind_of(self.points.players[pid].pos) for pid in found]
        for kind in slots:
            if kinds.count(kind) != slots.count(kind):
                raise ValueError("%s: %d %s, not %d" % (
                    where, kinds.count(kind), kind, slots.count(kind)))
        # Whoever had kicked off by the last digest was fixed by then.
        for digest in self.digests.get(week, [])[-1:]:
            now = lineup_at(digest)
            for key in now | set(digest.bench):
                pid = self._id(key)
                if pid and (key in now) != (pid in found) and (
                        key in digest.locked
                        or self._started(week, key, digest.when)):
                    raise ValueError(
                        "%s: %s had already played when the digest of %s "
                        "came, and it had him %s" % (
                            where, _key_label(key),
                            digest.when.strftime("%A %H:%M"),
                            "in the lineup" if key in now else "on the bench"))
        return set(found)

    def _id(self, key):
        pid = self.points.find(*key)
        if pid is None:
            self.unmatched.add(key[1])
        return pid

    def _ids(self, keys):
        return {pid for pid in (self._id(key) for key in keys) if pid}

    def _page_ids(self, page):
        rows = page.starters + page.reserves
        return ({r.player_id for r in rows if r.player_id}
                | self._ids(_page_keys(r for r in rows if not r.player_id)))

    def _roster(self, week):
        """The players on the team that week, or None when nothing says."""
        if week in self.in_week:
            return self._page_ids(self.in_week[week])
        for digest in self.digests.get(week, [])[-1:]:
            return self._ids(digest.best + digest.bench)
        if week in self.after:
            return self._page_ids(self.after[week])
        if week in self.after_digest:
            digest = self.after_digest[week]
            return self._ids(digest.best + digest.bench)
        return None

    # A move the digest advised and the lineup did not have.

    def _started(self, week, key, when):
        """Had his game started when the digest came? None: not known. On a
        bye there is no game, so nothing came too late."""
        page = self.in_week.get(week)
        if page is None:
            return None
        games = [game for (name, slot, _team), game in page.games.items()
                 if _same((kind_of(slot), name)) == _same(key)]
        if len(games) != 1:
            return None
        opponent, kickoff = games[0]
        if opponent == "BYE":
            return False
        if kickoff is None:
            return None
        order = lambda day, time: ((day - gameday.WED) % 7, time)
        return (order(kickoff.weekday, kickoff.time)
                <= order(when.weekday(), when.time()))

    def _why_not_counted(self, digest, start, sit):
        """"" for a move to count, or the reason it is not."""
        week = digest.week
        begun = [self._started(week, key, digest.when)
                 for key in (start, sit) if key]
        if any(begun):
            return "too late"
        if week in self.told:
            # His word settles the lineup, not whether the advice was in time.
            return "no kickoff" if None in begun else ""
        now, same_week = self._later_lineup(digest)
        if _same(start) in now:
            if _same(sit) in now:
                return "beside"
            return "taken" if same_week else "maybe taken"
        return "no kickoff" if None in begun else ""

    def _later_lineup(self, digest):
        """(starters on the next saved page, was it saved in the same week)."""
        page = self.in_week.get(digest.week)
        if page and page.when > digest.when.date():
            return _page_keys(page.starters), True
        if digest.week in self.after:
            return _page_keys(self.after[digest.week].starters), False
        if digest.week in self.after_digest:
            return {_same(key) for key in
                    lineup_at(self.after_digest[digest.week])}, False
        return set(), False

    def _paired(self, digest):
        """The digest's moves, each start with the sit it most likely replaced.

        The table pairs them in lineup order, which says nothing about who
        replaced whom. So within a position a start that was made later goes
        with a sit that was made later.
        """
        now = self._later_lineup(digest)[0]
        out = [m for m in digest.swaps if m[1] is None]
        both = [m for m in digest.swaps if m[1] is not None]
        for kind in sorted({start[0] for start, _sit in both}):
            starts = [m[0] for m in both if m[0][0] == kind]
            sits = [m[1] for m in both if m[1][0] == kind]
            if len(starts) != len(sits):
                return digest.swaps
            out += zip(sorted(starts, key=lambda k: _same(k) not in now),
                       sorted(sits, key=lambda k: _same(k) in now))
        return out

    def _moves(self, week):
        """[(digest, start, sit)]: for each player, what the latest digest
        before his kickoff advised. Nobody is in two of them. A week with an
        earlier digest's move that this can't place goes in `unsettled`."""
        digests = self.digests[week]
        last = digests[-1]
        lineup = {_same(key) for key in lineup_at(last)}

        def closed(digest, start, sit):
            """Too late when that digest came: until 2026-12-26 a digest still
            advised moving a player who had played. None: not known."""
            begun = [key in digest.locked
                     or self._started(week, key, digest.when)
                     for key in (start, sit) if key]
            return any(begun) or (None if None in begun else False)

        found, late = [], []
        for i in range(len(digests) - 1, -1, -1):
            digest = digests[i]
            for start, sit in self._paired(digest):
                if closed(digest, start, sit):
                    late.append((digest, start, sit))
                    continue
                if digest is last:
                    found.append((digest, start, sit))
                    continue
                # An earlier digest's word counts only once a kickoff has
                # closed the move, unmade: else the next digest's does.
                after = digests[i + 1]
                shut = closed(after, start, sit)
                if shut is False or shut is None and start in {
                        s for s, _sit in after.swaps}:
                    continue
                has_start, has_sit = _same(start) in lineup, _same(sit) in lineup
                if has_start and not has_sit:
                    continue    # made
                if shut and has_sit and not has_start:
                    found.append((digest, start, sit))
                else:
                    self.unsettled.add(week)
        out, used = [], set()
        for digest, start, sit in found + late:
            if used & {start, sit}:
                if (digest, start, sit) in found:
                    self.unsettled.add(week)
                continue
            if _hidden(digest) and any(s is None for _a, s in digest.swaps):
                self.unclear.add(week)
                continue
            used |= {start, sit} - {None}
            out.append((digest, start, sit))
        return out

    def _swaps(self, week):
        moves = self._moves(week)
        if week in self.told:
            moves = self._told_moves(week, moves)
        out = []
        for digest, start, sit in moves:
            got, gave = [self._week_points(key, week) if key else 0.0
                         for key in (start, sit)]
            gain = None if None in (got, gave) else got - gave
            out.append(Swap(week, _key_label(start), _key_label(sit), gain,
                            self._why_not_counted(digest, start, sit)))
        return out

    def _told_moves(self, week, moves):
        """The digest's lineup against the one Jeff gave, player by player."""
        last = self.digests[week][-1]
        keys = last.best + [key for m in moves for key in m[1:] if key]
        if (_hidden(last) or len(last.best) < self.starters
                or None in [self._id(key) for key in keys]):
            # Its lineup has a gap that isn't its advice: a slot it could not
            # fill ("-- UNFILLED") is one too.
            self.unclear.add(week)
            return []
        said = {self._id(key): last for key in last.best}
        for digest, start, sit in moves:
            if digest is not last:
                if sit:
                    said.pop(self._id(sit), None)
                said[self._id(start)] = digest
        its, his = set(said) - self.told[week], self.told[week] - set(said)
        out = []
        # The digest's own pairs first, then whoever is left, by name. Its
        # table can set a tight end against a kicker: that is no pair.
        for digest, start, sit in moves:
            if (sit and start[0] == sit[0] and self._id(start) in its
                    and self._id(sit) in his):
                its.remove(self._id(start))
                his.remove(self._id(sit))
                out.append((digest, start, sit))
        for kind in ("TQB", FLEX, "K", "DST"):
            starts, sits = [
                sorted((self.points.players[pid].name, pid) for pid in pids
                       if kind_of(self.points.players[pid].pos) == kind)
                for pids in (its, his)]
            for start, sit in itertools.zip_longest(starts, sits):
                out.append((said[start[1]] if start else last,
                            (kind, start[0]) if start else None,
                            (kind, sit[0]) if sit else None))
        return out

    def _week_points(self, key, week):
        pid = self._id(key)
        return self.points.get(pid, week) if pid else None

    # Points while he was on the team.

    def held(self, pid):
        """The weeks he was on the team."""
        return [w for w in self.weeks if self.roster[w] and
                pid in self.roster[w]]

    def points_for_us(self, pid):
        return sum(self.points.get(pid, w) or 0.0 for w in self.held(pid))

    def games_for_us(self, pid):
        return sum(1 for w in self.held(pid) if self.points.played(pid, w))

    def unlisted(self):
        """[(pid, weeks)]: on the team, but not on that week's results page."""
        out = {}
        for week in self.points.weeks:
            for pid in self.roster[week] or ():
                if self.points.get(pid, week) is None:
                    out.setdefault(pid, []).append(week)
        return sorted(out.items())

    def rated_buys(self):
        """[(points per dollar, points, Buy)], best first."""
        rated = [(self.points_for_us(b.player) / b.price,
                  self.points_for_us(b.player), b)
                 for b in self.buys if b.price > 0]
        return sorted(rated, key=lambda r: (-r[0], -r[1]))

    def pickups(self):
        """[(points in the lineup, weeks started, weeks on the team, pid)]."""
        bought = {b.player for b in self.buys}
        everyone = set().union(*(r for r in self.roster.values() if r))
        out = []
        for pid in (everyone - bought) & set(self.points.players):
            started = [w for w in self.points.weeks
                       if pid in self.lineup.get(w, ())]
            out.append((sum(self.points.get(pid, w) or 0.0 for w in started),
                        started, self.held(pid), pid))
        return sorted(out, key=lambda p: (-p[0], p[3]))

    def record(self):
        """(record, how many games it covers) from the last page with one."""
        found = [p.record for p in self.pages if p.record]
        return (found[-1], sum(found[-1])) if found else (None, 0)


# --- the page -------------------------------------------------------------------

_POSITIONS = (("TQB", "Team QB"), ("RB", "RB"), ("WR", "WR"), ("TE", "TE"),
              ("K", "kicker"), ("DST", "defense"))
_NOT_COUNTED = {
    "too late": "One of them had already played.",
    "maybe taken": "It was in place by Tuesday, so you may have made it.",
    "beside": "The next saved page has both in your lineup, so you may have "
              "sat somebody else.",
    "no kickoff": "No kickoff time could be read, so it may have come too "
                  "late.",
}


def _num(value):
    return "%g" % round(value, 1)


def _money(value):
    return "$%g" % value


def _and(words):
    words = [str(w) for w in words]
    if len(words) < 2:
        return "".join(words)
    return "%s and %s" % (", ".join(words[:-1]), words[-1])


def weeks_text(weeks):
    """"week 3", "weeks 1 to 4 and 7"."""
    runs = []
    for week in sorted(weeks):
        if runs and week == runs[-1][1] + 1:
            runs[-1][1] = week
        else:
            runs.append([week, week])
    parts = []
    for first, last in runs:
        parts += ([first] if first == last else
                  [first, last] if last == first + 1 else
                  ["%d to %d" % (first, last)])
    return "week%s %s" % ("s" if len(list(weeks)) > 1 else "", _and(parts))


def _title(name):
    return name.title() if name.isupper() else name


class _Page(object):
    def __init__(self, season, year, made, finish):
        self.s, self.year, self.made, self.finish = season, year, made, finish
        self.pts = season.points

    def label(self, pid):
        return label(self.pts.players[pid])

    def buy(self, rated):
        rate, points, buy = rated
        s = self.s
        held = s.held(buy.player)
        games = s.games_for_us(buy.player)
        line = "- %s, %s: %s points in %d game%s, %s for each dollar" % (
            self.label(buy.player), _money(buy.price), _num(points), games,
            "" if games == 1 else "s", _num(rate))
        known = [w for w in s.weeks if s.roster[w]]
        if held and known and held[-1] != known[-1]:
            line += " (gone after week %d)" % held[-1]
        return line

    def record(self):
        record, games = self.s.record()
        if record is None:
            return ["- Record: no saved team page shows it."]
        words = "%d-%d" % record[:2] + ("-%d" % record[2] if record[2] else "")
        return ["- %s after %d games." % (words, games),
                "- Where you finished: %s" % (
                    self.finish or "not known. CBS's standings page is not "
                    "among the saved pages.")]

    def buys(self):
        rated = self.s.rated_buys()
        if not rated:
            return []
        # Never the same buy in both lists.
        n = min(TOP, len(rated) // 2)
        return (["", "## Best buys", ""] + [self.buy(r) for r in rated[:n]]
                + ["", "## Worst buys", ""]
                + [self.buy(r) for r in reversed(rated[len(rated) - n:])]
                + ["", "Points for each dollar: the points CBS gave him in "
                   "the weeks he was on your team, started or not, divided by "
                   "his auction price. It flatters a $1 buy."])

    def pickups(self):
        paid = [p for p in self.s.pickups() if p[0] > 0][:TOP]
        lines = ["", "## Pickups that paid", ""]
        for points, started, held, pid in paid:
            lines.append("- %s: %s points in your lineup, %d start%s (on your "
                         "team %s)" % (
                             self.label(pid), _num(points), len(started),
                             "" if len(started) == 1 else "s",
                             weeks_text(held)))
        if not paid:
            lines.append("- None scored in your lineup.")
        return lines + ["", "The saved pages don't say whether a player came "
                        "by claim or by trade."]

    def move(self, swap):
        text = "- Week %d%s: it said %s, you had %s." % (
            swap.week, " (lineup from you)" if swap.week in self.s.told
            else "", swap.start, swap.sit)
        if swap.gain is None:
            return text + " No points yet."
        if swap.gain == 0:
            text += " Both scored the same."
        elif swap.gain > 0:
            text += " Its pick scored %s more." % _num(swap.gain)
        else:
            text += " Yours scored %s more." % _num(-swap.gain)
        return text

    def digest(self):
        s = self.s
        lines = ["", "## You and the digest", ""]
        counted = [x for x in s.swaps if not x.why]
        scored = [x.gain for x in counted if x.gain is not None]
        if scored:
            total = sum(scored)
            lines.append(
                "The digest advised %d move%s you had not made. Its pick "
                "scored more %s, yours %s, the same %s. Added up: %s." % (
                    len(scored), "" if len(scored) == 1 else "s",
                    _times(sum(1 for g in scored if g > 0)),
                    _times(sum(1 for g in scored if g < 0)),
                    _times(sum(1 for g in scored if g == 0)),
                    "level" if not total else "%s points for %s" % (
                        _num(abs(total)),
                        "the digest" if total > 0 else "you")))
            lines.append("")
        lines += [self.move(x) for x in counted]
        others = [x for x in s.swaps if x.why in _NOT_COUNTED]
        if others:
            lines += ["", "Not counted:", ""]
            lines += ["%s %s" % (self.move(x), _NOT_COUNTED[x.why])
                      for x in others]
        same = sorted(set(s.digests) - s.unclear - s.unsettled - {
            x.week for x in s.swaps if x.why != "taken"})
        if same:
            lines += ["", "In %s your lineup was the digest's."
                      % weeks_text(same)]
        lines += ["", "\"You had\" is your lineup when the last game-day "
                  "digest was written. A change after that shows only if it "
                  "was still there on the next page saved."
                  + (" The lineup of %s is the one you gave."
                     % weeks_text(s.told) if s.told else "")]
        return lines

    def lessons(self):
        """Up to three lines, each only when its numbers are there."""
        rated = self.s.rated_buys()
        lines = []
        spent = sum(b.price for _r, _p, b in rated)
        scored = sum(p for _r, p, _b in rated)
        dear = sorted(rated, key=lambda r: -r[2].price)[:3]
        if len(rated) > 5 and scored:
            money = sum(b.price for _r, _p, b in dear) / spent
            points = sum(p for _r, p, _b in dear) / scored
            lines.append(
                "- %s: your three dearest buys (%s) took %d%% of the money "
                "and gave %d%% of the points." % (
                    "The big names did not carry it" if points < money
                    else "The big names earned it",
                    _and(self.label(b.player) for _r, _p, b in dear),
                    round(100 * money), round(100 * points)))
        by_pos = []
        for pos, word in _POSITIONS:
            mine = [(b.price, p) for _r, p, b in rated
                    if self.pts.players[b.player].pos == pos]
            if mine:
                cost, got = map(sum, zip(*mine))
                by_pos.append((got / cost, word, cost, got))
        if len(by_pos) > 1:
            by_pos.sort(reverse=True)
            lines.append("- Where a dollar went furthest: %s." % "; ".join(
                "%s %s for %s points" % (word, _money(cost), _num(got))
                for _rate, word, cost, got in by_pos))
        lines += self._fillers(rated)
        return ["", "## For the %d auction" % (self.year + 1), ""] + (
            lines or ["- Not enough stored to say."]) + [
            "", "One season and %d buys%s: a hint, not a rule." % (
                len(rated), " (%d more could not be matched and %s left out)"
                % (len(self.s.unknown),
                   "is" if len(self.s.unknown) == 1 else "are")
                if self.s.unknown else "")]

    def _fillers(self, rated):
        """Kickers and defenses: bought against picked up."""
        cheap = ("K", "DST")
        bought = [(p, self.s.games_for_us(b.player), b.price)
                  for _r, p, b in rated
                  if self.pts.players[b.player].pos in cheap]
        free = [(p[0], len(p[1])) for p in self.s.pickups()
                if self.pts.players[p[3]].pos in cheap]
        paid_games = sum(g for _p, g, _c in bought)
        free_games = sum(g for _p, g in free)
        if not paid_games or not free_games:
            return []
        paid = sum(p for p, _g, _c in bought) / paid_games
        nothing = sum(p for p, _g in free) / free_games
        return ["- Kickers and defenses: the ones you bought for %s gave %s "
                "points a game, the ones you picked up later %s a start." % (
                    _money(sum(c for _p, _g, c in bought)), _num(paid),
                    _num(nothing))]

    def missing(self):
        s, lines = self.s, []
        if self.pts.missing:
            lines.append("- Results of %s. No points from %s are counted."
                         % (weeks_text(self.pts.missing),
                            "it" if len(self.pts.missing) == 1 else "them"))
        no_digest = [w for w in self.pts.weeks if w not in s.digests]
        for weeks, so in (
                ([w for w in no_digest if w not in s.told],
                 "what you started then is not known"),
                ([w for w in no_digest if w in s.told],
                 "there is nothing to compare your lineup with")):
            if weeks:
                lines.append("- A game-day digest with a lineup for %s, so %s."
                             % (weeks_text(weeks), so))
        for week in self.pts.weeks:
            if week in s.digests and week not in s.told:
                day = s.digests[week][-1].when
                if day.weekday() != SUN:
                    lines.append("- A Sunday digest with a lineup for week "
                                 "%d. Your lineup there is %s's." % (
                                     week, day.strftime("%A")))
        if s.unclear:
            lines.append("- What you had against the digest in %s: it had no "
                         "projection for one of your starters, it left a slot "
                         "open, or a player was not matched to CBS's results, "
                         "so not every move is counted."
                         % weeks_text(s.unclear))
        if s.unsettled:
            lines.append("- What came of every move in %s: an earlier digest "
                         "there advised one that a later one no longer shows, "
                         "so it is not counted." % weeks_text(s.unsettled))
        no_team = [w for w in self.pts.weeks if not s.roster[w]]
        if no_team:
            lines.append("- Who was on your team in %s. Nobody gets points "
                         "for it here." % weeks_text(no_team))
        for name in s.unknown:
            lines.append("- %s: bought, but not found on CBS's results pages."
                         % shown(_title(name)))
        for name in sorted(s.unmatched):
            lines.append("- %s: on your team, but not matched to one player "
                         "on CBS's results pages." % shown(name))
        for pid, weeks in s.unlisted():
            lines.append("- %s: not on CBS's results page for %s, so no "
                         "points then." % (self.label(pid)
                                           if pid in self.pts.players
                                           else "CBS player %s" % pid,
                                           weeks_text(weeks)))
        for problem in s.problems:
            lines.append("- %s%s." % (problem[0].upper(), problem[1:]))
        return ["", "## Missing", ""] + (lines or ["- Nothing."])

    def text(self):
        covers = (weeks_text(self.pts.weeks) if self.pts.weeks
                  else "no week yet")
        lines = ["# Your %d season, on one page" % self.year, "",
                 "Covers %s. Made %s." % (covers, self.made.strftime(
                     "%Y-%m-%d")), ""]
        lines += self.record()
        lines += (self.buys() + self.pickups() + self.digest()
                  + self.lessons() + self.missing())
        return "\n".join(lines) + "\n"


def _times(n):
    return {0: "never", 1: "once", 2: "twice"}.get(n, "%d times" % n)


def render(season, year, made, finish=None):
    return _Page(season, year, made, finish).text()


LOGS = (("alert-sunday.log", SUN, "sunday"), ("gameday.log", SUN, None),
        ("alert-tuesday.log", TUE, "tuesday"))


def build(lg, archive, logs, prices, tqb_starters, franchise=None,
          answers=None):
    """The `Season` from the stored files."""
    logs = os.path.expanduser(logs)
    if not any(os.path.isfile(os.path.join(logs, name))
               for name, _day, _early in LOGS):
        raise ValueError(
            "no digest log in %s, so the page would have no lineups. Run from "
            "the main checkout, or pass --logs." % os.path.abspath(logs))
    answers = read_answers(answers, lg.season) if answers else None
    season_dir = os.path.join(os.path.expanduser(archive), str(lg.season),
                              "cbs-weekly")
    points = Points(season_dir, range(1, lg.last_week + 1), lg.season)
    pages, bad, texts = read_pages(season_dir)
    franchise = franchise or own_franchise(franchises(prices), texts)
    buys, unknown = read_buys(prices, franchise, lg.season, tqb_starters,
                              points)
    if not buys:
        raise ValueError("no auction buy of %s in %s could be matched"
                         % (franchise, prices))
    problems = ["team page %s could not be read" % unit for unit in bad]
    undated = UNDATED.get(lg.season, {})
    digests = {}
    for name, weekday, early in LOGS:
        path = os.path.join(logs, name)
        if not os.path.isfile(path):
            problems.append("no digest log %s" % name)
            continue
        with open(path, errors="replace") as fh:
            found, trouble = read_digests(fh.read(), lg.week1, weekday,
                                          undated.get(early, ()))
        digests.setdefault(weekday, []).extend(found)
        problems += trouble
    return Season(lg, points, buys, unknown, pages, digests.get(SUN, []),
                  digests.get(TUE, []), problems, answers)
