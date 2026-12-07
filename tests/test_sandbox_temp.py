"""The ops scripts keep their temp files under $TMPDIR, so they run in a sandbox.

The 2026-12-06 sandbox trial: on macOS 27, `mktemp -t X` and `mktemp -d` with
no template ignore $TMPDIR and use the per-user temp folder, which the
sandbox refuses, so ops/fetch_injuries.sh failed four tests there. Every
mktemp in ops/ now takes a full template under $TMPDIR (falling back to /tmp
only when it is unset), and nothing writes to a fixed /tmp path.
"""
import os
import re
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
OPS = REPO / "ops"
FETCH = OPS / "fetch_injuries.sh"
LINT = OPS / "lint_run_alert.sh"
FIXTURE = REPO / "tests" / "fixtures" / "injury_stream.jsonl"

# The template spelling the scripts use: TMP_ROOT="${TMPDIR:-/tmp}", then
# mktemp "${TMP_ROOT%/}/name.XXXXXX" (with -d in front for a folder).
GOOD_MKTEMP = re.compile(r'mktemp (-d )?"\$\{TMP_ROOT%/\}/[A-Za-z0-9_.-]+\.XXXXXX"')
TMP_ROOT_LINE = 'TMP_ROOT="${TMPDIR:-/tmp}"'


def _code_lines(path):
    for n, line in enumerate(path.read_text().splitlines(), 1):
        if line.lstrip().startswith("#"):
            continue
        yield n, line


def test_every_ops_mktemp_takes_a_full_template_under_tmpdir():
    scripts = sorted(OPS.glob("*.sh"))
    assert FETCH in scripts and LINT in scripts
    bad = []
    for script in scripts:
        for n, line in _code_lines(script):
            calls = len(re.findall(r"\bmktemp\b", line))
            if calls and len(GOOD_MKTEMP.findall(line)) != calls:
                bad.append("%s:%d: %s" % (script.name, n, line.strip()))
    assert bad == [], "mktemp without a full $TMPDIR template:\n" + "\n".join(bad)


def test_no_ops_script_writes_to_a_fixed_tmp_path():
    bad = []
    for script in sorted(OPS.glob("*.sh")):
        for n, line in _code_lines(script):
            rest = line.replace(TMP_ROOT_LINE, "")
            if re.search(r"/tmp\b", rest):
                bad.append("%s:%d: %s" % (script.name, n, line.strip()))
    assert bad == [], "fixed /tmp path in an ops script:\n" + "\n".join(bad)


def _tmpdir(tmp_path):
    t = tmp_path / "tmpdir"
    t.mkdir()
    # macOS sets TMPDIR with a trailing slash; the scripts must cope with it.
    return t, str(t) + "/"


def test_fetch_injuries_stream_lives_in_tmpdir_and_is_removed(tmp_path):
    t, tmpdir = _tmpdir(tmp_path)
    listing = tmp_path / "listing.txt"
    stub = tmp_path / "claude-stub"
    stub.write_text('#!/bin/bash\nls "$TMPDIR" > "%s"\ncat "%s"\n' % (listing, FIXTURE))
    stub.chmod(0o755)
    out = tmp_path / "injuries.json"
    env = dict(os.environ, CLAUDE_BIN=str(stub), TMPDIR=tmpdir)
    proc = subprocess.run(["/bin/bash", str(FETCH), str(out)], cwd=str(tmp_path),
                          env=env, capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0, proc.stderr
    assert out.exists()
    names = listing.read_text().split()
    assert len(names) == 1 and re.fullmatch(r"sffl-injuries\.[A-Za-z0-9]{6}", names[0]), names
    assert list(t.iterdir()) == []


def test_lint_run_alert_uses_tmpdir_and_leaves_nothing(tmp_path):
    t, tmpdir = _tmpdir(tmp_path)
    env = dict(os.environ, TMPDIR=tmpdir)
    proc = subprocess.run(["/bin/bash", str(LINT)], env=env, capture_output=True,
                          text=True, timeout=60)
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.startswith("OK: run_alert.sh")
    assert list(t.iterdir()) == []
