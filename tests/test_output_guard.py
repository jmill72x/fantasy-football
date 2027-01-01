"""Guard: no licensed vendor columns or values in a tracked file of output/.

This repo is public and output/ (the rendered cheatsheets) is tracked since
2026-10-30. Until 2027-01-01 only a person's check kept a vendor's column out.

IT KNOWS OUR LAYOUT, NOT THE VENDORS'. Anything that is not the board's own
columns, its own kind of value in each, or prose fails, so a vendor column
fails whatever it is called. A new column of ours fails too: check by hand that
it is derived from our model, then add it here. The layouts are written out on
purpose, never imported from the renderers, or a column added there would pass
here by itself.

It reads what git has in the index, so a staged file is checked before it is
committed. It needs no licensed file, and a failure names the file, the place
and the kind of finding, never the content.

WHAT STILL PASSES: a vendor's numbers under our own Rank, Tier, AVG or MY$, or
under EST$ when they fall as MY$ falls; values in the Auction Management page's
table; a vendor's analysis that doesn't name it; a sheet's print header or
footer. So a renderer that reads a new source still needs a person.
"""
import base64
import collections
import io
import os
import re
import subprocess
import zipfile
import zlib

import openpyxl
import pytest
import yaml
from reportlab.pdfgen import canvas

from sffl.league import load_league
from sffl.render import pdf as pdf_mod
from sffl.render.pdf import render_pdf
from sffl.render.rows import BoardRow
from sffl.render.xlsx import render_xlsx

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")

# --- what a vendor calls things, for prose and for a file's properties --------

VENDOR_NAMES = [r"draft\s*sharks", r"football\s*guys", r"fantasy\s*pros"]
VENDOR_LABELS = [r"\bADP\b", r"\bECR\b", r"\bTHEIR\$", r"\b(?:3D|DS) (?:Proj|Value)\b"]


def _profile_columns():
    """Column names of the exports read by name (sources/*.yaml). Only the
    hyphenated ones (`rush-yds`): "name" and "team" are everybody's words."""
    out = set()
    folder = os.path.join(ROOT, "sources")
    for name in sorted(os.listdir(folder)):
        with open(os.path.join(folder, name)) as fh:
            columns = (yaml.safe_load(fh) or {}).get("columns") or {}
        out.update(c for c in columns.values()
                   if isinstance(c, str) and "-" in c)
    return sorted(out)


VENDOR = re.compile("|".join(VENDOR_NAMES + VENDOR_LABELS + [
    r"(?<![\w-])%s(?![\w-])" % re.escape(c) for c in _profile_columns()]), re.I)

NUMBER = r"[-$]*\d[\d,]*(?:\.\d+)?%?"
BARE_VALUE = re.compile(r"^\s*%s\s*$" % NUMBER)
# A pasted table row: four numbers with nothing but separators between them.
STAT_ROW = re.compile(r"(?:(?<=[\s|;,])|^)%s(?:(?:\s*[|;]\s*|,?\s+)%s){3}"
                      % (NUMBER, NUMBER))
# A pasted price list: a line that is a name and one number.
NAME_VALUE = re.compile(r"^\s*[A-Z][\w.'-]+(?: [A-Z][\w.'-]+)+[\s:,|-]+%s\s*$"
                        % NUMBER)


def prose_problem(text):
    """Why `text` is not plain prose, or None."""
    if VENDOR.search(text):
        return "a vendor's name or column"
    for line in text.splitlines():
        if BARE_VALUE.match(line):
            return "a value outside the board's columns"
        if STAT_ROW.search(line) or NAME_VALUE.match(line):
            return "a row of values outside the board's columns"
    return None


# --- EST$ is our price curve, so it follows MY$ -------------------------------

# Kickers and defenses are $1 in both columns (`flat_priced_pools`).
FLAT = ("K", "DST")

# Players whose MY$ prints the same are at most a dollar apart, which the curve
# makes at most this many dollars of EST$.
EST_SPREAD = 2


