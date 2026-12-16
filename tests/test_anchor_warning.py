"""The top-anchor warning (08-28 audit) and the relabelled MY$-band table.

Every player here is invented; the curves are hand-written, not the real
calibration file, so no test depends on licensed data or on 2025's anchors.
"""
import yaml

from sffl.calibrate import expected_points
from sffl.cli import main
from sffl.league import load_league
from sffl.pool import ANCHOR_NEAR_FRACTION, top_anchor_flags
from sffl.schema import PlayerProjection

LG = load_league("leagues/sffl/2026.yaml")

# Ascending stat: top anchor is the LAST point (100.0). Descending def_pa:
# top anchor is the FIRST point (18.0), the fewest points allowed.
CURVES = {
    "rush_yds": [(20.0, 0.2), (60.0, 1.5), (100.0, 3.2)],
    "def_pa": [(18.0, 1.1), (21.0, 0.6), (26.0, 0.3)],
    "pass_yds": [(180.0, 1.0), (250.0, 3.0)],
}


def _player(pos, per_game, games=17.0, name="Invented Player", team="CIN"):
    stats = dict((k, v * games) for k, v in per_game.items())
    return PlayerProjection(name=name, team=team, pos=pos, source="t",
                            source_year=2026, games=games, stats=stats)


def _flags(player):
    return [(f.stat, f.past) for f in top_anchor_flags(LG, [player], CURVES)]


def test_the_near_fraction_is_the_audit_ten_percent():
    assert ANCHOR_NEAR_FRACTION == 0.10


def test_ascending_stat_boundaries():
    # 89.9 is under 90% of the 100.0 anchor: clean.
    assert _flags(_player("RB", {"rush_yds": 89.9})) == []
    # exactly 90% is NEAR (the rule is >=).
    assert _flags(_player("RB", {"rush_yds": 90.0})) == [("rush_yds", False)]
    # on the anchor itself the clamp is not yet costing anything: NEAR.
    assert _flags(_player("RB", {"rush_yds": 100.0})) == [("rush_yds", False)]
    # beyond it: PAST.
    assert _flags(_player("RB", {"rush_yds": 100.5})) == [("rush_yds", True)]


def test_the_audit_example_is_flagged_and_really_is_capped():
    # The audit's case: a 100+ yd/game back on a curve whose top anchor sits
    # below him. The curve pays him exactly the anchor's value - the silent
    # understatement this warning exists to announce.
    curves = {"rush_yds": [(20.0, 0.2), (93.8, 3.18)]}
    back = _player("RB", {"rush_yds": 104.0})
    assert expected_points(curves["rush_yds"], 104.0) == 3.18
    flags = top_anchor_flags(LG, [back], curves)
    assert [(f.stat, f.past) for f in flags] == [("rush_yds", True)]
    assert abs(flags[0].share - 104.0 / 93.8) < 1e-9


def test_descending_stat_reads_the_low_end_as_the_top():
    # def_pa: fewer allowed is better, so the top anchor is 18.0 and the
    # near edge is 18.0 * 1.1 = 19.8.
    assert _flags(_player("DST", {"def_pa": 20.0})) == []
    assert _flags(_player("DST", {"def_pa": 19.8})) == [("def_pa", False)]
    assert _flags(_player("DST", {"def_pa": 16.0})) == [("def_pa", True)]
    # a bad defense past the CHEAP end (26.0) is not the top anchor.
    assert _flags(_player("DST", {"def_pa": 30.0})) == []
    flag = top_anchor_flags(LG, [_player("DST", {"def_pa": 16.0})], CURVES)[0]
    assert flag.share > 1.0


def test_only_lookups_the_scoring_path_makes_are_checked():
    # A WR's pass_yds is never read off the curve (STAT_POSITIONS), and a
    # non-DST never gets def_pa: neither may warn, however extreme.
    assert _flags(_player("WR", {"pass_yds": 400.0})) == []
    assert _flags(_player("RB", {"def_pa": 0.0})) == []
    # a stat with no curve is not checked either.
    assert _flags(_player("RB", {"rec_yds": 500.0})) == []


