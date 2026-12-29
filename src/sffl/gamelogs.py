"""Turn the collected CBS weekly results pages into game logs.

WHY THIS EXISTS. `sffl collect` files CBS's actual-results pages every week
(`<archive>/<season>/cbs-weekly/wkNN/<unit>/results-<group>.txt`), because CBS
drops a season's per-week data when it rolls the site over. The pages are raw
text. Everything downstream - `poc/build_calibration.py`, `sffl.weekly.
load_weekly`, the RB/FLEX test (`sffl.rbflex`) - reads the game-log CSV format
of `data/weekly/2025/`: one row per player-week, weeks a player did not play
left out. This module writes that format from the pages.

WHICH COPY OF A WEEK. A week can have several results units: Tuesday's first
copy, Friday's copy after CBS's stat corrections, a backfill or a sweep. The
LATEST-dated unit that holds all four results pages wins (units are named
`<YYYY-MM-DD>-<label>`, so name order is date order), and `weeks.csv` records
which unit each week came from.

PLAYED OR NOT. The page lists every player in the pool every week. Its FPTS
AVG column is "-" when he did not play that week and a number (0.00 included)
when he did, so a played zero is kept and a bye or a scratch is left out,
which is the 2025 files' convention ("weeks a player did not appear are
absent"). A team's bye comes from its own row's OPP of "BYE" and goes to
`byes.csv`, so a reader can tell a bye from a missed game.

GUARDS, all loud:
  - every row goes through `cbs_weekly.parse` with `sources/cbs-results.yaml`,
    so the column-count guard and the unreadable-row refusal (F4) apply;
  - `check_header` compares the page's own column header with the profile's
    `expect_header` before any row is read, because a positional map cannot
    notice two columns swapping places;
  - a played row must carry a CBS id, and one id may appear once per page.

`score_check` compares each played row's `scoring.score_game` with CBS's own
FPTS. The pages carry no TD lengths, 2-point tries or 60+ yard field goals, so
for RB/WR/TE and TQB the engine can only come in at or under CBS; a row where
it comes in OVER means a stat landed in the wrong column. K and DST rows
should match exactly unless a 60+ yard kick or a defensive 2-point return was
involved.

THE OUTPUT IS CBS DATA. It goes in `data/weekly/<season>/` (gitignored) or a
scratch folder, never in the public repo.
"""

import csv
import functools
import os
import re

import yaml

from sffl import cbs_weekly
from sffl.scoring import score_game

RESULTS_PROFILE = "sources/cbs-results.yaml"
GROUPS = ("RB-WR-TE", "TQB", "DST", "K")

# The 2025 game logs' header (data/weekly/2025/*.csv) plus fg_u20, a make of
# 1-19 yards, which pays 1 where fg_u30 pays 2. The 2025 files have no such
# column and load as they are: a missing stat reads as 0. Game logs written
# before 2026-12-22 have those makes summed into fg_u30; rebuild them.
COLUMNS = (
    "player_id", "name", "team", "pos", "week", "cbs_fpts",
    "pass_cmp", "pass_yds", "pass_td", "pass_int",
    "rush_yds", "rush_td", "rec_ct", "rec_yds", "rec_td",
    "xp_made", "fg_u20", "fg_u30", "fg_30_39", "fg_40_49", "fg_50_59",
    "fg_60", "fg_missed",
    "def_pa", "def_ya", "def_sack", "def_int", "def_fum_rec", "def_td",
    "def_safety",
)
STAT_COLUMNS = COLUMNS[6:]

# One CSV per position, as 2025 split them (RB.csv, WR.csv, ...).
POSITIONS = ("RB", "WR", "TE", "TQB", "DST", "K")

DID_NOT_PLAY = "-"
BYE = "BYE"

# How far a new copy of a week may be from an earlier one (`page_doubt`).
# Measured 2026-12-28 on the eight weeks of 2026 with two copies: no opponent,
# no player and no point total differed. Between two weeks at least 96% of the
# opponents and 38% of the point totals did.
PLAYED_TOLERANCE = 0.10
POINTS_TOLERANCE = 0.25
# With no earlier copy: how far outside the other weeks' range the number of
# players may be. They ran from 310 to 386; the season so far had 559.
RANGE_TOLERANCE = 0.25

_UNIT_RE = re.compile(r"^\d{4}-\d{2}-\d{2}-[a-z0-9-]+$")
_WEEK_DIR_RE = re.compile(r"^wk(\d{2})$")


