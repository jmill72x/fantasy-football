# RB/FLEX replacement test: how it is run (written 2026-12-16, before the run)

**Status:** the operational reading of a test stated in advance on 2026-08-28. Written and
staged before `sffl rb-flex-test` was first run on 2026 results. Not blind: the in-season
digests have shown weekly results for Jeff's own running backs since September, so this
is a pre-statement, not a blind pre-registration.

## The test as stated on 2026-08-28 (NEXT.md, "The RB positional gap")

> The 2026 SEASON, scored under this league's own rules, settles which side was wrong:
> if the mid-tier RBs bought at +$10 over model fail to clear flex replacement's weekly
> output, the room burned money and the board's fade was an edge worth keeping; if they
> beat it comfortably, the shared replacement (or the calibration) understates RBs and
> the split ships for 2027.

That criterion is not changed here. Where it leaves a choice open, every reasonable
reading is computed and reported side by side, and none is picked after seeing the data.

## The data

- **Outcome:** CBS's own league points (the results pages' FPTS TOTAL column), per player
  per week, from `sffl gamelogs`. CBS's FPTS is this league's scoring as CBS applies it,
  TD-length bonuses included, so the outcome carries no calibration curve. That keeps
  the confounder NEXT.md names ("WR/TE mid-tier points are calibration-inflated") out of
  the outcome side. It is still on the selection side: which RBs count as bought over
  model depends on the board's calibrated values.
- **The board:** the one the 2026 holdout scored, so "model" means what the room was
  measured against: the 08-27 market model (`a = 2.2734002660002504`,
  `b = 0.5555893993003777`, starter) on `fb387f6`'s curves and the 08-23 extract, written
  by `sffl value --market <scratch model> --out <board.csv>` (NEXT.md, SCORE-AUCTION).
- **Prices:** `data/league/auction-rosters-2026.csv`, joined by `fit.load_prices` with the
  2026 TQB map, then by normalized name, as `holdout.join` does.

## The open choices, and the readings computed for each

1. **"over model":** EST$ (the price the board predicted; the RB bias of -$3.92 is in
   EST$) or MY$ (what the board said the player was worth). Both. The set is every
   priced RB with paid - model >= $10.
2. **"mid-tier":** never defined. Both: every RB in the set, and the set without
   round-one prices (paid $26+).
3. **"weekly output":** points per available week (the covered weeks minus his team's
   bye; a week he did not play counts as 0, as it did for the team that bought him), and
   points per game played. Per available week is the headline, because a team's season
   is its weeks, not its player's games. Both are printed.
4. **"flex replacement":**
   - **realized:** the league's own starter rule (`value._select_flex_starters`: 12 teams
     x 5 flex, at least one RB and one WR per team) applied to every RB, WR and TE in the
     2026 game logs, ranked by points per available week; replacement is the best player
     left out. This is the headline: outcome and bar are both 2026 CBS points. For the
     per-game reading the same rule ranks by points per game, over the players who played
     at least half the covered weeks (rounded up), so one big game cannot set the bar.
   - **model:** the board's own FLEX replacement level (season points minus VORP for any
     FLEX player above it), divided by `season_games` (17). Projected and calibrated, so
     it is not on the same footing as CBS's points; printed for reference.
   - The realized split is printed too: the best RB and the best WR/TE left out of the
     realized starters. NEXT.md asked for the test to "split FLEX replacement by position
     and re-measure"; these two numbers are that split on 2026 results.
5. **"fail to clear" and "comfortably":** the 08-28 text sets two outcomes and no margin.
   Rule added here, before the run: **FAIL** when the set's mean is below replacement;
   **CLEAR** when the mean is above it and more than half the set is individually above
   it; **MIXED** otherwise. How comfortable a CLEAR is stays a judgment: the margin is
   printed in points per week and as a share of replacement.

## What it is not

- Not the final answer until weeks 15 to 18 are in (the January rerun) and the converter
  has been cross-checked against CBS's per-player game logs.
- One season. A CLEAR says the shared replacement (or the calibration) understated these
  RBs in 2026; it does not by itself size the 2027 change. The split still has to be
  re-measured on the board (runbook step 12) before it ships.
- The players' names and points are CBS data and stay out of this repo. The run's full
  output goes to the private notes; NEXT.md records the verdict, n and coverage only.
