"""Every scheduled job rests after the season, and the runbook says when.

The table still named three jobs after there were five (2026-12-25). A job
that `sffl.offseason` doesn't know keeps alerting Jeff all off-season.
"""

import glob
import os
import plistlib
import re

from sffl import offseason

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
RUNBOOK = os.path.join(ROOT, "docs", "operations", "preseason-runbook.md")


def test_the_rest_table_lists_every_job_in_ops():
    shipped = {}
    for path in glob.glob(os.path.join(ROOT, "ops", "*.plist")):
        with open(path, "rb") as fh:
            plist = plistlib.load(fh)
        words = plist["ProgramArguments"]
        # run_gameday.sh's two modes, or run_alert.sh's kind of digest.
        shipped[plist["Label"]] = ("gameday" if words[-1] == "digest"
                                   else words[-1])
    assert shipped, "no job files found in ops/"

    with open(RUNBOOK, encoding="utf-8") as fh:
        section = fh.read().split("\n### The jobs rest by themselves\n", 1)[1]
    section = re.split(r"\n##+ ", section, maxsplit=1)[0]
    # A table row: | 1 | `com.sffl.gameday` | `gameday` | ...
    listed = re.findall(r"^\| \d+ \| `([^`]+)` \| `([^`]+)` \|", section, re.M)
    assert dict(listed) == shipped, (
        "docs/operations/preseason-runbook.md, 'The jobs rest by themselves', "
        "must have one row for each ops/*.plist")
    assert sorted(shipped.values()) == sorted(offseason.JOBS)
