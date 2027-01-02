"""The digest as JarvisOS's Feed shows it: Markdown, for a phone. PURE.

`sffl.alert.compose_blocks` says what the digest holds. This draws the same
blocks: what Jeff can still do first, tables where the plain text has columns.
The log and the terminal keep the plain text, so nothing here may be the only
place a fact is written.

NO WORD IS TRUSTED. Names, news and owners come from CBS and the injury feeds,
so every piece of text goes through `esc` before it is put in a line, and no
line starts with text that `esc` has not seen. The only links are the ones
`notify.allowed_actions` passed.

A LINK IS WRITTEN `Name (address)`, IN A TABLE OF ITS OWN. The Feed draws that
as the name, a link, and the address's host, but only in a cell; anywhere else
it shows the whole address. Our host is 51 characters, so in the waivers' table
it would leave no room for the numbers. (`[name](address)` comes to the same:
job-alert rewrites it to this.)

A block with no drawing of its own, such as a new one, goes through `_prose`,
and one that `_ORDER` does not name is put before the news. So a block that is
added to `compose_blocks` reaches the Feed without a change here.
"""

import re
import unicodedata

from sffl.alert import _provenance, _change_text, _report_text, clears
from sffl.notify import allowed_actions

# What opens something in the Feed's Markdown, anywhere in a line.
_MARKS = re.compile(r"([\\`*_\[\]<>|~#])")
# And what does so only where a line starts: "- ", "+ ", "1. ", "1) ".
_LINE_START = re.compile(r"^(\d*)([-+.)])")
# A bare address becomes a link by itself; an escaped colon stops that.
_ADDRESS = re.compile(r"(https?):(?=//)", re.I)

# A longer warning about the data goes below, with one line at the top for it.
SHORT_WARNING = 250

_TUESDAY = ("waivers", "trades", "next-bye", "locked", "moves", "not-scored",
            "sidelined", "changed", "lineup", "bench")
_GAME_DAYS = ("moves", "not-scored", "locked", "sidelined", "changed",
              "waivers", "trades", "next-bye", "lineup", "bench")
_NEWS = ("news-age", "status", "intel", "roster-age", "projections-age")

_PRACTICE = {"did not participate in practice": "DNP",
             "limited participation in practice": "Limited",
             "full participation in practice": "Full"}


def esc(text, start=True):
    """`text` on one line, with nothing in it that the Feed would read as
    Markdown. `start`: it may open a line, so a list marker is escaped too."""
    text = "".join(" " if unicodedata.category(ch)[0] in "CZ" else ch
                   for ch in str(text))
    text = _MARKS.sub(r"\\\1", " ".join(text.split()))
    text = _ADDRESS.sub(r"\1\\:", text)
    return _LINE_START.sub(r"\1\\\2", text) if start else text


def _table(columns, rows, cell=lambda text: esc(text, start=False)):
    """`columns` are headings; one that starts with ">" is right-aligned.
    `cell` makes a value safe; only the links' table has its own."""
    out = ["| %s |" % " | ".join(c.lstrip(">") for c in columns),
           "|%s|" % "|".join("--:" if c[0] == ">" else ":--" for c in columns)]
    for row in rows:
        out.append("| %s |" % " | ".join(cell(c) for c in row))
    return "\n".join(out)


def _sentence(text):
    return text[:1].upper() + text[1:]


def _joined(first, more):
    """Two pieces of a text that was broken to fit a terminal."""
    stop = "" if first[-1:] in ".:;,!?" or not more[:1].isupper() else "."
    return "%s%s %s" % (first, stop, more)


def _prose(lines):
    """Plain lines as paragraphs and bullets, a broken sentence joined again.
    A paragraph that starts with "!!" gets its first words in bold."""
    parts = []                      # [is it a bullet, its text]
    for line in lines:
        text = " ".join(line.split())
        if not text:
            continue
        if text.startswith("- "):
            parts.append([True, text[2:]])
        elif parts and line[:1] == " " and not parts[-1][0]:
            parts[-1][1] = _joined(parts[-1][1], text)
        else:
            parts.append([False, text])
    out = []
    for i, (bullet, text) in enumerate(parts):
        if bullet:
            out.append("- " + esc(text))
        elif text.startswith("!! "):
            head, colon, rest = text[3:].partition(": ")
            out.append("**%s%s** %s" % (esc(head), colon.strip(), esc(rest))
                       if colon else "**%s**" % esc(head))
        else:
            out.append(esc(_sentence(text)))
        if i + 1 < len(parts) and not (bullet and parts[i + 1][0]):
            out.append("")
    return "\n".join(out)


