import os

import pytest

from sffl.cli import main


def _args(tmp_path, **over):
    out = over.pop("out", str(tmp_path / "2026.yaml"))
    argv = ["fit-market",
            "--source", "sources/draftsharks.yaml",
            "--file", over.pop("file", "tests/fixtures/draftsharks_market_fit_sample.csv"),
            "--year", str(over.pop("year", 2026)),
            "--prices", over.pop("prices", "tests/fixtures/prices_market_fit_sample.csv"),
            "--tqb-starters", over.pop("tqb", "identity/tqb-2026-starters.yaml"),
            "--out", out]
    for k, v in over.items():
        argv += ["--" + k.replace("_", "-"), str(v)]
    return argv, out


def test_a_year_matched_fit_writes_a_usable_model(tmp_path):
    from sffl.market_model import load
    argv, out = _args(tmp_path)
    assert main(argv) == 0
    m = load(out)
    assert m.season == 2026
    assert m.curve[1] > 0
    assert m.policy in ("starter", "draftable")
    assert m.evidence["observations"] > 0
    assert m.evidence["projections_year"] == 2026


def test_the_model_records_which_prices_and_projections_it_saw(tmp_path):
    # The failure this split exists to prevent was invisible for want of a
    # record of what was fitted against what.
    from sffl.market_model import load
    argv, out = _args(tmp_path)
    main(argv)
    ev = load(out).evidence
    assert "prices_market_fit_sample.csv" in ev["prices_file"]
    assert ev["tqb_starters"].endswith("tqb-2026-starters.yaml")


def test_the_model_records_the_team_qb_miss_beside_its_curve(tmp_path):
    # Off-season item 5 (2026-12-16): the 2027 board applies this model with
    # no prices, so the Key & Intel page's Team QB caveat can only come from
    # what the fit recorded. The fixture's one quarterback is on BUF, whose
    # 2026 starter the map names as Josh Allen.
    from sffl.market_model import load
    prices = tmp_path / "prices.csv"
    with open("tests/fixtures/prices_market_fit_sample.csv") as fh:
        prices.write_text(fh.read() + "JOSH ALLEN,5,2026\n")
    argv, out = _args(tmp_path, prices=str(prices))
    assert main(argv) == 0
    rec = load(out).diagnostics["team_qb"]
    assert rec["tqb_n"] == 1
    assert isinstance(rec["tqb_mae"], float) and rec["tqb_mae"] >= 0.0
    assert rec["flex_n"] >= 1
    assert "median" not in rec  # one unit: no split to record


def test_the_model_records_both_policies_and_the_margin(tmp_path):
    # Board d3cbb81b (2026-12-16): the losing policy's figures were never
    # written down, so draftable went unmeasured from 08-30 to 12-16.
    from sffl.fit import POLICIES
    from sffl.market_model import load
    argv, out = _args(tmp_path)
    assert main(argv) == 0
    m = load(out)
    diag = m.diagnostics
    assert set(diag["policies"]) == set(POLICIES)
    for rec in diag["policies"].values():
        assert set(rec) == {"n", "mae", "rmse", "top10_mae", "top10_bias",
                            "top10_ladder", "top10_order", "top10_cost"}
    chosen = diag["policies"][m.policy]
    assert chosen["top10_mae"] == diag["top10_mae"]
    assert chosen["top10_bias"] == diag["top10_bias"]
    assert chosen["mae"] == diag["mae"]
    assert diag["top10_cost_margin"] >= 0


def test_the_model_records_the_k_table_and_prints_it(tmp_path, capsys):
    # Board 342594d4: both policies at k = 10, 12, 16, 24, reporting only.
    # The fixture has no pick_order column, so round one is unknown.
    from sffl.fit import K_TABLE
    from sffl.market_model import load
    argv, out = _args(tmp_path)
    assert main(argv) == 0
    m = load(out)
    rec = m.diagnostics["policy_k"]
    assert rec["rule_pick"] == m.policy
    assert rec["ks"] == list(K_TABLE)
    assert rec["round_one"] is None and rec["open_auction"] is None
    text = capsys.readouterr().out
    assert "top-k by price paid (ties at the cutoff kept)" in text
    assert "cannot be told apart" in text


def test_round_one_prices_are_split_out_when_the_file_has_pick_order(tmp_path):
    from sffl.market_model import load
    src = "tests/fixtures/prices_market_fit_sample.csv"
    prices = tmp_path / "prices.csv"
    with open(src) as fh:
        lines = fh.read().splitlines()
    out_lines = ["pick_order," + lines[0]]
    for i, line in enumerate(lines[1:]):
        out_lines.append("%d,%s" % (1 if i < 2 else 2, line))
    prices.write_text("\n".join(out_lines) + "\n")
    argv, out = _args(tmp_path, prices=str(prices))
    assert main(argv) == 0
    rec = load(out).diagnostics["policy_k"]
    assert rec["round_one"]["n"] == 2
    assert all(e["n"] <= 6 for e in rec["open_auction"])


def test_a_fit_with_no_priced_team_qb_records_no_team_qb_block(tmp_path):
    from sffl.market_model import load
    argv, out = _args(tmp_path)
    assert main(argv) == 0
    assert "team_qb" not in load(out).diagnostics


def test_a_cross_season_fit_is_refused(tmp_path):
    argv, _ = _args(tmp_path, year=2027)
    with pytest.raises(SystemExit):
        main(argv)


