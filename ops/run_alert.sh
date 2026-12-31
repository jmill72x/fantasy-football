#!/bin/bash
# launchd entry point. One argument: tuesday | friday | sunday. After the
# alert it runs the weekly data collection (`sffl collect`, see the block at
# the end), except on a dry run.
# Optional second argument (or DRY_RUN=1 in the environment): rehearse the
# exact scheduled command with `--dry-run`, so a human can verify a run
# without editing this file. `ops/run_alert.sh friday --dry-run` and
# `DRY_RUN=1 ops/run_alert.sh friday` are equivalent.
#
# Runs from the repo root regardless of how launchd invokes it, because
# every default path in `sffl alert` is repo-relative (data/captures,
# data/browser-profile, the league YAML). `cd` happens before anything else
# reads a relative path, and WorkingDirectory in the plist is belt-and-braces
# for the same reason.
#
# NOT `set -e`: the injury fetch (`sffl injuries-fetch`) is allowed to fail
# without taking the whole alert down - see the comment at the fetch below.
# A bare `set -e` would abort the script the instant that command returned
# non-zero, before the `|| echo ... continuing` fallback ever got a chance to
# run. `set -uo pipefail` still catches unset-variable typos and pipe
# failures elsewhere without that trap.
set -uo pipefail

# /usr/bin/git and /usr/bin/python3 are xcrun shims that pick their binary
# from a per-user lookup cache an agent could rewrite; with this set they
# ignore it (board 434c0ddd, 2026-12-03). The plists set it too, and sffl
# sets it again on every git and discord-post call (src/sffl/shims.py), so
# it holds even under a plist that was never reinstalled.
export xcrun_nocache=1

KIND="${1:?usage: run_alert.sh tuesday|friday|sunday [--dry-run]}"

# A plain scalar, not an array: `/bin/bash` on macOS is 3.2.57 (Apple ships
# no newer bash for licensing reasons - GPLv3 - and the shebang below pins
# this script to it regardless of what's on $PATH). In bash <4.4, expanding
# an EMPTY array as "${ARR[@]}" under `set -u` raises "unbound variable" -
# only a non-empty array is safe. `--dry-run` has no whitespace to split on,
# so a scalar sidesteps the whole hazard instead of requiring the
# "${ARR[@]+"${ARR[@]}"}" bash-3.2-safe expansion idiom. Do not change this
# back to an array without that guard - the failure only shows up on the
# no-flag path (the one with nothing to expand), which is exactly the path
# launchd uses every scheduled run, and dry-run rehearsal never exercises it.
DRY_RUN_FLAG=""
if [ "${2:-}" = "--dry-run" ] || [ "${DRY_RUN:-0}" = "1" ]; then
    DRY_RUN_FLAG="--dry-run"
fi

cd "$(dirname "$0")/.."
mkdir -p logs data/captures

# NOTHING IS IMPORTED FROM THE REPO ROOT (2026-11-21, Ultron's 11-11 low,
# board 1d0ce259). `python -m` and `python -c` put the current directory -
# here the repo root - first on sys.path, ahead of src and the standard
# library, so a stray json.py, datetime.py or sffl.py left at the root would
# have run inside the scheduled job. Every Python call below runs with -I
# (isolated: neither the current directory nor the script's folder goes on
# sys.path, and PYTHON* variables are ignored), and sffl modules start
# through ops/run_module.py, which puts the absolute src/ first and then does
# what -m does. Python 3.9 has no -P / PYTHONSAFEPATH (3.11+), and the cwd
# must stay the repo root for sffl's repo-relative paths, hence this way.
PY=./.venv/bin/python

