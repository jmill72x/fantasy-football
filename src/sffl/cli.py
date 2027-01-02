"""Command line entry point.

    python -m sffl.cli ingest --source sources/draftsharks.yaml \
        --file "data/extracts/Draft Sharks/2026/rankings (1).csv" --year 2026
"""

import argparse
import collections
import csv
import hashlib
import os
import re
import sys
import textwrap
import warnings

from sffl.calibrate import load_curves
from sffl.fit import (DEFAULT_TQB_STARTERS, SeasonMismatchError,
                      UnverifiedPricesSeasonWarning, choose_policy,
                      format_policy_k, load_prices, policy_k_record,
                      policy_record)
from sffl.identity import NFL_TEAMS, normalize_name
from sffl.league import load_league
from sffl.market import assign_expected_prices, fit_price_curve
from sffl.offseason import JOBS as SCHEDULED_JOBS
from sffl.plan import pick_range, plan_bids, tie_cells
from sffl.pool import build_pool, score_season_calibrated
from sffl.render.intel import gather as gather_intel
from sffl.render.pdf import render_pdf
from sffl.render.rows import DEFAULT_BYES, build_rows, load_byes
from sffl.render.xlsx import render_xlsx
from sffl.silent import DEFAULT_BIDS, load_bid_history
from sffl.value import _pool_of, assign_dollars, assign_vorp, replacement_levels

DEFAULT_LEAGUE = "leagues/sffl/2026.yaml"

# `sffl alert`'s CBS URLs.
#
# ROSTER: bare /teams, with NO team number. CBS resolves it to whoever is
# logged in - identity-derived, so it can never drift onto another manager's
# team the way a hardcoded /teams/<N> could.
#
# PROJECTIONS: week-parameterised AND scope-parameterised. Built from
# --week and a group's CBS "scope" token rather than accepting a hardcoded
# URL, so a new week never requires editing a URL by hand (and can never
# silently run against last week's page because someone forgot to) and
# scoring an eighth lineup slot never requires a second hand-written URL
# literal that could drift out of sync with this one.
CLAIM_STAGE_URL = (
    "https://stripesfantasyfootballleague.football.cbssports.com"
    "/stats/stats-main?default_add=%s:%s")

CBS_LEAGUE_BASE = "https://stripesfantasyfootballleague.football.cbssports.com"
DEFAULT_TEAM_URL = CBS_LEAGUE_BASE + "/teams"
# `print_rows` IS LOAD-BEARING, not a tuning knob. Without it CBS returns
# exactly 100 player rows - its default page size - and every rostered
# player outside CBS's top 100 silently has NO projection at all. That is
# not hypothetical: the 2026-08-30 dry run had THREE of Jeff's thirteen
# (TreVeyon Henderson, Rhamondre Stevenson, Courtland Sutton) missing for
# exactly this reason, reported as "no projection row - data problem" when
# the real cause was a page-size cap nobody had looked for. It stayed
# invisible until the BENCH board started naming all thirteen, because the
# three were reserves and the digest only ever named the eight it started.
#
# 9999, NOT the 999 that CBS's own "All" pagination link uses: 999 was
# measured to still return 100 rows, while 9999 returns the full 1710-row
# RB/WR/TE universe (verified live 2026-08-30, and all 1710 parse). Applied
# to EVERY group, not just RB-WR-TE - K is currently 98 rows, two under the
# cap, and would begin truncating silently the moment CBS listed two more
# kickers.
PROJECTIONS_PAGE_ROWS = 9999
PROJECTIONS_URL_TEMPLATE = (
    CBS_LEAGUE_BASE + "/stats/stats-main/all:%s/%d:p/standard/projections"
    "?print_rows=%d")

# The four position-group pages `sffl alert` captures and merges into one
# pool, in the order they are captured - and the CBS URL "scope" token each
# one lives at, which is NOT always the same string as the group's own name
# (RB-WR-TE's scope is "RB:WR:TE", colon-joined; the others are their own
# name). `sources/cbs-weekly.yaml` owns what each group's PAGE COLUMNS mean;
# this dict is the only place that owns what each group's URL looks like -
# one mapping, so a fifth group later needs one new entry here, not a
# hand-written URL literal added at each call site.
ALERT_GROUPS = ("RB-WR-TE", "TQB", "K", "DST")
GROUP_SCOPES = {
    "RB-WR-TE": "RB:WR:TE",
    "TQB": "TQB",
    "K": "K",
    "DST": "DST",
}

# Which `PlayerProjection.pos` (and `cbs_roster` slot) values each group
# covers, when it succeeds. `_cmd_alert` uses this to tell a TRANSIENT
# failure (this run's page for K failed, so a K starter was not scored
# TODAY) apart from a PERMANENT scope limit (no group covers this position
# at all) - conflating the two, fixed 2026-08-30 after a reviewer caught it,
# made a K page that 404s for one run read as "this tool has never captured
# kickers," which is false and hides the actual, one-run, fixable failure.
GROUP_POSITIONS = {
    "RB-WR-TE": frozenset(("RB", "WR", "TE")),
    "TQB": frozenset(("TQB",)),
    "K": frozenset(("K",)),
    "DST": frozenset(("DST",)),
}


# Rest-of-season pages, for the Friday digest's trade block. Same scopes and
# the same row-count parameter as the weekly URL; only the period token
# differs. `restofseason` is CBS's own - verified live 2026-09-01, and
# pre-season it returns the same figures as `season`, which is what
# rest-of-season MEANS on day zero.
ROS_URL_TEMPLATE = (
    CBS_LEAGUE_BASE + "/stats/stats-main/all:%s/restofseason:p/standard/"
    "projections?print_rows=%d")

# The `-ROS` profile group for each weekly one. The rest-of-season pages
# carry an extra FPTS/G column, so reusing a weekly map reads every field one
# place out - see sources/cbs-weekly.yaml's REST OF SEASON block.
ROS_GROUPS = dict((g, g + "-ROS") for g in ALERT_GROUPS)


def _ros_url(group):
    """The CBS rest-of-season URL for one position group's page."""
    return ROS_URL_TEMPLATE % (GROUP_SCOPES[group], PROJECTIONS_PAGE_ROWS)


# THE WEEK A RUN PROJECTS. `--week` is the NFL week the run falls in, as
# `ops/run_alert.sh` computes it: a week runs Wednesday to Tuesday, so on a
# Tuesday it is the week JUST PLAYED. But the Tuesday run is the claim run -
# drop/add opens Tuesday, and the first claims run that night - so its
# projections, best lineup and waiver ranking are for the COMING week. Before
# 2026-10-20 Tuesday scored the week just played: its lineup, waiver gains
# and trade games-left were a week stale. Friday and Sunday project the week
# they fall in. Results (`--results-week`) are unaffected: Tuesday still takes
# the week just played. Clamped to 18, the last regular-season week.
def _projection_week(kind, week):
    """The NFL week a `kind` run's projections are for."""
    if kind == "tuesday":
        return min(18, week + 1)
    return week


def _projections_url(group, week):
    """The CBS weekly-projections URL for one position group's page.

    The ONLY function that turns a (group, week) pair into a URL - see
    PROJECTIONS_URL_TEMPLATE and GROUP_SCOPES above.
    """
    return PROJECTIONS_URL_TEMPLATE % (GROUP_SCOPES[group], week,
                                       PROJECTIONS_PAGE_ROWS)


# A week's ACTUAL results: the same stats-main page with `stats` in place of
# `projections`, same layout plus CBS's own FPTS. Verified live 2026-10-19:
# weeks 1 to 6 of 2026 were all served (week-1 opponents, real fantasy
# points). CBS drops per-week data when it rolls the season over, which is
# why `sffl collect` captures these every week instead of at season's end.
STATS_URL_TEMPLATE = (
    CBS_LEAGUE_BASE + "/stats/stats-main/all:%s/%d:p/standard/stats"
    "?print_rows=%d")


def _stats_url(group, week):
    """The CBS weekly actual-stats URL for one position group's page."""
    return STATS_URL_TEMPLATE % (GROUP_SCOPES[group], week,
                                 PROJECTIONS_PAGE_ROWS)


def _capture_keys(kind):
    """What one `sffl alert` run of `kind` can write to data/captures."""
    return (["roster"] + list(ALERT_GROUPS)
            + [ROS_GROUPS[g] for g in ALERT_GROUPS]
            + ["injuries-%s.json" % kind])


def _parse_weeks(text):
    """`1-5` or `1,3,4` -> [1, 2, 3, 4, 5] / [1, 3, 4]."""
    weeks = []
    for part in (text or "").split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            lo, hi = part.split("-", 1)
            weeks.extend(range(int(lo), int(hi) + 1))
        else:
            weeks.append(int(part))
    for w in weeks:
        if not 1 <= w <= 18:
            raise ValueError("week %d is outside 1-18" % w)
    return weeks


_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))


def _private_out_dir(out):
    """Refuse a folder that a git repo could track.

    What goes there is CBS data. Inside a git work tree (this checkout,
    another worktree of it, any other repo) it may only go under data/weekly/
    (tests/test_gitignore.py), and only when git says it ignores that folder
    there: any other answer refuses. Folders are compared as the
    disk sees them, so another spelling of the same folder is caught too.
    """
    import subprocess

    from sffl.shims import child_env

    path = os.path.realpath(os.path.expanduser(out))
    folder = path
    parents = []
    while True:
        if os.path.exists(os.path.join(folder, ".git")):
            weekly = os.path.join(folder, "data", "weekly")
            if any(p == weekly or os.path.exists(p) and os.path.exists(weekly)
                   and os.path.samefile(p, weekly) for p in parents[1:]):
                try:
                    answer = subprocess.run(
                        ["git", "-C", folder, "check-ignore", "-q", path],
                        capture_output=True, env=child_env(),
                        timeout=60).returncode
                except (OSError, subprocess.SubprocessError):
                    answer = None
                if answer == 0:
                    return path
                if answer != 1:    # 1: git says it does not ignore it
                    raise ValueError(
                        "refusing --out %s: git could not confirm that it "
                        "ignores this folder in the repo %s, and this is CBS "
                        "data. Check that git works there, or use a folder "
                        "outside any repo." % (out, folder))
            raise ValueError(
                "refusing --out %s: this is CBS data, the folder is inside "
                "the git repo %s, and this project's repo is public. Use "
                "data/weekly/<season>/ (gitignored) or a folder outside any "
                "repo." % (out, folder))
        if os.path.dirname(folder) == folder:
            return path
        parents.append(folder)
        folder = os.path.dirname(folder)


def _cmd_gamelogs(args):
    from sffl import gamelogs, weekly

    out = _private_out_dir(args.out)
    season_dir = os.path.join(os.path.expanduser(args.archive),
                              str(args.season), "cbs-weekly")
    weeks = _parse_weeks(args.weeks) or None
    summary = gamelogs.build(season_dir, out, weeks=weeks,
                             season=args.season)
    print("gamelogs: %s -> %s" % (season_dir, out))
    for week in sorted(summary["weeks"]):
        print("  week %2d  %s" % (week, summary["weeks"][week]))
    for line in summary["doubtful"]:
        print("  SKIPPED %s" % line)
    if summary["missing"]:
        print("  NO COMPLETE RESULTS UNIT for week(s) %s"
              % ", ".join(str(w) for w in summary["missing"]))
    print("  played rows: " + ", ".join(
        "%s %d" % (pos, summary["rows"][pos]) for pos in gamelogs.POSITIONS)
          + "; rows that did not play: %d" % summary["skipped"])

    lg = load_league(args.league)
    lines = []
    for pos in gamelogs.POSITIONS:
        lines.extend(weekly.load_weekly(os.path.join(out, "%s.csv" % pos)))
    check = gamelogs.score_check(lg, lines)
    print("  score check, the engine against CBS's FPTS (under is expected "
          "for offense: no TD lengths or 2-point tries on the page; over "
          "means a misread column):")
    for pos in gamelogs.POSITIONS:
        c = check.get(pos)
        if c:
            print("    %-4s n=%-5d exact %-5d under %-5d over %d"
                  % (pos, c["n"], c["exact"], c["under"], c["over"]))
    return 1 if summary["missing"] else 0


SEASON_PAGE_DIR = "~/.local/state/jarvis/reports"


def _cmd_season_page(args):
    import datetime

    from sffl import season_page

    lg = load_league(args.league)
    if not lg.week1 or not lg.last_week:
        raise ValueError("%s needs week1 (a date, without quotes or a time) "
                         "and last_week (a number)" % args.league)
    out = _private_out_dir(args.out)
    answers = os.path.expanduser(
        args.answers or os.path.join(
            SEASON_PAGE_DIR, "season-%d-answers.yaml" % lg.season))
    if not args.answers and not os.path.exists(answers):
        print("  no lineups from Jeff: there is no %s" % answers)
        answers = None
    season = season_page.build(
        lg, args.archive, args.logs,
        args.prices or "data/league/auction-rosters-%d.csv" % lg.season,
        args.tqb_starters or "identity/tqb-%d-starters.yaml" % lg.season,
        args.franchise, answers)
    text = season_page.render(season, lg.season, datetime.date.today(),
                              args.finish)
    os.makedirs(out, exist_ok=True)
    path = os.path.join(out, "season-%d.md" % lg.season)
    with open(path + ".new", "w", encoding="utf-8") as fh:
        fh.write(text)
    os.replace(path + ".new", path)
    print("wrote %s" % path)
    print("Missing:\n%s" % text.split("\n## Missing\n\n", 1)[1].rstrip())
    return 0


def _cmd_rb_flex_test(args):
    from sffl import fit, rbflex

    lg = load_league(args.league)
    board = rbflex.load_board(args.board)
    prices = fit.load_prices(args.prices,
                             tqb_starters_path=args.tqb_starters,
                             season=args.season)
    for line in rbflex.run(lg, board, prices, args.logs):
        print(line)
    return 0


def _capture_live_pages(pages, profile_dir, tmp, capture_fn):
    """Capture each (key, url) on its own, so one bad page loses only itself.

    Returns ({dest_name: path}, [(key, reason), ...]).
    """
    from sffl.capture import CaptureError

    got, bad = {}, []
    for key, url in pages:
        try:
            written = capture_fn({key: url}, tmp, profile_dir)
            got[key + ".txt"] = written[url]
        except (CaptureError, OSError) as exc:
            bad.append((key, str(exc)))
        except Exception as exc:  # one page's surprise never costs the others
            bad.append((key, "%s: %s" % (type(exc).__name__, exc)))
    return got, bad


def _cmd_collect(args, capture_fn=None, runner=None):
    """Copy this week's CBS pages to the archive, the Pi and the data repo.

    Run by ops/run_alert.sh AFTER the alert has been sent, never on a dry
    run. Three kinds of unit (see sffl.collect): the run's own captures
    (`--kind` with `--since`), a week's actual results captured live
    (`--results-week`), and a backfill of past weeks' projections and results
    (`--backfill-weeks`). Reads CBS, never writes it. Exit 1 if any step
    failed; the failure is printed and, with --notify, pushed.
    """
    import datetime
    import shutil
    import subprocess
    import tempfile

    from sffl import collect as col
    from sffl import gamelogs, outside
    from sffl.season_page import weeks_text

    if capture_fn is None:
        from sffl.capture import capture as capture_fn
    if runner is None:
        runner = subprocess.run

    lg = load_league(args.league)
    season = lg.season
    day = (datetime.date.fromisoformat(args.date) if args.date
           else datetime.date.today())
    # The profile's season decides where every unit is filed, so one that is
    # not the date's season says so here (the alert run before this one has
    # already put it on the digest). Warned, not refused: the end-of-season
    # sweep can run after March on purpose, and a week's pages filed under
    # the wrong season can be moved, while pages never kept cannot. Checked
    # against --date when one is given, else today (`sffl.season.today`).
    _season_mismatches(lg, args, day=day if args.date else None)
    units, steps, labels = [], [], []
    tmp = None
    try:
        if args.kind:
            if args.week is None or args.since is None:
                raise ValueError("--kind needs --week and --since")
            unit = col.unit_name(day, args.kind)
            # Filed under the week the pages ARE for: a Tuesday run's
            # projections are next week's (see `_projection_week`), while its
            # results unit below keeps `--results-week`, the week just played.
            pages_week = _projection_week(args.kind, args.week)
            keys = _capture_keys(args.kind)
            fresh, missing = col.fresh_files(args.captures, keys, args.since)
            # CBS's designation sidecars (`--cbs-designations`) go with their
            # pages when this run wrote them. Optional: a run without the flag
            # writes none, so an absent sidecar is never listed as missing.
            icons, _ = col.fresh_files(
                args.captures,
                [k + ".icons.json" for k in keys if not k.endswith(".json")],
                args.since)
            fresh.update(icons)
            if ("roster.txt" not in fresh
                    or not any(g + ".txt" in fresh for g in ALERT_GROUPS)):
                steps.append(col.Step(
                    "capture", unit, col.SKIPPED,
                    "this run did not refresh the roster and a projections "
                    "page, so there is nothing of this week's to keep (the "
                    "alert's own output says why)"))
            else:
                units.append((pages_week, unit, fresh, col.note_text(
                    "projections, roster and injuries captured by the %s "
                    "alert run" % args.kind, season, pages_week, unit,
                    missing)))
                labels.append("wk%02d %s" % (pages_week, unit))

        live, taken = [], {}
        season_dir = os.path.join(os.path.expanduser(args.archive),
                                  str(season), "cbs-weekly")
        if args.results_week:
            live.append((args.results_week, col.unit_name(day, "results"),
                         [("results-" + g, _stats_url(g, args.results_week))
                          for g in ALERT_GROUPS],
                         "actual results (CBS stats pages, with FPTS)"))
        for w in _parse_weeks(args.backfill_weeks):
            live.append((w, col.unit_name(day, "backfill"),
                         [(g, _projections_url(g, w)) for g in ALERT_GROUPS]
                         + [("results-" + g, _stats_url(g, w))
                            for g in ALERT_GROUPS],
                         "backfill: the week's projections and actual "
                         "results as CBS served them on %s" % day))
        # Before week 1 a Tuesday run asks for a week nobody has played yet.
        # Without the date: week 1 starts on 3 to 9 September, so its Tuesday
        # is never before the 9th, and the Tuesday before it never after the 8th.
        begun = day >= (lg.week1 or datetime.date(season, 9, 9))
        read, doubtful = [], []
        for w, unit, pages, what in live:
            tmp = tmp or tempfile.mkdtemp(prefix="sffl-collect-")
            wtmp = os.path.join(tmp, "wk%02d-%s" % (w, unit))
            got, bad = _capture_live_pages(pages, args.profile_dir, wtmp,
                                           capture_fn)
            for key, why in bad:
                steps.append(col.Step("capture", "wk%02d/%s %s" % (w, unit, key),
                                      col.FAILED, why[:300]))
            read.append((w, unit, what, wtmp, got, bad))
            if unit.endswith("-backfill"):
                taken[w] = wtmp
        for w, unit, what, wtmp, got, bad in read:
            # CBS's results pages don't name their week. One wrong page and
            # nothing of a backfill is filed: the rest is as doubtful. A week's
            # own copy is kept all the same: if the week's first copy is the
            # bad one, this is the good one. The game logs skip a doubtful one.
            backfill = unit.endswith("-backfill")
            doubts = {}
            if backfill or begun:
                doubts = gamelogs.unit_doubts(wtmp, w, season, season_dir,
                                              day.isoformat(), taken)
            for page, why in sorted(doubts.items()):
                step = col.Step(
                    "check", "wk%02d/%s %s" % (w, unit, page), col.FAILED,
                    ("the week was not filed: " if backfill else
                     "kept, but it may not be this week's: ") + why)
                steps.append(step)
                if not backfill:
                    doubtful.append((w, step))
            if doubts and backfill:
                continue
            if got:
                units.append((w, unit, got, col.note_text(
                    what, season, w, unit, [k + ".txt" for k, _ in bad])))
                labels.append("wk%02d %s" % (w, unit))

        if units:
            msg = "chore: automated: %s CBS pages, %s" % (
                season, ", ".join(labels))
            repo = (None if args.no_repo
                    else os.path.expanduser(args.data_repo))
            pi_host = None if args.no_pi else args.pi_host
            steps.extend(col.collect_units(
                units, os.path.expanduser(args.archive), season, repo=repo,
                pi_host=pi_host, push=not args.no_push, message=msg,
                runner=runner))
            col.find_backups(steps, season, repo, pi_host, runner)
        if args.results_week and begun:
            # A week with nothing good on file is said twice a week, while CBS
            # still serves it.
            have = gamelogs.find_results_units(season_dir, season)[0]
            gone = [w for w in range(1, args.results_week + 1)
                    if w not in have]
            # After the season a doubtful copy is most likely CBS rolling over.
            # Nothing is lost while the week has a good one: no failure then.
            ends = outside.season_ends(lg.week1, lg.last_week)
            for w, step in doubtful:
                if ends and day > ends and w in have:
                    step.status = col.SKIPPED
            if gone:                    # first: the note shows only six steps
                steps.insert(0, col.Step(
                    "check", "results", col.FAILED,
                    "no good copy on file for %s; John takes it by hand "
                    "(runbook, End of season)" % weeks_text(gone)))
    finally:
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)

    for s in steps:
        print(s.line())
    _say_mistyped(lg, args.league, args.notify)
    bad = col.failed(steps)
    if not bad:
        print("COLLECT DONE: %d unit(s), no failures" % len(units))
        return 0
    print("COLLECT FAILED: %d step(s) - see the lines above. This is only the "
          "data copy, not the alert." % len(bad))
    if args.notify:
        _notify_collect_failure(bad, args)
    return 1


def _cmd_rest(args):
    """`sffl rest`: does this scheduled job rest today? 10 when it does, and
    only then: any doubt is a warning in the .err file and the job works."""
    from sffl import offseason, outside, season

    try:
        lg = load_league(args.league)
        done = offseason.load_done()
        today = season.today()
        until = offseason.resting(args.job, today, lg, done)
        if until is None:
            return 0
        others = any(offseason.resting(job, today, lg, done) is None
                     for job in ("tuesday", "friday"))
    except Exception as exc:
        words = (str(exc).strip().splitlines() or [""])[0]
        print("WARN: can't tell whether the %s job rests (%s: %s); it works "
              "as always" % (args.job, type(exc).__name__, words[:200]),
              file=sys.stderr)
        return 0
    print("The season is over: the %s job rests until %s. Nothing is sent."
          % (args.job, until))
    outside.at_rest(args.dry_run, lg, until, others)
    return 10


def _swept_unit(season_dir, season, week, since):
    """The newest archived backfill of `week` from `since` on whose four
    results pages can be that week's, as its folder name, or None."""
    from sffl import collect as col
    from sffl import gamelogs

    folder = os.path.join(season_dir, col.week_dir(week))
    names = gamelogs.complete_units(folder) if os.path.isdir(folder) else []
    for name in reversed(names):
        if name.endswith("-backfill") and name[:10] >= since.isoformat() \
                and not gamelogs.filed_doubts(season_dir, week, season, name):
            return name
    return None


# A sweep stops reading after this and files what it has. The alarm in
# ops/run_gameday.sh, an hour later, is for a page that hangs.
SWEEP_READING_S = 2 * 3600


def _sweep_plan(args):
    """(league, today, the record of sweeps, those due, {week: the day its
    results must be from}, whether no job tries again after today)."""
    import datetime

    from sffl import offseason, season

    lg = load_league(args.league)
    today = season.today()
    done = offseason.load_done()
    due = offseason.due(today, lg, done)
    since = {}
    for sweep in due:                   # by day, so a week's latest day wins
        since.update((w, sweep.day) for w in sweep.weeks)
    last_try = bool(due) and offseason.resting(
        "login", today + datetime.timedelta(days=1), lg, done) is not None
    return lg, today, done, due, since, last_try


def _season_dir(args, lg):
    return os.path.join(os.path.expanduser(args.archive), str(lg.season),
                        "cbs-weekly")


def _weeks_left(args, lg, since):
    """The due weeks that are not in the archive."""
    return [w for w in sorted(since)
            if not _swept_unit(_season_dir(args, lg), lg.season, w, since[w])]


NO_COPY = "ot every backup copy could be made or checked."
NOT_FILED = "he Mac mini couldn't file or check every page."

# Where copying failed. `mini`: filing a page in the archive, or checking one
# there. `backup`: the Pi or the private repo. `damaged`: {week: where a good
# copy is (`collect.Step.backup`)} for the weeks whose copy in the archive no
# longer matches its checksum, which no later try mends.
CopyTrouble = collections.namedtuple("CopyTrouble", "mini backup damaged")
NO_TROUBLE = CopyTrouble(False, False, {})


def _copy_trouble(steps):
    """The `CopyTrouble` in the steps of `collect`."""
    from sffl import collect as col

    bad = col.failed(steps)
    where = [step.where for step in bad if step.damaged is None]
    found = {}
    for step in bad:
        if step.damaged is not None:
            found.setdefault(step.damaged, set()).add(step.backup)
    # One week can have two damaged copies. Its worst answer counts (none, then
    # not known, then each place), so no note promises what one of them lacks.
    damaged = {week: "" if "" in places else None if None in places
               else " and ".join(sorted(places))
               for week, places in found.items()}
    return CopyTrouble(
        "archive" in where, any(name != "archive" for name in where), damaged)


def _damage(damaged, rolled=False):
    """What `CopyTrouble.damaged` means for Jeff: "" or sentences, each about
    the weeks that are mended the same way. `rolled`: CBS has rolled over, so it
    can't give a week again."""
    from sffl.season_page import weeks_text

    alike = {}
    for week, backup in sorted(damaged.items()):
        alike.setdefault(backup, []).append(week)
    words = ""
    for backup, weeks in alike.items():
        # Two places are two copies, also of one week.
        copies, are, them, ones = (("copy", "is", "it", "a good one")
                                   if len(weeks) == 1
                                   and " and " not in (backup or "") else
                                   ("copies", "are", "them", "good ones"))
        words += " The Mac mini's own %s of %s %s damaged" % (
            copies, weeks_text(weeks), are)
        if backup:
            words += "; John puts %s back from %s." % (them, backup)
        elif backup is None:
            words += ("; whether there is a good backup couldn't be checked, "
                      "so John looks for one.")
        else:
            words += (", and neither the Pi nor the private repo has %s. John "
                      % ones + ("saves what can still be read." if rolled else
                                "takes %s from CBS again while CBS still has "
                                "%s." % (them, them)))
    return words


def _on_the_mini(trouble, rolled=False):
    """What went wrong on the mini itself: "" or sentences, the first of which
    starts with " The Mac mini"."""
    return (" T" + NOT_FILED if trouble.mini else "") + _damage(
        trouble.damaged, rolled)


def _stay(kept, trouble):
    """That an earlier sweep's copies of the weeks `kept` stay, and whether the
    Pi or the private repo may not have them all. Trouble on the mini has its
    own sentence, and then this one doesn't vouch for the mini. A damaged copy
    is not one that stays."""
    from sffl.season_page import weeks_text

    kept = [w for w in kept if w not in trouble.damaged]
    if not kept:
        return " N" + NO_COPY if trouble.backup else ""
    return " The earlier copies of %s stay%s" % (
        weeks_text(kept), "." if not trouble.backup else
        "%s, but n%s" % ("" if trouble.mini else " on the Mac mini", NO_COPY))


def _ending(last_try, finished=False, damaged=False, more=True, news=True):
    """What happens next. `finished`: everything is in and copied. `damaged`: a
    copy on the mini is, and a morning mends only what else there is, if there
    is any `more`. `news`: whether a note follows once that is mended."""
    if not last_try:
        if damaged and not more:
            return ""
        return " It tries %sagain each morning at 9:00 AM.%s" % (
            "the rest " if damaged else "",
            " You hear from it when that changes." if news else "")
    return " That was the last try by itself" + (
        ", and nothing is left to do." if finished
        else "; John takes it by hand.")


def _what_next(left, kept, last_try, trouble=NO_TROUBLE):
    """The end of a line about a sweep that isn't finished. `kept`: the weeks of
    `left` an earlier sweep has. They are not missing, only not newer. Only the
    last try names a backup copy that failed: on any other day the next morning
    makes it."""
    from sffl.season_page import weeks_text

    if not last_try:
        return _ending(last_try, damaged=bool(trouble.damaged))
    gone = [w for w in left if w not in kept]
    return ((" Still missing: %s." % weeks_text(gone) if gone else "")
            + _stay(kept, trouble)
            + _ending(last_try, finished=not left and not any(trouble)))


def _failed_title(left, kept, trouble):
    """The title of a note about an unfinished sweep. "Missing" is only for a
    week that no sweep has. `left` is None when that can't be told."""
    if left is None or len(kept) < len(left):
        return "Season numbers missing"
    return ("A copy of the season's numbers failed" if any(trouble)
            else "The season's last numbers")


def _say_failed_sweep(title, words, about, due, last_try, damaged=None):
    """Send Jeff the note about an unfinished sweep, unless the last one was
    `about` the same thing: a CBS that stays as it is would send it twelve
    mornings in a row. The last try always speaks. Returns `deliver`'s
    problems; only a note that went out is remembered, with the season and the
    `due` sweeps' days, so it can't silence next January's first one.

    `damaged`: `CopyTrouble.damaged`, whose weeks are in `about`. Another
    answer for one of them is news too, but "couldn't be checked" is no answer:
    a Pi that comes and goes would send a note each time. So each week is held
    against the last answer it had this season. After none at all, only that
    neither place has a good copy is news."""
    from sffl import offseason, season

    year = "%d " % season.season_for(season.today())
    about = "%s%s: %s" % (year, [s.day.isoformat() for s in due], about)
    done = offseason.load_done()
    last = done.get("backups")
    last = last if isinstance(last, dict) and str(
        done.get("said")).startswith(year) else {}
    backups = {str(week): last.get(str(week)) if backup is None else backup
               for week, backup in (damaged or {}).items()}
    moved = any(backup != last.get(week)
                and (backup == "" or last.get(week) is not None)
                for week, backup in backups.items())
    problems = _tell_once("said", about, title, words, last_try or moved,
                          backups=backups)
    if problems is None:
        print("SWEEP: the same as the last note, so nothing was sent")
        return []
    return problems


