"""The RB/FLEX replacement test stated in advance on 2026-08-28.

NEXT.md, "The RB positional gap": if the mid-tier RBs the room bought at +$10
over model fail to clear flex replacement's weekly output, the board's fade was
an edge worth keeping; if they beat it comfortably, the shared FLEX replacement
(or the calibration) understates RBs and the split ships for 2027.

How each open word of that sentence is read - and why every reading is printed
rather than one picked - is in
docs/superpowers/specs/2026-12-16-rb-flex-replacement-test.md, written before
the first run. In short:

  over model     EST$ and MY$, each: the RBs with paid - model >= $10
  mid-tier       all of them, and without round-one prices (paid $26+)
  weekly output  points per available week (bye left out, a missed game is 0)
                 and points per game played
  replacement    realized: the league's starter rule on 2026's own CBS points;
                 model: the board's FLEX replacement / season_games
  verdict        FAIL: mean below replacement. CLEAR: mean above and more than
                 half individually above. MIXED otherwise.

Inputs: the board CSV `sffl value --market ... --out` writes, the auction's
prices, and a `sffl gamelogs` folder. The report names players and their
points, which are CBS data: print it, keep it in private notes, never commit
it.
"""

import csv
import math
import os
from types import SimpleNamespace

from sffl import gamelogs, value
from sffl.identity import normalize_name
from sffl.weekly import load_weekly

FLEX = ("RB", "WR", "TE")
THRESHOLD = 10.0
ROUND_ONE = 26.0
MODELS = (("EST$", "est_price"), ("MY$", "dollars"))


def load_board(path):
    """Rows of a `value --out` CSV, numbers as floats."""
    out = []
    with open(path, newline="") as fh:
        for row in csv.DictReader(fh):
            if row.get("est_price", "") == "":
                raise ValueError(
                    "%s has no est_price for %r: write the board with "
                    "--market so EST$ exists" % (path, row["name"]))
            out.append({
                "name": row["name"], "team": row["team"], "pos": row["pos"],
                "season_points": float(row["season_points"]),
                "vorp": float(row["vorp"]),
                "dollars": float(row["dollars"]),
                "est_price": float(row["est_price"]),
            })
    return out


def model_flex_replacement(board):
    """The board's FLEX replacement level in season points.

    Any FLEX player above replacement has vorp = points - level, so the level
    is points - vorp; every such player must agree (the CSV rounds to 0.01).
    """
    levels = [r["season_points"] - r["vorp"] for r in board
              if r["pos"] in FLEX and r["vorp"] > 0]
    if not levels:
        raise ValueError("no FLEX player on the board is above replacement")
    if max(levels) - min(levels) > 0.05:
        raise ValueError("the board's FLEX replacement is not one level: "
                         "%.2f to %.2f" % (min(levels), max(levels)))
    return sum(levels) / len(levels)


def player_rates(lines, byes, weeks):
    """{player_id: record} over the covered weeks.

    A record has name, pos, team (his latest row's), total, games, avail
    (covered weeks minus his team's bye weeks), per_week (total / avail) and
    per_game (total / games).
    """
    covered = set(weeks)
    by_id = {}
    for ln in lines:
        if ln.week not in covered:
            continue
        by_id.setdefault(ln.player_id, []).append(ln)
    out = {}
    for pid, rows in by_id.items():
        rows.sort(key=lambda r: r.week)
        last = rows[-1]
        bye_weeks = byes.get(last.team, set()) & covered
        avail = len(covered) - len(bye_weeks)
        total = sum(r.cbs_fpts for r in rows)
        out[pid] = {
            "name": last.name, "pos": last.pos, "team": last.team,
            "total": total, "games": len(rows), "avail": avail,
            "per_week": total / avail if avail else 0.0,
            "per_game": total / len(rows),
        }
    return out


