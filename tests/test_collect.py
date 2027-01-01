"""sffl collect: the weekly copy of CBS pages to the archive, Pi and data repo.

Everything runs against temp folders and a temp bare repo standing in for
jmill72x/fantasy-football-data. The Pi is a fake `runner` that records the
ssh/scp commands and answers like the Pi would; nothing here reaches the
network, CBS or the real data repo.
"""

import datetime
import os
import subprocess
import time

import pytest

from sffl import collect as col
from sffl.cli import _capture_keys, _parse_weeks, _stats_url, main
from test_offseason import _results

DAY = datetime.date(2026, 10, 20)


def _git(*args, cwd=None):
    return subprocess.run(["git"] + list(args), cwd=cwd, check=True,
                          capture_output=True, text=True).stdout.strip()


def _remote_main(bare):
    """The bare remote's main, named with --git-dir.

    Under `safe.bareRepository = explicit` (Jeff's ~/.gitconfig since 12-02)
    git refuses a bare repo it finds by walking up from the cwd, so
    `git rev-parse` with cwd=bare exits 128. Naming it with --git-dir is the
    explicit form the setting allows.
    """
    return _git("--git-dir", str(bare), "rev-parse", "main")


@pytest.fixture
def data_repo(tmp_path, monkeypatch):
    """A clone of a temp bare repo, on main, with a top-level manifest.

    Every git call in these tests, the collect code's included, runs with
    `safe.bareRepository = explicit` whatever the machine's own config says,
    so a call that leans on finding a bare repo implicitly fails everywhere,
    not only on a machine that happens to set it (12-03).
    """
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", "safe.bareRepository")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", "explicit")
    bare = tmp_path / "remote.git"
    _git("init", "-q", "--bare", "-b", "main", str(bare))
    repo = tmp_path / "data"
    _git("clone", "-q", str(bare), str(repo))
    _git("checkout", "-q", "-b", "main", cwd=repo)
    _git("config", "user.name", "Test", cwd=repo)
    _git("config", "user.email", "test@example.invalid", cwd=repo)
    (repo / "README.md").write_text("data\n")
    (repo / "MANIFEST.sha256").write_text(
        "%s  ./README.md\n" % col.sha256_file(str(repo / "README.md")))
    _git("add", ".", cwd=repo)
    _git("commit", "-q", "-m", "init", cwd=repo)
    _git("push", "-q", "-u", "origin", "main", cwd=repo)
    return repo, bare


@pytest.fixture
def captures(tmp_path):
    """data/captures as a Tuesday run leaves it: fresh pages plus one stale."""
    d = tmp_path / "captures"
    d.mkdir()
    since = time.time() - 60
    for name in ["roster.txt", "RB-WR-TE.txt", "tqb.txt", "K.txt",
                 "RB-WR-TE-ROS.txt", "TQB-ROS.txt", "K-ROS.txt",
                 "DST-ROS.txt", "injuries-tuesday.json"]:
        (d / name).write_text("page %s\n" % name * 50)
    stale = d / "DST.txt"
    stale.write_text("last week's DST page\n")
    old = since - 3600
    os.utime(str(stale), (old, old))
    (d / "probe.txt").write_text("not a capture key\n")
    return d, since


def _ok_runner(log):
    """A fake subprocess.run: real git, a Pi that accepts everything."""
    def run(argv, **kw):
        if argv[0] == "git":
            return subprocess.run(argv, **kw)
        log.append(argv)
        out = ""
        if argv[0] == "ssh" and "ls -d /srv" in argv[-1]:
            out = "/srv/dev-disk-by-uuid-x/Documents\n"
        elif argv[0] == "ssh" and "test -e" in argv[-1]:
            out = "NEW\n"
        return subprocess.CompletedProcess(argv, 0, out, "")
    return run


def test_fresh_files_keeps_only_this_runs_known_captures(captures):
    d, since = captures
    fresh, missing = col.fresh_files(str(d), _capture_keys("tuesday"), since)
    assert "DST.txt" in missing            # stale: written before the run
    assert "probe.txt" not in fresh        # not something the alert writes
    # Filed under the canonical name even though the disk says tqb.txt.
    assert "TQB.txt" in fresh and "roster.txt" in fresh
    assert "injuries-tuesday.json" in fresh
    assert len(fresh) == 9


