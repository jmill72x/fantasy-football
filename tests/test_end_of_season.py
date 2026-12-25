"""Every scheduled job has a row in the runbook's switch-off table.

It still named three after there were five (2026-12-25). A job it misses keeps
alerting Jeff all off-season.
"""

import glob
import os
import plistlib
import re

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
RUNBOOK = os.path.join(ROOT, "docs", "operations", "preseason-runbook.md")


def test_the_switch_off_table_lists_every_job_in_ops():
    shipped = []
    for path in glob.glob(os.path.join(ROOT, "ops", "*.plist")):
        with open(path, "rb") as fh:
            shipped.append(plistlib.load(fh)["Label"])
    assert shipped, "no job files found in ops/"

    with open(RUNBOOK, encoding="utf-8") as fh:
        section = fh.read().split("\n### Switching the jobs off\n", 1)[1]
    section = re.split(r"\n##+ ", section, maxsplit=1)[0]
    # A table row: | 1 | `com.sffl.gameday` | ...
    listed = re.findall(r"^\| \d+ \| `([^`]+)` \|", section, re.M)
    assert sorted(listed) == sorted(shipped), (
        "docs/operations/preseason-runbook.md, 'Switching the jobs off', must "
        "have one row for each ops/*.plist")