def realized_replacement(lg, rates, key="per_week", min_games=0):
    """The league's starter rule applied to realized points.

    Ranks every RB/WR/TE with at least `min_games` games by `key`, selects
    the 12 x 5 flex starters with the RB and WR floors exactly as
    `value.replacement_levels` does, and returns {"level", "rb_left",
    "wrte_left", "starters": {pos: n}}: the best player left out overall,
    the best RB left out, and the best WR or TE left out.
    """
    recs = [SimpleNamespace(pos=r["pos"], stats={"_season_points": r[key]})
            for r in rates.values()
            if r["pos"] in FLEX and r["games"] >= min_games]
    recs.sort(key=lambda p: p.stats["_season_points"], reverse=True)
    depth = lg.teams * lg.flex_slots
    if len(recs) <= depth:
        raise ValueError("only %d FLEX players to fill %d starting spots"
                         % (len(recs), depth))
    chosen = value._select_flex_starters(lg, recs, depth)
    left = [recs[i] for i in range(len(recs)) if i not in chosen]
    starters = {}
    for i in chosen:
        starters[recs[i].pos] = starters.get(recs[i].pos, 0) + 1

    def best(positions):
        pts = [p.stats["_season_points"] for p in left if p.pos in positions]
        return max(pts) if pts else None

    return {"level": left[0].stats["_season_points"],
            "rb_left": best(("RB",)), "wrte_left": best(("WR", "TE")),
            "starters": starters}


def overpaid_rbs(board, prices, model_key, threshold=THRESHOLD):
    """Priced RBs with paid - board[model_key] >= threshold, highest first.

    `prices` is `fit.load_prices`' map (normalized name -> price). Returns
    dicts with name, team, paid, my, est and over.
    """
    out = []
    seen = set()
    for r in board:
        key = normalize_name(r["name"])
        if r["pos"] != "RB" or key not in prices or key in seen:
            continue
        seen.add(key)
        paid = float(prices[key])
        over = paid - r[model_key]
        if over >= threshold:
            out.append({"name": r["name"], "team": r["team"], "paid": paid,
                        "my": r["dollars"], "est": r["est_price"],
                        "over": over})
    out.sort(key=lambda x: -x["over"])
    return out


def match_rates(name, rates):
    """The game-log record for a board RB, by normalized name among RB/WR/TE.

    Returns (record, note): record is None when no row matches ("no rows")
    or more than one player does ("ambiguous").
    """
    key = normalize_name(name)
    hits = [r for r in rates.values()
            if r["pos"] in FLEX and normalize_name(r["name"]) == key]
    if len(hits) == 1:
        return hits[0], ""
    return None, "ambiguous" if hits else "no rows"


def verdict(values, level):
    """FAIL, CLEAR or MIXED for a set's values against a replacement level."""
    if not values:
        return "EMPTY"
    mean = sum(values) / len(values)
    above = sum(1 for v in values if v > level)
    if mean < level:
        return "FAIL"
    if mean > level and above * 2 > len(values):
        return "CLEAR"
    return "MIXED"