def _tell_once(key, about, title, words, always=False, **also):
    """Send Jeff a `collect-failed` note, unless the last one on record under
    `key` was `about` the same thing: then None. Else `deliver`'s problems; only
    a note that went out is recorded. `also` is recorded with it, and when none
    was needed."""
    from sffl import offseason
    from sffl.notify import deliver

    problems = None
    if offseason.load_done().get(key) != about or always:
        # All of it, for the log: the ntfy may send Jeff there.
        print("NOTE: %s. %s" % (title, words))
        problems = deliver("collect-failed", title, words, severity="info")
    if not problems:
        _note_down(**dict(also, **{key: about}))
    return problems


def _note_down(**changes):
    """Change what the sweeps' record says about the notes; an empty value takes
    its key out. Without a change nothing is written. A record that can't be
    written costs one more note, never the job."""
    from sffl import offseason

    done = offseason.load_done()
    new = {key: value for key, value in dict(done, **changes).items()
           if value or key not in changes}
    if new != done:
        try:
            offseason.save_done(new)
        except Exception as exc:
            print("WARN: the note was not recorded (%s)" % type(exc).__name__,
                  file=sys.stderr)


def _say_mistyped(lg, path, tell):
    """Name what can't be read in the league file at `path` (`lg.mistyped`): in
    the log every time and, with `tell`, to Jeff once. `collect` and the 09:00
    job share the record, so he hears it from one of them. With nothing mistyped
    the record is cleared: the same mistake made again is news."""
    if not lg.mistyped:
        if tell:
            _note_down(mistyped=None)
        return
    print("WARN: %s: %s can't be read and counts as missing. A date goes in "
          "bare, without quotes or a time, and a week as a number"
          % (path, ", ".join(lg.mistyped)), file=sys.stderr)
    if tell:
        what = " and ".join(
            {"week1": "the week-1 date", "last_week": "the last week",
             "trade_deadline": "the trade deadline"}[key]
            for key in lg.mistyped)
        _tell_once(
            "mistyped", "%d %s" % (lg.season, [
                (key, str(lg.raw[key])) for key in lg.mistyped]),
            "The league file has a typing mistake",
            "In the %d league file %s can't be read, so for now the jobs work "
            "without it. CBS's weekly pages are still collected. John corrects "
            "it; there is nothing for you to do." % (lg.season, what))


def _all_blank(left, refused):
    """Whether nobody has played on all four pages of every missing week."""
    from sffl import gamelogs

    return all(list(refused.get(w, {}).values())
               == [gamelogs.NOBODY] * len(gamelogs.GROUPS) for w in left)


def _only_blank(weeks, shown, refused):
    """Whether CBS gave a page of `weeks`, and nobody has played on any it gave.
    A page that didn't load says nothing. `shown`: {week: the pages it gave}."""
    from sffl import gamelogs

    whys = [refused.get(w, {}).get(page)
            for w in weeks for page in shown.get(w, ())]
    return bool(whys) and all(why == gamelogs.NOBODY for why in whys)


def _earlier_copies(args, lg, since, left):
    """{week: its unit of an earlier sweep}, for the weeks of `left` that have
    one."""
    from sffl import offseason

    earlier = {}
    for w in left:
        first = min(s.day for s in offseason.sweeps(lg) if w in s.weeks)
        unit = first < since[w] and _swept_unit(_season_dir(args, lg),
                                                lg.season, w, first)
        if unit:
            earlier[w] = unit
    return earlier


def _never_copied(lg, done, kept):
    """The (week, unit) of `kept` whose other copies may not all be made. A
    sweep is recorded in `done` only once they are, so a Pi that is down on the
    last morning is no news about a unit from before that."""
    from sffl import offseason

    units = []
    for w, unit in sorted(kept.items()):
        first = min(s.day for s in offseason.sweeps(lg) if w in s.weeks)
        if unit[:10] > str(done.get(first.isoformat(), "")):
            units.append((w, unit))
    return units


def _copy_swept(args, lg, weeks, units, runner):
    """Make the other copies of the archived `units`, [(week, unit)], on the Pi
    and in the private repo; one that is there is checked. Returns the steps.
    `weeks`: the sweep's, for the commit message."""
    import subprocess

    from sffl import collect as col

    if not units:
        return []
    return col.collect_units(
        [(w, unit, {}, "") for w, unit in units],
        os.path.expanduser(args.archive), lg.season,
        repo=os.path.expanduser(args.data_repo), pi_host=args.pi_host,
        message="chore: automated: %s CBS pages, sweep of weeks %d to %d"
                % (lg.season, weeks[0], weeks[-1]),
        runner=runner or subprocess.run)


def _find_backups(args, lg, steps, runner):
    """`collect.find_backups` for the steps of a sweep."""
    import subprocess

    from sffl import collect as col

    col.find_backups(steps, lg.season, os.path.expanduser(args.data_repo),
                     args.pi_host, runner or subprocess.run)


def _copy_kept(args, lg, weeks, done, kept, runner, more=()):
    """The last try's copies of the weeks an earlier sweep has: `kept`, and the
    (week, unit)s of `more`. What a recorded sweep already copied isn't made
    again, but the mini's own copy of it is still held against its checksum,
    which needs the Pi and the private repo only if it fails. Returns the
    steps."""
    from sffl import collect as col

    units = _never_copied(lg, done, kept)
    steps = _copy_swept(args, lg, weeks, list(more) + units, runner)
    for w, unit in sorted(kept.items()):
        if (w, unit) not in units:
            # It is there, so this only checks it.
            step, _path = col.to_archive(
                {}, "", os.path.expanduser(args.archive), lg.season, w, unit)
            steps.append(step)
    return steps


def _first_blank(first, due, today, blank, other):
    """The day CBS first looked rolled over, as "YYYY-MM-DD", or None. It has
    rolled over when that is before today: on one morning it can also be CBS's
    statistics being down.

    `first`: the day on record; one from before the `due` sweeps is last
    January's. `blank`: it looks so today. `other`: a page CBS gave today shows
    anything else, which starts the count again. A page that didn't load, or a
    morning without any, says nothing."""
    if other:
        return None
    if isinstance(first, str) and max(
            s.day for s in due).isoformat() <= first <= today.isoformat():
        return first
    return today.isoformat() if blank else None


def _why_missing(left, shown, refused, unread):
    """(kind, words): what CBS showed for the weeks that are not in, in Jeff's
    words, and not what it means. They name only weeks CBS gave a page of, or a
    wrong one. `unread`: whether a page did not come at all. Blank pages are
    said first, and one lost page or week among them leaves the kind as it is,
    so it is no other news."""
    from sffl.season_page import weeks_text

    if not refused:
        return "", ""
    if _only_blank(left, shown, refused):
        seen = [w for w in left if shown.get(w)]
        return "blank", (
            " CBS shows nobody as having played in %s." % weeks_text(seen)
            + (" CBS didn't give every page."
               if unread and len(seen) < len(left) else ""))
    if unread:
        return "unread", " CBS didn't give every page."
    return "wrong", (" What CBS shows for %s can't be right."
                     % weeks_text(sorted(refused)))


def _say_stopped(args, runner=None):
    """Tell Jeff that a sweep broke or was ended. What can't be found out never
    stops the note. On the last try it first makes the copies: the sweep may not
    have come to them, and no later morning does."""
    first = "The sweep for the season's last numbers stopped before it finished"
    rest = (". It tries again each morning at 9:00 AM until the jobs rest; "
            "after that John takes it by hand.")
    left, kept, due, last_try, trouble = None, {}, [], False, NO_TROUBLE
    try:
        lg, _today, done, due, since, last_try = _sweep_plan(args)
        if since:
            left = _weeks_left(args, lg, since)
            kept = _earlier_copies(args, lg, since, left)
            if last_try:
                # Until the copies are made.
                trouble = NO_TROUBLE._replace(backup=True)
                units = [(w, _swept_unit(_season_dir(args, lg), lg.season, w,
                                         day))
                         for w, day in sorted(since.items()) if w not in left]
                try:
                    steps = _copy_kept(args, lg, sorted(since), done, kept,
                                       runner, more=units)
                    _find_backups(args, lg, steps, runner)
                    for step in steps:
                        print(step.line())
                    trouble = _copy_trouble(steps)
                except Exception as exc:
                    print("WARN: sweep: the copies broke off (%s)"
                          % type(exc).__name__, file=sys.stderr)
            rest = ": %d of %d results are in.%s%s" % (
                len(since) - len(left), len(since), _on_the_mini(trouble),
                _what_next(left, kept, last_try, trouble))
    except Exception as exc:
        print("WARN: sweep: can't tell what is in (%s)" % type(exc).__name__,
              file=sys.stderr)
    _say_failed_sweep(_failed_title(left, kept, trouble), first + rest,
                      "stopped %s" % left, due, last_try)


def _cmd_sweep(args, capture_fn=None, runner=None):
    """`sffl sweep`: the season's last copies, on the days the league profile
    names. Run by ops/run_gameday.sh after each morning's sign-in check; on a
    day with nothing due it does and says nothing.

    A week is in once a backfill unit with four good results pages, taken on or
    after the sweep's day, is in the archive, and it goes there as soon as it
    is read. A later try first makes the copies that failed, signed in or not,
    and then takes only the weeks that are not in. A sweep is recorded once
    every week is in and every copy was made, or CBS has rolled over, seen on
    two mornings, and an earlier sweep has what is missing. Jeff gets one line
    either way, also when it breaks or (`--stopped`) when the script's alarm
    ended it, but not the same bad news every morning.
    """
    import traceback

    try:
        if args.stopped:
            raise TimeoutError
        lg = load_league(args.league)
        # Without them no sweep can be told to be due, on any day.
        blind = {"week1", "last_week"} & set(lg.mistyped)
        if blind or not lg.mistyped:
            _say_mistyped(lg, args.league, not args.dry_run)
        if blind:
            return 1
        return _sweep(args, capture_fn, runner)
    except Exception as exc:
        # The kind of error and where: its words could quote a page's row.
        traceback.print_tb(exc.__traceback__)
        print("ERROR: sweep: stopped by %s" % type(exc).__name__,
              file=sys.stderr)
        if not args.dry_run:
            _say_stopped(args, runner)
        return 1


def _sweep(args, capture_fn, runner):
    import shutil
    import tempfile
    import time

    from sffl import collect as col
    from sffl import gamelogs, offseason
    from sffl.notify import deliver
    from sffl.season_page import weeks_text

    if capture_fn is None:
        from sffl.capture import capture as capture_fn

    lg, today, done, due, since, last_try = _sweep_plan(args)
    if not due:
        return 0
    weeks = sorted(since)
    name = "Weeks %d to %d" % (weeks[0], weeks[-1])
    if args.dry_run:
        print("dry run: %s are due; nothing was read or sent" % name)
        return 0

    archive = os.path.expanduser(args.archive)
    season_dir = _season_dir(args, lg)
    unit = col.unit_name(today, "backfill")
    steps = []
    refused, unread = {}, []            # {week: {page: why}}; weeks cut short
    shown = {}                          # {week: the pages CBS gave}

    def copy(units):
        steps.extend(_copy_swept(args, lg, weeks, units, runner))

    def refuse(w, bad):
        if bad:
            refused[w] = bad
        for page, why in sorted(bad.items()):
            print("SWEEP week %d not in: %s: %s" % (w, page, why[:300]))

    def file(w, folder, results, taken):
        """Check a week that was read whole, and archive it. True if it is."""
        bad = gamelogs.unit_doubts(folder, w, lg.season, season_dir,
                                   today.isoformat(), taken)
        refuse(w, bad)
        if bad:
            return False
        # What CBS says it had projected: kept when it still serves it.
        more, lost = _capture_live_pages(
            [(g, _projections_url(g, w)) for g in ALERT_GROUPS],
            args.profile_dir, folder, capture_fn)
        step, path = col.to_archive(dict(results, **more), col.note_text(
            "backfill: the week's projections and actual results as CBS "
            "served them on %s" % today, lg.season, w, unit,
            [key + ".txt" for key, _why in lost]), archive, lg.season, w, unit)
        steps.append(step)
        return path is not None

    def read(todo, tmp):
        """Read the weeks, and return the ones that were archived."""
        filed, taken, alone = [], {}, []
        started = time.monotonic()
        for w in todo:
            if time.monotonic() - started > SWEEP_READING_S:
                print("SWEEP stopped: out of time before week %d" % w)
                break
            folder = os.path.join(tmp, col.week_dir(w))
            results, lost = _capture_live_pages(
                [("results-" + g, _stats_url(g, w)) for g in ALERT_GROUPS],
                args.profile_dir, folder, capture_fn)
            if lost:
                unread.append(w)
                refuse(w, dict(gamelogs.unit_doubts(
                    folder, w, lg.season, season_dir, today.isoformat()),
                    **{key + ".txt": why for key, why in lost}))
            if not results:
                print("SWEEP stopped: CBS gave no page at all")
                break
            shown[w] = sorted(results)
            if w in with_copy:
                if not lost and file(w, folder, results, {}):
                    filed.append((w, unit))
                continue
            taken[w] = folder
            if not lost:
                alone.append((w, folder, results))
        for w, folder, results in alone:
            if file(w, folder, results, taken):
                filed.append((w, unit))
        return filed

    # Before anything asks for the sign-in: these need no CBS, and a sign-out on
    # the last morning must not pass over a copy that is missing.
    have = {w: _swept_unit(season_dir, lg.season, w, since[w]) for w in weeks}
    copy([(w, have[w]) for w in weeks if have[w]])
    if args.check_rc == 3 and not last_try and (
            not all(have.values()) or col.failed(steps)):
        for step in steps:
            print(step.line())
        # The check has just told Jeff, in words of its own for these days.
        print("%s wait: CBS is signed out." % name)
        return 0
    blank = done.get("blank")
    if args.check_rc != 3:
        if blank:
            # Off the record until this morning is done: one that breaks may
            # have shown anything. Only a note hangs on it, so it stops nothing.
            try:
                offseason.save_done(
                    {k: v for k, v in done.items() if k != "blank"})
                del done["blank"]
            except Exception as exc:
                print("WARN: sweep: the blank morning stays on record (%s)"
                      % type(exc).__name__, file=sys.stderr)
        # Not only on 0: 4 can mean no more than a team page that shows no
        # week any longer, and the results pages find a sign-out themselves.
        todo = [w for w in weeks if not have[w]]
        # Each morning starts one week further on, so a page that hangs every
        # time can't keep the weeks after it out.
        turn = (today - max(since.values())).days % (len(todo) or 1)
        # A week without an earlier copy can only be held against the other
        # weeks, so it comes last and is filed once all of those are read.
        with_copy = {w for w in todo if gamelogs.references(
            w, lg.season, season_dir, today.isoformat())}
        todo = sorted(todo[turn:] + todo[:turn],
                      key=lambda w: w not in with_copy)
        tmp = tempfile.mkdtemp(prefix="sffl-sweep-")
        try:
            copy(read(todo, tmp))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    left = _weeks_left(args, lg, since)
    n = len(weeks) - len(left)
    # A week that came in today says CBS had not rolled over.
    other = bool(shown) and not _only_blank(shown, shown, refused)
    kept = _earlier_copies(args, lg, since, left)
    earlier = kept if len(kept) == len(left) and not other \
        and _all_blank(left, refused) else {}
    # No morning after the last try makes a copy that is missing, so it makes
    # them whatever CBS showed.
    if last_try:
        steps.extend(_copy_kept(args, lg, weeks, done, kept, runner))
    else:
        copy(sorted(earlier.items()))
    _find_backups(args, lg, steps, runner)
    trouble = _copy_trouble(steps)
    for step in steps:
        print(step.line())
    first = _first_blank(blank, due, today, bool(earlier), other)
    if first != done.get("blank"):
        done["blank"] = first
        offseason.save_done(done)
    if earlier and first == today.isoformat():
        print("SWEEP: nobody has played on any page of the missing weeks. If a "
              "later morning shows the same, CBS has rolled over.")
        earlier = {}

    if (earlier or not left) and not any(trouble):
        for key in ("said", "backups", "blank"):
            done.pop(key, None)
        done.update((s.day.isoformat(), today.isoformat()) for s in due)
        offseason.save_done(done)
        words = "%s are in: %d of %d results." % (name, n, len(weeks))
        if earlier:
            words = ("CBS has rolled over to the next season. The earlier "
                     "copies of %s stay, so nothing is missing."
                     % weeks_text(left))
        print("SWEEP: %s" % words)
        problems = deliver("season-sweep", "The season's last numbers", words,
                           severity="info")
        rc = 0
    else:
        # What went wrong on the mini, for telling whether a note is news. Where
        # a good copy is counts too (`_say_failed_sweep`).
        kind = (" mini" if trouble.mini else "") + (
            " damaged %s" % sorted(trouble.damaged) if trouble.damaged else "")
        if earlier or not left:         # nothing but a copy is missing
            if earlier:
                words = ("CBS has rolled over to the next season."
                         + _on_the_mini(trouble, rolled=True)
                         + _stay(kept, trouble))
            elif trouble.mini or trouble.damaged:
                words = "%s are in, but t%s%s" % (
                    name, _on_the_mini(trouble)[2:], _stay({}, trouble))
            else:
                words = "%s are in on the Mac mini, but n%s" % (name, NO_COPY)
            # A backup copy that couldn't be made or checked is news only when
            # nothing else is wrong. Next to trouble on the mini it is a Pi that
            # comes and goes.
            kind = ("rolled over" if earlier else "in") + (kind or " backup")
            rest = _ending(last_try, damaged=bool(trouble.damaged),
                           more=trouble.mini or trouble.backup,
                           news=trouble.mini or not trouble.damaged)
        else:
            seen, why = _why_missing(left, shown, refused, unread)
            kind = seen + kind
            why += _on_the_mini(trouble)
            words = "%s are not all in: %d of %d results.%s" % (
                name, n, len(weeks), why)
            # The title goes by the words.
            trouble = trouble._replace(backup=trouble.backup and last_try)
            rest = _what_next(left, kept, last_try, trouble)
        print("ERROR: sweep: %s" % words, file=sys.stderr)
        print("SWEEP: %s" % words)
        problems = _say_failed_sweep(
            _failed_title(left, kept, trouble), words + rest,
            "%s, %d in, %s %s" % (name, n, kind, left), due, last_try,
            trouble.damaged)
        rc = 1
    if problems:
        print("ERROR: sweep: delivery: %s" % ", ".join(problems),
              file=sys.stderr)
    return 1 if problems else rc


def _notify_collect_failure(bad, args):
    """Send Jeff a short failure note the way the digests go. Never raises.

    `info`: nothing was overwritten, and the rerun is not his to do, so it may
    wait for a quiet moment. It says the digest went out only when the alert
    before it exited 0 (`--alert-rc`). Any other exit can mean a digest that
    went out short or none at all, so the note claims neither.
    """
    from sffl.notify import deliver

    title = "SFFL data collection FAILED"
    if args.alert_rc is None:
        first = "Copying this week's CBS pages did not fully work:"
    elif args.alert_rc == 0:
        first = ("The digest went out; copying this week's CBS pages did not "
                 "fully work:")
    else:
        first = ("The alert before this had a problem too (exit %d), so its "
                 "digest may be short or missing. Copying this week's CBS "
                 "pages did not fully work:" % args.alert_rc)
    lines = [first]
    for s in bad[:6]:
        lines.append("- %s %s: %s" % (s.where, s.unit, s.detail[:160]))
    words = "Nothing was overwritten." + _damage(_copy_trouble(bad).damaged)
    # A rerun mends neither a doubtful page nor a damaged copy on the mini.
    if not any(s.where == "check" or s.damaged is not None for s in bad):
        words += (" Rerunning the same collect fills in only the missing "
                  "copies.")
    lines.append(words)
    deliver("collect-failed", title, "\n".join(lines), severity="info")


def _banner(title, body):
    """Print an unmissable block. Used where a run must SAY what it could not check.

    Wrapped and indented rather than one long line because the messages that
    matter here are paragraphs, and a paragraph printed as a single 600-column
    line is, in a terminal, a way of not saying it.
    """
    print("")
    print("  ** %s **" % title)
    for line in textwrap.wrap(body, 74):
        print("     " + line)
    print("")


def _warn_top_anchors(lg, pool, curves, curves_path):
    """Say which projections sit near or past a calibration curve's top anchor.

    The rule is `sffl.pool.top_anchor_flags`'s docstring. Past the top anchor
    `expected_points` pays the anchor's value and no more, so a board built
    from a stronger projection than the curves ever saw is understated with
    no error anywhere (08-28 audit: ~$13 on a 100-yd/game RB). Printed on
    every curves run, a clean pass included, so a run that says nothing has
    not been checked. Returns the flags.
    """
    from sffl.pool import ANCHOR_NEAR_FRACTION, top_anchor_flags
    flags = top_anchor_flags(lg, pool, curves)
    pct = int(round(ANCHOR_NEAR_FRACTION * 100))
    source = os.path.basename(curves_path)
    if not flags:
        print("  curve top-anchor check (%s): no projection within %d%% of "
              "a curve's top anchor\n" % (source, pct))
        return flags
    players = len(set((f.name, f.team, f.pos) for f in flags))
    past = len(set((f.name, f.team, f.pos) for f in flags if f.past))
    _banner(
        "PROJECTIONS NEAR A CURVE'S TOP ANCHOR",
        "%d player(s) have a projected per-game mean within %d%% of, or "
        "beyond, the top anchor of a calibration curve in %s (%d of them "
        "beyond it). Beyond the top anchor the curve pays the anchor's value "
        "and nothing more, so a PAST row's season points, MY$ and EST$ are "
        "understated by whatever the league's bands would pay past that "
        "point. A NEAR row is still inside the curve, but a slightly "
        "stronger projection would be capped the same way, silently. The "
        "remedy is curves built from data that reaches that far (runbook "
        "step 6), not a hand adjustment."
        % (players, pct, source, past))
    print("  %-24s %-4s %-4s %-9s %9s %9s %7s %s"
          % ("player", "team", "pos", "stat", "mean/gm", "anchor",
             "share", "status"))
    for f in sorted(flags, key=lambda f: (-f.share, f.name, f.stat)):
        print("  %-24s %-4s %-4s %-9s %9.1f %9.1f %6.0f%% %s"
              % (f.name[:24], f.team, f.pos, f.stat, f.mean, f.anchor,
                 f.share * 100, "PAST" if f.past else "NEAR"))
    print("")
    return flags


def _season_mismatches(lg, args, year=None, day=None, week1=None):
    """The season-bound values this run uses that are not for its season.

    The run's season is `year` (a command's --year) when given, else the
    season of `day` (default: today). Checks the league profile always, the
    bye file when the command takes --byes, and the alert's week-1 date when
    one was passed. Prints a banner for each and returns them; `sffl.season`
    says exactly what counts as stale, and why none of this refuses to run.
    Silent for every 2026 run.
    """
    from sffl import season

    run, basis = season.run_season(year=year, day=day)
    found = [season.check("league profile", args.league, lg.season, run,
                          basis)]
    byes = getattr(args, "byes", None)
    if byes:
        found.append(season.check("bye file", byes, season.file_season(byes),
                                  run, basis))
    if week1 is not None:
        found.append(season.check(
            "week-1 date", "%s (ops/run_alert.sh, WEEK1)" % week1.isoformat(),
            season.season_for(week1), run, basis))
    found = [m for m in found if m is not None]
    for m in found:
        _banner(season.title(m), season.detail(m))
    return found


def _iso_date(text):
    """argparse type: a YYYY-MM-DD date."""
    import datetime

    return datetime.date.fromisoformat(text)


def _iso_minute(text):
    """argparse type: a YYYY-MM-DDTHH:MM moment, in this Mac's own time."""
    import datetime

    return datetime.datetime.strptime(text, "%Y-%m-%dT%H:%M")


def _load_prices_announcing(path, tqb_starters_path, season):
    """`fit.load_prices`, with its unverifiable-season warning PRINTED.

    `load_prices` raises the warning so no caller can bypass it (Decision 3),
    but a `warnings.warn` is easy to miss in a terminal full of a valuation's
    own output - and this particular silence is the exact thing the branch
    exists to end. So the CLI catches it and prints it as a banner, in the
    same stream as the numbers it qualifies.

    Only this module's own warning is intercepted. Anything else raised
    inside is re-emitted untouched: swallowing an unrelated DeprecationWarning
    to make room for this one would be the same mistake in miniature.
    """
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        prices = load_prices(path, tqb_starters_path=tqb_starters_path,
                             season=season)
    for w in caught:
        if issubclass(w.category, UnverifiedPricesSeasonWarning):
            _banner("UNVERIFIED PRICES SEASON", str(w.message))
        else:
            warnings.warn_explicit(w.message, w.category, w.filename, w.lineno)
    return prices


def _value_pool(lg, args):
    """Build a pool and run it through the full valuation path: vendor
    extract -> calibration curves -> replacement policy -> VORP/dollars ->
    (if prices are supplied) the market price curve.

    Shared by cmd_value and cmd_render so the two commands can never price
    the same player differently - duplicating this path would let a fix or a
    calibration change land in one command's copy and not the other's.

    Returns (pool, curve, prices, market) on success. `market` is the loaded
    `MarketModel` (see `sffl.market_model.load`) when this run applied one via
    `--market`, else None - callers that need to name which model priced the
    board (see `sffl.render.intel.gather`'s `market=` argument) must carry
    this fourth element out; the 3-tuple this used to return had no way to.
    Returns None after printing why on the one recoverable failure
    (`--policy fit` without `--prices`) - the caller should print nothing
    further and return 1.

    `--market <path>` APPLIES a model persisted earlier by `fit-market`
    instead of fitting one from `--prices` in this run. The two are mutually
    exclusive: one fits, one applies, and asking for both in a single run is
    the exact confusion this split exists to end. With a model supplied, its
    persisted policy is used (`choose_policy` never runs, so `--policy fit`
    needs no prices at all) and its persisted curve is applied directly -
    `prices` stays None, matching the "no --prices supplied" shape everywhere
    downstream.
    """
    pool = build_pool(lg, args.source, args.file, args.year, args.set)

    if args.curves:
        curves = load_curves(args.curves)
        for p in pool:
            p.stats["_season_points"] = score_season_calibrated(lg, p, curves)
        pool.sort(key=lambda p: -p.stats["_season_points"])
        _warn_top_anchors(lg, pool, curves, args.curves)

    market = None
    if getattr(args, "market", None):
        if args.prices:
            raise SystemExit(
                "--market and --prices are mutually exclusive: --market "
                "APPLIES a model fitted earlier, --prices FITS one now. "
                "Passing both is asking to fit and apply in the same run, "
                "which is the confusion this split exists to end. Use "
                "--prices with `sffl fit-market` to produce a model, then "
                "--market to price a board with it.")
        from sffl.market_model import describe
        from sffl.market_model import load as load_market
        market = load_market(args.market)
        # ANNOUNCED EVERY RUN, and loudly when the seasons differ. A curve
        # silently older than the board it prices is the failure this split
        # was built to design out - permitting the cross-season apply is only
        # safe because it is impossible to do accidentally.
        print("  " + describe(market))
        if market.season != args.year:
            print("  NOTE: this is a CROSS-SEASON apply - a %d model pricing "
                  "%d projections. That is intended (last year's model of how "
                  "this room behaves), but it is not a year-matched fit."
                  % (market.season, args.year))

    # Loaded whenever --prices is supplied, under any policy: --policy fit
    # needs it to choose a replacement level, and every policy needs it to
    # fit the market curve (_est_price) below. Without it there is nothing
    # to fit against, so `prices` stays None and _est_price is never written.
    prices = None
    if args.prices:
        # The guard now lives in fit.load_prices, so it cannot be bypassed by
        # a caller that reaches for the function directly. Converted to
        # SystemExit here so the CLI keeps its clean single-line failure -
        # but only for the guard's OWN failure (SeasonMismatchError). Any
        # other ValueError (a bad alias chain, an unrecognised franchise
        # code, a malformed price cell) is a genuine data problem and must
        # keep its traceback so the offending row can be located, not be
        # flattened to this guard's single-line message.
        try:
            prices = _load_prices_announcing(args.prices,
                                             args.tqb_starters, args.year)
        except SeasonMismatchError as exc:
            raise SystemExit(str(exc))

    policy = args.policy
    if market is not None:
        # The persisted policy was chosen from year-matched prices when the
        # model was fitted, so a pre-auction run needs no price file to know
        # it - this is the deadlock closing.
        policy = market.policy
    elif policy == "fit":
        if not args.prices:
            print("error: --policy fit requires --prices with observed auction prices")
            return None
        policy, reports = choose_policy(lg, pool, prices)
        total_prices = prices.total_rows
        for r in reports:
            unmatched = total_prices - r["n"]
            print("  %-10s n=%d of %d prices (%d unmatched)  mae=$%.2f rmse=$%.2f "
                  "top10_mae=$%.2f top10_bias=$%+.2f ladder=$%.2f order=$%.2f"
                  % (r["policy"], r["n"], total_prices, unmatched,
                     r["mae"], r["rmse"], r["top10_mae"], r["top10_bias"],
                     r["top10_ladder"], r["top10_order"]))
        print("  chosen: %s\n" % policy)

        chosen_report = [r for r in reports if r["policy"] == policy][0]
        print("  fit by pool (chosen policy):")
        for name in sorted(chosen_report["by_pool"]):
            stats = chosen_report["by_pool"][name]
            if stats["n"]:
                flat = (" (flat $%g)" % lg.flat_priced_pools[name]
                        if name in lg.flat_priced_pools else "")
                print("    %-5s n=%-3d mae=$%.2f%s" % (name, stats["n"], stats["mae"], flat))

    levels = replacement_levels(lg, pool, policy)
    assign_vorp(lg, pool, levels)
    rate = assign_dollars(lg, pool)

    # _est_price is only meaningful once _dollars exists on every record, so
    # this runs after assign_dollars. `prices` is loaded whenever --prices is
    # supplied, under any policy - fit the curve against whichever players
    # join. A small run can legitimately have too few joined observations to
    # fit a trustworthy curve (fit_price_curve enforces a minimum); that is a
    # property of this run's data, not a crash, so it is reported (loudly, not
    # silently) and _dollars/_est_price stay exactly as they were - never a
    # fabricated estimate.
    #
    # Flat-priced pools (K, DST) are excluded from the fit input on purpose:
    # their _dollars is pinned to the league's flat price by policy, not
    # derived from the model, so every one of them contributes a point at
    # x = log(1) = 0 that would anchor the curve's cheap end with data that
    # isn't evidence about how the market responds to value. Their displayed
    # _est_price is unaffected either way - assign_expected_prices applies
    # the same flat override to them regardless of what curve was fit.
    curve = None
    if market is not None:
        curve = market.curve
        assign_expected_prices(lg, pool, curve)
    elif prices is not None:
        priced = [(p.stats["_dollars"], prices[normalize_name(p.name)])
                  for p in pool if normalize_name(p.name) in prices
                  and _pool_of(p.pos) not in lg.flat_priced_pools]
        try:
            curve = fit_price_curve(priced)
        except ValueError as e:
            print("  WARNING: market curve not fitted (%s)\n" % e)
        else:
            assign_expected_prices(lg, pool, curve)
            print("  market curve: price = %.3f * value^%.3f  "
                  "(fitted on %d observed prices from %s, excluding "
                  "flat-priced K/DST)\n"
                  % (curve[0], curve[1], len(priced),
                     os.path.basename(args.prices)))

    print("replacement level (%s policy):" % policy)
    for name in sorted(levels):
        print("  %-5s %8.1f pts" % (name, levels[name]))
    print("  $%.4f per VORP point\n" % rate)

    return pool, curve, prices, market


