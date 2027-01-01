# Preseason runbook: 2027 and every season after

Every step to get from "new season" to a printed auction board, then to a working in-season
alert. Written 2026-10-19 so that nothing depends on memory, old commits or a chat
transcript. **Swap 2027 for the season you're preparing, and the year before it for 2026.**

This file holds no licensed numbers, so it can stay in the public repo. Licensed and league
data lives in the private archive below.

## Where the data lives

The repo is public, so the vendor extracts (`data/extracts/`), the CBS weekly data
(`data/weekly/`) and the CBS captures (`data/captures/`) are gitignored and live only on
the Mac mini. They're kept privately in three more places:

| Copy | Where | State |
|---|---|---|
| **Private data repo (the main copy)** | `jmill72x/fantasy-football-data` (private GitHub repo), cloned at `~/Projects/fantasy-football-data`; by season, source and week | Created and loaded from the 2026 archive 2026-10-19, with a `MANIFEST.sha256` and the pre-rewrite `git bundle --all` of this repo (the only copy of its history before 2026-10-19). Its README says how to add each week and how to restore `data/` |
| Local archive | `~/Archive/fantasy-football-data/<season>/` on the mini (dir 700, files 600) | 2026 archived 2026-10-19 |
| **Pi copy (the fallback)** | piNAS, Documents share: `Documents/fantasy-football-data/<season>/` (on the Pi: `<data disk>/Documents/fantasy-football-data/`, where the data disk is the `/srv/dev-disk-by-uuid-…` mount holding Documents) | 2026 copied and checksum-verified 2026-10-19 |

**If anything happens to the private repo or the mini, there's a local copy on the Pi.**
Each season folder has a `README.txt` and a `MANIFEST-<date>.sha256`; check a copy with
`shasum -a 256 -c MANIFEST-<date>.sha256` (on the Pi, `sha256sum -c`). The iCloud folder
`Fantasy Football/extracts-archive/` holds the 08-03 vendor extracts too, but not the
08-23 Draft Sharks file or any CBS data, so don't rely on it alone.

What the 2026 archive holds, and why 2027 needs it:

- `extracts/Draft Sharks/2026/rankings-2026-08-23.csv`: the file `market/2026.yaml` was
  fitted on. Its sha256 equals `projections_file_sha256` in that YAML. Without it the
  2026 market model can't be refit or re-checked.
- `weekly/2025/`: the CBS game logs behind `calibration/2025.yaml`. CBS drops per-week
  data when it rolls the season over, so they can't be collected again.
- `captures-2026-10-19/`, `real-fixtures-2026-10-19/` and `superpowers-2026-10-19/`: the
  in-season CBS pages as of that day, the real CBS pages the tests use today, and the
  working records NEXT.md cites.

### Restoring `data/` onto a fresh checkout

The code reads `data/extracts/<Vendor>/<season>/` and `data/weekly/<season>/`. The data
repo is laid out by season and source instead, so copy across like this (checked
2026-10-19: every gitignored file in the live `data/` has a byte-identical copy in the data
repo):

```bash
cd ~/Projects/fantasy-football
D=~/Projects/fantasy-football-data          # git clone it first if it's missing
mkdir -p "data/extracts/Draft Sharks/2026" data/extracts/Footballguys/2026 \
  "data/extracts/Fantasy Pros/2026" data/extracts/_templates data/weekly
cp -p "$D"/2026/draftsharks/preseason/*  "data/extracts/Draft Sharks/2026/"
cp -p "$D"/2026/footballguys/preseason/* data/extracts/Footballguys/2026/
cp -p "$D"/2026/fantasypros/preseason/*  "data/extracts/Fantasy Pros/2026/"
cp -p "$D"/templates/*                   data/extracts/_templates/
test ! -e data/weekly/2025 && cp -pR "$D"/2025/cbs/game-logs data/weekly/2025
git status --short                          # must print nothing: all of this is gitignored
```

Add each later season the same way (its `<season>/<source>/preseason/` and
`<season>/cbs/game-logs/`). From the local archive or the Pi copy instead, copy
`<season>/extracts/` to `data/extracts/` and `<season>/weekly/` to `data/weekly/`.
`data/league/` (prices, bids, the roster sheets) is tracked, so a clone already has it.
The CBS login (`data/browser-profile/`) is never archived: it's a live credential, so
recreate it with `./.venv/bin/python ops/cbs_login.py`.

## Calendar

| When | What |
|---|---|
| May (NFL schedule release) | Byes file and the alert's week-1 date (steps 3 and 13) |
| Early to mid August | League rules check, Draft Sharks export, first board (steps 2 to 8) |
| The weekend before the auction | Fresh Draft Sharks export, final board, print, sealed bid (steps 4, 7 to 10). 2026: refresh 08-21 to 08-23, bid due 08-24, auction 08-26 |
| The days after the auction | Prices, bids, TQB map, out-of-sample check, refit (steps 11 and 12) |
| Before week 1 | In-season switch-over (step 13) |
| Every week in season | Collect and archive: automatic with each alert run; check it ran (below) |
| After the last week, before CBS rolls over | Season results, then the curves decision (step 6). The last sweeps run and the jobs rest by themselves ("End of season", below) |

## Season-bound values

Each one is a 2026 value in code or a script. **The first three warn when they're stale**
(since 2026-10-21, `src/sffl/season.py`); the rest don't.

| Value | Where | 2026 value | What to do for 2027 | Warns? |
|---|---|---|---|---|
| League profile | `DEFAULT_LEAGUE`, `src/sffl/cli.py:32` | `leagues/sffl/2026.yaml` | Step 2: write `leagues/sffl/2027.yaml` and point the default at it | Yes: its `season:` against `--year`, or today's season |
| Bye weeks | `DEFAULT_BYES`, `src/sffl/render/rows.py:21` | `leagues/nfl-byes-2026.yaml` | Step 3: write `leagues/nfl-byes-2027.yaml` with `season: 2027`; pass `--byes` or move the default | Yes: its `season:` against `--year` (`render`, `plan`) |
| Alert week-1 date | `WEEK1` in `ops/run_alert.sh` (its `WEEK1=` line), and `week1:` in the league profile | `2026-09-09` | Step 13, both together | Yes: against today's season (`sffl alert --week1`) |
| TQB starter map | `DEFAULT_TQB_STARTERS`, `src/sffl/fit.py:25` | `identity/tqb-2025-starters.yaml` | Read only with `--prices`. Step 11 writes the 2027 map after the auction | Its own guard: `--prices` refuses a map whose `season:` isn't `--year` |
| Market model | the `--market` flag | `market/2026.yaml` | Use it as is before the 2027 auction (step 7); fit `market/2027.yaml` after it (step 12) | Prints its `CROSS-SEASON apply` note, by design |
| Calibration curves | `--curves` everywhere; `ops/run_alert.sh`'s `--curves` line | `calibration/2025.yaml` | Step 6 | No |
| Rest and sweep dates | `rest:` and `sweeps:` in the league profile | rest from 2027-01-06 and by 2027-02-01, to 2027-08-01; sweeps 01-13 and 01-20 | Step 2, with the rest of the profile | Yes, in each job's `.err`: last season's dates under a new `season:` are refused, and the jobs work as always |
| CBS parse season | `season=2026` default in `cbs_weekly.parse` | 2026 | CLI callers pass the league profile's season, so step 2 covers it | Through the league profile |

