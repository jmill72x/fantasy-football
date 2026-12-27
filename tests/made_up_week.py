"""One made-up NFL week with games on Thursday, Saturday, Sunday and Monday,
a team on a bye and a game that was postponed. Shared by test_game_times.py.

Week 5 of 2026 (Wed 2026-10-07 to Tue 10-13). Every player is invented; the
pages have CBS's layout, with the stat cells of the constructed fixtures, and
`POINTS` stands in for the scoring. The Broncos' game was moved from Saturday
to Monday night.

`page_tag` writes the date CBS puts on a free agent the way CBS does: he clears
in the next night's run, or, once his game comes before that run, on the
Wednesday after the week. (Checked on 29 archived days, 2026-12-26: 23,303 of
23,303 rows of teams whose kickoff was known.)
"""

import datetime

WEEK, WEEK1 = 5, datetime.date(2026, 9, 9)
NEXT_WEEK = datetime.date(2026, 10, 14)

THU, SAT, SUN, LATE, MON = (
    "Thurs 8:15pm EDT", "Sat 4:30pm EDT", "Sun 1:00pm EDT", "Sun 4:25pm EDT",
    "Mon 8:15pm EDT")
_DAY = {"Thu": 8, "Sat": 10, "Sun": 11, "Mon": 12}

# team -> (opponent, kickoff). GB at CHI on Thursday and TB at CAR on Monday
# have nobody of Jeff's in them.
GAMES = {
    "PHI": ("@HOU", THU), "HOU": ("PHI", THU),
    "GB": ("@CHI", THU), "CHI": ("GB", THU),
    "IND": ("@CIN", SAT), "CIN": ("IND", SAT),
    "MIA": ("@LAC", SUN), "LAC": ("MIA", SUN),
    "KC": ("LV", LATE), "LV": ("@KC", LATE),
    "DET": ("@NYG", MON), "NYG": ("DET", MON),
    "DEN": ("BUF", MON), "BUF": ("@DEN", MON),          # postponed
    "TB": ("@CAR", MON), "CAR": ("TB", MON),
    "SEA": ("BYE", None),
}

STARTERS = [
    ("Eagles", "TQB", "PHI"), ("Abe Alder", "RB", "IND"),
    ("Ben Birch", "WR", "HOU"), ("Cal Cedar", "WR", "DET"),
    ("Dan Dogwood", "WR", "LAC"), ("Eli Elm", "TE", "MIA"),
    ("Fay Fir", "K", "CIN"), ("Broncos", "DST", "DEN")]
BENCH = [
    ("Lions", "TQB", "DET"), ("Gus Gum", "RB", "NYG"),
    ("Hal Hickory", "RB", "SEA"), ("Ike Ivy", "K", "KC"),
    ("Jon Juniper", "WR", "LV")]
FREE = [
    ("Kit Katsura", "RB", "CHI"),       # Thursday, in a game Jeff has nobody in
    ("Lee Larch", "RB", "CIN"),         # Saturday
    ("Max Maple", "WR", "LAC"),         # Sunday
    ("Ned Nutmeg", "WR", "CAR"),        # Monday, in a game Jeff has nobody in
    ("Bills", "DST", "BUF")]            # Monday, postponed
POINTS = {
    "Eagles": 18, "Abe Alder": 9, "Ben Birch": 5, "Cal Cedar": 8,
    "Dan Dogwood": 7, "Eli Elm": 6, "Fay Fir": 6, "Broncos": 5,
    "Lions": 15, "Gus Gum": 4, "Hal Hickory": 0, "Ike Ivy": 8,
    "Jon Juniper": 5.5,
    "Kit Katsura": 14, "Lee Larch": 13, "Max Maple": 12, "Ned Nutmeg": 11,
    "Bills": 7}

_STATS = {
    "TQB": ("cbs_weekly_tqb", "TQB"), "K": ("cbs_weekly_k", "K"),
    "DST": ("cbs_weekly_dst", "DST"), "RB": ("cbs_weekly_tab_rbwrte", "RB-WR-TE"),
    "WR": ("cbs_weekly_tab_rbwrte", "RB-WR-TE"),
    "TE": ("cbs_weekly_tab_rbwrte", "RB-WR-TE")}


def at(text):
    return datetime.datetime.strptime("2026-10-" + text, "%Y-%m-%d %H:%M")


def page_tag(team, now, games=GAMES):
    tomorrow = now.date() + datetime.timedelta(days=1)
    kickoff = games[team][1]
    day = kickoff and datetime.date(2026, 10, _DAY[kickoff[:3]])
    # Claims run on Tuesday to Saturday nights: Wednesday to Sunday mornings.
    clears = (tomorrow if 2 <= tomorrow.weekday() <= 6
              and (day is None or day >= tomorrow) else NEXT_WEEK)
    return "W (%d/%d)" % (clears.month, clears.day)


def team_page(starters=STARTERS, bench=BENCH, games=GAMES, kickoffs=None,
              week=WEEK):
    """The team page's text. `kickoffs` replaces a player's own line; None
    there leaves it out."""
    out = ["YEAR", "2026", "WEEK", str(week), ""]
    for i, (name, pos, team) in enumerate(list(starters) + list(bench)):
        if i == len(starters):
            out.append("RESERVES")
        opponent, line = games[team]
        line = (kickoffs or {}).get(name, line)
        tail = "\t\t7\t45\t---\t---\t90%\t50%\t10.00\t10.00\t10.00"
        row = "\t%s\t%s %s • %s\t%s\t" % (pos, name, pos, team, opponent)
        ident = "id=%d" % (700001 + i)
        if opponent == "BYE":
            out += ["", "%s\t%s%s" % (ident, row, tail)]
        else:
            out += ["", row] + ([line] if line else []) + [ident + tail]
    out.append("ACTIVE: %d RESERVE: %d\n" % (len(starters), len(bench)))
    return "\n".join(out)


def projection_pages(now, games=GAMES, tags=None):
    """{group: text}. `tags` replaces a free agent's own tag."""
    out = {}
    players = [(p, "Mine...") for p in STARTERS + BENCH]
    players += [(p, None) for p in FREE]
    for i, ((name, pos, team), owner) in enumerate(players):
        fixture, group = _STATS[pos]
        with open("tests/fixtures/%s.txt" % fixture) as fh:
            stats = fh.readline().rstrip("\n").split("\t")[5:]
        stats[1] = "12"                                     # the BYE column
        avail = owner or (tags or {}).get(name, page_tag(team, now, games))
        out.setdefault(group, []).append("\t".join(
            ["id=%d" % (700001 + i), "", avail,
             "%s %s • %s" % (name, pos, team), games[team][0]] + stats))
    return dict((g, "\n".join(rows) + "\n") for g, rows in out.items())
