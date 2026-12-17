"""Choose the replacement-level policy by fitting against real auction prices.

The league paid 156 real prices in 2025. Rather than picking a policy by
preference, score both against what actually happened and report the error so a
poor fit is visible.

Name reconciliation happens at price-load time: `load_prices` maps each
hand-typed roster name through `identity/aliases.yaml` (via `sffl.identity.
Resolver`) before it becomes a lookup key, so `score_fit`/`choose_policy` only
ever compare already-canonical names and need no resolver of their own.
"""

import csv
import warnings
from typing import Dict

import yaml

from sffl.identity import NFL_TEAMS, Resolver, normalize_name
from sffl.value import POOLS, _pool_of, assign_dollars, assign_vorp, replacement_levels

POLICIES = ("starter", "draftable")

DEFAULT_ALIASES = "identity/aliases.yaml"
DEFAULT_TQB_STARTERS = "identity/tqb-2025-starters.yaml"


class SeasonMismatchError(ValueError):
    """Raised only by load_prices's own season guard - see its docstring.

    A `ValueError` subclass rather than a plain `ValueError` so a caller (the
    CLI) can convert exactly the guard's own failures into a clean
    single-line message without also swallowing an unrelated `ValueError` -
    an alias chain, a bad franchise code, a malformed price cell - raised
    from elsewhere in the same function, which deserves its traceback rather
    than being flattened to a single line that cannot locate the offending
    row.
    """


class UnverifiedPricesSeasonWarning(UserWarning):
    """The prices file carries no `season` column, so its season is UNVERIFIED.

    Not an error: the two prices files that predate the column
    (`data/league/auction-rosters-2025.csv`) must keep working. But the
    verification half of Decision 2 shipped without its announcement half,
    and a guard that cannot fire and says nothing is indistinguishable from
    a guard that passed. This is the "says so" - see `load_prices`.
    """


def unverified_season_message(path, season, tqb_starters_path):
    """The one wording for "this file's season could not be verified".

    Kept here, beside the guard that raises it, so the library warning and
    the CLI's printed NOTE cannot drift into saying two different things
    about the same run.
    """
    return (
        "%s carries no 'season' column, so THIS RUN CANNOT VERIFY that these "
        "prices are from %d. The season is being taken on trust from the Team "
        "QB starter map (%s), which is only a PROXY for it - the two are "
        "independent facts and only one of them was checkable here. Pairing "
        "one season's prices with another season's projections is exactly the "
        "error that fitted price = 2.443 * value^0.531 against a year-matched "
        "truth of 0.662, degraded Team QB joins from 21 to 15, and "
        "manufactured a phantom top-end bias, with every number looking "
        "plausible. Add a 'season' column to %s to make this verifiable."
        % (path, season, tqb_starters_path, path))


class PriceMap(dict):
    """dict[canonical name -> price] that also remembers how many rows the
    source CSV held, so a caller can report "n matched of N loaded" instead
    of a bare match count with no denominator. Behaves exactly like a plain
    dict everywhere else (iteration, `in`, `.get`, `len`, equality with a
    plain dict) - only the three attributes below are new.

    `.season_verified` is how the prices' own account of themselves reaches
    whatever consumes them. It is None when no season was asserted (nothing
    was claimed, so nothing was checked), True when the file's own `season`
    column confirmed the asserted season, and False when a season was
    asserted against a file that could not state one. The distinction has to
    travel WITH the prices: the workbook's intel page was calling an
    in-process fit "year-matched by construction" on the strength of this
    guard, while the same run's stdout was printing a banner saying the
    season could not be verified. A fact that only exists in the CLI's
    stdout is a fact the artifact cannot use.

    `.source_path` is the file it all came from, so a consumer can name it
    without being handed the path separately.

    `.round_one` is the set of keys whose price is a round-one slot bid: the
    row holding the key's price has `pick_order` 1. Round one is the silent
    auction (sealed bids, $26 floor, highest of twelve wins), so those prices
    are formed differently from the open auction's (round 2+) and are
    reported apart from them (board 342594d4). Each franchise's pick_order 1
    row is its silent pick in both priced years (2025: 12 of 12, 2026: 12 of
    12, matched against data/league/silent-auction-bids.csv). `None` when the
    file has no pick_order column: unknown, not "no round one".
    """

    def __init__(self, *args, **kwargs):
        super(PriceMap, self).__init__(*args, **kwargs)
        self.total_rows = 0
        self.season_verified = None
        self.source_path = None
        self.round_one = None


def tqb_starters_season(path):
    """The season a Team QB starter map describes, or None if it says nothing.

    Exists so a caller that knows which season it is valuing can refuse a map
    from another one. Quarterbacks change franchises between Augusts - Kyler
    Murray was ARI in 2025 and MIN in 2026 - so the wrong map does not fail
    loudly, it silently mis-joins or drops every Team QB price.
    """
    with open(path) as fh:
        raw = yaml.safe_load(fh) or {}
    season = raw.get("season")
    return int(season) if season is not None else None