def _after(lines, words):
    """`lines` without the `words` its first one starts with."""
    first = lines[0]
    if first.startswith(words):
        first = first[len(words):].lstrip(": ")
    return [_sentence(first)] + list(lines[1:])


def _section(heading, *parts):
    return "\n\n".join(["### " + heading] + [p for p in parts if p])


def _who(row):
    """A lineup or bench row's player, with what there is to say of him."""
    if row.name is None:
        return "nobody"
    notes = " ".join(row.notes).replace("(", "").replace(")", "")
    notes = notes.replace("BYE", "bye").replace("kickoff not known",
                                                "kickoff unknown")
    # A star, not the word: a phone is about 40 characters wide.
    star = " *" if _locked(row) else ""
    notes = notes[len("locked"):].strip() if star else notes
    return row.name + star + (" (%s)" % notes if notes else "")


def _locked(row):
    return bool(row.notes) and row.notes[0].startswith("locked")


def _rows(first, rows):
    table = _table((first, "Player", ">Pts"),
                   [(r.slot, _who(r), r.points or "--") for r in rows])
    if any(_locked(r) for r in rows):
        table += "\n\n\\* Locked: his game has started."
    return table


def _waivers(block, actions, kind):
    opens = ("Drop/add is open. CBS processes claims overnight, Tuesday to "
             "Saturday." if kind == "tuesday" else "")
    if block.data is None:
        return _section("Waivers", opens, _prose(_after(block.lines,
                                                        "WAIVER TARGETS")))
    targets, unchecked = block.data
    drops = [t[3] or "open spot" for t in targets]
    columns, rows = ("Add", ">Gain", "Clears"), []
    for t in targets:
        rows.append(("%s %s" % (t[0], t[1]), "+%.2f" % t[2],
                     clears(t[5] if len(t) > 5 else "")))
    if len(set(drops)) > 1:
        columns += ("Drop",)
        rows = [row + (drop,) for row, drop in zip(rows, drops)]
        drop = "Drop is the cheapest release today."
    elif targets[0][3]:
        drop = "For any of them, drop **%s**, the cheapest release today." % (
            esc(drops[0])) if len(targets) > 1 else (
            "Drop **%s** for him, the cheapest release today." % esc(drops[0]))
    else:
        drop = "You have an open roster spot, so nobody has to go."
    links = [("%s (%s)" % (esc(re.sub(r"^ADD ", "", label), start=False), url),)
             for label, url in allowed_actions(actions)]
    return _section("Waivers", opens, _table(columns, rows),
                    # On a phone this table is cards, which hide its heading.
                    "Tap a name to add him on CBS:\n\n"
                    + _table(("Link",), links, str) if links else "", drop,
                    "Gain is what he adds to your best lineup, not his own "
                    "points.", _prose(unchecked))


def _moves(block):
    start, sit = block.data
    if not start and not sit:
        return _section("Start / sit", _prose([block.lines[1].strip()]))
    return _section("Start / sit", _table(("Start", "Sit"), [
        (start[i] if i < len(start) else "", sit[i] if i < len(sit) else "")
        for i in range(max(len(start), len(sit)))]))


def _lineup(block):
    which, total, rows = block.data
    return _section("Best lineup%s: %.2f pts" % (which.lower(), total),
                    _rows("Slot", rows))


def _bench(block):
    if not block.data:
        return _section("Bench", "Nobody: everyone on the roster is starting.")
    return _section("Bench", _rows("Pos", block.data))


def _trades(block):
    if not block.data:
        return _section("Trades", _prose(_after(block.lines, "TRADE TARGETS")))
    return _section(
        "Trades, rest of season",
        _table(("Get", "From", ">Gain"),
               [("%s %s" % (cand.name, cand.pos), owner, "+%.1f" % gain)
                for cand, owner, gain in block.data]),
        "Gain is what he adds to your best lineup, not his own points.")


def _byes(block):
    """Next week's, and this week's starters on one ("!!")."""
    if block.lines[0].startswith("!!"):
        rest = block.lines[1 + len(block.data):]
        head = "**On bye but still in your lineup, so 0 points:**"
    else:
        rest = []
        head = "**%s:**" % esc(_sentence(
            block.lines[0].rstrip(":").lower()))
    who = ", ".join("%s (%s)" % (esc(n), esc(p)) for n, p in block.data)
    return "\n\n".join(x for x in ("%s %s" % (head, who), _prose(rest)) if x)


