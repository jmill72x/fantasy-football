"""The digest as JarvisOS's Feed gets it (`sffl.feed_text`). Every name and
every piece of news here is made up."""

import re
from collections import namedtuple

import pytest

import made_up_week as wk
from sffl import notify
from sffl.alert import (Block, BoardRow, Locked, Row, compose_blocks,
                        plain)
from sffl.feed_text import _who, esc, feed_text
from sffl.injuries import Report
from test_cli_alert import alert_env  # noqa: F401
from test_game_times import FRIDAY, SUNDAY, TUESDAY, digest  # noqa: F401

CBS = "https://stripesfantasyfootballleague.football.cbssports.com/"
Pick = namedtuple("Pick", "name pos team points")
Result = namedtuple("Result", "slots total")
Cand = namedtuple("Cand", "name pos")

ABE, BEN, GUS = (Pick("Abe Alder", "RB", "IND", 9.0),
                 Pick("Ben Birch", "WR", "HOU", 12.5),
                 Pick("Gus Gum", "RB", "NYG", 4.0))
# A name that would break a table, open a heading and make a link.
BAD = "Ann|a [tap](https://evil.example) https://evil.example `x`\n# Big **b**"


def _report(name="Abe Alder", status="Questionable", practice="", source="intel",
            detail="", outlet="made-up", **kw):
    return Report(name, "IND", status, practice, "2026-10-09", detail, source,
                  outlet, **kw)


def _blocks(kind="friday", reports=(), slots=(("RB", ABE), ("WR", BEN)),
            bench=(GUS,), **kw):
    board = [BoardRow(p.name, p.pos, p.team, p.points, None, None, False)
             for p in [p for _s, p in slots if p] + list(bench)]
    kw.setdefault("current_starters", [tuple(p[:3]) for _s, p in slots if p])
    kw.setdefault("roster_board", board)
    return compose_blocks(kind, 0, list(reports), Result(list(slots), 21.5),
                          kw.pop("sidelined", []), **kw)


def _target(name="Kit Katsura", pos="RB", drop="Gus Gum", avail="W (10/10)",
            gain=2.345):
    return (name, pos, gain, drop, "700014", avail)


def _table(text, head):
    """The rows under the table whose first line is `head`, as cells."""
    lines = text[text.index(head):].split("\n\n")[0].split("\n")
    return [[c.strip() for c in re.split(r"(?<!\\)\|", line)[1:-1]]
            for line in lines[2:]]


def test_waivers_are_a_table_with_each_link_right_below():
    links = [("ADD Kit Katsura RB", CBS + "a?default_add=RB:700014"),
             ("ADD Bills DST", CBS + "a?default_add=DST:700018")]
    text = feed_text("friday", _blocks(waiver_targets=[
        _target(), _target("Bills", "DST", avail="FA", gain=0.5)]), links)
    assert "| Add | Gain | Clears |\n|:--|--:|:--|\n" in text
    assert _table(text, "| Add |") == [["Kit Katsura RB", "+2.35", "10/10"],
                                       ["Bills DST", "+0.50", "now"]]
    assert ("| Bills DST | +0.50 | now |\n\n"
            "Tap a name to add him on CBS:\n\n| Link |\n|:--|\n"
            "| Kit Katsura RB (%sa?default_add=RB:700014) |\n"
            "| Bills DST (%sa?default_add=DST:700018) |\n\n"
            "For any of them, drop **Gus Gum**" % (CBS, CBS)) in text


def test_a_drop_has_its_own_column_only_when_the_drops_differ():
    text = feed_text("friday", _blocks(waiver_targets=[
        _target(), _target("Bills", "DST", drop=None, avail="")]))
    assert _table(text, "| Add |") == [
        ["Kit Katsura RB", "+2.35", "10/10", "Gus Gum"],
        ["Bills DST", "+2.35", "?", "open spot"]]
    one = feed_text("friday", _blocks(waiver_targets=[_target()]))
    assert "Drop **Gus Gum** for him" in one
    free = feed_text("friday", _blocks(waiver_targets=[_target(drop=None)]))
    assert "You have an open roster spot" in free