def prices_seasons(path):
    """EVERY DISTINCT season a prices CSV declares, in the order first seen.

    PLURAL, and that is the whole contract. This used to be `prices_season`,
    which returned the FIRST non-empty `season` cell and never looked at the
    rest - so it reported a whole file's season from one row. A CSV whose
    first row said 2026 and whose remaining 155 rows said 2025 verified
    clean, and `fit-market --year 2026` wrote an artifact stamped
    `season: 2026` carrying a=2.4432 b=0.5308 from 123 observations: the
    artifact-era curve, blessed once and believed by every season after.

    That shape is not exotic. A single rosters file accumulating several
    seasons is exactly what adding a `season` column invites someone to do,
    so the column has to be read as evidence about the WHOLE file or it is
    not evidence at all.

    Returns a tuple:
      ()          the file carries no `season` column at all
      (2026,)     every priced row declares the same season
      (None,)     the column exists but every priced row leaves it blank
      (2026, 2025) / (2026, None)   NON-UNIFORM - the caller must refuse

    A blank cell is reported as `None` rather than skipped: a file that
    labels some rows and not others is making a partial claim, and a partial
    claim about which season a fit is pairing with must not be rounded up to
    a whole one. Rows with no `player_as_written` are ignored, matching
    `load_prices`, so a trailing blank line is not a second "season".
    """
    seen = []
    with open(path, newline="") as fh:
        reader = csv.DictReader(fh)
        if reader.fieldnames is None or "season" not in reader.fieldnames:
            return ()
        for row in reader:
            if not normalize_name(row.get("player_as_written") or ""):
                continue
            raw = (row.get("season") or "").strip()
            value = int(raw) if raw else None
            if value not in seen:
                seen.append(value)
    return tuple(seen)


def _load_tqb_starters(path):
    """Map normalized quarterback name -> franchise code for one season.

    Raises ValueError on any right-hand side that is not a real NFL franchise
    code (per `sffl.identity.NFL_TEAMS`) - a typo like "PHIL" would otherwise
    join nothing and silently drop a TQB price from the fit with no signal.
    """
    with open(path) as fh:
        raw = yaml.safe_load(fh) or {}
    out = {}
    for qb, team in (raw.get("starters") or {}).items():
        code = str(team).strip().upper()
        if code not in NFL_TEAMS:
            raise ValueError(
                "%s maps %r to %r, which is not a real NFL franchise code; "
                "expected one of %s" % (path, qb, team, sorted(NFL_TEAMS)))
        out[normalize_name(qb)] = code
    return out