def results_file(group):
    return "results-%s.txt" % group


def complete_units(week_dir):
    """The names of a week's units that hold all four results pages, oldest
    first."""
    return [u for u in sorted(os.listdir(week_dir))
            if _UNIT_RE.match(u) and all(
                os.path.isfile(os.path.join(week_dir, u, results_file(g)))
                for g in GROUPS)]


def find_results_units(season_dir):
    """{week: unit_path} for every week folder with a complete results unit.

    `season_dir` is `<archive>/<season>/cbs-weekly`. A unit counts only if it
    holds all four results pages; the latest-named one wins.
    """
    out = {}
    for name in sorted(os.listdir(season_dir)):
        m = _WEEK_DIR_RE.match(name)
        if not m:
            continue
        week_dir = os.path.join(season_dir, name)
        units = complete_units(week_dir)
        if units:
            out[int(m.group(1))] = os.path.join(week_dir, units[-1])
    return out


def _profile(profile_path):
    with open(profile_path) as fh:
        return yaml.safe_load(fh) or {}


def page_header(path):
    """The page's column labels: the lines from the last "ACTION" line before
    the first player row up to that row, blank lines dropped."""
    lines = []
    with open(path) as fh:
        for raw in fh:
            line = raw.strip()
            if raw.startswith("id=") or " • " in raw:
                break
            lines.append(line)
    starts = [i for i, line in enumerate(lines) if line == "ACTION"]
    if not starts:
        return []
    return [line for line in lines[starts[-1]:] if line]


def check_header(path, group, profile_path=RESULTS_PROFILE):
    """Raise ValueError unless the page's header matches `expect_header`."""
    groups = _profile(profile_path).get("groups", {})
    if group not in groups:
        raise ValueError("unknown group %r; %s defines %s"
                         % (group, profile_path, sorted(groups)))
    expected = [str(x) for x in groups[group].get("expect_header", [])]
    if not expected:
        raise ValueError("%s group %r has no expect_header"
                         % (profile_path, group))
    found = page_header(path)
    if found != expected:
        raise ValueError(
            "%s: the %s results page's columns are not the ones the map "
            "reads. Expected %s, found %s. The map is positional, so a moved "
            "column would read the wrong stat into every field; update "
            "sources/cbs-results.yaml from a real page before converting."
            % (path, group, " ".join(expected), " ".join(found) or "(none)"))


def _tails(path):
    """(player_id, name, opp, fpts_avg, fpts_total) for every player row, in
    the order `cbs_weekly.parse` returns them."""
    line_re = cbs_weekly.build_line_re([])
    out = []
    with open(path) as fh:
        for raw in fh:
            line = raw.rstrip("\n")
            if not line.strip():
                continue
            parsed = cbs_weekly._parse_row(line, line_re)
            if parsed is None:
                continue
            _avail, name, _pos, _team, _s1, _s2, tokens, player_id = parsed
            out.append((player_id, name, tokens[0].strip(),
                        tokens[-2].strip(), tokens[-1].strip()))
    return out


def parse_results_page(path, group, week, profile_path=RESULTS_PROFILE,
                       season=2026):
    """(rows, byes, skipped) from one results page.

    rows: one dict per PLAYED row, keyed by COLUMNS. byes: {team} whose rows
    say BYE. skipped: how many rows did not play.
    """
    check_header(path, group, profile_path)
    projections = cbs_weekly.parse(path, group, week,
                                   profile_path=profile_path, season=season)
    tails = _tails(path)
    if len(tails) != len(projections):
        raise ValueError("%s: %d rows parsed but %d row tails read"
                         % (path, len(projections), len(tails)))
    rows = []
    byes = set()
    skipped = 0
    seen = set()
    for p, (pid, name, opp, fpts_avg, fpts_total) in zip(projections, tails):
        if name != p.name or pid != p.player_id:
            raise ValueError("%s: row order differs between passes at %r"
                             % (path, p.name))
        if opp.upper() == BYE:
            byes.add(p.team)
        if fpts_avg == DID_NOT_PLAY:
            skipped += 1
            continue
        if not pid:
            raise ValueError("%s: %r played week %d but carries no CBS id"
                             % (path, p.name, week))
        if pid in seen:
            raise ValueError("%s: CBS id %s appears twice" % (path, pid))
        seen.add(pid)
        try:
            fpts = float(fpts_total)
        except ValueError:
            raise ValueError("%s: %r has non-numeric FPTS %r"
                             % (path, p.name, fpts_total))
        row = {"player_id": pid, "name": p.name, "team": p.team,
               "pos": p.pos, "week": week, "cbs_fpts": fpts}
        for col in STAT_COLUMNS:
            row[col] = p.stats.get(col, 0.0)
        rows.append(row)
    return rows, byes, skipped