def test_archive_unit_is_private_verified_and_never_overwritten(tmp_path,
                                                                 captures):
    d, since = captures
    fresh, _ = col.fresh_files(str(d), _capture_keys("tuesday"), since)
    arch = tmp_path / "archive"
    step, path = col.to_archive(fresh, "note\n", str(arch), 2026, 6,
                                "2026-10-20-tuesday")
    assert step.status == col.OK
    assert path == str(arch / "2026" / "cbs-weekly" / "wk06"
                       / "2026-10-20-tuesday")
    assert col.verify_manifest(path) is None
    assert oct(os.stat(path).st_mode & 0o777) == "0o700"
    assert oct(os.stat(os.path.join(path, "TQB.txt")).st_mode & 0o777) \
        == "0o600"
    assert sorted(os.listdir(path)) == sorted(
        list(fresh) + [col.NOTE, col.MANIFEST])

    # Same unit again, with different source bytes: left alone.
    (d / "roster.txt").write_text("CHANGED\n")
    step2, path2 = col.to_archive(fresh, "note\n", str(arch), 2026, 6,
                                  "2026-10-20-tuesday")
    assert step2.status == col.EXISTS and path2 == path
    assert "CHANGED" not in open(os.path.join(path, "roster.txt")).read()

    # A damaged existing unit is reported, not trusted or repaired.
    with open(os.path.join(path, "K.txt"), "a") as fh:
        fh.write("x")
    step3, path3 = col.to_archive(fresh, "note\n", str(arch), 2026, 6,
                                  "2026-10-20-tuesday")
    assert step3.status == col.FAILED and path3 is None
    assert "K.txt" in step3.detail


