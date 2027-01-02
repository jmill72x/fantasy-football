"""Compose the digest. PURE - no I/O, no network, no clock.

WHAT THE DIGEST SAYS IS DECIDED HERE, as blocks of plain text, which the log
and the terminal print. JarvisOS gets the same blocks with tables, drawn by
`sffl.feed_text`.

EVERY WORD THE PHONE SHOWS STARTS HERE, so this is the piece that must be
exhaustively tested. `claude -p` fetches the injury feed but writes none of
this text; see ops/fetch_injuries.sh.

WHY A QUIET WEEK STILL SENDS. If this returned "" when there was no news, a
silent Sunday would be indistinguishable from a launchd job that died in
August. The digest always has a body, so an absent push means exactly one
thing: the job is broken.

WHY A FAILED CAPTURE SUPPRESSES THE LINEUP. An expired CBS session returns a
well-formed login page, which parses to an empty roster - a valid-looking
input meaning "Jeff owns nobody". Printing a lineup derived from an
unverified capture is how a confident, entirely wrong start/sit reaches the
phone 75 minutes before kickoff.

FRIDAY AND SUNDAY MUST ACTUALLY READ DIFFERENTLY, NOT JUST BE TITLED
DIFFERENTLY. The original version of this module led both kinds with the
same official-then-intel block and only changed two header words - a
cosmetic difference the spec explicitly rules out ("a Sunday alert that
simply repeats Friday's news trains its reader to ignore it"). The fix was
going to be "Friday leads with practice participation," but before the
season the feed carried no practice field. So Friday's lead block is status
with practice inlined per row (the official report rows have carried
`practice` since the season began - but it is the report nflverse published
that morning, so on a Friday it is Thursday's), and when
the feed carries NO practice data for anyone on the roster, Friday says that
explicitly rather than letting an empty `practice` field read as "nobody
practiced" - an absent measurement must never print as a fact.

Sunday's genuine differentiator is `previous_status` / `status_since` (see
`sffl.injuries`): the feed's own record of what a status moved FROM and
WHEN. Sunday LEADS with exactly those rows, rendered so the change is the
point. When nothing changed, Sunday says so explicitly instead of printing
an empty "WHAT CHANGED" heading.

A CHANGED ROW IS STILL LISTED IN THE STATUS BLOCK BELOW. It used to be
removed from that split - "shown here, not duplicated below" - which meant
a row that was both official AND changed (a starter moving Questionable ->
Out on Sunday morning: the single most important row the feed can produce)
emptied the OFFICIAL block, and the block then printed "no designations on
your roster" while that starter was Out. The heading must never lie about
what is under it, so the official/intel split is built from every row.

WHAT A ROW IS NOT ALLOWED TO RENDER AS. Two blank-field failures used to
print as good news. An official row whose `status` arrived empty - the exact
shape a renamed feed field produces - collapsed to "no detail" in the status
block and to
"Questionable -> , since ..." in the change block; both read as "nothing
wrong with this player". `_status_text` prints an official row's missing
status as an explicit unknown instead. And a row with no status, practice,
OR detail now says so, rather than "no detail". Meanwhile `outlet` and
`tier` were carried all the way here and then dropped on the floor, so every
intel line read `[intel <date>]` - a repeat of its own heading, with
`sleeper_feed` vs `web_digest` lost. `_provenance` renders both, `tier`
always behind the literal word "corroboration" because it is SOURCING
STRENGTH, never injury severity.

THE START/SIT BLOCK (`current_starters`). Task 7's orchestrator found that
the single most actionable fact in the whole system - the diff between
Jeff's CURRENT CBS lineup and the optimal one this module already computes -
never reached the phone, because `compose` had nowhere to put it and was
printing it to stdout only. `current_starters=None` means the caller does
not know the current lineup (e.g. capture failed before it could be read);
that is NOT the same state as `current_starters=[]`, which means "known, and
nothing is currently started" - a real, renderable state. Comparing on raw
names would invent phantom moves, since the roster page and the projections
page disagree about punctuation ("Ja'Marr Chase" vs "JaMarr Chase"), so
names are compared via `sffl.identity.normalize_name` - the same function
the rest of this codebase already uses for exactly this mismatch. Importing
it is this module's first import; it is a plain, pure string function with
no I/O, so it does not compromise the structural purity this module was
reviewed for - noted here explicitly so the next reviewer reads it as
deliberate, not as a regression. The block is placed right after the
roster-age line, ahead of every news block, because it is the one thing
here that tells Jeff to actually DO something before kickoff; buried under
the injury news it would be the least-read line in the message instead of
the most.

A FAILED INJURY FETCH IS NOT A CLEAN BILL OF HEALTH (`injury_error`). When
StatsDeck is down or `claude -p` fails, no injuries file is written, and the
caller used to hand this function `reports=[]` - which rendered "no
designations on your roster." and "nothing new.", byte-identical to a
genuinely quiet week, at exit 0, with the only warning on stderr where a
phone never sees it. "Fetched, nothing to report" and "could not fetch" are
now separate inputs and read completely differently. The same reasoning
gives the injuries file the staleness check that used to sit only on the
roster (see STALE_ROSTER_DAYS): the roster is written milliseconds before it
is read, while the injuries file is the one input that can genuinely be a
week old.

A PLAYER WHO WAS NEVER EVALUATED IS NEVER A SIT (`unevaluated_starters`).
The optimizer can only fill RB/WR/TE, because that is the only position
group the projections capture covers. CBS sets eight starters. So the TQB,
the kicker and the defense are in the current lineup and can never be in the
optimal one - and this block, being a plain set difference, rendered all
three as SIT every single week, in the block placed FIRST as the most-read
content. The same mechanism swept up any rostered RB/WR/TE simply missing
from the projections page. Those players are now excluded from the diff and
named in their own section, which distinguishes "we do not capture this
position" (a known limit of the tool, and no reflection on the player) from
"his position IS captured and he had no projection anyway" (a data problem
worth chasing). `_cmd_week` has handled it this way since it grew a
--current flag; the language here mirrors its.
"""

from collections import namedtuple

from sffl.identity import normalize_name

# One roster player as the digest sees him. `points` is None when he could
# not be scored at all (no projection row, or his page failed) - which is a
# DIFFERENT state from 0.00 and must never render as one: a genuine 0.00 is
# a real projection saying "expect nothing", while None is "we do not know",
# and confusing the two is how a healthy player gets benched by an absent
# data file. `why` carries the reason for None (one of the reason constants
# above), or None when he was scored.
BoardRow = namedtuple("BoardRow", "name pos team points status why on_bye")

# A line of the lineup or the bench. `slot` is the position on the bench, `name`
# None for an open slot, `points` as printed (None: not scored), `notes` words.
Row = namedtuple("Row", "slot name points notes")

# One part of a digest: its name, its lines of plain text, and for some the
# values behind them, which `sffl.feed_text` draws as a table. `compose` is
# every block's lines, in order.
Block = namedtuple("Block", "name lines data", defaults=(None,))

# The rostered players whose game has started, so CBS moves none of them
# (`sffl.gameday.read_locks`). `keys` is a set of (name, pos, team), under the
# roster page's and the projections page's spelling both. `starters` and
# `bench` are the names to print. `unsure` and `unknown` are the keys and names
# of those whose kickoff could not be read: they stay where they are too.
# `problem` is why nobody's could be, and then no move is suggested at all.
Locked = namedtuple("Locked", "keys starters bench unsure unknown problem",
                    defaults=(frozenset(), (), (), frozenset(), (), None))