def test_no_games_and_no_curves_flag_nothing():
    assert top_anchor_flags(LG, [_player("RB", {"rush_yds": 150.0}, games=0.0)],
                            CURVES) == []
    assert top_anchor_flags(LG, [_player("RB", {"rush_yds": 150.0})], {}) == []


def test_the_bottom_anchor_is_out_of_scope():
    # below the lowest ascending anchor the clamp OVERpays a weak player; the
    # rule covers the top end only, and says so in its docstring.
    assert _flags(_player("RB", {"rush_yds": 5.0})) == []


# --- the CLI: the warning prints on the cheatsheet build ---------------------

DS = "sources/draftsharks.yaml"
TQB_2026 = "identity/tqb-2026-starters.yaml"
MARKET_FIT_FIXTURE = "tests/fixtures/draftsharks_market_fit_sample.csv"
MARKET_FIT_PRICES = "tests/fixtures/prices_market_fit_sample.csv"


def _curves_file(tmp_path, top):
    # rec_yds only. The fixture's invented WRs run 8.8 to 88.2 yds/game.
    path = tmp_path / "curves.yaml"
    path.write_text(yaml.safe_dump({"rec_yds": [[10.0, 0.1], [top, 2.0]]}))
    return str(path)


def test_value_with_curves_prints_the_warning(tmp_path, capsys):
    curves = _curves_file(tmp_path, 80.0)
    rc = main(["value", "--source", DS, "--file", MARKET_FIT_FIXTURE,
               "--year", "2026", "--policy", "starter",
               "--curves", curves])
    out = capsys.readouterr().out
    assert rc == 0
    assert "PROJECTIONS NEAR A CURVE'S TOP ANCHOR" in out
    # One (88.2/gm) is past 80.0; Two (76.5/gm, 96%) is near; Three
    # (64.7/gm, 81%) is clean.
    assert "2 player(s)" in out and "1 of them beyond it" in out
    rows = [l for l in out.splitlines() if l.rstrip().endswith(("NEAR", "PAST"))]
    assert len(rows) == 2
    assert any("Market Fixture One" in l and l.rstrip().endswith("PAST") for l in rows)
    assert any("Market Fixture Two" in l and l.rstrip().endswith("NEAR") for l in rows)


def test_a_clean_run_says_it_checked(tmp_path, capsys):
    curves = _curves_file(tmp_path, 500.0)
    rc = main(["value", "--source", DS, "--file", MARKET_FIT_FIXTURE,
               "--year", "2026", "--policy", "starter",
               "--curves", curves])
    out = capsys.readouterr().out
    assert rc == 0
    assert "TOP ANCHOR" not in out
    assert "curve top-anchor check (curves.yaml): no projection within 10%" in out


def test_fit_market_prints_the_warning_too(tmp_path, capsys):
    # fit-market scores the pool through the curves on its own path, so it
    # must carry the same warning; it may refuse later for other reasons
    # (the fixture is small), but the warning comes first.
    curves = _curves_file(tmp_path, 80.0)
    try:
        main(["fit-market", "--source", DS, "--file", MARKET_FIT_FIXTURE,
              "--year", "2026", "--prices", MARKET_FIT_PRICES,
              "--tqb-starters", TQB_2026, "--curves", curves,
              "--out", str(tmp_path / "market.yaml")])
    except SystemExit:
        pass
    out = capsys.readouterr().out
    assert "PROJECTIONS NEAR A CURVE'S TOP ANCHOR" in out


def _intel_text(path):
    import openpyxl
    ws = openpyxl.load_workbook(path)["Key & Intel"]
    return " ".join(str(c.value).replace("\n", " ") for row in ws.iter_rows()
                    for c in row if c.value not in (None, ""))


