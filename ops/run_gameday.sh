#!/bin/bash
# launchd entry point for the two checks around the alerts (board 16e1b6e7).
# One argument:
#
#   login    every day at 09:00: is CBS still signed in? One page read; Jeff
#            gets one alert when it isn't (`sffl login-check`). In January it
#            then takes the season's last numbers, once per sweep in the league
#            profile (`sffl sweep`). On every other day that does nothing.
#   digest   Wednesday to Saturday at 11:45, 15:15 and 18:45: is an extra
#            digest due now, one per kickoff window? The answer comes from the
#            last saved team page, offline (`sffl kickoffs --due`), and is no
#            on most days. When it is yes, this becomes `run_alert.sh sunday`
#            under today's name.
#
# Optional second argument --dry-run: the same decision, nothing sent. The
# times live in src/sffl/gameday.py (SLOTS) and in the LaunchAgent; they must
# agree. No `set -e`, like run_alert.sh: every exit code is read below.
set -uo pipefail

# As in run_alert.sh: xcrun shims ignore their rewritable lookup cache.
export xcrun_nocache=1

MODE="${1:?usage: run_gameday.sh login|digest [--dry-run]}"
DRY_RUN_FLAG=""
if [ "${2:-}" = "--dry-run" ]; then DRY_RUN_FLAG="--dry-run"; fi

cd "$(dirname "$0")/.." || exit 1
mkdir -p logs data/captures
PY=./.venv/bin/python

run_stamp() {
    local line="=== run_gameday $MODE $1 $(date '+%Y-%m-%d %H:%M:%S %Z') ==="
    echo "$line"
    echo "$line" >&2
}

run_stamp started

# After the season both rest by themselves; only 10 means "rest" (see the same
# step in run_alert.sh). $DRY_RUN_FLAG is unquoted on purpose, here and below:
# empty contributes no word.
JOB="$MODE"
if [ "$MODE" = "digest" ]; then JOB="gameday"; fi
"$PY" -I ops/run_module.py sffl.cli rest --job "$JOB" $DRY_RUN_FLAG
if [ $? -eq 10 ]; then
    run_stamp "finished, exit 0"
    exit 0
fi

case "$MODE" in
    login)
        "$PY" -I ops/run_module.py sffl.cli login-check $DRY_RUN_FLAG
        RC=$?
        # The alarm run_alert.sh's injury fetch uses: a hung page must not hold
        # Chrome's profile until the 16:45 job. It kills Python (exit 142), and
        # Playwright's driver then closes Chrome, by force after 30 s. The
        # wait is for that: launchd ends whatever is left when this exits.
        /usr/bin/perl -e 'alarm shift @ARGV; exec @ARGV or die "exec: $!\n"' \
            "${SFFL_SWEEP_TIMEOUT_S:-10800}" \
            "$PY" -I ops/run_module.py sffl.cli sweep --check-rc "$RC" $DRY_RUN_FLAG
        SWEEP_RC=$?
        if [ "$SWEEP_RC" -eq 142 ]; then
            echo "ERROR: the sweep ran too long and was killed" >&2
            sleep "${SFFL_SWEEP_GRACE_S:-35}"
            "$PY" -I ops/run_module.py sffl.cli sweep --stopped $DRY_RUN_FLAG
            SWEEP_RC=$?
        fi
        # The check's own answer wins the exit code.
        if [ "$RC" -eq 0 ]; then RC="$SWEEP_RC"; fi ;;
    digest)
        "$PY" -I ops/run_module.py sffl.cli kickoffs --due
        RC=$?
        if [ "$RC" -eq 10 ]; then
            echo "The extra digest is due: starting run_alert.sh"
            export SFFL_GAME_DAY="$(LC_ALL=C date +%A)"
            exec /bin/bash ops/run_alert.sh sunday $DRY_RUN_FLAG
        fi
        # 0 is "not due" and 4 "no team page of this week", which a digest or
        # the 09:00 check that could not read CBS has left. Anything else is a
        # crash, so a digest may be missing: say so.
        if [ "$RC" -ne 0 ] && [ "$RC" -ne 4 ] && [ -z "$DRY_RUN_FLAG" ]; then
            /bin/bash ops/digest_failed.sh sunday unsure "$(LC_ALL=C date +%A)"
        fi ;;
    *)
        echo "ERROR: unknown mode '$MODE'; use login or digest" >&2
        RC=2 ;;
esac
run_stamp "finished, exit $RC"
exit "$RC"