# Past this many days, the roster file's age is called out as a problem rather
# than merely stated. Visible staleness beats invisible staleness.
#
# KEPT DELIBERATELY, THOUGH IT CANNOT FIRE FOR `_cmd_alert`: that caller
# captures the roster page and reads its mtime milliseconds later, so the
# age is always 0 and the loud branch is unreachable from there. The final
# review was right that the staleness budget had been spent on the one input
# that can never be stale - but the fix for that is the injuries check below,
# which is where the staleness actually lives, not the deletion of a true
# statement. `compose` is a pure function with no privileged caller; anything
# composing from a roster captured earlier (a replay, a manual re-run against
# a saved page) gets the guard, and "Roster captured N days ago" is a fact
# about the input either way, printed on every run precisely so a reader
# never has to wonder whether it was checked.
STALE_ROSTER_DAYS = 10

# Past this many minutes, the injuries file was NOT written by this run.
# `ops/run_alert.sh` fetches immediately before invoking the alert, so a
# fresh file is seconds old and even a slow `claude -p` fetch is minutes;
# an hour means the fetch step did not run, and the news being rendered is
# a previous run's. Unlike the roster, this input genuinely CAN be stale:
# nothing in this pipeline rewrites it when the fetch fails.
STALE_INJURIES_MINUTES = 60

# The projections page stamps itself "REPORT UPDATED AS OF ...". CBS
# refreshes these through the week, so a stamp older than this means the
# capture returned something cached or the page stopped updating - and a
# Sunday lineup built on Wednesday's numbers misses every injury and depth
# chart change since. 36 hours, not 24: a Friday-afternoon run legitimately
# reads a page CBS last refreshed Thursday evening, and a threshold that
# fires on a healthy Friday run would be ignored by Sunday.
STALE_PROJECTIONS_HOURS = 36

# THE THREE MOMENTS OF THE LEAGUE WEEK, and why each exists. They are not
# three copies of one digest on different days - each can say something the
# others cannot, and each lands when its advice is still actionable:
#
#   TUESDAY  drop/add opens in this league on Tuesday, and almost every free
#            agent clears in that night's run, the first of the week (CBS
#            processes claims Tuesday to Saturday nights). It carries
#            the waiver/bye/trade planning.
#   FRIDAY   practice participation (DNP / limited / full) only exists after
#            Wednesday-to-Friday practices, so Tuesday cannot carry it. This
#            is a start/sit message, not a claim message.
#   SUNDAY   official inactives, 75 minutes out (11:45, just after they're
#            announced at 11:30 for the 1pm games). The last word. Its digest
#            also goes out on a holiday or Saturday game day, under that day's
#            name (`game_day`, see sffl.gameday).
_KINDS = {
    "tuesday": ("Tuesday waiver window",
                "Drop/add is open. CBS processes claims overnight, Tuesday "
                "to Saturday."),
    "friday": ("Friday practice report",
               "Who practiced, and what it means for Sunday."),
    "sunday": ("Sunday inactives",
               "What changed since Friday. Kickoff is close."),
}


def alert_severity(kind, starters_out, unchecked=False):
    """How urgently a digest goes out: "critical" only where minutes matter.

    - Sunday is always critical, a failed capture and a quiet week included.
      It lands 75 minutes before the 1pm kickoffs and nothing follows it, and
      a run that could not read the inactives cannot know they are harmless.
    - Friday is critical when a player who will not play is still in the CBS
      starting lineup (`starters_out`): games may be hours away. And when
      the run could not tell: `starters_out` is None (nothing was read), or
      `unchecked` (it could not look at every starter). Not knowing is not
      "nobody is out".
    - Tuesday never is. The same player has days left, and the claim
      deadline is that night, not that minute.

    Everything else is a "warning", which still goes at once. For now a
    critical alert reaches Jeff by JarvisOS and by ntfy (Jeff, 2026-12-21).
    """
    if kind == "sunday":
        return "critical"
    if kind == "friday" and (starters_out is None or starters_out
                             or unchecked):
        return "critical"
    return "warning"


def push_kind(kind, unread=False, starters_out=None, starters_set=None):
    """The `--kind` that picks the fixed title on Jeff's lock screen.

    Usually the digest's own. The title is all he sees before he opens it,
    so two cases say more (titles in the jarvis repo, jarvis/job_alert.py):

    - "digest-failed": CBS went `unread` (the roster, or the projections
      most of the lineup and every waiver target rest on), so the advice he
      opens it for is missing. Outranks the next one.
    - "lineup-fix", on Friday and Sunday: CBS has a starter who will not play
      or an open slot (`starters_set`, as in `_open_slot_lines`). Not on
      Tuesday, when the lineup is normally unset and the waiver deadline is
      the news. A better START/SIT is advice, not a fix.
    """
    if unread:
        return "digest-failed"
    if kind != "tuesday" and (starters_out or _open_slot_lines(starters_set)):
        return "lineup-fix"
    return kind


def _norm(key):
    return (normalize_name(key[0]),) + tuple(key[1:])


def _locked_lines(locked):
    """Who can't be moved any more, in one line, and what could not be told."""
    lines = []
    if locked.problem:
        lines.append("Couldn't tell which games have started (%s), so no moves "
                     "or pickups are suggested. Check on CBS before you move "
                     "anyone." % locked.problem)
    if locked.starters or locked.bench:
        who = ["%s (%s)" % (", ".join(names), where) for names, where in
               ((locked.starters, "starting"), (locked.bench, "bench"))
               if names]
        lines.append("LOCKED, can't be moved: %s. Their points are still "
                     "projections." % "; ".join(who))
    if locked.unknown:
        lines.append("Couldn't read the kickoff for %s, so no move is "
                     "suggested. Check on CBS." % ", ".join(locked.unknown))
    return lines + [""] if lines else []


def _open_slot_lines(starters_set, bench_locked=False):
    """The warning for a short starting lineup on the CBS team page.

    `starters_set` is (players starting on CBS, the league's `starters`).
    A slot nobody fills scores zero however good the bench is. CBS counts
    positions, not slots (board da76847f): its page allows 5 to 8 active
    players, so a short lineup is legal there and nothing else warns about
    it. An EMPTY row on the page is NOT this: it marks a position with no
    active player, and on 11-24 it sat beside a full lineup of eight (see
    `cbs_roster._EMPTY_SLOT`). None, or a full lineup, renders nothing.
    `bench_locked` means nobody on the bench can still fill it.
    """
    if not starters_set:
        return []
    have, want = starters_set
    if have >= want:
        return []
    short = want - have
    return ["!! %d STARTING SLOT%s OPEN ON CBS: only %d of %d starters are "
            "set, and an open slot scores 0. Fill %s."
            % (short, "" if short == 1 else "S", have, want,
               "it" if short == 1 else "them"),
            "   Nobody on your bench can still fill %s: only a pickup can."
            % ("it" if short == 1 else "them") if bench_locked else
            "   Set the lineup on CBS before kickoff; the lineup below "
            "says who should start.",
            ""]