# A DATED LINE AT EACH END OF EVERY RUN (2026-11-11). launchd appends every
# run to logs/alert-<kind>.log (stdout) and .err (stderr) with no date of its
# own, and on 10-30 an August block was read as that day's. Both files now
# get "=== run_alert <kind> (live|dry run) started <date> ===" first and
# "... finished, exit <n> <date> ===" last: `grep -n '^=== run_alert'
# logs/alert-friday.log` lists every run, and today's block is below the
# last "started". The "finished" line comes from an EXIT trap (2026-11-12),
# so a `set -u` abort or an early exit still closes the block with its real
# exit code. A TERM, INT or HUP logs "finished, killed by SIG<name>" and then
# re-raises the signal, so the script still dies by it and launchd records the
# same status as before.
#
# THE LONG STEPS RUN AS A WAITED-ON CHILD (`run_child`, 2026-11-21). Bash runs
# a trap only once the command in the FOREGROUND returns, and launchd, when it
# stops a job, sends SIGTERM and then SIGKILL after the job's ExitTimeOut (20 s
# by default). A foreground alert or collect can run for minutes, so before
# this the trap usually never ran: the SIGKILL came first and the block had
# no "finished" line. `wait` is interrupted by a trapped signal at once, so
# `on_signal` runs straight away, sends SIGTERM to the child (a background
# child ignores SIGINT, so TERM whatever arrived), waits up to
# SFFL_STOP_WAIT_S (10 s, well under launchd's 20; a whole number from 0 to
# 15, anything else means 10) for it to exit, so a git inside collect can
# finish and release its index.lock, then logs and re-raises. A signal that
# lands between the fork and `CHILD=$!` is held (`PENDING`, the first one
# bash handles) and acted on once the child's pid is known, so it can never
# miss the child. The off-season check and the `$(...)` week computation are
# short and stay in the foreground. A SIGKILL itself can never be logged, and neither can a stop
# that outlasts ExitTimeOut.
if [ -n "$DRY_RUN_FLAG" ]; then RUN_MODE="dry run"; else RUN_MODE="live"; fi
run_stamp() {
    local line="=== run_alert $KIND ($RUN_MODE) $1 $(date '+%Y-%m-%d %H:%M:%S %Z') ==="
    echo "$line"
    echo "$line" >&2
}
# THE LAST RESORT (2026-12-31, board 4e4ff354). `sffl alert` makes a digest of
# every failure it foresees. Any other end, before or during the alert (a
# crash, a hang stopped at its limit, an abort of this script), used to leave
# Jeff with nothing but an old digest. DIGEST is "due" from the moment a live
# run owes him one until it was sent or said to have failed, so he gets this at
# most once a run. A stop by a signal (a restart, someone stopping the job)
# sends nothing: launchd gives it 20 s in all.
DIGEST=""
digest_failed() {
    DIGEST=""
    run_child /bin/bash ops/digest_failed.sh "$KIND" "$1" "${SFFL_GAME_DAY:-}" \
        || echo "WARN: the failure alert may not have gone out (exit $?)" >&2
}
on_exit() {
    local rc=$?
    if [ "$DIGEST" = "due" ]; then digest_failed crashed; fi
    run_stamp "finished, exit $rc"
    exit "$rc"
}
CHILD=""
PENDING=""
# Checked after the "started" line (so its warning lands in this run's block);
# 10 until then. Unchecked, a value like "5s" made the trap's arithmetic fail,
# so the stop died with exit 127 and no "finished" line (Ultron 11-21, L-a).
STOP_WAIT_S=10
set_signal_traps() {
    trap 'on_signal TERM' TERM
    trap 'on_signal INT' INT
    trap 'on_signal HUP' HUP
}
run_child() {
    # Hold any signal across the fork: before `CHILD=$!` the handler could
    # not know whom to stop. Not `trap ''`: an ignored signal is lost, and
    # the child would inherit the ignore. The held signal acted on and
    # re-raised is the first one bash handles (Ultron 11-21, L-c): a later
    # one must not rewrite which signal the script dies by. If two land at
    # once, the lower-numbered wins: bash 3.2 runs pending traps in
    # signal-number order (HUP 1, INT 2, TERM 15), not arrival order.
    trap '[ -n "$PENDING" ] || PENDING=TERM' TERM
    trap '[ -n "$PENDING" ] || PENDING=INT' INT
    trap '[ -n "$PENDING" ] || PENDING=HUP' HUP
    # `trap -` puts SIGTERM and SIGHUP back to their defaults in the child.
    # SIGINT stays IGNORED: non-interactive bash ignores it in every
    # background command, and `trap -` cannot undo that (checked on /bin/bash
    # 3.2.57, 2026-11-21: a Python child sees SIG_IGN for INT, SIG_DFL for
    # TERM and HUP). That is why on_signal always sends TERM. The child's
    # stdin is /dev/null, as for any background command (none reads stdin).
    ( trap - TERM INT HUP; exec "$@" ) &
    CHILD=$!
    set_signal_traps
    if [ -n "$PENDING" ]; then
        on_signal "$PENDING"
    fi
    wait "$CHILD"
    local rc=$?
    CHILD=""
    return "$rc"
}
on_signal() {
    # No second signal interrupts the stop; the real one is re-raised below.
    trap '' TERM INT HUP
    trap - EXIT
    if [ -n "$CHILD" ]; then
        kill -s TERM "$CHILD" 2>/dev/null
        local waited=0
        while kill -0 "$CHILD" 2>/dev/null \
                && [ "$waited" -lt $((STOP_WAIT_S * 10)) ]; do
            sleep 0.1
            waited=$((waited + 1))
            # One more TERM about 1 s in, should the first have been lost: a
            # TERM that reaches the child inside bash's fork path, before its
            # `trap -`, can meet the inherited hold trap (Ultron 11-21). No
            # step here handles TERM (src/sffl sets no signal handler), so a
            # second one never cuts a cleanup short.
            if [ "$waited" -eq 10 ] && kill -0 "$CHILD" 2>/dev/null; then
                kill -s TERM "$CHILD" 2>/dev/null
            fi
        done
        if kill -0 "$CHILD" 2>/dev/null; then
            echo "WARN: the running step did not exit within ${STOP_WAIT_S}s of SIGTERM" >&2
        fi
    fi
    run_stamp "finished, killed by SIG$1"
    trap - "$1"
    kill -s "$1" $$
}
trap on_exit EXIT
set_signal_traps
run_stamp started
case "${SFFL_STOP_WAIT_S:-10}" in
    [0-9]|1[0-5]) STOP_WAIT_S="${SFFL_STOP_WAIT_S:-10}" ;;
    *) echo "WARN: SFFL_STOP_WAIT_S is not a whole number of seconds from 0 to 15; using 10" >&2 ;;