def load_prices(path, alias_path=DEFAULT_ALIASES,
                tqb_starters_path=DEFAULT_TQB_STARTERS, season=None,
                require_file_season=False):
    """Map canonical player key -> price paid.

    Three reconciliations, in order, because the roster sheet is hand typed:
      1. normalize spelling
      2. apply identity/aliases.yaml - fixes misspellings and the "PHILLY D" form
      3. apply the season's TQB starter map - the sheet names a Team QB unit by
         whoever started for that franchise, but the pool names it by franchise

    A franchise may appear twice when one roster carried a backup Team QB. The
    higher price wins: it is the one that reflects the unit's market value, and
    silently keeping whichever came last would depend on file order.

    `tqb_starters_path` defaults to the 2025 map and MUST be overridden with a
    season-matched map for any other season's prices file - see the
    `--tqb-starters` CLI flag. Applying the 2025 map to a later roster sheet
    would silently mis-join or silently drop every Team QB price.

    `season`, when given, asserts which season this call believes it is
    loading - see the guard below. When omitted, no season check runs at all;
    a caller that genuinely does not know the season (a poc script exploring
    an unknown file) is not forced to assert one.

    `require_file_season` turns "this file cannot state its own season" from a
    warning into a refusal. `sffl fit-market` sets it, and nothing else does -
    see the guard below for why the two callers differ.

    Returns a `PriceMap` (a `dict` subclass); `.total_rows` on the result is
    the number of priced rows read from `path`, independent of how many of
    them ended up matching a pool player.
    """
    # THE GUARD, MOVED HERE FROM cli._value_pool. It lived in the CLI, so any
    # other caller - a poc script, a notebook, a second league - got
    # DEFAULT_TQB_STARTERS (the 2025 map) forever with no check. Pairing one
    # season's prices with another's projections is what produced this
    # project's largest measurement error, and it is invisible in the output:
    # every number looks reasonable. A guard that can be bypassed by calling
    # the function directly is not a guard.
    #
    # It binds only when the caller ASSERTS a season. Production paths all do.
    if season is not None:
        map_season = tqb_starters_season(tqb_starters_path)
        if map_season is None:
            raise SeasonMismatchError(
                "%s carries no 'season:' key, so it cannot be checked against "
                "the %d prices being loaded. A map with no season used to skip "
                "this check entirely - which is exactly how the wrong map goes "
                "unnoticed, since it does not fail loudly, it silently "
                "mis-joins or drops every Team QB price. Add 'season: <year>' "
                "to the map." % (tqb_starters_path, season))
        if map_season != season:
            raise SeasonMismatchError(
                "refusing to load %d prices with the %d Team QB starter map "
                "(%s). Quarterbacks change franchises between Augusts, so the "
                "wrong map silently mis-joins or drops every Team QB price."
                % (season, map_season, tqb_starters_path))
        declared = prices_seasons(path)

        # NON-UNIFORM FIRST, because it is the failure the `season` column
        # itself created. `prices_seasons` used to be `prices_season` and
        # returned the first non-empty cell, so a file whose first row said
        # 2026 and whose other 155 rows said 2025 VERIFIED CLEAN - and
        # `fit-market --year 2026` then persisted a=2.4432 b=0.5308 from 123
        # observations, the artifact-era curve, into the one file every
        # later season is meant to trust without re-deriving it. Worse than
        # the bug it replaced, which at least had to be re-committed yearly.
        #
        # REFUSED, never filtered down to the matching rows. A tool that
        # quietly uses a subset of the file the operator pointed at is its
        # own kind of silence, and this one would fit on a sample nobody
        # chose: the operator asked for 156 prices and would be shown a
        # curve from 33, with the count reported as if it were the whole
        # room. Which rows belong to which season is a data-organisation
        # decision a human should make deliberately - by splitting the file
        # - not one a loader should make on their behalf.
        if len(declared) > 1:
            raise SeasonMismatchError(
                "%s declares more than one season: %s. A prices file must "
                "state ONE season for the whole file, because the season is "
                "a fact about the auction the file records, not about "
                "individual rows. Reading only the first row's value is how "
                "a mixed file passed verification and persisted the "
                "artifact-era curve (a=2.4432, b=0.5308) as if it were "
                "year-matched. Split it into one file per season rather "
                "than asserting %d over rows that disagree."
                % (path, ", ".join("(blank)" if v is None else str(v)
                                   for v in declared), season))

        # (None,) - the column is there and every row leaves it blank - is
        # the same epistemic state as no column at all: the file declares
        # nothing. Handled identically rather than as its own case, so an
        # empty column cannot become a third, quieter way of skipping the
        # check.
        file_season = declared[0] if declared else None
        if file_season is None:
            # THE ANNOUNCEMENT HALF OF DECISION 2. Verification shipped
            # without it, so a column-less file simply skipped the check in
            # silence - and the whole point of the decision was that "the
            # silence is visible rather than assumed". A guard that cannot
            # fire must say that it could not fire, or the operator reads
            # its absence as a pass.
            #
            # REFUSED for a FIT, warned about everywhere else. A fit bakes
            # the pairing into a persisted artifact that later seasons trust
            # and never re-derive, and the only files `fit-market` can
            # legitimately be pointed at are ours, which can carry the
            # column. A `value`/`render` run reprices one board, in front of
            # an operator who is reading this warning, and must keep working
            # against the pre-column 2025 file.
            if require_file_season:
                raise SeasonMismatchError(
                    "refusing to FIT from %s: it carries no 'season' column, "
                    "so nothing here can verify that these prices are from "
                    "%d - the Team QB starter map (%s) is only a proxy for "
                    "it. A fit is persisted and trusted by later seasons "
                    "that will never re-derive it, so an unverifiable "
                    "pairing must not be baked into one. Add a 'season' "
                    "column to %s (the 2026 file has one), or fit from a "
                    "file that has it."
                    % (path, season, tqb_starters_path, path))
            warnings.warn(
                unverified_season_message(path, season, tqb_starters_path),
                UnverifiedPricesSeasonWarning, stacklevel=2)
        elif file_season != season:
            raise SeasonMismatchError(
                "%s declares season %d but %d was asserted. The prices file's "
                "own season column is direct evidence, unlike the TQB map "
                "which is only a proxy - this is the mismatch that used to "
                "pass silently and refit the artifact-era curve."
                % (path, file_season, season))

    aliases = Resolver(alias_path).aliases
    starters = _load_tqb_starters(tqb_starters_path)
    out = PriceMap()
    out.source_path = path
    # Only the guard above can answer this, and only it ever should: every
    # consumer downstream now reads the verdict off the map rather than
    # re-deriving it (or, as the intel page did, assuming it).
    if season is not None:
        out.season_verified = bool(declared) and declared[0] is not None
    with open(path, newline="") as fh:
        reader = csv.DictReader(fh)
        has_order = "pick_order" in (reader.fieldnames or ())
        if has_order:
            out.round_one = set()
        for row in reader:
            name = normalize_name(row["player_as_written"])
            if not name:
                continue
            out.total_rows += 1
            name = aliases.get(name, name)
            if name in aliases:
                raise ValueError("alias chain in %s: %r -> %r (chains prevent non-transitive lookup; resolve to final spelling instead)" % (alias_path, row["player_as_written"], name))
            team = starters.get(name)
            if team is not None:
                name = normalize_name(team)
            price = float(row["price"])
            if name in out and out[name] >= price:
                continue
            out[name] = price
            if has_order:
                # The key's round follows the row that holds its price (a
                # Team QB unit can carry a slot bid and a cheaper backup).
                if (row.get("pick_order") or "").strip() == "1":
                    out.round_one.add(name)
                else:
                    out.round_one.discard(name)
    return out