def _roster_age_line(days):
    if days > STALE_ROSTER_DAYS:
        return ("!! STALE ROSTER: captured %d days ago (over %d). "
                "The lineup below may be wrong." % (days, STALE_ROSTER_DAYS))
    return "Roster captured %d day%s ago." % (days, "" if days == 1 else "s")


def _injuries_age_line(minutes):
    if minutes > STALE_INJURIES_MINUTES:
        return ("!! STALE INJURY DATA: the injuries file is %d minutes old "
                "(over %d), so this run's fetch did not write it. The news "
                "below is from an EARLIER run - check each row's date."
                % (minutes, STALE_INJURIES_MINUTES))
    return "Injury data fetched %d minute%s ago." % (
        minutes, "" if minutes == 1 else "s")


_UNKNOWN_STATUS = "STATUS UNKNOWN (feed carried no status for this row)"


def _status_text(r):
    """The row's status, or an explicit unknown for an official row.

    An official row with a blank status is a DATA PROBLEM, never a clean
    bill of health. If a feed ever spells the status field differently from
    what `sffl.injuries` maps, every official row arrives blank - which,
    interpolated raw, produced "Questionable -> , since ..."
    in the change block and collapsed to "no detail" in the status block.
    Both read as "nothing wrong with this player". Printed as an explicit
    unknown instead, a broken mapping is unmissable in the message itself.

    An INTEL row with no status is ordinary and stays blank: intel rows
    routinely carry only prose (the real feed has one), and their detail
    text is the content. Only the record is held to having a status.
    """
    if r.status:
        return r.status
    if r.source == "official":
        return _UNKNOWN_STATUS
    return ""


def _provenance(r):
    """The `[bucket date]` tag, plus the row-level provenance it carries.

    `outlet` is the feed's OWN label for where a row came from
    ("sleeper_feed", "web_digest", a beat writer) and is the whole reason
    intel rows are worth reading separately from each other - without it
    every intel line reads `[intel <date>]`, which merely repeats the block
    heading. StatsDeck's official rows carry none; the direct fetcher's carry
    "nflverse", and their `as_of` (when nflverse published the report)
    replaces the undated label - on a Friday that time says the report is
    Thursday's, which "official undated" never did.

    `tier` IS CORROBORATION STRENGTH, NEVER INJURY SEVERITY - "corroborated"
    vs "unconfirmed" says how sure StatsDeck's pipeline is that the report
    is real, not how bad the injury is. Rendered ONLY behind the literal
    word "corroboration" so it cannot be read as a designation: a bare
    "unconfirmed" sitting next to "Questionable" would look like a second
    opinion on the player rather than a note about the sourcing.
    """
    if getattr(r, "as_of", ""):
        bits = ["%s as of %s" % (r.source, r.as_of)]
    else:
        bits = ["%s %s" % (r.source, r.reported_date or "undated")]
    if getattr(r, "outlet", ""):
        bits.append("via %s" % r.outlet)
    if getattr(r, "tier", ""):
        bits.append("corroboration: %s" % r.tier)
    return "[%s]" % ", ".join(bits)


def _official_week_note(week, played, injury_error, earlier=False):
    """The official block heading's week, e.g. " (week 11 report)".

    Empty when the week is unknown (StatsDeck's file) or nothing was read,
    so those headings are exactly what they always were. A played week
    says so: on Tuesday nflverse's newest report is the week just played,
    and its rows' "official as of <today>" otherwise read as current. An
    earlier week (a Friday or Sunday run whose report is from before this
    week) says that instead, for the same reason.
    """
    if week is None or injury_error:
        return ""
    if played:
        return " (week %d report - those games are played)" % week
    if earlier:
        return " (week %d report - an earlier week)" % week
    return " (week %d report)" % week


def _report_text(r):
    """What one feed row says of the player, without his name or its source."""
    bits = []
    status = _status_text(r)
    if status:
        bits.append(status)
    if r.practice:
        bits.append("practice: %s" % r.practice)
    if r.detail:
        bits.append(r.detail)
    # NOT "no detail" - that reads as "nothing to report about this player",
    # i.e. as health, when what actually happened is that the row arrived
    # carrying no information at all. Say which.
    return " / ".join(bits) or "row carried no status, practice, or detail"


def _report_line(r):
    """One feed row. `source` and `reported_date` always travel with it."""
    return "  - %s (%s) %s %s" % (r.name, r.team or "?", _report_text(r),
                                  _provenance(r))


def _change_text(r):
    """A change row's words: from what, to what, and when."""
    return "%s -> %s, since %s%s" % (
        r.previous_status or "unknown", _status_text(r) or "unknown",
        r.status_since or "date unknown",
        " - %s" % r.detail if r.detail else "")


def _change_line(r):
    """A Sunday change row: what moved, from what, to what, and when.

    `previous_status` and `status_since` are the only change signal the feed
    gives for free (see the `injuries` module docstring) - carried verbatim,
    never derived here by comparing rows. `detail` and `reported_date` still
    travel with the row so nothing the record knows is lost by leading with
    the change instead of the static status.
    """
    return "  - %s (%s): %s %s" % (r.name, r.team or "?", _change_text(r),
                                   _provenance(r))


def _is_changed(r):
    """A row the feed itself marks as having moved status.

    Requires BOTH a non-empty `previous_status` and that it differ from the
    current `status` - a row can carry `previous_status == status` when a
    designation was merely reconfirmed, which is not a change worth leading
    with.
    """
    return bool(r.previous_status) and r.previous_status != r.status


# Why a starter was never scored. These are NOT interchangeable - each is a
# genuinely different fact about the run, and rendering any two of them as
# one bucket (or worse, as a SIT recommendation) throws away a real signal:
#
#   POSITION_NOT_CAPTURED - a PERMANENT scope limit. This pipeline never
#     captures this position at all (no group in sources/cbs-weekly.yaml
#     covers it). Says nothing about the player.
#
#   PROJECTION_PAGE_FAILED - a TRANSIENT, THIS-RUN-ONLY failure. The
#     position IS ordinarily captured, but its page failed to capture or
#     parse on this specific run (see the "!! PROJECTIONS DEGRADED" note
#     elsewhere in the digest). Distinct from POSITION_NOT_CAPTURED on
#     purpose: reusing that wording for a page that failed today would
#     read as "this pipeline has never covered defenses," which is false
#     and hides the actual, fixable, one-run failure - fixed 2026-08-30
#     after a reviewer reproduced exactly this misreport with a K-page
#     failure.
#
#   PROJECTION_MISSING - a DATA PROBLEM. The position IS captured, this
#     run's page for it DID succeed, and this specific player still has no
#     row - worth chasing, not a tool limit or a transient failure.
#
#   ROSTER_NAME_AMBIGUOUS - a ROSTER-PARSING PROBLEM, not a projections
#     problem at all. This was `_cmd_alert`'s FIRST fix (2026-08-30) for a
#     reviewer-reproduced bug: CBS's TQB and DST pages both use the NFL
#     team nickname as a row's "player name", so nothing stops a manager
#     from rostering the SAME real team for both slots - "Chargers" TQB
#     and "Chargers" DST are both legitimate, independent picks - and the
#     old `parse_lineup`/`parse_positions` (name-only) silently lost the
#     second row entirely, rendering its slot `-- UNFILLED` at exit 0 with
#     no mention anywhere. `sffl.cbs_roster.find_name_position_collisions`
#     found this collision; the fix at the time was to exclude both names
#     from scoring and report them here instead. SUPERSEDED, the same day,
#     by a more complete fix: `cbs_roster.parse_lineup_rows` now keeps each
#     row's own (name, slot, team) from the start, so this ambiguity never
#     arises - both entries resolve correctly and independently, and
#     `_cmd_alert` no longer produces this reason. Kept here (and still
#     rendered correctly by `compose` below) as a supported, tested part of
#     this function's CONTRACT, in case a future caller ever needs it -
#     removing it outright would be presuming no one else ever will.
POSITION_NOT_CAPTURED = "position-not-captured"
PROJECTION_PAGE_FAILED = "projection-page-failed"
PROJECTION_MISSING = "projection-missing"
ROSTER_NAME_AMBIGUOUS = "roster-name-ambiguous"