**What "stale" means.** A value is stale when the season it's for is older than the
season the run is for. The run's season is `--year` for `ingest`, `value`, `render`,
`plan` and `fit-market`; for `alert`, `week`, `trade` and `collect` it's the season of
today's date, where January and February still belong to the previous season (the
2026 season's playoffs and its 2027-01-12 results run are 2026's; 2027 starts on
2027-03-01, the NFL's new league year). A value newer than the run's season is flagged
too, as "AHEAD": the same mistake the other way round.

**What it does.** Every command that uses a stale value prints a `** STALE SEASON VALUE **`
banner naming the value, the fix and the step below. `render` also puts it at the top of
the Key & Intel sheet. `sffl alert` opens the pushed digest with `!! STALE SEASON VALUES`
and exits non-zero; the digest still goes out. Nothing refuses to run, so a rehearsal with
last year's files still works and says so. Every 2026 run is silent.

## Steps, in order

### 1. Environment

```bash
cd ~/Projects/fantasy-football
./.venv/bin/pip install -r requirements.txt     # the venv is Python 3.9.6; see CLAUDE.md
./.venv/bin/pytest -q
```

The suite count is in NEXT.md's machine-checked block. Three tests skip when
`data/weekly/` is missing; restore it first (above).

**On a new machine or a fresh clone** (never re-clone the live checkout: its `data/`,
`.venv`, logs and CBS login aren't in git): clone the public repo and the private data
repo side by side under `~/Projects/`, create the venv with `/usr/bin/python3 -m venv
.venv` (macOS's Python is 3.9.6, the pinned version), install as above, restore `data/`
(above), then install the browser for the in-season capture with `./.venv/bin/python -m
playwright install chromium` and log in to CBS with `./.venv/bin/python ops/cbs_login.py`
(`docs/operations/in-season-alerting.md`, "First-time setup", which also loads the five
scheduled jobs: the three digests, the 09:00 sign-in check and the game-day digest).

### 2. League rules

Check the league's settings on CBS for any change since last season.

- **No change:** copy `leagues/sffl/2026.yaml` to `leagues/sffl/2027.yaml`, set
  `season: 2027` and `trade_deadline` (CBS's `/rules` page; last season's date is ignored,
  so the Tuesday digest would suggest trades all year), check `last_week` (the week of the
  league's final, same page: the Overview line ends the season there), set the dates in
  `rest` and `sweeps` ("The jobs rest by themselves", below), and point `DEFAULT_LEAGUE` (`src/sffl/cli.py:32`) at it. The alert job
  passes no `--league`, so the default is what it uses. Until this is done, a `--year 2027`
  run and every alert from 2027-03-01 print `STALE SEASON VALUE` for the profile (above).
  `tests/test_season.py` checks that the default profile's `season:` matches the year in
  its file name, so a copy that kept `season: 2026` fails the suite.
- **A change:** do the same, change the bands, and validate each changed band against real
  CBS weekly points before trusting it (design spec, "a 2027 rule change is a new file").
  Never validate against pre-2025 data: the rules changed between 2024 and 2025. Don't
  touch `src/sffl/scoring.py` without new ground truth.
- Still open from 2026: the lost-fumble term (NEXT.md's checklist). Draft Sharks doesn't
  publish offensive fumbles, so it needs a Footballguys join.

### 3. Bye weeks

Write `leagues/nfl-byes-2027.yaml` the way the 2026 file's header describes: two
independent sources that agree on all 32 teams, keys quoted (unquoted `NO` parses as
false), the per-week counts summing to 32, and `season: 2027`. Pass `--byes
leagues/nfl-byes-2027.yaml` on every render and plan, or move `DEFAULT_BYES`. A 2027 render
without it prints 2026 byes, under a `STALE SEASON VALUE` banner in the terminal and on the
Key & Intel sheet.

### 4. Draft Sharks export

1. Renew the subscription and re-sync the league.
2. Set the draft type to **AUCTION**, and re-check it after every re-sync: a sync imports
   as Snake.
3. Go to RANKINGS, then Redraft (`/rankings`), then the **Projections** tab, and export
   the **NON-PPR** row with the icon at the far right. **Not** RANKINGS, then Auction: that
   export has 13 columns and no stat lines.
4. Save it as `data/extracts/Draft Sharks/2027/rankings-<yyyy-mm-dd>.csv`.
5. Check it has **47 columns** and about 550 rows, and that the header matches the 2026
   one (`sources/draftsharks.yaml` reads by column index, so an added or moved column
   shifts every stat after it; `expect_columns: 47` makes ingest refuse a different
   width). Eyeball one known player's line.
6. **Archive it the same day**: copy it into `~/Archive/fantasy-football-data/2027/extracts/`
   and the Pi copy, and add it to the manifest (see "Collect and archive" for the
   commands). The 2026 board file was never archived until 2026-10-19; that's the gap this
   step closes.

Footballguys is optional: the board doesn't use it (the consensus path was measured and
declined). Archive it anyway if you pull it.

### 5. Ingest check

```bash
cd ~/Projects/fantasy-football &&
PYTHONPATH=src ./.venv/bin/python -m sffl.cli ingest --source sources/draftsharks.yaml \
  --file "data/extracts/Draft Sharks/2027/<file>" --year 2027
```

Unmatched players are reported loudly. Add any fixes to `identity/aliases.yaml`.

### 6. The curves decision

`calibration/2025.yaml` was built from 2025 CBS game logs. For 2027, decide whether to:

- **keep the 2025 curves** (nothing to do), or
- **rebuild with 2026 added.** That needs the 2026 game logs and CBS points, collected
  before CBS rolls the season over (see "Collect and archive"). `poc/build_calibration.py`
  is hardwired to `data/weekly/2025`, so it needs a change to read 2026, and the adoption
  needs the same pre-registered measurement the 2025 curves went through (NEXT.md, "THE
  FOLLOW-UP RAN"). Only another season adds power here: 2025 is exhausted.

A rebuild also moves the curves' top anchors, which is the only real fix for a player the
top-anchor check (step 7) lists as `PAST`. **Expect it to widen Team QB dollars.** The
units near the pass_yds and pass_cmp anchors are the ones MY$ already over-prices (9 of
the 11 priced flagged units in 2026), and the clamp holds them down; on the 2026 game
logs the top 8 passing units score about 0.3 points a game more than the board says.
After a rebuild, the market refit below writes a new `diagnostics.team_qb`; compare its
`tqb_mae` with the 2026 curves' $7.79 (NEXT.md's `market_team_qb`) before trusting the new
board's Team QB column (NEXT.md, "TEAM QB DOLLARS").

If the curves change, pass the new file to every `--curves`, including
`ops/run_alert.sh`'s `--curves` line, and refit the market model on the new curves (step 12).

### 7. Price the board before the auction

There's no 2027 price file yet, so apply last year's model of how the room pays. Don't
fit on 2026 prices against 2027 projections: the season guard refuses it, and it's the
mistake that produced the phantom +$13.2 bias.

```bash
cd ~/Projects/fantasy-football &&
PYTHONPATH=src ./.venv/bin/python -m sffl.cli render \
  --source sources/draftsharks.yaml \
  --file "data/extracts/Draft Sharks/2027/<file>" --year 2027 \
  --market market/2026.yaml --curves calibration/2025.yaml \
  --byes leagues/nfl-byes-2027.yaml --league leagues/sffl/2027.yaml \
  --xlsx output/sffl-2027.xlsx --pdf output/sffl-2027.pdf
```

It prints a `CROSS-SEASON apply` note; that's expected. For the CSV only, swap `render`
for `value`, drop `--byes` (`value` doesn't take it) and swap the two output flags for
`--out board.csv`. Rechecked 2026-10-19: `render`, `value` and `plan` all run this way. Checked 2026-10-19 with the
2026 extract standing in for a 2027 file: it runs and prints that note.

How to read it (NEXT.md, the 2026 holdout result): **MY$ for round-one targets, EST$ for
the $4 to $25 range, MY$ again at $1 to $3.** EST$ is a floor at the very top. Since
2026-12-16 the printed sheet does this for you: its `BID` column is that rule, row by row
(`sffl.bidguide`; MY$ when MY$ is $26 or more, else EST$ when it is $4 or more, else MY$),
and Key & Intel prints the range around it: round one +/-$10, $10-25 +/-$8, $4-9 +/-$4,
below +/-$2, each the 2026 miss rounded up. The rule and the widths are
`docs/superpowers/specs/2026-12-16-bid-guide.md`. In-sample on 2026, BID misses by more
than EST$ alone ($4.26 against $3.94) but without EST$'s round-one floor: read BID's range,
not BID as a point (NEXT.md, "BID GUIDE").

Every `--curves` run also prints a **top-anchor check** (since 2026-12-16). A
`PROJECTIONS NEAR A CURVE'S TOP ANCHOR` block lists each player whose per-game mean is
within 10% of, or past, the end of a calibration curve (the rule is
`sffl.pool.top_anchor_flags`). A `PAST` row is understated: the curve pays the anchor's
value and no more. Read those players' MY$ and EST$ as floors, and treat a skill player
listed `PAST` as a reason to do step 6. On the 2026 board it lists 15 players, 12 of them
Team QBs, and 2 Team QBs are past. Since 2026-12-16 `render` also prints the `PAST` rows on
Key & Intel (the `Capped` item under "WHERE THE MODEL IS WEAK": the two furthest past by
name, the rest counted), so the sheet at the draft table says it too.

**Team QB is the weakest column on the board.** Key & Intel's `Team QB` item quotes the
market model's own record (`diagnostics.team_qb`, written by `fit-market` since
2026-12-16): on the 2026 prices MY$ missed by $7.79 a unit against $4.62 for the skill
pool, and the misses ran one way, MY$ too high at the top and too low at the bottom. A
two-year test found no better rule (NEXT.md, "TEAM QB DOLLARS"): the room also orders
Team QBs differently from the board, so even its own 2026 price ladder missed by $5.14.
Bid Team QBs from the range, and expect the top units to go well under MY$.

### 8. Silent-auction table

The same flags with `plan` instead of `render` (and without `--xlsx`/`--pdf`) prints the
sealed-bid tradeoff table from `data/league/silent-auction-bids.csv`.

### 9. Print and hand off

- Open the Excel and confirm it really prints on two sheets plus `Key & Intel`. This has
  never been verified by a print (`soffice` isn't installed). Since 2026-12-16 each column
  group has a ninth column, `BID`, and `Tier` is narrower (2.8 units, Rank's width). By
  the module's pixel arithmetic the board ends 0.36in inside the paper's right edge (it was
  0.84in), and `render` refuses any layout that ends within 0.25in. On the print, check
  that group 3's `BID` column is whole, and that the `Tier` and `BID` headers aren't
  clipped.
- Re-check the news on the top of the board before printing.
- To keep them in the (public) repo: stage the files, run
  `./.venv/bin/pytest tests/test_output_guard.py`, then commit. It reads only what is staged
  and fails on a vendor's columns; its docstring says what it can't see.
- Copy `output/sffl-2027.xlsx` and `.pdf` to iCloud `Fantasy Football/` for printing and
  for a surrogate, if one drafts.

### 10. Sealed bid

Submit by the league's deadline. NEXT.md's 2026 sealed-bid entries hold the reasoning
(the bid buys pick order; a $0 bump is fine).

### 11. After the auction: league data (tracked in the repo)

- Write `data/league/auction-rosters-2027.csv` with the header
  `franchise,pick_order,player_as_written,price,season`, 156 rows, `season` = 2027.
  **Write each player exactly as the roster sheet shows it**; the raw spellings are what
  drive the aliases. `fit-market` checks the `season` column.
- Append 2027 to `data/league/silent-auction-bids.csv`.
- Add aliases for anything that doesn't join.
- Write `identity/tqb-2027-starters.yaml` with `season: 2027`, mapping each quarterback
  name on the sheet to its franchise, resolved against the 2027 extract (see the 2026
  file's header).

### 12. After the auction: test, then refit

1. **First, score the 2027 prices against `market/2026.yaml`** before any refit. It's the
   one clean out-of-sample test of last year's model, and step 4 spends it:

   ```bash
   cd ~/Projects/fantasy-football &&
   PYTHONPATH=src ./.venv/bin/python -m sffl.cli score-auction \
     --source sources/draftsharks.yaml \
     --file "data/extracts/Draft Sharks/2027/<the board's file>" --year 2027 \
     --curves calibration/2025.yaml --league leagues/sffl/2027.yaml \
     --market market/2026.yaml \
     --prices data/league/auction-rosters-2027.csv \
     --tqb-starters identity/tqb-2027-starters.yaml
   ```

   Use the same `--file` and `--curves` the board was priced with (step 7). It values the
   board exactly as `value --market` does, joins every price (K/DST included at their
   flat price), and prints EST$ and MY$ mae, rmse and bias, overall and by price paid
   ($26+, $10-25, $4-9, $1-3). Error is model minus paid, so a negative bias means the
   room paid more. Under those tables it scores the printed `BID` column the same way,
   with the share of prices inside BID's range and inside a flat +/-$4: the 2027 prices
   are BID's first out-of-sample test, so record that block too. Fix every `UNMATCHED`
   name (step 11) and rerun until it says 156 of
   156. It prints `CROSS-SEASON` (expected) and refuses prices or projections from another
   season; `NOT OUT OF SAMPLE` means the wrong model was passed. Record both tables in
   NEXT.md beside the 2026 result. Checked 2026-11-21: with the 2026 holdout's model it
   reproduces that result to the cent (NEXT.md, "SCORE-AUCTION").
2. Run the pre-registered RB/FLEX replacement test (NEXT.md, "The RB positional gap"; the
   readings are in `docs/superpowers/specs/2026-12-16-rb-flex-replacement-test.md`). It
   needs the season's game logs (`sffl gamelogs`, "Collect and archive") and the board
   the auction was scored against, written with `value --market <that model> --out`:

   ```bash
   cd ~/Projects/fantasy-football &&
   PYTHONPATH=src ./.venv/bin/python -m sffl.cli rb-flex-test \
     --board <board.csv> --prices data/league/auction-rosters-2026.csv \
     --tqb-starters identity/tqb-2026-starters.yaml --season 2026 \
     --logs data/weekly/2026
   ```

   It prints player names and CBS points: keep the output in private notes, never in the
   repo. For 2026 the board is the 08-27 holdout model on `fb387f6`'s curves (NEXT.md,
   "GAME LOGS AND THE RB/FLEX TEST", has the full recipe).
3. Rerun the Team QB test (`docs/superpowers/specs/2026-12-16-tqb-dollars-test.md`, Test
   B) with three years of prices: the ladder is the mean of the 2025 and 2026 Team QB
   prices by rank, applied to the 2027 board's order, scored against the 2027 prices
   beside MY$ and EST$ from step 1's board. The same fix rule decides; the 2026 result
   failed it. The scratch script that ran it on 12-16 is not in the repo; the spec has
   every step. Record the result in NEXT.md.
4. Then fit the 2027 model:

```bash
cd ~/Projects/fantasy-football &&
PYTHONPATH=src ./.venv/bin/python -m sffl.cli fit-market \
  --source sources/draftsharks.yaml \
  --file "data/extracts/Draft Sharks/2027/<the board's file>" --year 2027 \
  --curves calibration/2025.yaml --league leagues/sffl/2027.yaml \
  --prices data/league/auction-rosters-2027.csv \
  --tqb-starters identity/tqb-2027-starters.yaml --out market/2027.yaml
```

Update NEXT.md's machine-checked block in the same commit if the shipped market model or
curves change (`tests/test_docs_match_artifacts.py` checks it). The model also records
the Team QB miss on its own prices (`diagnostics.team_qb`), which the next board's Key &
Intel page quotes; the block's `market_team_qb` line follows it.

### 13. Before week 1: in-season switch-over

- Change `WEEK1` in `ops/run_alert.sh` (its `WEEK1=` line) to the Wednesday of 2027's week-1 week
  (2026 used Wednesday 2026-09-09). The week number is computed from it; see
  `docs/operations/in-season-alerting.md`, "The week number". Until it's changed, every
  alert from 2027-03-01 opens with `!! STALE SEASON VALUES` and exits non-zero.
- Set `week1:` in the league profile to the same date, bare, without quotes. Commands run by
  hand take it from there, to tell which games have started; `tests/test_game_times.py` fails
  if they differ.
- **`week1:` and `trade_deadline:` are bare dates, and `last_week:` is a bare number.** One in
  quotes, or a date with a time, counts as missing (`LeagueProfile.mistyped`). The jobs go on:
  the digest and `collect` work, `week` prints the lineup without moves (`the season's week-1
  date is missing or can't be read`), `lineup` and `season-page` refuse, and the jobs can't
  rest or sweep. Without a readable `trade_deadline:` the Tuesday digest gives no trade tips
  (`TRADE TARGETS unavailable: the trade deadline in the league file can't be read, so trades may
  have closed`). Jeff gets one note, `The league file has a typing mistake`, and each run logs
  `WARN: <file>: week1 can't be read`. The 09:00 job exits 1 until `week1:` and `last_week:`
  can be read. The same mistake sends a note again only after a run on which nothing was
  mistyped: the 09:00 job, or a scheduled `collect`.
- Change `--curves` (its `--curves calibration/` line) if step 6 changed the curves.
- Refresh the CBS login if it has expired: `./.venv/bin/python ops/cbs_login.py`.
- Rehearse with `ops/run_alert.sh tuesday --dry-run`. If CBS changed its pages, the
  `expect_tokens` guards refuse them loudly. A dry run still captures, so it overwrites
  `data/captures/` and re-runs the injury fetch (a `claude -p` call). It collects nothing
  (below); the scheduled runs have already kept their own pages.
- The launchd jobs stay installed all year and work again from the profile's `until` date
  (2027-08-01). Check that all five are there: `launchctl list | grep com.sffl` names
  `com.sffl.alert.tuesday`, `com.sffl.alert.friday`, `com.sffl.alert.sunday`,
  `com.sffl.cbs-login` (the 09:00 sign-in check) and `com.sffl.gameday` (the game-day digest).
  One that isn't: `docs/operations/in-season-alerting.md`, "First-time setup", step 4.

## Collect and archive, every week in season

Next season's model changes compare projections with what actually happened, so every
week's CBS projections and every week's actual results must be kept, before CBS rolls the
season over and drops them.

**Automatic since 2026-10-19.** Each scheduled alert run ends with `sffl collect`
(`ops/run_alert.sh`, after the digest is sent; skipped on dry runs). It copies the pages
that run captured, and CBS's actual results for the week (Tuesday: the week just played;
Friday: the same week again, after stat corrections), into dated units that are never
overwritten, in all three copies, then commits and pushes the private data repo itself
(Jeff's standing OK, 2026-10-19, for that repo and those commits only). How it works and
what to do when it fails: `docs/operations/in-season-alerting.md`, "Weekly data
collection".

| Copy | Weekly path |
|---|---|
| Local archive | `~/Archive/fantasy-football-data/<season>/cbs-weekly/wkNN/<unit>/` |
| Pi | `Documents/fantasy-football-data/<season>/cbs-weekly/wkNN/<unit>/` |
| Data repo | `<season>/cbs/weekly/wkNN/<unit>/` |

A unit is `<date>-<kind>` (the run's own captures: the eight `weekly_groups` pages in
NEXT.md when the run took them, the roster and the injury file), `<date>-results` (the
four actual-stats pages, `results-<group>.txt`, with CBS's FPTS) or `<date>-backfill` (a
past week's projections and results as CBS served them that day). Each has a
`COLLECTED.txt` and a `MANIFEST.sha256`.

**2026 status:** weeks 1 to 5 were backfilled on 2026-10-19 (CBS still served both their
projections and their actual results); week 6's captures were collected the same day,
and the scheduled runs collect from Tuesday 2026-10-20 on.

**Each week, check it ran:** `ls ~/Archive/fantasy-football-data/<season>/cbs-weekly/`
shows one `wkNN/` per week, and the data repo's `git log` shows the `chore: automated`
commits. A failure also sends Jeff a note, the way the digests go.

**Turning the results pages into game logs** (since 2026-12-16). `poc/build_calibration.py`
and the RB/FLEX test read the game-log CSV format of `data/weekly/2025/` (built from
per-player game logs, as the design spec's "Method, proven" describes). `sffl gamelogs`
writes that format from the collected results pages, one CSV per position plus
`byes.csv` and `weeks.csv` (which unit each week came from: the latest complete one):

```bash
cd ~/Projects/fantasy-football &&
PYTHONPATH=src ./.venv/bin/python -m sffl.cli gamelogs --season 2026 \
  --out data/weekly/2026
```

The output is CBS data: `data/weekly/` is gitignored, and the command refuses any other
folder inside the repo. It checks each page's column header against
`sources/cbs-results.yaml` before reading a row, and prints a score check of the engine
against CBS's own FPTS. On weeks 1 to 14 of 2026: no RB, WR, TE, TQB or DST row scored
over CBS, and since 2026-12-22 no kicker row does; the unders are the TD-length bonuses,
2-point tries and 60+ yard field goals the pages don't carry. Logs built before that date
lack the `fg_u20` column (a made field goal of 1 to 19 yards, 1 point) and score those
kicks 2: rebuild them. **Not yet cross-checked
against CBS's per-player game logs** (NEXT.md, "GAME LOGS AND THE RB/FLEX TEST"), and a
calibration rebuild needs the TD-length gap thought through: the 2025 logs had the same
pages' stats plus CBS's points, so the method is unchanged, but check it before step 6
relies on these alone.

## End of season

- **Season results, first copy by the Tuesday after week 18** (2027-01-12 for 2026; the
  alert's week is clamped at 18, so that run collects week 18's results itself).
- **Week 18's corrected results come from the Friday after it.** `ops/run_alert.sh`
  clamps the week at 18 and Friday collects the week just played, the week minus 1. Up
  to board bc8b3b96 (found 2026-12-15) that gave a gap: on the Friday after week 18 the
  computed week is 19, the clamp made it 18, and the job took week 17 again. Now, once
  the computed week passes 18, Friday takes week 18 (`tests/test_run_alert.py`,
  `test_the_weeks_around_the_end_of_the_season`). For 2026 that is Friday 2027-01-15,
  and the sweeps below take it again.
  The STRIPES season itself ends with week 17 (Tuesday 2027-01-05), so the week 18 runs
  matter only for the data.
- **Two sweeps, before CBS rolls over. They run by themselves** (since 2026-12-28, `sffl
  sweep`): the days and weeks are the `sweeps` list in the league profile, for 2026
  Wednesday 2027-01-13 (weeks 1 to 18, for late stat corrections) and Wednesday 2027-01-20
  (weeks 17 and 18, for CBS's corrections to week 18).
  - **The 09:00 sign-in check carries them** (`ops/run_gameday.sh login`). It is the only job
    that still works and runs on both days, it runs again the next morning if one fails, and
    it has just seen that CBS is signed in. No other job uses the browser until 11:45.
  - Jeff gets one line after each: `Weeks 1 to 18 are in: 18 of 18 results.` A sweep that
    didn't get everything says so and what CBS showed (`Weeks 1 to 18 are not all in: 17 of 18
    results. CBS didn't give every page. It tries again each morning at 9:00 AM. You hear from
    it when that changes.`), exits 1, and the next morning reads only what is missing. A
    morning with the same outcome sends nothing (`SWEEP: the same as the last note`). The
    remembered note names the season and the sweeps' days, so last January's can't silence this
    one's, and the day the second sweep comes due says it once more. The last morning
    (2027-01-31) always speaks, and names the weeks that are still missing. A week an earlier
    sweep has isn't missing: it reads `The earlier copies of weeks 17 and 18 stay`, and taking
    it again by hand is only for late corrections.
  - **When only a copy on the Pi or in the private repo failed,** the title is `A copy of the
    season's numbers failed`, never "missing": the numbers are on the mini. The next morning
    makes the copy. The last morning, on which nothing follows, first tries again itself, also
    for the 01-13 copies of weeks 17 and 18 and when the sweep broke, and then says `not every
    backup copy could be made or checked`. The `COLLECT FAILED` lines in the log say which, and
    where. To make them by hand, without CBS, until the end of February:
    ```bash
    cd ~/Projects/fantasy-football &&
    PYTHONPATH=src ./.venv/bin/python -m sffl.cli sweep --check-rc 3 \
      --league leagues/sffl/2026.yaml
    ```
    - It prints a `COLLECT` line for each copy. When every week is in and every copy is made,
      Jeff gets the line that says so. When something is still missing he gets a note only from
      2027-01-31 on, the last try: before that it prints `Weeks 1 to 18 wait: CBS is signed
      out.` (it was told so, by `--check-rc 3`), sends nothing and exits 0, so go by the
      `COLLECT` lines. **No output means that nothing was due, not that the copies are
      there:** the sweep is on record as done, it is March, or `--league` names another season
      (without it, `DEFAULT_LEAGUE`, which may be 2027 by then).
    - **`COLLECT FAILED pi <unit>: sha256sum -c failed on <folder>`** usually means a half-made
      folder on the Pi, from a copy that was cut off. If the line ends in an ssh error, only the
      check was cut off: run the command again first. A half-made folder is never replaced by a
      later try, this command included. Move it aside on the Pi (`mv <folder> <folder>.half`,
      the folder as the line gives it), then run the command again.
    - **`COLLECT FAILED repo <unit>: no MANIFEST.sha256 in <folder>`** (or `checksum mismatch in
      <folder>`) is the same in the private repo. If `git -C ~/Projects/fantasy-football-data
      status` lists the folder as untracked, it is a copy that was cut off: move it out of the
      repo (`mv <folder> ~/<unit>.half`), then run the command again. If it is not listed as
      untracked, a committed copy was changed: undo that instead (in-season runbook, "Weekly
      data collection").
  - **`The Mac mini couldn't file or check every page` is no backup's failure.** The log's
    `COLLECT FAILED archive` line says why. With a full disk or a folder it can't write to, CBS's
    new pages were not kept: mend that, and the next morning takes them (after the last morning,
    `collect --backfill-weeks`, below).
  - **`The Mac mini's own copy of week 3 is damaged`** means that a copy in the archive no longer
    matches its checksums (`COLLECT FAILED archive <unit>: checksum mismatch in <folder>`, or no
    usable `MANIFEST.sha256`). No morning mends that, so the note doesn't say that one will. The
    last morning checks the mini's copies too before it says that nothing is missing. The job
    has looked for a backup that matches its own checksums, and the note and the end of the log
    line (`good backup: ...`) say what to do:
    - **`John puts it back from the private repo`** (or `from the Pi`, which is asked only when
      the private repo has none): move the damaged folder out of the archive and copy the same
      one back from there. The next morning finds it whole.
    - **`neither the Pi nor the private repo has a good one`** (`none`): take the week again
      while CBS still shows it, with the by-hand command below and that one week
      (`collect --backfill-weeks 3`), on a later day than the damaged copy, or after moving that
      folder out of the archive: one day's unit is never overwritten. The next morning goes by
      the new copy and makes its backups. For a damaged `-results` unit it is
      `collect --results-week 3`.
    - **After a rollover CBS can't give the week again** (`John saves what can still be read`):
      only the files that the log line names are damaged. Keep the others, and look at the
      week's other units in the archive, on the Pi and in the private repo.
    - **`whether there is a good backup couldn't be checked`** (`not known`): no good copy
      was found, and one of the two couldn't be looked at. The Pi didn't answer, or a folder there
      or in the private repo (`~/Projects/fantasy-football-data/<season>/cbs/weekly`) is gone or
      can't be opened. Look at both by hand once they are back (`sha256sum -c MANIFEST.sha256` in
      the unit's folder), then do one of the above. When a later morning finds that neither has a
      good one, Jeff gets that note, once. When it finds a good one no note comes, so read
      `good backup:` in `logs/cbs-login.log`.
    - **`It tries the rest again each morning at 9:00 AM.`** and nothing about hearing from it:
      only backup copies are left to make, and no note says that they were. The log does.
    - **A week with two damaged copies** gets the worst of their two answers in the note. With a
      good backup of each, but in different places, it names both (`copies of week 3 are damaged;
      John puts them back from the Pi and the private repo`). The log has a line for each, which
      says which is where.
  - `logs/cbs-login.log` names the weeks and pages every time, and why each was refused.
  - **When CBS has rolled over, the sweep ends by itself if an earlier one has the weeks.** That
    is when all four pages of every missing week show nobody as having played, on two mornings.
    One morning can also be CBS's statistics being down, so Jeff's first note only says what CBS
    showed (`CBS shows nobody as having played in weeks 17 and 18.`). When a later morning
    shows the same he gets `CBS has rolled over to the next season. The earlier copies of weeks
    17 and 18 stay, so nothing is missing.`, and the sweep is recorded as done. A morning
    between them on which a page showed anything else starts the count again, and so does one
    that broke or was killed. A sign-out, or pages that didn't load, don't.
  - **It reads unless the check found CBS signed out (exit 3).** Exit 4 can mean only that the
    team page shows no week any more. If CBS gives no page at all, the sweep stops after one
    week. The copies that are missing on the Pi or in the private repo are made first, signed in
    or not, because they need no CBS. If that was all that was left, the sweep is done.
  - A sweep counts as done when every week's four results pages are in the archive and both
    copies were made. The record is `data/cache/season-sweeps.json`; delete it to sweep again.
  - **A page that can't be that week's is refused, and nothing of the week is filed.** CBS's
    results pages don't name their week, so each is held against the copies the week's own jobs
    made (`gamelogs.page_doubt`): the teams' opponents, how many players played (at most 10%
    fewer; more is fine, because the earlier copy can be half drawn) and their points. Matching any one of them is enough. A week with no such copy must have other
    opponents than every other week, about as many players, and no more than twice the points;
    two weeks read together with the same opponents are both refused. A copy already on file is
    not judged by a week whose first copy came later, so a wrong page can't discredit the week
    it shows. A page on which nobody has played is refused too: CBS has rolled over, or its
    statistics are down.
  - **The weekly copies get the same check, but are always kept.** A doubtful one is said
    (`COLLECT FAILED check wk18/...: kept, but it may not be this week's`), and `gamelogs` and
    `season-page` skip it for the newest good one. After the league's last week it reads
    `COLLECT SKIPPED check` and sends no note, as long as the week has a good copy. So if a week's only copy is a bad one and the
    right page is refused, take it by hand with `collect --results-week <week>`, on a later day
    than the bad copy (one day's unit is never overwritten). The next sweep accepts what
    matches it.
  - **Each week is archived as soon as it is read.** The Pi and the private repo get their
    copies at the end, or first thing the next morning. Only a week with no earlier copy waits
    until the others are read. If two such weeks get the same page and only one can be read that
    day, that one is filed; the other is refused later and named. Look at both then.
  - It stops reading after two hours. After three hours it is killed, and Jeff's line says how
    many weeks are in. Each morning starts one week further on, so a page that always hangs
    costs only its own week.
  - **Every week needs a good copy before the sweeps.** On Tuesday and Friday `collect` checks
    each week up to the one it takes: `COLLECT FAILED check results: no good copy on file for
    week 16`, and Jeff's note says it too. So after the 16:45 job on 2027-01-12 weeks 16, 17
    and 18 are all there, or that line names the one that isn't.
  - **By hand,** when the last try has failed (Jeff's alert says so), or after the 09:00 check
    has finished on any day. Never beside a job: they share one browser profile. It makes the
    same check, and names a refused week as `COLLECT FAILED check`.
    ```bash
    cd ~/Projects/fantasy-football &&
    PYTHONPATH=src ./.venv/bin/python -m sffl.cli collect --backfill-weeks 1-18 \
      --league leagues/sffl/2026.yaml
    ls ~/Archive/fantasy-football-data/<season>/cbs-weekly/
    ```
    `--league` names the season it is filed under, so it stays right after `DEFAULT_LEAGUE`
    has moved to 2027. On or after 2027-03-01 it prints a `STALE SEASON VALUE` banner for
    that profile: expected, and it still runs.
  - If CBS is about to roll over, also convert the pages to game logs (step 6) while the
    site still serves the per-player game logs as a cross-check.
- Archive, verify both copies, and add the season to the private data repo
  (`jmill72x/fantasy-football-data`).
- **The season on one page, on the Wednesday after the last STRIPES week** (2027-01-06 for
  2026), once Tuesday's 16:45 job has collected that week's results. From the main
  checkout, because it reads `logs/`:
  ```bash
  cd ~/Projects/fantasy-football &&
  PYTHONPATH=src ./.venv/bin/python -m sffl.cli season-page \
    --league leagues/sffl/2026.yaml --finish "<where he finished>"
  ```
  - It writes `season-2026.md` into `~/.local/state/jarvis/reports/` (`--out` changes the
    folder). **The page is private:** never commit it or publish it, as an Artifact either.
  - Jeff says where he finished: no saved page has CBS's standings.
  - **When Jeff says what he started in a week,** his word replaces what the pages suggest.
    It goes in `~/.local/state/jarvis/reports/season-2026-answers.yaml` (`--answers` names
    another file), all the starters of that week, and the page says the week is from him:
    ```yaml
    season: 2026
    weeks:
      3:
        - Example Team QB        # a Team QB
        - First Player           # as CBS spells him
        - Example defense        # a defense
    ```
    Take it from CBS's matchup page if he can. The command stops on a name that was not on
    that week's team, a wrong number at a position, a week typed twice, or a lineup that a
    digest shows was already locked another way. The file is private, like the page.
  - Read its "Missing" section first (the command prints it too). It should name weeks 2 and
    15 (no Sunday digest). If week 17's results are there too, the Tuesday job did not
    collect them. "What came of every move in week 17" means that an earlier digest's move
    could not be placed. Leave the line as it is: Jeff's lineup for that week can't
    clear it.
  - Run it again after sweep 1, for the late stat corrections.
  - For another season, `season_page.UNDATED` needs no entry: every digest is dated now.
- **Last copy of the digest logs, the same Wednesday, right after the page is made**
  (2027-01-06 for 2026): the next section.
- Decide on the curves (step 6) and the RB/FLEX test (step 12) while the data is fresh.
- Nothing to switch off: all five jobs rest by themselves (the section with that name), the 09:00
  sign-in check (`com.sffl.cbs-login`) and the game-day digest (`com.sffl.gameday`) included.
  **Look once that those two do,** because they run every day and four days a week:
  - `tail -3 logs/gameday.log` on or after Wed 2027-01-06 says `the gameday job rests until
    2027-08-01`.
  - `tail -3 logs/cbs-login.log` says `the login job rests until 2027-08-01` from the morning
    after the last sweep is done (2027-01-21 at the earliest), and on 2027-02-01 at the latest.
  - If one still works after that, its `.err` says why (`WARN: can't tell whether the login job
    rests`): mend the dates in the league profile. Nothing has to be unloaded.

### Last copy of the digest logs

The digest logs are the only record of the lineups in weeks 1 to 5, and of a day's second
game-day digest, and git ignores them here. On the Wednesday after the last STRIPES week they
go into the private data repo, in a new folder with the day's date, never over an earlier one.

Four blocks. Paste one, read its last line, and go on only if it says `GOOD`. `STOP` says what
is wrong, and means that the block changed nothing unless the line says otherwise. Each block
goes to the right folder by itself, so any terminal will do.

- **When:** after Tuesday's 16:45 job, but not at 11:45, 15:15 or 18:45, when the game-day job
  writes to its log. Push **before Friday's 16:45 collect job**, which refuses to commit while
  the manifest holds lines it didn't write (`docs/operations/in-season-alerting.md`,
  `COLLECT FAILED commit`). The folder keeps its name if this is done on Thursday.
- **Block 1 waits for Tuesday's last run,** because every other digest of the week comes
  before it. That run can take longer than usual: a digest that can't leave the mini is made
  again for 20 minutes.
- **If Tuesday's job never ran or was killed,** block 1 keeps saying `STOP: too early`. Don't
  run `run_alert.sh tuesday` late: from Wednesday it takes the next week's results. Take the
  missing week by hand (`collect --results-week 17`, "End of season"), make the page again, and
  in block 1's second check put the date of the last Tuesday run that finished.
- **The commit needs Jeff's OK,** between blocks 3 and 4.
- **For another season,** change the dates `2027-01-06` (the day) and `2027-01-05` (the Tuesday
  before it), the folder `2026` in all four blocks, and the year in block 4's message.

#### Block 1: copy

```bash
(
cd ~/Projects/fantasy-football && [ -f logs/alert-tuesday.log ] && [ -d ~/Projects/fantasy-football-data/2026/cbs/weekly ] || { echo "STOP: wrong place. The logs or the private data repo are not on this computer. Run it on the Mac mini."; exit 1; }
grep -q '^=== run_alert tuesday (live) finished, exit [0-9]* 2027-01-05 ' logs/alert-tuesday.log || { echo "STOP: too early. The Tuesday job of 2027-01-05 has not finished, so week 17 is not all in the logs."; exit 1; }
[ -e ~/Projects/fantasy-football-data/2026/sffl/snapshot-2027-01-06 ] && { echo "STOP: this ran before. The folder snapshot-2027-01-06 is already there. If that run said GOOD, go on with block 2."; exit 1; }
mkdir -p ~/Projects/fantasy-football-data/2026/sffl/snapshot-2027-01-06/logs &&
cp logs/{alert-tuesday,alert-friday,alert-sunday,gameday}.{log,err} ~/Projects/fantasy-football-data/2026/sffl/snapshot-2027-01-06/logs/ &&
( for f in {alert-tuesday,alert-friday,alert-sunday,gameday}.{log,err}; do cmp "logs/$f" ~/Projects/fantasy-football-data/2026/sffl/snapshot-2027-01-06/logs/"$f" || exit 1; done ) &&
echo "GOOD: eight logs copied, each the same as the original. Next: block 2." || { echo "STOP: the copy is not complete, or a job wrote to a log meanwhile. Move the new folder snapshot-2027-01-06 to the Trash and run block 1 again."; exit 1; }
)
```

#### Block 2: add to the list

```bash
(
cd ~/Projects/fantasy-football-data && [ -f MANIFEST.sha256 ] && [ -d 2026/cbs/weekly ] || { echo "STOP: wrong place. The private data repo is not on this computer. Run it on the Mac mini."; exit 1; }
ls 2026/sffl/snapshot-2027-01-06/logs 2>/dev/null | grep -c . | grep -qx 8 || { echo "STOP: too early. The eight copied logs are not there. Run block 1 first."; exit 1; }
grep -q '/snapshot-2027-01-06/logs/' MANIFEST.sha256 && { echo "STOP: this ran before. The list already has these logs. Go on with block 3."; exit 1; }
git diff --quiet HEAD -- MANIFEST.sha256 || { echo "STOP: the list has another change that is not committed. Commit or undo that one first."; exit 1; }
shasum -a 256 ./2026/sffl/snapshot-2027-01-06/logs/* >> MANIFEST.sha256 &&
LC_ALL=C sort -k 2 -o MANIFEST.sha256 MANIFEST.sha256 &&
grep -c '/snapshot-2027-01-06/logs/' MANIFEST.sha256 | grep -qx 8 &&
shasum -a 256 -c --quiet MANIFEST.sha256 &&
echo "GOOD: 8 lines added, and every file in the repo matches the list. Next: block 3." || { echo "STOP: the list was changed but is not right. Undo it with: git -C ~/Projects/fantasy-football-data checkout HEAD -- MANIFEST.sha256"; exit 1; }
)
```

#### Block 3: stage and look

```bash
(
cd ~/Projects/fantasy-football-data && [ -f MANIFEST.sha256 ] && [ -d 2026/cbs/weekly ] || { echo "STOP: wrong place. The private data repo is not on this computer. Run it on the Mac mini."; exit 1; }
git ls-tree -r --name-only HEAD | grep -q '/snapshot-2027-01-06/logs/' && { echo "STOP: this is committed already. Nothing to stage."; exit 1; }
grep -c '/snapshot-2027-01-06/logs/' MANIFEST.sha256 | grep -qx 8 || { echo "STOP: too early. The list does not have the eight logs. Run block 2 first."; exit 1; }
shasum -a 256 -c --quiet MANIFEST.sha256 || { echo "STOP: a file in the repo does not match the list. It is named above. Stage nothing yet."; exit 1; }
git add 2026/sffl/snapshot-2027-01-06/logs MANIFEST.sha256 || { echo "STOP: git could not stage the files. Its reason is above."; exit 1; }
git status --short
git diff --cached --stat
git diff --cached --name-only | grep -c . | grep -qx 9 || { echo "STOP: not exactly nine files are staged. Something else is staged too, or a log is missing. Commit nothing yet."; exit 1; }
git diff --cached | ( cd ~/Projects/jarvis && /usr/bin/python3 -B -c 'import sys, jarvis.secrets as s; print("secret scan:", s.find_secrets(sys.stdin.read()))' ) | grep -x 'secret scan: \[\]' || { echo "STOP: the secret scan found something or did not run. Commit nothing yet."; exit 1; }
echo "GOOD: nine files staged (eight logs and the list), no secrets. Next: Jeff's C&P, then block 4."
)
```

#### Block 4: commit and push, only after Jeff's C&P

```bash
(
cd ~/Projects/fantasy-football-data && [ -f MANIFEST.sha256 ] && [ -d 2026/cbs/weekly ] || { echo "STOP: wrong place. The private data repo is not on this computer. Run it on the Mac mini."; exit 1; }
git ls-tree -r --name-only HEAD | grep -q '/snapshot-2027-01-06/logs/' && { echo "STOP: this is committed already. If the push failed, run: git -C ~/Projects/fantasy-football-data push origin main"; exit 1; }
git diff --cached --name-only | grep -c '/snapshot-2027-01-06/logs/' | grep -qx 8 && git diff --cached --name-only | grep -c . | grep -qx 9 || { echo "STOP: too early. The eight logs and the list are not what is staged. Run block 3 first."; exit 1; }
git commit -q -m "Keep the last dated copy of the 2026 digest logs" || { echo "STOP: git did not commit. Its reason is above."; exit 1; }
git push -q origin main || { echo "STOP: committed here, but the push failed. Run: git -C ~/Projects/fantasy-football-data push origin main"; exit 1; }
git status -sb
echo "GOOD: committed and pushed. The line above should be only: ## main...origin/main"
)
```

### The jobs rest by themselves

Since 2026-12-28 (`src/sffl/offseason.py`). Nobody switches a job off in January or on in
August. Each job works up to its last day in the league profile (`rest: last_day:`) and works
again from `until`. Every scheduled job in `ops/` needs a row here
(`tests/test_end_of_season.py`).

| # | Job | Name in the profile | 2026: last day | Why then |
|---|---|---|---|---|
| 1 | `com.sffl.gameday` | `gameday` | Tue 2027-01-05 | It exists for Jeff's lineup, and STRIPES ends with week 17 |
| 2 | `com.sffl.alert.sunday` | `sunday` | Tue 2027-01-05 | The same, and it collects no results |
| 3 | `com.sffl.alert.friday` | `friday` | The day the last sweep is done, from 01-20; at the latest Sun 2027-01-31 | It takes week 17's corrected results on 01-08 and week 18's on 01-15 |
| 4 | `com.sffl.alert.tuesday` | `tuesday` | The same | It takes week 17's results on 01-05, and week 18's on 01-12 and 01-19 |
| 5 | `com.sffl.cbs-login` | `login` | The same | It carries the sweeps, and it notices a sign-out |

- **A resting run** writes one line in its log (`The season is over: the sunday job rests
  until 2027-08-01. Nothing is sent.`), keeps the Overview line fresh, sends nothing and exits
  0. So `job-status` and the missed-runs check, which go by the log's age and the exit code,
  stay green.
- **A job rests only on dates read from the file.** A missing or odd date, one before the
  season's end, last season's dates under a new `season:`, a file that can't be read or a
  crash: the job works as always, with one `WARN: can't tell whether the <job> job rests` line
  in its `.err`. `sffl rest --job sunday --dry-run` shows what a job would do today (exit 10:
  it rests).
- **Tuesday, Friday and the sign-in check wait for the sweeps**, because a sweep that failed
  needs the sign-in and a next try. The latest day is 2027-01-31: that gives the last sweep 12
  mornings and still ends a finished season's digests in January. A sweep can still be run by
  hand after it.
- **The price is four digests about a finished season** (01-08, 01-12, 01-15 and 01-19). A
  Friday one can still be critical. To end them, set `friday` and `tuesday` to 2027-01-05:
  the sweeps take the same results, and what is lost is their earlier copies.
- **August is loud on purpose.** From `until` the jobs work again, and until steps 2 and 13
  are done every digest opens with `!! STALE SEASON VALUES`.
- **To keep the jobs running all year,** take the `rest` block out of the profile.