def est_follows_my(prices, flat=False):
    """`prices`: [(MY$, EST$ or None)] of one position pool. A vendor's prices
    under our EST$ heading are not a function of MY$."""
    if flat:
        return all(my == 1 and est in (1, None) for my, est in prices)
    levels = collections.defaultdict(list)
    for my, est in prices:
        if est is not None:
            levels[my].append(est)
    floor = None
    for my in sorted(levels, reverse=True):
        found = levels[my]
        if max(found) - min(found) > EST_SPREAD:
            return False
        if floor is not None and max(found) > floor:
            return False
        floor = min(found)
    return True


# --- workbooks ----------------------------------------------------------------

LAYOUTS = (
    ("Rank", "Name", "Team/Bye", "Pos", "Tier", "AVG", "MY$", "EST$"),
    ("Rank", "Name", "Team/Bye", "Pos", "Tier", "AVG", "MY$", "EST$", "BID"),
)
TITLES = {"OVERALL", "TEAM QB", "RUNNING BACKS", "RECEIVERS (WR + TE)",
          "KICKERS", "TEAM DEFENSE"}
POSITION = re.compile(r"^(TQB|RB|WR|TE|K|DST)\d*$")
TEAM_BYE = re.compile(r"^[A-Z]{2,3}/(\d{1,2}|-)$")
PARTS = re.compile(
    r"^(\[Content_Types\]\.xml|_rels/\.rels|docProps/(app|core)\.xml|"
    r"xl/(workbook|styles|theme/theme1|worksheets/sheet[12])\.xml|"
    r"xl/_rels/workbook\.xml\.rels)$")


def _whole(v, top):
    return isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= top


CELL_OK = {
    "Rank": lambda v: _whole(v, 999),
    "Name": lambda v: isinstance(v, str) and prose_problem(v) is None,
    "Team/Bye": lambda v: isinstance(v, str) and bool(TEAM_BYE.match(v)),
    "Pos": lambda v: isinstance(v, str) and bool(POSITION.match(v)),
    "Tier": lambda v: _whole(v, 20),
    # Points a game: a season total is far above it.
    "AVG": lambda v: isinstance(v, (int, float)) and -10 <= v <= 60,
    "MY$": lambda v: _whole(v, 200),
    "EST$": lambda v: _whole(v, 200),
    "BID": lambda v: _whole(v, 200),
}


def _scan_board(ws):
    found, active = [], {}      # active: column -> heading, or None when bad
    prices = collections.defaultdict(list)
    for row in ws.iter_rows():
        values = {c.column: c for c in row if c.value is not None}
        for col, cell in sorted(values.items()):
            if cell.value != "Rank":
                continue
            heads, at = [], col
            while at in values and (at == col or values[at].value != "Rank"):
                heads.append(values[at].value)
                at += 1
            ok = tuple(heads) in LAYOUTS
            if not ok:
                found.append(("Board!" + cell.coordinate,
                              "a column heading that is not ours"))
            for i, head in enumerate(heads):
                active[col + i] = head if ok else None
                values.pop(col + i)
        line = {}
        for col, cell in sorted(values.items()):
            if cell.value in TITLES:
                below = ws.cell(cell.row + 1, col).value
                if below == "Rank":
                    continue
            if col not in active:
                found.append(("Board!" + cell.coordinate,
                              "a value outside the board's columns"))
                continue
            head = active[col]
            if head is None:
                continue
            if cell.data_type == "f" or not CELL_OK[head](cell.value):
                found.append(("Board!" + cell.coordinate,
                              "not the kind of value %s holds" % head))
                continue
            if head == "Rank":
                line = {}
            line[head] = cell.value
            # Our guide picks one of the two dollar columns, or the minimum.
            if head == "BID" and cell.value not in (
                    1, line.get("MY$"), line.get("EST$")):
                found.append(("Board!" + cell.coordinate,
                              "not the kind of value BID holds"))
            if head == "EST$" and "Pos" in line and "MY$" in line:
                pos = POSITION.match(line["Pos"]).group(1)
                prices[pos].append((line["MY$"], cell.value))
    for pos, pairs in sorted(prices.items()):
        if not est_follows_my(pairs, pos in FLAT):
            found.append(("Board, %s" % pos, "EST$ does not follow MY$"))
    return found