def score_fit(lg, pool, prices, policy):
    """Value the pool under `policy` and compare to observed prices."""
    if policy not in POLICIES:
        raise ValueError("unknown replacement policy %r" % policy)

    levels = replacement_levels(lg, pool, policy)
    assign_vorp(lg, pool, levels)
    assign_dollars(lg, pool)

    pairs = []
    rows = []
    by_pool_pairs = dict((name, []) for name in POOLS)
    for p in pool:
        key = normalize_name(p.name)
        if key in prices:
            pairs.append((p.stats["_dollars"], prices[key]))
            rows.append((key, p.stats["_dollars"], prices[key]))
            by_pool_pairs[_pool_of(p.pos)].append(
                (p.stats["_dollars"], prices[key]))

    by_pool = {}
    for name, pool_pairs in by_pool_pairs.items():
        if not pool_pairs:
            by_pool[name] = {"n": 0, "mae": 0.0}
            continue
        errs = [abs(model - actual) for model, actual in pool_pairs]
        by_pool[name] = {"n": len(pool_pairs), "mae": sum(errs) / len(errs)}

    if not pairs:
        return {"policy": policy, "n": 0, "mae": float("inf"),
                "rmse": float("inf"), "top10_mae": float("inf"),
                "top10_bias": float("inf"), "top10_ladder": float("inf"),
                "top10_order": float("inf"), "by_pool": by_pool, "rows": []}

    errs = [abs(model - actual) for model, actual in pairs]
    sq = [(model - actual) ** 2 for model, actual in pairs]
    top = sorted(pairs, key=lambda t: -t[1])[:10]
    top_errs = [abs(m - a) for m, a in top]

    return {
        "policy": policy,
        "n": len(pairs),
        "mae": sum(errs) / len(errs),
        "rmse": (sum(sq) / len(sq)) ** 0.5,
        "top10_mae": sum(top_errs) / len(top_errs),
        # SIGNED, unlike top10_mae. Separates "wrong in both directions" from
        # "wrong in one direction" at the top of the board, which top10_mae
        # cannot distinguish and which choose_policy must - see its docstring.
        "top10_bias": sum(m - a for m, a in top) / len(top),
        # Shape and order of the same ten (board 2c91eac2): see ladder_error,
        # order_error and top10_cost.
        "top10_ladder": ladder_error(top),
        "top10_order": order_error(top),
        "by_pool": by_pool,
        # (key, model $, paid $) per matched player, in pool order: what
        # policy_k_record re-cuts at other k. Not written to diagnostics.
        "rows": rows,
    }


def ladder_error(pairs):
    """Mean error in the SHAPE of a set of (model $, paid $) pairs.

    Both sides are sorted descending and each has its own mean taken off,
    then compared position by position. Who is where does not matter, and
    neither does a uniform shift (that is bias, already in top10_cost). A
    board equal to the prices paid plus a constant scores 0; a flat board
    scores the prices' mean absolute deviation. Board 2c91eac2; the spec is
    docs/superpowers/specs/2026-12-17-top10-ladder-order-terms.md.
    """
    if not pairs:
        return float("inf")
    m = sorted((p[0] for p in pairs), reverse=True)
    a = sorted((p[1] for p in pairs), reverse=True)
    m_bar, a_bar = sum(m) / len(m), sum(a) / len(a)
    return sum(abs((x - m_bar) - (y - a_bar)) for x, y in zip(m, a)) / len(m)


def order_error(pairs):
    """Dollar cost of the board's ORDER over (model $, paid $) pairs.

    The prices paid, taken in the board's order (highest model $ first),
    against the prices paid sorted descending: the mean absolute difference.
    The board's scale does not enter, only its ranking. Tied model values
    get no credit: tied players are put in the worst order (cheaper paid
    price first), so a flat board scores as badly as a reversed one and
    the result never depends on pool order. Board 2c91eac2.

    Board dollars are rounded to cents before they are ordered, so two
    values that differ only by float noise count as a tie (and get no
    credit) rather than as an order the board never really expressed
    (board 32d86573, L3).
    """
    if not pairs:
        return float("inf")
    in_board_order = [a for _, a in sorted(
        pairs, key=lambda p: (-round(p[0], 2), p[1]))]
    best = sorted((p[1] for p in pairs), reverse=True)
    return sum(abs(x - y) for x, y in zip(in_board_order, best)) / len(best)