def test_end_to_end_cli_into_scratch_archive_and_bare_repo(
        tmp_path, captures, data_repo, monkeypatch, capsys):
    """The whole collect step, as run_alert.sh calls it, minus CBS and the Pi."""
    d, since = captures
    repo, bare = data_repo
    arch = tmp_path / "archive"
    for week in range(1, 6):            # what the earlier weeks' runs left
        unit = arch / ("2026/cbs-weekly/wk%02d/2026-10-19-backfill" % week)
        unit.mkdir(parents=True)
        for group, text in _results(week).items():
            (unit / ("results-%s.txt" % group)).write_text(text)

    def fake_capture(urls, out_dir, profile_dir):
        os.makedirs(out_dir, exist_ok=True)
        (name, url), = urls.items()
        p = os.path.join(out_dir, name + ".txt")
        with open(p, "w") as fh:
            fh.write(_results(6)[name[len("results-"):]])
        return {url: p}

    import sffl.capture
    monkeypatch.setattr(sffl.capture, "capture", fake_capture)
    argv = ["collect", "--kind", "tuesday", "--week", "6",
            "--since", str(since), "--results-week", "6",
            "--date", "2026-10-20", "--captures", str(d),
            "--archive", str(arch), "--data-repo", str(repo), "--no-pi"]
    assert main(argv) == 0
    out = capsys.readouterr().out
    assert "COLLECT FAILED" not in out
    assert "COLLECT OK push" in out

    # The Tuesday run of week 6 projects week 7 (cli._projection_week), so its
    # pages are filed under wk07; its results are the week just played, wk06.
    wk = repo / "2026" / "cbs" / "weekly" / "wk06"
    wk_pages = repo / "2026" / "cbs" / "weekly" / "wk07"
    assert sorted(os.listdir(str(wk))) == ["2026-10-20-results"]
    assert sorted(os.listdir(str(wk_pages))) == ["2026-10-20-tuesday"]
    res = sorted(os.listdir(str(wk / "2026-10-20-results")))
    assert res == sorted(["results-RB-WR-TE.txt", "results-TQB.txt",
                          "results-K.txt", "results-DST.txt",
                          col.NOTE, col.MANIFEST])
    note = (wk_pages / "2026-10-20-tuesday" / col.NOTE).read_text()
    assert "not_refreshed_this_run: DST.txt" in note

    # Pushed: the bare remote's main is the local main, one new commit, and
    # the commit touches only the two units and the manifest.
    assert _remote_main(bare) == _git("rev-parse", "HEAD", cwd=repo)
    msg = _git("log", "-1", "--format=%s", cwd=repo)
    assert msg.startswith("chore: automated: 2026 CBS pages")
    files = _git("show", "--name-only", "--format=", "HEAD", cwd=repo)
    assert all(f == "MANIFEST.sha256"
               or f.startswith(("2026/cbs/weekly/wk06/", "2026/cbs/weekly/wk07/"))
               for f in files.splitlines())

    # The repo manifest covers the new files, stays sorted, and checks out.
    man = (repo / "MANIFEST.sha256").read_text().splitlines()
    paths = [l.split("  ", 1)[1] for l in man]
    assert paths == sorted(paths)
    assert "./2026/cbs/weekly/wk07/2026-10-20-tuesday/roster.txt" in paths
    r = subprocess.run(["shasum", "-a", "256", "-c", "MANIFEST.sha256"],
                       cwd=str(repo), capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr

    # Running it again is a no-op that changes nothing and fails nothing.
    head = _git("rev-parse", "HEAD", cwd=repo)
    assert main(argv) == 0
    out = capsys.readouterr().out
    assert "COLLECT EXISTS archive" in out and "COLLECT EXISTS repo" in out
    assert _git("rev-parse", "HEAD", cwd=repo) == head


@pytest.mark.parametrize("old,new,name", [
    ("week1: 2026-09-09", 'week1: "2026-09-09"', "week1"),
    ("week1: 2026-09-09", "week1: 2026-09-09 13:00:00", "week1"),
    ("last_week: 17", "last_week: soon", "last_week"),
    ("trade_deadline: 2026-12-10", "trade_deadline: soon", "trade_deadline")])
def test_a_mistyped_league_file_costs_no_page(
        tmp_path, captures, monkeypatch, capsys, old, new, name):
    """Both units of a Tuesday are filed, the run is no failure, and the log
    says it every time. Without --notify nobody is told (board c2e043e5)."""
    d, since = captures
    text = open("leagues/sffl/2026.yaml").read()
    assert text.count(old) == 1
    (tmp_path / "league.yaml").write_text(text.replace(old, new))

    def cbs(urls, out_dir, profile_dir):
        os.makedirs(out_dir, exist_ok=True)
        (key, url), = urls.items()
        path = os.path.join(out_dir, key + ".txt")
        with open(path, "w") as fh:
            fh.write(_results(1)[key[len("results-"):]])
        return {url: path}

    def never(*_a, **_k):
        raise AssertionError("nobody asked for a note")

    monkeypatch.setattr("sffl.capture.capture", cbs)
    monkeypatch.setattr("sffl.notify.deliver", never)
    for _again in range(2):
        assert main(["collect", "--kind", "tuesday", "--week", "1",
                     "--since", str(since), "--results-week", "1",
                     "--date", "2026-09-15", "--captures", str(d),
                     "--league", str(tmp_path / "league.yaml"),
                     "--archive", str(tmp_path / "archive"),
                     "--no-repo", "--no-pi"]) == 0
        out, err = capsys.readouterr()
        assert "COLLECT DONE: 2 unit(s), no failures" in out
        assert "league.yaml: %s can't be read and counts" % name in err
    weeks = tmp_path / "archive" / "2026" / "cbs-weekly"
    assert os.listdir(str(weeks / "wk01")) == ["2026-09-15-results"]
    assert os.listdir(str(weeks / "wk02")) == ["2026-09-15-tuesday"]


def test_no_fresh_capture_collects_nothing_and_is_not_a_failure(
        tmp_path, captures, data_repo, capsys):
    d, _ = captures
    repo, _bare = data_repo
    head = _git("rev-parse", "HEAD", cwd=repo)
    rc = main(["collect", "--kind", "sunday", "--week", "7",
               "--since", str(time.time() + 3600), "--captures", str(d),
               "--archive", str(tmp_path / "a"), "--data-repo", str(repo),
               "--no-pi"])
    assert rc == 0
    assert "COLLECT SKIPPED capture" in capsys.readouterr().out
    assert not (tmp_path / "a").exists()
    assert _git("rev-parse", "HEAD", cwd=repo) == head


def test_pi_copy_commands_and_never_overwrite(tmp_path, captures):
    d, since = captures
    fresh, _ = col.fresh_files(str(d), _capture_keys("tuesday"), since)
    _, path = col.to_archive(fresh, "n\n", str(tmp_path / "a"), 2026, 6,
                             "2026-10-20-tuesday")
    log = []
    root = col.pi_root("jeff@pinas", _ok_runner(log))
    assert root == "/srv/dev-disk-by-uuid-x/Documents/fantasy-football-data"
    step = col.to_pi(path, "jeff@pinas", root, 2026, 6, "2026-10-20-tuesday",
                     _ok_runner(log))
    assert step.status == col.OK
    scp = [a for a in log if a[0] == "scp"]
    assert len(scp) == 1
    assert scp[0][-1] == ("jeff@pinas:" + root + "/2026/cbs-weekly/wk06/")
    assert "BatchMode=yes" in scp[0]
    assert "sha256sum -c" in log[-1][-1]

    # Already on the Pi: no scp, just the check.
    def exists_runner(argv, **kw):
        log.append(argv)
        out = "EXISTS\n" if "test -e" in argv[-1] else ""
        return subprocess.CompletedProcess(argv, 0, out, "")
    n = len([a for a in log if a[0] == "scp"])
    step = col.to_pi(path, "jeff@pinas", root, 2026, 6, "2026-10-20-tuesday",
                     exists_runner)
    assert step.status == col.EXISTS
    assert len([a for a in log if a[0] == "scp"]) == n


def test_pi_down_still_archives_and_commits(tmp_path, captures, data_repo):
    d, since = captures
    repo, bare = data_repo
    fresh, _ = col.fresh_files(str(d), _capture_keys("tuesday"), since)

    def pi_down(argv, **kw):
        if argv[0] == "git":
            return subprocess.run(argv, **kw)
        return subprocess.CompletedProcess(argv, 255, "",
                                           "ssh: connect: timed out")
    steps = col.collect_units(
        [(6, "2026-10-20-tuesday", fresh, "n\n")], str(tmp_path / "a"), 2026,
        repo=str(repo), pi_host="jeff@pinas", runner=pi_down)
    by = dict((s.where, s.status) for s in steps)
    assert by == {"archive": col.OK, "pi": col.FAILED, "repo": col.OK,
                  "commit": col.OK, "push": col.OK}
    assert "timed out" in col.failed(steps)[0].detail


def test_a_damaged_copy_names_its_backup_in_the_log_and_the_note(
        tmp_path, captures, data_repo, monkeypatch, capsys):
    d, since = captures
    repo, _bare = data_repo
    said = []
    monkeypatch.setattr("sffl.notify.deliver",
                        lambda _kind, _title, words, **_k: said.append(words))
    argv = ["collect", "--kind", "tuesday", "--week", "6", "--since",
            str(since), "--date", "2026-10-20", "--captures", str(d),
            "--archive", str(tmp_path / "a"), "--data-repo", str(repo),
            "--no-pi", "--notify"]
    assert main(argv) == 0 and said == []
    unit = tmp_path / "a/2026/cbs-weekly/wk07/2026-10-20-tuesday"
    (unit / "K.txt").write_text("damaged")
    assert main(argv) == 1
    assert "K.txt; good backup: the private repo\n" in capsys.readouterr().out
    assert said[0].endswith(
        "Nothing was overwritten. The Mac mini's own copy of week 7 is "
        "damaged; John puts it back from the private repo.")


def test_failed_push_is_reported_and_goes_out_with_the_next_run(
        tmp_path, captures, data_repo):
    d, since = captures
    repo, bare = data_repo
    fresh, _ = col.fresh_files(str(d), _capture_keys("tuesday"), since)
    good = _git("remote", "get-url", "origin", cwd=repo)
    _git("remote", "set-url", "origin", str(tmp_path / "nowhere.git"),
         cwd=repo)
    steps = col.collect_units(
        [(6, "2026-10-20-tuesday", fresh, "n\n")], str(tmp_path / "a"), 2026,
        repo=str(repo))
    assert [s.where for s in col.failed(steps)] == ["push"]
    local = _git("rev-parse", "HEAD", cwd=repo)

    _git("remote", "set-url", "origin", good, cwd=repo)
    steps = col.commit_and_push(str(repo), [], "unused")
    assert [(s.where, s.status) for s in steps] == [("push", col.OK)]
    assert _remote_main(bare) == local


def test_repo_off_main_is_refused_and_others_staged_work_stays_out(
        tmp_path, captures, data_repo):
    d, since = captures
    repo, _ = data_repo
    fresh, _ = col.fresh_files(str(d), _capture_keys("tuesday"), since)
    # Someone's own staged edit must not ride along in the job's commit.
    (repo / "README.md").write_text("edited by hand\n")
    _git("add", "README.md", cwd=repo)
    steps = col.collect_units(
        [(6, "2026-10-20-tuesday", fresh, "n\n")], str(tmp_path / "a"), 2026,
        repo=str(repo), push=False)
    assert not col.failed(steps)
    committed = _git("show", "--name-only", "--format=", "HEAD", cwd=repo)
    assert "README.md" not in committed.splitlines()
    assert "M  README.md" in subprocess.run(
        ["git", "status", "--porcelain"], cwd=str(repo), capture_output=True,
        text=True).stdout

    _git("checkout", "-q", "-b", "side", cwd=repo)
    steps = col.collect_units(
        [(7, "2026-10-23-friday", fresh, "n\n")], str(tmp_path / "a"), 2026,
        repo=str(repo), push=False)
    assert [s.where for s in col.failed(steps)] == ["repo"]
    assert not (repo / "2026" / "cbs" / "weekly" / "wk07").exists()


@pytest.mark.parametrize("told,discord_done,channels", [
    (True, True, []),                      # JarvisOS has it
    (False, True, ["ntfy"]),               # it asked for the ntfy
    (False, False, ["ntfy", "discord"]),   # it could not run
])
def test_a_failure_goes_to_jarvisos_first_and_exits_1(
        tmp_path, captures, monkeypatch, capsys, told, discord_done, channels):
    d, since = captures
    jobs, sent = [], []
    import sffl.notify

    def job_alert(kind, title, body, severity="warning", **kw):
        jobs.append((kind, title, body, severity))
        return sffl.notify.JobAlert(told, discord_done, None)

    monkeypatch.setattr(sffl.notify, "job_alert", job_alert)
    monkeypatch.setattr(sffl.notify, "topic_from_keychain", lambda: "t")
    monkeypatch.setattr(sffl.notify, "send",
                        lambda topic, title, body, **kw: sent.append(
                            ("ntfy", title, body)))
    monkeypatch.setattr(sffl.notify, "send_discord",
                        lambda title, body, **kw: sent.append(
                            ("discord", title, body)))
    # An archive path that can't be created: a file sits where a folder goes.
    blocker = tmp_path / "archive"
    blocker.write_text("not a folder")
    rc = main(["collect", "--kind", "tuesday", "--week", "6",
               "--since", str(since), "--captures", str(d),
               "--archive", str(blocker), "--no-repo", "--no-pi",
               "--alert-rc", "0", "--notify"])
    assert rc == 1
    assert "COLLECT FAILED archive" in capsys.readouterr().out
    (kind, title, body, severity), = jobs
    assert (kind, severity) == ("collect-failed", "info")
    assert body.startswith("The digest went out; copying")
    ntfy = sffl.notify.fallback_words("collect-failed", title)
    assert "FAILED" not in ntfy[0] and "archive" not in ntfy[1]
    assert sent == [(c,) + (ntfy if c == "ntfy" else (title, body))
                    for c in channels]


@pytest.mark.parametrize("extra,first", [
    (["--alert-rc", "1"],
     "The alert before this had a problem too (exit 1), so its digest may be "
     "short or missing. Copying this week's CBS pages did not fully work:"),
    ([], "Copying this week's CBS pages did not fully work:"),    # by hand
])
def test_the_note_never_claims_a_digest_that_may_not_have_gone_out(
        tmp_path, captures, monkeypatch, capsys, extra, first):
    d, since = captures
    bodies = []
    monkeypatch.setattr("sffl.notify.deliver",
                        lambda kind, title, body, **kw: bodies.append(body))
    blocker = tmp_path / "archive"
    blocker.write_text("not a folder")
    assert main(["collect", "--kind", "friday", "--week", "6",
                 "--since", str(since), "--captures", str(d),
                 "--archive", str(blocker), "--no-repo", "--no-pi",
                 "--notify"] + extra) == 1
    assert bodies[0].splitlines()[0] == first
    assert bodies[0].endswith("fills in only the missing copies.")
    printed = capsys.readouterr().out
    assert "went out" not in bodies[0] + printed
    assert "already ran" not in printed


def test_parse_weeks_and_stats_url():
    assert _parse_weeks("1-5") == [1, 2, 3, 4, 5]
    assert _parse_weeks("1,3") == [1, 3]
    assert _parse_weeks("") == []
    with pytest.raises(ValueError):
        _parse_weeks("0-2")
    url = _stats_url("RB-WR-TE", 6)
    assert "/all:RB:WR:TE/6:p/standard/stats?print_rows=9999" in url


def test_run_alert_collects_after_the_alert_and_never_on_a_dry_run():
    """Static check of ops/run_alert.sh's order (tests/test_run_alert.py runs
    the script itself, with every program stubbed)."""
    here = os.path.dirname(os.path.abspath(__file__))
    text = open(os.path.join(here, "..", "ops", "run_alert.sh")).read()
    alert = text.index("run_module.py sffl.cli alert")
    coll = text.index("run_module.py sffl.cli collect")
    assert alert < coll                                  # after the digest
    assert text.index("RUN_START=$(date +%s)") < text.index(
        'rm -f "$INJ" "$INJ.tmp"')                       # before any fetch
    guard = text.rindex('if [ -z "$DRY_RUN_FLAG" ]', 0, coll)
    assert text.index("ALERT_RC=$?") < guard             # alert rc kept
    # The alert's rc wins; collection's counts only when the alert passed
    # (the last line is `exit "$RC"` since the dated run lines, 11-11).
    tail = text[text.index('RC="$ALERT_RC"'):]
    assert 'RC="$COLLECT_RC"' in tail
    assert text.rstrip().endswith('exit "$RC"')


def test_fresh_icon_sidecars_go_with_their_pages_and_absent_ones_are_not_missing(
        tmp_path, captures, data_repo, capsys):
    """`--cbs-designations` writes `<page>.icons.json` beside each page; the
    collection keeps this run's, skips a stale one, and never lists a sidecar
    as not refreshed (a run without the flag writes none)."""
    d, since = captures
    repo, _bare = data_repo
    for name in ("roster.icons.json", "RB-WR-TE.icons.json"):
        (d / name).write_text('{"rows": {}}\n')
    stale = d / "DST.icons.json"
    stale.write_text('{"rows": {}}\n')
    old = since - 3600
    os.utime(str(stale), (old, old))
    rc = main(["collect", "--kind", "tuesday", "--week", "6",
               "--since", str(since), "--date", "2026-10-20",
               "--captures", str(d), "--archive", str(tmp_path / "a"),
               "--data-repo", str(repo), "--no-pi"])
    assert rc == 0, capsys.readouterr().out
    unit = repo / "2026" / "cbs" / "weekly" / "wk07" / "2026-10-20-tuesday"
    names = set(os.listdir(str(unit)))
    assert {"roster.icons.json", "RB-WR-TE.icons.json"} <= names
    assert "DST.icons.json" not in names
    note = (unit / col.NOTE).read_text()
    assert "icons" not in note


# ------------------------------- a hand-made MANIFEST line (board b7413110)
#
# `git commit -- MANIFEST.sha256` commits the whole file as it is on disk, so a
# line someone added by hand (staged or not) would ride along in the job's
# commit. The job commits the manifest only when it is HEAD's plus this run's
# own units, and otherwise stops and says so.

def _hand_line(repo):
    return "%s  ./notes/by-hand.txt" % ("0" * 64)


@pytest.mark.parametrize("stage", [True, False])
def test_a_hand_made_manifest_line_is_never_committed(
        tmp_path, captures, data_repo, stage):
    d, since = captures
    repo, bare = data_repo
    fresh, _ = col.fresh_files(str(d), _capture_keys("tuesday"), since)
    head = _git("rev-parse", "HEAD", cwd=repo)
    man = repo / "MANIFEST.sha256"
    man.write_text(man.read_text() + _hand_line(repo) + "\n")
    if stage:
        _git("add", "MANIFEST.sha256", cwd=repo)
    steps = col.collect_units(
        [(6, "2026-10-20-tuesday", fresh, "n\n")], str(tmp_path / "a"), 2026,
        repo=str(repo))
    bad = col.failed(steps)
    assert [s.where for s in bad] == ["commit"]
    assert "MANIFEST.sha256" in bad[0].detail and "nothing committed" in bad[0].detail
    assert "0" * 64 not in bad[0].detail          # names no line content
    assert _git("rev-parse", "HEAD", cwd=repo) == head
    assert _remote_main(bare) == head
    # The hand line is left where it was: on disk, and staged if it was.
    assert _hand_line(repo) in man.read_text()
    staged = _git("show", ":MANIFEST.sha256", cwd=repo)
    assert (_hand_line(repo) in staged) is stage


def test_after_the_hand_edit_is_undone_the_next_run_commits_the_unit(
        tmp_path, captures, data_repo):
    d, since = captures
    repo, bare = data_repo
    fresh, _ = col.fresh_files(str(d), _capture_keys("tuesday"), since)
    man = repo / "MANIFEST.sha256"
    man.write_text(man.read_text() + _hand_line(repo) + "\n")
    _git("add", "MANIFEST.sha256", cwd=repo)
    unit = [(6, "2026-10-20-tuesday", fresh, "n\n")]
    steps = col.collect_units(unit, str(tmp_path / "a"), 2026, repo=str(repo))
    assert [s.where for s in col.failed(steps)] == ["commit"]
    # The person undoes their edit the blunt way, which also drops the job's
    # own lines from the working file...
    # (the runbook's command: docs/operations/in-season-alerting.md)
    _git("checkout", "HEAD", "--", "MANIFEST.sha256", cwd=repo)
    # ...and the next run still commits the unit with its manifest lines.
    steps = col.collect_units(unit, str(tmp_path / "a"), 2026, repo=str(repo))
    assert not col.failed(steps)
    committed = _git("show", "--name-only", "--format=", "HEAD", cwd=repo)
    assert "MANIFEST.sha256" in committed.splitlines()
    assert any("wk06/2026-10-20-tuesday/" in f for f in committed.splitlines())
    r = subprocess.run(["shasum", "-a", "256", "-c", "MANIFEST.sha256"],
                       cwd=str(repo), capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    assert _hand_line(repo) not in man.read_text()


# -------------------------------- a committed unit is never re-blessed (11-12)
#
# On the EXISTS path a unit already in the data repo was re-hashed from disk,
# so a hand edit inside it (with its own MANIFEST.sha256 fixed up to match)
# went into the job's commit with a matching top-level hash. A unit in HEAD
# whose files differ from HEAD is refused, and nothing is committed.

@pytest.mark.parametrize("edit", ["change", "add"])
def test_a_hand_edit_inside_a_committed_unit_is_refused(
        tmp_path, captures, data_repo, edit):
    d, since = captures
    repo, bare = data_repo
    fresh, _ = col.fresh_files(str(d), _capture_keys("tuesday"), since)
    unit = [(6, "2026-10-20-tuesday", fresh, "n\n")]
    steps = col.collect_units(unit, str(tmp_path / "a"), 2026, repo=str(repo))
    assert not col.failed(steps)
    head = _git("rev-parse", "HEAD", cwd=repo)
    folder = repo / "2026" / "cbs" / "weekly" / "wk06" / "2026-10-20-tuesday"
    if edit == "change":
        (folder / "roster.txt").write_text("HAND-EDITED-ROW\n")
    else:
        (folder / "extra.txt").write_text("HAND-EDITED-ROW\n")
    col.write_manifest(str(folder))          # the unit's own check now passes
    assert col.verify_manifest(str(folder)) is None
    steps = col.collect_units(unit, str(tmp_path / "a"), 2026, repo=str(repo))
    bad = col.failed(steps)
    assert [s.where for s in bad] == ["repo"]
    assert "differ from HEAD" in bad[0].detail
    assert "HAND-EDITED-ROW" not in bad[0].detail  # names no content
    assert _git("rev-parse", "HEAD", cwd=repo) == head
    assert _remote_main(bare) == head
    # The top-level manifest was not touched.
    assert _git("status", "--porcelain", "--", "MANIFEST.sha256",
                cwd=repo) == ""


# ------------------------------ a malformed MANIFEST line is a refusal (11-12)

@pytest.mark.parametrize("where", ["disk", "head"])
def test_a_malformed_manifest_line_is_a_clean_refusal(
        tmp_path, captures, data_repo, where):
    d, since = captures
    repo, bare = data_repo
    fresh, _ = col.fresh_files(str(d), _capture_keys("tuesday"), since)
    man = repo / "MANIFEST.sha256"
    man.write_text(man.read_text() + "not-a-manifest-line\n")
    if where == "head":
        _git("commit", "-q", "-am", "bad line", cwd=repo)
    head = _git("rev-parse", "HEAD", cwd=repo)
    steps = col.collect_units(
        [(6, "2026-10-20-tuesday", fresh, "n\n")], str(tmp_path / "a"), 2026,
        repo=str(repo), push=False)
    bad = col.failed(steps)
    assert bad, steps
    assert all("MANIFEST.sha256" in s.detail and "malformed" in s.detail
               for s in bad)
    assert "not-a-manifest-line" not in " ".join(s.detail for s in bad)
    assert _git("rev-parse", "HEAD", cwd=repo) == head


def test_manifest_entries_rejects_a_line_without_the_double_space():
    with pytest.raises(ValueError) as e:
        col._manifest_entries("%s  ./a\nno-separator\n" % ("0" * 64))
    assert "line 2" in str(e.value) and "no-separator" not in str(e.value)


# ------------------------ a git call that fails on the EXISTS path (11-21)
#
# Board 6ef63374 (Ultron 11-12): the EXISTS path read only stdout, so a failed
# `ls-tree` (no output) counted a committed unit as never committed and handed
# a hand edit on to the commit. Each git call there that decides what gets
# committed now refuses on a non-zero exit.

def _failing_runner(subcommand, nth=1):
    """Real git, except the `nth` call to `git <subcommand>` exits 128."""
    seen = {"n": 0}

    def run(argv, **kw):
        if argv[0] == "git" and argv[3] == subcommand:
            seen["n"] += 1
            if seen["n"] == nth:
                return subprocess.CompletedProcess(argv, 128, "",
                                                   "fatal: HAND-EDITED-ROW")
        return subprocess.run(argv, **kw)
    return run


@pytest.mark.parametrize("subcommand,nth", [("ls-tree", 1), ("status", 1),
                                            ("status", 2)])
def test_a_failed_git_call_on_the_exists_path_is_a_refusal(
        tmp_path, captures, data_repo, subcommand, nth):
    d, since = captures
    repo, bare = data_repo
    fresh, _ = col.fresh_files(str(d), _capture_keys("tuesday"), since)
    unit = [(6, "2026-10-20-tuesday", fresh, "n\n")]
    steps = col.collect_units(unit, str(tmp_path / "a"), 2026, repo=str(repo))
    assert not col.failed(steps)
    head = _git("rev-parse", "HEAD", cwd=repo)
    folder = repo / "2026" / "cbs" / "weekly" / "wk06" / "2026-10-20-tuesday"
    (folder / "roster.txt").write_text("HAND-EDITED-ROW\n")
    col.write_manifest(str(folder))
    steps = col.collect_units(unit, str(tmp_path / "a"), 2026, repo=str(repo),
                              runner=_failing_runner(subcommand, nth))
    bad = col.failed(steps)
    assert [s.where for s in bad] == ["repo"]
    assert "git %s failed (exit 128)" % subcommand in bad[0].detail
    assert "HAND-EDITED-ROW" not in bad[0].detail  # git's stderr is not quoted
    assert _git("rev-parse", "HEAD", cwd=repo) == head
    assert _remote_main(bare) == head
    assert _git("status", "--porcelain", "--", "MANIFEST.sha256",
                cwd=repo) == ""