# Short forms of the same reasons for the BENCH block, which is a table:
# `_UNEVALUATED_REASONS`'s values are paragraph-length and end in ":" because
# they are section HEADERS introducing a list of players. Reusing them per-row
# would wrap a paragraph into every bench line.
_BENCH_REASONS = {
    POSITION_NOT_CAPTURED: "position not captured by this job",
    PROJECTION_PAGE_FAILED: "that page failed this run",
    PROJECTION_MISSING: "no projection row - data problem",
    ROSTER_NAME_AMBIGUOUS: "name ambiguous on the roster page",
}

_UNEVALUATED_REASONS = {
    POSITION_NOT_CAPTURED: (
        "Their position is not in the projections page this job captures, so "
        "they were never scored. This says NOTHING about whether to start "
        "them - it is a limit of the tool, not a judgement on the player:"),
    PROJECTION_PAGE_FAILED: (
        "Their position IS ordinarily captured, but that page's capture or "
        "parse FAILED on this specific run (see the PROJECTIONS DEGRADED "
        "note in this digest) - so they were not scored today. This is NOT "
        "a permanent limit of the tool; check back next run:"),
    PROJECTION_MISSING: (
        "Their position IS captured and they still had no projection - so "
        "this is a DATA PROBLEM, not advice. Check the projections capture "
        "for these names:"),
    ROSTER_NAME_AMBIGUOUS: (
        "This name appears on your CBS roster page more than once, for "
        "DIFFERENT positions - most likely the same NFL team rostered for "
        "both TQB and DST. This pipeline cannot tell the two roster slots "
        "apart from the page alone, so NEITHER was scored; check your "
        "roster manually for these names (position shown is one of the "
        "colliding ones, not necessarily the right one):"),
}


def _start_sit_diff(lineup_result, current_starters, sidelined, unevaluated,
                    locked_keys=()):
    """(start, sit) display names: optimal lineup vs the CBS current one.

    `locked_keys` (`Locked.keys` and `unsure`) are on neither side: their games
    have started, or may have, so CBS may move none of them.

    `current_starters` is a list of `(name, pos, team)` triples, NOT bare
    names - see `compose`'s docstring for why. Compared on
    `(normalize_name(name), pos, team)`, never on name alone: the roster
    page and the projections page disagree about punctuation ("Ja'Marr
    Chase" vs "JaMarr Chase" - `normalize_name` handles that), but a
    name-only key ALSO cannot tell two rostered picks with the SAME
    display name apart - an NFL team rostered for both TQB and DST
    ("Chargers" is a real row on both CBS pages) is a reproduced case; two
    different NFL players sharing a name at the same position on different
    teams is a real one too (see `sffl.cli._merge_projection_groups`'s
    docstring for both). A name-only diff would collapse either pair into
    one dict entry and silently drop half of a real start/sit comparison.

    `sidelined` names are dropped from the optimal side before the diff runs
    at all, so a player excluded because he will not play can never be
    reported as a "start" - regardless of how he got into `lineup_result`
    (the optimizer's own candidate pool already omits Out players, but this
    is the one place that guarantees it rather than assuming it).
    Name-only, a narrower heuristic than the (name, pos, team) key used
    everywhere else here - `sidelined` is `(name, status)` pairs with no
    position attached (see `_cmd_alert`), and upgrading its shape too was
    judged disproportionate for a residual this narrow: the practical
    effect of a false-positive match here is a HEALTHY player's start
    getting incorrectly suppressed, which is a strictly smaller harm than
    what this whole fix round targets (a real player's SLOT silently
    vanishing or being filled by the wrong data).

    `unevaluated` names are dropped from the CURRENT side before the diff,
    for the same class of reason and with more urgency: a starter who was
    never scored is "in current, not in optimal" by construction, which this
    diff would otherwise render as a merit-based SIT. That is how the block
    came to recommend benching the TQB, the kicker and the defense EVERY
    SINGLE WEEK - the optimizer can only fill RB/WR/TE, so the other five
    starters could never be in the optimal lineup no matter how well they
    were playing. Excluded here, named separately by `compose`. `_cmd_week`
    has done exactly this since it grew a --current flag; its comment says a
    player who quietly vanishes reads as "no longer on your roster" rather
    than "ruled out", and the same applies to one who quietly appears under
    SIT. Matched on (normalize_name, pos) - `unevaluated` carries a position
    but no team, matching how far `_cmd_alert` can currently take it.
    """
    sidelined_keys = set(normalize_name(name) for name, _status in sidelined)
    unevaluated_keys = set((normalize_name(name), pos) for name, pos, _why
                           in unevaluated)

    locked = set(_norm(k) for k in locked_keys)

    optimal_by_key = {}
    for _slot, pick in lineup_result.slots:
        if pick is None or _norm((pick.name, pick.pos, pick.team)) in locked:
            continue
        if normalize_name(pick.name) in sidelined_keys:
            continue
        key = (normalize_name(pick.name), pick.pos, pick.team)
        optimal_by_key[key] = pick.name

    current_by_key = dict(
        ((normalize_name(name), pos, team), name)
        for name, pos, team in current_starters
        if (normalize_name(name), pos) not in unevaluated_keys
        and _norm((name, pos, team)) not in locked)

    start = sorted(optimal_by_key[k] for k in optimal_by_key
                   if k not in current_by_key)
    sit = sorted(current_by_key[k] for k in current_by_key
                if k not in optimal_by_key)
    return start, sit