SPREAD_BAND = (0.5, 2.0)


def order_tau(pairs):
    """Scale-free order of (model $, paid $) pairs: a Kendall-style tau.

    Over every pair of players whose prices paid differ (in cents): the
    board is concordant if it orders them the same way strictly, and
    discordant if it orders them the other way OR ties them (a tie gets no
    credit, as in `order_error`). Pairs paid the same are left out. Both
    sides are rounded to cents first. Returns (C - D) / (C + D), from -1 to
    +1, or None when no pair has different prices paid (no evidence).
    Board 9a89dd35; docs/superpowers/specs/2026-12-17-flat-top-gate.md.
    """
    pts = [(round(m, 2), round(a, 2)) for m, a in pairs]
    c = d = 0
    for i in range(len(pts)):
        for j in range(i + 1, len(pts)):
            (mi, ai), (mj, aj) = pts[i], pts[j]
            if ai == aj:
                continue
            if (mi - mj) * (ai - aj) > 0:
                c += 1
            else:
                d += 1
    if c + d == 0:
        return None
    return (c - d) / float(c + d)


def _mad(xs):
    bar = sum(xs) / len(xs)
    return sum(abs(x - bar) for x in xs) / len(xs)


def spread_ratio(pairs):
    """How stretched the board's top is against the room's.

    MAD(model $) / MAD(paid $), each about its own mean (the measure
    `ladder_error` uses). Ignores order and any uniform shift. None when
    there are no pairs or the prices paid have no spread. Board 9a89dd35.
    """
    if not pairs:
        return None
    paid = _mad([p[1] for p in pairs])
    if paid == 0:
        return None
    return _mad([p[0] for p in pairs]) / paid


def flat_top_gate(pairs, starter_pairs, band=SPREAD_BAND):
    """The pre-registered flat-top gate (board 9a89dd35): pass/fail, not a cost.

    Gate (a), order: `order_tau(pairs) >= order_tau(starter_pairs)`.
    Gate (b), spread: `band[0] <= spread_ratio(pairs) <= band[1]`.
    A board passes only if it passes both; an undefined figure fails.
    Both sets are the rule's ten (the ten highest prices paid).

    RECORDED, NOT ADOPTED: on 2026 it failed its own acceptance. It
    rejects starter itself (spread ratio 2.89, its top is too steep) and
    passes the half-compressed, recentred starter board (1.44), so nothing
    calls it in the pipeline. See the spec's Result and NEXT.md "FLAT-TOP GATE". It
    does not touch `top10_cost` or `choose_policy`.
    """
    tau, ref = order_tau(pairs), order_tau(starter_pairs)
    ratio = spread_ratio(pairs)
    order_ok = tau is not None and ref is not None and tau >= ref
    spread_ok = ratio is not None and band[0] <= ratio <= band[1]
    return {"order_tau": tau, "starter_tau": ref, "spread_ratio": ratio,
            "order_ok": order_ok, "spread_ok": spread_ok,
            "passed": order_ok and spread_ok}