def run(lg, board, prices, logs_dir, threshold=THRESHOLD):
    """The full report as a list of lines."""
    weeks = gamelogs.read_weeks(logs_dir)
    byes = gamelogs.read_byes(logs_dir)
    lines = []
    for pos in FLEX:
        path = os.path.join(logs_dir, "%s.csv" % pos)
        if os.path.isfile(path):
            lines.extend(load_weekly(path))
    rates = player_rates(lines, byes, weeks)
    half = int(math.ceil(len(weeks) / 2.0))

    real_week = realized_replacement(lg, rates, "per_week")
    real_game = realized_replacement(lg, rates, "per_game", min_games=half)
    model_level = model_flex_replacement(board) / float(lg.season_games)

    out = ["RB/FLEX replacement test (stated 2026-08-28; readings: "
           "docs/superpowers/specs/2026-12-16-rb-flex-replacement-test.md)",
           "weeks covered: %s (%d)" % (_ranges(weeks), len(weeks)),
           "",
           "replacement, points per week:",
           "  realized, per available week  %6.2f   (best RB left out %s, "
           "best WR/TE left out %s; starters %s)"
           % (real_week["level"], _num(real_week["rb_left"]),
              _num(real_week["wrte_left"]), _counts(real_week["starters"])),
           "  realized, per game (>= %d games) %5.2f   (best RB left out %s, "
           "best WR/TE left out %s)"
           % (half, real_game["level"], _num(real_game["rb_left"]),
              _num(real_game["wrte_left"])),
           "  model (board FLEX / %d games) %6.2f   projected, calibrated: "
           "reference only" % (lg.season_games, model_level)]

    for label, key in MODELS:
        chosen = overpaid_rbs(board, prices, key, threshold)
        out += ["", "RBs paid >= $%.0f over %s: %d" % (threshold, label,
                                                       len(chosen))]
        if not chosen:
            continue
        out.append("  %-24s %5s %6s %6s %6s %7s %6s %6s %s"
                   % ("player", "paid", "MY$", "EST$", "over", "per wk",
                      "games", "per g", ""))
        week_vals = {"all": [], "mid": []}
        game_vals = {"all": [], "mid": []}
        for c in chosen:
            rec, note = match_rates(c["name"], rates)
            tags = []
            if c["paid"] >= ROUND_ONE:
                tags.append("round one")
            if rec is None:
                tags.append(note)
                if note == "no rows":
                    # Pre-stated: a week he did not play counts as 0.
                    per_week, per_game, games = 0.0, None, 0
                else:
                    out.append("  %-24s %5.0f %6.2f %6.2f %+6.2f   (%s: left "
                               "out)" % (c["name"][:24], c["paid"], c["my"],
                                         c["est"], c["over"], note))
                    continue
            else:
                per_week, per_game, games = (rec["per_week"], rec["per_game"],
                                             rec["games"])
            out.append("  %-24s %5.0f %6.2f %6.2f %+6.2f %7.2f %6d %6s %s"
                       % (c["name"][:24], c["paid"], c["my"], c["est"],
                          c["over"], per_week, games, _num(per_game),
                          ", ".join(tags)))
            for bucket in ("all", "mid") if c["paid"] < ROUND_ONE else ("all",):
                week_vals[bucket].append(per_week)
                if per_game is not None and games >= half:
                    game_vals[bucket].append(per_game)
        for bucket, name in (("all", "every RB in the set"),
                             ("mid", "without round one ($26+)")):
            out.append("  %s:" % name)
            out.append(_verdict_line("per available week vs realized",
                                     week_vals[bucket], real_week["level"]))
            out.append(_verdict_line("per game (>= %d games) vs realized"
                                     % half, game_vals[bucket],
                                     real_game["level"]))
            out.append(_verdict_line("per available week vs model",
                                     week_vals[bucket], model_level))
    return out


def _verdict_line(label, values, level):
    if not values:
        return "    %-38s n=0" % label
    mean = sum(values) / len(values)
    above = sum(1 for v in values if v > level)
    share = (mean - level) / level * 100.0 if level else float("nan")
    return ("    %-38s n=%-2d mean %6.2f vs %6.2f  margin %+6.2f (%+.0f%%)  "
            "above %d of %d  -> %s"
            % (label, len(values), mean, level, mean - level, share, above,
               len(values), verdict(values, level)))


def _num(v):
    return "-" if v is None else "%.2f" % v


def _counts(d):
    return " ".join("%s %d" % (k, d[k]) for k in sorted(d))


def _ranges(weeks):
    if not weeks:
        return "none"
    parts = []
    start = prev = weeks[0]
    for w in weeks[1:] + [None]:
        if w is not None and w == prev + 1:
            prev = w
            continue
        parts.append(str(start) if start == prev else "%d-%d" % (start, prev))
        if w is not None:
            start = prev = w
    return ", ".join(parts)