@functools.lru_cache(maxsize=None)
def _read_unit(folder, week, season):
    """{group: ({CBS id: points} of who played, every row)} of the pages in
    `folder`. A page that is missing is left out; one that can't be read, or on
    which nobody played, is the kind of error instead: the parser's own words
    can quote a row. Read once per run: a unit never changes once it is there.
    """
    out = {}
    for group in GROUPS:
        path = os.path.join(folder, results_file(group))
        if not os.path.isfile(path):
            continue
        try:
            rows = parse_results_page(path, group, week, season=season)[0]
            out[group] = ({r["player_id"]: r["cbs_fpts"] for r in rows},
                          cbs_weekly.parse(path, group, week,
                                           profile_path=RESULTS_PROFILE,
                                           season=season))
            if not rows:
                out[group] = "nobody on it has played"
        except (OSError, ValueError) as exc:
            out[group] = "it doesn't read as a results page (%s)" \
                % type(exc).__name__
    return out


def _opponents_differ(a, b):
    """(teams with another opponent, teams on both pages)."""
    pages = {"a": a, "b": b}
    return (len(cbs_weekly.week_conflicts(pages)),
            cbs_weekly.shared_team_count(pages))


def page_doubt(page, earlier, others):
    """Why `page` can't be the week it was asked for, or "".

    CBS's results pages don't name their week, so a page is held against what
    is already on file, each a `_read_unit` entry: `earlier`, the same week's
    first copy, or without one `others`, {week: page} of the other weeks.
    """
    points, rows = page
    if earlier:
        old, old_rows = earlier
        differ, shared = _opponents_differ(old_rows, rows)
        if differ > cbs_weekly.WEEK_MISMATCH_RATIO * shared or not shared:
            return ("another week's page: %d of %d teams have another "
                    "opponent than in the earlier copy" % (differ, shared))
        if abs(len(points) - len(old)) > PLAYED_TOLERANCE * len(old):
            return ("%d players on it have played, %d in the earlier copy"
                    % (len(points), len(old)))
        both = set(points) & set(old)
        changed = sum(points[i] != old[i] for i in both)
        if changed > POINTS_TOLERANCE * len(both) or not both:
            return ("%d of %d players have other points than in the earlier "
                    "copy" % (changed, len(both)))
        return ""
    for week, (_points, other_rows) in sorted(others.items()):
        differ, shared = _opponents_differ(other_rows, rows)
        if shared and differ <= cbs_weekly.WEEK_MISMATCH_RATIO * shared:
            return "it has week %d's opponents" % week
    if others:
        counts = [len(p) for p, _rows in others.values()]
        if not (min(counts) * (1 - RANGE_TOLERANCE) <= len(points)
                <= max(counts) * (1 + RANGE_TOLERANCE)):
            return ("%d players on it have played, %d to %d in the other weeks"
                    % (len(points), min(counts), max(counts)))
        if sum(points.values()) > 2 * max(sum(p.values())
                                          for p, _rows in others.values()):
            return "its points are more than twice any other week's"
    return ""


def unit_doubts(folder, week, season, season_dir, day, taken=None):
    """{page file: why} for the results pages in `folder` that can't be filed
    as `week`'s. A missing page is not listed.

    They are held against the FIRST good copy of each week under `season_dir`,
    up to `day` ("YYYY-MM-DD"), when the pages were taken. A week's own job
    makes that one days after the games, while CBS still shows that week; a
    later copy could be a wrong page itself. `taken` is {week: folder} of the
    weeks accepted in the same run and not filed yet.
    """
    pages = _read_unit(folder, week, season)
    out = {results_file(g): p for g, p in pages.items() if isinstance(p, str)}

    def usable(where, wk):
        found = _read_unit(where, wk, season)
        good = len(found) == len(GROUPS) and not any(
            isinstance(p, str) for p in found.values())
        return found if good else None

    def first(wk):
        week_dir = os.path.join(season_dir, "wk%02d" % wk)
        names = complete_units(week_dir) if os.path.isdir(week_dir) else []
        for name in names:
            where = os.path.join(week_dir, name)
            if name[:10] <= day and not (
                    wk == week and os.path.realpath(where)
                    == os.path.realpath(folder)):
                found = usable(where, wk)
                if found:
                    return found
        return None

    earlier = first(week)
    others = {}
    if not earlier:
        for wk in range(1, 19):
            if wk != week:
                found = (usable(taken[wk], wk) if wk in (taken or {})
                         else first(wk))
                if found:
                    others[wk] = found
    for group, page in pages.items():
        if isinstance(page, str):
            continue
        why = page_doubt(page, earlier and earlier[group],
                         {wk: found[group] for wk, found in others.items()})
        if why:
            out[results_file(group)] = why
    return out


