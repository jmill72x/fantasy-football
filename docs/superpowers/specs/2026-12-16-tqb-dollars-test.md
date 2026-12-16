# Team QB dollars: the two-year test (written 2026-12-16, before running it)

**Status:** item 5 of the 12-15 off-season plan (board 34d638b3). Everything below was
written and saved before either test was run on the prices or the 2026 game logs. The
results go in NEXT.md ("TEAM QB DOLLARS"), not here, so this file stays the record of
what was promised.

## The two claims

The plan names two findings about the Team QB (TQB) pool, the worst-fitting pool on the
board (2026 year-matched MY$ mae $7.55, NEXT.md "REFIT ON THE 2026 PRICES"):

1. **Spread:** the model spreads TQB dollars wider than the room pays. corr(MY$, MY$ minus
   price) is 0.773 over the 21 priced 2026 units, and all nine units at the $1 floor went
   for more (NEXT.md, "THE YEAR'S LESSONS", item 4). In-sample, one year.
2. **Rushing units:** rushing-QB franchises sit at the $1 floor because a season average
   under the 50-yard rushing band scores nothing (open question 4). This was written
   about `score_season`. The board scores through `score_season_calibrated`, whose
   rush_yds curve includes TQB weeks, so the claim may already be obsolete.

And one relation to check: the top-anchor warning (`2fdb38d`) flags 12 TQB units on
pass_yds and pass_cmp, two past the anchor. A clamp at the top anchor lowers the best
passing units' points, which narrows the spread; it cannot be the cause of a spread that
is too wide.

## What exists to test with

- Prices: `data/league/auction-rosters-2025.csv` (2025 map) and `-2026.csv` (2026 map).
- Projections: 2026 only (the 08-23 Draft Sharks extract). **There is no 2025 projection
  file**, so no 2025 board exists, and pairing 2025 prices with the 2026 board is the
  mismatch that made the phantom top-end bias. Not done here.
- Game logs: 2026 weeks 1 to 14 from `sffl gamelogs` (32 units, 13 games each), out of
  sample for `calibration/2025.yaml`, which was built from 2025 weeks. 2025's
  `data/weekly/2025/TQB.csv` holds only 4 units: reported, not used for a verdict.

## Test A: does the board's scoring still under-score rushing units?

For each 2026 TQB unit, on its real weeks 1 to 14:

- `R` = the sum over its played weeks of `score_game` on that week's line (the validated
  engine; it leaves out the TD-length and 2-point items the pages do not carry, so CBS's
  own FPTS are reported beside it but not used for the verdict);
- `S` = `score_season_calibrated` on the unit's summed line, games = weeks played (what
  the board does with a season line);
- `N` = `score_season` on the same line (the no-curves path the claim was written about).

Gap per game = (R - S) / games. The rushing group is the 8 units (a quarter) with the most
rushing yards per game; the passing group is the 8 with the most passing yards per game.

**The claim still holds on the board** if the rushing group's mean gap exceeds the other
24 units' mean gap by 0.5 points a game or more (8.5 points over 17 games) **and** at
least 6 of the 8 sit above the other 24's median gap. Otherwise the curves have fixed it,
and the claim survives only for `score_season`, which the board does not use. The same
rule on the passing group says whether the top-anchor clamp under-scores the best passing
units, in points; the board's own dollars-per-point rate turns that into dollars.

## Test B: is the spread too wide, out of sample?

**The board:** the 2026 production board (`market/2026.yaml`, `calibration/2025.yaml`,
the 08-23 extract), its MY$ and EST$. Its EST$ is in-sample (fitted on the 2026 prices),
so the 08-27 holdout board's EST$ (the model and curves NEXT.md "SCORE-AUCTION" names,
fitted before the auction) is the out-of-sample EST$ to beat.

**The scored set:** the 2026 TQB units with a price (the higher price when a unit was
bought twice), error = column minus price paid.

**The candidate fix, L (the room's own price ladder):** sort the 2025 TQB prices from
highest to lowest. The unit the 2026 board ranks r-th (by projected season points, which
is MY$ order) is predicted at the 2025 ladder's r-th price, or $1 past its last priced
unit. It uses only 2025 prices and the 2026 board's order, so it is out of sample. In
2027 it would be the mean ladder of 2025 and 2026, applied to the 2027 board's order.

**What counts as a fix:** L's mae is at least $1.50 below MY$'s **and** at least $1.50
below the holdout EST$'s, **and** L is closer to the price than each of them on at least
2/3 of the scored units, with |bias| no worse than $2. Then L replaces EST$ (and so BID)
for Team QB rows.

- If L clears MY$ but not EST$: no new number. The caveat says to read EST$ (or BID), not
  MY$, for a Team QB unit, with the measured misses.
- If L clears neither: the printed caveat stays, with the two-year numbers.

**Labelled in-sample, for reference only:** the 2026 ladder on the 2026 prices, and a
MY$ shrink toward the pool's mean fitted on 2026.

**Also reported (descriptive, both years):** the number of priced TQB units, their total,
top price, spread (standard deviation) and count at $1 to $3. If the room's ladder
differs a lot between 2025 and 2026, L's test is weak however it comes out, and that
is said.

## Rules the run keeps

- `choose_policy` and the policy-choice rule are not touched (waiting on review
  2d9fd9a5).
- Unit names with prices or model dollars go in the private notes, not the repo; the repo
  gets aggregates.