def _board_rows(lg, pool, args):
    """A valued pool turned into render-ready rows, minus the unrostered.

    Shared by cmd_render and cmd_plan so the board the PDF draws and the board
    the tradeoff table illustrates from are the same board, ranked the same
    way. Two copies of this filter would let one command's "rank 3" mean a
    different player from the other's.

    23 of 543 real Draft Sharks rows carry a placeholder team code (UNS x22
    unsigned free agents, RK x1) - not real NFL franchises, so they have no
    bye week. build_rows correctly raises on an unknown team code rather than
    rendering a blank bye, so filter them out here, at the render layer, using
    sffl.identity.NFL_TEAMS as the authority on what counts as a real
    franchise. All of them sit below replacement, so dropping them changes no
    dollar value on the board - but dropping them silently would be exactly
    the kind of quiet data loss this project's raise-don't-guess rule exists
    to prevent, so the count is always printed. A team code that IS a real
    franchise but is still missing from the bye file is left alone here and
    reaches build_rows, which still raises - that is a genuine data gap, not a
    free agent, and must not be swallowed the same way.
    """
    rosterable = [p for p in pool if p.team in NFL_TEAMS]
    dropped = [p for p in pool if p.team not in NFL_TEAMS]
    if dropped:
        codes = sorted(set(p.team for p in dropped))
        print("dropped %d unrostered player(s) with a non-NFL team code (%s) "
              "- not real franchises, so no bye week and not draftable"
              % (len(dropped), ", ".join(codes)))
    return build_rows(lg, rosterable, load_byes(args.byes))


# The header, row format and legend of the silent-auction tradeoff table, in
# the terminal. Deliberately the same columns, the same order and the same
# three tie states as the PDF's management page - `sffl.plan.tie_cells` and
# `pick_range` are the single source for the wording of both. That includes
# BOTH tie columns: TIE1+ (someone was already there) and TIE2+ (the field tied
# itself). The terminal has width the page does not, so it spells the headers
# out where the PDF has to abbreviate; the meanings are identical.
# LIVE is %-12s, not %-6s: a level that escalated in three separate
# years prints "'21 '22 '23" and any narrower field shunts PICK RANGE
# right on that row alone, breaking the column the eye is following.
_PLAN_ROW = "  %-5s %-7s %-8s %-8s %-10s %-12s %-7s %-7s %s"


def _print_plan(outcomes, bid_floor):
    # The tie rates' denominator comes off the outcome, which took it from the
    # file. Typing "5" here goes wrong the August 2026's twelve rows land.
    years = outcomes[0].years
    print("silent auction (rd 1): what each bid has historically bought, and "
          "what it leaves")
    print("  a bid under $%d is DISCARDED and forfeits the silent pick "
          "entirely" % bid_floor)
    print("  PICK is an ILLUSTRATION - our own board read at each end of the "
          "rank span,")
    print("  assuming the room drafts in that order, which it will not. RANK "
          "is a fact and")
    print("  is priced at nothing here; whether finishing first is worth "
          "anything is unmeasured.")
    print(_PLAN_ROW % ("BID", "RANK", "TIE1+", "TIE2+", "BUMP", "LIVE",
                       "LEFT*", "DISCR*", "PICK RANGE (ILLUSTRATION)"))
    for o in outcomes:
        join, field, bump, live = tie_cells(o)
        span = ("%d" % o.best_rank if o.best_rank == o.worst_rank
                else "%d-%d" % (o.best_rank, o.worst_rank))
        print(_PLAN_ROW % ("$%d" % o.bid, span, join, field, bump, live,
                           "$%d" % o.budget_left, "$%d" % o.discretionary,
                           pick_range(o)))
    print("  TIE1+ = share of the %d years with a team ALREADY at this exact "
          "bid: join it and" % years)
    print("  you are in a tie. TIE2+ = share with 2+ teams tied EACH OTHER "
          "there, so TIE1+ is")
    print("  never the smaller. \"no data\" in both = never bid, so nothing is "
          "known: it is NOT")
    print("  a measured 0%. BUMP = bumps actually charged to win a tie. LIVE = "
          "a year the tie")
    print("  went to a live auction, where money was paid over the bid: an "
          "empty BUMP beside")
    print("  a LIVE year is not a free tie. *LEFT and DISCR are PRE-BUMP - win "
          "a tie and the")
    print("  bump comes out of them too.")


def cmd_ingest(args):
    lg = load_league(args.league)
    _season_mismatches(lg, args, year=args.year)
    pool = build_pool(lg, args.source, args.file, args.year, args.set)

    by_pos = {}
    for p in pool:
        by_pos[p.pos] = by_pos.get(p.pos, 0) + 1
    print("%d players from %s" % (len(pool), args.source))
    print("  " + "  ".join("%s=%d" % kv for kv in sorted(by_pos.items())))
    print("\ntop 15 by SFFL season points:")
    for i, p in enumerate(pool[:15], 1):
        print("  %2d. %7.1f  %-4s %s" % (i, p.stats["_season_points"], p.pos, p.name))

    if args.out:
        with open(args.out, "w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["name", "team", "pos", "games", "season_points", "source", "set"])
            for p in pool:
                w.writerow([p.name, p.team, p.pos, p.games,
                            round(p.stats["_season_points"], 2),
                            p.source, p.set_name or ""])
        print("\nwrote %s" % args.out)
    return 0


def cmd_value(args):
    lg = load_league(args.league)
    _season_mismatches(lg, args, year=args.year)
    result = _value_pool(lg, args)
    if result is None:
        return 1
    pool, curve, prices, _market = result

    # _spread_rec_yds / _spread_rush_yds / _n_sources are only populated when
    # the pool came through sffl.consensus.merge (multi-source agreement
    # spread). Nothing currently wires build_pool's output through merge, so
    # detect it empirically instead of assuming: if not one single record in
    # the pool carries any "_spread_" key, consensus was never run, and the
    # spread column has not been measured - it is not "measured as zero."
    # Printing 0.0/1 in that case reads as "the analysts agree" when the
    # truth is "nobody asked a second analyst," so we say so explicitly and
    # print an empty field instead of a fabricated zero.
    consensus_ran = any(any(k.startswith("_spread_") for k in p.stats) for p in pool)

    pool.sort(key=lambda p: -p.stats["_dollars"])
    if curve is not None:
        print("top 25 by value:  $ = MY$, worth against replacement; "
              "est $ = EST$, what the room will pay")
        print("  (EST$ compresses hardest at the top of the board - for a "
              "single specific top target, treat it as a floor on his "
              "price, not a point estimate)")
    else:
        print("top 25 by value:")
    if not consensus_ran:
        print("  (consensus not wired for this run - spread unavailable, single source only)")
    for i, p in enumerate(pool[:25], 1):
        est = ("  est $%5.1f" % p.stats["_est_price"]) if curve is not None else ""
        if consensus_ran:
            spread = p.stats.get("_spread_rec_yds", 0.0) + p.stats.get("_spread_rush_yds", 0.0)
            print("  %2d. $%5.1f  %-4s %-24s vorp %6.1f  spread %5.1f%s"
                  % (i, p.stats["_dollars"], p.pos, p.name[:24], p.stats["_vorp"], spread, est))
        else:
            print("  %2d. $%5.1f  %-4s %-24s vorp %6.1f%s"
                  % (i, p.stats["_dollars"], p.pos, p.name[:24], p.stats["_vorp"], est))

    if args.out:
        with open(args.out, "w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["name", "team", "pos", "games", "season_points",
                        "vorp", "dollars", "est_price", "spread", "n_sources"])
            for p in pool:
                if consensus_ran:
                    spread = round(p.stats.get("_spread_rec_yds", 0.0)
                                   + p.stats.get("_spread_rush_yds", 0.0), 2)
                    n_sources = int(p.stats.get("_n_sources", 1))
                else:
                    # Empty, not 0.0/1: this run never measured a spread, so
                    # writing zeros would claim "measured as zero agreement"
                    # instead of "not measured."
                    spread = ""
                    n_sources = ""
                # Empty, not 0.0 and not a copy of dollars: without a fitted
                # curve there is nothing to estimate from, and either
                # fabricated value would read as a real measurement.
                est_price = round(p.stats["_est_price"], 2) if curve is not None else ""
                w.writerow([p.name, p.team, p.pos, p.games,
                            round(p.stats.get("_season_points", 0.0), 2),
                            round(p.stats.get("_vorp", 0.0), 2),
                            round(p.stats.get("_dollars", 0.0), 2),
                            est_price,
                            spread,
                            n_sources])
        print("\nwrote %s" % args.out)

    if curve is not None and prices is not None:
        # Restricted to the same non-flat population the curve was fit on
        # (see `priced` above): flat-priced K/DST all land in the $1-2 band
        # at exactly $1 MY$/EST$ regardless of what the curve does, so
        # mixing them into this table would measure a different, easier
        # population than the one the fit's bias is evidence about and
        # flatter the $1-2 band's reported bias.
        #
        # LABELLED, NOT A BIAS (08-28 audit). This table used to be headed
        # "bias against observed prices, by model dollar band" with a
        # "MY$ bias" column, and on year-matched 2026 data it printed about
        # +$12 at $30+ two screens below a fit whose top-10-by-price bias is
        # about +$4. Grouping by the model's OWN dollars selects the players
        # the model rates highest, the over-rated ones included, so the top
        # band reads high by selection (grouping by price paid reads low the
        # same way). And MY$ is worth against replacement, not a price
        # forecast, so MY$ minus paid is the board's disagreement with the
        # room, not an error. Pairing 2025 prices with 2026 projections and
        # fitting a curve to remove a number like this is the 2026 phantom
        # bias. The table stays (EST$-paid by band is the price curve's
        # calibration check, and the MY$ gap is the edge the board looks
        # for), but it is headed for what it is, prints the fit's own
        # price-ranked figure beside it, and says why the two differ.
        print("\nmodel minus price paid, grouped by the model's own MY$ - "
              "NOT a bias to correct (excludes flat-priced K/DST, matching "
              "the fitted population):")
        print("  %-10s %4s %9s %9s %9s"
              % ("MY$ band", "n", "MY$-paid", "EST$-paid", "avg paid"))
        bands = [(30, 1e9, "$30+"), (20, 30, "$20-30"), (10, 20, "$10-20"),
                 (5, 10, "$5-10"), (2, 5, "$2-5"), (0, 2, "$1-2")]
        joined = [p for p in pool
                  if normalize_name(p.name) in prices
                  and _pool_of(p.pos) not in lg.flat_priced_pools]
        for lo, hi, label in bands:
            rows = [p for p in joined if lo <= p.stats["_dollars"] < hi]
            if not rows:
                continue
            actual = [prices[normalize_name(p.name)] for p in rows]
            mybias = sum(p.stats["_dollars"] for p in rows) / len(rows) \
                - sum(actual) / len(actual)
            estbias = sum(p.stats["_est_price"] for p in rows) / len(rows) \
                - sum(actual) / len(actual)
            print("  %-10s %4d %+9.1f %+9.1f %9.1f"
                  % (label, len(rows), mybias, estbias, sum(actual) / len(actual)))
        top = sorted(joined, key=lambda p: -prices[normalize_name(p.name)])[:10]
        if top:
            paid = sum(prices[normalize_name(p.name)] for p in top) / len(top)
            print("  %-10s %4d %+9.1f %+9.1f %9.1f   <- the fit's measure"
                  % ("top10 paid", len(top),
                     sum(p.stats["_dollars"] for p in top) / len(top) - paid,
                     sum(p.stats["_est_price"] for p in top) / len(top) - paid,
                     paid))
        for line in textwrap.wrap(
                "Read before acting on this table. Grouping by MY$ picks the "
                "players the model rates highest, the over-rated ones "
                "included, so the top band reads high by selection, and "
                "grouping by price paid leans the other way. The policy fit "
                "is judged on the 'top10 paid' row (top10_bias in the fit "
                "report above). MY$ is worth against replacement, "
                "not a price forecast, so MY$-paid is where the board "
                "disagrees with the room. EST$-paid near zero in every band "
                "is the price curve's calibration check. Never fit anything "
                "to zero the $30+ row: that is the 2026 phantom-bias mistake "
                "(NEXT.md, 'THE YEAR'S LESSONS').", 74):
            print("  " + line)
    elif curve is not None:
        # curve came from --market, not a fit against this run's own
        # --prices, so there is nothing observed to measure bias against.
        # Correct to omit the table, but every other omission in this
        # function says why it is absent - a table that vanishes with no
        # explanation reads as a bug to the operator, not a property of the
        # run.
        print("\n(bias against observed prices not shown - this run applied "
              "a persisted --market model rather than fitting against "
              "--prices, so there are no observed prices to compare against)")

    return 0


def cmd_render(args):
    if not args.pdf and not args.xlsx:
        print("error: render needs at least one of --pdf or --xlsx to write")
        return 1

    lg = load_league(args.league)
    # The bye file and the league profile against --year. Printed now, and
    # put on the Key & Intel sheet below: the workbook is what goes to the
    # draft table, and it must say what stdout says.
    from sffl.season import board_note
    season_mismatches = _season_mismatches(lg, args, year=args.year)
    result = _value_pool(lg, args)
    if result is None:
        return 1
    pool, curve, prices, market = result

    rows = _board_rows(lg, pool, args)

    # The board is the artifact that MUST exist on auction day, so a missing
    # or malformed bid history degrades one block of one page rather than
    # failing the render - loudly, never silently, and never into the
    # hardcoded sub-floor grid this replaced.
    if args.pdf:
        outcomes = None
        try:
            outcomes = plan_bids(lg, rows, load_bid_history(args.bids))
        except (OSError, ValueError) as e:
            print("  WARNING: silent-auction table not built (%s); the "
                  "management page falls back to budget arithmetic only" % e)
        pages = render_pdf(lg, rows, args.pdf, outcomes=outcomes)
        print("wrote %s (%d pages)" % (args.pdf, pages))
    if args.xlsx:
        # The workbook's second sheet states what the board's numbers mean and
        # how far they can be trusted, for whoever is drafting from it. Every
        # figure on it is measured from THIS run - the pool, the observed
        # prices, the fitted curve and the tracked bid history - so it cannot
        # quote a number the board beside it does not support. A fact this run
        # did not produce is reported as not measured, never as a stale
        # constant. See sffl.render.intel.
        # year=args.year, NOT the league profile's season: this page's
        # cross-season verdict must be the same verdict stdout printed a few
        # lines above, and stdout compares against --year. A 2027 board built
        # from the 2026 profile used to be announced CROSS-SEASON in the
        # terminal and "year-matched to this board" in the workbook - and the
        # workbook is what goes to the draft table.
        # The top-anchor rows `_value_pool` printed, recomputed off the same
        # pool and curves (the pool is the one it scored, in place; the
        # unrostered drop happens only in `_board_rows`), so the sheet names
        # what the terminal named. Board 8c29282d.
        anchor_flags = None
        if args.curves:
            from sffl.pool import top_anchor_flags
            anchor_flags = top_anchor_flags(lg, pool, load_curves(args.curves))
        facts = gather_intel(lg, rows, pool=pool, prices=prices, curve=curve,
                             market=market, year=args.year,
                             season_note=(board_note(season_mismatches)
                                          if season_mismatches else None),
                             anchor_flags=anchor_flags)
        stats = render_xlsx(lg, rows, args.xlsx, intel=facts)
        print("wrote %s" % args.xlsx)
        # render_xlsx truncates to a hard two-page row budget (derived from
        # page geometry, not a hardcoded player count - see
        # sffl.render.xlsx.ROW_BUDGET) because a full board cannot fit in
        # two printed pages. Report it per section, not as one combined
        # number - a single global count once hid an entire position
        # (Receivers) getting cut to zero while the total still looked
        # reasonable.
        ov = stats["overall"]
        if ov["cut"]:
            print("  Overall Board: %d of %d shown (%d cut)"
                  % (ov["shown"], ov["shown"] + ov["cut"], ov["cut"]))
        else:
            print("  Overall Board: all %d shown, nothing cut" % ov["shown"])
        for title, sec in sorted(stats["sections"].items()):
            total = sec["shown"] + sec["cut"]
            if sec["cut"]:
                print("  %s: %d of %d shown (%d cut)" % (title, sec["shown"], total, sec["cut"]))
            else:
                print("  %s: all %d shown, nothing cut" % (title, sec["shown"]))
        # The legend sheet cannot overflow silently - render_xlsx raises if it
        # would need a second page - so this is a headroom report, not a
        # warning: how much room is left for another paragraph.
        it = stats["intel"]
        print("  Key & Intel: one page, %d of %d rows used"
              % (it["rows"], it["budget"]))

    return 0


def cmd_plan(args):
    """The management page's silent-auction table, in the terminal.

    Same numbers, same wording, no PDF. Unlike cmd_render this does NOT
    degrade when the bid history cannot be read: the table IS the output here,
    so an unreadable history is a hard failure rather than a blank page.
    """
    lg = load_league(args.league)
    _season_mismatches(lg, args, year=args.year)
    result = _value_pool(lg, args)
    if result is None:
        return 1
    pool, _curve, _prices, _market = result

    try:
        history = load_bid_history(args.bids)
    except (OSError, ValueError) as e:
        # BOTH, and ValueError is the likelier of the two. OSError is a missing
        # or unreadable file; ValueError is what `load_bid_history` raises for
        # a MALFORMED one - a missing column, an unparseable number, a
        # cap_cost under its own bid, a duplicated or transposed rank - and it
        # raises with a message naming the file, the line and the problem.
        # Catching only OSError threw that message away behind a traceback.
        print("error: cannot read the bid history: %s" % e, file=sys.stderr)
        return 1

    rows = _board_rows(lg, pool, args)
    _print_plan(plan_bids(lg, rows, history), lg.silent_auction["bid_floor"])
    return 0


_PATH_SEASON = re.compile(r"^(?:19|20)\d\d$")


def projections_season_from_path(path):
    """The season an extract's PATH names, or None when it names none clearly.

    The extracts are stored one directory per season - `data/extracts/Draft
    Sharks/2026/rankings-2026-08-23.csv` - so the path is a second, independent
    statement of which season a file is FOR, alongside `--year`. Independent is
    the whole value: `--year` is what the operator typed, and typing the wrong
    one is the failure being guarded against, so it cannot be checked against
    itself.

    Only a whole path COMPONENT that is exactly four digits counts. The date
    inside `rankings-2026-08-23.csv` is deliberately not read: it is when the
    file was pulled, not the season it projects, and a January pull for the
    previous season would make those two disagree. Returns None when no
    component qualifies OR when two different ones do - an ambiguous path is
    not evidence, and the caller must say so rather than pick one.
    """
    parts = [p for p in re.split(r"[\\/]+", path) if p]
    years = set(int(p) for p in parts if _PATH_SEASON.match(p))
    return years.pop() if len(years) == 1 else None


def _sha256_file(path):
    """Content hash of a file, for evidence that names data too large or too
    licensed to commit (a gitignored vendor extract that gets overwritten in
    place). A path alone proves nothing a year later - the file at that path
    may since have been refreshed - but a hash pins exactly which bytes were
    fitted against, without copying a single row into a tracked file.
    """
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def cmd_fit_market(args):
    """Fit this room's price curve and policy from year-matched evidence, and persist them.

    THE ONLY COMMAND THAT FITS. Everything else applies a model this wrote.
    That separation is the point: fitting is season-bound and can only happen
    after an auction, while applying needs nothing but a curve and this year's
    projections. Fusing them is what made a pre-auction run choose between
    refusing outright and silently fitting across seasons.
    """
    import datetime

    from sffl.market_model import MarketModel, save

    # THE PROJECTIONS' OWN SEASON, checked BEFORE any work: the `evidence`
    # block exists so a bad fit cannot be invisible, and an evidence block
    # that can assert a self-contradicting falsehood is worse than none,
    # because it will be believed. `projections_year: 2025` beside
    # `projections_file: .../2026/rankings-2026-08-23.csv` was reproducible
    # here - nothing compared the extract to --year, and projections_year was
    # written from --year rather than read from anything.
    path_season = projections_season_from_path(args.file)
    if path_season is not None and path_season != args.year:
        raise SystemExit(
            "refusing to fit: --year %d, but the projections file is %s, "
            "whose path names season %d. One of the two is wrong, and a fit "
            "pairs prices with projections - getting that pairing wrong is "
            "what this command exists to make impossible. Correct --year or "
            "point --file at the %d extract."
            % (args.year, args.file, path_season, args.year))
    if path_season is None:
        _banner(
            "PROJECTIONS SEASON NOT VERIFIED",
            "%s names no unambiguous season in its path, so --year %d could "
            "not be cross-checked against the projections themselves and is "
            "being taken on trust. The artifact records that: its "
            "evidence.projections_year_source will say '--year (unverified)' "
            "rather than claiming the file confirmed it. Storing extracts one "
            "directory per season (data/extracts/<vendor>/<year>/) makes this "
            "checkable." % (args.file, args.year))

    lg = load_league(args.league)
    _season_mismatches(lg, args, year=args.year)
    pool = build_pool(lg, args.source, args.file, args.year, args.set)

    if args.curves:
        curves = load_curves(args.curves)
        for p in pool:
            p.stats["_season_points"] = score_season_calibrated(lg, p, curves)
        pool.sort(key=lambda p: -p.stats["_season_points"])
        _warn_top_anchors(lg, pool, curves, args.curves)

    # season=args.year is what makes this refuse every cross-season
    # combination it can detect - the TQB map's season and the prices file's
    # own season column must both agree with the projections' year. Only the
    # guard's own SeasonMismatchError becomes SystemExit here; any other
    # ValueError (bad alias chain, unrecognised franchise code, malformed
    # price cell) is a genuine data problem and keeps its traceback.
    #
    # require_file_season is what separates a FIT from an apply: a prices
    # file that cannot state its own season is REFUSED here (and merely
    # warned about on value/render), because a fit is persisted and later
    # seasons trust it without ever re-deriving it.
    try:
        prices = load_prices(args.prices, tqb_starters_path=args.tqb_starters,
                             season=args.year, require_file_season=True)
    except SeasonMismatchError as exc:
        raise SystemExit(str(exc))

    # choose_policy leaves the pool valued under the winner (since
    # 2026-12-16), which is what the curve below must be fitted against.
    policy, reports = choose_policy(lg, pool, prices)
    chosen = [r for r in reports if r["policy"] == policy][0]

    pairs = []
    for p in pool:
        if lg.flat_priced_pools.get(_pool_of(p.pos)) is not None:
            continue
        key = normalize_name(p.name)
        if key in prices:
            pairs.append((p.stats["_dollars"], prices[key]))

    curve = fit_price_curve(pairs)

    diagnostics = {
        "mae": round(chosen["mae"], 4),
        "top10_mae": round(chosen["top10_mae"], 4),
        "top10_bias": round(chosen["top10_bias"], 4),
    }
    # Every policy's figures and how far the winner won by (board d3cbb81b,
    # 2026-12-16). The top-level mae/top10_* stay the chosen policy's, which
    # is what Key & Intel and NEXT.md's facts block read.
    diagnostics.update(policy_record(reports, policy))
    # Both policies at k = 10, 12, 16, 24, round one apart from the open
    # auction, and whether the pick flips (board 342594d4). Reporting only:
    # `policy` above is still choose_policy's.
    diagnostics["policy_k"] = policy_k_record(reports, policy,
                                              prices.round_one)
    # The Key & Intel page's Team QB caveat, measured here on the prices
    # this model is fitted from. A board that applies the model has no prices
    # of its own to measure it with (off-season item 5, 2026-12-16).
    from sffl.render.intel import team_qb_record
    tqb_record = team_qb_record(pool, prices)
    if tqb_record is not None:
        diagnostics["team_qb"] = tqb_record

    model = MarketModel(
        season=args.year,
        fitted_on=datetime.date.today().isoformat(),
        curve=curve,
        policy=policy,
        evidence={
            "prices_file": args.prices,
            "prices_rows": prices.total_rows,
            "observations": len(pairs),
            "projections_source": args.source,
            # READ from the extract's path when it says one, not copied from
            # --year. The two are cross-checked above, so they cannot
            # disagree here - and when the path says nothing, the artifact
            # says WHERE the year came from instead of presenting an
            # unverified assertion in the same shape as a verified one.
            "projections_year": (path_season if path_season is not None
                                 else args.year),
            "projections_year_source": (
                "projections file path"
                if path_season is not None
                else "--year (unverified: the path names no season)"),
            "tqb_starters": args.tqb_starters,
            # Added so the artifact can be reproduced, not just described:
            # `projections_source` above names the PROFILE (e.g.
            # sources/draftsharks.yaml), which says how to parse a file but
            # not which one - two extracts of the same vendor on the same day
            # can disagree. `projections_file` names the actual path used and
            # `projections_file_sha256` pins its bytes, since the extract
            # itself is gitignored licensed data that gets overwritten in
            # place (a path alone would go stale silently). `curves_file`,
            # `league_profile` and `set` complete the command line that
            # produced this fit - everything `sffl fit-market` was given,
            # bar the output path and prices, is recoverable from `evidence`.
            "projections_file": args.file,
            "projections_file_sha256": _sha256_file(args.file),
            "curves_file": args.curves,
            "league_profile": args.league,
            "set": args.set,
        },
        diagnostics=diagnostics,
    )
    try:
        save(args.out, model, overwrite=args.force)
    except OSError as exc:
        raise SystemExit(str(exc))
    print("wrote %s" % args.out)
    print("  policy chosen from these prices: %s (top10_cost margin %.4f)"
          % (policy, diagnostics["top10_cost_margin"]))
    for name in sorted(diagnostics["policies"]):
        r = diagnostics["policies"][name]
        print("    %-9s n=%d mae=%.4f rmse=%.4f top10_mae=%.4f "
              "top10_bias=%+.4f top10_ladder=%.4f top10_order=%.4f "
              "top10_cost=%.4f"
              % (name, r["n"], r["mae"], r["rmse"], r["top10_mae"],
                 r["top10_bias"], r["top10_ladder"], r["top10_order"],
                 r["top10_cost"]))
    for line in format_policy_k(diagnostics["policy_k"]):
        print(line)
    print("  curve: a=%.4f b=%.4f from %d observations"
          % (curve[0], curve[1], len(pairs)))
    return 0


def cmd_score_auction(args):
    """Score an auction's real prices against a model fitted before it.

    Runbook step 12.1: the new season's prices against LAST season's
    `market/<year-1>.yaml`, before `fit-market` sees them. The board is
    valued exactly as `value --market` values it (`_value_pool`, same
    curves, same persisted policy); only then are the prices loaded and
    joined, through the same season guards `fit-market` uses. `value` refuses
    `--market` with `--prices` because a board is either priced by a model or
    fitted to prices; scoring is the third thing, so it gets its own command.
    The arithmetic is `sffl.holdout`.
    """
    from sffl import holdout

    path_season = projections_season_from_path(args.file)
    if path_season is not None and path_season != args.year:
        raise SystemExit(
            "refusing to score: --year %d, but the projections file is %s, "
            "whose path names season %d. The prices are scored against a "
            "board valued from these projections, so the two seasons must "
            "match. Correct --year or point --file at the %d extract."
            % (args.year, args.file, path_season, args.year))

    lg = load_league(args.league)
    _season_mismatches(lg, args, year=args.year)

    board = argparse.Namespace(**vars(args))
    board.prices = None       # the board is priced by the model alone
    board.policy = "starter"  # unused: --market's persisted policy wins
    result = _value_pool(lg, board)
    if result is None:
        return 1
    pool, _curve, _prices, market = result

    evidence_prices = (market.evidence or {}).get("prices_file")
    if market.season >= args.year or (
            evidence_prices and os.path.normpath(evidence_prices)
            == os.path.normpath(args.prices)):
        _banner(
            "NOT OUT OF SAMPLE",
            "the %d model (fitted on %s) is being scored against %d prices "
            "(%s). A model scored on prices it was fitted on, or on its own "
            "season, measures in-sample fit, not how it predicts the next "
            "auction. Step 12.1 scores the new season's prices against LAST "
            "season's model." % (market.season, evidence_prices or "?",
                                 args.year, args.prices))

    try:
        prices = _load_prices_announcing(args.prices, args.tqb_starters,
                                         args.year)
    except SeasonMismatchError as exc:
        raise SystemExit(str(exc))

    rows, unmatched = holdout.join(pool, prices)
    print("score-auction: %d prices from %s against the %d model (%s)"
          % (prices.total_rows, args.prices, market.season, args.market))
    print("  %d of %d priced players join the board" % (len(rows), len(prices)))
    if unmatched:
        print("  UNMATCHED (add an alias or a Team QB map entry, then rerun): "
              + ", ".join(unmatched))
    if not rows:
        print("error: no priced player joined the board; nothing to score")
        return 1
    print("  error = model minus paid: a negative bias means the room paid "
          "more than the model said")
    print("  K/DST are included at their flat price, as in the 2026 table\n")
    for line in holdout.format_report(holdout.score(rows)):
        print(line)
    # The board's BID column, scored the same way. In-sample when the
    # prices are the 2026 ones its widths were measured on (the spec says so).
    from sffl import bidguide
    print("")
    for line in bidguide.format_score(bidguide.score(rows)):
        print(line)
    # Both replacement policies against these prices at k = 10, 12, 16, 24,
    # round one apart from the open auction (board 342594d4). MY$ only, as
    # fit-market's choice is made; on a copy, because score_fit re-values
    # the pool it is given and the board above is the persisted policy's.
    import copy
    from sffl.fit import POLICIES, score_fit
    print("\nreplacement policies vs these prices (MY$; the model's own "
          "policy is %s):" % market.policy)
    reports = [score_fit(lg, copy.deepcopy(pool), prices, p)
               for p in POLICIES]
    for line in format_policy_k(policy_k_record(reports, market.policy,
                                                prices.round_one)):
        print(line)
    return 0