def _source(r):
    where = _provenance(r)[1:-1]
    return where[6:] if where.startswith("intel ") else where


def _news(rows, words):
    """One bullet for a player, with each of his items under it if several."""
    out, by_player = [], {}
    for r in rows:
        by_player.setdefault((r.name, r.team or "?"), []).append(r)
    for (name, team), items in by_player.items():
        texts = ["%s (%s)" % (esc(words(r)), esc(_source(r), start=False))
                 for r in items]
        who = "- **%s** (%s)" % (esc(name), esc(team))
        if len(texts) == 1:
            out.append("%s: %s" % (who, texts[0]))
        else:
            out.append(who)
            out.extend("  - " + text for text in texts)
    return "\n".join(out)


def _status(block):
    """The official report: a table when every row is from one report."""
    rows = block.data
    heading = "Practice and status" if block.lines[0].startswith(
        "PRACTICE") else "Official status"
    if "(" in block.lines[0]:
        heading += " " + esc(block.lines[0][block.lines[0].index("("):]
                             .rstrip(":"), start=False)
    if not rows:
        return _section(heading, _prose(x.strip() for x in block.lines[1:]))
    notes = _prose(x.strip() for x in block.lines[1:-1 - len(rows)])
    sources = set(_source(r) for r in rows)
    if len(sources) > 1:
        return _section(heading, notes, _news(rows, _report_text))
    table = []
    for r in rows:
        practice = _PRACTICE.get((r.practice or "").strip().lower(),
                                 r.practice or "--")
        rest = _report_text(r._replace(practice=""))
        table.append(("%s (%s)" % (r.name, r.team or "?"),
                      "--" if rest.startswith("row carried") and r.practice
                      else rest, practice))
    return _section(heading, notes, _table(("Player", "Status", "Practice"),
                                           table),
                    "Source: %s" % esc(sources.pop(), start=False))


def _changed(block):
    return _section("What changed since the last report",
                    _news(block.data, _change_text) if block.data
                    else _prose(x.strip() for x in block.lines[1:]))


def _intel(block):
    left = block.lines[1 + len(block.data):] if block.data else block.lines[1:]
    return _section("News, which never overrides the official report",
                    _news(block.data, _report_text) if block.data else "",
                    _prose(x.strip() for x in left))


_DRAW = {"moves": _moves, "lineup": _lineup, "bench": _bench,
         "trades": _trades, "next-bye": _byes, "on-bye": _byes,
         "status": _status, "changed": _changed, "intel": _intel}
_HEADED = {"not-scored": "Not scored, so no advice either way",
           "sidelined": "Left out of the lineup: will not play"}


def _draw(block, actions, kind):
    if block.name == "waivers":
        return _waivers(block, actions, kind)
    if block.name in _DRAW:
        return _DRAW[block.name](block)
    if block.name in _HEADED:
        return _section(_HEADED[block.name], _prose(block.lines[1:]))
    return _prose(block.lines)


def feed_text(kind, blocks, actions=None, top=(), problems=""):
    """The digest's Markdown.

    `blocks` are `compose_blocks`'s. `top` is plain lines that come before
    everything (`season.banner`). `problems` is the plain text the caller put
    after the digest: a run's trouble with its data, one per paragraph. The
    short ones ("check on CBS if he plays") go to the top, the others below,
    with a line at the top that says so.
    """
    urgent = [_prose(top)]
    later, shown = [], {}
    for text in problems.split("\n\n"):
        if text.strip():
            (urgent if len(text) <= SHORT_WARNING else later).append(
                _prose(text.split("\n")))
    if later:
        urgent.append("**This run had trouble with its data.** See Problems, "
                      "at the end.")
    for block in blocks:
        if block.name == "title":
            continue                # the Feed's card has the alert's own title
        drawn = _draw(block, actions, kind)
        if block.lines[0].startswith("!!"):
            urgent.append(drawn)
        else:
            shown[block.name] = drawn
    order = _TUESDAY if kind == "tuesday" else _GAME_DAYS
    order += tuple(n for n in shown if n not in order + _NEWS) + _NEWS
    parts = urgent + [shown.get(name) for name in order]
    if later:
        parts.append(_section("Problems", *later))
    return "\n\n".join(p for p in parts if p)
