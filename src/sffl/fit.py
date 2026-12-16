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
    """

    def __init__(self, *args, **kwargs):
        super(PriceMap, self).__init__(*args, **kwargs)
        self.total_rows = 0
        self.season_verified = None
        self.source_path = None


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
        for row in csv.DictReader(fh):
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
            if name in out:
                out[name] = max(out[name], price)
            else:
                out[name] = price
    return out


def score_fit(lg, pool, prices, policy):
    """Value the pool under `policy` and compare to observed prices."""
    if policy not in POLICIES:
        raise ValueError("unknown replacement policy %r" % policy)

    levels = replacement_levels(lg, pool, policy)
    assign_vorp(lg, pool, levels)
    assign_dollars(lg, pool)

    pairs = []
    by_pool_pairs = dict((name, []) for name in POOLS)
    for p in pool:
        key = normalize_name(p.name)
        if key in prices:
            pairs.append((p.stats["_dollars"], prices[key]))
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
                "top10_bias": float("inf"), "by_pool": by_pool}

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
        "by_pool": by_pool,
    }


def top10_cost(report):
    """Rank policies by top-10 error with one-way error counted twice.

    mae already holds the bias once; adding |bias| counts it again, so pure
    noise is charged once and pure one-way error twice. The weight of 1 on
    |bias| is a judgement, not a derivation.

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
            "top10_cost": round(top10_cost(r), 4),
        }
    return {"policies": out,
            "top10_cost_margin": round(top10_cost_margin(reports, policy), 4)}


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