def _avail_classifier(path, owner_codes):
    """Pick cbs_weekly's tab-path or space-path `classify_avail*` for `path`.

    `PlayerProjection` carries no per-row flag for which of cbs_weekly's two
    row shapes produced it. `cbs_weekly._parse_row` dispatches PER LINE on a
    literal tab while parsing, but that distinction does not survive onto
    the `PlayerProjection` it returns - by the time this CLI sees the rows,
    it is gone. (I looked at adding a field for this on `PlayerProjection`
    and did not: other agents' tests construct that record directly, and
    schema.py was out of this task's file scope - see the task-7 report.)

    So this is necessarily a FILE-level signal, not `_parse_row`'s per-line
    one: a Playwright `capture()` page has tab characters throughout its
    ENTIRE rendered text - nav, headers, every row, not just player rows -
    while the older browser-tool space-delimited save has none anywhere.
    Checking for a literal tab ANYWHERE in the file is therefore a safe,
    cheap stand-in for "which capture path produced this," for every file
    this pipeline has ever actually produced. cbs_weekly's own docstring
    notes a file COULD mix both row shapes; this cannot tell such a file's
    rows apart (it would pick one classifier for the whole file) - no such
    file has ever been observed, and refusing to guess PER ROW here would
    require exactly the schema field this task declined to add.

    `classify_avail_tab` needs no `owner_codes` (its own docstring explains
    why: the tab path's owner cell cannot be confused with a name no matter
    what it contains). `classify_avail` does, so it comes back pre-bound to
    them - both branches return a one-argument `avail -> status` callable.
    """
    from sffl.cbs_weekly import classify_avail, classify_avail_tab

    with open(path) as fh:
        is_tab_delimited = any("\t" in line for line in fh)
    if is_tab_delimited:
        return classify_avail_tab
    return lambda avail: classify_avail(avail, owner_codes)


def _merge_projection_groups(group_rows):
    """Merge parsed rows from several position-group pages into one pool.

    `group_rows` is an ORDERED list of (group_name, [PlayerProjection, ...])
    - one entry per page already parsed with `cbs_weekly.parse(group=...)`.
    Returns `(merged, owner, duplicates)`: `merged` is the combined row
    list; `owner` maps each row's KEY (see below) to whichever group's row
    is IN `merged` for that key, so a caller that needs to know which page
    a given row came from (`_cmd_week`'s avail classifier - see below) does
    not have to re-derive it; `duplicates` is a list of `(name, pos, team,
    kept_group, dropped_group)` for every TRUE cross-group duplicate found
    - EMPTY in the ordinary case. This is printed as a WARNING either way
    (below), but a caller such as `_cmd_alert` that must not let a
    duplicate reach the reader as a silent, clean run also needs it as
    DATA, not just as terminal noise - a warning that only ever reaches
    stdout is invisible to the pushed digest and to the exit code, unlike
    every other degradation `_cmd_alert` reports.

    THE KEY IS `p.key()` - `identity.player_key`'s (name, team, pos), NOT
    (name, pos) and NOT name alone. Two hazards, both real, found while
    wiring this up:

    (1) CBS's TQB and DST pages both use the NFL TEAM'S NICKNAME as the
    row's "player name" - e.g. "Chargers" is a genuine row on BOTH pages,
    one an aggregate of the team's quarterback production, the other of
    its defense. Every one of the 32 NFL teams collides this way EVERY
    WEEK - not a rare edge case. `pos` alone (TQB vs DST) already tells
    these two apart.

    (2) `pos` alone is NOT enough, though: the NFL has had two
    simultaneously active players sharing a name at the same position on
    DIFFERENT teams (two players both named Mike Williams, both WRs, in
    the same season is real, not hypothetical). A (name, pos) key would
    read that as one cross-group-style duplicate even within a single
    RB-WR-TE page and silently drop one of two real players, handing his
    projection to the other. `team` (already on every `PlayerProjection`,
    normalized identically to every other vendor source via `identity.
    normalize_team`) is the field that tells THEM apart.

    A player is still expected to appear on exactly one group's page - RB,
    WR, TE and K rows are real individuals, and TQB/DST rows are one team
    aggregate each - but this does NOT assume it. The FIRST group (in the
    order given) to claim a given key wins; every LATER group's claim on
    the SAME key is reported with a WARNING naming both groups and dropped,
    rather than silently kept or silently overwritten - a TRUE duplicate
    (same name, same position, same TEAM, two different pages) is exactly
    the kind of merge surprise that must be visible, since it would
    otherwise either double-count him or silently pick one page's numbers
    over the other's with no signal either way.

    EVEN THIS THREE-FIELD KEY IS A HEURISTIC, NOT A PROVEN-UNIQUE IDENTITY
    - see `cbs_roster`'s module docstring for the full reasoning and what
    the durable fix (CBS's own stable player IDs) would cost. Nothing
    stops two same-named players at the same position on the SAME team
    from existing in the data (a churn artifact, a data error); that
    residual case is not silently assumed away - it still lands here as a
    "duplicate" (same key, different row) and is reported exactly like a
    cross-group collision, because there is no fourth field left to
    disambiguate it with.

    Deliberately narrower than that: a key repeated WITHIN one group's own
    row list (e.g. a normalize_name suffix collision, "Braelon Allen" vs
    "Braelon Allen Jr.", both RB on the SAME team) is NOT touched here and
    both rows pass through unchanged - that is a different, already-handled
    concern (`_cmd_week`'s own by_key construction warns and keeps the last
    one; `_cmd_alert`'s own by_key construction, built with the SAME
    residual-duplicate reporting as this function, catches it too), not a
    cross-group duplicate, and treating it the same way here would silently
    drop one of two genuinely different players before those existing
    checks ever saw the second row.
    """
    merged = []
    owner = {}
    duplicates = []
    for group_name, rows in group_rows:
        for p in rows:
            key = p.key()
            if key in owner and owner[key] != group_name:
                print("  WARNING: %r (%s, %s) appears in both the %s and "
                      "%s projection groups - a player at that position, "
                      "on that team, should be on exactly one group's "
                      "page. Keeping the %s row, dropping this %s one so "
                      "the pool is not double-counted."
                      % (p.name, p.pos, p.team, owner[key], group_name,
                         owner[key], group_name))
                duplicates.append((p.name, p.pos, p.team, owner[key],
                                  group_name))
                continue
            owner.setdefault(key, group_name)
            merged.append(p)
    return merged, owner, duplicates


def _cmd_week(args):
    from sffl.cbs_weekly import DEFAULT_PROFILE, _load_owner_codes
    from sffl.cbs_weekly import parse as parse_weekly, settle_team_qb_byes
    from sffl.identity import normalize_name
    from sffl.lineup import Candidate, best_lineup, rank_adds
    from sffl.pool import score_week

    owner_codes = _load_owner_codes(DEFAULT_PROFILE)

    lg = load_league(args.league)
    _season_mismatches(lg, args)
    curves = load_curves(args.curves) if args.curves else None

    # --projections/--group is the ORIGINAL single-page interface and stays
    # exactly as it was: give none of the three flags below and this
    # function is byte-for-byte the same as before this task, which is why
    # every pre-existing test above still passes only this pair.
    # --projections-tqb/-k/-dst are new and OPTIONAL - give any of them and
    # that saved page is parsed under its own FIXED group name (never
    # --group, which only ever names the first pair's group) and merged
    # into the same pool, so a waiver run or a start/sit check can see all
    # eight lineup slots instead of five.
    group_files = [(args.group, args.projections)]
    for group_name, path in (("TQB", args.projections_tqb),
                             ("K", args.projections_k),
                             ("DST", args.projections_dst)):
        if path:
            group_files.append((group_name, path))

    group_rows = [(group_name, parse_weekly(path, group=group_name,
                                            week=args.week, season=lg.season))
                 for group_name, path in group_files]
    # Who is out, from the labels the alert saved beside each page: the text
    # never says it (`cbs_icons.mark_page`).
    from sffl import cbs_icons
    kickoffs = _game_locks(args.team_page, args.week, lg.season,
                           lg.week1).times
    marks = [(group_name, cbs_icons.mark_page(rows, path, args.week, kickoffs))
             for (group_name, rows), (_g, path) in zip(group_rows, group_files)]
    projections, owner_group, _dupes = _merge_projection_groups(group_rows)
    settle_team_qb_byes(projections)

    if len(group_files) > 1:
        print("  merged %d position group page(s): %s"
              % (len(group_files), ", ".join(g for g, _p in group_files)))
    for group_name, mark in marks:
        if mark.problem:
            print("  CAN'T TELL WHO IS OUT on the %s page: %s. Check on CBS "
                  "before you follow this." % (group_name, mark.problem))
        if mark.partial:
            print("  SOME LABELS on the %s page can't be told apart (%s). "
                  "Check your players on CBS." % (group_name, mark.partial))

    # F5. The spec's failure table requires a raise for an empty roster
    # (below) on the reasoning that an empty roster optimises to an empty
    # lineup and would recommend claiming everyone; a zero-row PROJECTIONS
    # parse is the same class of mistake. A saved page that parses no rows
    # at all is almost certainly a login page or a truncated save, not a
    # real empty week, and printing "0 rows parsed ... best legal lineup:
    # 0.00" while returning success hides exactly the failure this repo's
    # raise-rather-than-guess convention exists to surface.
    if not projections:
        raise SystemExit(
            "0 rows parsed from %s; a page that parses no rows is almost "
            "certainly the wrong page or a failed save, not a real empty "
            "result" % ", ".join(path for _g, path in group_files))

    owned_raw = [l.strip() for l in open(args.roster) if l.strip()]
    if not owned_raw:
        raise SystemExit("roster is empty (%s); an empty roster optimises to "
                         "an empty lineup and would recommend claiming "
                         "everyone" % args.roster)
    owned = set(normalize_name(n) for n in owned_raw)

    # last-write-wins: normalize_name strips generational suffixes, so e.g.
    # "Braelon Allen" and "Braelon Allen Jr." collide on the same key and
    # one silently vanishes. Not raised - a real page can legitimately carry
    # two similarly-named players - but it must not be silent, so name both
    # raw spellings when it happens.
    #
    # This by_key is keyed by name ALONE, unlike `_merge_projection_groups`'
    # `p.key()` (name, team, pos) key - `--roster`/`--current` are plain
    # one-name-per-line text files with no position OR team column, so a
    # lookup against them can only ever have a bare name to go on, and
    # keying by_key any other way would make every roster/current lookup
    # below unable to find its own entries. The COMPARISON below still
    # checks pos AND team (not just name) so a same-name collision is
    # caught regardless of which field actually differs: CBS's TQB and DST
    # pages both use the NFL TEAM NICKNAME as the row name ("Chargers" is a
    # real row on both, same team, different pos), and separately two
    # different real players can share a name at the same position on
    # different teams. Either way `--roster`'s plain-text format has no
    # position or team column to disambiguate with, so the warning below
    # still WARNS and still keeps only the last one (silently answering for
    # more than one real roster slot with a single row) rather than
    # raising, because there is no more information here to resolve it
    # correctly; a manager who hits this should read the warning as a real
    # limitation of this command's input format, not a bug report.
    #
    # THE WARNING IS RESTRICTED TO `key in owned`. A real capture lists all
    # 32 NFL teams on both the TQB and DST pages, so this collision fires
    # for every team merging both groups produces - most of which nobody
    # on THIS roster has anything to do with. Printing all ~32 every run
    # buries the one warning that might actually matter under noise at
    # exit 0 regardless (this function has no exit-code concept); only a
    # name Jeff actually ROSTERS can produce a wrong start/sit or waiver
    # read, so only that case is worth interrupting the output for. An
    # UNOWNED collision is still resolved the same way (last one wins,
    # silently) - it can only ever cost free-agent-board accuracy for two
    # names nobody here owns, a pre-existing, lower-severity limitation.
    by_key = {}
    for p in projections:
        key = normalize_name(p.name)
        if key in by_key and (by_key[key].name != p.name
                              or by_key[key].pos != p.pos
                              or by_key[key].team != p.team):
            if key in owned:
                print("  WARNING: %r (%s, %s) and %r (%s, %s) both "
                      "normalize to the same key - only %r (%s, %s) is "
                      "kept (last one wins); the other's projection is "
                      "silently dropped from the pool"
                      % (by_key[key].name, by_key[key].pos,
                         by_key[key].team, p.name, p.pos, p.team, p.name,
                         p.pos, p.team))
        by_key[key] = p

    missing = [n for n in owned_raw if normalize_name(n) not in by_key]
    for name in missing:
        print("  no projection for %s - excluded from the lineup, NOT scored "
              "as zero" % name)

    # I2. The guard above only catches an empty roster FILE. A roster whose
    # every name fails to resolve is the same failure by a different route:
    # `roster` below ends up empty either way, `best_lineup` optimises an
    # empty lineup to 0.00, and every free agent then ranks as a claim, at
    # exit 0 - the exact "would recommend claiming everyone" outcome the
    # empty-file guard exists to prevent. Realistic cause: get_page_text can
    # emit a non-breaking space where CBS renders a normal one, and
    # normalize_name's `[^a-z0-9 ]` strip DELETES \xa0 rather than treating
    # it as a word separator, so "Woody\xa0Marks" collapses to "woodymarks",
    # which matches nothing. Raise here, naming the count and the likely
    # cause, instead of silently proceeding.
    resolved = len(owned_raw) - len(missing)
    if resolved == 0:
        raise SystemExit(
            "0 of %d roster name(s) in %s resolved to a projection; every "
            "one would be excluded, the lineup would optimise to empty, and "
            "every free agent would rank as a claim - the same failure an "
            "empty roster file raises for. A likely cause is a non-breaking "
            "space or other invisible character from the saved page "
            "(normalize_name strips it rather than splitting on it); check "
            "%s against the names in %s." % (
                len(owned_raw), args.roster, args.roster,
                ", ".join(path for _g, path in group_files)))

    # Games that have started, from the team page the last alert saved (board
    # 9ae5fd76): the same rules as the digest. Nothing is printed before the
    # week's first game day.
    from sffl.alert import NOBODY_FREE, NOBODY_TO_DROP, _locked_lines
    from sffl.gameday import clear_date_passed
    locks, lock_of, locked, rows = _saved_locks(args, lg, by_key, owned_raw)
    if locks.begun and not locks.problem:
        print("  kickoffs%s from the team page saved %s"
              % ("" if args.current else " and starters",
                 _saved_when(args.team_page, locks.now)))
    for line in _locked_lines(locked):
        if line:
            print("  " + line)

    def cand(p, lock=""):
        return Candidate(name=p.name, pos=p.pos,
                         points=(0.0 if is_out(p.status)
                                 else score_week(lg, p, curves)),
                         positions=p.positions, lock=lock)

    # A player designated Out will not take the field and scores zero, so the
    # optimiser would otherwise start him and report a lineup total that
    # cannot happen. Excluded here - and NAMED, never dropped silently, the
    # same treatment `missing` and `not_evaluated` already get, because a
    # player who quietly vanishes from the board reads as "no longer on your
    # roster" rather than as "ruled out."
    from sffl.cbs_weekly import is_out
    sidelined = sorted((by_key[k].name, by_key[k].status)
                       for k in owned if k in by_key and is_out(by_key[k].status)
                       and k not in lock_of)
    for name, status in sidelined:
        print("  %s is %s - excluded from the lineup, he will not play"
              % (name, status))
    resting = [k for k in owned if k in by_key and k not in lock_of
               and by_key[k].on_bye() and not is_out(by_key[k].status)]
    for name in sorted(by_key[k].name for k in resting):
        print("  %s is on a bye - excluded from the lineup, he will not play"
              % name)

    roster = [cand(by_key[k]) for k in owned
              if k in by_key and k not in lock_of and k not in resting
              and not is_out(by_key[k].status)]
    # A locked player keeps his place, or stays out of the lineup, whatever his
    # status, and with or without a projection.
    roster += [cand(by_key[k], lock) if k in by_key else
               Candidate(name=rows[k].name, pos=rows[k].slot, points=0.0,
                         lock=lock)
               for k, lock in lock_of.items()]
    # He still has his place on the team, so he counts when a claim needs a
    # drop, at the 0 points he will score. The one CBS rates lowest goes first.
    whole_team = roster + [cand(p) for p in sorted(
        (by_key[k] for k in owned if k in by_key and k not in lock_of
         and (k in resting or is_out(by_key[k].status))),
        key=lambda p: (score_week(lg, p, curves), p.name))]

    # A designation nobody here can read is said, never guessed.
    puzzles = dict((normalize_name(name), label) for _g, mark in marks
                   for name, label in mark.unreadable)
    for k in sorted(owned & set(puzzles)):
        print("  CAN'T READ CBS's label for %s: \"%s\". Check on CBS if he "
              "plays." % (by_key[k].name if k in by_key else k, puzzles[k]))

    # Flagged, NOT excluded - see cbs_weekly.OUT_STATUSES.
    questionable = sorted((by_key[k].name, by_key[k].status)
                          for k in owned
                          if k in by_key and by_key[k].status in ("Q", "D")
                          and k not in lock_of)
    for name, status in questionable:
        print("  %s is %s - ranked as if he plays; check his status before "
              "kickoff" % (name, "doubtful" if status == "D" else
                           "questionable"))

    # F3: `avail` on CBS's ALL PLAYERS view names a genuine free agent
    # ("FA"), a waiver-claimable player ("W (9/16)"), or another manager's
    # team - a player who is not on Jeff's --roster file but is not
    # unclaimed either. Treating every non-roster row as claimable, as this
    # used to, is how the ALL PLAYERS view - which the spec itself
    # advertises as the source to save - turns into a board recommending a
    # claim on another team's starter. Classify every non-roster row before
    # it is even scored: only a row confidently identified as available is
    # ranked; a row confidently identified as owned is excluded and counted;
    # a row whose avail shape has never been seen before is refused rather
    # than guessed at, exactly like every other "raise rather than guess"
    # gate in this project.
    #
    # `classify_by_group` picks cbs_weekly's tab-path or space-path
    # classifier PER FILE - see `_avail_classifier`. This used to be a
    # single classifier bound to `args.projections`, which was correct
    # when there was only one file; merging in --projections-tqb/-k/-dst
    # means a free row can come from any of up to four files, and each one
    # independently is tab- or space-delimited (a real Playwright capture
    # is tab-delimited; the historical browser-tool save is not) - `owner_group`
    # (from `_merge_projection_groups`) says which file a given row survived
    # the merge from, so each row is classified against ITS OWN file's
    # shape, never against whichever file happened to be `--projections`.
    # Wiring the space-path `classify_avail` unconditionally here (this
    # command's only option before `classify_avail_tab` existed) is exactly
    # the bug a real Playwright-captured file hits: a tab-path owner cell
    # like "Sgt Hu..." matches no configured `owner_codes` and is not
    # "FA"/"W", so it comes back unclassified for every single owned row on
    # that page - a noisy warning naming a dozen team names, and a waiver
    # board that has silently stopped telling owned players from free
    # agents on the format this pipeline now actually captures.
    classify_by_group = dict((group_name, _avail_classifier(path, owner_codes))
                             for group_name, path in group_files)
    free_rows = [(k, p) for k, p in by_key.items() if k not in owned]
    available_rows = []
    excluded_owned = 0
    excluded_out_free = []
    seen_free, too_late, old_date, no_date = 0, 0, 0, 0
    unclassified_avail = set()
    for k, p in free_rows:
        # `owner_group` is keyed by `p.key()` - see `_merge_projection_
        # groups` - not by the plain `by_key`/`owned` name key `k`, so it
        # is re-derived from the row itself rather than from `k`.
        status = classify_by_group[owner_group[p.key()]](p.avail)
        if status == "available":
            seen_free += 1
            if is_out(p.status):
                excluded_out_free.append(p)
                continue
            in_time = locks.in_time(p.team, p.avail)
            if in_time:
                available_rows.append(p)
            elif in_time is False:
                too_late += 1
            elif locks.now and clear_date_passed(p.avail, locks.now.date()):
                old_date += 1
            else:
                no_date += 1
        elif status == "owned":
            excluded_owned += 1
        else:
            unclassified_avail.add(p.avail)

    # Free agents designated Out will not take the field and score zero. Exclude
    # them from waiver ranking - and NAMED, never dropped silently: the best of
    # them, since the whole league's are around a hundred.
    if excluded_out_free:
        excluded_out_free.sort(key=lambda p: (-score_week(lg, p, curves),
                                              p.name))
        more = len(excluded_out_free) - 5
        print("  %d excluded from waivers, will not play: %s%s" % (
            len(excluded_out_free),
            ", ".join("%s (%s)" % (p.name, p.status)
                      for p in excluded_out_free[:5]),
            " and %d more" % more if more > 0 else ""))

    if unclassified_avail:
        print("  WARNING: %d distinct avail value(s) not recognized as "
              "free-agent, waiver, or owned - ranking nothing from them "
              "since availability cannot be verified: %s"
              % (len(unclassified_avail), ", ".join(sorted(unclassified_avail))))

    free = [cand(p) for p in available_rows]

    # Denominators, not just results - this repo's convention (see
    # fit.PriceMap.total_rows, _board_rows' dropped-count print) is to say
    # "n matched of N loaded" rather than a bare count with nothing to
    # compare it against. `resolved` was already computed above, where the
    # I2 guard needs it first.
    print("  %d rows parsed from %s"
          % (len(projections), ", ".join(path for _g, path in group_files)))
    print("  %d of %d roster names resolved to a projection"
          % (resolved, len(owned_raw)))
    if not locks.problem:
        print("  %d free agents ranked (%d excluded - rostered by another team)"
              % (len(free), excluded_owned))
        if too_late:
            print("  %d more left out: they play before a claim would clear"
                  % too_late)
        if no_date:
            print("  %d more left out: CBS didn't say if they clear in time"
                  % no_date)
        if old_date:
            print("  %d more left out: the day they clear has passed, so the "
                  "projection pages may be older than the last claims run. "
                  "Save them again." % old_date)

    base = best_lineup(lg, roster)
    print("\n  best %s: %.2f pts" % (
        "lineup if no game has started" if locks.problem else
        "lineup you can still set" if lock_of else "legal lineup", base.total))
    unsure = set(name for name, _pos, _team in locked.unsure)
    for slot, pick in base.slots:
        print("    %-6s %s%s" % (
            slot, pick.name if pick else "(unfilled)",
            "" if not pick or not pick.lock else
            "   kickoff not known" if pick.name in unsure else "   locked"))
    if locks.problem:
        return 0                # no move can be suggested, and it said so

    if args.waivers or not (args.waivers or args.start_sit):
        # F8. Points, not just name, is the tiebreak. `delta` ties at 0.00
        # often - every free agent too weak to crack the lineup ties there,
        # not just two who happen to be close - and among players who add
        # nothing THIS week, the better player is the better stash for next
        # week. Sorting those ties by name alone put a 1.10-point bench
        # option (Tyrone Tracy Jr.) above a 1.60-point one (Woody Marks) for
        # no reason but the alphabet. `-c.points` breaks the delta tie by
        # who is the better player; name remains the final tiebreak for a
        # genuine points tie too (see
        # test_waiver_ranking_ties_break_by_name_not_page_order). That order is
        # `lineup.add_order`, the digest's too.
        shown = rank_adds(lg, whole_team, free, args.top)
        if not seen_free:
            print("\n  WAIVER TARGETS: the pickups could not be checked: %s."
                  % NOBODY_FREE)
        elif not free and (old_date or no_date):
            print("\n  WAIVER TARGETS: none that could be checked.")
        elif not free and too_late:
            print("\n  WAIVER TARGETS: none can be had before his game.")
        else:
            print("\n  WAIVER TARGETS (top %d of %d)   %-8s %-6s %-26s %s"
                  % (len(shown), len(free), "+PTS", "SLOT", "PLAYER", "DROP"))
        if shown and not shown[0].net and shown[0].gain:
            print("    %s %s" % NOBODY_TO_DROP)
        for add in shown:
            c, d = add.player, add.net or 0.0
            # F8. A slot label is a claim that the addition CRACKS the
            # lineup. `best_lineup` breaks a pure points tie by name, so a
            # free agent who ties the worst starter exactly - delta 0.00,
            # by definition no better - can still be the one chosen into a
            # named slot (e.g. FLEX3) purely on alphabetical luck. Printing
            # that slot would read as "this claim improves your lineup" when
            # it provably does not, so any zero-gain row shows as bench
            # regardless of which slot the tie happened to resolve into.
            where = "bench"
            if d > 0:
                after = best_lineup(lg, roster + [c])
                slot = next((s for s, p in after.slots if p and p.name == c.name),
                            None)
                where = slot if slot else "bench"
            # THE DROP. A claim in this league is a swap - the roster is
            # capped at `roster_size` - so an addition with no named
            # release is advice that cannot be submitted. The number above is
            # what he adds once that release is gone.
            drop_label = (_drop_name(add.drop.name,
                                     by_key.get(normalize_name(add.drop.name)))
                          if add.drop else "(open spot)"
                          if add.net is not None else
                          "(nobody can be dropped)")
            print("    %-8.2f %-6s %-26s %s"
                  % (d, where, "%s (%s)" % (c.name, c.pos), drop_label))

        if shown:
            print("\n    DROP = the cheapest release THIS WEEK. Every release")
            print("    that leaves the same optimal lineup ties at zero cost,")
            print("    and this breaks those ties by lowest projection - it")
            print("    cannot see bye weeks or next week, so check the pick")
            print("    before submitting.")

    if args.start_sit:
        # Locked players are on neither side: CBS moves none of them.
        optimal_by_key = dict((normalize_name(p.name), p.name)
                              for _s, p in base.slots if p and not p.lock)
        if not args.current:
            print("\n  no current lineup supplied - printing the optimum only")
        else:
            current_by_key = {}
            for line in open(args.current):
                name = line.strip()
                if name and normalize_name(name) not in lock_of:
                    current_by_key[normalize_name(name)] = name

            # --current is documented as the whole eight-player lineup set
            # on CBS. A name with no projection was never in by_key at all,
            # so it is excluded from SIT here, same as `missing` excludes it
            # from the roster above - and NAMED, so the exclusion is visible
            # rather than reading as "bench your kicker."
            #
            # CORRECTED 2026-08-30: this comment used to justify the
            # exclusion with "sources/cbs-weekly.yaml only defines the
            # RB-WR-TE group - a TQB, K or DST name has no projection." That
            # reason is dead. Four groups are defined now (RB-WR-TE, TQB,
            # DST, K) and `week` takes --projections-tqb/-k/-dst, so a
            # TQB/K/DST name DOES resolve whenever its page was supplied.
            # The exclusion itself still stands, for the general reason
            # above: it now fires when a page was not passed, or a player
            # genuinely has no row - which is a signal worth seeing, not the
            # weekly norm it used to be. `sffl alert` distinguishes those
            # cases explicitly (see alert.POSITION_NOT_CAPTURED and
            # friends); `week` states the fact without classifying it.
            not_evaluated = sorted(current_by_key[k] for k in current_by_key
                                   if k not in by_key)
            for name in not_evaluated:
                print("  no projection for %s - not evaluated for "
                      "start/sit, NOT a recommendation to sit him" % name)
            current_by_key = dict((k, v) for k, v in current_by_key.items()
                                  if k in by_key)

            start = sorted(optimal_by_key[k] for k in optimal_by_key
                           if k not in current_by_key)
            sit = sorted(current_by_key[k] for k in current_by_key
                         if k not in optimal_by_key)
            if not start and not sit:
                print("\n  lineup is already optimal - no changes")
            else:
                print("\n  START           SIT")
                for i in range(max(len(start), len(sit))):
                    a = start[i] if i < len(start) else ""
                    b = sit[i] if i < len(sit) else ""
                    print("    %-15s %s" % (a, b))
    return 0


class _AllProjectionsFailed(Exception):
    """Every one of the four position-group pages failed this run.

    A DELIBERATELY DISTINCT exception type from `CaptureError`, not a
    string this module inspects after the fact. `_cmd_alert` needs to tell
    "the roster capture itself failed" (still `CaptureError`/`ValueError`,
    unchanged - the roster is a precondition for everything else) apart
    from "the roster was read fine but every projection page failed" -
    `compose()` renders the two completely differently (see its
    docstring), and reusing `CaptureError` for both, caught by the same
    `except`, was exactly the bug a reviewer caught: the roster-failure
    prose ("Fix: cbs_login.py") was shown for a projections-only failure,
    pointing at the wrong fix.
    """


def _eastern_now():
    """The time on the clock CBS prints kickoffs by, as a naive datetime.
    Tests pin it."""
    import datetime
    import zoneinfo

    return datetime.datetime.now(
        zoneinfo.ZoneInfo("America/New_York")).replace(tzinfo=None)