esac

# AFTER THE SEASON THIS JOB RESTS BY ITSELF (2026-12-28, src/sffl/offseason.py):
# from the day after its `last_day` in the league profile until `until` a run
# writes one log line, keeps the JarvisOS line fresh, sends nothing and exits 0.
# Only the answer 10 means "rest". A crash, a missing date or one that can't be
# right is any other code, and the run goes on as always. Offline and under a
# second, so it stays in the foreground, like the week computation.
"$PY" -I ops/run_module.py sffl.cli rest --job "$KIND" $DRY_RUN_FLAG
if [ $? -eq 10 ]; then exit 0; fi
if [ -z "$DRY_RUN_FLAG" ]; then DIGEST="due"; fi

# THE INJURY FEED. Since the StatsDeck switch the alert's injuries come from
# `sffl injuries-fetch` (nflverse, Sleeper and ESPN's public feed; see
# docs/plans/2026-10-20-replace-statsdeck.md), and CBS's own designations from
# the capture (`--cbs-designations`). THE ROLLBACK is the one line below: set
# it to "statsdeck" and the next run uses ops/fetch_injuries.sh again (a
# headless `claude -p` session with StatsDeck's get_injuries only). That
# script stays in the tree for a week after the switch, then goes with
# StatsDeck (plan section 10). SFFL_INJURY_FEED in the environment overrides
# it for a test or a rehearsal; launchd sets nothing.
INJURY_FEED="${SFFL_INJURY_FEED:-direct}"

# CBS's designations (Q/D/O/IR/PUP/SUSP from the pages' icons). Its own
# rollback, independent of the feed: set SFFL_CBS_DESIGNATIONS's default to 0.
# A plain scalar, used unquoted like DRY_RUN_FLAG above, for the same reason.
CBS_DESIGNATIONS_FLAG=""
if [ "${SFFL_CBS_DESIGNATIONS:-1}" = "1" ]; then
    CBS_DESIGNATIONS_FLAG="--cbs-designations"
fi