def _bench_block(roster_board, lineup_result, marks):
    """The rostered players the optimal lineup did NOT start, with their points:
    (lines, the same as `Row`s).

    Keyed on `(normalize_name, pos, team)` - the same triple
    `_start_sit_diff` uses, and for the same reproduced reason: a name-only
    key cannot tell an NFL team rostered at both TQB and DST apart, so
    "Chargers" started at TQB would wrongly suppress "Chargers" at DST from
    this block, hiding a real rostered asset.

    Sorted by points DESCENDING, because the only question this block
    answers is "is someone on my bench out-projecting a starter?" - and the
    answer is the top row or nowhere. Unscored players (`points is None`)
    sort last under their own reason rather than being dropped: a player the
    pipeline could not score is exactly the one worth eyeballing manually,
    and silently omitting him is how a roster of thirteen renders as twelve.

    `marks` is {key: "locked" or "kickoff not known"}.
    """
    started = set()
    for _slot, pick in lineup_result.slots:
        if pick is not None:
            started.add((normalize_name(pick.name), pick.pos, pick.team))

    bench = [r for r in roster_board
             if (normalize_name(r.name), r.pos, r.team) not in started]

    out = ["BENCH - rostered, not in the optimal lineup (%d):" % len(bench)]
    if not bench:
        out.append("  none - all %d rostered players are starting."
                   % len(roster_board))
        return out, []

    rows = []
    for r in sorted((r for r in bench if r.points is not None),
                    key=lambda r: -r.points):
        # A bye is a real 0.00, not a missing projection. Saying so stops
        # the reader diagnosing a data problem that is not there.
        notes = [n for n in (marks.get(_norm((r.name, r.pos, r.team))),
                             "BYE" if getattr(r, "on_bye", False) else None,
                             "(%s)" % r.status if r.status else None) if n]
        rows.append(Row(r.pos or "?", r.name, "%.2f" % r.points, notes))
    for r in bench:
        if r.points is None:
            rows.append(Row(r.pos or "?", r.name, None,
                            [_BENCH_REASONS.get(r.why, r.why or "not scored")]))
    for r in rows:
        out.append("  %-6s %-20s %6s%s" % (
            r.slot, r.name, r.points or "--",
            "".join("  " + n for n in r.notes) if r.points
            else "  - " + r.notes[0]))
    return out, rows


def clears(avail):
    """When a waiver target can be had, in a word or two for a table."""
    tag = _avail_tag(avail).strip()
    if tag.startswith("free agent"):
        return "now"
    if tag.startswith("waivers, clears "):
        return tag[len("waivers, clears "):]
    return "waivers" if tag else "?"


def _avail_tag(avail):
    """Short note on how/when a waiver target can actually be had.

    "W (10/3)" -> "waivers, clears 10/3"; "FA" -> "free agent - add now".
    """
    if not avail:
        return ""
    a = avail.strip()
    if a.upper() == "FA":
        return "  free agent - add now"
    if a.upper().startswith("W"):
        inner = a[a.find("(") + 1:a.rfind(")")] if "(" in a else ""
        return "  waivers, clears %s" % inner if inner else "  on waivers"
    return ""


# Said when a pickup would help and there is nobody to drop for him; two lines.
NOBODY_TO_DROP = ("The players you could drop for one have",
                  "already played, or are worth more.")


# Why pickups can't be checked when no row at all reads as available: a tag in
# a shape `cbs_weekly.classify_avail_tab` doesn't know counts as a team's name.
NOBODY_FREE = "no player on CBS's pages reads as a free agent"


def _unchecked_lines(names):
    """The pickups left out because nothing said if they clear in time."""
    if not names:
        return []
    return ["  Left out, as CBS didn't say if %s in time: %s"
            % ("he clears" if len(names) == 1 else "they clear",
               ", ".join(names[:3]) + (" and more" if names[3:] else ""))]


def plain(blocks):
    """The digest as the log and the terminal show it."""
    return "\n".join(line for block in blocks for line in block.lines)


def compose(*args, **kwargs):
    """`compose_blocks`, as plain text."""
    return plain(compose_blocks(*args, **kwargs))