def top10_cost(report):
    """Rank policies by top-10 error with one-way error counted twice.

    mae already holds the bias once; adding |bias| counts it again, so pure
    noise is charged once and pure one-way error twice. The weight of 1 on
    |bias| is a judgement, not a derivation, and is Jeff's open call (board
    4247bd79).

    THE FLAT-TOP HOLE IS STILL OPEN. Board 2c91eac2 (2026-12-17) tested
    adding `ladder_error` and `order_error` here, weight 1 each, as
    pre-registered in
    docs/superpowers/specs/2026-12-17-top10-ladder-order-terms.md. They
    close the hole on a made-up top ten (tests/test_top10_terms.py) but
    NOT on 2026: the ten highest prices paid are bunched (mean absolute
    deviation $3.40), so a flat board at their mean costs 13.60 with the
    terms against starter's 23.08 (NEXT.md "LADDER AND ORDER TERMS"). By the
    spec they were not adopted. They are recorded beside this cost
    (`policy_record`), not added to it. Board 9a89dd35 then tested a
    pass/fail gate (`flat_top_gate`: order tau no worse than starter's,
    spread ratio within 0.5 to 2.0); it failed too, so any third policy or
    curve round still needs a gate written before it is measured.

    WHY IT EXISTS (08-27 figures, from the 2026 prices BEFORE the 08-30
    isotonic curves; no current run produces them). `draftable` had the lower
    top10_mae, $9.08 against $10.06, and all of it one way: bias -$9.08, so
    each of its ten matched players was under-priced. `starter` had bias
    +$5.10. top10_mae alone would have chosen draftable; this chose starter,
    as does any weight on |bias| above 0.248.

    TODAY'S FIGURES live in `market/2026.yaml`'s `diagnostics.policies`
    (written by `sffl fit-market`, never typed in) and in NEXT.md's
    machine-checked block. On 2026-12-16, current curves: starter $9.16 /
    +$4.10, draftable $9.26 / -$9.26, so starter now wins on top10_mae alone
    and at every bias weight.

    WHAT THE TEN ARE, AND WHY THE BIAS LEANS. score_fit takes the ten highest
    PRICES PAID. In 2026 nine of them were round-one slot bids, where the
    price is the highest of twelve sealed bids: the winner's curse puts it
    above what the room as a whole thought the player was worth. Ranking by
    price also picks the players whose price overshot. Both push the same
    way, so a board that predicted each player's expected price exactly
    would still show a NEGATIVE top10_bias here, and |bias| then rewards a
    board that over-prices the top. It is not neutral between the two
    policies: it flatters starter (over) and blames draftable (under).
    Ordered instead by a pre-auction ranking (NEXT.md "POLICY RECORD"),
    draftable is still under on all ten, by $7.7 to $7.9, and starter's
    over-pricing grows to $5.4-$6.9; the rule then picks starter on the
    vendor's order and draftable, by $0.56, on the consensus order.

    Ten is also few: one player moves the bias by a tenth of his error.
    starter's bias is +$4.10 at the top 10 and -$1.39 at the top 16.
    `policy_k_record` reports both policies at k = 10, 12, 16, 24 with ties
    kept and round one apart (diagnostics.policy_k); it does not feed this.

    Neither direction of error averages out. Under-pricing the top loses
    those players to the room; over-pricing it wins them at the winner's
    price. Which costs more is the open call recorded in NEXT.md; this
    function does not settle it.
    """
    return report["top10_mae"] + abs(report["top10_bias"])


def top10_cost_margin(reports, policy):
    """How far the chosen policy won by: the runner-up's cost minus its own.

    0 when only one report exists. Stored beside the curve so a close call
    reads as close a year later, without the licensed extract to rerun it.
    """
    mine = [top10_cost(r) for r in reports if r["policy"] == policy][0]
    others = [top10_cost(r) for r in reports if r["policy"] != policy]
    if not others:
        return 0.0
    return min(others) - mine


def policy_record(reports, policy):
    """Both policies' fit figures and the margin, for `diagnostics`.

    Rounded to 4 places like the rest of `diagnostics`. Every policy is
    kept, not just the winner: the 08-27 draftable figures were never
    written down anywhere a later run could check them, and went unmeasured
    from 08-30 to 12-16.
    """
    out = {}
    for r in reports:
        out[r["policy"]] = {
            "n": int(r["n"]),
            "mae": round(r["mae"], 4),
            "rmse": round(r["rmse"], 4),
            "top10_mae": round(r["top10_mae"], 4),
            "top10_bias": round(r["top10_bias"], 4),
            "top10_ladder": round(r["top10_ladder"], 4),
            "top10_order": round(r["top10_order"], 4),
            "top10_cost": round(top10_cost(r), 4),
        }
    return {"policies": out,
            "top10_cost_margin": round(top10_cost_margin(reports, policy), 4)}


# The k at which policy_k_record re-cuts the top of the board (board 342594d4).
# 10 is the rule's; 12 is one round-one slot per franchise; 16 and 24 are where
# the 12-16 review saw starter's top bias change sign (+$4.10 at 10, -$1.39 at
# 16) and two rounds' worth of the room.
K_TABLE = (10, 12, 16, 24)


def top_by_price(rows, k):
    """The top k of `rows` by price paid, keeping every tie at the cutoff.

    `rows` are (key, model, paid). `score_fit` takes exactly ten, so when the
    tenth and eleventh prices are equal (2026: three players at $30) the order
    of the pool decides who is in, which is no fact about the auction. Here
    the cutoff is the k-th highest price and every row at or above it is in,
    so the set can be larger than k and never depends on pool order.
    Returns (top rows, cutoff price); (all rows, lowest price) when there
    are k or fewer, and ([], None) when there are none.
    """
    if not rows:
        return [], None
    ranked = sorted(rows, key=lambda r: -r[2])
    if len(ranked) <= k:
        return ranked, ranked[-1][2]
    cutoff = ranked[k - 1][2]
    return [r for r in ranked if r[2] >= cutoff], cutoff