def _game_locks(roster_path, week, season, week1):
    """The `gameday.Locks` for a saved team page.

    Never raises. The locks only take advice away, so whatever goes wrong here
    must cost the moves and one line in the digest, never the digest.
    """
    from sffl import cbs_roster, gameday
    from sffl.identity import normalize_team

    try:
        now = _eastern_now()
    except Exception as exc:
        return gameday.Locks({}, None, None, "the clock can't be used: %s"
                             % type(exc).__name__)
    failed = None
    try:
        try:
            with open(roster_path) as fh:
                shown = gameday.page_week(fh.read())
            games = [(normalize_team(team), normalize_team(opp), kickoff)
                     for (_name, _slot, team), (opp, kickoff)
                     in cbs_roster.parse_games(roster_path).items()]
        except FileNotFoundError:
            shown, games = None, []
            failed = "there is no saved team page at %s" % roster_path
        except Exception as exc:
            shown, games = None, []
            failed = "reading the kickoffs failed: %s" % type(exc).__name__
        locks = gameday.read_locks(games, shown, week, season, week1, now)
        # Before the week starts no page is needed, so that is no problem.
        return (locks._replace(problem=failed) if failed and locks.problem
                else locks)
    except Exception as exc:
        return gameday.Locks({}, now, None, "reading the kickoffs failed: %s"
                             % type(exc).__name__)


def _drop_name(name, projection):
    """The drop a pickup is paid with, and whether he only misses this week:
    he counts 0 then, however good he is."""
    from sffl.cbs_weekly import is_out

    if projection is None:
        return name
    return name + (" (out this week)" if is_out(projection.status) else
                   " (on a bye this week)" if projection.on_bye() else "")


def _saved_when(path, now):
    """"Fri 12-25 16:45", and a warning when that is over a day ago: the NFL
    moves games, and only a newer page says so."""
    import datetime
    import os
    import zoneinfo

    saved = datetime.datetime.fromtimestamp(
        os.path.getmtime(path),
        zoneinfo.ZoneInfo("America/New_York")).replace(tzinfo=None)
    return saved.strftime("%a %m-%d %H:%M") + (
        ": a game moved since then would be missed"
        if now - saved > datetime.timedelta(days=1) else "")


def _saved_locks(args, lg, by_key, owned_raw):
    """(locks, {player's name key: HELD or SHUT}, `alert.Locked`, team-page
    rows by name key) for `sffl week`, from the team page saved last.

    The players are plain names here, so a team comes from the projections and
    otherwise from the page. Who is starting comes from --current when given.
    """
    from sffl.cbs_roster import RosterRow, parse_lineup_rows
    from sffl.identity import normalize_name

    locks = _game_locks(args.team_page, args.week, lg.season, lg.week1)
    on_page, starting = {}, set()
    if locks.begun and not locks.problem:
        try:
            starters, reserves = parse_lineup_rows(args.team_page)
        except Exception as exc:
            locks = locks._replace(problem="reading the team page failed: %s"
                                   % type(exc).__name__)
        else:
            on_page = dict((normalize_name(r.name), r)
                           for r in starters + reserves)
            starting = set(normalize_name(r.name) for r in starters)
    if args.current:
        with open(args.current) as fh:
            starting = set(normalize_name(x) for x in fh if x.strip())

    rows, resolved = {}, {}
    for name in owned_raw:
        key = normalize_name(name)
        p = by_key.get(key)
        row = on_page.get(key)
        if p is not None:
            row = RosterRow(name=p.name, slot=p.pos, team=p.team, player_id="")
            resolved[row] = p
        elif row is None and locks.begun and not locks.problem:
            locks = locks._replace(
                problem="%s is not on the saved team page" % name)
        if row is not None:
            rows[key] = row
    lock_of, locked = _roster_locks(
        locks, list(rows.values()),
        [r for key, r in rows.items() if key in starting], resolved)
    return (locks, dict((key, lock_of[r]) for key, r in rows.items()
                        if r in lock_of), locked, rows)


def _roster_locks(locks, roster_rows, starter_rows, resolved):
    """({row: HELD or SHUT}, `alert.Locked`) for Jeff's own players.

    CBS moves no player from five minutes before his kickoff, and drops or adds
    none until next week (board 13979830). One whose kickoff can't be read is
    kept where he is too, under `unsure`: not knowing is not "not started".
    When nothing at all could be told nobody is kept, and `problem` says that
    no move may be suggested.
    """
    from sffl.alert import Locked
    from sffl.cbs_weekly import is_out
    from sffl.identity import normalize_team
    from sffl.lineup import HELD, SHUT

    def named(r):
        """"Name", or "Name [Out]" for one who will not play."""
        status = resolved[r].status if r in resolved else ""
        return ("%s [%s]" % (r.name, {"O": "Out"}.get(status, status))
                if is_out(status) else r.name)

    lock_of, keys, unsure = {}, set(), set()
    starters, bench, unknown = [], [], []
    for r in roster_rows:
        state = locks.locked(normalize_team(r.team))
        if state is False or locks.problem:
            continue
        lock_of[r] = HELD if r in starter_rows else SHUT
        found = unsure if state is None else keys
        found.add((r.name, r.slot, normalize_team(r.team)))
        if r in resolved:
            p = resolved[r]
            found.add((p.name, p.pos, p.team))
        if state is None:
            unknown.append(named(r))
        else:
            # A reserve who is out is no news: he wasn't going to play.
            (starters if lock_of[r] == HELD else bench).append(
                named(r) if lock_of[r] == HELD else r.name)
    return lock_of, Locked(keys=keys, starters=starters, bench=bench,
                           unsure=unsure, unknown=unknown,
                           problem=locks.problem)


# What `sffl alert --outcome FILE` leaves for ops/run_alert.sh. The exit code
# can't say it: a digest that says "CAPTURE FAILED" exits 1, and so does a
# crash. No file at all means the run never got as far as sending.
OUTCOME_SENT = "sent"
OUTCOME_NOT_SENT = "not sent"


def _write_outcome(path, word):
    """Never raises: the digest matters more than the note about it."""
    if not path:
        return
    try:
        with open(path, "w") as fh:
            fh.write(word + "\n")
    except OSError as exc:
        print("WARN: the outcome could not be written (%s)"
              % type(exc).__name__, file=sys.stderr)