def test_the_lineup_and_the_bench_are_tables_with_the_numbers_on_the_right():
    locked = Locked(keys=frozenset([("Ben Birch", "WR", "HOU")]),
                    starters=("Ben Birch",))
    text = feed_text("sunday", _blocks(
        slots=(("RB", ABE), ("WR", BEN), ("K", None)), locked=locked))
    assert "### Best lineup you can still set: 21.50 pts" in text
    assert "| Slot | Player | Pts |\n|:--|:--|--:|" in text
    assert _table(text, "| Slot |") == [
        ["RB", "Abe Alder", "9.00"], ["WR", "Ben Birch \\*", "12.50"],
        ["K", "nobody", "--"]]
    assert "\n\n\\* Locked: his game has started.\n\n### Bench" in text
    assert _table(text, "| Pos |") == [["RB", "Gus Gum", "4.00"]]


@pytest.mark.parametrize("notes,shown", [
    ([], "Abe"), (["locked"], "Abe *"), (["locked (O)"], "Abe * (O)"),
    (["locked", "BYE", "(Q)"], "Abe * (bye Q)"),
    (["kickoff not known"], "Abe (kickoff unknown)"),
    (["BYE"], "Abe (bye)"), (["no projection row"], "Abe (no projection row)")])
def test_what_stands_beside_a_name(notes, shown):
    assert _who(Row("RB", "Abe", "1.00", notes)) == shown


def test_trades_and_moves_are_tables():
    text = feed_text("tuesday", _blocks(
        "tuesday", current_starters=[("Gus Gum", "RB", "NYG"),
                                     ("Ben Birch", "WR", "HOU")],
        trade_targets=[(Cand("Cal Cedar", "WR"), "Team One", 12.34)]))
    assert _table(text, "| Get |") == [["Cal Cedar WR", "Team One", "+12.3"]]
    assert _table(text, "| Start |") == [["Abe Alder", "Gus Gum"]]


def test_the_official_report_is_a_table_and_the_news_is_grouped_by_player():
    text = feed_text("friday", _blocks(reports=[
        _report(source="official", practice="Did Not Participate In Practice",
                outlet="nflverse"),
        _report("Ben Birch", "", "Full Participation in Practice", "official",
                outlet="nflverse"),
        _report(detail="Knee"), _report(detail="He ran."),
        _report("Gus Gum", "Out")], official_week=5))
    assert "### Practice and status (week 5 report)" in text
    assert _table(text, "| Player | Status") == [
        ["Abe Alder (IND)", "Questionable", "DNP"],
        ["Ben Birch (IND)",
         "STATUS UNKNOWN (feed carried no status for this row)", "Full"]]
    assert ("- **Abe Alder** (IND)\n"
            "  - Questionable / Knee (2026-10-09, via made-up)\n"
            "  - Questionable / He ran. (2026-10-09, via made-up)\n"
            "- **Gus Gum** (IND): Out (2026-10-09, via made-up)") in text


def test_what_he_can_do_comes_before_what_is_only_news():
    news = [_report(previous_status="Full", status_since="2026-10-09")]
    for kind, first in (("tuesday", "### Waivers"), ("friday", "### Start / sit"),
                        ("sunday", "### Start / sit")):
        text = feed_text(kind, _blocks(
            kind, news, waiver_targets=[_target()], injuries_age_minutes=0,
            projections_age_hours=1))
        assert text.startswith(first)
        order = [text.index(x) for x in (
            "### Waivers", "### Best lineup", "### Bench",
            "status", "### News", "Roster captured", "Projections page")]
        assert order == sorted(order)


def test_a_warning_is_always_first():
    text = feed_text("friday", _blocks(starters_set=(1, 2),
                                       next_week_holes=["K"], next_week=6))
    assert text.startswith("**1 STARTING SLOT OPEN ON CBS:** only 1 of 2")
    assert text.index("YOU CANNOT FILL:** K. Byes") < text.index("### Start")


# --- nothing from a page is Markdown ----------------------------------------