# A HOLIDAY OR SATURDAY GAME DAY'S EXTRA DIGEST (2026-12-23). When it is due,
# ops/run_gameday.sh runs `sunday` with SFFL_GAME_DAY set to the weekday: the
# same digest under that day's name. launchd never sets it. Friday's leaves
# ESPN out: ESPN allows one call per 12 hours, and the regular Friday digest at
# 16:45 needs it for the weekend's games.
GAME_DAY_FLAG=""
NO_ESPN_FLAG=""
LOG_NAME="alert-$KIND"
case "${SFFL_GAME_DAY:-}" in
    "") ;;
    Wednesday|Thursday|Friday|Saturday)
        GAME_DAY_FLAG="--game-day $SFFL_GAME_DAY"
        LOG_NAME="gameday"
        if [ "$SFFL_GAME_DAY" = "Friday" ]; then NO_ESPN_FLAG="--no-espn"; fi ;;
    *) echo "WARN: SFFL_GAME_DAY is not Wednesday to Saturday; ignored" >&2 ;;
esac

# The direct fetch gets a hard limit, enforced by killing it: each request has
# its own timeouts, but a stuck run must never hold the digest. The mini has
# no `timeout` binary, so perl's alarm does it (SIGALRM survives the exec and
# kills the Python process; exit 142). 300 s against a normal run of seconds.
FETCH_TIMEOUT_S="${SFFL_INJURY_FETCH_TIMEOUT_S:-300}"

# Only the rollback path needs the `claude` CLI. PATH under launchd is
# minimal (no ~/.local/bin), so resolve it explicitly. Verified on this
# machine with `command -v claude`.
export CLAUDE_BIN="${CLAUDE_BIN:-/Users/jeff/.local/bin/claude}"
export PATH="$(dirname "$CLAUDE_BIN"):$PATH"

# THE SEASON'S WEEK-1 DATE: NFL week 1 of the 2026 season begins Wed
# 2026-09-09. Season-bound - set it to the new season's Wednesday every year
# (docs/operations/preseason-runbook.md, step 13). `sffl alert --week1`
# checks it against today's season, and last season's date opens the digest
# with a STALE SEASON VALUES banner and makes the run exit non-zero.
WEEK1="2026-09-09"