def _cmd_alert(args):
    """Capture, score, and push one digest. The launchd entry point.

    ORDER MATTERS. Capture first and let a failure short-circuit everything:
    a stale or unverified page must never reach the composer, because an
    expired CBS session parses to an empty roster that looks exactly like a
    real one with nobody on it.
    """
    import datetime
    import os

    from sffl.alert import (NOBODY_FREE, POSITION_NOT_CAPTURED,
                            PROJECTION_MISSING,
                            PROJECTION_PAGE_FAILED, STALE_INJURIES_MINUTES,
                            BoardRow, STALE_PROJECTIONS_HOURS,
                            _start_sit_diff, alert_severity,
                            compose_blocks, plain, push_kind)
    from sffl.calibrate import load_curves
    from sffl.capture import CaptureError, SessionExpired, capture
    from sffl.pool import score_season, score_season_calibrated
    from sffl.trade import games_remaining, rank_targets
    from sffl.cbs_weekly import (WEEK_MISMATCH_RATIO, read_report_stamp,
                                 settle_team_qb_byes, shared_team_count,
                                 week_conflicts)
    from sffl.cbs_roster import RosterUnreadable, parse_lineup_rows
    from sffl.cbs_weekly import DEFAULT_PROFILE, _load_owner_codes
    from sffl.cbs_weekly import is_out
    # `rank_adds` powers the waiver block below. Imported HERE,
    # not assumed in scope: they are locals of `_cmd_week`, and referring to
    # them from this function is what made the first Tuesday run print
    # "WAIVER TARGETS unavailable: NameError: name 'delta' is not defined" -
    # the second time that exact mistake shipped (see `owner_codes`).
    from sffl.lineup import add_order, rank_adds
    from sffl.cbs_weekly import parse as parse_weekly
    from sffl.identity import IdentityIndex, normalize_team
    from sffl.injuries import for_roster, fresh_intel, read as read_injuries
    from sffl.injuries import (report_week_from, reports_from,
                               rows_to_reports, source_notes_from)
    from sffl.feed_text import feed_text
    from sffl.league import load_league
    from sffl.lineup import HELD, Candidate, best_lineup
    from sffl.notify import deliver
    from sffl.pool import score_week
    from sffl import cbs_icons
    from sffl import gameday
    from sffl import outside
    from sffl import season as season_mod

    # An earlier run's answer must never pass for this one's.
    outcome = None if args.dry_run else getattr(args, "outcome", None)
    if outcome and os.path.exists(outcome):
        os.remove(outcome)

    lg = load_league(args.league)
    # SEASON-BOUND VALUES (2026-10-21): the league profile, and the week-1
    # date `ops/run_alert.sh` computes `--week` from (passed as --week1),
    # against the season of today's date. One that is not this season's
    # opens the pushed digest with a banner and makes the exit code non-zero:
    # an unattended run is read on the phone, so a forgotten step for a new
    # season has to show there. Empty for every 2026 run, January 2027
    # included (see sffl.season).
    season_mismatches = _season_mismatches(
        lg, args, week1=getattr(args, "week1", None))
    # The week this run's pages, lineup and waiver ranking are for - the
    # coming week on a Tuesday (see `_projection_week`). `args.week` stays the
    # week the run falls in: the bye look-ahead's "next week" below is still
    # `args.week + 1`, the week the Tuesday-night claim deadline is for.
    week = _projection_week(args.kind, args.week)
    # The weekday's name when this is a holiday or Saturday game day's extra
    # digest (sffl.gameday): it changes the headings, and names the digest
    # that will read ESPN when this one left it out.
    game_day = getattr(args, "game_day", None)

    # CBS'S OWN DESIGNATIONS (`--cbs-designations`, built 2026-10-20, OFF
    # until the StatsDeck switch). With it on, every page is captured with its
    # icon sidecar (see sffl.cbs_icons): the labels set each projection's
    # `status`, so `is_out` finally has CBS's Out/IR/PUP/SUSP to act on, and
    # the roster's labels join the injury block as "cbs" intel. With it off
    # the capture calls below are exactly what they were.
    cbs_designations = getattr(args, "cbs_designations", False)
    icons_kw = {"icons": True} if cbs_designations else {}
    designation_failures = []
    label_puzzles = {}      # {name: a CBS label nobody here can read}
    label_gaps = []         # (page, rows) where a few can't be told apart
    cbs_injury_rows = []
    roster_icons = {}
    injury_roster_rows = None
    injury_source_notes = None
    official_week = None

    capture_error = None
    signed_out = False
    # The same, but from a projections page: the session ended after the roster
    # page was read, so the digest has a roster and not all of its scores.
    signed_out_midway = False
    # True when `capture_error` is the roster page refusing to parse
    # (`cbs_roster.RosterUnreadable`), not a failed capture.
    roster_unreadable = False
    # (players starting on the team page, lg.starters): a short lineup heads
    # the digest, since nobody in a slot scores zero (board c44b2d8b). A
    # count, not the page's EMPTY rows: CBS shows one beside a full lineup
    # for a position nobody starts at (board da76847f, 11-24).
    starters_set = None
    # Distinct from `capture_error` - see `_AllProjectionsFailed`'s
    # docstring and `compose`'s. Set ONLY when the roster was read fine but
    # every one of the four projection pages failed.
    projections_capture_error = None
    roster_names = []
    # None means "capture never got far enough to know" - distinct from a
    # successful parse that legitimately found nobody starting. `compose`
    # renders those two states differently (see its docstring), so this
    # must not default to `[]`.
    current_starters = None
    # Week/freshness validation outcomes. None means "the check did not
    # fire", never "the check passed" - compose distinguishes the two.
    week_mismatch = None
    stale_projections = None
    # None means "not attempted" (Sunday, or --no-trade); [] would claim the
    # search ran and found nothing.
    trade_targets = None
    trade_error = None
    # None, not [] - [] would assert "checked, nobody is on bye" on a run
    # that never got far enough to look.
    starters_on_bye = None
    stale_intel_dropped = 0
    waiver_targets = None
    waiver_unchecked = []
    waiver_blocked = False
    waiver_error = None
    next_bye = None
    next_week_holes = None
    projections_age_hours = None
    # None, not [] - see compose's docstring. [] would render "BENCH ... (0)"
    # and assert an empty bench on a run where the roster was never read at
    # all, which is a claim this code cannot make.
    roster_board = None
    # Current starters that were never scored. `None` for the same reason
    # `current_starters` is: until the projections parse, nobody knows.
    unevaluated_starters = None
    # Names CBS has in the STARTING lineup who will not play. None until the
    # projections (which carry the designations) are read: `alert_severity`.
    starters_out = None
    # Who can't be moved because his game has started (an `alert.Locked`).
    # None until the roster and a projections page were read.
    locked = None
    # Starters on their bye who are not out as well, for the Overview line.
    starters_bye = []
    roster_path = None
    reports = []
    sidelined = []
    result = None
    age_days = 0
    # (group, reason) for each of the four position-group pages that could
    # NOT be captured or parsed on THIS run. Distinct from
    # POSITION_NOT_CAPTURED below: that means the pipeline never covers this
    # position at all (a permanent scope limit); this means it normally
    # does and THIS run's fetch of it failed (a transient, one-run
    # problem) - conflating the two would make a DST page that starts
    # 404ing in week 6 read as "we've never captured defenses," which is
    # false and hides the actual, fixable failure.
    group_failures = []
    # (name, pos, kept_group, dropped_group) for every TRUE cross-group
    # projection duplicate `_merge_projection_groups` found - EMPTY in the
    # ordinary case. Tracked here (not just printed inside the merge) so
    # it can also reach the pushed body and the exit code, like every
    # other degradation this command reports.
    cross_group_duplicates = []
    # (name, pos, team) for every projection row that STILL collides after
    # keying on all three fields - see the by_key construction below and
    # `cbs_roster`'s module docstring's "THE COMPOSITE KEY IS A HEURISTIC"
    # note. EMPTY in the ordinary case; the key is a strong disambiguator
    # but not a PROVEN-unique one, so this is the safety net for whatever
    # it still cannot tell apart (e.g. two same-named players at the same
    # position on the same team).
    residual_projection_duplicates = []
    # (group, row_count) for every position-group page whose parsed rows
    # ALL came back with `player_id == ""` this run, despite having rows at
    # all - Task 3b review round 1 Important 3: without this, `sffl.
    # capture.capture` silently losing its id extraction on one page (a
    # CBS markup change, say) degrades every join on that page's rows back
    # to the (name, team, pos) composite FOREVER, with zero indication
    # anywhere - exactly the rot Task 3b's own brief asked this feature to
    # guard against. A single row lacking an id (real churn - a player
    # dropped from a live page between one capture and the next) is NOT
    # reported here; only TOTAL loss across an entire page's rows is,
    # since that is the signal a real extraction regression produces (a
    # live capture 2026-08-30 measured 100%, 98/98, 32/32, and 32/32
    # coverage across the four groups - occasional single misses are
    # normal, wholesale loss is not).
    id_coverage_losses = []
    # Roster rows whose CBS id and (name, team, pos) find different
    # projections: (RosterRow, by_id, by_name). See IdentityIndex.disagreement.
    id_name_disagreements = []

    try:
        # ROSTER FIRST, its own capture() call, and any failure here still
        # suppresses the whole digest exactly as before this task - an
        # unverified roster parses to an empty one, and nothing downstream
        # can be trusted once that has happened.
        roster_written = capture({"roster": args.team_url}, args.out_dir,
                                 args.profile_dir, **icons_kw)
        roster_path = roster_written[args.team_url]
        # parse_lineup_rows, not parse_lineup/parse_roster: the page also
        # carries Jeff's CURRENT starting lineup, which is the actual
        # start/sit value - compose() renders it against the optimum
        # below. Each `RosterRow(name, slot, team)` keeps its own slot AND
        # team rather than collapsing by name alone (see cbs_roster's
        # module docstring) - the fix for a real, reproduced bug: a
        # roster carrying the SAME NFL team for both TQB and DST used to
        # silently lose the second row's slot entirely, rendering that
        # slot `-- UNFILLED` at exit 0 with no mention anywhere.
        starter_rows, reserve_rows = parse_lineup_rows(roster_path)
        starters_set = (len(starter_rows), lg.starters)
        roster_rows = starter_rows + [r for r in reserve_rows
                                      if r not in starter_rows]
        # `current_starters` is (name, pos, team) triples, not bare names -
        # see `alert.compose`'s docstring for why name alone cannot tell
        # two same-named starters apart (the same Chargers TQB/DST shape).
        # `r.team` is normalized here (minor review fix): `RosterRow.team`
        # is RAW off the page (see cbs_roster's module docstring - a
        # page-parsing module has no opinion on identity normalization),
        # but `alert._start_sit_diff` compares this tuple's team against
        # `Candidate.team`, which IS normalized (`PlayerProjection.team` is
        # normalized at parse time by `cbs_weekly.parse`). Left raw, a
        # JAX/WSH/LVR-coded starter would build a key that never matches
        # its own optimal-lineup entry and land in BOTH the START and SIT
        # columns - latent today only because every fixture's team codes
        # already happen to be canonical.
        current_starters = [(r.name, r.slot, normalize_team(r.team))
                            for r in starter_rows]
        roster_names = [r.name for r in roster_rows]
        injury_roster_rows = roster_rows
        kickoffs = _game_locks(roster_path, week, lg.season,
                               getattr(args, "week1", None) or lg.week1).times
        if cbs_designations:
            try:
                roster_side = cbs_icons.read_sidecar(
                    cbs_icons.sidecar_path(roster_path))
                roster_icons = cbs_icons.settle_page(
                    roster_side, dict((r.player_id, normalize_team(r.team))
                                      for r in roster_rows), week, kickoffs)
                if roster_side.rows_skipped:
                    label_gaps.append(("roster", "%d of %d rows" % (
                        roster_side.rows_skipped, roster_side.rows_scanned)))
                cbs_injury_rows = cbs_icons.roster_rows(
                    roster_rows, roster_icons, week,
                    datetime.date.today().isoformat())
            except (OSError, ValueError) as exc:
                designation_failures.append(("roster", str(exc)))
        age_days = int(
            (datetime.datetime.now()
             - datetime.datetime.fromtimestamp(os.path.getmtime(roster_path)))
            .total_seconds() // 86400)

        curves = load_curves(args.curves) if args.curves else None

        # EACH of the four position-group pages gets its OWN capture() call,
        # in its OWN try/except - not one combined call for all four. A
        # single combined call shares one browser-navigation loop inside
        # `capture()` (see capture.py) that raises and stops on the FIRST
        # page that fails, so pages later in that one call would never even
        # be attempted - exactly the outcome Task 3 exists to prevent ("a
        # failure on one page should not prevent the other three from being
        # captured and scored"). Recovering already-written pages from a
        # single failed combined call was considered and rejected: it would
        # depend on capture.py's internal out_dir/name.txt file-naming
        # scheme, which is not part of its documented return-or-raise
        # contract and which this task's file scope does not include
        # changing. The cost is real (see the report's timing section) but
        # bounded and predictable, and correctness under partial failure
        # matters more here than shaving a few seconds off a background job.
        group_rows = []
        page_stamps = {}
        written_paths = {}
        for group in ALERT_GROUPS:
            url = (args.projections_url
                   if group == "RB-WR-TE" and args.projections_url
                   else _projections_url(group, week))
            try:
                written = capture({group: url}, args.out_dir,
                                  args.profile_dir, **icons_kw)
                rows = parse_weekly(written[url], group=group,
                                    week=week, season=lg.season)
            except (CaptureError, ValueError) as exc:
                group_failures.append((group, str(exc)))
                if isinstance(exc, SessionExpired):
                    signed_out_midway = True
                continue
            if cbs_designations:
                # CBS's label sets `status` where the page text carried none;
                # a label naming another week never does (cbs_icons).
                marked = cbs_icons.mark_page(rows, written[url], week,
                                             kickoffs)
                if marked.problem:
                    designation_failures.append((group, marked.problem))
                if marked.partial:
                    label_gaps.append((group, marked.partial))
                label_puzzles.update(marked.unreadable)
            group_rows.append((group, rows))
            # The page stamps its own freshness. Read here, while the file
            # path is still in hand, because nothing downstream keeps it.
            page_stamps[group] = read_report_stamp(written[url])
            written_paths[group] = written[url]
            if rows and not any(p.player_id for p in rows):
                id_coverage_losses.append((group, len(rows)))

        if not group_rows:
            # Every single position-group page failed - the projections
            # half of this run learned NOTHING. Nothing downstream can be
            # SCORED, but the ROSTER above was read fine, which is a
            # meaningfully different failure from the roster capture
            # failing outright - `_AllProjectionsFailed` (not
            # `CaptureError`) keeps the two apart all the way to `compose`,
            # which renders a message that says so and does NOT tell the
            # reader to re-run cbs_login.py for a problem login had nothing
            # to do with.
            raise _AllProjectionsFailed(
                "all %d position-group projection pages failed to capture "
                "or parse: %s" % (
                    len(ALERT_GROUPS),
                    "; ".join("%s (%s)" % (g, m) for g, m in group_failures)))

        # WEEK VALIDATION. `--week` used to be accepted by parse() and
        # dropped on the floor: a saved week-3 page handed to a week-4 run
        # exited 0 and produced a confident lineup. Two independent signals
        # now guard it, and they catch different failures:
        #
        #   1. Cross-page opponent agreement. Every page in one run is the
        #      same NFL week and TQB/DST both list all 32 teams, so a mixed
        #      pair disagrees on essentially every shared team (measured:
        #      32/32). Judged by RATIO, because CBS's own TQB page ships a
        #      known 2-team OPP defect - see cbs_weekly.WEEK_MISMATCH_RATIO.
        #   2. Page freshness. The page's own "REPORT UPDATED AS OF" stamp,
        #      which the in-season spec named as the staleness signal and
        #      which nothing read until now.
        #
        # Neither can be a hard failure: this job runs unattended ninety
        # minutes before kickoff, and refusing to send anything because one
        # signal looks off is strictly worse than sending a lineup that says
        # so. Both degrade the run and are rendered in the message.
        pages_by_group = dict(group_rows)
        n_shared = shared_team_count(pages_by_group)
        conflicts = week_conflicts(pages_by_group)
        if n_shared and (float(len(conflicts)) / n_shared) > WEEK_MISMATCH_RATIO:
            week_mismatch = (len(conflicts), n_shared, conflicts[:3])

        known = [t for t in page_stamps.values() if t is not None]
        if known:
            newest = max(known)
            age_h = (datetime.datetime.now() - newest).total_seconds() / 3600.0
            projections_age_hours = age_h
            if age_h > STALE_PROJECTIONS_HOURS:
                stale_projections = (age_h, newest)

        projections, _owner_group, cross_group_duplicates = (
            _merge_projection_groups(group_rows))

        # Keyed on `p.key()` - `identity.resolve_key`'s SINGLE per-row key:
        # a real CBS `player_id` (lifted from a `playerpage/<id>` link by
        # `sffl.capture.capture`) when the row has one, `identity.
        # player_key`'s (name, team, pos) composite as the documented
        # fallback when it does not. This IS the right tool HERE - deduping
        # `projections` against ITSELF is a SYMMETRIC, single-source check
        # (see `resolve_key`'s own docstring, corrected in Task 3b review
        # round 1: it is the WRONG tool for the asymmetric roster ↔
        # projections join further below, which uses `IdentityIndex`
        # instead). NOT (name, pos): the NFL has had two simultaneously
        # active players sharing a name at the same position on DIFFERENT
        # teams (real, not hypothetical - see `_merge_projection_groups`'s
        # docstring), and a (name, pos) key would silently merge them,
        # handing one player's projection to the other. THE COMPOSITE
        # FALLBACK IS STILL A HEURISTIC, NOT A PROVEN-UNIQUE IDENTITY - see
        # `cbs_roster`'s module docstring for why - so a residual collision
        # (two rows that still share this key) is DETECTED and REPORTED
        # here, exactly like `_merge_projection_groups`'s cross-group one,
        # never silently resolved by keeping the first and dropping the
        # second. This also naturally catches a within-group duplicate
        # `_merge_projection_groups` deliberately leaves untouched (see its
        # docstring) whenever that duplicate is a TRUE one rather than a
        # normalize_name suffix collision between two different real
        # players (those have different keys here too, since name differs)
        # - UNLESS both rows carry ids, in which case a suffix collision
        # like that can no longer happen here at all: their ids differ, so
        # their resolve_key values differ too. This branch is therefore
        # only ever reached via the composite fallback - a genuine id
        # collision (two DIFFERENT rows both claiming the SAME id) is the
        # one case an id cannot resolve either, and lands here just as
        # loud, correctly described below as a JOIN KEY collision, not
        # asserted to be caused by a missing id (Task 3b review round 1
        # minor: the pushed-body banner used to claim EVERY residual here
        # was "because at least one of them carried no CBS id," which is
        # false for the shared-id case - the per-row WARNING below already
        # named that case correctly; only the pushed-body banner text was
        # wrong, and is now worded to cover both without asserting which).
        by_key = {}
        for p in projections:
            key = p.key()
            if key in by_key and by_key[key] is not p:
                print("  WARNING: %r (%s, %s) shares its join key with %r "
                      "(%s, %s) even after the id-first, composite-fallback "
                      "join (see identity.resolve_key) - this is either a "
                      "true duplicate row, an id CBS assigned to two rows, "
                      "or two DIFFERENT real players whose (name, team, "
                      "position) composite happened to collide (e.g. a "
                      "generational suffix normalize_name strips) because "
                      "at least one of them carried no CBS id. Keeping the "
                      "first row seen, dropping this one so the pool is not "
                      "double-counted."
                      % (p.name, p.pos, p.team, by_key[key].name,
                         by_key[key].pos, by_key[key].team))
                residual_projection_duplicates.append((p.name, p.pos, p.team))
                continue
            by_key[key] = p

        # THE ACTUAL ROSTER <-> PROJECTIONS JOIN - deliberately NOT built by
        # calling `resolve_key` per roster row and looking that single key
        # up in `by_key`. Task 3b review round 1 reproduced, live, exactly
        # why that is wrong: `resolve_key` never computes a composite key
        # for a row that HAS an id, so if the roster's capture carried real
        # ids while a projections page's capture (this run) carried none at
        # all - the two sides of this join CAN legitimately disagree, since
        # each page's id extraction succeeds or degrades independently -
        # every roster row's `"id:<n>"` key missed `by_key` entirely (every
        # projection in it was keyed by ITS OWN composite instead) and
        # NOTHING fell back to anything. Result: BEST LINEUP 0.00 pts,
        # every slot UNFILLED, exit 0, no DEGRADED banner - worse than the
        # heuristic this task replaced, and completely silent.
        #
        # `IdentityIndex` (see identity.py) is the fix: every surviving
        # projection is indexed under BOTH its id (if it has one) AND its
        # composite key, and a lookup tries the id first, falling back to
        # composite - so either side losing its ids independently still
        # resolves via whichever key the OTHER side can supply. Built from
        # `by_key.values()`, not `projections` directly, so it inherits the
        # dedup already done above (a true duplicate never reaches it).
        lookup_index = IdentityIndex()
        for p in by_key.values():
            lookup_index.add(p.player_id, p.name, p.team, p.pos, p)

        # Each `RosterRow` already knows its OWN slot and team - no more
        # "which position does this bare name mean" ambiguity to detect:
        # `parse_lineup_rows` never collapsed the Chargers TQB/DST case (or
        # any other same-name-different-row case) in the first place, so
        # each row is looked up independently and CORRECTLY, not merely
        # flagged as unresolvable. `resolved` maps each `RosterRow` (the
        # namedtuple itself, hashable) to its matching `PlayerProjection`,
        # or omits it entirely when `lookup_index` finds nothing - the
        # single source every downstream computation below reads from,
        # rather than each recomputing its own key/lookup independently.
        resolved = {}
        for r in roster_rows:
            match = lookup_index.get(r.player_id, r.name, r.team, r.slot)
            if match is not None:
                resolved[r] = match
            # The id wins (above), but a row whose id and name each find a
            # DIFFERENT projection is scored as someone it may not be: say
            # so (board 2d495828, Ultron's idea from 732f74ba).
            both = lookup_index.disagreement(r.player_id, r.name, r.team,
                                             r.slot)
            if both is not None:
                id_name_disagreements.append((r, both[0], both[1]))
        settle_team_qb_byes([p for _g, rows in group_rows for p in rows])
        # The team page carries his label too, for when the projections page's
        # could not be read.
        label_puzzles.update(cbs_icons.apply_designations(
            resolved.values(), roster_icons, week).unreadable)
        label_puzzles = dict((p.name, label_puzzles[p.name])
                             for p in resolved.values()
                             if p.name in label_puzzles
                             and not is_out(p.status))

        # Which positions had NO usable data this run because their OWN
        # page failed to capture or parse - as opposed to a position no
        # group covers at all (a permanent scope limit). Checked BEFORE
        # `covered_positions` below in the loop, because a failed group's
        # position is also, incidentally, absent from `covered_positions`
        # (no rows came back from it) - without this check that transient,
        # one-run failure would misreport as "this pipeline has never
        # captured this position," which is false and was flagged by a
        # reviewer against a stubbed K-page failure.
        failed_positions = set()
        for failed_group, _reason in group_failures:
            failed_positions |= GROUP_POSITIONS.get(failed_group, frozenset())

        # C1. Which of CBS's eight starters could not be scored at all, and
        # WHY. Before this task only RB-WR-TE was ever captured, so the TQB,
        # the kicker and the defense had no projection and were not in
        # `resolved`; the START/SIT diff in `compose` is a set difference,
        # so before that fix they landed in the SIT column every single
        # week, dressed as merit-based bench advice.
        #
        # The covered positions are read off the MERGED pages themselves
        # rather than off a group name, because what actually decides
        # whether a missing projection is expected is what the pages
        # contained - and after this task that is ordinarily all four
        # groups, not one. A starter whose position IS covered and who
        # still has no row is a different animal - a data problem, not a
        # scope limit - and the two must not be reported as one thing.
        covered_positions = set(p.pos for p in projections)

        def _why_unscored(row):
            """Why this roster row has no projection. See _UNEVALUATED_REASONS.

            Factored out because the BENCH board needs the SAME answer for a
            RESERVE, and the two must never drift: a bench player and a
            starter with identical missing data have identical causes, and
            two copies of this ladder would eventually disagree about which.
            """
            if row.slot in failed_positions:
                return PROJECTION_PAGE_FAILED
            if row.slot and row.slot in covered_positions:
                return PROJECTION_MISSING
            return POSITION_NOT_CAPTURED

        unevaluated_starters = []
        for row in starter_rows:
            if row in resolved:
                continue
            unevaluated_starters.append(
                (row.name, row.slot, _why_unscored(row)))

        # GAMES THAT HAVE STARTED (board 13979830). Until 12-26 the digest
        # ignored them, and on a Saturday advised swapping two kickers who had
        # both played on Friday. So every candidate below carries his lock, and
        # the lineup is the best one that can still be reached.
        locks = _game_locks(roster_path, week, lg.season,
                            getattr(args, "week1", None) or lg.week1)
        lock_of, locked = _roster_locks(locks, roster_rows, starter_rows,
                                        resolved)

        def _candidate(r):
            """The roster row as the optimizer sees him, lock included. A
            locked player nobody could score still holds his place. One who is
            out adds nothing, whatever CBS still projects: counting that hid
            what a pickup in his place is worth."""
            lock = lock_of.get(r, "")
            if r not in resolved:
                return Candidate(name=r.name, pos=r.slot, points=0.0,
                                 team=normalize_team(r.team), lock=lock)
            p = resolved[r]
            return Candidate(
                name=p.name, pos=p.pos, team=p.team, positions=p.positions,
                points=(0.0 if is_out(p.status)
                        else score_week(lg, p, curves)), lock=lock)

        # Nothing can be done about a locked starter who is out, so he is no
        # reason to call the lineup one to fix; he is marked in the lineup.
        sidelined = sorted((resolved[r].name, resolved[r].status)
                           for r in roster_rows
                           if r in resolved and is_out(resolved[r].status)
                           and lock_of.get(r) != HELD)
        starters_out = [resolved[r].name for r in starter_rows
                        if r in resolved and is_out(resolved[r].status)
                        and not locks.locked(normalize_team(r.team))]
        # A bye player scores 0.00 (`score_week`), so a starter on his bye
        # stays in the lineup only when nothing better is rostered at that
        # slot - correct, and the most actionable thing the Friday digest can
        # flag, since it is exactly what a waiver claim fixes. A RESERVE on
        # his bye is no candidate at all: he would be named as a START.
        on_bye_keys = set(
            (resolved[r].name, resolved[r].pos)
            for r in roster_rows if r in resolved and resolved[r].on_bye())
        starters_bye = [
            resolved[r].name for r in starter_rows
            if r in resolved and not is_out(resolved[r].status)
            and (resolved[r].name, resolved[r].pos) in on_bye_keys]

        result = best_lineup(lg, [
            _candidate(r) for r in roster_rows
            if lock_of.get(r) == HELD
            or (r in resolved and not is_out(resolved[r].status)
                and (r in starter_rows or not resolved[r].on_bye()))])

        # WAIVER TARGETS - the whole reason the Tuesday run exists, and
        # missing from it until 2026-09-16. The digest reasoned only about
        # players Jeff ALREADY OWNS: it told him who was hurt and what his
        # best lineup was, then stopped - on the one day of the week when the
        # actionable question is "who should I ADD". `sffl week --waivers`
        # had ranked free agents since August; nothing ever wired it here.
        #
        # Ranked by marginal lineup gain, not by projection, for the same
        # reason the trade block is (see sffl.trade): a fourth receiver's
        # points are mostly unreachable in a lineup that starts one WR and
        # three FLEX, so raw projection overvalues depth you already have.
        # Each target carries the DROP that pays for it - the roster is
        # capped at 13, so an add with no named release cannot be submitted.
        # Tuesday AND Friday (Jeff, 2026-10-02: "just like Tue"). Each target
        # is tagged with its CBS availability token (W (10/3)): claims run
        # Tuesday to Saturday nights, and players clear on different ones.
        if args.kind in ("tuesday", "friday") and "RB-WR-TE" not in written_paths:
            # The page the classifier below is built from was refused or not
            # captured (PROJECTIONS DEGRADED says why). Ranking claims without
            # Jeff's RB, WR and TE scored would measure every add against a
            # lineup with its flex slots empty, so say so instead of the bare
            # KeyError the 11-24 Tuesday digest printed.
            waiver_error = ("the RB-WR-TE projections page failed this run "
                            "(see PROJECTIONS DEGRADED)")
        elif args.kind in ("tuesday", "friday") and not locks.problem:
            try:
                # Lowest projection first: between two who are out, and so
                # count 0 alike, the drop is still the one CBS rates lower.
                my_cands = [_candidate(r) for r in sorted(
                    (r for r in roster_rows if r in resolved or r in lock_of),
                    key=lambda r: score_week(lg, resolved[r], curves)
                    if r in resolved else 0.0)]
                owned_keys = set((c.name, c.pos, c.team) for c in my_cands)
                # One classifier for the pool, built from the page that
                # produced most of it. `_cmd_week` keys a classifier per
                # FILE because its pages can arrive in either row shape;
                # here every page came from the same `capture()` in this
                # run, so they share a shape and one classifier is honest.
                fa_classify = _avail_classifier(
                    written_paths["RB-WR-TE"],
                    _load_owner_codes(DEFAULT_PROFILE))
                in_time, unchecked, row_of = [], [], {}
                seen_free = False
                for p in projections:
                    if (p.name, p.pos, p.team) in owned_keys:
                        continue
                    if fa_classify(p.avail or "") != "available":
                        continue      # owned by another manager, or unclear
                    seen_free = True
                    if is_out(p.status):
                        continue      # will not play; not a claim worth making
                    can = locks.in_time(p.team, p.avail or "")
                    if can is False:
                        continue      # he plays before Jeff could have him
                    c = Candidate(name=p.name, pos=p.pos,
                                  points=score_week(lg, p, curves),
                                  team=p.team, positions=p.positions)
                    row_of[id(c)] = p
                    (in_time if can else unchecked).append(c)
                if not seen_free:
                    # A tag in a new shape reads as another manager's team.
                    waiver_error = NOBODY_FREE
                best = rank_adds(lg, my_cands, in_time, 3)
                waiver_blocked = bool(
                    best and not best[0].net and best[0].gain)
                best = [a for a in best if a.net]
                scored_as = dict(((p.name, p.pos, p.team), p)
                                 for p in resolved.values())
                # Four, so that "and more" can be said after three names.
                waiver_unchecked = [
                    a.player.name for a in rank_adds(lg, my_cands, unchecked, 4)
                    if a.net and (len(best) < 3
                                  or add_order(a) < add_order(best[-1]))]
                waiver_targets = [
                    (a.player.name, a.player.pos, a.net,
                     _drop_name(a.drop.name, scored_as.get(
                         (a.drop.name, a.drop.pos, a.drop.team)))
                     if a.drop else None,
                     row_of[id(a.player)].player_id or "",
                     (row_of[id(a.player)].avail or "").strip()) for a in best]
            except Exception as exc:
                # Same posture as the trade block: a convenience on a job
                # whose real purpose is injury news. Reported, never fatal.
                waiver_error = "%s: %s" % (type(exc).__name__, str(exc)[:160])

        # EVERY rostered player, not just the eight that got slotted. All
        # thirteen were already CONSIDERED above (`roster_rows` is starters
        # plus reserves); until this existed the digest simply never showed
        # the twelve-odd numbers behind the eight names it printed, so a
        # reserve out-projecting a startable starter was invisible on the
        # phone. Out players are scored and listed here WITH their status
        # rather than dropped: `best_lineup` must not pick them (it does not
        # - they are filtered out of the pool above), but the reader still
        # needs to see who they are and what they would have been worth.
        # TRADE TARGETS - FRIDAY ONLY, and never at the cost of the digest.
        # Friday is the planning message with two days of runway; Sunday is
        # ninety minutes from kickoff and has no use for a trade idea. The
        # whole block is wrapped because it is a nice-to-have bolted onto a
        # job whose real purpose is telling Jeff who is hurt: four extra page
        # captures must not be able to take that down, so ANY failure here
        # degrades to a one-line note and the alert goes out regardless.
        # getattr, not args.no_trade: this function is called directly with a
        # hand-built Namespace by a good deal of the test suite, and a new
        # required attribute would break every one of those callers for a
        # flag they have no opinion about.
        # TUESDAY, not Friday: drop/add opens Tuesday in this league, and the
        # trade block is part of that planning message. Friday keeps the
        # practice report. Nothing is captured or said once trades have closed
        # (the 12-15 and 12-22 digests of 2026 still suggested some).
        wants_trades = (args.kind == "tuesday"
                        and not getattr(args, "no_trade", False))
        if wants_trades and "trade_deadline" in lg.mistyped:
            # Nobody can tell whether they have closed: better no tip than one
            # that comes too late.
            trade_error = ("the trade deadline in the league file can't be "
                           "read, so trades may have closed")
        elif wants_trades and lg.trades_open(season_mod.today()):
            try:
                ros_rows = []
                # Keyed "<group>-ROS", NOT "<group>": `capture` names the
                # file it writes after the key, so reusing the weekly name
                # OVERWRITES data/captures/<group>.txt with rest-of-season
                # content. Harmless inside a single run (the weekly parse is
                # already done by here) but it leaves the on-disk weekly
                # capture silently holding the wrong season's numbers, which
                # is exactly the kind of thing someone debugs for an hour.
                for group in ALERT_GROUPS:
                    written = capture({ROS_GROUPS[group]: _ros_url(group)},
                                      args.out_dir, args.profile_dir)
                    ros_rows.extend(parse_weekly(
                        written[_ros_url(group)], group=ROS_GROUPS[group],
                        week=week, season=lg.season))
                # Loaded here rather than assumed in scope: `_cmd_alert`
                # never needed owner codes before this block, and referring
                # to a name that only exists in `_cmd_week`/`_cmd_trade` is
                # what made the first live Friday run report
                # "NameError: name 'owner_codes' is not defined".
                ros_classifier = _avail_classifier(
                    written[_ros_url(ALERT_GROUPS[-1])],
                    _load_owner_codes(DEFAULT_PROFILE))
                mine_names = set(normalize_name(r.name) for r in roster_rows)
                owned_by, my_token, hits = _split_pool_by_owner(
                    ros_rows, ros_classifier, mine_names, normalize_name)
                if my_token is None:
                    trade_error = ("could not tell which owner column is "
                                   "yours on the rest-of-season pages")
                elif hits < len(mine_names) / 2:
                    # A weak match means the token is probably wrong, and a
                    # wrong token would rank YOUR OWN players as targets.
                    trade_error = (
                        "only %d of %d rostered players matched the owner "
                        "column, too few to trust which team is yours"
                        % (hits, len(mine_names)))
                else:
                    def _ros_pts(p):
                        # From the coming week on a Tuesday: the week just
                        # played is no longer a game left to count.
                        p.games = float(
                            games_remaining(week, p.bye)) or 1.0
                        return (score_season_calibrated(lg, p, curves)
                                if curves else score_season(lg, p))
                    mine_ros = [Candidate(p.name, p.pos, _ros_pts(p), p.team,
                                          p.positions)
                                for p in owned_by[my_token]]
                    market = [(Candidate(p.name, p.pos, _ros_pts(p), p.team,
                                         p.positions),
                               token)
                              for token, players in sorted(owned_by.items())
                              if token != my_token for p in players]
                    trade_targets = rank_targets(lg, mine_ros, market, top=3)
            except Exception as exc:
                # DELIBERATELY BROAD, and only around this block. The narrow
                # `except (CaptureError, ValueError)` around the projections
                # capture above must STAY narrow - broadening it would mask a
                # real capture defect as a data problem. Here the calculus is
                # reversed: this block is a convenience bolted onto a job
                # whose actual purpose is telling Jeff who is hurt, and no
                # failure in it - a KeyError from a changed page, an
                # arithmetic error in scoring, anything - may be allowed to
                # stop that message going out ninety minutes before he needs
                # it. The failure is REPORTED in the digest, never swallowed.
                # KeyboardInterrupt and SystemExit derive from BaseException
                # and are still not caught.
                trade_error = "%s: %s" % (type(exc).__name__, str(exc)[:160])

        # NEXT WEEK'S BYES, from the BYE column already on this week's pages -
        # no extra capture. The warning that fires ON the bye week is late:
        # this one leaves days to claim a replacement. Hence the look-ahead
        # lives here rather than in a job of its own, and Sunday only repeats
        # the part that is actionable.
        nxt = args.week + 1
        next_bye = sorted(
            (resolved[r].name, resolved[r].pos)
            for r in roster_rows
            if r in resolved and resolved[r].bye == nxt)
        # UNCOVERABLE is the part worth waking someone for: a slot with no
        # rostered replacement once the bye players are removed. Computed by
        # re-running the optimizer without them rather than by counting
        # positions, because the lineup's FLEX rules decide what covers what
        # and duplicating that logic here would eventually disagree with it.
        if next_bye:
            names_out = set(next_bye)
            survivors = [
                Candidate(name=resolved[r].name, pos=resolved[r].pos,
                          points=score_week(lg, resolved[r], curves),
                          team=resolved[r].team,
                          positions=resolved[r].positions)
                for r in roster_rows
                if r in resolved and not is_out(resolved[r].status)
                and (resolved[r].name, resolved[r].pos) not in names_out]
            next_week_holes = sorted(
                slot for slot, pick in best_lineup(lg, survivors).slots
                if pick is None)

        starters_on_bye = sorted(
            (p.name, p.pos) for _slot, p in result.slots
            if p is not None and (p.name, p.pos) in on_bye_keys)

        roster_board = []
        for r in roster_rows:
            if r in resolved:
                p = resolved[r]
                roster_board.append(BoardRow(
                    name=p.name, pos=p.pos, team=p.team,
                    points=score_week(lg, p, curves),
                    status=p.status or "", why=None,
                    on_bye=p.on_bye()))
            else:
                roster_board.append(BoardRow(
                    name=r.name, pos=r.slot, team=normalize_team(r.team),
                    points=None, status="", why=_why_unscored(r),
                    on_bye=False))
    except _AllProjectionsFailed as exc:
        # Checked as its OWN except, ahead of (never merged into)
        # CaptureError/ValueError below - see the class's own docstring for
        # why conflating the two misdirects the reader to the wrong fix.
        projections_capture_error = str(exc)
    except (CaptureError, ValueError) as exc:
        capture_error = str(exc)
        signed_out = isinstance(exc, SessionExpired)
        # A subclass of ValueError, so the same suppression; only the
        # digest's heading and fix differ (see `compose`).
        roster_unreadable = isinstance(exc, RosterUnreadable)

    # C2. A failed injury fetch is NOT a quiet week. This used to be a bare
    # `if args.injuries and os.path.exists(...)`: with StatsDeck down or
    # `claude -p` failing there is no file, `reports` stayed [], and the
    # digest printed "no designations on your roster." and "nothing new." -
    # byte-identical to a genuinely quiet week - and exited 0. The only
    # warning went to stderr, which never reaches the phone. Every branch
    # below now produces either real rows or a reason the reader can see.
    injury_error = None
    injuries_age_minutes = None
    injury_fetch_failed = False
    if not args.injuries:
        # Not a failure - nobody asked for injury data on this invocation -
        # but the message must still not claim a clean roster it never
        # looked at. Rendered, not counted against the exit code.
        injury_error = ("no --injuries file was given to this run, so no "
                        "injury feed was read at all")
    elif not os.path.exists(args.injuries):
        injury_error = (
            "%s does not exist - the injury fetch step (see "
            "ops/run_alert.sh and logs/alert-<kind>.log) did not produce a "
            "file" % args.injuries)
        injury_fetch_failed = True
    else:
        try:
            # Parsed once; the rows, the source notes and the report's week
            # all come from this one payload.
            payload = read_injuries(args.injuries)
            loaded = reports_from(payload)
            # The direct feed's rows carry CBS ids, so they are matched by id
            # first (and a TQB unit gets its quarterbacks' lines). StatsDeck's
            # carry none and keep the name match - see injuries.for_roster.
            if any(r.cbs_id for r in loaded) and injury_roster_rows is not None:
                reports = for_roster(loaded, roster_names,
                                     roster_rows=injury_roster_rows)
            else:
                reports = for_roster(loaded, roster_names)
            injury_source_notes = source_notes_from(
                payload, espn_later=gameday.digest_time(game_day)) or None
            # The official report's own week, printed in its heading (board
            # c9c9c5ea): on a Tuesday nflverse's newest report is the week
            # just played. Display only - the lineup gate reads CBS's
            # week-scoped labels, never this.
            official_week = report_week_from(payload)
            # Drop intel about games already played - see
            # injuries.INTEL_MAX_AGE_DAYS for the Week-2-note-in-Week-4 bug.
            reports, stale_intel_dropped = fresh_intel(
                reports, datetime.date.today())
            injuries_age_minutes = int(
                (datetime.datetime.now()
                 - datetime.datetime.fromtimestamp(
                     os.path.getmtime(args.injuries)))
                .total_seconds() // 60)
        except Exception as exc:
            # DELIBERATELY BROAD, and only around the injury payload - see
            # the narrow `except (CaptureError, ValueError)` above, which
            # must stay narrow because that path suppresses the lineup and
            # broadening it would mask a real capture defect as a news
            # problem.
            #
            # A file that exists but cannot be read or parsed is the same
            # class of failure as no file at all, and must not take the
            # whole alert down as a traceback: the lineup half of this
            # digest is still worth pushing, and an unattended job that
            # produces NOTHING ninety minutes before kickoff is the exact
            # outcome this branch exists to prevent. ValueError covers
            # json's decode error and injuries.load's own raise on a row
            # with no player name; OSError a read failure - but a payload
            # that is well-formed JSON of the WRONG SHAPE ({"report":
            # ["some prose"]}, or a dict where a list belongs) reaches
            # `row.get` and raises AttributeError/TypeError, which escaped
            # every handler in this process. fetch_injuries.sh's shape check
            # blocks the top-level case; it cannot vet each row. So every
            # non-exiting exception from parsing this file degrades the run
            # instead of ending it. KeyboardInterrupt and SystemExit derive
            # from BaseException and are still not caught here.
            reports = []
            injuries_age_minutes = None
            official_week = None
            injury_error = (
                "%s could not be parsed (%s: %s). The file EXISTS, so the "
                "fetch step ran - this is a payload problem, not a failed "
                "fetch, and the fix is at the source: check its shape "
                "against ops/fetch_injuries.sh."
                % (args.injuries, type(exc).__name__, exc))
            injury_fetch_failed = True

    # CBS's own labels for the roster, read from this run's capture. Left out
    # when the feed itself failed: the digest then says the status blocks are
    # empty because nothing was fetched, and a CBS row under that line would
    # contradict it. (The lineup gate above used CBS's labels either way.)
    if cbs_injury_rows and injury_roster_rows is not None and not injury_error:
        reports = reports + for_roster(
            rows_to_reports(cbs_injury_rows, "intel"), roster_names,
            roster_rows=injury_roster_rows)

    # Data that is real but not from this run is its own kind of wrong: it
    # renders last week's designations as today's. The alert says so, and
    # the run counts as degraded.
    if (injuries_age_minutes is not None
            and injuries_age_minutes > STALE_INJURIES_MINUTES):
        injury_fetch_failed = True

    # `current_starters` carries `parse_lineup`'s starters straight through
    # so `compose` can render the START/SIT diff against the optimum
    # itself - this used to be a second, stdout-only implementation of that
    # same diff living here, which the alert.py owner flagged as certain to
    # drift from compose's own rendering. One implementation now: compose's.
    blocks = compose_blocks(
        args.kind, age_days, reports, result, sidelined,
        capture_error=capture_error,
        roster_unreadable=roster_unreadable,
        starters_set=starters_set,
        signed_out=signed_out or signed_out_midway,
        game_day=game_day, locked=locked,
        current_starters=current_starters,
        unevaluated_starters=unevaluated_starters,
        injury_error=injury_error,
        injuries_age_minutes=injuries_age_minutes,
        projections_capture_error=projections_capture_error,
        roster_board=roster_board,
        week_mismatch=week_mismatch,
        stale_projections=stale_projections,
        projections_age_hours=projections_age_hours,
        trade_targets=trade_targets, trade_error=trade_error,
        waiver_targets=waiver_targets, waiver_error=waiver_error,
        waiver_unchecked=waiver_unchecked,
        waiver_blocked=waiver_blocked,
        starters_on_bye=starters_on_bye,
        stale_intel_dropped=stale_intel_dropped,
        next_week=args.week + 1, next_bye=next_bye,
        next_week_holes=next_week_holes,
        injury_source_notes=injury_source_notes,
        official_week=official_week,
        official_week_played=(
            args.kind == "tuesday" and official_week is not None
            and official_week <= args.week),
        # Friday or Sunday reading a report from before this
        # week (nflverse not yet updated): say so, so last
        # week's Questionable is not read as this week's.
        official_week_earlier=(
            args.kind != "tuesday" and official_week is not None
            and official_week < args.week))
    body = digest = plain(blocks)

    # A PARTIAL capture failure - one to three of the four position-group
    # pages, with the roster and at least one other page still good - must
    # be LOUD IN THE PUSHED MESSAGE ITSELF, not merely on stdout: this is
    # appended to `body` (the exact string handed to `send()` below), never
    # only printed separately, because a note that never reaches the phone
    # is exactly as invisible as the silent UNFILLED slot this task exists
    # to replace. Unlike `capture_error`, this never suppresses the digest -
    # `compose` above already rendered a real (if partial) lineup from
    # whatever DID come back, per the per-page isolation in the try block -
    # so this banner supplements that lineup instead of replacing it.
    # Skipped when `capture_error` OR `projections_capture_error` fired:
    # both of those already say nothing (or nothing scoreable) could be
    # verified at all, and a per-group breakdown under either would bury
    # the one fact that matters.
    if group_failures and not capture_error and not projections_capture_error:
        banner = ["!! PROJECTIONS DEGRADED: %d of %d position-group page(s) "
                  "could not be captured or parsed this run:"
                  % (len(group_failures), len(ALERT_GROUPS))]
        for group, reason in group_failures:
            banner.append("  - %s: %s" % (group, reason))
        banner.append(
            "  Any lineup slot normally filled from these group(s) may be "
            "missing or based on stale data this run - this is NOT the "
            "same as a position this pipeline never covers (see NOT "
            "EVALUATED above, if present).")
        body = body + "\n\n" + "\n".join(banner)

    # --cbs-designations asked for CBS's labels and a page's sidecar could not
    # be read: the will-not-play check on that page fell back to the page text,
    # which has never carried a designation. Said in the pushed body.
    if designation_failures and not capture_error:
        des_banner = ["!! CBS DESIGNATIONS UNAVAILABLE on %d page(s) - the "
                      "will-not-play check there used only the page text, "
                      "which carries none:" % len(designation_failures)]
        for page_name, reason in designation_failures:
            des_banner.append("  - %s: %s" % (page_name, reason))
        body = body + "\n\n" + "\n".join(des_banner)
    # One label of a player of Jeff's: he is ranked as if he plays, and said.
    if label_puzzles and not (capture_error or projections_capture_error):
        body += "\n\n" + "\n".join(
            "!! CAN'T READ CBS's label for %s: \"%s\". Check on CBS if he plays."
            % (name, label_puzzles[name]) for name in sorted(label_puzzles))
    # A few rows are no reason to doubt the page, so no failed run either.
    if label_gaps and not (capture_error or projections_capture_error):
        body += "\n\n" + "\n".join(
            "!! SOME LABELS on CBS's %s page can't be told apart (%s). Check "
            "your players on CBS." % gap for gap in label_gaps)

    # A TRUE cross-group projection duplicate (the same name, position, AND
    # team claimed by two different pages - see `_merge_projection_groups`)
    # is printed as a WARNING there, but that print reaches stdout ONLY -
    # unlike every other degradation this command reports, it never
    # reached the pushed body or the exit code before a reviewer flagged
    # it. It does now, on the same terms as the group-failure banner above.
    if (cross_group_duplicates and not capture_error
            and not projections_capture_error):
        dup_banner = ["!! %d cross-group projection duplicate(s) found - a "
                      "player was claimed by more than one of the four "
                      "pages, even after matching on name, position, AND "
                      "team:" % len(cross_group_duplicates)]
        for name, pos, team, kept_group, dropped_group in cross_group_duplicates:
            dup_banner.append(
                "  - %s (%s, %s): kept the %s row, dropped the %s one"
                % (name, pos, team, kept_group, dropped_group))
        body = body + "\n\n" + "\n".join(dup_banner)

    # Task 3b review round 1, Important 3: NO SIGNAL ANYWHERE previously
    # existed for id coverage silently dropping to zero on a page that
    # normally carries ids - the exact rot Task 3b's brief asked this
    # feature to guard against. Surfaced the same way every other
    # degradation here is: a named banner in the pushed body, and it counts
    # toward the exit code below. A single missed row is NOT this - only a
    # page whose EVERY row came back id-less is (see `id_coverage_losses`'s
    # own comment above for why that threshold).
    if (id_coverage_losses and not capture_error
            and not projections_capture_error):
        id_banner = [
            "!! ID COVERAGE LOST on %d of %d position-group page(s): every "
            "row parsed with no CBS player id at all, though rows were "
            "present. A live capture normally pairs virtually every row "
            "with one (100%%, measured 2026-08-30) - this usually means "
            "CBS changed the page's markup or the id-extraction broke, and "
            "every row on the named page(s) has silently fallen back to "
            "the (name, team, pos) composite key for this run:"
            % (len(id_coverage_losses), len(ALERT_GROUPS))]
        for group, count in id_coverage_losses:
            id_banner.append("  - %s: 0 of %d row(s) carried an id"
                             % (group, count))
        body = body + "\n\n" + "\n".join(id_banner)

    # A RESIDUAL projection duplicate - two rows that still share the same
    # join key even after `identity.resolve_key`'s id-first, composite-
    # fallback key was applied. TWO DISTINCT CAUSES land here, and the
    # banner below must not claim it is always one of them (Task 3b review
    # round 1 minor: this banner used to assert unconditionally "because
    # at least one of them carried no CBS id," which is FALSE for the
    # shared-id case - the per-row WARNING above already names that case
    # correctly; only this pushed-body summary was wrong):
    #   (1) two DIFFERENT real players share a (name, team, position)
    #       composite key because at least one of them carried no CBS id
    #       (e.g. `normalize_name` stripping a generational suffix -
    #       "Braelon Allen" vs "Braelon Allen Jr.", same team and
    #       position) - a player id on BOTH rows would have told them
    #       apart automatically;
    #   (2) two rows both claim the SAME CBS id - a genuine data anomaly
    #       an id cannot resolve either, since an id assumed unique turned
    #       out not to be.
    # Either way the key is a HEURISTIC for rows without an id, or an
    # assumption that turned out false for rows that share one (see
    # cbs_roster's module docstring) - this is the loud safety net for
    # whatever it still could not tell apart, rather than silently keeping
    # the first row and dropping the second.
    if (residual_projection_duplicates and not capture_error
            and not projections_capture_error):
        residual_banner = [
            "!! %d residual projection duplicate(s) found - a row's join "
            "key collided with an earlier one's even after the id-first, "
            "composite-fallback key. This does NOT necessarily mean the "
            "same player was captured twice: it can also mean two "
            "DIFFERENT real players share a (name, team, position) "
            "composite key because at least one of them carried no CBS id "
            "(e.g. a generational suffix normalize_name strips) - a "
            "player id on BOTH rows would have told them apart "
            "automatically - OR that two rows both claim the SAME CBS id, "
            "a data anomaly an id cannot resolve either. Only the first "
            "row seen is kept; check these names by hand:"
            % len(residual_projection_duplicates)]
        for name, pos, team in residual_projection_duplicates:
            residual_banner.append("  - %s (%s, %s)" % (name, pos, team))
        body = body + "\n\n" + "\n".join(residual_banner)

    # A roster row whose id and name point at different projections (see
    # `id_name_disagreements`). The lineup above scored it by the id; this
    # names both candidates, so the wrong one can be checked on CBS, and it
    # counts toward the exit code like every other data problem here.
    if (id_name_disagreements and not capture_error
            and not projections_capture_error):
        dis_banner = [
            "!! ROSTER ID AND NAME DISAGREE on %d row(s): the row's CBS id "
            "finds one projection and its name another. Scored by the id; "
            "check the player on CBS:" % len(id_name_disagreements)]
        for r, by_id, by_name in id_name_disagreements:
            dis_banner.append(
                "  - %s (%s): id -> %s (%s, %s), name -> %s (%s, %s)"
                % (r.name, r.slot or "?", by_id.name, by_id.pos, by_id.team,
                   by_name.name, by_name.pos, by_name.team))
        body = body + "\n\n" + "\n".join(dis_banner)

    # Every banner added above, for the Feed's own version of the digest.
    problems_text = body[len(digest):]
    # At the TOP, unlike the banners above, and on every path (a capture
    # failure included): every number in the digest rests on these values.
    top = season_mod.banner(season_mismatches) if season_mismatches else []
    if top:
        body = "\n".join(top) + "\n\n" + body

    print(body)

    # TAP-TO-CLAIM. Each waiver target gets a link - a line in the JarvisOS
    # Feed and in Discord, never in the ntfy - that opens CBS with the add
    # ALREADY STAGED (`?default_add=<POS>:<id>`, `sffl claim`'s URL), so the
    # claim can be made from the phone instead of from a terminal. Only
    # targets CBS gave us an id for: without one the link cannot stage
    # anything and would dump Jeff on a generic page, which is worse than no
    # link. Built HERE, before any channel is tried, so no channel's
    # failure can cost another its links.
    actions = []
    for t in (waiver_targets or []):
        name, pos, pid = t[0], t[1], t[4]
        if pid:
            # The position too: one NFL team can be a TQB and a DST target.
            actions.append(("ADD %s %s" % (name, pos),
                            CLAIM_STAGE_URL % (pos, pid)))

    # The same digest with tables, for the Feed. Whatever goes wrong here, the
    # plain one still goes out.
    try:
        feed, feed_problem = feed_text(args.kind, blocks, actions=actions,
                                       top=top, problems=problems_text), None
    except Exception as exc:
        feed, feed_problem = None, type(exc).__name__
        print("\n[FEED TEXT FAILED] %s - the plain digest goes instead"
              % feed_problem)
    title = "SFFL %s" % ("%s game day" % game_day if game_day
                         else args.kind.title())

    # Composed and printed above FIRST, so a run whose alert could not be
    # delivered still leaves it readable in the log. `deliver` owns the order
    # of the channels (JarvisOS, then ntfy unless that worked) and catches
    # and prints every failure, so none of them ends this run in a traceback.
    # A starter with no projection, or one from a page whose designations could
    # not be read, was never checked for Out: `alert_severity` counts that.
    # Not for a locked one: nothing can be done about him.
    starters_unchecked = any(
        not (locked and any((name, pos) == key[:2] for key in locked.keys))
        for name, pos, _why in unevaluated_starters or []) or any(
        page != "roster" for page, _reason in designation_failures)
    # The RB-WR-TE page alone is enough to call the digest failed: it scores
    # five of the eight slots, and without it there is no waiver advice.
    unread = bool(capture_error or projections_capture_error) or any(
        group == "RB-WR-TE" for group, _reason in group_failures)
    delivery_problems = deliver(
        push_kind(args.kind, unread=unread, starters_out=starters_out,
                  starters_set=starters_set),
        title, body, actions=actions, dry_run=args.dry_run,
        severity=alert_severity(args.kind, starters_out,
                                unchecked=starters_unchecked),
        on_sent=lambda: _write_outcome(outcome, OUTCOME_SENT), feed=feed)
    if outcome and not os.path.exists(outcome):
        _write_outcome(outcome, OUTCOME_NOT_SENT)

    # ONE PLAIN LINE ON STDERR saying what was wrong (2026-12-23). The digest
    # says it at length, but on stdout; on Sunday 12-20 the job's .err file
    # held only "finished, exit 1". Printed AFTER the sends, so a log that
    # cannot be written never costs Jeff the alert. A new reason for the exit
    # code below belongs here too.
    login_fix = ("Fix: Jeff logs in again with "
                 "./.venv/bin/python ops/cbs_login.py")
    problems = [words for bad, words in (
        (season_mismatches, "a season value is from another season"),
        (signed_out, "CBS signed us out, so the digest had no roster, lineup "
                     "or start/sit advice. " + login_fix),
        (signed_out_midway, "CBS signed us out after the roster page, so "
                            "advice is missing. " + login_fix),
        (capture_error and not signed_out,
         "the CBS pages could not be used: "
         + " ".join((capture_error or "").split())[:200]),
        (projections_capture_error, "no projections page could be used"),
        (group_failures and not projections_capture_error,
         "projections page not read: "
         + ", ".join(group for group, _reason in group_failures)),
        (week_mismatch, "the projections are for another week"),
        (stale_projections, "the projections are out of date"),
        (injury_fetch_failed,
         "the injury file is missing, unreadable or old"),
        (designation_failures, "CBS's injury labels could not be read"),
        (cross_group_duplicates or residual_projection_duplicates,
         "duplicate projection rows"),
        (id_coverage_losses, "a projections page came back without CBS ids"),
        (id_name_disagreements, "a roster row's CBS id and name disagree"),
        (delivery_problems, "delivery: " + ", ".join(delivery_problems)),
        (feed_problem, "the Feed's tables could not be made (%s), so it got "
                       "the plain digest" % feed_problem),
    ) if bad]
    if problems:
        print("ERROR: %s alert: %s" % (args.kind, "; ".join(problems)),
              file=sys.stderr)

    # Fantasy's line on the JarvisOS Overview, last of all: the digest is out,
    # and this can neither raise nor change the exit code (see sffl.outside).
    outside.after_alert(
        args.dry_run, args.kind, week,
        args.week if args.kind == "tuesday" else args.week - 1,
        lg, getattr(args, "week1", None), roster_path,
        changes=lambda: len(_start_sit_diff(
            result, current_starters, sidelined, unevaluated_starters,
            locked.keys | locked.unsure)[0])
        if result and current_starters and not locked.problem else 0,
        signed_out=signed_out or signed_out_midway, unread=unread,
        # Without CBS's labels nobody was checked for Out at all.
        unchecked=bool(starters_unchecked or not cbs_designations
                       or week_mismatch or stale_projections
                       or locked and (locked.problem or locked.unsure)),
        starters_set=starters_set, out=starters_out or [], bye=starters_bye)

    # A capture failure, an all-projections failure, a DEGRADED run (the
    # injury fetch produced nothing, or produced something that is not
    # from this run, or one to three of the four position-group pages
    # failed - `group_failures` - or a cross-group projection duplicate was
    # found, or a page's id coverage silently dropped to zero across every
    # row - `id_coverage_losses`, Task 3b review round 1 - or a residual
    # (name, pos, team) collision survived even the full composite key -
    # see `residual_projection_duplicates` - or a roster row whose id and
    # name find different projections - `id_name_disagreements`), or the
    # projections failing a
    # week/freshness check - `week_mismatch`, `stale_projections`: a lineup
    # built on the wrong week's or days-old numbers is wrong in a way no
    # other signal in this run reveals - or a delivery failure on any
    # channel (`notify.deliver`), is each visible in a way launchd's log must
    # be able to see, so each makes the exit code non-zero - but they are
    # DIFFERENT failures (nothing produced, vs. an alert missing half its
    # content, vs. a correct alert that could not be pushed), and the
    # printed body above, not the exit code, is what tells them apart. A
    # missing --injuries argument is NOT counted here: that is a deliberate
    # invocation, not a failed step, and it is still stated in the body.
    # A season-bound value from another season (`season_mismatches`, see
    # sffl.season) counts too: the run asked CBS for the wrong week or scored
    # with another season's profile, however clean the rest looks.
    return 1 if (capture_error or projections_capture_error
                or injury_fetch_failed or delivery_problems or feed_problem
                or group_failures or designation_failures
                or cross_group_duplicates or id_coverage_losses
                or residual_projection_duplicates or id_name_disagreements
                or week_mismatch or stale_projections
                or season_mismatches) else 0


# The repo root, from this file's own place (src/sffl/cli.py), so paths the
# injury fetcher writes never depend on the caller's working directory.
_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
_LIVE_INJURY_FILE = re.compile(r"^injuries-(tuesday|friday|sunday)\.json$",
                               re.IGNORECASE)


def _injuries_out_problem(out, captures, allow_live_path):
    """Why `out` may not be written, or None. `out` and `captures` are real
    absolute paths. The fetcher writes third-party text, so it may only write
    inside the gitignored `data/captures/`, only a .json file, and never the
    live alert's own `injuries-<kind>.json` (by name, in any case, or by being
    the same file under another name) until the switch."""
    if not out.lower().endswith(".json"):
        return "%s is not a .json file" % out
    if os.path.commonpath([out, captures]) != captures:
        return ("%s is outside %s; the feed carries third-party text and is "
                "written only there" % (out, captures))
    if not allow_live_path:
        if _LIVE_INJURY_FILE.match(os.path.basename(out)):
            return ("%s is the live alert's injury file; write the direct feed "
                    "beside it (e.g. %s) until the switch, or pass "
                    "--allow-live-path"
                    % (out, os.path.join(captures, "injuries-<kind>.direct.json")))
        for kind in ("tuesday", "friday", "sunday"):
            live = os.path.join(captures, "injuries-%s.json" % kind)
            if (os.path.exists(out) and os.path.exists(live)
                    and os.path.samefile(out, live)):
                return ("%s is the same file as the live %s; pass "
                        "--allow-live-path only at the switch" % (out, live))
    return None


# `login-check`'s own copy of the team page, apart from the alert's, which
# `sffl collect` archives by its age.
LOGIN_CHECK_DIR = "login-check"


def _saved_kickoffs(captures, now):
    """(kickoffs, week, saved at) from the newest saved team page that shows
    `now`'s NFL week, or None when there is none."""
    import datetime

    from sffl import gameday

    pages = []
    for folder in (captures, os.path.join(captures, LOGIN_CHECK_DIR)):
        path = os.path.join(folder, "roster.txt")
        if os.path.exists(path):
            pages.append((datetime.datetime.fromtimestamp(
                os.path.getmtime(path)), path))
    for saved, path in sorted(pages, reverse=True):
        if not gameday.is_this_week(saved, now):
            continue
        with open(path) as fh:
            text = fh.read()
        week, games = gameday.page_week(text), gameday.kickoffs(text)
        if week and games:
            return games, week[1], saved
    return None


def _cmd_login_check(args):
    """`sffl login-check`: is CBS still signed in? (board 16e1b6e7)

    One GET of the team page with the saved browser profile. It never writes
    to CBS, never signs in, and prints no address, cookie or page text.

    0: signed in, and nothing is sent. 3: CBS answered with its sign-in page;
    Jeff gets one alert. 4: no usable answer (CBS or the network is down, or
    the page is not the team page); that is never reported as a sign-out, and
    nothing is sent, because there is nothing for him to do.
    """
    import datetime

    from sffl import gameday, offseason, outside, season
    from sffl.capture import SessionExpired, capture
    from sffl.notify import deliver

    try:
        written = capture({"roster": args.team_url},
                          os.path.join(args.captures, LOGIN_CHECK_DIR),
                          args.profile_dir)
        with open(written[args.team_url]) as fh:
            page = fh.read()
        week = gameday.page_week(page)
        if week is None:
            raise ValueError("the page CBS sent is not the team page")
    except SessionExpired:
        now = datetime.datetime.now()
        saved = _saved_kickoffs(args.captures, now)
        try:
            over = offseason.resting("sunday", season.today(),
                                     load_league(args.league)) is not None
        except Exception:               # `sffl rest` has said why
            over = False
        title, body = gameday.signed_out_alert(saved[0] if saved else [], now,
                                               over)
        print("%s\n\n%s" % (title, body))
        failed = deliver("cbs-signed-out", title, body, dry_run=args.dry_run)
        print("ERROR: login check: CBS has signed us out%s"
              % ("; delivery: " + ", ".join(failed) if failed else ""),
              file=sys.stderr)
        outside.after_login_check(args.dry_run, False,
                                  lambda: saved[0] if saved else [])
        return 3
    except Exception as exc:
        # Broad on purpose: a browser or network error of any class means "no
        # answer", never "signed out". Its first line only, less any query
        # string, which is where a sign-in address would carry a token.
        words = (str(exc).strip().splitlines() or [""])[0]
        print("ERROR: login check: no usable answer from CBS (%s: %s)"
              % (type(exc).__name__, re.sub(r"\?\S*", "", words)[:200]),
              file=sys.stderr)
        return 4
    print("CBS is signed in (the team page shows week %d)." % week[1])
    outside.after_login_check(args.dry_run, True,
                              lambda: gameday.kickoffs(page))
    return 0


def _cmd_kickoffs(args):
    """`sffl kickoffs`: this week's kickoffs for the rostered players, and the
    extra digest today needs, if any (the rule is in sffl.gameday). Offline."""
    import datetime

    from sffl import gameday

    now = args.now or datetime.datetime.now()
    saved = _saved_kickoffs(args.captures, now)
    if saved is None:
        print("ERROR: kickoffs: no team page of this week is saved in %s"
              % args.captures, file=sys.stderr)
        return 4
    games, week, at = saved
    print("Week %d kickoffs for your players (team page saved %s):"
          % (week, at.strftime("%a %m-%d %H:%M")))
    for game in sorted(set(games), key=games.index):
        n = games.count(game)
        print("  %s %s  %d player%s"
              % (gameday.DAY_NAMES[game.weekday][:3],
                 game.time.strftime("%H:%M"), n, "" if n == 1 else "s"))
    extras = gameday.extra_digests(games, now.weekday())
    if not extras:
        print("No extra digest today.")
    for slot, kickoff in extras:
        print("Extra digest today at %s, for the %s kickoff."
              % (slot.strftime("%H:%M"), kickoff.strftime("%H:%M")))
    return 10 if args.due and gameday.is_due(games, now) else 0


def _cmd_injuries_fetch(args):
    """`sffl injuries-fetch`: run the direct injury feed once (see
    sffl.direct_injuries).

    `--out` must be a .json file inside `data/captures/` (resolved against the
    repo root), and never the live alert's own injury file unless told the
    switch has happened, so a test run can never change what the alert reads.
    Scheduled kinds cache in `data/cache/`; a manual run caches in
    `data/cache/manual/` and leaves ESPN out unless asked (`--espn`). The ESPN
    markers (switched off, last call) always live in `data/cache/`, so every
    kind of run respects them.
    """
    from sffl import direct_injuries

    captures = os.path.realpath(os.path.join(_REPO_ROOT, "data", "captures"))
    out = args.out if os.path.isabs(args.out) else os.path.join(_REPO_ROOT,
                                                                 args.out)
    out = os.path.realpath(out)
    problem = _injuries_out_problem(out, captures, args.allow_live_path)
    if problem:
        print("error: %s" % problem, file=sys.stderr)
        return 2
    shared_cache = os.path.join(_REPO_ROOT, "data", "cache")
    if args.cache_dir:
        cache_dir = (args.cache_dir if os.path.isabs(args.cache_dir)
                     else os.path.join(_REPO_ROOT, args.cache_dir))
    elif args.kind == "manual":
        cache_dir = os.path.join(shared_cache, "manual")
    else:
        cache_dir = shared_cache
    use_espn = not args.no_espn and (args.kind != "manual" or args.espn)
    return direct_injuries.fetch(
        out, cache_dir, season=args.season or None, kind=args.kind,
        use_espn=use_espn, use_sleeper=not args.no_sleeper,
        espn_dir=shared_cache, force_espn=args.force_espn)


def _split_pool_by_owner(rows, classifier, roster_names, normalize_name):
    """({owner_token: [rows]}, my_token, hits) from one pool of projections.

    Ownership is read off the page's OWN owner column, never by joining a
    name list against it - a name-only join matches "Chargers" to BOTH the
    TQB and the DST row, which reported a 13-man roster as 16 entries the
    first time this was written.

    Which token is Jeff's is decided by overlap with `roster_names` and the
    hit count is returned so the caller can PRINT it: CBS truncates the
    column ("Sgt Hu..."), so the token is neither the team name nor stable
    enough to hard-code, and a wrong guess must be visible rather than
    silent.

    Shared by `sffl trade` and the Friday alert's trade block so the two
    cannot drift apart on who owns whom.
    """
    owned_by = {}
    for p in rows:
        if classifier(p.avail or "") != "owned":
            continue
        owned_by.setdefault((p.avail or "").strip(), []).append(p)
    my_token, hits = None, 0
    for token, players in owned_by.items():
        n = sum(1 for p in players if normalize_name(p.name) in roster_names)
        if n > hits:
            my_token, hits = token, n
    return owned_by, my_token, hits


def _cmd_trade(args):
    """Rest-of-season trade valuation. READ-ONLY - never contacts a manager.

    Deliberately has no path to CBS's trade form. A proposal is a message to
    a real person in Jeff's league; this command drafts one and stops. See
    `trade.draft_proposal`.
    """
    from sffl.calibrate import load_curves
    from sffl.cbs_weekly import DEFAULT_PROFILE, _load_owner_codes
    from sffl.cbs_weekly import parse as parse_weekly
    from sffl.identity import normalize_name
    from sffl.league import load_league
    from sffl.lineup import Candidate
    from sffl.pool import score_season, score_season_calibrated
    from sffl.trade import (acquisition_value, draft_proposal, evaluate_trade,
                            games_remaining, lineup_value, rank_targets,
                            release_cost)

    lg = load_league(args.league)
    _season_mismatches(lg, args)
    curves = load_curves(args.curves) if args.curves else None
    owner_codes = _load_owner_codes(DEFAULT_PROFILE)

    # The -ROS groups, not the weekly ones. CBS's restofseason pages carry an
    # extra FPTS/G column and `parse` slices the stat block off the RIGHT, so
    # a weekly map reads every field one place out - see sources/
    # cbs-weekly.yaml's REST OF SEASON block.
    group_files = [(args.group, args.projections)]
    for group, path in (("TQB-ROS", args.projections_tqb),
                        ("K-ROS", args.projections_k),
                        ("DST-ROS", args.projections_dst)):
        if path:
            group_files.append((group, path))

    rows = []
    for group, path in group_files:
        rows.extend(parse_weekly(path, group=group, week=args.week,
                                 season=lg.season))

    # ROS points, not weekly. `score_season_calibrated` divides by games,
    # bands the per-game line through the curves, and multiplies back up -
    # exactly what a rest-of-season TOTAL needs, and the reason `games` has
    # to be right per player rather than a league-wide constant.
    def ros(p):
        p.games = float(games_remaining(args.week, p.bye)) or 1.0
        # `score_season_calibrated` REQUIRES curves and raises on None. With
        # no --curves the honest fallback is `score_season`, which bands the
        # per-game mean directly - a documented approximation (see its own
        # docstring) rather than a crash, and the same one the auction path
        # used before curves existed.
        if curves is None:
            return score_season(lg, p)
        return score_season_calibrated(lg, p, curves)

    # WHOSE PLAYERS ARE WHOSE, taken off the page's own owner column rather
    # than by joining a name list against it. Two reasons, and the first is a
    # correctness bug this codebase has hit repeatedly: a name-only join
    # matches "Chargers" to BOTH the TQB row and the DST row, so a 13-man
    # roster came back as 16 entries with the same team counted twice. Every
    # projection row already carries its own (name, pos, team) and its
    # owner, so reading ownership off the row cannot collide at all.
    classifier = _avail_classifier(args.projections, owner_codes)
    roster_names = set(normalize_name(l.strip())
                       for l in open(args.roster) if l.strip())

    owned_by, my_token, my_hits = _split_pool_by_owner(
        rows, classifier, roster_names, normalize_name)
    if my_token is None:
        print("could not identify which owner column is yours - no owned row "
              "matched any name in %s" % args.roster)
        return 1

    mine = [Candidate(name=p.name, pos=p.pos, points=ros(p), team=p.team,
                      positions=p.positions)
            for p in owned_by[my_token]]
    market = [(Candidate(name=p.name, pos=p.pos, points=ros(p), team=p.team,
                         positions=p.positions),
               token)
              for token, players in sorted(owned_by.items()) if token != my_token
              for p in players]

    if not mine:
        print("no rostered player resolved to a projection - nothing to value")
        return 1
    print("  you are %r on this page (%d of your %d roster names matched)"
          % (my_token, my_hits, len(roster_names)))

    print("REST-OF-SEASON, from week %d (%d weeks left)"
          % (args.week, games_remaining(args.week, 0)))
    print("  your starting lineup, ROS: %.1f pts" % lineup_value(lg, mine))
    print("\n  WHAT EACH ROSTERED PLAYER IS WORTH TO YOUR LINEUP")
    print("  %-24s %-5s %9s %9s" % ("PLAYER", "POS", "ROS PTS", "IF TRADED"))
    for cand in sorted(mine, key=lambda x: -release_cost(lg, mine, x)):
        print("  %-24s %-5s %9.1f %9.1f"
              % (cand.name[:24], cand.pos, cand.points,
                 -release_cost(lg, mine, cand)))

    if args.get or args.give:
        by_name = dict((normalize_name(c.name), c) for c in mine)
        market_by_name = dict((normalize_name(c.name), (c, o))
                              for c, o in market)
        give, get, unknown = [], [], []
        for n in (args.give or "").split(",") if args.give else []:
            k = normalize_name(n.strip())
            (give.append(by_name[k]) if k in by_name else unknown.append(n.strip()))
        for n in (args.get or "").split(",") if args.get else []:
            k = normalize_name(n.strip())
            (get.append(market_by_name[k][0]) if k in market_by_name
             else unknown.append(n.strip()))
        if unknown:
            print("\n  NOT FOUND (refusing to price a trade around a player "
                  "this pool does not contain): %s" % ", ".join(unknown))
            return 1
        my_net = evaluate_trade(lg, mine, give, get)
        # The counterparty's side, computed the same way from THEIR roster -
        # a proposal quoting only the proposer's gain is one the recipient
        # checks in thirty seconds and resents for the rest of the season.
        owner = market_by_name[normalize_name(args.get.split(",")[0].strip())][1] \
            if args.get else "another team"
        theirs = [c for c, o in market if o == owner]
        their_net = (evaluate_trade(lg, theirs, get, give)
                     if all(any((t.name, t.pos, t.team) == (g.name, g.pos, g.team)
                                for t in theirs) for g in get) else float("nan"))
        print("\n  TRADE EVALUATION")
        print("    you give: %s" % (", ".join(c.name for c in give) or "nobody"))
        print("    you get:  %s" % (", ".join(c.name for c in get) or "nobody"))
        print("    your ROS lineup change:  %+.2f" % my_net)
        print("    their ROS lineup change: %+.2f" % their_net)
        print("\n  DRAFT PROPOSAL (review and send yourself - this tool "
              "never contacts another manager)\n")
        for line in draft_proposal("your team", owner, give, get,
                                   my_net, their_net).split("\n"):
            print("    %s" % line)
        return 0

    print("\n  TOP ACQUISITION TARGETS (held by other teams)")
    print("  %-24s %-5s %9s %9s  %s"
          % ("PLAYER", "POS", "ROS PTS", "+YOUR LU", "OWNER"))
    for cand, owner, gain in rank_targets(lg, mine, market, top=args.top):
        print("  %-24s %-5s %9.1f %9.2f  %s"
              % (cand.name[:24], cand.pos, cand.points, gain, owner))
    print("\n  +YOUR LU is what he would add to YOUR optimal lineup, not his")
    print("  projection. A fourth receiver's points are mostly unreachable in")
    print("  a lineup that starts one WR and three FLEX.")
    return 0


def _live_locks(text, week, lg):
    """(`gameday.Locks`, {CBS player id: team}) from the team page's text as it
    is now. A page that shows another week, or that can't be read, is always a
    problem here, before the week starts too."""
    import os
    import tempfile

    from sffl import cbs_roster, gameday

    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, "roster.txt")
        with open(path, "w") as fh:
            fh.write(text)
        locks = _game_locks(path, week, lg.season, lg.week1)
        if locks.now is None:           # no usable clock: `problem` says so
            return locks, {}
        shown = gameday.page_week(text)
        if not gameday.shows(shown, lg.season, week, locks.now):
            return locks._replace(
                problem="the team page shows week %d of %d, not week %d"
                % (shown[1], shown[0], week) if shown else
                "the team page doesn't say which week it shows"), {}
        try:
            starters, reserves = cbs_roster.parse_lineup_rows(path)
        except Exception as exc:
            return locks._replace(problem="reading the team page failed: %s"
                                  % type(exc).__name__), {}
    return locks, dict((r.player_id, r.team) for r in starters + reserves
                       if r.player_id)


_STATUS_WORDS = {"O": "Out", "IR": "Injured Reserve", "SUSP": "Suspended",
                 "PUP": "Physically Unable to Perform", "D": "Doubtful",
                 "Q": "Questionable"}


def _lineup_statuses(current, proj_by_id, page_rows, week, now, kickoff_of):
    """Who will not play, for `sffl lineup`: (`gone`, `maybe`, `unread`).

    `gone` is {player id: why he surely won't play}, `maybe` the same for a
    doubtful or questionable player, which is Jeff's call, and `unread` holds a
    sentence for each label that settles nothing. The team page open now goes
    first; the saved projections page, which can be days older, fills in where
    it is silent. When only that one has him out he stays out: his projection
    comes from the same page. Sets `status` on the projections too, for the
    LOCKED line. `now` and `kickoff_of` ({player id: kickoff}) are for
    `cbs_icons.settle_inactive`.
    """
    from sffl import cbs_icons
    from sffl.cbs_weekly import is_out

    labels, unclear = cbs_icons.live_labels(page_rows)
    gone, maybe, unread = {}, {}, []
    if not unclear and not any(labels.values()):
        # Every archived team page had icons on two players or more.
        unread.append("the team page shows no icon beside anybody, so CBS may "
                      "have changed it. Check on CBS who plays.")
    for slot in current:
        pid = slot.player_id
        proj = proj_by_id.get(pid)
        saved = proj.status if proj else ""
        seen = pid in labels
        icons = cbs_icons.settle_inactive(labels.get(pid, []), week, now,
                                          kickoff_of.get(pid))
        icon = cbs_icons.designation(icons, week)
        for label in cbs_icons.unread_labels(icons, week):
            unread.append("CBS's label for %s is one this can't read: \"%s\". "
                          "Check on CBS if he plays." % (slot.name, label))
        if icon and icon.tag:
            tag, detail = icon.tag, cbs_icons.detail_text(icon)
            why = icon.status + (" (%s)" % detail if detail else "")
            if proj:
                proj.status = tag
        else:
            tag = saved
            why = "%s on the saved projections page" % _STATUS_WORDS.get(
                saved, saved)
            if not seen:
                unread.append("CBS's label for %s couldn't be read on the team "
                              "page. Check on CBS if he plays." % slot.name)
            elif is_out(saved) and not icon:
                why += ("; the team page shows no label now. If he was "
                        "cleared, save the projection pages again")
        if is_out(tag):
            gone[pid] = why
        elif proj and proj.on_bye():
            gone[pid] = "on a bye"
        elif tag in ("D", "Q"):
            maybe[pid] = why
    return gone, maybe, unread


def _cmd_lineup(args):
    """Set the CBS starting lineup to this week's optimum.

    DRY RUN BY DEFAULT. `--confirm` is the only thing that makes this touch
    the live team, and it is refused when stdin is not a TTY so a scheduled
    job can never submit: CBS applies each move as it happens with no save
    step and no undo, and an unattended run that half-completes leaves a real
    mixed lineup ninety minutes before kickoff.

    A player who won't play is never a start, whatever CBS projects for him,
    and the plan says why (`_lineup_statuses`). Doubtful and questionable
    players are ranked as if they play and shown as Jeff's call.
    """
    import sys as _sys

    from sffl import cbs_icons
    from sffl.calibrate import load_curves
    from sffl.alert import _locked_lines
    from sffl.cbs_lineup import (LineupWriteError, apply_swaps, open_edit_mode,
                                 read_team_page)
    from sffl.cbs_roster import RosterRow
    from sffl.cbs_weekly import (is_out, parse as parse_weekly,
                                 settle_team_qb_byes)
    from sffl.identity import normalize_team
    from sffl.league import load_league
    from sffl.lineup import Candidate, best_lineup
    from sffl.lineup_write import describe_plan, plan_swaps
    from sffl.pool import score_week

    lg = load_league(args.league)
    curves = load_curves(args.curves) if args.curves else None

    group_files = [(args.group, args.projections)]
    for group, path in (("TQB", args.projections_tqb), ("K", args.projections_k),
                        ("DST", args.projections_dst)):
        if path:
            group_files.append((group, path))
    pages = [(group, path, parse_weekly(path, group=group, week=args.week,
                                        season=lg.season))
             for group, path in group_files]
    rows = [p for _group, _path, page in pages for p in page]
    settle_team_qb_byes(rows)
    # Joined on CBS's own player id, never on name. The lineup page and the
    # projections pages come from the same site and carry the same ids, and
    # name matching is what put "Chargers" in two places at once elsewhere in
    # this codebase.
    points_by_id = dict((p.player_id, p) for p in rows if p.player_id)

    from playwright.sync_api import sync_playwright
    from sffl.capture import launch_profile
    with sync_playwright() as pw:
        ctx = launch_profile(pw, args.profile_dir, headless=not args.show,
                             timeout_ms=45000)
        try:
            page = ctx.new_page()
            # Read first, checked after: a sign-out is `open_edit_mode`'s to
            # report.
            text, page_rows = read_team_page(page)
            current = open_edit_mode(page)

            # GAMES THAT HAVE STARTED (board 9ae5fd76), by the digest's rules.
            # The page must show --week even before that week starts: the swaps
            # go into the week CBS shows.
            locks, teams = _live_locks(text, args.week, lg)
            if locks.problem:
                print("REFUSING: %s, so this can't tell which games have "
                      "started. Nothing was changed." % locks.problem)
                return 1
            if set(teams) != set(s.player_id for s in current):
                # Nobody has seen this page's edit mode during a game, and a
                # locked player left off it would look like an open slot.
                print("REFUSING: CBS's lineup form shows other players than "
                      "the team page. Set the lineup on CBS. Nothing was "
                      "changed.")
                return 1
            unlabelled, gaps = [], []
            for group, path, saved_rows in pages:
                marked = cbs_icons.mark_page(saved_rows, path, args.week,
                                             locks.times)
                if marked.problem:
                    unlabelled.append("%s (%s)" % (group, marked.problem))
                if marked.partial:
                    gaps.append("%s (%s)" % (group, marked.partial))
            gone, maybe, unread = _lineup_statuses(
                current, points_by_id, page_rows, args.week, locks.now,
                dict((pid, locks.times.get(normalize_team(team)))
                     for pid, team in teams.items()))
            row_of = dict((s, RosterRow(s.name, s.pos, teams[s.player_id],
                                        s.player_id)) for s in current)
            lock_of, locked = _roster_locks(
                locks, list(row_of.values()),
                [row_of[s] for s in current if s.starting],
                dict((row_of[s], points_by_id[s.player_id]) for s in current
                     if s.player_id in points_by_id))

            # WHO WON'T PLAY is never brought in, whatever his projection. One
            # who is starting now ranks below everybody, so he stays only where
            # nobody can take his place: CBS moves players in pairs. A locked
            # player's status changes nothing.
            stays = -1e6
            cands, unpriced, absent = [], [], []
            for slot in current:
                proj = points_by_id.get(slot.player_id)
                lock = lock_of.get(row_of[slot], "")
                absent_now = slot.player_id in gone and not lock
                if absent_now:
                    absent.append(slot)
                    if not slot.starting:
                        continue
                elif proj is None and not lock:
                    unpriced.append(slot)
                    continue
                cands.append((slot, Candidate(
                    name=slot.name, pos=slot.pos,
                    points=(stays if absent_now else 0.0
                            if proj is None or is_out(proj.status)
                            else score_week(lg, proj, curves)),
                    team=row_of[slot].team, lock=lock)))
            if unpriced:
                # Refuse rather than optimise around a hole: a player with no
                # projection scores 0 and would be benched by arithmetic
                # rather than by judgement.
                print("REFUSING: %d rostered player(s) have no projection in "
                      "the pages given, and a missing projection scores zero "
                      "- which would bench a healthy player as if he were "
                      "worthless:" % len(unpriced))
                for slot in unpriced:
                    print("    %-22s (%s, id %s)" % (slot.name, slot.pos,
                                                     slot.player_id))
                return 1

            id_by_cand = dict((id(c), slot.player_id) for slot, c in cands)
            best = best_lineup(lg, [c for _s, c in cands])
            target_ids = set(id_by_cand[id(p)] for _slot, p in best.slots if p)
            try:
                swaps = plan_swaps(current, target_ids)
            except ValueError as exc:
                print("REFUSING: %s. Nothing was changed." % exc)
                return 1
            playing = [p for _s, p in best.slots if p and p.points != stays]
            stuck = [s for s in absent if s.player_id in target_ids]

            print("\n".join(_locked_lines(locked)), end="")
            for line in unread:
                print("CAN'T TELL: %s" % line)
            if unlabelled:
                print("Injuries were checked on CBS's team page only for: %s"
                      % ", ".join(unlabelled))
            if gaps:
                print("Some labels can't be told apart on the saved pages: %s"
                      % ", ".join(gaps))
            if absent:
                print("WON'T PLAY, so never a start:")
                for slot in absent:
                    print("  %s (%s): %s" % (slot.name, slot.pos,
                                             gone[slot.player_id]))
            print("CURRENT starters: %s"
                  % ", ".join(s.name for s in current if s.starting))
            print("OPTIMAL (%.2f pts): %s"
                  % (sum(p.points for p in playing),
                     ", ".join(p.name for p in playing)))
            print("\nPLAN")
            print(describe_plan(swaps))
            for slot in stuck:
                print("  %s (%s) STAYS IN and won't play: nobody on your bench "
                      "can take his place. Pick somebody up."
                      % (slot.name, slot.pos))
            unsure = [s for s in current if s.player_id in maybe
                      and not lock_of.get(row_of[s])]
            if unsure:
                print("\n  YOUR CALL, he may not play:")
                for slot in unsure:
                    print("  %s (%s): %s. This plan %s him."
                          % (slot.name, slot.pos, maybe[slot.player_id],
                             "starts" if slot.player_id in target_ids
                             else "benches"))

            if not swaps:
                return 0
            if not args.confirm:
                print("\n  DRY RUN - nothing was changed. Re-run with "
                      "--confirm to apply.")
                return 0
            if not _sys.stdin.isatty():
                print("\n  REFUSING to apply: --confirm was given but this is "
                      "not an interactive terminal. CBS applies each move as "
                      "it happens with no undo, so an unattended run that "
                      "half-completes leaves a real mixed lineup. Run it by "
                      "hand.")
                return 1

            print("\n  APPLYING - each swap is verified before the next.")
            def step(i, swap):
                print("    step %d: bench %s, start %s"
                      % (i, swap.bench_name, swap.promote_name))
            applied = apply_swaps(page, swaps, target_ids, on_step=step)
            print("  DONE - %d of %d swaps applied and verified."
                  % (applied, len(swaps)))
            return 0
        except LineupWriteError as exc:
            print("LINEUP WRITE FAILED: %s" % exc)
            return 1
        finally:
            ctx.close()


def _cmd_claim(args):
    """File one waiver claim: add a free agent, drop a rostered player.

    DRY RUN BY DEFAULT, and even with --confirm the claim JOINS THE WAIVER
    QUEUE rather than executing immediately, unless --now is also given. A
    queued offer sits in PENDING ADD/DROPS for days and can be cancelled on
    CBS; an immediate execution drops a real player the moment it is sent,
    and a drop is the one action in this project that can actually cost
    something.
    """
    import sys as _sys

    from sffl.cbs_claim import (ClaimError, droppable_ids, pending_claims,
                                select_drop, stage_add, submit_claim)

    if not args.add or not args.drop:
        print("both --add and --drop are required: a claim on a full roster "
              "is an add AND a drop, and CBS will not take one without the "
              "other")
        return 1

    from playwright.sync_api import sync_playwright
    from sffl.capture import launch_profile
    with sync_playwright() as pw:
        ctx = launch_profile(pw, args.profile_dir, headless=not args.show,
                             timeout_ms=45000)
        try:
            page = ctx.new_page()
            stage_add(page, args.pos, args.add)
            offered = droppable_ids(page)
            if args.drop not in offered:
                print("REFUSING: CBS does not list player id %s as droppable "
                      "on this claim. Nothing was submitted." % args.drop)
                print("  it offered: %s" % (", ".join(offered) or "none"))
                return 1
            select_drop(page, args.drop)

            print("CLAIM")
            print("  ADD   %s (%s, id %s)" % (args.add_name or "?", args.pos,
                                              args.add))
            print("  DROP  %s (id %s)" % (args.drop_name or "?", args.drop))
            print("  mode  %s" % ("EXECUTE IMMEDIATELY" if args.now
                                  else "pending waiver offer (cancellable)"))
            for line in page.inner_text("body").split("\n"):
                t = line.strip()
                if ("waiver offers remaining" in t
                        or "will be processed on" in t):
                    print("  CBS says: %s" % t[:96])

            if not args.confirm:
                print("\n  DRY RUN - staged in the browser only, nothing was "
                      "sent. Re-run with --confirm to file it.")
                return 0
            if not _sys.stdin.isatty():
                print("\n  REFUSING to file: --confirm was given but this is "
                      "not an interactive terminal. A claim drops a real "
                      "player; it is not something a scheduled job should do "
                      "unattended.")
                return 1

            submit_claim(page, queue_as_waiver=not args.now,
                         move_to_top=args.move_to_top)
            # Verify against CBS's own pending list rather than reporting
            # success for having clicked a button.
            after = pending_claims(page)
            filed = args.add in after or (args.add_name or "\0") in after
            print("\n  SUBMITTED. CBS's transactions page %s this claim."
                  % ("now lists" if filed else "does NOT yet list"))
            if not filed:
                print("  Check CBS directly before assuming it was filed.")
                return 1
            return 0
        except ClaimError as exc:
            print("CLAIM FAILED: %s" % exc)
            return 1
        finally:
            ctx.close()


def main(argv=None):
    ap = argparse.ArgumentParser(prog="sffl")
    sub = ap.add_subparsers(dest="cmd")

    ing = sub.add_parser("ingest", help="read a vendor extract into a scored pool")
    ing.add_argument("--source", required=True)
    ing.add_argument("--file", required=True)
    ing.add_argument("--year", type=int, required=True)
    ing.add_argument("--set", default=None, help="analyst set, for multi-set sources")
    ing.add_argument("--league", default=DEFAULT_LEAGUE)
    ing.add_argument("--out", default=None)
    ing.set_defaults(func=cmd_ingest)

    val = sub.add_parser("value", help="assign auction dollar values")
    val.add_argument("--source", required=True)
    val.add_argument("--file", required=True)
    val.add_argument("--year", type=int, required=True)
    val.add_argument("--set", default=None)
    val.add_argument("--league", default=DEFAULT_LEAGUE)
    val.add_argument("--curves", default=None,
                      help="calibration curves YAML from `sffl.calibrate`")
    val.add_argument("--policy", default="starter",
                      choices=["starter", "draftable", "fit"])
    val.add_argument("--prices", default=None,
                      help="observed auction prices CSV; required with --policy fit")
    val.add_argument("--market", default=None,
                      help="apply a persisted market model (see fit-market); "
                           "mutually exclusive with --prices")
    val.add_argument("--tqb-starters", default=DEFAULT_TQB_STARTERS,
                      help="year-bound map of starting QB name -> franchise code, "
                           "used to join --prices' Team QB rows to the pool "
                           "(default: the 2025 map; a new season needs its own file)")
    val.add_argument("--out", default=None)
    val.set_defaults(func=cmd_value)

    ren = sub.add_parser("render", help="value the pool and write the PDF/Excel cheatsheets")
    ren.add_argument("--source", required=True)
    ren.add_argument("--file", required=True)
    ren.add_argument("--year", type=int, required=True)
    ren.add_argument("--set", default=None)
    ren.add_argument("--league", default=DEFAULT_LEAGUE)
    ren.add_argument("--curves", default=None,
                      help="calibration curves YAML from `sffl.calibrate`")
    ren.add_argument("--policy", default="starter",
                      choices=["starter", "draftable", "fit"])
    ren.add_argument("--prices", default=None,
                      help="observed auction prices CSV; required with --policy fit")
    ren.add_argument("--market", default=None,
                      help="apply a persisted market model (see fit-market); "
                           "mutually exclusive with --prices")
    ren.add_argument("--tqb-starters", default=DEFAULT_TQB_STARTERS,
                      help="year-bound map of starting QB name -> franchise code, "
                           "used to join --prices' Team QB rows to the pool "
                           "(default: the 2025 map; a new season needs its own file)")
    ren.add_argument("--byes", default=DEFAULT_BYES,
                      help="team code -> bye week YAML (default: %s)" % DEFAULT_BYES)
    ren.add_argument("--bids", default=DEFAULT_BIDS,
                      help="silent-auction bid history CSV driving the "
                           "management page's tradeoff table (default: %s)"
                           % DEFAULT_BIDS)
    ren.add_argument("--pdf", default=None, help="path to write the iPad board PDF")
    ren.add_argument("--xlsx", default=None, help="path to write the printed workbook")
    ren.set_defaults(func=cmd_render)

    pln = sub.add_parser("plan", help="print the silent-auction tradeoff table")
    pln.add_argument("--source", required=True)
    pln.add_argument("--file", required=True)
    pln.add_argument("--year", type=int, required=True)
    pln.add_argument("--set", default=None)
    pln.add_argument("--league", default=DEFAULT_LEAGUE)
    pln.add_argument("--curves", default=None,
                      help="calibration curves YAML from `sffl.calibrate`")
    pln.add_argument("--policy", default="starter",
                      choices=["starter", "draftable", "fit"])
    pln.add_argument("--prices", default=None,
                      help="observed auction prices CSV; required with --policy fit")
    # `plan` is a PRE-AUCTION command, and pre-auction is exactly when a
    # persisted model is the only option there is: --prices for the season
    # being planned does not exist until the auction it was meant to inform
    # has happened. _value_pool already handles it identically for all three
    # commands; only the flag was missing.
    pln.add_argument("--market", default=None,
                      help="apply a persisted market model (see fit-market); "
                           "mutually exclusive with --prices")
    pln.add_argument("--tqb-starters", default=DEFAULT_TQB_STARTERS,
                      help="year-bound map of starting QB name -> franchise code, "
                           "used to join --prices' Team QB rows to the pool "
                           "(default: the 2025 map; a new season needs its own file)")
    pln.add_argument("--byes", default=DEFAULT_BYES,
                      help="team code -> bye week YAML (default: %s)" % DEFAULT_BYES)
    pln.add_argument("--bids", default=DEFAULT_BIDS,
                      help="silent-auction bid history CSV (default: %s)" % DEFAULT_BIDS)
    pln.set_defaults(func=cmd_plan)

    fm = sub.add_parser("fit-market",
                        help="fit this room's price curve from year-matched "
                             "prices and persist it for future seasons")
    fm.add_argument("--source", required=True)
    fm.add_argument("--file", required=True)
    fm.add_argument("--year", type=int, required=True)
    fm.add_argument("--set", default=None)
    fm.add_argument("--league", default=DEFAULT_LEAGUE)
    fm.add_argument("--curves", default=None)
    fm.add_argument("--prices", required=True,
                    help="observed auction prices FROM THE SAME SEASON as --year")
    fm.add_argument("--tqb-starters", default=DEFAULT_TQB_STARTERS,
                    help="Team QB starter map for --year")
    fm.add_argument("--out", required=True,
                    help="where to write the model, e.g. market/2026.yaml")
    fm.add_argument("--force", action="store_true",
                    help="overwrite an existing model")
    fm.set_defaults(func=cmd_fit_market)

    sa = sub.add_parser("score-auction",
                        help="score an auction's real prices against a market "
                             "model fitted before it (runbook step 12.1)")
    sa.add_argument("--source", required=True)
    sa.add_argument("--file", required=True)
    sa.add_argument("--year", type=int, required=True,
                    help="the auction's season: the prices' and projections'")
    sa.add_argument("--set", default=None)
    sa.add_argument("--league", default=DEFAULT_LEAGUE)
    sa.add_argument("--curves", default=None,
                    help="calibration curves YAML, as the board was priced")
    sa.add_argument("--market", required=True,
                    help="the model under test: LAST season's, e.g. "
                         "market/2026.yaml for the 2027 auction")
    sa.add_argument("--prices", required=True,
                    help="the auction's real prices, season --year")
    sa.add_argument("--tqb-starters", default=DEFAULT_TQB_STARTERS,
                    help="Team QB starter map for --year")
    sa.set_defaults(func=cmd_score_auction)

    wk = sub.add_parser("week", help="weekly waiver and start/sit decisions")
    wk.add_argument("--projections", required=True,
                    help="saved CBS weekly projections page text")
    wk.add_argument("--group", default="RB-WR-TE",
                    help="the group --projections was saved from (default: "
                         "RB-WR-TE, this command's original single-page "
                         "interface). Unrelated to --projections-tqb/-k/"
                         "-dst below, which are each always parsed under "
                         "their own fixed group name")
    wk.add_argument("--projections-tqb", default=None,
                    help="OPTIONAL: a saved CBS weekly TQB page, merged "
                         "with --projections into one pool. Omit it (and "
                         "-k/-dst) and this command behaves exactly as "
                         "before this flag existed - RB-WR-TE (or "
                         "whatever --group names) only")
    wk.add_argument("--projections-k", default=None,
                    help="OPTIONAL: a saved CBS weekly K page - see "
                         "--projections-tqb")
    wk.add_argument("--projections-dst", default=None,
                    help="OPTIONAL: a saved CBS weekly DST page - see "
                         "--projections-tqb. KNOWN LIMITATION: CBS's TQB "
                         "and DST pages both list every NFL team's "
                         "nickname as a row's own name (e.g. 'Chargers' "
                         "is a real row on both), and this command's "
                         "plain one-name-per-line --roster file has no "
                         "position column to disambiguate which one an "
                         "owned team name refers to when BOTH -tqb and "
                         "-dst are given. This is reported (a WARNING "
                         "names both positions), never silent, but is not "
                         "fully resolved - sffl alert does not have this "
                         "limitation, since it reads position off the "
                         "captured roster page instead")
    wk.add_argument("--week", type=int, required=True)
    wk.add_argument("--roster", required=True,
                    help="one owned player name per line")
    wk.add_argument("--league", default=DEFAULT_LEAGUE)
    wk.add_argument("--curves", default=None,
                    help="calibration curves YAML; without it the naive band "
                         "is used and the main edge over CBS is lost")
    wk.add_argument("--waivers", action="store_true")
    wk.add_argument("--start-sit", action="store_true")
    wk.add_argument("--current", default=None,
                    help="the lineup currently set on CBS, one name per line; "
                         "without it the optimum is printed with no diff")
    wk.add_argument("--team-page", default="data/captures/roster.txt",
                    help="the saved CBS team page, for the kickoffs of games "
                         "that may have started and, without --current, for "
                         "who is starting (default: the page the last alert "
                         "saved). Not needed before the week's Wednesday")
    wk.add_argument("--top", type=int, default=10)
    wk.set_defaults(func=_cmd_week)

    tr = sub.add_parser("trade", help="rest-of-season trade valuation "
                                      "(read-only; never contacts a manager)")
    tr.add_argument("--projections", required=True,
                    help="saved CBS REST-OF-SEASON projections page "
                         "(restofseason:p), not a weekly one")
    tr.add_argument("--group", default="RB-WR-TE-ROS",
                    help="profile group for --projections. Defaults to the "
                         "REST-OF-SEASON variant; the weekly map would "
                         "misread these pages by one column")
    tr.add_argument("--projections-tqb", default=None)
    tr.add_argument("--projections-k", default=None)
    tr.add_argument("--projections-dst", default=None)
    tr.add_argument("--roster", required=True,
                    help="one owned player name per line")
    tr.add_argument("--week", type=int, required=True,
                    help="the week the rest of the season starts FROM - "
                         "decides how many games each player has left")
    tr.add_argument("--give", default=None,
                    help="comma-separated players YOU would send")
    tr.add_argument("--get", default=None,
                    help="comma-separated players you would RECEIVE")
    tr.add_argument("--league", default=DEFAULT_LEAGUE)
    tr.add_argument("--curves", default=None)
    tr.add_argument("--top", type=int, default=10)
    tr.set_defaults(func=_cmd_trade)

    ln = sub.add_parser("lineup", help="set the CBS starting lineup to the "
                                       "weekly optimum (DRY RUN unless "
                                       "--confirm)")
    ln.add_argument("--projections", required=True)
    ln.add_argument("--group", default="RB-WR-TE")
    ln.add_argument("--projections-tqb", default=None)
    ln.add_argument("--projections-k", default=None)
    ln.add_argument("--projections-dst", default=None)
    ln.add_argument("--week", type=int, required=True)
    ln.add_argument("--league", default=DEFAULT_LEAGUE)
    ln.add_argument("--curves", default=None)
    ln.add_argument("--profile-dir", default="data/browser-profile")
    ln.add_argument("--show", action="store_true",
                    help="run the browser visibly")
    ln.add_argument("--confirm", action="store_true",
                    help="actually apply the swaps. Without this nothing is "
                         "changed. Refused when stdin is not a TTY, so a "
                         "scheduled job can never submit")
    ln.set_defaults(func=_cmd_lineup)

    cl = sub.add_parser("claim", help="file a waiver claim: add one free "
                                      "agent, drop one rostered player "
                                      "(DRY RUN unless --confirm)")
    cl.add_argument("--add", required=True, help="CBS player id to ADD")
    cl.add_argument("--pos", required=True,
                    help="that player's position, as CBS spells it in the "
                         "add link (TQB/RB/WR/TE/K/DST)")
    cl.add_argument("--drop", required=True, help="CBS player id to DROP")
    cl.add_argument("--add-name", default=None, help="label, for the printout")
    cl.add_argument("--drop-name", default=None, help="label, for the printout")
    cl.add_argument("--profile-dir", default="data/browser-profile")
    cl.add_argument("--show", action="store_true")
    cl.add_argument("--move-to-top", action="store_true",
                    help="put this ahead of your other pending offers")
    cl.add_argument("--now", action="store_true",
                    help="EXECUTE IMMEDIATELY instead of queueing as a "
                         "cancellable waiver offer. This drops the player at "
                         "once and cannot be undone")
    cl.add_argument("--confirm", action="store_true",
                    help="actually file it. Without this nothing is sent. "
                         "Refused when stdin is not a TTY")
    cl.set_defaults(func=_cmd_claim)

    alr = sub.add_parser("alert", help="capture, score, and push the weekly digest")
    alr.add_argument("--kind", choices=["tuesday", "friday", "sunday"],
                     required=True)
    alr.add_argument("--league", default=DEFAULT_LEAGUE)
    alr.add_argument("--week", type=int, required=True,
                     help="the NFL week the run falls in (Wednesday to "
                          "Tuesday, as ops/run_alert.sh computes it); a "
                          "Tuesday run projects the week after it")
    alr.add_argument("--week1", type=_iso_date, default=None,
                     help="YYYY-MM-DD, the Wednesday NFL week 1 began - the "
                          "date ops/run_alert.sh computes --week from. "
                          "Checked against today's season: last season's "
                          "date opens the digest with a STALE SEASON VALUES "
                          "banner and exits non-zero")
    alr.add_argument("--curves")
    alr.add_argument("--injuries", help="JSON written by `sffl injuries-fetch` "
                     "(or, on the rollback, ops/fetch_injuries.sh)")
    alr.add_argument("--team-url", default=DEFAULT_TEAM_URL,
                     help="CBS roster page (default: bare /teams, which CBS "
                          "resolves to whoever is logged in - do not point "
                          "this at a numbered /teams/<N>, that is a "
                          "DIFFERENT manager's team)")
    alr.add_argument("--projections-url",
                     help="override the RB-WR-TE weekly projections URL "
                          "only; the TQB/K/DST pages have no override and "
                          "are always built from --week. By default all "
                          "four are built from --week against CBS's "
                          "stats-main page, so a new week never needs a "
                          "hand-edited URL")
    alr.add_argument("--out-dir", default="data/captures")
    alr.add_argument("--profile-dir", default="data/browser-profile")
    alr.add_argument("--dry-run", action="store_true")
    alr.add_argument("--no-trade", action="store_true",
                     help="skip the Friday digest's trade block, and the "
                          "four rest-of-season page captures it needs")
    alr.add_argument("--cbs-designations", action="store_true",
                     help="also read CBS's own injury designations from the "
                          "pages' icons (same pages, no clicks): they gate "
                          "the will-not-play check and join the injury "
                          "block. ops/run_alert.sh passes it since the "
                          "StatsDeck switch")
    alr.add_argument("--game-day", default=None, metavar="WEEKDAY",
                     choices=["Wednesday", "Thursday", "Friday", "Saturday"],
                     help="head the digest as this day's own, for a holiday or "
                          "Saturday game (with --kind sunday; "
                          "ops/run_alert.sh passes it from SFFL_GAME_DAY)")
    alr.add_argument("--outcome", default=None, metavar="FILE",
                     help="write \"sent\" or \"not sent\" here once the digest "
                          "was offered to every channel; never on a dry run")
    alr.set_defaults(func=_cmd_alert)

    chk = sub.add_parser(
        "login-check",
        help="is CBS still signed in? Reads the team page, never writes or "
             "signs in. Exit 0: yes. 3: signed out, and Jeff is told once. "
             "4: no usable answer from CBS or the network")
    chk.add_argument("--team-url", default=DEFAULT_TEAM_URL)
    chk.add_argument("--captures", default="data/captures")
    chk.add_argument("--profile-dir", default="data/browser-profile")
    chk.add_argument("--league", default=DEFAULT_LEAGUE)
    chk.add_argument("--dry-run", action="store_true",
                     help="check for real, but send nothing")
    chk.set_defaults(func=_cmd_login_check)

    kick = sub.add_parser(
        "kickoffs",
        help="when this week's games start for the rostered players, from the "
             "last team page saved, and whether today needs an extra digest. "
             "Offline")
    kick.add_argument("--captures", default="data/captures")
    kick.add_argument("--now", type=_iso_minute, default=None,
                      help="pretend it is YYYY-MM-DDTHH:MM (default: now)")
    kick.add_argument("--due", action="store_true",
                      help="exit 10 when the extra digest goes out now, 0 when "
                           "it does not, 4 when no page of this week is saved")
    kick.set_defaults(func=_cmd_kickoffs)

    inj = sub.add_parser("injuries-fetch",
                         help="fetch the direct injury feed (nflverse, "
                              "Sleeper, ESPN) into one file; public sources "
                              "only, never CBS")
    inj.add_argument("--out", required=True,
                     help="a .json file inside data/captures/ (relative paths "
                          "are from the repo root) - not the live alert's "
                          "injuries-<kind>.json until the switch")
    inj.add_argument("--kind", default="manual",
                     choices=["tuesday", "friday", "sunday", "manual"],
                     help="a scheduled kind reads and writes the change "
                          "state; manual (the default) touches neither")
    inj.add_argument("--cache-dir", default=None,
                     help="the downloads cache and change state (default: "
                          "data/cache/, or data/cache/manual/ for a manual "
                          "run, from the repo root)")
    inj.add_argument("--season", type=int, default=0,
                     help="NFL season (default: from today's date)")
    inj.add_argument("--no-espn", action="store_true")
    inj.add_argument("--espn", action="store_true",
                     help="call ESPN on a manual run (off by default)")
    inj.add_argument("--force-espn", action="store_true",
                     help="call ESPN even if it was called under 12 hours ago")
    inj.add_argument("--no-sleeper", action="store_true")
    inj.add_argument("--allow-live-path", action="store_true",
                     help="permit writing the live alert's own injuries "
                          "file (the switch)")
    inj.set_defaults(func=_cmd_injuries_fetch)

    co = sub.add_parser("collect", help="copy this week's CBS pages to the "
                                        "archive, the Pi and the private "
                                        "data repo (reads CBS, never writes)")
    co.add_argument("--kind", choices=["tuesday", "friday", "sunday"],
                    help="collect what this alert run captured")
    co.add_argument("--week", type=int,
                    help="the NFL week the --kind run fell in (the alert's "
                         "--week); a Tuesday run's pages are filed under the "
                         "next week, the week they project")
    co.add_argument("--since", type=float,
                    help="epoch seconds the run started; older captures are "
                         "left out")
    co.add_argument("--results-week", type=int, default=0,
                    help="also capture this week's actual results (0: none)")
    co.add_argument("--backfill-weeks", default="",
                    help="capture past weeks' projections and results, "
                         "e.g. 1-5")
    co.add_argument("--date", help="YYYY-MM-DD for the unit names "
                                   "(default today)")
    co.add_argument("--league", default=DEFAULT_LEAGUE)
    co.add_argument("--captures", default="data/captures")
    co.add_argument("--profile-dir", default="data/browser-profile")
    co.add_argument("--archive", default="~/Archive/fantasy-football-data")
    co.add_argument("--data-repo", default="~/Projects/fantasy-football-data")
    co.add_argument("--pi-host", default="jeff@pinas")
    co.add_argument("--no-pi", action="store_true")
    co.add_argument("--no-repo", action="store_true")
    co.add_argument("--no-push", action="store_true")
    co.add_argument("--notify", action="store_true",
                    help="push a short note on the alert's channels if a "
                         "step fails")
    co.add_argument("--alert-rc", type=int, default=None,
                    help="the exit status of the alert that ran just before "
                         "(ops/run_alert.sh), so the note doesn't claim a "
                         "digest that may not have gone out")
    co.set_defaults(func=_cmd_collect)

    rest = sub.add_parser(
        "rest", help="does a scheduled job rest today? Exit 10: yes (the "
                     "season is over). 0: it works. Offline")
    rest.add_argument("--job", required=True, choices=SCHEDULED_JOBS)
    rest.add_argument("--league", default=DEFAULT_LEAGUE)
    rest.add_argument("--dry-run", action="store_true",
                      help="leave the JarvisOS line alone")
    rest.set_defaults(func=_cmd_rest)

    sw = sub.add_parser(
        "sweep", help="take the season's last numbers when one of the league "
                      "profile's sweeps is due (reads CBS, never writes)")
    sw.add_argument("--check-rc", type=int, default=0,
                    help="how the sign-in check before it ended; nothing is "
                         "read when that was 3, signed out")
    sw.add_argument("--league", default=DEFAULT_LEAGUE)
    sw.add_argument("--profile-dir", default="data/browser-profile")
    sw.add_argument("--archive", default="~/Archive/fantasy-football-data")
    sw.add_argument("--data-repo", default="~/Projects/fantasy-football-data")
    sw.add_argument("--pi-host", default="jeff@pinas")
    sw.add_argument("--stopped", action="store_true",
                    help="only tell Jeff that the time limit ended the sweep")
    sw.add_argument("--dry-run", action="store_true",
                    help="say what is due; read and send nothing")
    sw.set_defaults(func=_cmd_sweep)

    gl = sub.add_parser(
        "gamelogs",
        help="turn the collected CBS results pages into game-log CSVs "
             "(the data/weekly/2025 format); the output is CBS data")
    gl.add_argument("--archive", default="~/Archive/fantasy-football-data")
    gl.add_argument("--season", type=int, required=True)
    gl.add_argument("--weeks", default="",
                    help="e.g. 1-18 (default: every week with a complete "
                         "results unit)")
    gl.add_argument("--out", required=True,
                    help="output folder: data/weekly/<season> or outside "
                         "the repo, never a tracked path")
    gl.add_argument("--league", default=DEFAULT_LEAGUE,
                    help="scoring for the score check against CBS's FPTS")
    gl.set_defaults(func=_cmd_gamelogs)

    sp = sub.add_parser(
        "season-page",
        help="Jeff's season on one page, from the stored weeks, prices and "
             "digests; the page is private, never commit or publish it")
    sp.add_argument("--league", default=DEFAULT_LEAGUE)
    sp.add_argument("--archive", default="~/Archive/fantasy-football-data")
    sp.add_argument("--logs", default="logs",
                    help="the folder with the alert jobs' logs")
    sp.add_argument("--prices", default=None,
                    help="default: data/league/auction-rosters-<season>.csv")
    sp.add_argument("--tqb-starters", default=None,
                    help="default: identity/tqb-<season>-starters.yaml")
    sp.add_argument("--franchise", default=None,
                    help="default: the one the saved team pages name")
    sp.add_argument("--finish", default=None,
                    help="where he finished, in words: no saved page says")
    sp.add_argument("--answers", default=None,
                    help="YAML with the lineups Jeff gave himself (runbook, "
                         "'End of season'); default: season-<season>-"
                         "answers.yaml in %s" % SEASON_PAGE_DIR)
    sp.add_argument("--out", default=SEASON_PAGE_DIR,
                    help="folder for season-<season>.md, outside the repo")
    sp.set_defaults(func=_cmd_season_page)

    rf = sub.add_parser(
        "rb-flex-test",
        help="the RB/FLEX replacement test stated 2026-08-28 (NEXT.md, "
             "'The RB positional gap'); prints CBS data, never commit it")
    rf.add_argument("--board", required=True,
                    help="the board CSV `value --market ... --out` wrote")
    rf.add_argument("--prices", required=True)
    rf.add_argument("--tqb-starters", required=True,
                    help="Team QB starter map for the prices' season")
    rf.add_argument("--season", type=int, required=True)
    rf.add_argument("--logs", required=True,
                    help="a `sffl gamelogs` output folder")
    rf.add_argument("--league", default=DEFAULT_LEAGUE)
    rf.set_defaults(func=_cmd_rb_flex_test)

    args = ap.parse_args(argv)
    if not getattr(args, "func", None):
        ap.print_help()
        return 1

    try:
        return args.func(args)
    except ValueError as e:
        print("error: %s" % e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