def _hostile():
    bad = Pick(BAD, "RB", "IND", 9.0)
    return _blocks(
        "sunday", slots=(("RB", bad), ("WR", BEN)),
        bench=(Pick(BAD + "2", "RB", "X|Y", 1.0),),
        current_starters=[("Gus Gum", "RB", "NYG"), ("Ben Birch", "WR", "HOU")],
        reports=[
            _report(BAD, BAD, source="official", practice=BAD, detail=BAD),
            _report(BAD, BAD, detail="- # not a heading", outlet=BAD,
                    previous_status="1. one", status_since=BAD)],
        sidelined=[("# " + BAD, "Out")], official_week=5,
        unevaluated_starters=[(BAD, "K", "projection-missing")],
        waiver_targets=[_target(BAD, drop=BAD, avail="W (%s)" % BAD),
                        _target()],
        waiver_unchecked=(BAD,), trade_targets=[(Cand(BAD, "WR"), BAD, 1.0)],
        next_week_holes=[BAD], starters_on_bye=[(BAD, "RB")],
        injury_source_notes=[BAD], injuries_age_minutes=1)


def test_a_page_cannot_make_a_link_a_heading_or_break_a_table():
    text = feed_text("sunday", _hostile(), [
        ("ADD " + BAD, CBS + "a"), ("ADD x", "https://evil.example/"),
        ("ADD y", CBS + "a\n# forged")],
        top=["!! " + BAD], problems="\n\n!! %s\n  - %s" % (BAD, BAD))
    links = re.findall(r"(?<!\w)https?://[^\s)]+", text)
    assert links == [CBS + "a"]
    assert not re.search(r"(?<!\\)\[", text)
    assert not re.search(r"(?<!\\)`", text)
    for line in text.split("\n"):
        if "Big" in line or "not a heading" in line:
            assert not re.match(r"#(?!## )|>|\d+[.)] |[-+] ",
                                re.sub(r"^ *- ", "", line)), line
    for block in text.split("\n\n"):
        rows = block.split("\n")
        if rows[0].startswith("| "):
            assert len(set(len(re.findall(r"(?<!\\)\|", r))
                           for r in rows)) == 1, block
    headings = [x for x in text.split("\n") if x.startswith("#")]
    assert len(headings) == 10 and not any("Big" in h for h in headings)


@pytest.mark.parametrize("raw,safe", [
    ("a|b", r"a\|b"), ("a\\|b", r"a\\\|b"), ("[a](b)", r"\[a\](b)"),
    ("two\nlines\u2028and\u200bmore", "two lines and more"),
    ("# x", r"\# x"), ("- x", r"\- x"), ("12. x", r"12\. x"),
    ("HTTPS://x.example", r"HTTPS\://x.example"), ("O'Neil Jr.", "O'Neil Jr."),
    ("+1", r"\+1"), ("4.5 points", r"4\.5 points")])
def test_esc(raw, safe):
    assert esc(raw) == safe


# --- nothing is lost --------------------------------------------------------

def test_a_block_nobody_drew_still_reaches_the_feed():
    blocks = _blocks() + [Block("brand-new", ["A NEW THING:", "  - one"])]
    text = feed_text("friday", blocks)
    assert "A NEW THING:\n\n- one" in text
    assert text.index("A NEW THING") < text.index("### News")


def test_every_block_is_drawn_and_every_word_of_the_lineup_is_there():
    blocks = _hostile()
    for block in blocks:
        if block.name != "title":
            assert feed_text("sunday", [block]), block.name
    assert plain(blocks).startswith("Sunday inactives\n")


@pytest.mark.parametrize("kw,words", [
    (dict(capture_error="timed_out", signed_out=True),
     "**CAPTURE FAILED:** timed\\_out"),
    (dict(capture_error="odd row", roster_unreadable=True),
     "**ROSTER PAGE UNREADABLE:** odd row"),
    (dict(projections_capture_error="down", starters_set=(7, 8)),
     "**1 STARTING SLOT OPEN ON CBS:**")])