def _scan_prose_sheet(ws):
    found = []
    for row in ws.iter_rows():
        for cell in row:
            if cell.value is None:
                continue
            why = (prose_problem(cell.value)
                   if isinstance(cell.value, str) and cell.data_type != "f"
                   else "a value outside the board's columns")
            if why:
                found.append(("%s!%s" % (ws.title, cell.coordinate), why))
    return found


SHEETS = {"Board": _scan_board, "Key & Intel": _scan_prose_sheet}


def scan_xlsx(data):
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            parts = {n: z.read(n) for n in z.namelist()}
        wb = openpyxl.load_workbook(io.BytesIO(data))
    except Exception:
        return [("the file", "not a workbook this guard can read")]
    found = [("part %s" % n, "a part no render of ours has (a comment, a "
              "picture, a link or a third sheet)")
             for n in sorted(parts) if not PARTS.match(n)]
    for name, xml in sorted(parts.items()):
        if VENDOR.search(xml.decode("utf-8", "replace")):
            found.append(("part %s" % name, "a vendor's name or column"))
    for ws in wb.worksheets:
        scan = SHEETS.get(ws.title)
        if scan is None:
            found.append(("a sheet", "a sheet no render of ours has"))
            continue
        if ws.sheet_state != "visible" or any(
                d.hidden for dims in (ws.row_dimensions, ws.column_dimensions)
                for d in dims.values()):
            found.append((ws.title, "something hidden"))
        found.extend(scan(ws))
    return found


# --- PDFs ---------------------------------------------------------------------

STREAM = re.compile(rb"<<((?:(?!>>).)*)>>\s*stream\r?\n(.*?)endstream", re.S)
TEXT = re.compile(r"\(((?:\\.|[^\\()])*)\)\s*Tj")
# Ways to put something on a page that `TEXT` does not read.
UNREAD = re.compile(r"(\]\s*TJ|>\s*Tj|\)\s*['\"]|\bDo\b|\bBI\b)")
UNREAD_OBJECT = re.compile(
    rb"/(EmbeddedFile|ObjStm|Annots?|XFA|JavaScript|Encrypt)\b|/Subtype\s*/(Image|Form)\b")
BOARD_HEADS = ["#", "PLAYER", "TM/BYE", "MY$", "EST$", "PAID"]
POSITION_KEYS = {"TQB", "RB", "WR", "TE", "KICKERS", "TEAM DEFENSE"}
MANAGEMENT_LABELS = {
    "MY ROSTER", "SLOT", "PLAYER", "$", "TQB", "RB", "W/T", "FLEX", "K", "DST",
    "BN", "SPENT", "LEFT", "LEFT*", "SILENT AUCTION (RD 1)", "BID", "RANK",
    "TIE", "TIE1+", "TIE2+", "BUMP", "LIVE", "DISCR", "DISCR*", "DISCR.",
    "PICK RANGE", "MY BID", "LEAGUE SPEND"}
MANAGEMENT_VALUE = re.compile(
    r"^(\$\d{1,3}|\$\d+\.\d\d/ea|\d{1,2}(-\d{1,2})?|\d{1,3}%|\d(,\d)*|"
    r"'\d\d([, ]+'\d\d)*|\d+ SLOTS|T\d\d|-|[A-Z]{2,3}( - [A-Z]{2,3})?)$")
DOLLARS = re.compile(r"^\$(\d{1,3})$")


def _content(head, body):
    """One stream's bytes as text, or None when it is packed some other way."""
    names = re.findall(rb"/(\w+Decode)", head)
    body = body.strip(b"\r\n")
    for name in names:
        if name == b"ASCII85Decode":
            body = base64.a85decode(re.sub(rb"~>\s*$", b"", body))
        elif name == b"FlateDecode":
            body = zlib.decompress(body)
        else:
            return None
    return body.decode("cp1252", "replace")


def _unescape(text):
    text = re.sub(r"\\([0-7]{1,3})",
                  lambda m: bytes([int(m.group(1), 8)]).decode("cp1252", "replace"),
                  text)
    return re.sub(r"\\(.)", r"\1", text).replace("\u2014", "-")