def test_it_refuses_to_overwrite_without_force(tmp_path):
    argv, out = _args(tmp_path)
    assert main(argv) == 0
    with pytest.raises(SystemExit):
        main(argv)


def test_force_allows_a_deliberate_refit(tmp_path):
    argv, out = _args(tmp_path)
    assert main(argv) == 0
    argv2, _ = _args(tmp_path, out=out)
    argv2 = argv2 + ["--force"]
    assert main(argv2) == 0


def test_nothing_is_written_when_the_fit_is_refused(tmp_path):
    out = str(tmp_path / "never.yaml")
    argv, _ = _args(tmp_path, year=2027, out=out)
    with pytest.raises(SystemExit):
        main(argv)
    assert not os.path.exists(out)


def test_a_fit_is_refused_when_the_prices_file_cannot_state_its_season(tmp_path):
    # A fit bakes a prices/projections pairing into a persisted artifact that
    # later seasons trust and never re-derive, so "the season is taken on
    # trust from the TQB map" - which is only a proxy - is not good enough
    # here. value/render keep working against a column-less file with a
    # loud note; a FIT refuses.
    import csv
    src = "tests/fixtures/prices_market_fit_sample.csv"
    dest = str(tmp_path / "no_season.csv")
    with open(src, newline="") as fh:
        reader = csv.DictReader(fh)
        fields = [f for f in reader.fieldnames if f != "season"]
        rows = [dict((k, r[k]) for k in fields) for r in reader]
    with open(dest, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)

    out = str(tmp_path / "never.yaml")
    argv, _ = _args(tmp_path, prices=dest, out=out)
    with pytest.raises(SystemExit) as exc:
        main(argv)
    assert "season" in str(exc.value)
    assert not os.path.exists(out), "a refused fit must write nothing"


# --------------------------------------------------------------------------
# The evidence block must not be able to assert a self-contradicting
# falsehood. It was: nothing compared the projections extract against --year,
# and `projections_year` was written FROM --year rather than read from
# anything, so `projections_year: 2025` beside `projections_file:
# data/extracts/Draft Sharks/2026/rankings-2026-08-23.csv` was reproducible.
# An evidence block that can lie is worse than none, because it is believed.
# --------------------------------------------------------------------------

def _extract_under_year(tmp_path, year):
    """The projections fixture, copied to a path that names `year`."""
    import shutil
    d = tmp_path / "extracts" / str(year)
    d.mkdir(parents=True)
    dest = str(d / "rankings.csv")
    shutil.copy("tests/fixtures/draftsharks_market_fit_sample.csv", dest)
    return dest


def test_projections_from_another_seasons_directory_are_refused(tmp_path):
    out = str(tmp_path / "never.yaml")
    argv, _ = _args(tmp_path, file=_extract_under_year(tmp_path, 2025),
                    year=2026, out=out)
    with pytest.raises(SystemExit) as exc:
        main(argv)
    assert "2025" in str(exc.value) and "2026" in str(exc.value)
    assert not os.path.exists(out)


def test_projections_year_is_read_from_the_file_not_copied_from_the_flag(tmp_path):
    from sffl.market_model import load
    argv, out = _args(tmp_path, file=_extract_under_year(tmp_path, 2026),
                      year=2026)
    assert main(argv) == 0
    ev = load(out).evidence
    assert ev["projections_year"] == 2026
    assert ev["projections_year_source"] == "projections file path"


def test_an_unparseable_extract_path_is_announced_not_assumed(tmp_path, capsys):
    # The fixture lives at tests/fixtures/, which names no season. That is
    # not an error - a fit from a one-off path is legitimate - but the
    # artifact must not present an unverified year in the same shape as a
    # verified one, and the run must say which it is.
    from sffl.market_model import load
    argv, out = _args(tmp_path)
    assert main(argv) == 0
    assert "PROJECTIONS SEASON NOT VERIFIED" in capsys.readouterr().out
    ev = load(out).evidence
    assert ev["projections_year"] == 2026
    assert "unverified" in ev["projections_year_source"]


def test_a_mixed_season_prices_file_writes_no_artifact(tmp_path):
    # The defect the `season` column itself created: the first row says 2026,
    # the other 155 say 2025, and it used to verify clean - fit-market exited
    # 0 having persisted a=2.4432 b=0.5308 (the artifact-era curve) stamped
    # `season: 2026`, into the one file every later season is meant to trust.
    #
    # Built from the real 156-row 2026 file rather than a toy, because the
    # run has to get far enough to actually fit before the guard's absence
    # would show.
    import csv
    with open("data/league/auction-rosters-2026.csv", newline="") as fh:
        rows = list(csv.DictReader(fh))
        fields = list(rows[0].keys())
    for i, r in enumerate(rows):
        r["season"] = "2026" if i == 0 else "2025"
    mixed = str(tmp_path / "mixed.csv")
    with open(mixed, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)

    out = str(tmp_path / "never.yaml")
    argv, _ = _args(tmp_path, prices=mixed, out=out)
    with pytest.raises(SystemExit) as exc:
        main(argv)
    assert "more than one season" in str(exc.value)
    assert not os.path.exists(out), (
        "a mixed-season file must persist nothing - an artifact written here "
        "is blessed once and believed by every season after")