def _error_summary(rows):
    """n, mae, signed bias (model minus paid), cost (mae + |bias|), under."""
    errs = [m - a for _, m, a in rows]
    if not errs:
        return {"n": 0, "mae": None, "bias": None, "cost": None, "under": 0}
    mae = sum(abs(e) for e in errs) / len(errs)
    bias = sum(errs) / len(errs)
    return {"n": len(errs), "mae": round(mae, 4), "bias": round(bias, 4),
            "cost": round(mae + abs(bias), 4),
            "under": sum(1 for e in errs if e < 0)}


def _compare(by_policy, keys):
    """Both policies scored on the same set of keys, and which costs less.

    An exact tie goes to the first of POLICIES, as in choose_policy.
    """
    out = {}
    for policy in POLICIES:
        rows = [r for r in by_policy[policy] if r[0] in keys]
        out[policy] = _error_summary(rows)
    scored = [p for p in POLICIES if out[p]["cost"] is not None]
    if not scored:
        out["pick"], out["margin"] = None, None
        return out
    costs = sorted((out[p]["cost"], POLICIES.index(p), p) for p in scored)
    out["pick"] = costs[0][2]
    out["margin"] = (round(costs[1][0] - costs[0][0], 4)
                     if len(costs) > 1 else 0.0)
    out["flip_weight"], out["flips_when"] = None, None
    if len(costs) > 1:
        # cost = mae + w * |bias|, w = 1 today. The w at which the two
        # policies tie, when one has the lower mae and the other the lower
        # |bias|; None when one is ahead on both (it wins at every w).
        # flips_when says on which side of that w the runner-up wins.
        a, b = out[costs[0][2]], out[costs[1][2]]
        d_mae = a["mae"] - b["mae"]
        d_bias = abs(a["bias"]) - abs(b["bias"])
        if d_mae * d_bias < 0:
            out["flip_weight"] = round(abs(d_mae / d_bias), 4)
            out["flips_when"] = "below" if d_mae > 0 else "above"
    return out


def policy_k_record(reports, policy, round_one, ks=K_TABLE):
    """Both policies' top-k error at several k: the report for board 342594d4.

    REPORTING ONLY. It does not change what choose_policy picks or how
    top10_cost scores; `rule_pick` is that pick, copied in. It exists so
    Jeff's two open calls (which miss at the top hurts more, and whether
    round-one slot bids count) can be made from numbers:

    - `all`: every priced player; the top set at each k is chosen by price
      with ties at the cutoff kept (`top_by_price`), and `round_one` says how
      many of it were round-one slot bids.
    - `open_auction`: the same, over the round 2+ prices only.
    - `round_one`: the slot bids on their own (all of them, no k).
    - `pick_flips`: True when the pick on `all` differs across k or from the
      rule's pick, i.e. the choice depends on where the top is cut.

    `reports` are score_fit's, one per policy, each with its `rows`; the set
    of priced keys is the same for both, so each k's set is too. `round_one`
    is `PriceMap.round_one` (None when the prices file cannot say; then the
    split sections are None). Rounded to 4 places for `diagnostics`.
    """
    by_policy = dict((r["policy"], r.get("rows") or []) for r in reports)
    base = by_policy[POLICIES[0]]

    def by_k(rows, count_round_one):
        out = []
        for k in ks:
            top, cutoff = top_by_price(rows, k)
            keys = set(r[0] for r in top)
            entry = {"k": int(k), "n": len(top), "cutoff": cutoff}
            if count_round_one:
                entry["round_one"] = len(keys & round_one)
            entry.update(_compare(by_policy, keys))
            out.append(entry)
        return out

    record = {"rule_pick": policy, "ks": [int(k) for k in ks],
              "all": by_k(base, round_one is not None)}
    if round_one is None:
        record["open_auction"] = None
        record["round_one"] = None
    else:
        open_rows = [r for r in base if r[0] not in round_one]
        record["open_auction"] = by_k(open_rows, False)
        slot_keys = set(r[0] for r in base if r[0] in round_one)
        record["round_one"] = dict(n=len(slot_keys),
                                   **_compare(by_policy, slot_keys))
    picks = set(e["pick"] for e in record["all"] if e["pick"] is not None)
    record["pick_flips"] = bool(picks - {policy})
    return record