def _scan_board_page(strings):
    """A page of players: the headings, then `# name team/bye $my $est` rows,
    in the order the renderer draws them. Returns (findings, prices by half)."""
    found, halves, rest, i = [], [], [], 0
    while i < len(strings):
        if strings[i] == "#":
            if strings[i:i + 6] != BOARD_HEADS:
                found.append("a column heading that is not ours")
            halves.append([])
            i += 1
            while i < len(strings) and not strings[i].isdigit():
                if strings[i] not in BOARD_HEADS:
                    rest.append(strings[i])
                i += 1
            continue
        row = strings[i:i + 5]
        my = DOLLARS.match(row[3]) if len(row) == 5 else None
        est = DOLLARS.match(row[4]) if len(row) == 5 else None
        if halves and my and row[0].isdigit() and TEAM_BYE.match(row[2]) and (
                est or row[4] == "-"):
            if prose_problem(row[1]):
                found.append("not the kind of value PLAYER holds")
            halves[-1].append((int(my.group(1)),
                               int(est.group(1)) if est else None))
            i += 5
            continue
        rest.append(strings[i])
        i += 1
    for text in rest:
        why = prose_problem(text)
        if why is None and not re.search("[a-z]", text) \
                and text.strip() and text not in POSITION_KEYS:
            why = "a column heading that is not ours"
        if why:
            found.append(why)
    return found, halves


def _scan_management_page(strings):
    found = []
    for text in strings:
        if text in MANAGEMENT_LABELS or MANAGEMENT_VALUE.match(text) \
                or not text.strip():
            continue
        why = prose_problem(text)
        if why is None and not re.search("[a-z]", text):
            why = "a column heading that is not ours"
        if why:
            found.append(why)
    return found


def scan_pdf(data):
    if not data.startswith(b"%PDF-"):
        return [("the file", "not a PDF this guard can read")]
    found = []
    if UNREAD_OBJECT.search(data):
        found.append(("the file", "something this guard can't read (a picture, "
                      "an attachment, a note)"))
    # Its title, bookmarks and so on. The pages are read below.
    if VENDOR.search(STREAM.sub(b" ", data).decode("latin-1")):
        found.append(("the file", "a vendor's name or column"))
    streams = STREAM.findall(data)
    if len(streams) != len(re.findall(rb"\bendstream\b", data)) or not streams:
        found.append(("the file", "a page this guard can't read"))
    prices = collections.defaultdict(list)
    for n, (head, body) in enumerate(streams, 1):
        place = "page %d" % n
        try:
            text = _content(head, body)
        except (ValueError, zlib.error):
            text = None
        # What the strings hold is not an operator.
        if text is None or UNREAD.search(TEXT.sub("", text)) \
                or len(TEXT.findall(text)) != len(re.findall(r"\bTj\b", text)):
            found.append((place, "a page this guard can't read"))
            continue
        strings = [_unescape(s) for s in TEXT.findall(text)]
        if not strings:
            continue
        title = re.sub(r" \(cont\.\)$", "", strings[0])
        if title == "Auction Management":
            found.extend((place, why) for why in _scan_management_page(strings))
            continue
        whys, halves = _scan_board_page(strings)
        found.extend((place, why) for why in whys)
        for side, half in enumerate(halves):
            # The two halves of the K and DST page are two lists.
            prices[title, side if "Kickers" in title else 0].extend(half)
    for (title, _side), pairs in sorted(prices.items()):
        # The Overall Board repeats the players of the other pages, across
        # positions, which one curve need not price alike.
        if title != "Overall Board" and not est_follows_my(
                pairs, "Kickers" in title):
            found.append(("a board", "EST$ does not follow MY$"))
    return found


# --- the tracked files --------------------------------------------------------

def scan(name, data):
    """[(file, place, why)] for one file. Never holds what was found."""
    kind = os.path.splitext(name)[1].lower()
    scanner = {".xlsx": scan_xlsx, ".pdf": scan_pdf}.get(kind)
    hits = scanner(data) if scanner else [
        ("the file", "only .xlsx and .pdf renders belong here")]
    return [(name, place, why) for place, why in dict.fromkeys(hits)]


