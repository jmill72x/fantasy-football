"""The environment every child process that can reach an Xcode shim gets.

WHY (Ultron 12-03, board 434c0ddd). `/usr/bin/git` and `/usr/bin/python3`
are not git and Python: they are xcrun shims, and they pick the binary they
start from a per-user xcrun lookup cache that any process running as Jeff,
an agent included, can write. Under launchd the alert jobs reach both:
`sffl collect` runs `git` from PATH (only /usr/bin/git exists there), its
weekly commit and push included, and `sffl.notify.send_discord` runs the
Jarvis release `discord-post`, whose first line is `#!/usr/bin/python3`.
With `xcrun_nocache=1` in its environment a shim ignores that cache and
looks the tool up afresh.

The variable is set in three places, so it holds if any one is missing:
the job plists' EnvironmentVariables (ops/com.sffl.alert.*.plist), an
`export` near the top of ops/run_alert.sh, and here, on every git and
discord-post call sffl makes (`sffl.collect._git`, `send_discord`).
tests/test_xcrun_nocache.py checks all three.

The venv's own python (`.venv/bin/python3`) links straight to the Command
Line Tools binary, not to the shim, so the job's Python steps never went
through the cache; the export covers anything that does.
"""

import os

XCRUN_NOCACHE = "xcrun_nocache"


def child_env(base=None):
    """A copy of `base` (default: this process's environment) with
    `xcrun_nocache=1` set. Never changes `base` or `os.environ`."""
    env = dict(os.environ if base is None else base)
    env[XCRUN_NOCACHE] = "1"
    return env
