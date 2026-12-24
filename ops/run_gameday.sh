#!/bin/bash
# launchd entry point for the two checks around the alerts (board 16e1b6e7).
# One argument:
#
#   login    every day at 09:00: is CBS still signed in? One page read; Jeff
#            gets one alert when it isn't (`sffl login-check`).
#   digest   Wednesday to Saturday at 11:45, 15:15 and 18:45: is today's extra
#            digest due now? The answer comes from the last saved team page,
#            offline (`sffl kickoffs --due`), and is no on most days. When it
#            is yes, this becomes `run_alert.sh sunday` under today's name.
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
case "$MODE" in
    login)
        # Unquoted on purpose: empty contributes no word (see run_alert.sh).
        "$PY" -I ops/run_module.py sffl.cli login-check $DRY_RUN_FLAG
        RC=$? ;;
    digest)
        "$PY" -I ops/run_module.py sffl.cli kickoffs --due
        RC=$?
        if [ "$RC" -eq 10 ]; then
            echo "The extra digest is due: starting run_alert.sh"
            export SFFL_GAME_DAY="$(LC_ALL=C date +%A)"
            exec /bin/bash ops/run_alert.sh sunday $DRY_RUN_FLAG
        fi ;;
    *)
        echo "ERROR: unknown mode '$MODE'; use login or digest" >&2
        RC=2 ;;
esac
run_stamp "finished, exit $RC"
exit "$RC"