def tracked(repo):
    """{path: bytes} of output/'s files as git's index has them."""
    def git(*args):
        return subprocess.run(["git", "-C", str(repo)] + list(args),
                              stdout=subprocess.PIPE, check=True).stdout
    out = {}
    for entry in git("ls-files", "-s", "-z", "--",
                     ":(top,icase)output").split(b"\0"):
        if entry:
            meta, path = entry.split(b"\t", 1)
            out[path.decode("utf-8", "replace")] = git(
                "cat-file", "blob", meta.split()[1].decode("ascii"))
    return out


def report(findings):
    """One line a file and kind of finding, with the first place."""
    lines = collections.OrderedDict()
    for name, place, why in findings:
        lines.setdefault((name, why), []).append(place)
    return "\n  ".join("%s: %s (%s%s)" % (
        name, why, places[0],
        ", and %d more" % (len(places) - 1) if places[1:] else "")
        for (name, why), places in lines.items())


def test_no_vendor_columns_or_values_in_tracked_output():
    if not os.path.lexists(os.path.join(ROOT, ".git")):
        pytest.skip("not a git checkout, so nothing says what is tracked")
    findings = [hit for name, data in sorted(tracked(ROOT).items())
                for hit in scan(name, data)]
    if findings:
        pytest.fail(
            "output/ is public, and this is not on the list of what our renders "
            "hold (the content is never shown):\n  %s\nUnstage the file. If it "
            "is a new column of our own, check that no vendor's number is in "
            "it, then add it to tests/test_output_guard.py."
            % report(findings), pytrace=False)


# --- the guard itself, on made-up files ---------------------------------------
#
# Every player and number below is invented. The good files come from the real
# renderers, so a change to a layout shows here, not in August.

LG = load_league("leagues/sffl/2026.yaml")


def _rows(est=lambda my: 2.0 * my ** 0.65):
    rows = []
    for pos, count, top in (("RB", 60, 50), ("WR", 70, 55), ("TE", 20, 20),
                            ("TQB", 32, 40), ("K", 32, 1), ("DST", 32, 1)):
        for i in range(count):
            my = 1.0 if top == 1 else max(1.0, top - 0.9 * i)
            rows.append(BoardRow(
                rank=len(rows) + 1, name="%s Madeup%s" % (pos.title(), chr(97 + i % 26)),
                team="GB", bye=11, pos=pos, tier=1 + i // 15,
                avg_pts=20.0 - 0.2 * i, my_dollars=my,
                est_price=None if est is None
                else 1.0 if top == 1 else float(est(my))))
    rows.sort(key=lambda r: -r.my_dollars)
    return rows


def _xlsx(tmp_path, change=None, **kw):
    path = str(tmp_path / "board.xlsx")
    render_xlsx(LG, _rows(**kw), path)
    if change:
        wb = openpyxl.load_workbook(path)
        change(wb)
        wb.save(path)
    with open(path, "rb") as fh:
        return fh.read()


def _pdf(tmp_path, **kw):
    path = str(tmp_path / "board.pdf")
    render_pdf(LG, _rows(**kw), path)
    with open(path, "rb") as fh:
        return fh.read()


def _whys(name, data):
    return {why for _name, _place, why in scan(name, data)}


@pytest.mark.parametrize("est", [lambda my: 2.0 * my ** 0.65, None])
def test_our_own_renders_pass(tmp_path, est):
    assert scan("output/b.xlsx", _xlsx(tmp_path, est=est)) == []
    assert scan("output/b.xlsx", _xlsx(tmp_path, lambda wb: None, est=est)) == []
    assert scan("output/b.pdf", _pdf(tmp_path, est=est)) == []


def _sample_heading(name):
    with open(os.path.join(ROOT, "tests", "fixtures", name)) as fh:
        return fh.readline().strip().split(",")