def compose_blocks(kind, roster_age_days, reports, lineup_result, sidelined,
                   capture_error=None, current_starters=None,
                   unevaluated_starters=None, injury_error=None,
                   injuries_age_minutes=None, projections_capture_error=None,
                   roster_board=None, week_mismatch=None, stale_projections=None,
                   projections_age_hours=None, trade_targets=None, trade_error=None,
                   starters_on_bye=None, next_week=None, next_bye=None,
                   next_week_holes=None, waiver_targets=None, waiver_error=None,
                   stale_intel_dropped=0, injury_source_notes=None,
                   official_week=None, official_week_played=False,
                   official_week_earlier=False, roster_unreadable=False,
                   starters_set=None, signed_out=False, game_day=None,
                   locked=None, waiver_unchecked=(), waiver_blocked=False):
    """The full digest for one run, as a list of `Block`s.

    Every line is added to `lines`, and `cut` ends a block there, so no line
    is ever outside one. `plain` is those lines; `sffl.feed_text` draws the
    same blocks for JarvisOS.

    `kind` is "friday" or "sunday". `sidelined` is a list of (name, status)
    for roster players excluded from the lineup. `current_starters` is a
    list of `(name, pos, team)` triples for who CBS currently has starting,
    if known - `None` means unknown (no diff is rendered); `[]` means
    known-and-empty (a real state, which CAN render a diff recommending
    every optimal starter). NOT bare names: see `_start_sit_diff`'s
    docstring for why name alone cannot tell two rostered picks that share
    a display name apart (an NFL team rostered for both TQB and DST; two
    different NFL players sharing a name at the same position on different
    teams), both of which are real, reproduced hazards, not hypotheticals.

    `unevaluated_starters` is a list of (name, position, reason) for current
    starters that were never scored - see `POSITION_NOT_CAPTURED`,
    `PROJECTION_PAGE_FAILED`, `PROJECTION_MISSING` and
    `ROSTER_NAME_AMBIGUOUS` above for what each `reason` means and how they
    differ. They are excluded from the SIT column and named in their own
    section instead - see `_start_sit_diff`. It defaults to `None` (treated
    as empty) so a caller that does not know is not forced to lie about it;
    `_cmd_alert` always passes it.

    `injury_error` is why the injury feed could not be read, if it could
    not. It is NOT the same state as `reports=[]`, which means the feed was
    read and had nothing on this roster - and the whole point of carrying it
    is that the two used to render identically. `injuries_age_minutes` is
    how old the injuries file was when it was read, or `None` if there was
    no file to age. `injury_source_notes` are whole lines from the direct
    fetcher's `meta` (a source that failed or was switched off, the Sleeper
    statuses' age), each printed under the age line; `None` for StatsDeck's
    file, which has none.

    `official_week` is the NFL week of the official report (the direct
    fetcher's `meta.week`; `None` for StatsDeck's file) and goes into the
    official block's heading. `official_week_played` says those games are
    over - a Tuesday run, whose newest nflverse report is the week just
    played - and the heading says so, so last week's Doubtful is not read
    as this week's. `official_week_earlier` is the same warning for a
    Friday or Sunday run whose report is older than this week: the heading
    says "an earlier week". Display only: the rows are still all shown (the
    record is never withheld), and the lineup gate never reads this block.

    `capture_error` and `projections_capture_error` are BOTH "nothing here
    can be trusted, short-circuit the whole digest" states, and are
    DELIBERATELY NOT interchangeable, even though both suppress the same
    downstream content. `capture_error` means the ROSTER could not be read
    - nothing at all is known, including who Jeff even rosters; the fix is
    the CBS login only when `signed_out`. `projections_capture_error` means the roster WAS read
    successfully but every one of the four projection pages failed, so no
    lineup could be SCORED - a completely different failure with a
    completely different fix (a projections-page problem, not a login
    problem). Reusing `capture_error`'s roster-failure prose for this case
    - which `_cmd_alert` did before a reviewer caught it - tells the reader
    to re-run `cbs_login.py` when the login was never the problem.

    `roster_unreadable` narrows `capture_error` the same way: the team page
    WAS captured, but `cbs_roster` refused it (`RosterUnreadable`, F4) for
    a row it cannot read or a row count its footer disagrees with. The
    digest is suppressed just the same (a roster missing a player is worse
    than none), but the heading and the fix say the page could not be read
    reliably, not that the login failed.

    `signed_out` narrows both: CBS answered with its sign-in page, so the
    login IS the fix (after the roster page, for `projections_capture_error`).

    `game_day` is a weekday's name when this is that day's extra digest, for a
    holiday or Saturday game (kind "sunday", see sffl.gameday). It changes the
    heading only.

    `starters_set` is (players starting on the CBS team page, the league's
    `starters`), e.g. (7, 8). A short lineup heads the digest as a
    `!! 1 STARTING SLOT OPEN ON CBS` warning: nobody in a slot means it
    scores zero, whatever the optimum below says. A full lineup, or None,
    renders nothing, so a caller that does not know is unaffected. It is a
    count, not the page's EMPTY rows, which mark a position with nobody
    active and appear beside a full lineup (board da76847f).

    `locked` is a `Locked`: who can't be moved because his game has started.
    `lineup_result` must already respect it (`lineup.Candidate.lock`); this
    names the players, marks them and keeps them out of START/SIT. With a
    `problem` there is no START/SIT at all, and the lineup is headed as one
    that supposes no game has started. `None` means the caller did not look,
    and renders nothing.

    `roster_board` is EVERY rostered player as a `BoardRow` - all thirteen,
    not the eight the optimizer started. The optimizer has always CONSIDERED
    all thirteen (`_cmd_alert` builds its candidate pool from starters plus
    reserves), but the digest only ever NAMED the eight it picked, so the
    bench's projections - the numbers that justify the pick, and the only
    way to see a reserve out-projecting a starter the optimizer could not
    legally slot - never reached the phone. `None` means the caller does not
    know the full roster and the section is omitted entirely, which keeps
    every pre-existing caller's output byte-identical.

    `week_mismatch` and `stale_projections` are the two week/freshness
    checks, and BOTH default to None meaning "the check did not fire" -
    never "the check passed". They are rendered as warnings at the TOP of
    the digest rather than as a refusal to send: this job runs unattended
    75 minutes before kickoff, and a lineup that says its own inputs
    look wrong is strictly more useful than no message at all.
    `projections_age_hours` is how old the freshest captured page said it
    was, rendered whenever known so the reader can judge for themselves.

    `starters_on_bye` is [(name, pos)] for players the OPTIMAL LINEUP still
    starts even though CBS lists them as BYE this week. That is not a bug in
    the optimizer - with one kicker on the roster and that kicker on bye, a
    0.00 kicker really is the best available - it is the single most
    actionable thing a Friday digest can say, and it was invisible before:
    the slot rendered as "K Evan McPherson 0.00" with nothing to distinguish
    a bye from a genuinely worthless projection. Measured against the real
    week-6 page, where three of Jeff's players including his only kicker are
    out.

    `waiver_targets` is [(name, pos, gain, drop_name, player_id)] for the
    TUESDAY digest - the free agents worth claiming, each with the rostered
    player who pays for him. This is the POINT of the Tuesday run and was
    missing from it until 2026-09-16: the digest reasoned only about players
    Jeff already owned, on the one day of the week when the question is who
    to ADD. `gain` is marginal lineup points, not raw projection - see
    `sffl.trade` for why the distinction decides whether a move is real.
    `waiver_unchecked` names those left out of it because nothing said whether
    they clear before their game (`gameday.Locks.in_time`). `waiver_blocked`
    means somebody would help, but nobody can be dropped for him at a profit.

    `next_bye` is [(name, pos)] going on bye NEXT week, and
    `next_week_holes` the lineup slots that would have NO rostered
    replacement once they are gone. The warning that fires ON the bye week
    comes late; this one leaves time for a claim. TUESDAY carries the full
    look-ahead, because it is the planning message. FRIDAY and SUNDAY carry
    ONLY the holes: "you will be a man short", not a list to shop from.

    `trade_targets` is [(candidate, owner, gain)] for the TUESDAY digest only
    - it is the planning message, and Sunday is 75 minutes from kickoff
    with no use for a trade idea.
    `None` means the block was not attempted (not Tuesday, or --no-trade); `[]`
    means it ran and found nothing worth naming, and the two render
    differently because "we did not look" is not "there is nothing there".
    """
    if kind not in _KINDS:
        raise ValueError(
            "unknown alert kind %r - expected one of %s. Guessing would send "
            "a message whose heading contradicts its schedule."
            % (kind, sorted(_KINDS)))
    title, subtitle = _KINDS[kind]
    if game_day:
        title = "%s inactives" % game_day
        subtitle = "What changed since the last report. Kickoff is close."

    lines = [title, subtitle, ""]
    blocks = []

    def cut(name, data=None):
        done = sum(len(b.lines) for b in blocks)
        if lines[done:]:
            blocks.append(Block(name, lines[done:], data))

    cut("title")

    if capture_error and roster_unreadable:
        lines.append("!! ROSTER PAGE UNREADABLE: %s" % capture_error)
        lines.append("")
        lines.append("The team page was captured but could not be read "
                     "reliably, so no lineup is shown below - a roster "
                     "missing or misnaming a player would give confidently "
                     "wrong advice. Check the lineup on CBS directly.")
        lines.append("Fix: CBS has a row shape src/sffl/cbs_roster.py does "
                     "not read. This is not a login problem.")
        cut("failed")
        return blocks

    if capture_error:
        lines.append("!! CAPTURE FAILED: %s" % capture_error)
        lines.append("")
        lines.append("No roster could be read, so no lineup is shown below - "
                     "an unverified capture parses to an EMPTY roster, and a "
                     "lineup built from that would be confidently wrong.")
        if signed_out:
            lines.append("Fix: ./.venv/bin/python ops/cbs_login.py")
        else:
            lines.append("Check your lineup on CBS directly. CBS did not say "
                         "you are signed out, so logging in again is "
                         "unlikely to help.")
        cut("failed")
        return blocks

    if projections_capture_error:
        lines.append("!! ALL PROJECTIONS CAPTURE FAILED: %s"
                     % projections_capture_error)
        lines.append("")
        lines.extend(_open_slot_lines(starters_set))
        if signed_out:
            lines.append("CBS signed us out after your roster was read, so no "
                         "lineup can be scored.")
            lines.append("Fix: ./.venv/bin/python ops/cbs_login.py")
            cut("failed")
            return blocks
        lines.append("Your ROSTER was read successfully, but none of the "
                     "four position-group projection pages could be "
                     "captured or parsed this run, so no lineup can be "
                     "scored. This is a projections-page problem, NOT a "
                     "login problem - the roster capture above worked fine.")
        lines.append("Fix: check CBS's stats-main pages directly (they may "
                     "be down or slow), or re-run this job again shortly; "
                     "re-running cbs_login.py will not help here.")
        cut("failed")
        return blocks

    lines.append(_roster_age_line(roster_age_days))
    lines.append("")
    cut("roster-age")
    locked = locked or Locked()
    # {key: what to say about him} for everyone who stays where he is.
    marks = dict((_norm(k), "kickoff not known") for k in locked.unsure)
    marks.update((_norm(k), "locked") for k in locked.keys)
    lines.extend(_open_slot_lines(
        starters_set,
        bench_locked=bool(marks) and starters_set is not None
        and not locked.unsure
        and sum(1 for _slot, pick in lineup_result.slots
                if pick is not None) <= starters_set[0]
        # An unscored player is not in the best lineup, and might fill it.
        and not any(r.points is None
                    and _norm((r.name, r.pos, r.team)) not in marks
                    for r in roster_board or [])))
    cut("open-slots")

    # AHEAD of the lineup and the news, because both are built ON these
    # inputs: if the projections are the wrong week or days old, every
    # number below is wrong in a way no other line in the message reveals.
    if week_mismatch is not None:
        n_conflict, n_shared, examples = week_mismatch
        lines.append("!! WRONG WEEK? The captured pages disagree about who")
        lines.append("   plays whom on %d of the %d teams they share."
                     % (n_conflict, n_shared))
        for team, per_page in examples:
            lines.append("     %-4s %s" % (
                team, ", ".join("%s says %s" % (lbl, opp)
                                for lbl, opp in sorted(per_page.items()))))
        lines.append("   Pages captured in one run are all the same NFL week,")
        lines.append("   so this size of disagreement means at least one page")
        lines.append("   is a DIFFERENT week. Treat the lineup below as")
        lines.append("   unverified and check CBS directly.")
        lines.append("")
        cut("wrong-week")
    if stale_projections is not None:
        age_h, newest = stale_projections
        lines.append("!! STALE PROJECTIONS: the freshest page says it was")
        lines.append("   updated %s - %.0f hours ago, over the %d-hour limit."
                     % (newest.strftime("%a %-d %b %-I:%M %p"), age_h,
                        STALE_PROJECTIONS_HOURS))
        lines.append("   The numbers below may predate this week's injury and")
        lines.append("   depth-chart news.")
        lines.append("")
    elif projections_age_hours is not None:
        lines.append("Projections page updated %.0f hours ago."
                     % projections_age_hours)
        lines.append("")
    cut("projections-age")

    # Placed ahead of every news block, deliberately: this is the one thing
    # in the whole message that tells Jeff to DO something before kickoff.
    # `None` means the caller does not know the current lineup (e.g. capture
    # failed before it could be read) and must not render a diff - that
    # would falsely claim everything should be benched. `[]` is a known,
    # real, renderable state: nothing is currently started.
    unevaluated = list(unevaluated_starters or [])
    for _name, _pos, why in unevaluated:
        if why not in _UNEVALUATED_REASONS:
            raise ValueError(
                "unknown un-evaluated reason %r - expected one of %s. This "
                "controls whether a starter is described as a known scope "
                "limit or as a data problem; guessing would tell the reader "
                "the wrong one." % (why, sorted(_UNEVALUATED_REASONS)))

    lines.extend(_locked_lines(locked))
    cut("locked")
    if current_starters is not None and not locked.problem:
        start, sit = _start_sit_diff(lineup_result, current_starters,
                                     sidelined, unevaluated, marks)
        lines.append("START / SIT vs your current CBS lineup:")
        if start or sit:
            lines.append("  START           SIT")
            for i in range(max(len(start), len(sit))):
                a = start[i] if i < len(start) else ""
                b = sit[i] if i < len(sit) else ""
                lines.append("    %-15s %s" % (a, b))
        elif unevaluated:
            # "already optimal" would be a confident overstatement while
            # some starters were never scored at all - it claims a
            # comparison that did not happen for part of the lineup.
            lines.append("  no changes to make among the players that could "
                         "be evaluated (see below).")
        elif marks:
            lines.append("  no changes to make - this is the best lineup you "
                         "can still set.")
        else:
            lines.append("  lineup is already optimal - no changes to make.")
        lines.append("")
        cut("moves", (start, sit))

        if unevaluated:
            # Immediately under START/SIT, because this is the scope of the
            # block above and reading that block without it is how a kicker
            # ends up looking benched. NOT phrased as advice: every line
            # here says what was NOT done, never what to do.
            lines.append("NOT EVALUATED for start/sit - these are NOT "
                         "recommendations to bench anyone:")
            for why in (POSITION_NOT_CAPTURED, PROJECTION_PAGE_FAILED,
                       PROJECTION_MISSING, ROSTER_NAME_AMBIGUOUS):
                rows = sorted(r for r in unevaluated if r[2] == why)
                if not rows:
                    continue
                lines.append("  %s" % _UNEVALUATED_REASONS[why])
                for name, pos, _why in rows:
                    lines.append("    - %s (%s)" % (name, pos or "?"))
            lines.append("")
            cut("not-scored")

    # THE NEWS BELOW IS ONLY AS GOOD AS THE FETCH THAT PRODUCED IT, so say
    # so BEFORE any of it, not on stderr where the phone will never see it.
    # A failed StatsDeck fetch used to leave `reports` empty, which rendered
    # byte-identically to a genuinely quiet week - "no designations on your
    # roster.", "nothing new." - at exit 0. The three "nothing to report"
    # lines below are replaced with an explicit not-fetched line for the
    # same reason: an absent measurement must never print as a fact.
    if injury_error:
        lines.append("!! INJURY DATA UNAVAILABLE: %s" % injury_error)
        lines.append("   The status blocks below are empty because NOTHING "
                     "WAS FETCHED, not because your roster is clean.")
        lines.append("")
    elif injuries_age_minutes is not None:
        lines.append(_injuries_age_line(injuries_age_minutes))
        # A source the direct fetcher could not read (or switched off, like
        # ESPN after a block) is said here, not left to read as a quiet week,
        # and so is the Sleeper statuses' age. Each note is a whole line.
        for note in injury_source_notes or []:
            lines.append(note)
        lines.append("")
    cut("news-age")

    no_news = ("  NOT FETCHED - see the injury-data warning above. This is "
               "not a clean bill of health." if injury_error else None)

    if kind == "sunday":
        # Sunday leads with what CHANGED - the feed's own previous_status /
        # status_since - not a cosmetic reheading of Friday's static status
        # block.
        changed = [r for r in reports if _is_changed(r)]

        lines.append("WHAT CHANGED since the last report:")
        if changed:
            lines.extend(_change_line(r) for r in changed)
        else:
            lines.append(no_news or
                         "  no status changes since the previous report.")
        lines.append("")
        cut("changed", changed)

    # EVERY row, INCLUDING the ones the Sunday change block just led with. A
    # changed row used to be REMOVED from this split, on the reasoning that
    # showing it twice was redundant - but a row can be both official AND
    # changed (a starter who moved Questionable -> Out on Sunday morning is
    # precisely that row, and precisely the one that matters most). Removing
    # it emptied the block below, which then printed "no designations on
    # your roster" ninety minutes before kickoff with a starter ruled Out.
    # The block is titled OFFICIAL STATUS and this module's own docstring
    # calls the official report "the record"; a record with rows silently
    # withheld is not a record. Two lines of duplication on a phone screen
    # is a trivial price for the heading never lying about its contents.
    official = [r for r in reports if r.source == "official"]
    intel = [r for r in reports if r.source != "official"]

    if kind == "friday":
        lines.append("PRACTICE / STATUS on your roster%s:"
                     % _official_week_note(official_week, official_week_played,
                                           injury_error,
                                           official_week_earlier))
        # `practice` comes only from rows that carry it (the official report)
        # and is never inferred from prose. A blank field printed as "no practice
        # data" is a stated absence; printed silently it would read as "this
        # player practiced fully," a fact nobody measured.
        if not injury_error and not any(r.practice for r in reports):
            lines.append("  (feed carried no practice data for your roster "
                         "today - status only below.)")
    else:
        lines.append("OFFICIAL STATUS on your roster%s:"
                     % _official_week_note(official_week, official_week_played,
                                           injury_error,
                                           official_week_earlier))
    if official:
        lines.extend(_report_line(r) for r in official)
    else:
        lines.append(no_news or "  no designations on your roster.")
    lines.append("")
    cut("status", official)

    # Shown SEPARATELY and never merged into the official block: the official
    # report is the record, intel supplements it and never overrides it. When
    # the two disagree the reader sees both, with dates, and decides.
    lines.append("INTEL (supplements the official report, never overrides it):")
    if intel:
        lines.extend(_report_line(r) for r in intel)
    else:
        lines.append(no_news or "  nothing new.")
    if stale_intel_dropped:
        # Said, not silent: a hidden item must never read as a clean slate.
        # Kept OUTSIDE the if/else above - it was once inserted between them,
        # which re-attached the `else` to THIS condition and printed "nothing
        # new." directly beneath real intel whenever nothing was hidden.
        lines.append("  (%d older item(s) hidden - about games already played)"
                     % stale_intel_dropped)
    lines.append("")
    cut("intel", intel)

    if sidelined:
        lines.append("EXCLUDED from the lineup - will not play:")
        lines.extend("  - %s (%s)" % (n, s) for n, s in sidelined)
        lines.append("")
        cut("sidelined")

    # A HOLE outranks everything else here: it is the only thing in the
    # digest that cannot be fixed after kickoff. Shown on BOTH days.
    # THE CLAIM BLOCK, above the byes, trades and lineup: a claim's deadline
    # can pass before the next digest is sent.
    if waiver_error:
        lines.append("WAIVER TARGETS unavailable: %s" % waiver_error)
        lines.append("")
    elif waiver_targets:
        # Each player carries his OWN clear date (CBS shows "W (10/3)"), on a
        # Tuesday too, so the per-row tag below is the truth and a single
        # deadline in the header would be wrong.
        lines.append("WAIVER TARGETS (each shows when he clears):")
        for t in waiver_targets:
            name, pos, gain, drop = t[0], t[1], t[2], t[3]
            avail = t[5] if len(t) > 5 else ""
            lines.append("  +%-5.2f ADD  %-20s %-5s%s"
                         % (gain, name, pos, _avail_tag(avail)))
            lines.append("         DROP %s" % (drop or "(open roster spot)"))
        lines.append("  +N is what he adds to YOUR optimal lineup, not his")
        lines.append("  raw projection. DROP is the cheapest release today.")
        lines.extend(_unchecked_lines(waiver_unchecked))
        lines.append("")
    elif waiver_targets == []:
        if waiver_blocked:
            lines.append("WAIVER TARGETS: none. " + NOBODY_TO_DROP[0])
            lines.append("  " + NOBODY_TO_DROP[1])
        elif waiver_unchecked:
            lines.append("WAIVER TARGETS: none that could be checked.")
        else:
            lines.append("WAIVER TARGETS: no free agent would improve this")
            lines.append("  week's lineup and clear before his game.")
        lines.extend(_unchecked_lines(waiver_unchecked))
        lines.append("")
    cut("waivers", (waiver_targets, _unchecked_lines(waiver_unchecked))
        if waiver_targets and not waiver_error else None)

    if next_week_holes:
        lines.append("!! NEXT WEEK (%s) YOU CANNOT FILL: %s"
                     % (next_week if next_week is not None else "?",
                        ", ".join(next_week_holes)))
        lines.append("   Byes leave that slot with nobody rostered to play "
                     "it.")
        lines.append("   CBS processes claims overnight, Tuesday to Saturday.")
        lines.append("")
        cut("holes")
    if next_bye and kind == "tuesday":
        lines.append("NEXT WEEK (%s) ON BYE:"
                     % (next_week if next_week is not None else "?"))
        for name, pos in next_bye:
            lines.append("     %-22s %s" % (name, pos))
        lines.append("")
        cut("next-bye", next_bye)

    if starters_on_bye:
        lines.append("!! ON BYE BUT STILL IN YOUR LINEUP - these score ZERO:")
        for name, pos in starters_on_bye:
            lines.append("     %-22s %s" % (name, pos))
        if marks:
            lines.append("   They are started because nobody better on your")
            lines.append("   roster can still be moved into that slot.")
        else:
            lines.append("   They are started because nothing better is on your")
            lines.append("   roster at that slot, not because they will play.")
        lines.append("   Pick up a replacement while the waiver window is open.")
        lines.append("")
        cut("on-bye", starters_on_bye)

    if trade_error:
        lines.append("TRADE TARGETS unavailable: %s" % trade_error)
        lines.append("")
    elif trade_targets:
        lines.append("TRADE TARGETS (rest of season, best first):")
        for cand, owner, gain in trade_targets:
            lines.append("  +%-6.1f %-20s %-5s  from %s"
                         % (gain, cand.name, cand.pos, owner))
        # ONE short line, not four wrapped ones. This is read on a phone:
        # ntfy re-wraps at its own width, so prose hard-wrapped for a
        # terminal breaks mid-sentence and the indent goes ragged (seen in
        # the 2026-09-04 screenshots). Four lines of caveat under three
        # lines of data is also the wrong proportion on a small screen.
        lines.append("  +N = added to YOUR optimal lineup, not his raw "
                     "projection.")
        lines.append("")
    elif trade_targets == []:
        lines.append("TRADE TARGETS: nobody on another roster would improve")
        lines.append("  your rest-of-season lineup.")
        lines.append("")
    cut("trades", trade_targets if not trade_error else None)

    which = (" IF NO GAME HAS STARTED" if locked.problem else
             " YOU CAN STILL SET" if marks else "")
    lines.append("BEST LINEUP%s (%.2f pts, this league's scoring):"
                 % (which, lineup_result.total))
    status_of = dict((_norm((r.name, r.pos, r.team)), r)
                     for r in roster_board or [])
    rows = []
    for slot, pick in lineup_result.slots:
        if pick is None:
            rows.append(Row(slot, None, None, []))
            lines.append("  %-6s %s" % (slot, "-- UNFILLED"))
            continue
        notes = []
        if starters_on_bye and (pick.name, pick.pos) in set(starters_on_bye):
            notes = ["BYE"]
        points = "%.2f" % pick.points
        key = _norm((pick.name, pick.pos, pick.team))
        if key in marks:
            # He is in the lineup because CBS holds him there, so he may
            # be out, or never have been scored.
            row = status_of.get(key)
            notes = [marks[key]]
            if row is not None and row.points is None:
                points = None
            if row is not None and row.status:
                notes[0] += " (%s)" % row.status
        rows.append(Row(slot, pick.name, points, notes))
        lines.append("  %-6s %-20s %6s%s" % (
            slot, pick.name, points or "--", "".join("   " + n for n in notes)))
    cut("lineup", (which, lineup_result.total, rows))

    if roster_board is not None:
        bench, rows = _bench_block(roster_board, lineup_result, marks)
        lines.append("")
        lines.extend(bench)
        cut("bench", rows)

    return blocks