def test_a_failed_run_says_so(kw, words):
    assert words in feed_text("sunday", _blocks("sunday", **kw))


def test_a_long_problem_goes_below_with_a_word_at_the_top():
    text = feed_text("friday", _blocks(), problems=(
        "\n\n!! CAN'T READ CBS's label for Abe Alder: \"Z\". Check on CBS."
        "\n\n!! PAGES MISSING: %s\n  - K: down" % ("so " * 100)),
        top=["!! OLD VALUES:", "  - one"])
    assert text.startswith("**OLD VALUES:**\n\n- one\n\n**CAN'T READ CBS's "
                           "label for Abe Alder:** \"Z\". Check on CBS.\n\n"
                           "**This run had trouble with its data.**")
    assert "### Problems\n\n**PAGES MISSING:** so so" in text
    assert text.endswith("- K: down")


# --- a whole run ------------------------------------------------------------

@pytest.mark.parametrize("kind,now", [
    ("tuesday", TUESDAY), ("friday", FRIDAY), ("sunday", SUNDAY)])
def test_a_run_sends_tables_and_prints_the_plain_digest(digest, kind, now):
    printed = digest(now, kind)                     # it is in the output too
    call = digest.env.job_calls[-1]
    assert "BEST LINEUP" in printed and "| Slot |" not in printed
    lineup, bench = (_table(call["feed"], h) for h in ("| Slot |", "| Pos |"))
    assert len(lineup) == 8 and len(bench) == 5
    for name, _pos, _team in wk.STARTERS + wk.BENCH:
        assert name in printed
        assert any(name in row[1] for row in lineup + bench)
    for _slot, _who, points in lineup:
        assert points in printed
    assert len(call["feed"]) < 9 * 2000             # job-alert keeps ten


def test_a_waiver_target_gets_his_position_in_his_link(digest):
    digest(FRIDAY, "friday")
    call = digest.env.job_calls[-1]
    assert re.search(r"^\| [\w ]+ (RB|WR|DST) \(" + re.escape(CBS),
                     call["feed"], re.M)


def test_a_feed_that_cannot_be_drawn_never_costs_the_digest(
        alert_env, capsys, monkeypatch):
    def broken(*a, **k):
        raise KeyError("x")
    monkeypatch.setattr("sffl.feed_text.feed_text", broken)
    code, out = alert_env.run(capsys, "--kind", "friday")
    (call,) = alert_env.job_calls
    assert code == 1 and "[FEED TEXT FAILED] KeyError" in out
    assert call["feed"] is None and "BEST LINEUP" in call["body"]


def test_job_alert_gets_the_feed_text_and_discord_the_plain_one(monkeypatch):
    sent = []

    class Done(object):
        returncode, stdout = 1, b""

    def run(argv, **kw):
        sent.append(kw["input"].decode("utf-8"))
        return Done

    posts = []
    monkeypatch.setattr("sffl.notify.job_alert.__defaults__", tuple(
        run if d is notify.subprocess.run else d
        for d in notify.job_alert.__defaults__))
    monkeypatch.setattr("sffl.notify.topic_from_keychain", lambda: "stub")
    monkeypatch.setattr("sffl.notify.send", lambda *a, **k: True)
    monkeypatch.setattr("sffl.notify.send_discord",
                        lambda t, body, **k: posts.append(body))
    notify.deliver("friday", "SFFL Friday", "plain", feed="### Tables",
                   actions=[("ADD Foo", CBS + "a")])
    assert sent[0].startswith("### Tables\n\nSent ") and "ADD" not in sent[0]
    assert posts == ["plain"]


@pytest.mark.parametrize("end", ["a\n# forged", "a b", "a|b", "a)b", "a]("])
def test_an_address_that_could_end_early_is_no_link(end):
    assert notify.allowed_actions([("ADD Foo", CBS + end)]) == []


def test_no_waiver_has_a_link_and_there_is_no_empty_table():
    text = feed_text("friday", _blocks(waiver_targets=[_target()]))
    assert "| Kit Katsura RB |" in text and "Tap a name" not in text
