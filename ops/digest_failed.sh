#!/bin/bash
# The last resort: tell Jeff that a digest failed and nothing was sent.
#
#   ops/digest_failed.sh tuesday|friday|sunday crashed|hung|unsure [WEEKDAY]
#
# run_alert.sh calls it at most once a run, and run_gameday.sh when it cannot
# tell whether a digest is due. WEEKDAY names a game day's extra digest.
# NEVER RUN IT TO TRY IT OUT: it sends a real alert.
#
# Two ways, because the thing that broke the digest may have broken the first:
#   1. sffl.last_resort: JarvisOS, then ntfy, then Discord, like any digest.
#   2. If no channel took that, or it could not run at all (a broken module, a
#      broken venv): the Jarvis command alone, with one fixed sentence.
# Each is killed at its own limit, so this can never hold the job. The
# words are fixed: never an error's text, a page's or an address.
set -uo pipefail
export xcrun_nocache=1

KIND="${1:?usage: digest_failed.sh KIND WHY [WEEKDAY]}"
WHY="${2:?usage: digest_failed.sh KIND WHY [WEEKDAY]}"
GAME_DAY_FLAG=""
case "${3:-}" in
    Wednesday|Thursday|Friday|Saturday) GAME_DAY_FLAG="--game-day $3" ;;
esac

cd "$(dirname "$0")/.." || exit 1
PY=./.venv/bin/python

# macOS has no `timeout`: the alarm survives the exec and kills the program.
bounded() {
    /usr/bin/perl -e 'alarm shift @ARGV; exec @ARGV or die "exec: $!\n"' "$@"
}

# $GAME_DAY_FLAG is unquoted on purpose: empty contributes no word.
bounded "${SFFL_LAST_RESORT_TIMEOUT_S:-240}" \
    "$PY" -I ops/run_module.py sffl.last_resort \
    --kind "$KIND" --why "$WHY" $GAME_DAY_FLAG
RC=$?
if [ "$RC" -eq 0 ]; then exit 0; fi
echo "WARN: the failure alert did not go out that way (exit $RC); trying the Jarvis command alone" >&2

# By its place beside this repo, not from $HOME: a copy of the scripts in a
# test's folder finds nothing there, so no test can send a real alert.
# Its exit 1 means "send your own ntfy", which was tried above; the answer it
# prints for the log is in fixed words.
printf '%s\n' "A fantasy digest failed, so nothing checked your lineup. Don't go by an older digest: check your lineup on CBS before the next kickoff." \
    | bounded "${SFFL_LAST_RESORT_TIMEOUT_S:-120}" \
        ../.worktrees/jarvis-release/bin/job-alert \
        --channel john-madden --kind digest-failed \
        --title "SFFL: digest failed" --severity critical
echo "The Jarvis command alone: exit $?"
exit 1