WEEKS=$("$PY" -I -c "
import datetime, sys
# Weeks run Wednesday to Tuesday from WEEK1. Clamp to a minimum
# of 1 so a run before the season starts (a pre-season dry-run, or a job
# firing while testing this script) never computes zero or negative, and
# to a maximum of 18 - the last week of the NFL regular season - so a bug
# in this arithmetic late in the year (or a run long after the season
# ends) can't ask CBS for a week that doesn't exist. The second number is
# the week before the clamp at 18; only the Friday results week reads it.
start = datetime.date.fromisoformat(sys.argv[1])
week = max(1, (datetime.date.today() - start).days // 7 + 1)
print(min(18, week), week)
" "$WEEK1")
WEEK="${WEEKS%% *}"
RAW_WEEK="${WEEKS##* }"

# The injury fetch is allowed to fail without taking the alert with it: a
# digest carrying the lineup but no news is far better than no digest at
# all. A missing --injuries file is NOT rendered as a quiet week -
# `sffl.cli._cmd_alert` notices the file doesn't exist, states that
# explicitly in the pushed message body ("... the injury fetch step ...
# did not produce a file"), and marks the run DEGRADED, so `sffl alert`
# still composes and pushes the digest but exits non-zero. `set -e` is
# deliberately NOT set above so this `||` fallback actually runs instead of
# the script aborting first - the script must survive a failed fetch long
# enough to hand the missing file off to `sffl alert`, which is what
# actually reports it (both in the pushed body and in the exit code).
# When this run started, in epoch seconds. `sffl collect` (below) keeps only
# the captures written at or after it, so a page left over from an earlier
# run - one that failed to refresh this time - is never filed under this week.
RUN_START=$(date +%s)

INJ="data/captures/injuries-${KIND}.json"
# Removed before fetching, whichever feed runs: a failed fetch must never leave
# an earlier run's file to be read as today's news. It also clears the last
# StatsDeck-shaped file at the switch, which `injuries-fetch` would refuse to
# replace (it only replaces its own earlier output).
rm -f "$INJ" "$INJ.tmp"
fetch_injuries() {
    if [ "$INJURY_FEED" = "statsdeck" ]; then
        run_child ops/fetch_injuries.sh "$INJ" || echo "WARN: injury fetch failed; continuing" >&2
        return
    fi
    # A dry run fetches as `--kind manual`: it never reads or writes the
    # scheduled change state, caches on its own, and leaves ESPN out (its
    # one call per 12 hours is the scheduled runs').
    if [ -n "$DRY_RUN_FLAG" ]; then
        FETCH_KIND="manual"
    else
        FETCH_KIND="$KIND"
    fi
    run_child /usr/bin/perl -e 'alarm shift @ARGV; exec @ARGV or die "exec: $!\n"' \
        "$FETCH_TIMEOUT_S" \
        "$PY" -I ops/run_module.py sffl.cli injuries-fetch \
        --kind "$FETCH_KIND" \
        --out "$INJ" \
        --allow-live-path \
        $NO_ESPN_FLAG
    FETCH_RC=$?
    if [ "$FETCH_RC" -ne 0 ]; then
        rm -f "$INJ" "$INJ.tmp"
        if [ "$FETCH_RC" -eq 142 ]; then
            echo "WARN: injury fetch killed after ${FETCH_TIMEOUT_S}s; continuing" >&2
        else
            echo "WARN: injury fetch failed (exit $FETCH_RC); continuing" >&2
        fi
    fi
}
fetch_injuries

# --team-url and --projections-url are NOT passed here: `sffl alert`
# defaults --team-url to bare /teams (CBS resolves it to whoever is
# logged in) and builds --projections-url from --week itself. Passing
# either here would duplicate URL construction that already lives in
# src/sffl/cli.py, with the two copies free to drift apart.
#
# THE ALERT'S TIME LIMIT (2026-12-31, board 4e4ff354), by the fetch's alarm. A
# run takes one to two minutes. The worst that is still working is every page
# timing out twice (90 s each, src/sffl/capture.py) and then the sends: under
# 20 minutes for the usual five pages, 30 with Tuesday's four more for trades.
# Kickoff is at least 45 minutes after any digest starts.
if [ "$KIND" = "tuesday" ]; then ALERT_LIMIT_S=1800; else ALERT_LIMIT_S=1200; fi
ALERT_TIMEOUT_S="${SFFL_ALERT_TIMEOUT_S:-$ALERT_LIMIT_S}"

# What the alert says became of its digest: "sent", "not sent" (no channel took
# it), or no file at all (it never got that far). The exit code can't tell a
# digest that reports a problem from a crash: both are 1.
OUTCOME="data/captures/alert-${KIND}.outcome"
SAID=""
send_digest() {
    SAID=""
    rm -f "$OUTCOME"
    run_child /usr/bin/perl -e 'alarm shift @ARGV; exec @ARGV or die "exec: $!\n"' \
      "$ALERT_TIMEOUT_S" \
      "$PY" -I ops/run_module.py sffl.cli alert \
      --kind "$KIND" \
      --week "$WEEK" \
      --week1 "$WEEK1" \
      --curves calibration/2025.yaml \
      --injuries "$INJ" \
      --outcome "$OUTCOME" \
      $CBS_DESIGNATIONS_FLAG \
      $GAME_DAY_FLAG \
      $DRY_RUN_FLAG
      # ^ deliberately unquoted (all three flags): each is either "" (contributes zero
      # words - the empty-string default case) or fixed words set above
      # (no glob chars, split only where meant), so this is safe. Do
      # not "fix" this by quoting it - quoting would pass a single empty-string
      # argument to argparse on the no-flag path instead of omitting the flag.
    ALERT_RC=$?
    if [ -f "$OUTCOME" ]; then read -r SAID < "$OUTCOME"; fi
    # Every failed alert leaves a line in the .err file, whatever its cause: Sunday
    # 2026-12-20 showed only "finished, exit 1". `sffl alert` names the problem in
    # its own ERROR line just above; a crash or a kill leaves only this one.
    if [ "$ALERT_RC" -ne 0 ]; then
        echo "ERROR: the alert failed (exit $ALERT_RC); the reason is in the line above, or in logs/$LOG_NAME.log" >&2
    fi
}
send_digest

# A DIGEST THAT COULD NOT LEAVE THE MINI IS MADE AGAIN: no channel took it, so
# the internet was most likely down, and then CBS could not be read either. A
# new one rather than the old text, which would be out of date. The injury file
# is fetched again only when there is none: a second fetch would find nothing
# new since the first. No try starts more than 30 minutes into the run, and
# only this case is tried again: a crash would only crash later. The second
# "started" line dates the new digest for `sffl season-page`.
RESEND_WAITS="${SFFL_RESEND_WAITS_S:-300 300 600}"
while [ "$SAID" = "not sent" ] && [ -n "$RESEND_WAITS" ]; do
    WAIT_S="${RESEND_WAITS%% *}"
    RESEND_WAITS="${RESEND_WAITS#"$WAIT_S"}"
    RESEND_WAITS="${RESEND_WAITS# }"
    if [ $(($(date +%s) - RUN_START + WAIT_S)) -gt 1800 ]; then break; fi
    echo "WARN: the digest could not leave the mini; making a new one in ${WAIT_S}s" >&2
    run_child sleep "$WAIT_S"
    run_stamp started
    if [ ! -f "$INJ" ]; then fetch_injuries; fi
    send_digest
done

if [ "$DIGEST" = "due" ]; then
    if [ "$SAID" = "sent" ] || [ "$ALERT_RC" -eq 0 ]; then
        DIGEST=""
    elif [ "$SAID" = "not sent" ]; then
        DIGEST=""       # the same channels would refuse a failure alert too
        echo "ERROR: the digest never left the mini; its text is in logs/$LOG_NAME.log" >&2
    elif [ "$ALERT_RC" -eq 142 ]; then
        echo "ERROR: the alert was stopped after ${ALERT_TIMEOUT_S}s" >&2
        digest_failed hung
    else
        digest_failed crashed
    fi
fi
# Playwright's driver closes Chrome when the alert is killed, by force after
# 30 s; collect needs the same browser profile.
if [ "$ALERT_RC" -eq 142 ]; then run_child sleep "${SFFL_ALERT_GRACE_S:-35}"; fi

# WEEKLY DATA COLLECTION - after the digest has gone out, so it can never stop
# or delay it, and never on a dry run (a rehearsal's captures are not a
# week's record). `sffl collect` copies this run's pages, plus CBS's actual
# results for the week just played, into dated, never-overwritten folders in
# the local archive, on the Pi and in the private data repo, then commits and
# pushes that repo (Jeff's standing OK, 2026-10-19: that repo and these
# commits only). Results: Tuesday takes the week just played (first final
# numbers), Friday takes it again after CBS's stat corrections, Sunday none.
# Friday reads the week before the clamp: on the Friday after week 18 the
# computed week is 19, which the clamp turns into 18, and 18 minus 1 would
# take week 17 again. So once the computed week passes 18, Friday takes 18
# (board bc8b3b96; the runbook's end-of-season sweeps remain the backstop).
# A failure is printed, pushed as a short note (--notify) and makes this
# script exit non-zero, so launchd's status shows it; the alert's own
# failure, if any, wins the exit code.
COLLECT_RC=0
if [ -z "$DRY_RUN_FLAG" ]; then
    case "$KIND" in
        tuesday) RESULTS_WEEK="$WEEK" ;;
        friday)
            if [ "$RAW_WEEK" -gt 18 ]; then
                RESULTS_WEEK=18
            else
                RESULTS_WEEK=$((WEEK - 1))
            fi ;;
        *)       RESULTS_WEEK=0 ;;
    esac
    run_child "$PY" -I ops/run_module.py sffl.cli collect \
      --kind "$KIND" \
      --week "$WEEK" \
      --since "$RUN_START" \
      --results-week "$RESULTS_WEEK" \
      --alert-rc "$ALERT_RC" \
      --notify
    COLLECT_RC=$?
    if [ "$COLLECT_RC" -ne 0 ]; then
        if [ "$ALERT_RC" -eq 0 ]; then
            COLLECT_NOTE="the alert itself already ran"
        else
            COLLECT_NOTE="the alert had failed before it"
        fi
        echo "ERROR: weekly data collection failed (exit $COLLECT_RC); $COLLECT_NOTE" >&2
    fi
else
    echo "dry run: weekly data collection skipped"
fi

# The alert's own failure wins the exit code; collection's counts only when
# the alert succeeded.
RC="$ALERT_RC"
if [ "$RC" -eq 0 ]; then
    RC="$COLLECT_RC"
fi
# The EXIT trap (top) logs the "finished" line.
exit "$RC"