def _vendor_sheet(name):
    """A workbook sheet laid out as a vendor's export, with made-up numbers."""
    heading = _sample_heading(name)

    def change(wb):
        del wb["Board"]
        ws = wb.create_sheet("Board", 0)
        ws.append(heading)
        for n in range(5):
            ws.append([n + 1, "GB", "Madeup Player", "RB"]
                      + [7.5 + n] * (len(heading) - 4))
    return change


def _head(text):
    def change(wb):
        wb["Board"]["I2"] = text
    return change


def _put(cell, value, sheet="Board"):
    def change(wb):
        wb[sheet][cell] = value
    return change


def _swap_est(wb):
    # The same numbers, dealt out in another order, as a vendor's would fall.
    ws = wb["Board"]
    cells = [ws.cell(r, 8) for r in range(3, 60)]
    values = [c.value for c in cells]
    for cell, value in zip(cells, values[::-1]):
        cell.value = value


def _kicker_price(wb):
    row = next(r for r in wb["Board"].iter_rows() if any(
        c.value == "K1" for c in r))
    at = [c.value for c in row].index("K1")
    row[at + 4].value = row[at + 5].value = 2


def _hide(wb):
    wb["Key & Intel"].sheet_state = "hidden"


def _comment(wb):
    from openpyxl.comments import Comment
    wb["Board"]["B3"].comment = Comment("made up", "x")


HEADING = "a column heading that is not ours"
OUTSIDE = "a value outside the board's columns"
ROW = "a row of values outside the board's columns"
NAMED = "a vendor's name or column"


@pytest.mark.parametrize("change,why", [
    (_vendor_sheet("draftsharks_sample.csv"), HEADING),
    (_vendor_sheet("footballguys_sample.csv"), OUTSIDE),
    (_head("ADP"), HEADING),
    (_head("Value"), HEADING),                  # no vendor word needed
    (_put("J2", "THEIR$"), HEADING),            # in the spacer, next to ours
    (_put("J5", 12), OUTSIDE),                  # a value with no heading
    (_put("AE5", "made up"), OUTSIDE),
    (_put("H5", 12.4), "not the kind of value EST$ holds"),
    (_put("H5", "=G5"), "not the kind of value EST$ holds"),
    (_put("F5", 211.4), "not the kind of value AVG holds"),
    (_put("B5", "Madeup Player 12"), "not the kind of value Name holds"),
    (_put("I5", 199), "not the kind of value BID holds"),
    (_swap_est, "EST$ does not follow MY$"),
    (_kicker_price, "EST$ does not follow MY$"),
    (_put("A60", 12.4, "Key & Intel"), OUTSIDE),
    (_put("A60", "$12", "Key & Intel"), OUTSIDE),
    (_put("A60", "Madeup Player 16 201 940.5 7.2", "Key & Intel"), ROW),
    (_put("A60", "Madeup Player $12", "Key & Intel"), ROW),
    (_put("A60", "Tiers by FantasyPros.", "Key & Intel"), NAMED),
    (_put("A60", "Sorted on rush-yds first.", "Key & Intel"), NAMED),
    (lambda wb: wb.create_sheet("Extract"), "a sheet no render of ours has"),
    (_hide, "something hidden"),
    (_comment, "a part no render of ours has (a comment, a picture, a link or "
               "a third sheet)"),
])
def test_a_bad_workbook_fails(tmp_path, change, why):
    assert why in _whys("output/b.xlsx", _xlsx(tmp_path, change))


@pytest.mark.parametrize("label", ["THEIR$", "ADP", "VALUE"])
def test_a_pdf_with_another_heading_fails(tmp_path, monkeypatch, label):
    real = pdf_mod.Sheet.col_header

    def header(self, x, y):
        real(self, x, y)
        self.c.drawString(x + 195, y, label)

    monkeypatch.setattr(pdf_mod.Sheet, "col_header", header)
    assert _whys("output/b.pdf", _pdf(tmp_path)) == {
        HEADING if label == "VALUE" else NAMED}