def _fmt(value):
    if isinstance(value, float) and value == int(value):
        return str(int(value))
    return str(value)


def build(season_dir, out_dir, weeks=None, profile_path=RESULTS_PROFILE,
          season=2026):
    """Convert every complete results unit under `season_dir` into game logs.

    Writes `<POS>.csv` (COLUMNS), `byes.csv` (team, week) and `weeks.csv`
    (week, unit, played rows) into `out_dir`. Returns a summary dict:
    {"weeks": {week: unit_name}, "rows": {pos: n}, "skipped": n,
     "missing": [weeks asked for with no complete unit]}.
    """
    units = find_results_units(season_dir)
    wanted = sorted(units) if weeks is None else sorted(weeks)
    missing = [w for w in wanted if w not in units]
    by_pos = {pos: [] for pos in POSITIONS}
    byes = []
    week_rows = []
    skipped = 0
    for week in wanted:
        if week not in units:
            continue
        unit = units[week]
        n_week = 0
        for group in GROUPS:
            rows, group_byes, group_skipped = parse_results_page(
                os.path.join(unit, results_file(group)), group, week,
                profile_path, season)
            skipped += group_skipped
            for row in rows:
                if row["pos"] not in by_pos:
                    raise ValueError("%s: unexpected position %r for %r"
                                     % (unit, row["pos"], row["name"]))
                by_pos[row["pos"]].append(row)
            n_week += len(rows)
            byes.extend((team, week) for team in group_byes)
        week_rows.append((week, os.path.basename(unit), n_week))

    if not os.path.isdir(out_dir):
        os.makedirs(out_dir)
    for pos, rows in by_pos.items():
        rows.sort(key=lambda r: (r["player_id"], r["week"]))
        with open(os.path.join(out_dir, "%s.csv" % pos), "w",
                  newline="") as fh:
            w = csv.writer(fh)
            w.writerow(COLUMNS)
            for row in rows:
                w.writerow([_fmt(row[c]) for c in COLUMNS])
    with open(os.path.join(out_dir, "byes.csv"), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(("team", "week"))
        for team, week in sorted(set(byes), key=lambda tw: (tw[1], tw[0])):
            w.writerow((team, week))
    with open(os.path.join(out_dir, "weeks.csv"), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(("week", "unit", "played_rows"))
        for row in week_rows:
            w.writerow(row)
    return {"weeks": {w: u for w, u, _n in week_rows},
            "rows": {pos: len(rows) for pos, rows in by_pos.items()},
            "skipped": skipped, "missing": missing}


def read_byes(out_dir):
    """{team: {week, ...}} from a `build` folder's byes.csv."""
    out = {}
    with open(os.path.join(out_dir, "byes.csv"), newline="") as fh:
        for row in csv.DictReader(fh):
            out.setdefault(row["team"], set()).add(int(row["week"]))
    return out


def read_weeks(out_dir):
    """The covered weeks, sorted, from a `build` folder's weeks.csv."""
    with open(os.path.join(out_dir, "weeks.csv"), newline="") as fh:
        return sorted(int(row["week"]) for row in csv.DictReader(fh))


def score_check(lg, lines):
    """Compare `score_game` with CBS's FPTS on played rows.

    `lines` are `weekly.WeeklyLine`s. Returns {pos: {"n", "exact", "under",
    "over"}}: under means the engine scored less than CBS (expected for
    offense: the pages carry no TD lengths or 2-point tries), over means more,
    which for any position points to a misread column.
    """
    out = {}
    for ln in lines:
        c = out.setdefault(ln.pos, {"n": 0, "exact": 0, "under": 0, "over": 0})
        diff = score_game(lg, ln.stats, ln.pos) - ln.cbs_fpts
        c["n"] += 1
        if abs(diff) < 1e-6:
            c["exact"] += 1
        elif diff < 0:
            c["under"] += 1
        else:
            c["over"] += 1
    return out