def _capped_paragraph(path):
    """The text beside the sheet's "Capped" term, or None."""
    import openpyxl
    ws = openpyxl.load_workbook(path)["Key & Intel"]
    for row in ws.iter_rows():
        for c in row:
            if c.value == "Capped":
                return ws.cell(c.row, c.column + 1).value.replace("\n", " ")
    return None


def test_render_puts_the_past_rows_on_the_key_and_intel_sheet(tmp_path, capsys):
    # Board 8c29282d: the terminal is not what goes to the draft table. The
    # workbook's sheet names the same PAST rows the terminal printed, and no
    # NEAR one.
    curves = _curves_file(tmp_path, 80.0)
    xlsx = str(tmp_path / "board.xlsx")
    rc = main(["render", "--source", DS, "--file", MARKET_FIT_FIXTURE,
               "--year", "2026", "--policy", "starter",
               "--curves", curves, "--xlsx", xlsx])
    out = capsys.readouterr().out
    assert rc == 0
    terminal_past = [l for l in out.splitlines() if l.rstrip().endswith("PAST")]
    assert len(terminal_past) == 1 and "Market Fixture One" in terminal_past[0]
    text = _capped_paragraph(xlsx)
    assert "Market Fixture One rec yds 88.2/gm (top 80.0)" in text
    assert "Market Fixture Two" not in text    # NEAR, not named
    assert "Key & Intel: one page" in out


def test_render_with_a_clean_check_says_so_on_the_sheet(tmp_path, capsys):
    curves = _curves_file(tmp_path, 500.0)
    xlsx = str(tmp_path / "board.xlsx")
    rc = main(["render", "--source", DS, "--file", MARKET_FIT_FIXTURE,
               "--year", "2026", "--policy", "starter",
               "--curves", curves, "--xlsx", xlsx])
    capsys.readouterr()
    assert rc == 0
    assert _capped_paragraph(xlsx).startswith(
        "No projection is past a curve's top anchor")


def test_render_without_curves_prints_no_anchor_item(tmp_path, capsys):
    xlsx = str(tmp_path / "board.xlsx")
    rc = main(["render", "--source", DS, "--file", MARKET_FIT_FIXTURE,
               "--year", "2026", "--policy", "starter", "--xlsx", xlsx])
    capsys.readouterr()
    assert rc == 0
    assert _capped_paragraph(xlsx) is None
    assert "top anchor" not in _intel_text(xlsx)


# --- the MY$-band table: labelled so it cannot be read as a bias -------------

def test_the_band_table_is_not_headed_as_a_bias(capsys):
    rc = main(["value", "--source", DS, "--file", MARKET_FIT_FIXTURE,
               "--year", "2026", "--policy", "fit",
               "--prices", MARKET_FIT_PRICES, "--tqb-starters", TQB_2026])
    out = capsys.readouterr().out
    assert rc == 0
    assert "bias against observed prices, by model dollar band" not in out
    assert "MY$ bias" not in out
    assert "NOT a bias to correct" in out
    assert "MY$-paid" in out and "EST$-paid" in out
    assert "phantom-bias" in out


def test_the_top10_paid_row_matches_the_fit_report(capsys):
    # The printed price-ranked row must be the same number the policy fit is
    # judged on, or the table would add a third disagreeing figure.
    rc = main(["value", "--source", DS, "--file", MARKET_FIT_FIXTURE,
               "--year", "2026", "--policy", "fit",
               "--prices", MARKET_FIT_PRICES, "--tqb-starters", TQB_2026])
    out = capsys.readouterr().out
    assert rc == 0
    lines = out.splitlines()
    chosen = [l for l in lines if l.strip().startswith("chosen:")][0].split()[-1]
    report = [l for l in lines if l.strip().startswith(chosen + " ")
              and "top10_bias=" in l][0]
    top10_bias = float(report.split("top10_bias=$")[1].split()[0])
    row = [l for l in lines if l.strip().startswith("top10 paid")][0]
    my_paid = float(row.split()[3])
    assert abs(my_paid - top10_bias) < 0.051