def format_policy_k(record):
    """Lines for the terminal: the k table, the split, and the flip flag."""
    lines = ["  top-k by price paid (ties at the cutoff kept); cost = mae + "
             "|bias| (weight 1), bias = model minus paid; rule's pick (fixed "
             "top 10): %s" % record["rule_pick"]]

    def row(label, e):
        parts = []
        for p in POLICIES:
            s = e[p]
            if s["cost"] is None:
                parts.append("%s -" % p)
                continue
            parts.append("%s mae %5.2f bias %+6.2f (%d/%d under) cost %5.2f"
                         % (p, s["mae"], s["bias"], s["under"], s["n"],
                            s["cost"]))
        pick = ("-> %s by %.2f" % (e["pick"], e["margin"])
                if e["pick"] else "-> none")
        if e.get("flip_weight") is not None:
            other = [p for p in POLICIES if p != e["pick"]][0]
            pick += " (%s if the |bias| weight is %s %.2f)" % (
                other, e["flips_when"], e["flip_weight"])
        elif e["pick"]:
            pick += " (at every |bias| weight)"
        return "    %s  %s  %s" % (label, "  ".join(parts), pick)

    def table(title, entries):
        lines.append("  %s:" % title)
        for e in entries:
            cut = ("$%g" % e["cutoff"]) if e["cutoff"] is not None else "-"
            extra = (", %d round one" % e["round_one"]
                     if "round_one" in e else "")
            lines.append(row("k=%-2d n=%-2d (>= %s%s)" % (e["k"], e["n"], cut,
                                                          extra), e))

    table("all priced", record["all"])
    if record["round_one"] is None:
        lines.append("  round one vs open auction: the prices file has no "
                     "pick_order column, so they cannot be told apart")
    else:
        r1 = record["round_one"]
        lines.append("  round-one slot bids (sealed, $26 floor):")
        lines.append(row("n=%-2d" % r1["n"], r1))
        table("open auction (round 2+) only", record["open_auction"])
    if record["pick_flips"]:
        picks = ", ".join("k=%d %s" % (e["k"], e["pick"])
                          for e in record["all"])
        lines.append("  PICK FLIPS ACROSS K: %s (rule: %s). Where the top is "
                     "cut decides the policy." % (picks, record["rule_pick"]))
    else:
        lines.append("  pick holds at every k: %s" % record["rule_pick"])
    return lines


def order_check(pool, prices, rank_of, k=10):
    """Top-k error with the k chosen by a pre-auction order, not by price.

    `rank_of` maps a normalised pool name to a rank (lower is earlier) from
    something fixed before the auction and blind to the policy: a vendor's
    overall rank or a consensus ranking. The pool must already be valued
    (`_dollars`) under the policy being checked. Priced players the order
    does not rank are left out and counted in `unranked`.

    It answers what `top10_cost` cannot: whether a top-10 bias belongs to the
    board or to picking the ten by the price they went for (see top10_cost).
    Returns n, mae, bias (signed, model minus paid), under (how many of the k
    were under-priced) and unranked.
    """
    rows = []
    unranked = 0
    for p in pool:
        key = normalize_name(p.name)
        if key not in prices:
            continue
        if key not in rank_of:
            unranked += 1
            continue
        rows.append((rank_of[key], p.stats["_dollars"], prices[key]))
    rows.sort(key=lambda t: t[0])
    top = rows[:k]
    if not top:
        return {"n": 0, "mae": float("inf"), "bias": float("inf"),
                "under": 0, "unranked": unranked}
    errs = [m - a for _, m, a in top]
    return {"n": len(errs),
            "mae": sum(abs(e) for e in errs) / len(errs),
            "bias": sum(errs) / len(errs),
            "under": sum(1 for e in errs if e < 0),
            "unranked": unranked}


def choose_policy(lg, pool, prices):
    """Return the policy with the lower bias-penalised top-10 error.

    Top-10 error decides rather than overall error because the expensive
    players are where a mispriced board actually costs money, and it is
    penalised for systematic bias - see `top10_cost`.

    The pool comes back valued under the WINNER. score_fit values the pool
    in place (stats['_vorp'] and stats['_dollars']) once per policy, so this
    re-runs the winner's valuation last. Until 2026-12-16 it left the second
    policy's numbers on the pool and said so; callers had to remember to
    re-run.

    An exact tie on top10_cost goes to the first policy in POLICIES
    (starter): `min` keeps the first of equal keys. There used to be a
    tie-break on overall mae, but two float costs from different policies
    are never exactly equal on real prices, so it never fired.

    Raises ValueError if neither policy matched a single observed price. Both
    reports would otherwise tie on (n=0, top10_cost=inf), and picking a
    "winner" from that tie is picking with no evidence at all - the wrong
    kind of silent failure for a pipeline whose whole point is not guessing.
    """
    reports = [score_fit(lg, pool, prices, p) for p in POLICIES]
    if all(r["n"] == 0 for r in reports):
        raise ValueError(
            "no pool player matched any observed price (pool has %d players, "
            "%d prices loaded); this policy choice has zero evidence behind it. "
            "Check whether %s needs a new entry for a misspelled or renamed "
            "player." % (len(pool), len(prices), DEFAULT_ALIASES))
    best = min(reports, key=top10_cost)
    if best is not reports[-1]:
        levels = replacement_levels(lg, pool, best["policy"])
        assign_vorp(lg, pool, levels)
        assign_dollars(lg, pool)
    return best["policy"], reports