def test_a_pdf_with_another_column_of_values_fails(tmp_path, monkeypatch):
    real = pdf_mod.Sheet.row

    def row(self, x, y, rank, r, zebra):
        real(self, x, y, rank, r, zebra)
        self.c.drawString(x + 195, y, "12.4")

    monkeypatch.setattr(pdf_mod.Sheet, "row", row)
    assert OUTSIDE in _whys("output/b.pdf", _pdf(tmp_path))


def test_a_pdf_with_someone_elses_prices_under_est_fails(tmp_path):
    # What the 2026-08-04 layout POC did on its kickers page: MY$ a flat $1
    # beside prices that were not.
    steps = iter(range(10 ** 6))
    data = _pdf(tmp_path, est=lambda my: 1 + next(steps) % 9)
    assert _whys("output/b.pdf", data) == {"EST$ does not follow MY$"}


def _drawn(tmp_path, draw, compress=0):
    path = str(tmp_path / "drawn.pdf")
    c = canvas.Canvas(path, pageCompression=compress)
    c.drawString(20, 700, "Overall Board")
    draw(c)
    c.showPage()
    c.save()
    with open(path, "rb") as fh:
        return fh.read()


@pytest.mark.parametrize("compress", [0, 1])
def test_a_vendor_table_in_a_pdf_fails_packed_or_not(tmp_path, compress):
    def draw(c):
        for n, text in enumerate(_sample_heading("draftsharks_sample.csv")):
            c.drawString(20, 680 - 10 * n, text)
        c.drawString(200, 680, "Madeup Player 16 201 940.5 7.2")
    data = _drawn(tmp_path, draw, compress)
    assert {NAMED, ROW} <= _whys("output/b.pdf", data)
    assert scan("output/b.pdf", _drawn(tmp_path, lambda c: None, compress)) == []


def test_a_pdf_page_it_cannot_read_fails(tmp_path):
    data = _drawn(tmp_path, lambda c: c.drawString(20, 600, "made up words"))
    unread = "a page this guard can't read"
    assert _whys("output/b.pdf", data) == set()
    for other in (b"<6d616465> Tj", b"[(made up)] TJ", b"(made up words) '"):
        assert unread in _whys("output/b.pdf", data.replace(
            b"(made up words) Tj", other))
    assert unread in _whys("output/b.pdf", data.replace(b"endstream", b"end"))
    assert _whys("output/b.pdf", data + b"/Subtype /Image") == {
        "something this guard can't read (a picture, an attachment, a note)"}


@pytest.mark.parametrize("name", ["output/rankings.csv", "output/notes.txt",
                                  "output/deep/extract.json", "output/plain"])
def test_any_other_kind_of_file_fails(name):
    assert _whys(name, b"") == {"only .xlsx and .pdf renders belong here"}


def test_a_broken_file_fails():
    assert scan("output/b.xlsx", b"not a zip") and scan("output/b.pdf", b"no")


def test_only_a_folder_without_git_is_skipped(tmp_path, monkeypatch):
    monkeypatch.setitem(globals(), "ROOT", str(tmp_path))
    ends = (pytest.skip.Exception, subprocess.CalledProcessError)
    for end in ends:
        # Both are caught, or a wrong skip would skip this test too.
        with pytest.raises(ends) as exc:
            test_no_vendor_columns_or_values_in_tracked_output()
        assert exc.type is end
        (tmp_path / ".git").write_text("gitdir: /nonexistent\n")


def test_a_staged_file_is_read_and_a_finding_never_quotes_it(tmp_path):
    repo = tmp_path / "repo"
    (repo / "output").mkdir(parents=True)
    data = _xlsx(tmp_path, _put("J5", "SENTINEL-7Q"))
    (repo / "output" / "new.xlsx").write_bytes(data)
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    assert tracked(repo) == {}                  # on disk, not staged
    subprocess.run(["git", "-C", str(repo), "add", "output/new.xlsx"],
                   check=True)
    # What is staged counts, not what the folder holds by now.
    (repo / "output" / "new.xlsx").write_bytes(b"")
    files = tracked(repo)
    assert files == {"output/new.xlsx": data}
    findings = scan("output/new.xlsx", files["output/new.xlsx"])
    assert OUTSIDE in report(findings)
    assert "SENTINEL" not in report(findings)
