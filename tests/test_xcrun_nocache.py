"""Every way the alert jobs reach an xcrun shim carries xcrun_nocache=1.

/usr/bin/git and /usr/bin/python3 are xcrun shims: they pick the binary they
start from a per-user lookup cache that an agent running as Jeff can write
(Ultron 12-03, board 434c0ddd). With xcrun_nocache=1 they ignore it. The
jobs reach the shims through `sffl collect` (git, commit and push included)
and `sffl.notify.send_discord` (discord-post is `#!/usr/bin/python3`), so
the variable is set three times over, and each is pinned here:

- the plists' EnvironmentVariables (ops/com.sffl.alert.*.plist);
- an `export` in ops/run_alert.sh, run for real with every child stubbed;
- sffl's own git, job-alert and discord-post calls (`sffl.shims.child_env`), which
  hold even under a plist that was never reinstalled.
"""

import os
import plistlib
import stat
import shutil
import subprocess

import pytest

from sffl import collect as col
from sffl import notify
from sffl import shims

HERE = os.path.dirname(os.path.abspath(__file__))
OPS = os.path.join(HERE, "..", "ops")
KINDS = ("tuesday", "friday", "sunday")


@pytest.fixture(autouse=True)
def _no_inherited_flag(monkeypatch):
    # The suite may itself run under a job or shell that sets it; every test
    # here must prove sffl sets it, not that it leaked in.
    monkeypatch.delenv(shims.XCRUN_NOCACHE, raising=False)


@pytest.mark.parametrize("kind", KINDS)
def test_each_plist_sets_xcrun_nocache(kind):
    path = os.path.join(OPS, "com.sffl.alert.%s.plist" % kind)
    with open(path, "rb") as fh:
        job = plistlib.load(fh)
    assert job["Label"] == "com.sffl.alert.%s" % kind
    assert job.get("EnvironmentVariables") == {"xcrun_nocache": "1"}
    # The rest of the job is what it was: same entry script and kind.
    assert job["ProgramArguments"] == [
        "/Users/jeff/Projects/fantasy-football/ops/run_alert.sh", kind]


def test_child_env_copies_and_sets_without_touching_the_original():
    base = {"PATH": "/usr/bin:/bin", "GIT_TERMINAL_PROMPT": "0"}
    env = shims.child_env(base)
    assert env == dict(base, xcrun_nocache="1")
    assert "xcrun_nocache" not in base
    assert shims.child_env()["xcrun_nocache"] == "1"
    assert "xcrun_nocache" not in os.environ


class _Recorder(object):
    """A fake subprocess.run: records argv and env, answers like git would."""

    def __init__(self, ahead="1"):
        self.calls = []
        self.ahead = ahead

    def __call__(self, argv, **kw):
        self.calls.append((argv, kw.get("env")))
        out = ""
        if "rev-list" in argv:
            out = self.ahead + "\n"
        elif "rev-parse" in argv:
            out = "abc1234\n"
        return subprocess.CompletedProcess(argv, 0, out, "")


def test_every_git_call_in_collect_carries_the_flag(tmp_path):
    rec = _Recorder()
    steps = col.commit_and_push(str(tmp_path), ["2026/w14/unit/x.txt"],
                                "collect: test", push=True, runner=rec)
    assert [s.status for s in steps] == [col.OK, col.OK], steps
    subcommands = [argv[3] for argv, _ in rec.calls]
    assert subcommands == ["add", "commit", "rev-parse", "rev-list", "push"]
    for argv, env in rec.calls:
        assert argv[0] == "git"
        assert env is not None and env.get("xcrun_nocache") == "1", argv
    # The push keeps its own settings alongside the flag.
    push_env = rec.calls[-1][1]
    assert push_env["GIT_TERMINAL_PROMPT"] == "0"
    assert push_env["GIT_SSH_COMMAND"].startswith("ssh ")
    # The rest of the environment still reaches git (HOME, PATH, and the
    # tests' GIT_CONFIG_* pins).
    assert push_env.get("PATH") == os.environ.get("PATH")
    assert "xcrun_nocache" not in os.environ


@pytest.mark.parametrize("dry_run", [False, True])
def test_discord_post_runs_with_the_flag(dry_run):
    calls = []

    def runner(argv, **kw):
        calls.append(kw)
        return subprocess.CompletedProcess(argv, 0)

    notify.send_discord("SFFL Friday", "the digest", dry_run=dry_run,
                        runner=runner, poster="/nonexistent/discord-post")
    assert len(calls) == 1
    env = calls[0].get("env")
    assert env is not None and env.get("xcrun_nocache") == "1"
    assert env.get("PATH") == os.environ.get("PATH")
    assert "xcrun_nocache" not in os.environ


def test_job_alert_runs_with_the_flag():
    calls = []

    def runner(argv, **kw):
        calls.append(kw)
        return subprocess.CompletedProcess(argv, 0, b"")

    notify.job_alert("friday", "SFFL Friday", "the digest", runner=runner)
    (kw,) = calls
    assert kw["env"].get("xcrun_nocache") == "1"
    assert kw["env"].get("PATH") == os.environ.get("PATH")


# --- ops/run_alert.sh, run for real ----------------------------------------

# Every python call logs its sffl subcommand (or "-c") and the flag it saw.
_PY_STUB = r"""#!/bin/bash
if [ "$2" = "-c" ]; then
  echo "py -c ${xcrun_nocache-unset}" >> "$STUB_LOG"; echo 8; exit 0
fi
echo "py $4 ${xcrun_nocache-unset}" >> "$STUB_LOG"
exit 0
"""


def test_run_alert_exports_the_flag_to_every_step(tmp_path):
    root = tmp_path / "repo"
    (root / "ops").mkdir(parents=True)
    (root / ".venv" / "bin").mkdir(parents=True)
    shutil.copy(os.path.join(OPS, "run_alert.sh"),
                str(root / "ops" / "run_alert.sh"))
    py = root / ".venv" / "bin" / "python"
    py.write_text(_PY_STUB)
    os.chmod(str(py), os.stat(str(py)).st_mode | stat.S_IXUSR)
    log = tmp_path / "stub.log"
    env = dict(os.environ)
    for k in ("SFFL_INJURY_FEED", "SFFL_CBS_DESIGNATIONS", "DRY_RUN",
              "SFFL_INJURY_FETCH_TIMEOUT_S", shims.XCRUN_NOCACHE):
        env.pop(k, None)
    env.update(STUB_LOG=str(log),
               CLAUDE_BIN="/nonexistent/claude-must-not-run")
    r = subprocess.run(["/bin/bash", str(root / "ops" / "run_alert.sh"),
                        "friday"], env=env, capture_output=True, text=True,
                       timeout=60)
    assert r.returncode == 0, r.stderr
    lines = log.read_text().splitlines()
    steps = [l.split()[1] for l in lines]
    # The week computation, the injury fetch, the alert and collect: all four
    # kinds of step the job runs saw the flag.
    for step in ("-c", "injuries-fetch", "alert", "collect"):
        assert step in steps, (step, lines, r.stderr)
    assert all(l.split()[-1] == "1" for l in lines), lines
