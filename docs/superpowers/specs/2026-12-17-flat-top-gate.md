# Flat-top gate: an order gate and a spread gate (written 2026-12-17, before measuring)

**Status:** board 9a89dd35, the next step after the ladder and order terms failed on 2026
(board 2c91eac2, in `main` as `6f55c57`). Everything above "Result" was written and saved
before either gate was computed on the 2026 prices. The result is added below it, dated,
and nothing above it changes after measuring.

## Why a gate, not a cost term

The 12-17 terms were added to a cost in dollars, and the 2026 top ten paid is bunched
(mean absolute deviation $3.40), so no dollar term over those ten moved enough to catch a
flat board. A gate is pass/fail and scale-free: it does not trade a little shape against
a little bias. It is not part of `top10_cost` and it does not change how `choose_policy`
picks between `starter` and `draftable` (board 4247bd79, Jeff's three calls, is still
open). It is the test a **third** policy or a **new curve round** must pass before it may
join that comparison. If it passes, its `top10_cost` is compared as today; if it fails,
it is not a candidate at all.

## The top set

The rule's own ten: the ten `score_fit` already takes, the ten highest prices paid, as
(board $, paid $) pairs. Board dollars and prices paid are both rounded to cents before
any comparison of order or ties (the same rounding `order_error` uses from this change).

## Gate (a): order, scale-free (Ultron's pick, part 1)

Kendall-style pair count over the ten. For every pair of players whose prices paid differ
(in cents):

- **concordant** if the board orders them the same way, strictly;
- **discordant** otherwise: the board orders them the other way, **or ties them**. A tie
  on the board gets no credit, as in `order_error`.

Pairs whose prices paid are equal are left out. `order_tau = (C - D) / (C + D)`, from -1
(every pair wrong or tied) to +1. If no pair has different prices paid, it is undefined
and the gate fails (no evidence).

**Pass:** `order_tau(candidate) >= order_tau(starter)` on the same ten, exact (the
counts are integers; no tolerance). Starter passes against itself by definition.

## Gate (b): spread (Ultron's pick, part 2)

`spread_ratio = MAD(board $) / MAD(paid $)` over the same ten, MAD being the mean absolute
deviation about each side's own mean (the measure the ladder term already uses). It
ignores order and any uniform shift; it measures only how stretched the board's top is
against the room's.

**Pass:** `0.5 <= spread_ratio <= 2.0`: the board's top is within a factor of two of the
spread paid, either way. The band is symmetric on a log scale and is fixed here on
principle, not from any 2026 figure. If the paid MAD is 0, the ratio is undefined and
the gate fails.

## The gate

A board passes only if it passes (a) **and** (b).

## Acceptance on 2026 (current curves, `calibration/2025.yaml`; prices
`data/league/auction-rosters-2026.csv`)

The same four boards as the 12-17 check (`poc/top10_terms_check.py`):

1. **flat** (each of the ten at their mean price paid) is **rejected**;
2. **half** (starter's ten compressed by half around their own mean, then moved so the
   bias is 0) is **rejected**;
3. **starter** **passes**;
4. **draftable** **passes**.

All four must hold. If any does not, the gate is recorded with its numbers and **nothing
is adopted**: the band and the definitions are not tuned after measuring. A failure goes
back to Ultron and Jeff as is.

## What is already known, and what it predicts (written before measuring)

From the 12-17 table (NEXT.md "LADDER AND ORDER TERMS"): the paid MAD is $3.40, starter's
ladder term is 6.42 ("too steep") and draftable's is 1.52, and both have order term 3.40
against the flat board's 6.80. Not known: either policy's own MAD or its tau.

- The half board is starter compressed by half, so its `spread_ratio` is exactly half of
  starter's, and its order is starter's, so it **always passes gate (a)**. Only gate (b)
  can reject it, and with a band [lo, hi] that needs starter's ratio below 2 x lo = 1.0
  while starter's own ratio is at least 0.5. In words: **this gate rejects the half board
  only if starter's top is flatter than the room's.** The 12-17 note says starter's top
  is too steep, so I expect acceptance 2 to **fail**, and the gate not to be adopted. I
  am writing that down now so the result cannot be argued around afterwards.
- The flat board has tau -1 and ratio 0, so it fails both gates, unless starter's tau is
  also -1.
- Draftable passes (a) only if its order of the ten is at least as good as starter's.
  Same order term (3.40) suggests a similar order, but the order term is in dollars and
  the tau is not, so this is not known.

## Alternative, recorded and NOT measured (John's pick)

A top set chosen by a **pre-auction order** (the vendor's overall rank, or a consensus
rank, as `order_check` already does), wider than ten, so the set is not picked by the
prices that overshot. The flat board's advantage comes from the price-picked ten being
bunched; a set picked blind to price would hold a wider range of prices paid, and a flat
board's error over it would grow with that range. Not measured here, by the brief. If the
main proposal fails, this is the next spec, written before its own measurement.

## Recorded

`fit.order_tau`, `fit.spread_ratio` and `fit.flat_top_gate` (pure functions over
(board $, paid $) pairs), with tests on a made-up top ten, and `poc/flat_top_gate_check.py`
(aggregates only) for 2026. `top10_cost`, `choose_policy`, `market/2026.yaml` and the
facts block do not change, whatever the result.

## Result

**2026-12-17, measured after the text above was saved: acceptance FAILED, nothing
adopted.** `poc/flat_top_gate_check.py`, aggregates only, band 0.5 to 2.0:

| board | order_tau (starter +0.364) | spread_ratio | gate | wanted |
|---|---|---|---|---|
| starter | +0.364 | 2.887 (out) | reject | pass |
| draftable | +0.364 | 1.341 | pass | pass |
| flat | -1.000 (fail) | 0.000 (out) | reject | reject |
| half | +0.364 | 1.444 | pass | reject |

Acceptance 1 and 4 hold. 2 failed as predicted (in "What is already known" above); 3
failed too, which was not predicted. Starter's top ten is spread
2.9 times as wide as the prices paid, so it fails gate (b) itself, and the half board,
which is starter's order at half its spread, lands inside the band. No band can both
pass starter (needs hi >= 2.89) and reject half (needs lo > 1.44) unless it excludes a
board with exactly the paid spread (ratio 1.0). The order gate cannot separate them at
all: half has starter's order by construction. Draftable and starter have the same tau
(+0.364) and the same order error (3.40, the 12-17 table); that they put the ten in the
same order is inferred from those two figures, not checked. The band and definitions
were not changed after measuring.

**Review notes (Ultron's 12-17 review, board 413f46c0; wording only, added after
measuring, so kept below "Result"):**

- "Not known: either policy's own MAD" (under "What is already known") was too strong.
  The 12-17 table already bounded starter's spread ratio to **0.92 to 2.89**: a ladder
  term is at least the gap between the two sides' MADs, so starter's ladder 6.42 caps its
  MAD at 3.40 + 6.42, and the half board's ladder 1.84 floors half of starter's MAD at
  3.40 - 1.84. The measured 2.887 sits at the top of that range. The band was fixed
  without listing that bound; with it, a hi of 2.0 was visibly able to reject starter.
- The ten here is `score_fit`'s cut, the first ten by price paid. In 2026 places 9 to 11
  are a three-way tie at $30, so pool order picked which two of the three are in. Any
  future gate uses the tie-keeping cut, `fit.top_by_price` (k = 10 is 11 players in 2026).
- The starter reference in this check is starter priced on the current curves,
  `calibration/2025.yaml`, the same curves as every board in the table. A future gate for
  a new curve round names in its own spec, before measuring, whose curves the reference
  uses.
