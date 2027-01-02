# NEXT — pick up here

Handoff notes for a fresh session. Read this first, then the spec and the relevant plan.

## CURRENT ARTIFACT FACTS — machine-checked, do not hand-drift

<!-- BEGIN MACHINE-CHECKED FACTS -->
<!-- Every line in this block is asserted against the committed artifact by
     tests/test_docs_match_artifacts.py. If you change an artifact, change this
     block in the same commit - the test fails otherwise. If prose elsewhere in
     this file disagrees with this block, THIS BLOCK IS RIGHT and the prose is
     stale: the rest of the file records history and is full of superseded
     numbers left deliberately in place. -->

- market_curve_a: `2.028495994199789`
- market_curve_b: `0.6511171620237226`
- market_mae: `4.4154`
- market_top10_mae: `9.1609`
- market_top10_bias: `4.1025`
- market_team_qb: `21` units, MY$ mae `7.7886`
- market_draftable: top10 mae `9.2624`, top10 bias `-9.2624`, mae `3.9878`
- market_policy_margin: `5.2614`
- market_policy_k_picks: `starter` `starter` `starter` `starter`
- market_policy_k_flips: `no`
- market_round_one: `12` slot bids, pick `starter`
- isotonic_stats: `pass_cmp`, `rec_ct`, `rec_yds`, `rush_yds`
- interpolated_stats: `def_pa`, `def_ya`, `pass_yds`
- isotonic_dataset: `127` players / `2339` player-weeks
- interpolated_dataset: `46` players / `777` player-weeks
- weekly_groups: `RB-WR-TE`, `TQB`, `DST`, `K`, `RB-WR-TE-ROS`, `TQB-ROS`, `DST-ROS`, `K-ROS`
- full_suite: `2584` passed

<!-- END MACHINE-CHECKED FACTS -->

`top10_bias` is **+4.1025**, positive. It is not −0.25: that number was fabricated, sat in
two docstrings and a test for weeks, and cost this project real time before anyone
measured it. Never quote a diagnostic from memory.

## THE DIGEST HAS TABLES IN JARVISOS 2027-01-01: built on `john/digest-tables-0101`

How it works: `docs/operations/in-season-alerting.md`, "What the Feed shows".

- **It goes live only after the Control Room's update that draws tables in the Feed**
  (`pepper/feed-tap-0101`, staged 2027-01-01). The live Feed draws none, so before that update
  these would show as bare `|` lines.
- **The plain text didn't change.** All 32 archived digests were made again with the old and the
  new code and print the same words, so the log and `season_page`, which reads it, are as before.
- **The links have a table of their own,** because only in a cell does the Feed show an address as
  its host. That host is 51 characters, too wide to stand beside the numbers.
- **Widths:** the Feed wraps cells, and turns a table into cards only when its longest words don't
  fit. A locked player has a `*`, not the word, so that his row stays on one line.
- **Not checked live:** nothing was sent, and no phone has shown it.

## OUTPUT/ HAS A GUARD AND THE NTFY IS FIXED WORDS 2027-01-01: built on `john/output-guard-0101`

Findings 4 and 10 of Ultron's January audit.

- **`tests/test_output_guard.py`** reads every file of `output/` from git's index, so a staged
  render is checked before its commit. It allows only our own layout (columns, kinds of value,
  prose, and EST$ falling with MY$), so a vendor's column fails whatever it is called, and so does
  a new one of ours until someone checks it and adds it there. All 13 tracked files pass.
- **What it can't see** is in its docstring, mainly a vendor's numbers under our own headings. A
  renderer that reads a new source still needs a person.
- **The fallback ntfy** (`notify.fallback_words`) says which digest it was, whether JarvisOS
  reached the phone, and where to read it: the Feed when `job-alert` says `feed: "kept"`, else the
  log on the mini. No digest text, link or button.
  The way through JarvisOS is unchanged. Not verified live: nothing was sent.
- **The cost:** if neither JarvisOS nor Discord takes a digest, its text stays in that day's log.
  The ntfy counts as sent, so no second one is made.

## A DIGEST THAT FAILS SAYS SO, AND ONE PER KICKOFF WINDOW 2026-12-31: in main (2d54c7e) (board 4e4ff354)

How it works: `docs/operations/in-season-alerting.md`, "The alert says the digest failed" and
"When one is due". No plist changed, so nothing needs an install.

- **The last resort.** A crash, a hang or a dying script used to leave Jeff with an old digest
  and no word. Now one short alert goes out, once a run (`ops/digest_failed.sh`,
  `src/sffl/last_resort.py`). It depends on the file `sffl alert --outcome` writes, never on the
  exit code alone: a digest that reports a problem exits 1 too.
- **A dead browser helper is a `CaptureError`.** Playwright 1.60 then raises a bare `Exception`
  ("Connection closed while reading from the driver"), which no handler caught. Seen for real by
  killing its Node process, without a browser. So such a run now sends its digest.
- **A digest that no channel took is made again**, up to three times in 20 minutes.
- **One digest per kickoff window** on Wednesday to Saturday. Saturday of week 17 gets two, at
  15:15 and 18:45; the old rule left out the 20:00 game.
- **Tests can't send:** they run `digest_failed.sh` in a scratch tree where python is a stub, and
  its second way finds the Jarvis command by its place beside the real repo, so a copy finds none.
- **Open:** (1) Sunday after 11:45 and Monday have no digest: designed for 2027, next section.
  (2) `collect` and `login-check` have no time limit; a hung `collect` would keep that job
  from starting next time. (3) A restart in the middle of a digest, or a run that never started,
  is still silent. (4) After a crash the JarvisOS Overview keeps the last digest's line until it
  shows as old. (5) A day's second digest is not archived.
- **Not checked live:** no real crash, hang or outage, and no second digest on one day.

## A DIGEST BEFORE SUNDAY'S LATE GAMES AND MONDAY'S: designed 2026-12-31 for 2027, NOT built (board 9c26350b)

Not built in 2026, because one Sunday was left. Build it in August with the season's other changes.

- **What it is worth:** on the 9 Sunday 11:45 pages archived with results (weeks 7 to 14 and 16),
  34 starters had a game at 16:05 or later or on Monday. 3 of them then didn't play (weeks 9, 11
  and 12). In two a bench player could still have come in once the inactives were out.
- **When it speaks:** only when a starter who isn't locked won't play, a slot is open, or the run
  couldn't check, and for the first two only when the best lineup that can still be set differs.
  Reuse `starters_out` and `starters_unchecked` in `_cmd_alert`. Never for a move that rests on
  projections alone: the 11:45 digest has made that one, and saying it twice is nagging.
- **Silence is a success.** `_cmd_alert` writes "not sent" when nothing went out, and
  `run_alert.sh` then makes the digest again. The silent path needs a word of its own in the
  outcome file ("quiet"), exit 0, one line in the log, and still the Overview line.
- **Times:** Sunday 15:15 and 19:05, Monday 19:05. Not 18:45: inactives come 90 minutes before
  kickoff, so 18:50 for a 20:20 game. Simplest is 19:05 in `SLOTS` for every day; a 20:00 game
  still has 55 minutes. All Monday kickoffs on the saved pages were 20:15; an earlier one would
  need its own time. Sunday 11:45 stays the regular job's alone, so in `gameday.extra_digests` a
  Sunday window counts only when its slot comes after 11:45.
- **Where the weekdays are listed:** `extra_digests`, `run_alert.sh`, `digest_failed.sh`,
  `--game-day` in `cli.py`, `DAYS` in `last_resort.py`, the texts of `run_gameday.sh`, the
  runbook and `gameday.py`'s docstring.
- **The plist:** three more entries in `ops/com.sffl.gameday.plist` (Weekday 0 and 1), 18:45 made
  19:05 in the others, and the job loaded again: Vision's and Jeff's step, on the same day as
  the code, because a slot the job doesn't fire at is a digest that never goes out.
- **Tests:** each window; none for Sunday 13:00; silence sends nothing, isn't made again and calls
  no `digest_failed.sh`; a failed capture speaks; plist against `SLOTS`; the rest after `last_day`.
  A Monday run files a `-sunday` unit dated Monday: `season_page` and `collect` must read it right.
- **By hand until then:** `ops/run_alert.sh sunday --dry-run` prints the digest for the games still
  to come and sends nothing. Not tried on a Sunday afternoon.

## PLAYERS WHO WON'T PLAY 2026-12-31: in main (11d28f8) (boards ec25415e, a9eef65f)

Nobody CBS has out, and nobody on a bye, is a start in the digest, `sffl week` or `sffl lineup`,
whatever he still projects. How each one treats him: the runbook, "Players who won't play".

- **`cbs_icons.mark_page` is the one place a saved page's labels are read** (`live_labels` for the
  team page open in the browser). Only the digest had them, since 2026-11-10: `week` had the check
  but never the labels, and `lineup` had neither. Both trusted CBS to zero the projection.
- **CBS doesn't always.** On the 22 archived digests with labels, 203 of 2,637 rows of ruled-out
  players with a game were above zero (O 50 of 561, IR 120 of 1,988, PUP 33 of 86, SUSP 0 of 2).
- **`score_week` gives a player on a bye 0.** Every defense on a bye had scored 12.00 (80 of 80
  rows): an empty line reads as a shutout. Nine digests offered one as a pickup (10-23, 11-03,
  11-10, 11-13, 11-20, 12-01, 12-04, 12-08, 12-11), and the 11-17 total was 12 too high. Jeff's
  team pages (saved since 10-19) never show a defense on its bye, except his own Patriots that
  Tuesday.
- **CBS's plain "Inactive" icon** (`icon-news-inactives`, no week, no injury) used to be dropped
  without a word. It is Out now, unless it can be last week's (`cbs_icons.settle_inactive`; when,
  and the archive's figures: the runbook). 13 of the 201 archived ones had no other label that
  ruled the player out, none of them Jeff's. Any other icon nobody knows is said too.
- **Replay:** all 31 archived digests, `70e8b0fd16ee924db8bc4b9aef747994c9b3d783` against this
  branch, offline. 18 are word for word the same. Nine differ in the pickups they offer (11-17
  also in the Patriots' points), and four (10-20, 10-23, 10-27, 10-30) only in the note beside the
  DROP. No START or SIT changed. 10-23 offers no bye defense in the
  old version either, because main stopped that with the clear dates of 12-26.
- **Was Jeff ever told wrong?** No best lineup in weeks 1 to 16 held a player already ruled out
  when the digest went out. Those who then didn't play were questionable that day, or on a bye
  with the warning. The pickups above are the exception.
- **Checked** by taking each of 61 guards out in turn (every one turns a test red), and by dry runs
  of `lineup` and `week` on the archived pages of 11-17 and 12-29, `lineup` on 12-04 too, with a
  stand-in for the browser. **Not checked:** `lineup` against the live team page. It reads that
  page with the script the alert uses (`capture._capture_page_with_icons`).
- **Open:** a pickup in the digest doesn't show that he is doubtful or questionable. The DROP still
  names a good player who only misses this week, now with a note beside him. `sffl week` joins on
  names, so it keeps one of a Team QB and a defense of the same club (it warns); `lineup` and the
  digest don't have that. Some traded players' rows show their old team's opponent in a bye week
  (SF, PIT, SEA and ATL, weeks 8 to 11), so their bye is missed; which cell is stale isn't known.

## THE JOBS REST AND THE LAST SWEEPS RUN BY THEMSELVES 2026-12-28: in main (aa01456, 12354d5, 779cbd6, 438b75f, 64f57e9, e3ab7af, 8c7d83b, 2b92c29, 2939c3e); three small ones on `john/january-notes-1230` (board 5889c5de), wanted live by Tue 2027-01-12

Nobody switches the five jobs off in January or on in August, and nobody runs the two sweeps.
What each job does and why: the runbook, "The jobs rest by themselves" and "End of season".
No plist changed, so nothing needs an install.

- **The dates are in the league profile** (`rest:`, `sweeps:`). `src/sffl/offseason.py` reads
  them; the season's computed end can only refuse a date, never cause a rest.
- **The scripts ask `sffl rest --job <job>` first, and only exit code 10 means "rest".** Any
  other answer, a crash included, lets the job work as always. Keep that shape: a wrong rest in
  season would silence real alerts.
- **The 09:00 sign-in check carries the sweeps** (`sffl sweep`): it is the only job that still
  works and runs on both Wednesdays, and a failed sweep gets a try every morning.
- **2027-01-31 is the latest day** for Tuesday, Friday and the sign-in check, so a sweep that
  never works can't keep them on for good. The plan had said 02-28.
- **A sweep holds each results page against the week's own copies** (`gamelogs.unit_doubts`):
  CBS's pages don't name their week, so one wrong page served 18 times read as "18 of 18".
  Matching any weekly copy is enough (`gamelogs.references`), because the first can be a bad
  one. A copy that can't be that week, going by the other weeks, speaks for nothing. Measured
  2026-12-29 on the archive's 23 units (weeks 1 to 15): none refused, also not as the archive
  stood on each unit's own day; each week offered as every other week, 210 of 210 refused, with
  the week's own copies on file and without them. Season totals under a week's own games and
  pages on which nobody played: 15 of 15 weeks refused. The backfill's projections pages aren't
  checked.
- **Two loosenings, after Ultron's review of 12-29:** more players than an earlier copy is no
  doubt, only fewer is (a half-drawn Tuesday page must not beat Friday's whole one); and a copy
  on file isn't judged by a week whose first copy came later, so one wrong page can't discredit
  the week it shows. Later copies still count for a week, because they can only clear it.
- **Notes that ask nothing of Jeff are gone:** a doubtful copy after 01-05 is only logged while
  its week has a good one; a rollover after sweep 1 is said once and ends sweep 2; any other
  failure is said once, again when it changes or sweep 2 comes due, and on the last morning. The
  job still exits 1 on the silent mornings.
- **A rollover takes two mornings** (`_first_blank` in `cli.py`): one blank morning can be CBS's
  statistics being down, so its note says only that CBS shows nobody as having played. A page
  that shows anything else starts the count again; one that doesn't load says nothing, and among
  blank ones it is no other news for Jeff either. A morning that breaks or is killed starts it
  again too: `"blank"` is off the record while a sweep reads. So sweep 2 ends on 01-21 at the
  earliest when CBS has rolled over.
- **The record** (`data/cache/season-sweeps.json`) holds the finished sweeps, `"said"` (the last
  note, with its season and the sweeps' days) and `"blank"` (the first blank morning). One
  written by 12354d5 still works, and costs one note more at most.
- **Missing copies on the Pi or in the private repo are made before the sign-in counts,** so a
  sign-out on 01-31 can't turn a missing copy into "18 of 18". When every week is in and every
  copy made, a sign-out no longer keeps the sweep open.
- **"Missing" means that no sweep has the week** (`_earlier_copies` in `cli.py`). For weeks that
  the 01-13 sweep has, the last note says that the earlier copies stay, and the title is "The
  season's last numbers" instead of "Season numbers missing".
- **The last note says when a backup copy may not be there** (board 42778c83, in main as
  64f57e9). On the last try, and only then, the copies of `kept` weeks are
  made too, whatever CBS showed (`_never_copied`: not those of a sweep on record, because it is
  recorded only with every copy made, so a Pi that is down on that one day is no news). A sweep
  that broke that morning makes them in `_say_stopped`. The words are "could be made or checked":
  with the Pi away nobody can tell which. When nothing but a copy failed the title is "A copy of
  the season's numbers failed". The reason names only weeks CBS gave a page of, or a wrong one;
  what counts as the same note goes by the kind of reason, so a lost page is still no news.
- **A failure on the mini itself is not called a backup's** (board 1b263a12, 2026-12-30,
  `CopyTrouble` in `cli.py`). A page that couldn't be filed in the archive reads "The Mac mini
  couldn't file or check every page", on any morning. A copy there that fails its checksum is
  named instead (board adb02542, 2026-12-30), and so is where a good copy is (board c2e043e5,
  `find_backups` in `collect.py`): "The Mac mini's own copy of week 3 is damaged; John puts it
  back from the private repo", or from the Pi. When neither has one he takes the week from CBS
  again while it is there, and when that can't be told the note says so. The damaged copy isn't
  among those that "stay", and as no morning mends it, the note says "It tries the rest again" only when there is a rest, and else nothing
  about trying again. `Step.damaged` in `collect.py` carries the week; the weekly note leaves out
  its line about a rerun then.
- **Three leftovers of that** (board a8e2c128, 2026-12-30, in main as 2939c3e). "Neither
  has a good one" is said only when both were looked at: a folder of the weeks that isn't there,
  or anything on the way that can't be opened, reads "couldn't be checked" (`_good_copy` and
  `_ON_THE_PI` in `collect.py`). A week with two damaged copies gets the worst of its answers
  (none, not known, the places). And a Pi that comes and goes sends no more notes: next to a damaged
  copy neither "couldn't be checked" nor a backup that failed that morning is news. The record's
  `"backups"` holds the last real answer for each week, so "the Pi", then no answer, then "none"
  still sends the second note.
- **Three more small ones** (board 5889c5de, 2026-12-30, on `john/january-notes-1230`).
  "Couldn't be checked" that turns into "neither has a good one" is sent, once
  (`_say_failed_sweep`); that a good one was found after all is still only in the log. An answer
  kept from last January counts for nothing (the season is the one in `"said"`). "You hear from it
  when that changes" is left out when only backup copies are left to make beside a damaged one,
  because no note follows then (`news` in `_ending`). And two damaged copies of one week with good
  backups in different places name both: "John puts them back from the Pi and the private repo".
  Known and left: when a second kind of note says "couldn't be checked" about a week that Jeff
  already heard neither place has, "neither" the next morning isn't said again.
- **On the last morning** `_copy_kept` also checks the mini's copies that a recorded sweep made,
  so a rollover confirmed on 01-31 can't say "nothing is missing" over a damaged one. When a
  sweep broke that day with everything in and copied, the note says that nothing is left to do.
  The runbook's by-hand command names the league, and says what no output means, when it sends
  Jeff nothing, and what to do about a half-made folder on the Pi or in the private repo.
- **The six rare cases** (Ultron's five lows of 12-28 and the 01-12 check, 2026-12-29): the
  weekly copies are checked too, but always kept, and the game logs and the season page skip a
  doubtful one; any weekly copy is enough; two weeks with the same opponents are both refused;
  each week is archived as it is read; a sweep reads unless CBS is signed out; `collect` says
  each Tuesday and Friday which week has no good results. How each reads: the runbook, "End of
  season".
- **Known limits:** two weeks without any copy, where CBS serves one page for both and only one
  can be read that day: that one is filed, and the other is refused later. And a projections
  page that hangs keeps its own week out, because a week is archived once, with both. And a
  sweep page as half drawn as one of the week's own copies matches it, and is then the newest.
  Statistics that are down two mornings in a row still read as a rollover: what is lost then is
  late corrections, never a week.
- **A crash or a hang is said too**, with the number of weeks in, and a kill after three hours. With
  Playwright's real driver and a stand-in for Chrome that ignores a polite stop, the stand-in was
  gone 35 seconds later, which is why `ops/run_gameday.sh` waits that long.
- **Checked** with the real scripts on a scratch home, CBS, the Pi and the data repo being
  stand-ins: every job on every date in `tests/test_offseason.py`, and all five jobs with the
  clock on 12-30 word for word the same as on `a2984fec47b728c5c63829a16fe9427331c8ebe0`.
- **Not checked:** the sweep against the real CBS. Not known: whether CBS still serves every
  past week in January, and on what day it rolls over.
- **To look at:** on 01-12 after 16:45, `logs/alert-tuesday.log`: `COLLECT DONE` means weeks 1
  to 18 each have good results, and `COLLECT FAILED check results` names a week that doesn't.
  On 01-13 and 01-20 after 09:00, `logs/cbs-login.log` and Jeff's one line; on 01-09, that
  `logs/gameday.log` says the job rests.
- **Open:** four digests about a finished season still go out (01-08, 01-12, 01-15, 01-19), and
  a Friday one can be critical. Setting `friday` and `tuesday` to 2027-01-05 ends them, at the
  price of the earlier copies of the same results.
- `job-alert` shows a sweep as "Fantasy season's last numbers" (its own title since 2026-12-24).

## THE SEASON ON ONE PAGE 2026-12-28: in main (1352b62, a2984fe) (board 75eacfb5)

`sffl season-page` (`src/sffl/season_page.py`) writes Jeff's season into a private Markdown
file from what is already stored. The step for 2027-01-06 is in the runbook's "End of season".
The page holds league results: it stays out of this repo, and so do its figures.

- **What it reads:** the results pages and team pages in the archive, the auction prices, and
  the digests in the main checkout's `logs/`. No projections, no vendor file, no network.
- **Who was on the team in a week** comes from that week's team page, then its last game-day
  digest, then the Tuesday after (saved before Wednesday's claims).
- **What the digest advised** is the digest's own START / SIT table. The lineup Jeff had is
  the digest's best lineup with those moves undone.
- **A move he made after the Sunday digest can't be seen directly.** One that is in place on
  Tuesday's page is listed apart and not counted. So is one where the next page has both
  players in the lineup, one whose player had started, and one with no saved kickoff time
  (weeks 1 to 5 have no team page).
- **Jeff's word settles a week's lineup.** A private answers file holds the lineups he gave
  (runbook). It doesn't settle whether the advice came in time: without a kickoff time a
  move is still not counted. A lineup that can't be right stops the command (a week typed
  twice, a wrong number at a position, against a player who had already played).
- **Several digests in a week:** each player follows the latest one before his kickoff, so
  nobody's points count twice (`Season._moves`).
- **What can't be settled is said, never guessed.** The Missing section names a week with an
  earlier digest's move that can't be placed (`unsettled`; Jeff's answer can't clear it), and
  one where a starter had no projection or no match on the results pages, or where the digest
  left a slot open in a week Jeff gave (`unclear`). Neither can read "your lineup was the
  digest's".
- **The digest logs:** a first copy was made in the private data repo on 2026-12-28; the last
  one is due on 2027-01-06, right after the page, and pushed before Friday 01-08 16:45. Four
  blocks, one paste each (runbook, "Last copy of the digest logs"), tried on stand-in folders
  2026-12-31, not yet on the real ones.
- **`--out` refuses any folder in a git repo** except a `data/weekly/` that git ignores
  there, for `gamelogs` too. When git can't answer it refuses, and says so.
- **The early digests carry no date** (before 10-20). `UNDATED` holds their weeks, found by
  scoring the archived projections of weeks 1 to 7 against the points each digest printed.
  A log with another number of undated digests uses none of them.
- **Missing for good:** a game-day digest for weeks 2 and 15, and CBS's standings, so where
  he finished is typed in with `--finish`.
- **Not built:** the plan's line in the Overview file. It would change what the live alert
  jobs write, and Jarvis names the page in Chat anyway.

## NO MOVES FOR PLAYERS WHO HAVE PLAYED 2026-12-26: built on `john/played-games-1226` (board 13979830)

The Saturday 12-26 15:15 digest advised swapping two kickers who had both played on Friday.
`sffl alert` now locks each player five minutes before his kickoff (CBS's rule) and gives the
best lineup that can still be set. How it reads: `docs/operations/in-season-alerting.md`,
"The digest says LOCKED".

- **Where:** `gameday.read_locks` (dates from `--week1`, the page's week and its weekday),
  `cbs_roster.parse_games`, `Candidate.lock` in `lineup.py`, `alert.Locked`.
- **Checked** by replaying all 29 archived digests on old and new code. Lineup advice changed
  only on Fri 12-25 16:45 and Sat 12-26. Pickups changed on 10-23 and 11-13 (a defense that
  had played on Thursday, or whose slot was held by one), and on 12-25 all three
  drops named a player whose game had started.

### Pickups for all 32 teams, and unknown is never "not started": `john/game-times-1226`

Off `a858568`, one staged step per board item.

- **No schedule was needed (05240972).** CBS's own tag on a free agent (`W (12/30)`) is the
  day he clears. Once his game comes before the next claims run, that is the Wednesday after
  the week. So `gameday.Locks.in_time` offers him only when he clears this week, and before his
  kickoff when that is known. It covers a player who has played and a claim that clears too
  late, for every team. Checked on 29 archived days: right on all 23,303 rows of teams whose
  kickoff was known.
- **Unknown stays put.** With no readable kickoff a player is neither moved nor dropped. When
  nothing can be told the digest suggests no moves or pickups, says why, and still goes out.
- **`sffl week` and `sffl lineup` follow the same rules (9ae5fd76).** `week` reads the
  kickoffs off the team page the last alert saved (`--team-page`), says when that was, and
  suggests nothing without one once the week has begun. `lineup` reads the live page and
  refuses when it shows another week, has no readable kickoff, or lists other players than
  CBS's lineup form. It still needs `--confirm` and a person at a terminal.
- **Not seen yet:** CBS's lineup form during a game. `lineup` was run only on made-up pages.
  `sffl claim` is unchanged: it can only drop a player CBS's own claim page offers.
- **Ultron's three points (2b5f9864).** A locked starter who is out reads `Name [Out]` in the
  LOCKED line. Pickups are ranked by the gain after the drop (`lineup.rank_adds`, digest and
  `week`), and an empty list says when nobody could be dropped. CBS keeps a game's kickoff
  line while it is played (pages of 11-27 and 12-25), so a live game locks its players.
- **January:** nobody has seen which year CBS's page header prints then, so 2026 and 2027 both
  count. Check it on the first page saved in January 2027.
- **`week1` is in the league file too**, for a run by hand. A test compares it with `WEEK1` in
  `ops/run_alert.sh`: change both for 2027.
- **Checked** by replaying every archived digest: lineup advice is the same on all of them.
  One pickup changed, on Friday 11-20: a defense that had played on Thursday.
- **Without a usable clock or week-1 date `sffl week` prints the lineup, says why it suggests no
  move, and exits 0** (board adb02542, 2026-12-30, in main as 8c7d83b). The digest says it in
  the same words. `sffl lineup` refuses without either (the clock: board c2e043e5).
- **A date typed wrong in the league file stops nothing** (board c2e043e5, 2026-12-30, in main
  as 2b92c29). `LeagueProfile` is the one place: `week1`, `trade_deadline` or
  `last_week` in quotes, or a date with a time, counts as missing, which every reader handles,
  and `mistyped` names it. In 8c7d83b a quoted `week1` stopped `sffl collect` before it filed
  anything, and a quoted `trade_deadline` stopped the Tuesday digest. Not repaired on purpose:
  a wrong rest would silence real alerts, so only a plain date counts. `collect` and the 09:00
  job tell Jeff once between them (`"mistyped"` in the sweeps' record) and log it every run.
  A run of either that finds nothing mistyped clears that, so the same mistake later is said
  again. With a `trade_deadline` that can't be read the Tuesday digest has no trade tips and says
  why in one line, because they could come after the real deadline (both: board a8e2c128, in
  main as 2939c3e). Without `week1`, `collect` takes 9 September as the start of the
  weekly check. The 31 archived digests replay word for word as on 2b92c29, each on its own day,
  trade tips included. **Not covered:** a league file that can't be loaded at
  all (broken YAML, a missing key) still stops the digest and `collect`. Once `DEFAULT_LEAGUE`
  names such a file every test fails, so it can't land unseen.
- **Ultron's three lows** (board a234c57c, 2026-12-30, in main as e3ab7af).
  `sffl week` says when the projection pages may be older than the last claims run
  (`gameday.clear_date_passed`), and "none can be had" only when every pickup could be checked.
  It says that the starters come from the saved team page too, without `--current`. When no
  player at all reads as a free agent, `week` and the digest say that the pickups couldn't be
  checked. That never happened on 36 archived pages (fewest: 1,606 rows). Not covered: the
  trade block and `sffl trade` still take a tag in a new shape for a team's name.
- **If CBS ever drops the tag's date**, the pickups are named as unchecked, not offered. The
  fallback would be nflverse's schedule file, from the host of the injury report; a job may
  not fetch it without Jeff's OK.

## ALERTS GO THROUGH JARVISOS 2026-12-21: built on `john/job-alert-1221` (board 3ca52078)

Built off `ed37be1`. `sffl.notify.deliver` hands every alert to the Jarvis release's
`bin/job-alert`, then sends today's ntfy unless that exited 0; how it works and the
severity table are in `docs/operations/in-season-alerting.md`, "How an alert reaches Jeff".

- **Landing order:** the Jarvis release that adds `bin/job-alert` first, then this. The
  other way round nothing is lost: ntfy and Discord go as before, and the run exits 1 with
  `[JOB ALERT FAILED] job-alert not found`.
- **Exit code:** a broken command makes the run exit non-zero although ntfy covered for it.
  The command asking for the ntfy (every alert until Jeff's Discord switch, and every
  critical one for now) does not.
- **Exit 1 is ambiguous**, so Discord goes by the command's JSON line: a Python program that
  dies on start exits 1 too.
- **Tests:** real stub programs for every exit code, a kill, a hang, a missing and an
  unstartable command. `tests/conftest.py` points every test at a path that doesn't exist.
- **Told means exit 0 plus `"send_ntfy": false`** in the answer (Ultron's review, L1). A
  Friday that couldn't check every starter is critical, like Sunday (L3).
- **Evidence for retiring ntfy:** count `[JarvisOS reached no device]` in the logs (L5).
- **At a glance:** the lock screen shows a fixed title, not the digest's first lines. A
  digest that couldn't read CBS and a lineup with an out starter or an open slot get their
  own (`alert.push_kind`). The live Jarvis release has both titles (checked 12-23).
- **Not verified live:** no real alert has gone this way. Check the first run after
  landing: a `[job-alert] {...}` line in `logs/alert-<kind>.log`.

## THE LINE ON THE JARVISOS OVERVIEW 2026-12-25: built on `john/outside-line-1225` (board e06aac0a)

`src/sffl/outside.py`, called last in `sffl alert` and `sffl login-check`; the shell scripts
are unchanged. What it writes and when: `docs/operations/in-season-alerting.md`, "The line on
the JarvisOS Overview". The file's contract is "Build 53" in the jarvis designs folder.

- **Inert until the Control Room makes the folder** (`~/.local/state/jarvis-os/outside/`).
- **The record is on the team page**, "(W - L - T)", playoffs included. On all 26 archived
  pages its games add up to the page's week minus one, so a week's result is the step from
  one record to the next. The first digest after landing has nothing to compare with.
- **New in the league profile:** `last_week: 17`. With `WEEK1` it gives the last day, Tue
  2027-01-05.
- **Not verified live:** the Control Room half isn't built, and no real job has written yet.
  Not known: what record CBS shows after week 17, or once the site rolls over. The line keeps
  the last record it saw.
- **The off-season line** is written by the resting jobs (section above), so it stays until
  August.

## CBS browser is installed Google Chrome (2026-12-18)

Jeff's re-login on 12-18 looped on CBS's captcha in Playwright's bundled Chromium
(it advertises automation). Every launch of `data/browser-profile` now goes through
`sffl.capture.launch_profile`: `channel="chrome"`, `--enable-automation` dropped,
`--disable-blink-features=AutomationControlled`. Login, headless capture and
lineup/claim all use it, because a profile written by Chrome 159 is not safe to open in
the older bundled Chromium. Chrome must stay installed at `/Applications/Google
Chrome.app` (Playwright's fixed path, so launchd needs no PATH). Verified by the Tuesday
12-22 16:45 job: signed in, every page captured headless, exit 0.

## CBS SIGN-OUT 12-18 TO 12-22, and why an exit 1 had no reason (2026-12-23)

- **What failed:** the CBS session ended between Tue 12-15 and Fri 12-18. The Friday 12-18
  and Sunday 12-20 digests went out, but said only `CAPTURE FAILED` and the login command:
  no roster, lineup or start/sit. Tuesday 12-22 ran clean on the renewed login.
- **Data not collected:** week 15's Friday and Sunday pages (projections, roster), and week
  14's Friday copy of the results, the one after stat corrections. Week 15's Tuesday pages
  and results and week 14's first results are in the archive. Sweep 1 (01-13) takes week
  14's results again, and week 15's projections as CBS serves them that day. The
  roster pages, and the projections as they stood on 12-18 and 12-20, are gone.
- **The fix:** `sffl alert` prints one `ERROR: <kind> alert: <problem>` line to stderr, and
  `ops/run_alert.sh` adds `ERROR: the alert failed (exit N)` for any failed alert. A failed
  collection no longer says "the alert itself already ran" when the alert failed first.
- **A dead session is noticed before the job** once the login check below is scheduled.
  Until then a lapse still costs that day's advice.

## LOGIN CHECK AND GAME-DAY DIGESTS (2026-12-23, board 16e1b6e7)

Built on the JarvisOS alert change above. How both work, and the times:
`docs/operations/in-season-alerting.md`, "The login check, and digests on holidays and
Saturdays".

- **New:** `sffl login-check` (0 in, 3 out and one alert, 4 no usable answer), `sffl
  kickoffs [--due]`, `src/sffl/gameday.py`, `ops/run_gameday.sh login|digest`, and
  `sffl alert --game-day <weekday>`.
- **Scheduled.** Both LaunchAgents (`ops/com.sffl.cbs-login.plist` and
  `ops/com.sffl.gameday.plist`) are installed, and the game-day one ran on 12-24
  (`logs/gameday.log`). The setup steps and the runbook's season end name both since 12-30
  (part of board 4e4ff354; `tests/test_end_of_season.py`). `tests/test_gameday.py` holds them to `SLOTS`. Their names stay outside `com.sffl.alert.*`: tests read that pattern as
  digest kinds.
- **The schedule is CBS's team page**, not an NFL feed: the repo has none, and the page
  already carries every rostered player's kickoff. Replayed on all 26 archived pages: an
  extra digest on Thanksgiving, Black Friday and the Saturday of week 15, Christmas Friday
  and the Saturday of week 16, and on no ordinary day.
- **Stale lines gone:** no trade block after `trade_deadline` (league profile), which also
  ends Tuesday's rest-of-season pages in the archive for the season; claims "overnight,
  Tuesday to Saturday"; Tuesday's targets show their own clear dates, like Friday's.
- **The `ERROR:` line** is printed after the sends, names a failed delivery, and names a
  sign-out that starts after the roster page.
- **Not verified live:** the check against CBS, and an extra digest. Christmas Friday is
  the first real one.
- **Any browser error now sends the digest** (`capture._browser_errors`). One that wasn't a
  timeout (the network down, another Chrome holding the profile) used to end `sffl alert` in
  a traceback with no digest. It reads `CAPTURE FAILED` and names the login only when CBS
  answered with its sign-in page. The collection note says the digest went out only after
  an alert that exited 0. Not seen with a real browser error, only a stand-in.
- **Closed 2026-12-31** (the section on a digest that fails, above): only the day's first
  kickoff was covered, and with the internet down nothing was sent again.

## END OF SEASON 2026: facts and plan (found 2026-12-15, docs only)

These are current-state facts. They sit below the machine-checked block, not in it,
because no committed artifact can assert a date or the private archive's contents. The
runbook's "End of season" section (`docs/operations/preseason-runbook.md`) has the
commands.

- **Banked:** on 2026-12-15 the archive held the results pages for every week from 1 to
  14 (4 pages a week). Weeks 1 to 5 have one backfill copy from 10-19, weeks 8 and 14
  have one copy, and the rest have two.
- **The clamp gap, fixed in `main` as `d3a0e0d` (board bc8b3b96, 2026-12-16):**
  `ops/run_alert.sh` clamps the week at 18 and Friday collects the week minus 1, so
  Friday 2027-01-15 (computed week 19) took week 17 again. The week computation now
  also prints the week before the clamp, and once that passes 18 Friday takes week 18.
  `test_the_weeks_around_the_end_of_the_season` runs the script's real arithmetic for
  computed weeks 17 to 20 (and 1 and below) in all three modes; on main's script only
  the two Friday cases past 18 fail. Week 18's first copy still comes on Tuesday
  2027-01-12; its corrected copy comes on Friday 2027-01-15 (check the archive for a wk18
  results unit dated 01-15), and again from the Tuesday 2027-01-19 run and sweep 2.
- **STRIPES ends with week 17** (Tuesday 2027-01-05). The week 18 runs matter only for
  the data.
- **The two sweeps** (Wednesday 2027-01-13, weeks 1 to 18; Wednesday 2027-01-20, weeks 17 and
  18) run by themselves, and the jobs rest by themselves (section "THE JOBS REST AND THE LAST
  SWEEPS RUN BY THEMSELVES"). They also catch corrections later than Friday 2027-01-15.

## FLAT-TOP GATE 2026-12-17: in `main` as `d0216b3` (boards 9a89dd35, 32d86573)

Built off `6f55c57`. A pass/fail gate, not a
cost term, that a third policy or a new curve round would have to pass before joining the
`starter`/`draftable` comparison. Spec written and saved before measuring:
`docs/superpowers/specs/2026-12-17-flat-top-gate.md` (it predicted acceptance 2, half
passing, from the 12-17 figures; acceptance 3, starter rejected, was not predicted).
**Result: acceptance failed on 2026, nothing adopted.** `top10_cost`,
`choose_policy`, `market/2026.yaml` and the pick (starter) are unchanged. The flat-top
hole is still open.

- **The gate** (`fit.flat_top_gate`, over the rule's ten by price paid): (a) order,
  `fit.order_tau`, a Kendall-style tau with board ties counted wrong, must be no worse
  than starter's; (b) spread, `fit.spread_ratio` = MAD(board $) / MAD(paid $), must be
  within 0.5 to 2.0 (`fit.SPREAD_BAND`). Both sides rounded to cents. Made-up cases in
  `tests/test_flat_top_gate.py`.
- **2026** (`poc/flat_top_gate_check.py`, aggregates only):

  | board | tau (starter +0.364) | spread ratio | gate | wanted |
  |---|---|---|---|---|
  | starter | +0.364 | 2.887 | reject | pass |
  | draftable | +0.364 | 1.341 | pass | pass |
  | flat | -1.000 | 0.000 | reject | reject |
  | half (starter compressed by half, recentred) | +0.364 | 1.444 | pass | reject |

  **In plain terms:** starter's top ten is spread almost three times as wide as what the
  room paid, so a spread band rejects starter itself, and starter squeezed to half its
  spread lands inside the band. An order gate can't tell them apart (same order by
  construction). No band passes starter and rejects half without also rejecting a board
  with exactly the paid spread. Draftable and starter have the same tau (+0.364) and the
  same order error (3.40); the same order is inferred from that, not checked.
- **Rules for any future gate** (Ultron's 12-17 review, board 413f46c0): it uses the
  tie-keeping cut, `fit.top_by_price`, not `score_fit`'s first ten. In 2026 places 9 to 11
  tie at $30, so in the 2026 check pool order picked two of the three (under
  `top_by_price`, k = 10 is 11 players). The starter reference in the 2026 check is starter on the
  current curves (`calibration/2025.yaml`), the same curves as every board in it; a gate
  for a new curve round names whose curves the reference uses in its spec, before
  measuring. Also list the figures earlier results already bound before fixing a
  threshold: the 12-17 ladder terms bounded starter's ratio to 0.92 to 2.89 (the spec's
  review notes show how).
- **Next, if Jeff and Ultron want it:** John's alternative in the spec, a top set chosen
  by a pre-auction order and wider than ten (not measured, by the brief). It needs its own
  spec first.
- **Ultron's lows on 2c91eac2 (board 32d86573):** L1 `test_choose_policy_ignores_the_recorded_shape_terms_and_the_gate`
  (`tests/test_fit.py`, monkeypatched); L2 a dated result line under Status in the 12-17
  spec; L3 `order_error` rounds board $ to cents before ordering ties (docstring says so;
  the 12-17 2026 table is unchanged by it).
- **Ultron's lows on 9a89dd35 (board 413f46c0), wording only, staged on
  `john/gate-wording`:** the Result paragraph now says which failure was predicted, the
  same-order claim is labelled inferred, the 12-17 spec's Status line no longer covers its
  dated Result line, and the gate spec has dated review notes below "Result" (the
  0.92-2.89 bound, the $30 tie, the starter reference's curves).

## LADDER AND ORDER TERMS 2026-12-17: in `main` as `6f55c57` (board 2c91eac2)

Built in worktree `~/Projects/.worktrees/ff-policy-followups`, off `cab5f26`. Ultron's 12-16 review
asked for a sorted-ladder term and a rank-order term in `top10_cost` so a flat top can't
win. The terms, their weights and what counts as passing were written down before any
2026 number was computed: `docs/superpowers/specs/2026-12-17-top10-ladder-order-terms.md`
(with a same-day amendment, also written before measuring). **Result: the terms failed on
2026 and were not added to the rule. `top10_cost` is still mae + |bias|, the pick is still
starter, and the margin is still 5.2614. The flat-top hole is still open.**

- **The terms** (`fit.ladder_error`, `fit.order_error`, in dollars, over the rule's ten):
  the ladder term compares the shape (both sides sorted, each side's mean removed); the
  order term is the prices paid in the board's order against the prices paid sorted, with
  tied board values put in the worst order. Both are 0 for the prices paid plus a
  constant. `score_fit` reports them, and `fit-market` records them in
  `diagnostics.policies` (`top10_ladder`, `top10_order`) and prints them. They are
  recorded beside the cost, not added to it.
- **Spec test 1 (made-up top ten) passes** (`tests/test_top10_terms.py`). The candidate
  cost (mae + |bias| + ladder + order) beats the flat, half-compressed and reversed
  boards. It charges compression twice, the way bias is charged twice.
- **Spec tests 2 and 3 on 2026 fail** (`poc/top10_terms_check.py`, aggregates only):

  | rule's ten | mae | bias | ladder | order | rule cost | candidate cost |
  |---|---|---|---|---|---|---|
  | starter | 9.16 | +4.10 | 6.42 | 3.40 | 13.26 | 23.08 |
  | draftable | 9.26 | -9.26 | 1.52 | 3.40 | 18.52 | 23.44 |
  | flat (each at the ten's mean price paid) | 3.40 | 0.00 | 3.40 | 6.80 | 3.40 | 13.60 |
  | starter compressed by half, recentred | 3.93 | 0.00 | 1.84 | 3.40 | 3.93 | 9.17 |

  **In plain terms:** the ten highest prices paid are bunched (mean absolute deviation
  $3.40), so a board that prices all ten the same is only a few dollars off. Neither the
  shape nor the order of the top ten moves enough money to catch it. Under the candidate,
  starter would still win over draftable, but only by 0.36 (5.26 today). Starter's top is
  too steep (ladder 6.42), while draftable's top is about the right shape but sits $9.26
  low.
- **What is still needed before a third policy or a curve round:** a gate fixed before
  it is measured. The flat board above knows the prices it is scored on, so it stands for
  an in-sample fit, which is how a calibrated policy would be made. The order + spread
  gate was tried next and failed too: see "FLAT-TOP GATE" above.
- **Not changed:** `policy_k_record` (still mae + |bias|, for the |bias|-weight call).
  `poc/loo_top10_stability.py` is the 08-30 curve gate with its own pinned figures.

## POLICY K TABLE 2026-12-16: in `main` as `cab5f26` (board 342594d4, reporting half)

Built in worktree `~/Projects/.worktrees/ff-policy-gate`, off `60881a3`. **Reporting only: the rule
(`choose_policy`, `top10_cost`, fixed top 10 by price) is unchanged** until Jeff makes the
two calls below. The refit of `market/2026.yaml` added `diagnostics.policy_k` and changed
nothing else (same curve, same `policy: starter`, same figures; 184 lines added, none
removed).

- **What it prints and records** (`fit.policy_k_record` / `format_policy_k`; `fit-market`
  output and `diagnostics.policy_k`; `score-auction` output, both policies valued on copies
  of the board): both policies' mae, signed bias, how many under-priced, and cost (mae +
  |bias|) at k = 10, 12, 16, 24 (`fit.K_TABLE`); the pick at each k, its margin, and the
  |bias| weight at which it would flip; `pick_flips`, true when any k picks differently from
  the rule.
- **The top set** is cut by price with every tie at the k-th price kept
  (`fit.top_by_price`), so k=10 is 11 players in 2026 (three at $30) and pool order no
  longer decides who is in.
- **Round one apart:** `PriceMap.round_one` is the set of `pick_order` 1 prices, each
  franchise's silent-auction pick (12 of 12 in both 2025 and 2026, checked against
  `silent-auction-bids.csv`). The record scores the 12 slot bids on their own and re-runs
  the k table over the open-auction (round 2+) prices only. A prices file with no
  `pick_order` says it cannot split them.
- **2026, current curves (aggregates; cost = mae + |bias|):**

  | top set | n | starter mae / bias | draftable mae / bias (under) | pick, margin |
  |---|---|---|---|---|
  | all, k=10 (>= $30) | 11 (9 round one) | 9.56 / +2.50 | 9.81 / -9.81 (11/11) | starter, 7.55 |
  | all, k=12 (>= $29) | 13 (9) | 9.34 / +0.86 | 10.17 / -10.17 (13/13) | starter, 10.14 |
  | all, k=16 (>= $26) | 16 (12) | 9.68 / -1.39 | 10.61 / -10.61 (16/16) | starter, 10.15 |
  | all, k=24 (>= $20) | 28 (12) | 9.58 / -1.21 | 8.80 / -8.21 (26/28) | starter, 6.23 (draftable below weight 0.11) |
  | round one only | 12 | 10.02 / +0.22 | 10.31 / -10.31 (12/12) | starter, 10.37 |
  | open, k=10 (>= $23) | 10 | 9.95 / -6.36 | 9.84 / -9.84 (10/10) | starter, 3.38 (draftable below 0.03) |
  | open, k=12/16 (>= $20) | 16 | 9.24 / -2.28 | 7.67 / -6.65 (14/16) | starter, 2.79 (draftable below 0.36) |
  | open, k=24 (>= $11) | 29 | 8.51 / -0.51 | 5.92 / -3.15 (20/29) | starter, 0.05 (draftable below 0.98) |

  **The pick does not flip across k** (by price paid, ties kept): starter at every k, and
  on the round-one bids alone. It is solid where round one dominates the top; in the open
  auction it rests on the |bias| weight. There draftable has the lower mae from k=12 on and
  starter wins only because draftable misses one way; at k=24 the margin is 0.05.
  `poc/policy_order_check.py` now also runs k=12 and 24: by the vendor's pre-auction order
  starter wins at every k but only for a |bias| weight above 0.02 to 0.48; by the consensus
  order draftable wins at k=10, 12, 16 and 20 and starter at k=24 (by 0.18).
- **Jeff's two calls, unchanged, now with numbers:** (1) which miss at the top hurts more,
  over-pricing (starter: you pay the winner's price) or under-pricing (draftable: the room
  takes the player); this is the |bias| weight, and below about 0.1 to 0.4 the open-auction
  pick turns to draftable. (2) Whether round-one slot bids count: with them in, starter
  wins clearly; scored on the open auction alone it is close.
- Tests: `tests/test_policy_k.py` (new), plus `test_cli_fit_market.py`,
  `test_cli_score_auction.py` and the facts block (`market_policy_k_picks`,
  `market_policy_k_flips`, `market_round_one`).

## POLICY RECORD 2026-12-16: in `main` as `f6ee4ea` (boards d3cbb81b, 6880bcee)

From Ultron's 12-16 methods review of `choose_policy`/`top10_cost`: the pick (starter) is
probably right, but the rule isn't reusable as it stands. **The decision rule is
unchanged**; it waits on Jeff's calls from that review (board 4247bd79) and on board item
342594d4 (the k table above is its reporting half). 2c91eac2's terms were tested on 12-17
and failed ("LADDER AND ORDER TERMS" above). The
refit changed neither the curve nor the policy (same `a`, `b`, `policy: starter`, same
top-level diagnostics; only new fields).

- **`fit-market` now records both policies** in `market/2026.yaml`
  `diagnostics.policies` (n, mae, rmse, top10_mae, top10_bias, top10_cost) and
  `diagnostics.top10_cost_margin` (runner-up's cost minus the winner's). It prints them
  too. The facts block carries draftable and the margin.
- **Today's figures, 2026 prices, current curves** (first draftable measurement since
  08-30):

  | policy | mae | rmse | top10 mae | top10 bias | top10_cost |
  |---|---|---|---|---|---|
  | starter (chosen) | $4.42 | $7.12 | $9.16 | +$4.10 | 13.26 |
  | draftable | $3.99 | $5.95 | $9.26 | -$9.26 | 18.52 |

  Margin 5.26. Since the 08-30 curves, starter wins on top10_mae alone too, so it wins at
  every weight on |bias|. The 08-27 figures (starter $10.06 / +$5.10, draftable $9.08 /
  -$9.08, tie at a bias weight of 0.248) are history; `tests/test_fit.py` keeps them as a
  labelled fixed case (`AUG27_*`). Draftable has the lower overall mae and rmse.
- **The check by a pre-auction order** (`poc/policy_order_check.py`; reads the gitignored
  extracts, prints aggregates only). `score_fit` takes its top 10 by price paid. Nine of
  2026's ten were round-one slot bids, the highest of twelve sealed bids (winner's curse),
  and ranking by price also picks the players whose price overshot. Both make any board
  look low at the top. So the ten were also picked by two orders fixed before the auction
  and blind to the policy: the vendor's overall rank (all 156 priced units ranked) and the
  FantasyPros consensus rank (153 of 156; two cheap Team QB units and a $1 back unranked).

  | top 10 chosen by | starter mae / bias | draftable mae / bias (under) | cost starter v draftable |
  |---|---|---|---|
  | price paid (the rule) | $9.16 / +$4.10 | $9.26 / -$9.26 (10 of 10) | 13.26 v 18.52: starter |
  | vendor rank | $9.15 / +$5.39 | $7.94 / -$7.94 (10 of 10) | 14.54 v 15.87: starter |
  | consensus rank | $9.02 / +$6.87 | $7.66 / -$7.66 (10 of 10) | 15.88 v 15.32: draftable |

  **In plain terms:** draftable's -$9 is mostly real. Picked by an order that ignores price,
  it still under-prices all ten top players, by $7.7 to $7.9 each; ranking by price adds
  only $1.3 to $1.6. But the same ranking hid part of starter's over-pricing: by those
  orders starter is $5.4 to $6.9 too high at the top, and draftable has the lower top-10
  mae. With the current rule, starter still wins on the vendor's order (by 1.34) and
  loses to draftable on the consensus order (by 0.56). So **the pick is not settled by this
  check**; once the price ranking is taken out it is close to a tie, and it turns on how
  much one-way error should cost, which is Jeff's call. At k=16 and k=20 the vendor order
  keeps starter and the consensus order keeps draftable. Neither policy is calibrated at
  the top: one over-prices it, the other under-prices it.
- **Fixed (6880bcee):** `choose_policy` now leaves the pool valued under the winner (it
  used to leave the second policy's numbers; `fit-market` no longer re-runs the
  valuation itself, `value --policy fit` always did). The `(cost, mae)` tie-break is gone:
  float costs never tie on real prices, so it never fired; an exact tie now goes to the
  first of `POLICIES` (starter), and a test pins that. False claims fixed in
  `fit.top10_cost`'s docstring, `tests/test_fit.py` (the "reproduce market/2026.yaml's
  diagnostics exactly" comment and the unlabelled constants) and the 08-27 section below.
  The "noise averages out over thirteen roster spots" reasoning is replaced with the
  winner's-curse and price-ranking lean, and the point that neither direction of error
  averages out.
- **Rerun recipe** (from a tree with the extracts; the inputs are the artifact's
  `evidence`):

  ```bash
  PYTHONPATH=src ./.venv/bin/python -m sffl.cli fit-market \
    --source sources/draftsharks.yaml \
    --file "data/extracts/Draft Sharks/2026/rankings-2026-08-23.csv" --year 2026 \
    --prices data/league/auction-rosters-2026.csv \
    --tqb-starters identity/tqb-2026-starters.yaml \
    --curves calibration/2025.yaml --out market/2026.yaml --force
  PYTHONPATH=src ./.venv/bin/python poc/policy_order_check.py
  ```

## TEAM QB DOLLARS 2026-12-16: staged on `john/tqb-dollars-1216` (board 34d638b3)

Item 5 of the 12-15 off-season plan. Worktree `~/Projects/.worktrees/ff-tqb`, off
`0e4c2c8`. Both tests and what counts as a fix were written before either ran:
`docs/superpowers/specs/2026-12-16-tqb-dollars-test.md`. Per-unit tables are in John's
private notes (`~/.local/state/jarvis/reports/fantasy-tqb-2026-12-16.txt`); below is
aggregate only. **Result: no fix passed; the caveat stays, and now prints on the 2027
board too.**

- **Test A, the rushing-QB claim, on the 2026 game logs (weeks 1-14, 32 units, 13 games
  each; out of sample for `calibration/2025.yaml`):** the board's scoring
  (`score_season_calibrated`) does NOT under-score rushing units. The 8 units with the
  most rushing yards a game (21.5 to 43.2) miss their real engine points by -0.15 a game
  against -0.06 for the other 24 (diff -0.09, 3 of 8 above the rest's median): the claim
  fails. On the rushing part alone the diff is 0.00. It holds only for `score_season`
  (diff +0.65, 7 of 8), the no-curves path open question 4 was written about, which the
  board doesn't use. So rushing units sit at the $1 floor because their projected points
  are below replacement (240.9), not because of averaging. 2025's game logs hold only 4
  Team QB units, too few for the 8-unit groups, so 2025 was not run.
- **The anchor finding, related:** the warning flags 12 Team QB units (CIN and LAR past).
  11 were priced in 2026: MY$ was above the price on 9, below on 1, equal on 1 (a $1
  unit). They are the over-priced end of the spread, and the clamp holds them DOWN: on the
  game logs the 8 top passing units scored +0.28 points a game more than the board says
  against the rest (7 of 8; under the 0.5 threshold), about $3.6 a unit a season at the
  board's $0.7493 a point. So the clamp narrows the spread a little; it is not its cause,
  and new curves that reach further (runbook step 6) will widen Team QB MY$ unless
  something else changes. The runbook says so.
- **Test B, the spread, with two years of prices.** The room: 2025, 21 units, $173 in
  all, top $31, sd $10.46, 13 at $1-3; 2026, 21 units, $132, top $32, sd $7.47, 10 at $1-3.
  The ladder moved between years (2025 was top-heavier), which weakens any ladder test.
  On the 21 priced 2026 units (error = column minus paid):

  | column | mae | bias | rmse |
  |---|---|---|---|
  | MY$, production board | $7.79 | +$3.62 | $11.40 |
  | MY$, 08-27 holdout board | $7.55 | +$2.74 | $11.02 |
  | EST$, holdout (out of sample) | **$6.59** | +$3.25 | $8.78 |
  | EST$, `market/2026.yaml` (in-sample) | $7.01 | +$3.86 | $9.60 |
  | BID, holdout | $7.71 | +$3.52 | $11.11 |
  | L: 2025 ladder by board rank (out of sample) | $7.10 | +$1.95 | $9.96 |
  | 2026 ladder by board rank (in-sample) | $5.14 | $0.00 | $7.65 |

  **L fails the fix rule:** $0.69 under MY$ (needed $1.50), $0.51 over EST$, closer than
  MY$ on 7 of 21 (9 ties) and than EST$ on 10 of 21. Even the room's own 2026 ladder,
  in-sample, misses by $5.14, so most of the miss is ORDER: the room ranks Team QBs
  differently from the board, which no price-by-rank rule can fix. The spread is real and
  repeats on the current board (corr(MY$, MY$ - paid) 0.779; price on MY$ slope 0.27,
  in-sample; 0.41 on holdout EST$), and Team QB is over-priced as a pool (bias +$3.62 a
  unit). Of the 9 units at the MY$ floor, 5 went for more and 4 for exactly $1 (the 08-27
  "nine of nine" was on the pre-isotonic board).
- **The change: the caveat prints on the board that gets drafted from.** A `--market`
  board has no prices, so Key & Intel's `Team QB` item said only "not quoted", on exactly
  the 2027 board. `fit-market` now stores the caveat's figures in the model,
  `diagnostics.team_qb` (`sffl.render.intel.team_qb_record`: units, MY$ mae for Team QB
  and the skill pool, and the median split), and the page quotes that record, labelled
  "on the 2026 prices", when the run has no Team QB prices of its own. `market/2026.yaml`
  was refit with `fit-market --force` on the same evidence: curve, policy, mae and top-10
  numbers identical, `fitted_on` now 2026-12-16, plus the `team_qb` block (21 units, MY$
  mae $7.7886, skill pool $4.6169 on 109, split at $5.38: 6 of 10 below went for more, 8
  of 10 above for less). Key & Intel rows unchanged: 42 of 45 on a 2026 `--market`
  render, 44 of 45 on a `--year 2027` one (the same as `0e4c2c8`).
- **Not changed:** `choose_policy` and the policy rule (review 2d9fd9a5), the BID rule, any
  dollar on the board.
- **Tests:** 9 new: 7 in `tests/test_render_intel.py` (the record's arithmetic, none
  without a priced unit, no split under 4 units, the applied-model text, no record still
  says "not quoted", a run's own prices win, a record without a split degrades), 2 in
  `tests/test_cli_fit_market.py` (fit-market writes the record; none when no Team QB is
  priced); `test_docs_match_artifacts` checks the new `market_team_qb` line. Red check
  against `0e4c2c8`: 6 fail. Full suite 1462 passed.
- **Next:** August 2027, runbook step 12.3: rerun Test B with 2025 and 2026 as the ladder
  and the 2027 prices as the test. After any curves rebuild (step 6), compare the refit's
  `team_qb.tqb_mae` with $7.79.

## BID GUIDE 2026-12-16: in `main` as `0e4c2c8` (board 34d638b3)

Item 3 of the 12-15 off-season plan: the board says which dollar column to bid from.
Worktree `~/Projects/.worktrees/ff-bid-guide`, off `2fdb38d`. The rule and the ranges were
written before the 2026 board was measured:
`docs/superpowers/specs/2026-12-16-bid-guide.md`.

- **The rule** (`sffl.bidguide.bid`, on MY$ and EST$ as printed): MY$ when MY$ is $26 or
  more (round one); else EST$ when EST$ is $4 or more; else MY$, never under $1. This is
  the holdout result's "MY$ for round one, EST$ for $4-25, MY$ at $1-3", read off the
  board's own numbers, since the price paid isn't known at the table.
- **The ranges, widened early:** half-width by BID's band, each the 2026 miss of the column
  BID uses there, rounded up: $26+ +/-$10 (MY$ mae $9.78), $10-25 +/-$8 (the early-pick
  miss, EST$ $7.23 on picks 2-3, not the band's $5.50), $4-9 +/-$4, $1-3 +/-$2, never
  under $1. Baseline for comparison: +/-$4 on every row (overall EST$ miss $3.94).
- **The sheet:** a `BID` column after EST$ in all three column groups (nine columns a
  group). Paid for by Tier 3.8 -> 2.8 units (Rank's width) and BID at 2.6. Measured from
  scratch renders of the 2026 board with the module's pixel arithmetic: the board ends
  0.36in inside the paper's right edge, against 0.84in before; `render` now refuses any
  layout that ends within 0.25in (`_check_board_width`, `PRINTER_EDGE_IN`). Row geometry is
  unchanged (same 126 rows, same blocks). Key & Intel gets a 3-line `BID` item (heading now
  "THE DOLLAR COLUMNS"); `Gap` went to one line and `Floor` lost its last sentence to make
  room. On the 2026 board Key & Intel uses 42 of 45 rows; the fullest test case (prices
  with no season column) uses 45 of 45 (44 on `2fdb38d`).
- **Not on the iPad PDF**, whose rows have no free width. Not in `value --out`'s CSV.
- **`score-auction`** now prints a bid-guide block under the holdout tables: rows by rule,
  BID's mae/rmse/bias, and the share of prices inside BID's range and inside +/-$4, by
  price paid. The 2027 prices are BID's first out-of-sample test (runbook step 12.1).
- **On the 2026 holdout board (in-sample, aggregate):** `score-auction` with the 08-27 model
  on `fb387f6`'s curves reproduced the holdout tables to the cent, then: 15 priced rows
  take MY$ as round one, 55 EST$, 86 MY$ cheap. BID mae $4.26, rmse $6.78, bias +$0.40,
  **worse than EST$ alone ($3.94 / $5.65)**; the gain is at the top, where BID's bias on
  the 16 round-one prices is -$0.62 against EST$'s -$8.74. BID misses more than EST$ in
  $10-25 ($7.07 against $5.50) and $4-9 ($4.60 against $3.62), where reading the band
  off the board puts some rows in the wrong one. Prices inside the range: 67% widened
  against 65% at +/-$4 overall; $26+ 44% against 19%, $10-25 61% against 32%, $4-9 38%
  against 60%, $1-3 92% both.
- **Read it as:** BID's range, not BID as a point. Re-deciding the rule on these numbers
  would tune it in-sample; the 2027 prices decide.
- **Tests:** 23 new: `tests/test_bidguide.py` (18), three in `test_render_xlsx.py` (BID in
  every group, the width measured from the rendered file, a too-wide layout refused before
  writing), one in `test_render_intel.py`, one in `test_cli_score_auction.py`. Red check
  against `2fdb38d`: 8 fail plus the new module's 18. Full suite 1453 passed.

## GAME LOGS AND THE RB/FLEX TEST (2026-12-16): in `main` as `220b1e2` (board 34d638b3, part 1)

Built in `~/Projects/.worktrees/ff-gamelogs-1216`, off `d3a0e0d`. Provisional: run on
weeks 1 to 14. The players' names and points are CBS data and are not in this repo; the
full output is in John's private notes (`~/.local/state/jarvis/reports/
fantasy-rbflex-2026-12-16.txt`).

- **`sffl gamelogs`** (`src/sffl/gamelogs.py`, `sources/cbs-results.yaml`): the collected
  results pages to the `data/weekly/2025/` CSV format, one file per position, plus
  `byes.csv` and `weeks.csv`. The latest complete results unit of a week wins. FPTS AVG
  `-` means he did not play (left out, as 2025 did); `0.00` is a played zero (kept). Each
  page's header is checked against the profile before a row is read. The output folder
  must be under `data/weekly/` or outside the repo. Runbook, "Collect and archive".
- **On 2026 weeks 1 to 14** (week 1 to 5 from the 10-19 backfill, 8 and 14 from one
  Tuesday copy, the rest from Friday's corrected copy): every page passed the header,
  column-count and row guards. Score check against CBS's own FPTS: no RB, WR, TE, TQB or
  DST row scores over CBS (the unders are TD-length bonuses and 2-point tries the pages
  don't carry). No kicker row does either since 2026-12-22: the 3 of 422 that scored 1
  point over were the season's three made field goals under 20 yards (next section). The 5
  kicker rows under CBS are 60+ yard makes, which the pages print as 50+.
- **`sffl rb-flex-test`** (`src/sffl/rbflex.py`): the 08-28 test, with every open word's
  readings written down before the first run in
  `docs/superpowers/specs/2026-12-16-rb-flex-replacement-test.md` (EST$ or MY$; with or
  without round one; per available week or per game; realized or model replacement;
  FAIL, CLEAR or MIXED).
- **Provisional result, weeks 1 to 14: CLEAR in 11 of 12 readings, MIXED in one.** Nine
  RBs went for $10 or more over EST$ (seven over MY$; three of them below round-one
  prices). Against the realized replacement (the league's own starter rule on 2026's CBS
  points) every reading is CLEAR. The one MIXED is MY$, all seven, against the model's
  projected replacement: the mean is above, but only three of seven are. The realized
  flex starters were RB 25 / WR 29 / TE 6, against the 08-27 board's top 60 of 19 / 35 /
  6. Read
  literally, the 08-28 sentence says the shared replacement (or the calibration)
  understates RBs and the split ships for 2027; whether the margins are "comfortable"
  was never defined, so that call is Jeff's.
- **The board it was scored against** is the 08-27 holdout model (`a =
  2.2734002660002504`, `b = 0.5555893993003777`, starter, saved as a scratch season-2025
  model, never in `market/`) on `git show fb387f6:calibration/2025.yaml` and the 08-23
  extract, written by `value --market <scratch model> --curves <those curves> --out
  <scratch>/board.csv`. `score-auction` with the same inputs reproduced the 2026 holdout
  table to the cent on 12-16, so this is the board the room was measured against.
- **Tests:** 25 new, on constructed pages and invented players (`tests/test_gamelogs.py`,
  `tests/test_rbflex.py`). Full suite 1418 passed.

**Next, in January (after sweep 2, Wednesday 2027-01-20, or the Friday 2027-01-15 run):**
rerun `gamelogs` (expect weeks 1 to 18; a missing week exits 1), rebuild the scratch
board, rerun `rb-flex-test`, and replace the provisional result above. STRIPES's season
is weeks 1 to 17, so also run it on `--weeks 1-17` into a second folder and report both.
**Before CBS rolls over:** the cross-check against CBS's per-player game logs, which needs
a live CBS session (Jeff's OK for the browser): for a sample of players (the nine test RBs,
and some of each position, the 3 short-field-goal kicker rows among them), compare each
week's played-or-not, stats and FPTS with `/players/playerpage/gamelog/<id>/` (the design
spec's "Method, proven" fetch).

## SHORT FIELD GOALS AND FALSE DUPLICATES 2026-12-22: on `john/kicker-short-fg-1222` (board b2b5d508)

Worktree `~/Projects/.worktrees/ff-kicker-short`, off `ed37be1`. Two scoring-data bugs the
2026 game logs exposed, fixed before any 2027 number is built on them.

- **A made field goal of 1 to 19 yards scores 1, not 2.** The league text (design spec,
  "Kicking") is 1 per field goal plus a distance bonus that starts at 20 yards, and CBS
  paid 1 on all three made in weeks 1 to 14, so the two agree. Our league file had no such
  band and both CBS maps summed the 1-19 and 20-29 columns. New stat key `fg_u20`, league
  point `fg_under_20: 1`; `fg_u30` is now 20-29 only. The derived `fg_missed` counts the
  short makes too, or each would have become a miss. Draft Sharks has one under-30 column,
  so its kickers stay on `fg_u30`.
- **`load_weekly` tells duplicates from different players by name and position as well as
  history.** The history alone dropped 7 ids (9 rows, 6 WR and 1 TE) from the 2026 logs:
  different players with the same all-zero line. An all-zero history needs the same team
  too. All five real 2025 duplicates match on name, team and position and still collapse.
  Different names on one non-zero history are kept and reported (none in either season).
- **Nothing fitted or published moved.** Same before and after, byte for byte:
  `calibration/2025.yaml` and its provenance (127/2,339 and 46/777), the rows loaded from
  all nine 2025 files, the `market/2026.yaml` refit (except its date), the 10-19 board
  (`676a25ba…`), and the RB/FLEX test's whole output, replacement levels included. Curves
  built from the 2026 logs also match; only their WR and TE counts grew.
- **What did move:** the 2026 score check (kickers 414 exact, 5 under, 3 over, now 417, 5,
  0; WR rows 2,105 to 2,112, TE 1,470 to 1,472) and rest-of-season kicker projections in
  `sffl trade` and the Tuesday digest, down 0.07 points on average and 0.13 at most on the
  12-15 pages. A replay of `trade` on those pages changed one line: the starting lineup's
  rest-of-season total, by 0.1. Weekly kicker projections did not move: CBS has not
  projected a 1-19 make on any weekly page collected.
- **The -1 for a miss under 50 yards is now proven too:** 61 kicker rows have one, and
  every kicker row outside the five 60+ yard ones matches CBS exactly. (The design spec and
  `poc/validate_k_weekly.py` call it unproven; they saw one kicker's season.)
- **Next:** game logs built before this change have the short makes summed into `fg_u30`
  and no `fg_u20` column. That includes the private data repo's 2026 copy (`edab749`):
  rebuild it with `sffl gamelogs` once this is in main. January's run does it anyway.
- **Tests:** 9 new cases (they replace one) and one changed. Eight of the ten fail on the
  old code; the other two guard that real duplicates still collapse. Full suite 1535
  passed.

## ANCHOR ROWS ON KEY & INTEL 2026-12-16: staged on `john/anchor-sheet-1216` (board 8c29282d)

Worktree `~/Projects/.worktrees/ff-anchor-sheet`, off `f6ee4ea`. The top-anchor `PAST`
rows (below) printed only in the terminal; the sheet that goes to the draft table now
says them too.

- **The item:** `Capped`, in the right-hand column's "WHERE THE MODEL IS WEAK", after
  `Curves` (`sffl.render.intel._anchor_text`). With `PAST` rows it names the two furthest
  past (`ANCHOR_NAMED`), as `name stat mean/gm (top anchor)`, and counts the rest; NEAR
  rows are not named (not understated yet). A check that found nothing past says so, with
  the count of NEAR players. No `--curves`, no item (no clamp to check). `cmd_render`
  recomputes `top_anchor_flags` on the same pool and curves `_value_pool` scored, so the
  sheet names what the terminal printed. On the 2026 board: LAR pass yds 104%, CIN
  completions 101%.
- **Paid for, not squeezed:** `Curves` (5 lines to 3) and `DST sacks` (3 to 2) say the
  same facts in fewer words. `Capped` is 2 lines on 2026 and at most 3 in its worst case
  (two 24-character names, widest labels, a "more" count; tested), so the three together
  never take more than the 8 lines `Curves` and `DST sacks` took before.
- **Measured** by rendering the real 2026 extract on the base and on the branch into a
  scratch folder and reading each column's last row out of the workbook (merged ranges
  included): right column 44 to 43 on the 2026 `--prices` board, 42 to 41 on the 2026
  `--market` board, 43 to 42 on the `--year 2027` rehearsal. The page (the taller column)
  is 43, 42 and 44 of 45, against 44, 42 and 44 before; the left column is untouched. The
  Board sheet's XML is byte-identical in all three.
- **Tests:** 10 new: 7 in `tests/test_render_intel.py` (no curves no item, PAST named in
  share order with NEAR left out, a descending stat, every checked stat labelled, the
  count past two, the clean check, the worst-case line budget), 3 in
  `tests/test_anchor_warning.py` (`render` puts the terminal's PAST row on the sheet, a
  clean check, no curves). Red check against `f6ee4ea`: 9 fail (the no-curves guard
  passes there by design). Full suite 1479 passed.
- **Not changed:** the rule, the terminal warning, any dollar, the PDF board.

## SILENT-WRONG-BOARD HOLES 2026-12-16: in `main` as `2fdb38d` (board 34d638b3)

Item 4 of the 12-15 off-season plan. Built in `~/Projects/.worktrees/ff-anchor-warn`, off
`d3a0e0d`. Closes two of the three holes in "AUCTION-PATH AUDIT (2026-08-28)" below.

- **Top-anchor warning.** `sffl.pool.top_anchor_flags` (the rule is in its docstring,
  written before any 2026 player was checked) and `cli._warn_top_anchors`, called wherever
  the auction path scores through `--curves`: `_value_pool` (so `value`, `render`, `plan`,
  `score-auction`) and `fit-market`. A (player, stat) is flagged when the stat is one
  `score_season_calibrated` reads off a curve (same gate), and its per-game mean is within
  10% of the curve's TOP anchor (`ANCHOR_NEAR_FRACTION`), or past it. The top anchor is the
  best-production end, taken from the band table's direction: the last anchor for the five
  ascending stats, the first for def_pa/def_ya. `PAST` is the clamp in force. A clean run
  prints one line saying it checked. The bottom anchor is out of scope (its clamp overpays
  weak players only).
- **2026 board, aggregate:** 15 of 543 pool rows flagged (22 player-stat lines): 12 Team QB
  units (pass_yds and pass_cmp; 2 of them past the anchor on one stat each), 1 RB (rush_yds), 2 WRs (rec_ct,
  rec_yds). No FLEX player is past. Same picture as the audit (TQB on the anchor, top FLEX
  ~10% short).
- **The MY$-band table, relabelled, not dropped or re-keyed.** Now headed "model minus
  price paid, grouped by the model's own MY$ - NOT a bias to correct", columns `MY$-paid`
  and `EST$-paid`, plus a `top10 paid` row (the fit's own measure, equal to the fit
  report's `top10_bias`, which the policy lines now print too) and a printed caveat. On
  2026: $30+ MY$-paid +12.1 beside top10-paid +4.1. Why not drop it: EST$-paid by band is
  the price curve's calibration check (EST$ is a function of MY$, so this groups by the
  forecast). Why not group by price paid instead: that leans the other way by the same
  selection, so it would swap one misreadable number for another.
- **Tests:** `tests/test_anchor_warning.py` (12): rule boundaries both directions, the
  audit's 100-yd example (flagged, and `expected_points` really pays the anchor), the gate,
  the CLI warning on `value` and `fit-market`, the clean-run line, the relabelled table,
  and the top10-paid row matching `top10_bias`. `test_cli_value`'s table assertion follows
  the new heading. Red check: against `d3a0e0d` (stubbed names), 9 fail. Full suite 1405
  passed.
- **Still open: the independent review** of the `choose_policy`/`top10_cost` change (Ultron
  or Jeff, not code). What it needs to look at is listed under "REFIT ON THE 2026 PRICES"
  below (the "has NOT had an independent review" bullet).

## SANDBOX TEMP 2026-12-06: staged on `john/sandbox-tmp` (board 6fe55c9e)

Worktree `~/Projects/.worktrees/ff-sandbox-tmp`, off `0d23a3f`.

- **The break:** Jarvis's 12-06 sandbox trial: 4 `test_fetch_injuries` tests fail
  inside the macOS sandbox. On macOS 27, `mktemp -t X` (and `mktemp -d` with no
  template) ignore `$TMPDIR` and use the per-user temp folder, which the sandbox refuses.
  Confirmed outside the sandbox too: with the old script, nothing appears in `$TMPDIR`.
- **The fix:** every `ops/*.sh` mktemp takes a full template,
  `TMP_ROOT="${TMPDIR:-/tmp}"` then `mktemp "${TMP_ROOT%/}/name.XXXXXX"` (the `%/` copes
  with macOS's trailing slash). `fetch_injuries.sh`'s stream file and
  `lint_run_alert.sh`'s hits file (was a fixed `/tmp/lint_run_alert.hits`, now removed
  by an EXIT trap). Behaviour otherwise unchanged.
- **Swept, nothing else to fix:** Python uses `tempfile`/`tmp_path` (both honour
  `$TMPDIR`); no `ps`/`pgrep`/`lsof`; no Unix sockets (`tests/conftest.py` only blocks
  AF_INET/AF_INET6). The `/private/tmp/...` paths in `poc/` are old scratchpad
  constants in one-off scripts no test runs.
- **Tests:** `tests/test_sandbox_temp.py` (4): static, every ops mktemp has the template
  and no ops script names a fixed `/tmp` path; live, `fetch_injuries.sh` puts its one
  stream file in `$TMPDIR` and removes it, and `lint_run_alert.sh` passes and leaves
  `$TMPDIR` empty. Red check: 3 of 4 fail with `ops` stashed. Full suite 1379 passed.
  Not run inside the sandbox itself (Jarvis's trial is the check).

## XCRUN NOCACHE 2026-12-03: staged on `john/xcrun-nocache` (board 434c0ddd)

Worktree `~/Projects/.worktrees/ff-xcrun-nocache`, off `8cf40f1`. Ultron's H2.

- **The hole:** `/usr/bin/git` and `/usr/bin/python3` are xcrun shims that pick their
  binary from a per-user lookup cache any process running as Jeff can write. The jobs
  reach them through `sffl collect` (`git` from PATH, the data repo's commit and push
  included) and `send_discord` (the release `discord-post` is `#!/usr/bin/python3 -I`).
  The venv's python is not one: `.venv/bin/python3` links straight to
  `/Library/Developer/CommandLineTools/usr/bin/python3`.
- **The fix, three layers:** `EnvironmentVariables` `xcrun_nocache=1` in the three repo
  plists; `export xcrun_nocache=1` at the top of `ops/run_alert.sh` (before any command);
  and `sffl.shims.child_env()` on every `collect._git` call and the `send_discord` runner
  call, so it holds under a plist that was never reinstalled. ssh/scp/security are real
  binaries, not shims, and are left alone.
- **Tests:** `tests/test_xcrun_nocache.py` (8): plist parse per kind, `child_env` copies
  without mutating, every git call of a commit-and-push carries it (push keeps
  `GIT_SSH_COMMAND`), the poster gets it live and dry run, and `run_alert.sh` run for real
  with a stub python shows the flag on the week calc, fetch, alert and collect. Red check:
  7 of 8 fail with `src`/`ops` stashed. Full suite 1375 passed in the worktree.
- **Next (Jeff, after merge):** the live jobs run the repo's `run_alert.sh`, so the export
  is in force at the next fire with no reinstall; the plist layer needs the three plists
  reinstalled (launchd is Vision's scope; the exact line is in the 12-03 report).

## BARE REPO 2026-12-03: staged on `john/bare-repo-explicit` (board 669e2ff8)

Worktree `~/Projects/.worktrees/ff-bare-repo`, off `a4fff23`.

- **The break:** Jeff's `~/.gitconfig` sets `safe.bareRepository = explicit` (seen
  12-02), so git refuses a bare repo it finds from the cwd. Five asserts in
  `tests/test_collect.py` ran `git rev-parse main` with cwd = the scratch bare remote:
  9 tests failed (exit 128) on main.
- **The fix (tests only):** `_remote_main(bare)` names the bare remote with `--git-dir`.
  The `data_repo` fixture now pins `safe.bareRepository = explicit` through
  `GIT_CONFIG_COUNT`/`KEY_0`/`VALUE_0`, so every git call in those tests, `sffl.collect`'s
  own (commit and push into the bare remote) included, runs under the setting on any
  machine. Red check: one call put back to cwd=bare fails with `GIT_CONFIG_GLOBAL=/dev/null`.
- **Live path: no change needed.** `sffl.collect` runs every git call as `git -C <data
  repo>`, a normal clone (`~/Projects/fantasy-football-data`, `--is-bare-repository`
  false), pushing to GitHub over ssh; nothing in `src/` or `ops/` finds a bare repo
  implicitly. The pinned fixture covers the local push into a bare remote as well.
- **Verified:** full suite in the worktree 1367 passed (`pytest -q`, with a stdlib-only
  `.venv` made by `/usr/bin/python3 -m venv .venv` for the 4 `test_fetch_injuries` tests,
  and `data/weekly/2025` linked for the 3 game-log tests).

## DISCORD POSTER 2026-12-02: staged on `john/discord-post-release`

Worktree `~/Projects/.worktrees/ff-discord-post-release`, off `65a59dc`. Jeff approved
2026-12-02 (Ultron's H2 on the launchd guard).

- **The fix:** `sffl.notify.DISCORD_POSTER` is now
  `~/Projects/.worktrees/jarvis-release/bin/discord-post`, the pinned Jarvis release copy,
  not `~/Projects/jarvis/bin/discord-post` (a dev checkout whose uncommitted edits would
  run inside the launchd alert jobs). The per-call `poster=` override is unchanged; there
  was never an environment-variable override.
- **Test:** `test_discord_poster_is_the_pinned_release_copy` pins the default and proves
  `send_discord` uses it when no `poster=` is passed.
- **Verified:** `tests/test_notify.py` 25 passed; the release poster's own `--dry-run
  --agent john-madden` exits 0 ("dry run: 1 message(s)"). Full suite in the worktree: 1350
  passed, 3 skipped, 14 failed, all environmental: 4 `test_fetch_injuries` (no `.venv`
  link in the worktree; the agent fence refuses that `ln`), 9 `test_collect` (Jeff's
  `~/.gitconfig` now sets `safe.bareRepository = explicit`, so `git rev-parse` in the
  tests' scratch bare repo fails; the same 9 fail on main's code), and the full-suite count
  check, which fails whenever anything does. 1367 collected.
- **Next:** after merge, the next alert run (Fri 12-04 16:45 if merged by then) is the
  first live post through the release copy; check its log for the poster's line and no
  `[DISCORD DELIVERY FAILED]`. The 9 `test_collect` failures are fixed on
  `john/bare-repo-explicit` (BARE REPO above).

## WR FLOOR 2026-11-26: staged on `john/wr-floor` (board 11a2bd50)

Worktree `~/Projects/.worktrees/ff-wr-floor`, off `9a95e52`. For the 2027 auction cheatsheet.

- **The fix:** the auction path floored "1 WR or TE" per team; CBS requires 1 WR (its
  `is_roster_legal`: WR 1 to 4, TE 0 to 4, quoted in SLOT COUNT below). New
  `sffl.value.flex_floors(lg)` reads the floors from the league YAML's `lineup`: every
  flex-eligible slot narrower than RB/WR/TE is a floor, the same rule `sffl.lineup` uses, so
  the auction and weekly paths read one fact. For 2026 that is 1 RB and 1 WR per team.
  `_select_flex_starters` reserves the top `teams` of each floor, then fills by points. It
  refuses a profile with no `lineup` and floors that share a position (greedy reservation is
  exact only for disjoint floors). Error text now names "WR", not "WR/TE".
- **Docs corrected:** the 08-01 design spec's "Confirmed: a lineup of 1 RB + 1 TE + 3 RB is
  legal" was wrong and is rewritten; the 08-27 in-season spec's WR/TE slot is marked
  corrected.
- **No current-season number moves.** The production `value` command and the `--policy fit
  --prices auction-rosters-2026.csv` path both give board.csv md5
  `676a25ba1ce71591a3cb8bbbcaac9893` on main and on the branch (the 10-19 board). The real
  board's natural top 60 flex is 19 RB / 34 WR / 7 TE, and the draftable top 98 is 32 / 51 /
  15, against floors of 12 and 12: neither binds. It binds only on a board with fewer than 12
  WR in the top 60.
- **Verified:** suite 1366 passed (was 1360). New tests: a TE can't clear the WR floor (152,
  not the old 115, hand-verified), TEs don't count toward the WR count, the floors are the
  YAML's narrow slots, the pre-11-24 WR/TE slot reproduces the old 115, overlapping floors and
  a missing lineup refuse; the WR/TE floor tests became WR ones. Against main's `src`, 7 fail.

## SLOT COUNT 2026-11-24: staged on `john/slot-count` (board da76847f)

Worktree `~/Projects/.worktrees/ff-slot-count`, off `cc352e8`. For Friday 11-27 16:45:
until it merges, main's digest says `!! EMPTY TE SLOT ON CBS ... Fill it.` beside any full
lineup that starts no TE, which is a false alarm.

**The answer: CBS shows the row; the lineup was full; and the yaml's floor slot was wrong.**
- **CBS counts positions, not slots.** The team page's own legality script
  (`is_roster_legal`, in `.superpowers/sdd/2026-10-20-replace-statsdeck/cbs-probe-2026-10-20/roster.html`,
  gitignored) says: 5 to 8 active, TQB exactly 1, RB 1 to 4, WR 1 to 4, TE at most 4 (no
  minimum), K 1, DST 1, reserves at most 5, 13 in all. Its `lineupBuilder.rosterMap` holds a
  hidden (`display:none`) EMPTY row for every unused place up to each maximum: on 10-20
  (2 RB, 2 WR, 1 TE active) 2 RB, 2 WR and 3 TE placeholders, none visible, so the text
  capture had no EMPTY line. On 11-24 (1 RB, 4 WR, 0 TE, `ACTIVE: 8`, Brock Bowers on the
  bench) one TE placeholder showed. Inferred from those two pages: a placeholder shows when
  its position has nobody active. Either way 8 is CBS's maximum, so the 11-24 lineup was full
  and legal, and the c44b2d8b warning was wrong.
- **The yaml was wrong in a different place.** Its third slot was `WR/TE` (WR or TE), so the
  optimizer could clear the floor with a TE and start no WR, which CBS refuses (WR minimum 1).
  It is now `{slot: "WR", eligible: ["WR"]}`. Under CBS's counts a full eight is exactly TQB,
  RB, WR, FLEX x3, K, DST: RB max 4 and WR max 4 match, TE max 4 can't bind with both floors
  in five places. Replay: the old and new yaml give the same optimal lineup and total on all
  16 archived units (wk06 10-19 to wk12 11-24), so no past recommendation was affected.
- **The digest now counts starters** instead of reporting EMPTY rows. `cbs_roster.parse_empty_slots`
  is gone (an EMPTY row is read as nobody, never refused, never reported); `_cmd_alert` passes
  `compose(..., starters_set=(len(starter_rows), lg.starters))`, which heads the digest with
  `!! 1 STARTING SLOT OPEN ON CBS: only 7 of 8 starters are set, and an open slot scores 0.
  Fill it.` only when the count is short. Runbook: "The digest says N STARTING SLOT(S) OPEN ON
  CBS". Roster replay: 35 files (17 pages) identical across all five parsers old vs new, every
  one 8 starters, so no warning; main's code flagged the 3 copies of 11-24.
- **`sffl lineup` dry run on the saved 11-24 page** (scratch harness: `open_edit_mode` reads the
  saved page, `sync_playwright` and `apply_swaps` stubbed to raise, no browser, no network):
  CURRENT 49ers, Skattebo, Allen, Chase, Sutton, Williams, Santos, Chargers; OPTIMAL 50.90:
  bench Allen start McConkey, bench Sutton start Bowers; "DRY RUN - nothing was changed",
  exit 0. The EMPTY row has no playerpage link, so it never enters the plan. On a synthetic
  7-starter copy it refuses ("target lineup has 8 starters but the page shows 7"), exit 1.
  **Unverified:** whether CBS offers a TE on the bench as a `moveTarget` for a WR starter
  (step 2 above). `_swap` cancels and raises, sending nothing, if it doesn't; settling it
  needs a live edit-mode session (board follow-up).
- **Auction floor:** `value.py` floored "1 WR/TE" per team here; fixed 11-26 (WR FLOOR, above).
- **Verified:** suite 1360 passed (was 1359). New or rewritten tests: the WR floor, a TE can't
  clear it, four WRs and no TE fill every slot, 500 random rosters all pass CBS's own check
  (`_cbs_allows`), the yaml slot list, open-slot compose cases, the 11-24 shape end to end (no
  warning) and a 7-starter page end to end (warning). Against main's `src` and yaml, 14 of them
  fail. Three older tests changed expectations (a TE now enters at FLEX1, the optimal five
  include the WR, the `--curves` test names Sam LaPorta's +PTS instead of FLEX3).

## EMPTY SLOT FLAG + FULL ELIGIBILITY 2026-11-24: in `main` as `cc352e8` (boards c44b2d8b, ef69a845)

Worktree `~/Projects/.worktrees/ff-empty-multipos`, off `6a680f4`.
- **EMPTY starting slot (c44b2d8b). Superseded by SLOT COUNT above:** the row is a position
  placeholder, not an open slot. What was built: the 11-24 page had `\tTE\tEMPTY\t...` above
  RESERVES: 8 players plus that row, footer `ACTIVE: 8` (every earlier page: 8 rows, no
  EMPTY). It was read as nobody and never mentioned. New `cbs_roster.parse_empty_slots`
  returns the slot code of every EMPTY row above RESERVES (`_scan` collects them in the
  same pass every parser uses, so it refuses an unreadable page the same way). `_cmd_alert`
  passes them to `compose(..., empty_slots=[...])`, which puts `!! EMPTY TE SLOT ON CBS:
  nobody is starting there, so it scores 0. Fill it.` right under the roster-age line, ahead
  of the lineup, and also on the all-projections-failed message (the roster was read). The
  exit code doesn't change.
- **Full eligibility (ef69a845).** `PlayerProjection.positions` and `Candidate.positions`
  (both default `()`, meaning just `pos`) carry every listed code, primary first;
  `cbs_weekly` now captures the whole cell (`_POS_GROUP`'s `pos` is the list) and `parse`
  splits it, setting `positions` only for a multi-code cell. `pos` stays the primary code,
  so identity, scoring, the roster join and the start/sit diff are unchanged. In
  `sffl.lineup`, a pool with no multi-position player takes the original subset search
  untouched; one with any takes `_best_lineup_exact` (slots grouped by eligibility,
  narrowest first, each group but the last enumerated as combinations of its top 8 eligible,
  the last filled greedily). The subset argument breaks for a dual player, who satisfies both
  floors while filling one slot. Every `Candidate` built from a projection in `cli.py`
  passes `positions` (week, alert lineup, waivers, bye survivors, trade) except
  `_cmd_lineup`'s, which uses CBS's edit-mode position (a CBS write path; follow-up).
- **Cost:** with a dual player rostered every waiver `delta` takes the exact path: 1,700
  deltas 2.45 s, 50 `best_add_drop` 0.37 s (synthetic 13-man roster).
- **Verified:** 22 new test cases (brute force over 300 random dual pools, the exact path
  equal to the subset search on 300 single-position pools, the WR/TE fill, the lone dual
  player, delta, ties; weekly `positions` on tab and space rows; 5 `parse_empty_slots`
  cases; 5 compose cases; 2 alert end-to-end). With main's `src` (plus shims for the new
  names) 19 fail. Suite 1359 passed. Replay, main's parsers by path against the new ones:
  35 roster files (17 unique pages, 10-19 to 11-24, data repo + archive + live capture)
  identical across all five parsers, 0 refused, 455 rows; `parse_empty_slots` gives
  `["TE"]` on the three copies of the 11-24 page and `[]` on every other. 109 projection
  pages identical on (name, pos, team, id, stats); 2 records carry `positions` (the 11-24
  `RB,WR` row, weekly and ROS). `sffl week --waivers --start-sit` on the 11-24 pages gives
  byte-identical output old vs new (the dual player isn't a top target).
- **Go-live:** on merge; the working tree runs it, so Friday 11-27 16:45 uses it.

## ROSTER F4 2026-11-24: in `main` as `6a680f4` (board c30a4d89)

**The gap.** `cbs_roster` skipped any line `_ROW` couldn't read, so a rostered player could
leave the roster, the lineup and the injury check with no warning (the 11-24 multi-position
row did, until `2b11dbd`). `cbs_weekly` has refused such a page since 08-28 (F4).
- **The fix** (worktree `~/Projects/.worktrees/ff-roster-f4`, off `2b11dbd`): every roster
  parser reads through the new `cbs_roster._read_rows`, which raises `RosterUnreadable` (a
  ValueError) for (1) a line that starts like a row or carries a row's bullet but doesn't
  match, (2) a name that swallowed a position code or a text status tag (`Pat Example RB WR`
  would have read as a WR named "Pat Example RB"; it reuses `cbs_weekly`'s
  `_NAME_SWALLOWED_POSITION`), and (3) a row count the page's `ACTIVE: n RESERVE: m` footer
  disagrees with, section by section (the backstop for a shape neither line test sees). All
  problems are collected into one message. An `EMPTY` starting slot (`\tTE\tEMPTY\t...`,
  on the 11-24 page) is read as nobody, and the footer doesn't count it.
- **Names may now hold any letter** (`[^\W_]`): ASCII-only was harmless only while a bad row
  vanished; under F4 a "José" would have refused the whole page, and `cbs_weekly` already
  reads him.
- **The digest:** `_cmd_alert` keeps the same suppression (exit 1, no lineup), but
  `compose(..., roster_unreadable=True)` heads it `!! ROSTER PAGE UNREADABLE`, says the page
  couldn't be read reliably, to check the lineup on CBS, and that it isn't a login problem
  (a failed capture still says `CAPTURE FAILED` and `cbs_login.py`).
- **Verified:** 26 test cases (23 new, 3 rewritten); with main's `src` (plus a `RosterUnreadable =
  ValueError` shim so the file imports) 22 fail. Three id-boundary tests built on an
  unreadable row now assert the refusal and check the id threading through `_iter_lines`.
  Old-vs-new replay (main's parser by path) over every archived roster page (35 files, 17
  unique, 10-19 to 11-24, data repo + archive + live `data/captures`): 17 identical across
  all five parsers, 0 refused, 221 rows, all with an id; every page's footer agrees.
  Suite 1337 passed.
- **Not done, on purpose:** the slot column and the name cell's first code are not compared
  (equal on every saved page, but what CBS shows in the slot column for a dual-eligible
  player is unseen, and a false refusal costs the whole digest). The empty starting slot
  is flagged since `john/empty-multipos` (section above).
- **Go-live:** on merge; the working tree runs it, so the next job uses it.

## MULTI-POSITION ROWS 2026-11-24: in `main` as `2b11dbd`

**The failure.** Tuesday 11-24 (`com.sffl.alert.tuesday`, exit 1 at 16:46): CBS listed one
waiver-wire player as `Name RB,WR • PIT`. The position group in `cbs_weekly` took one code,
so that row matched neither row shape and F4 refused the whole RB-WR-TE page, weekly and
rest-of-season. Every RB, WR and TE showed "not scored", the lineup had 5 slots UNFILLED,
and both target blocks were unavailable. The digest still posted (3 Discord messages) and
the collect pushed (`2c95656` in the data repo). It is the first multi-position row in all
109 archived projection pages (wk01 to wk12); the wk11 results page has it too (archived
only, nothing parses it).
- **The fix** (worktree `~/Projects/.worktrees/ff-multipos`, off `5178e7d`): `_POS_GROUP`
  reads a bare comma-joined list of known codes (`RB,WR`) on both row paths; `cbs_roster`
  reads the same list in the slot column and the name cell (before, such a row silently
  fell out of the roster). **The player counts under the FIRST listed code** (CBS's
  primary): scoring can't change with it (`score_game` gates only DST,
  `calibrate.STAT_POSITIONS` treats RB, WR and TE alike), every lineup built from it is
  legal, and roster and projections read it the same way, so the composite fallback key
  still joins. The cost: the optimizer won't put an RB,WR player in the WR/TE slot, which
  could understate him but never placed him where CBS would refuse. Full eligibility
  landed on `john/empty-multipos` (section above).
- **Strictness kept, and tightened:** any other spelling (`RB,XX`, `RB,`, `,RB`, `RB/WR`)
  is still refused, and `_NAME_SWALLOWED_POSITION` now refuses a name ending in a position
  code or a comma. Before, `Name RB, WR • PIT` or `Name RB WR • PIT` parsed silently as a WR
  named "Name RB," / "Name RB". The guard refuses nothing real: old-vs-new replay over every
  archived page (main's parser loaded by path) gave 107 projection pages identical row for
  row, the 2 from 11-24 now read (1714 rows each, none refused), and all 16 roster pages
  identical.
- **The `KeyError: 'RB-WR-TE'` was a knock-on, not a second fault:** the waiver block looks
  up `written_paths["RB-WR-TE"]` to build its availability classifier, and a refused page
  never gets a path. It now says "the RB-WR-TE projections page failed this run (see
  PROJECTIONS DEGRADED)". It doesn't rank claims without that page, since every add would
  be measured against a lineup with its flex slots empty.
- **Verified:** 14 new test cases; the 9 that need the fix failed on main's code (8 parser cases, and the waiver test
  reproduced the KeyError); suite 1314 passed. A read-only dry run of the new parser
  against today's live `data/captures/` (no capture, nothing sent) read all four weekly
  pages and the RB-WR-TE ROS page, scored all 13 rostered players, and filled all 8 slots
  (55.70 pts; TQB, K and DST match the digest's 14.31, 7.90 and 6.25).
- **Go-live:** on merge; the working tree runs it, so Friday 11-27 16:45 uses it.

## ALERT IMPORT PATH 2026-11-21: in `main` as `5178e7d` (board 1d0ce259)

Ultron's 11-11 low: `run_alert.sh` cds to the repo root and ran `-m sffl.cli` / `-c`,
which put the root first on `sys.path`, ahead of `src` and the standard library, so a
stray `json.py`, `datetime.py`, `runpy.py` or `sffl.py` there would have been imported by
the scheduled job (checked on the venv's 3.9.6: a planted `json.py` is imported by both).
Worktree `~/Projects/.worktrees/ff-import-path`, off `af7900b`.
- **The fix:** every Python call in `run_alert.sh` and `fetch_injuries.sh` runs with `-I`,
  and sffl modules start through the new `ops/run_module.py` (`python -I ops/run_module.py
  sffl.cli alert ...`): it inserts the absolute `src/` beside its own `ops/`, then calls
  `runpy.run_module(..., run_name="__main__", alter_sys=True)`, which is what `-m` does, so
  argv[0], `__main__` and the exit code are unchanged. It runs only `sffl.*` modules.
  `PYTHONPATH=src` is gone from both scripts (`-I` ignores it).
- **Ultron's GO, 4 lows folded in (11-21):** (1) `src` goes AFTER the stdlib, just before
  the first site-packages entry (not first), and the launcher refuses to run, naming the
  entry, when `src/` holds anything at its top level but `sffl` (dotfiles and `__pycache__`
  ignored: the live tree's `src/` has a `.DS_Store`), since a `src/yaml.py` would still
  shadow the installed yaml; (2) the `-I` check runs first with only `sys` imported, since
  without `-I` ops/ is on the path and `import runpy` could load `ops/runpy.py`; (3) the
  static test now fails on ANY python mention in the two scripts that isn't one of the
  approved forms (`PY=`, `"$PY" -I -c`, `-I ops/run_module.py sffl.*`), with nine bad
  lines as negatives; (4) the runbook's by-hand commands use the launcher form.
- **Why this way:** `-P` / `PYTHONSAFEPATH` are 3.11+. `-I` (3.4+) drops both the cwd and
  the script's folder from `sys.path`, and implies `-E` and `-s`; the venv's site-packages
  still load (checked: playwright, yaml). The cwd has to stay the repo root (sffl's default
  paths are repo-relative), so "cd somewhere safe" was out, and a pip install of sffl into
  the venv would be an install (Ultron first). No `PYTHON*` variable was set by launchd,
  so `-E` changes nothing live.
- **Tests** (`tests/test_run_alert.py`, 19 new cases; the stub now rejects any python call without
  `-I` or outside `run_module.py`): a real run of the script with the real venv python on a
  scratch root planted with `json`, `datetime`, `runpy`, `argparse`, `re` and `sffl` modules
  in both the root and `ops/` (and `PYTHONPATH` pointed at the root) imports none of them,
  with `src` between the stdlib and site-packages; a stray `json.py`, `yaml.py`, `yaml/` or
  `sffl.py` in `src/` is refused before any import; a control
  shows the old `-m` call does import the plant; `run_module.py` refuses without `-I`,
  keeps `-m`'s argv and exit code; a static check that no python line in the two scripts
  is unapproved. The real-run test fails on `af7900b`'s script, and the real-run, no-`-I`
  and stray tests fail on the first staged launcher. Two static anchors in
  `test_collect.py` / `test_season.py` moved to the new command. Full suite 1300 collected,
  1297 passed and 3 skipped in the worktree (no `data/weekly`), lint clean.
- **Live from the next fire time once merged** (the jobs run the working tree). The real CLI
  answered `alert`, `collect` and `injuries-fetch --help` through the launcher under `-I`;
  no live run or dry run was made.
- Runbook: `docs/operations/in-season-alerting.md`, after the plist list, and its collect
  retry now uses the launcher. Older plans and the preseason runbook still show
  `PYTHONPATH=src ... -m sffl.cli` for one-off commands run by hand.

## LOWS 2026-11-21: in `main` as `2ae0008`; Ultron's run_alert lows staged

Three small fixes, each with tests that failed on the old code. Ultron's review was a GO
(0 critical/high/medium); his lows L1 to L4 are folded in (below), and his three later
lows on `run_alert.sh` (L-a to L-c, board 9aad4392) are staged on `john/runalert-lows`
(worktree `~/Projects/.worktrees/ff-runalert-lows`, off `2ae0008`; 11 new cases, each
failing on `main`; full suite 1281 passed). Ultron reviewed it as a GO with four more lows,
folded in as the last two bullets:
- **L-a:** `SFFL_STOP_WAIT_S` is checked after the "started" line: a whole number 0 to 15
  is used, anything else (`5s`, `1.5`, `08`, `16`, ` 3`) logs a WARN and uses 10. Before,
  a non-integer broke the trap's arithmetic, so a stop died with exit 127 and no
  "finished" line. launchd sets nothing, so live runs were never affected.
- **L-b (comment):** the child does NOT start with SIGINT at its default. `trap -` resets
  TERM and HUP, but non-interactive bash keeps INT ignored in every background command
  (checked on /bin/bash 3.2.57: a Python child sees SIG_IGN for INT). Hence TERM only.
- **L-c:** the hold keeps the first signal bash handles in the fork gap (`[ -n
  "$PENDING" ] || PENDING=...`); before, a second one overwrote it. Signals that land
  together are handled in signal-number order on bash 3.2 (HUP 1, INT 2, TERM 15), so the
  test sends TERM, then HUP from a separate `kill` after a command boundary, and expects TERM.
- **Second TERM about 1 s in** (Ultron's review): if the step is still alive 1 s after
  the stop, `on_signal` sends TERM once more. A TERM inside bash's fork path, before the
  child's `trap -`, could meet the inherited hold trap. A TERM sent to the subshell
  after the fork is NOT swallowed (checked on bash 3.2: it resets the trap and re-sends),
  so the window is microseconds wide. The test therefore uses a step that loses its first
  TERM on purpose. No src/sffl step handles TERM, so the repeat never cuts a cleanup short.
- **Test hygiene:** the fork-gap tests put stderr in every assertion, and a timeout fails
  with the stderr captured so far (`_communicate_or_fail`). Jarvis's one ~40 s
  fork-test failure had shown none. One comment line had run to 130 characters; it's reflowed.
- **collect refuses a git call that fails** (board 6ef63374, Ultron 11-12). On the EXISTS
  path (a unit already on disk) the `status` and `ls-tree` answers decide what gets
  committed, and only their stdout was read, so a failed `ls-tree` counted a committed
  unit as never committed and handed a hand edit on to the commit. Each now FAILS that
  unit on a non-zero exit (`git <call> failed (exit n); nothing copied or committed`,
  git's stderr not quoted). Runbook: "Weekly data collection".
- **`run_alert.sh` handles a stop properly** (same item). Bash runs a trap only when
  the foreground command returns, and launchd SIGKILLs 20 s (ExitTimeOut) after its
  SIGTERM, so a stop during a long alert or collect never logged its "finished" line.
  The fetch, the alert and collect now run through `run_child` (background, then
  `wait`), so the trap runs at once, sends the child SIGTERM, logs `finished, killed by
  SIGTERM` and re-raises. Exit codes, argv and the perl timeout (142) are unchanged; a
  background child ignores SIGINT, so the trap always forwards TERM. Tested for real
  with a 60 s stub at each step: the run ends in under 5 s. From Ultron's lows: a signal
  between the fork and `CHILD=$!` is held (`PENDING`) and acted on once the pid is known
  (L1; not `trap ''`, which would lose the signal and pass the ignore to the child, so
  the child starts with `trap -`); after the TERM the script waits up to
  `SFFL_STOP_WAIT_S` (10 s) for the step to exit, so a git in collect can release its
  `index.lock`, and warns if it didn't (L2; runbook has the stale-lock recovery); the
  child's stdin is /dev/null, as for any background command (L3, a comment).
- **The alert reports a roster row whose id and name find different projections** (board
  2d495828, Ultron's idea from 732f74ba). `IdentityIndex.disagreement` returns both rows
  when the id and the (name, team, pos) key each find one and they differ (one key alone
  finding a row, or an ambiguous composite, is no disagreement; nor, from Ultron's L4, is
  a name match on a row without an id that is the id's own player by name and team: one
  player on two position pages, his id lost on one). The lineup still scores
  by the id; the digest gets `!! ROSTER ID AND NAME DISAGREE on N row(s)`, each row with
  both candidates, and the run exits 1 like the other data banners. Replayed on all 14
  archived units (10-19 to 11-20, 182 roster rows): both keys found the same projection
  for every row, so no real run would have shown it.
- **Board 1eff4ca8 checked:** all four 11-12 lows are in `main` (657ca44 is an ancestor;
  the unslashed private paths, the "differ from HEAD" refusal, the malformed-line
  `ValueError` and the EXIT trap, each with its tests, green in this suite).
**Next:** Jeff's C&P of `john/runalert-lows`, then fast-forward `main`; live at the next
fire (the working tree runs).

## SCORE-AUCTION (2026-11-21): in `main` as `5ceb8f5`

Board 17d056ec. Worktree `~/Projects/.worktrees/ff-auction-score`, off `ee3ba33`.
**Runbook step 12.1 is now a command:** `sffl score-auction` scores an auction's real
prices against a market model fitted before it (the command is in the runbook). It values
the board through `_value_pool` exactly as `value --market` does, then loads `--prices`
with `fit-market`'s season guards, joins every price (K/DST included at their flat price,
the 2026 table's population) and prints EST$ and MY$ mae, rmse and bias, overall and by
price paid ($26+, $10-25, $4-9, $1-3; error = model minus paid). The arithmetic is
`src/sffl/holdout.py`. It names every unmatched price, refuses prices or projections from
another season, and banners `NOT OUT OF SAMPLE` when the model is from `--year` or later
or was fitted on these prices. 15 new tests on invented data (`tests/test_holdout.py`,
`tests/test_cli_score_auction.py`), one of which checks its table against the CSV
`value --market --out` writes.

**It reproduces the 2026 holdout result to the cent** (the two tables under "2026 PRICES
— THE HOLDOUT RESULT", every cell, rmse by band included). That needs the 08-27 model and
curves, neither of which is a committed file today:
- the model: `a = 2.2734002660002504`, `b = 0.5555893993003777`, policy `starter`,
  fitted in-process on 129 non-flat 2025 prices against the 2026 extract (the
  artifact-era, season-mismatched fit `fit-market` now refuses). Reconstructed
  2026-11-21 by running the 08-27 code (`git archive fb387f6`) on the 08-23 extract;
  that code also reproduces the recorded tables. Save it as a scratch `MarketModel`
  (season 2025), never in `market/`.
- the curves: `git show fb387f6:calibration/2025.yaml` (pre-isotonic). With today's
  curves the same model gives EST$ mae $4.06 and $26+ EST$ bias -$9.38 instead.

The band rmse the 2026 table left out, from that run: EST$ $9.67 / $6.50 / $4.67 / $4.46
and MY$ $11.41 / $9.83 / $5.48 / $4.81 ($26+ down to $1-3).
In-sample reference only (labelled so by the command): `market/2026.yaml` on the 2026
prices gives EST$ mae $3.95, rmse $5.90, bias +$0.03, and $26+ EST$ bias -$7.51.
**Next:** Jeff's C&P, then fast-forward `main`. August 2027: run it as step 12.1 says.

## FIX RUN 2026-11-19: merged into `main` as `ee3ba33`, live

Worktree `~/.local/state/jarvis/worktrees/fantasy-football-fixrun-1119`, off `44b1521`.

- **report_week lows (board 5ddee12f, Ultron's review of `john/official-week`).**
  (1) `meta.week` above 22 (`injuries.MAX_NFL_WEEK`: 18 weeks plus four playoff rounds) is
  treated as unknown, so a corrupt file can't put a huge number in the push. (2) A Friday or
  Sunday run whose report is older than `--week` (nflverse not yet updated) says so:
  `(week 10 report - an earlier week)`. Tuesday keeps "those games are played". (3) The
  alert parses the injuries file once (`injuries.read`) and passes the payload to
  `reports_from`, `source_notes_from` and `report_week_from`. `load`, `source_notes` and
  `report_week` stay as path wrappers. A test counts the `json.load` calls on the file
  during a run.
- **`.gitignore` (board f068b603, John's part).** `raw/` and `exports/` lost their trailing
  slash (`raw`, `exports`), the same fix the 11-12 hygiene lows made for the other private
  paths, and both joined `tests/test_gitignore.py`'s PRIVATE list. Nothing tracked or
  untracked is named `raw` or `exports` at any depth. Vision updates `deny-paths.conf` to
  match.
- 14 new test cases, each red on the old code (8 for the lows, 2 symlink cases for the
  gitignore; the other 4 already passed and pin behaviour). Full suite 1240 passed.
  Merged into `main` 11-19. Removing the worktree waits for Jeff's OK (a deletion).

## OFFICIAL REPORT WEEK (2026-11-19): merged into `main` as `44b1521`, live

Board c9c9c5ea. The official block's heading names the report's week, from the direct
fetcher's `meta.week` (`injuries.report_week`): `OFFICIAL STATUS on your roster (week 11
report):`, and on a Tuesday whose report is the week just played (`meta.week <= --week`)
`(week 10 report - those games are played):`. Friday's `PRACTICE / STATUS` heading gets
the same week. **Chosen over skipping the rows:** the official block never withholds
rows (`alert.py`'s own rule), and last week's Out/Doubtful is still worth seeing on
Tuesday. Display only: the lineup gate reads CBS's week-scoped labels and is untouched
(`test_the_report_week_changes_only_the_heading`). StatsDeck's files (no `meta`), a bad
`meta.week`, or an unread feed keep the old heading. The worktree
`~/.local/state/jarvis/worktrees/fantasy-football-official-week` is merged; removing it
waits for Jeff's OK (a deletion).

## CODE HYGIENE (2026-11-11, review lows 11-12): merged into `main` 11-12 as `657ca44`, live

One overnight session on board b866639b (Jeff's general OK for queued work). Branch
`john/hygiene` off `90853c6`, committed as `657ca44` and fast-forwarded into `main` on
11-12 10:58, so it has been live since the Friday 11-13 run (the alert logs carry dated
`=== run_alert` lines from then on). The worktree
`~/.local/state/jarvis/worktrees/fantasy-football-hygiene` is clean and merged; removing it
waits for Jeff's OK (a deletion).

- **The rescan uses the guard's weekly rule** (private tool, not in this repo; DATA
  ARCHIVE below). The data repo's `cbs/weekly/` pages and the live `data/captures/*.txt`
  are one weekly tier, checked with the guard's own `_numeric_run`, imported from the
  scanned repo's `tests/test_fixture_guard.py` (so run it with the venv's Python). The
  vendor exports, the 10-19 snapshot and the old blobs stay strict (any 4-number run).
  B and D (name plus values) no longer read the weekly tier, as the guard's name+values
  doesn't. Real ids (C) come from every CBS page. `--why` names each match's reference
  file, line, tier and player; `--refs DIR` takes the repo-local references from another
  checkout, for scanning a worktree. Result on this branch's index: **0 findings**
  (the old rule: 13 on `main`, 12 A and 1 D, all against the live captures). Planted
  self-test 11-11: a verbatim snapshot row (A, C, D), a vendor row (A, B), a weekly row
  with its id and name changed (A, LONG_RUN) and a 6-number weekly-only paste under its
  own name (A, same player) were flagged; the same 6 numbers under another name were not.
- **collect won't commit a hand-made MANIFEST line** (board b7413110).
  `commit_and_push` commits `MANIFEST.sha256` only when it is HEAD's plus this run's
  units' lines, on disk and in the index (`manifest_check`). Otherwise the commit step
  FAILS with a message that names no line, and the units wait. A unit from an earlier run
  re-adds its own lines, so `git checkout HEAD -- MANIFEST.sha256` is a safe undo. Runbook:
  `docs/operations/in-season-alerting.md`, "Weekly data collection".
- **Ultron's four lows (11-12, board 1eff4ca8; his review of this branch was a GO).** Each
  has a test that failed before its fix. (1) `.gitignore`: the private paths (`.venv`,
  `venv`, `data/extracts`, `data/weekly`, `data/captures`, `data/browser-profile`,
  `data/cache`, `logs`, `.superpowers`) lost their trailing slash, which matched
  directories only, so a symlink (the worktree's `.venv` link) showed as untracked and a
  `git add -A` would have committed it. `tests/test_gitignore.py` checks each as a dir and
  as a symlink. (2) collect's EXISTS path refuses a unit that is in the data repo's HEAD
  and whose files differ from it (changed, added or removed): FAILED, nothing copied or
  committed, no content named. A unit no commit has yet is handed on as before. (3) A
  MANIFEST line without the double space is a `ValueError` naming its line number only,
  so collect fails that step cleanly instead of crashing (from disk or from HEAD). (4)
  `ops/run_alert.sh` writes its "finished" line from an EXIT trap, so a `set -u` abort
  logs `finished, exit 1`; a TERM, INT or HUP logs `finished, killed by SIG<name>` and
  re-raises the signal, so the exit status launchd sees is unchanged.
- **Roster id boundary** (board 732f74ba, Ultron 10-21). `_continuation_id` also stops
  at any line with a row's bullet (`_ROW_BULLET`), even one `_ROW_START` can't read, and
  `_ID_LOOKAHEAD` is 3 (was 4). Two new tests, including the one Ultron named. Replayed old
  vs new on all 13 saved real roster pages: identical, 169 of 169 rows with an id. Ultron's
  optional idea (report a row whose id and name pick different projections) is LOWS
  2026-11-21, top.
- **`output/*.pdf binary`** in a new `.gitattributes` (board 23b5f2cf).
- **Dated run lines in the alert logs** (board c4dfbfe4). `ops/run_alert.sh` writes
  `=== run_alert <kind> (live|dry run) started <date> ===` first and `... finished, exit
  <n> <date> ===` last (from an EXIT trap since 11-12), to both `.log` and `.err`. Exit
  codes are unchanged (the alert's wins, then collection's). Tests run the script for real.
- **Same-player chance runs re-measured** (board 0248f241), counts only, weeks 1 to 10 (no
  classifier block this time). The guard over the 9 constructed CBS fixtures: of 164
  lines with numbers, 163 share no same-player run with any weekly row and 1 reaches 3
  independent numbers (flagged at 4); the longest other-player run is 5 raw numbers
  (flagged at 8; 26 lines reach 4, 4 reach 5). So the margin is wide and a chance red
  before week 18 is unlikely; that one line is where one would come from. Real rows against
  the same player's rows in other weeks overstate it: 18.6% of projection rows still match
  under the new rule (37.1% under the old), 11.2% of results rows, 8.8% of ROS rows. Kicker
  projection pages are the noisy ones: 136 of 443 real K rows share an 8-number run with
  another kicker's row. The scripts are `guard_margin.py` and `weekly_same_player.py`
  beside the rescan (each takes the repo path).

## MISSED FRIDAY 11-06 RUN (diagnosed 2026-11-09): a restart, not a code bug

The Friday job didn't run on 11-06, so `logs/alert-friday.log` stopped at 10-30, about 230
hours old against the 192-hour limit. **Cause:** the mini rebooted uncleanly on Thu 11-05
at 16:06 (`last` closes the 10-30 session as `crash`; the reboot's own cause is unknown
and belongs to Vision). FileVault is on and auto-login is off, so the mini sat at the
unlock screen with no GUI session and no LaunchAgents loaded until the console login on
Fri 11-06 at 16:49. That was 4 minutes after the 16:45 fire time, and launchd doesn't
make up a fire time that passed before the job was loaded. The other jobs show it was
the restart and not a fantasy bug: Tuesday 11-03 logged before the reboot, Sunday 11-08
ran clean after the login (`runs = 1`, exit 0, collect pushed `2dcac1c`), and all three
installed plists match `ops/`. Friday 11-06's report was never sent, and it's too late to
send it now. **No code fix.** Tue 11-10 runs as long as the session stays logged in. If
the mini restarts again, someone has to log in before 16:45 or the run is lost. The
lasting fix (a UPS, or a way to alert when the mini comes back up at the unlock screen)
is Vision's. Troubleshooting entry: `docs/operations/in-season-alerting.md`, "I got no
alert".

## OUTPUT/ IS TRACKED (2026-10-30): the cheatsheets are kept in the repo

**Why:** Jeff, 10-30: "I'd like them published so we have persistent copies of prior work",
and "The rankings themselves are derived from our model." `.gitignore` no longer ignores
`output/`; 13 files were staged for his C&P (not committed by this note).

**The licensed-data check, file by file (10-30).** Read from the files themselves, not
the code: every workbook's header rows and Key & Intel text (openpyxl), every PDF's text
(its decompressed content streams), and a vendor-name grep over both. No vendor name, ADP,
vendor rank, tier or note column in any of the 13:
- **Workbooks** (`after`, `baseline`, `board`, `head-board`, `intel-check`, `new-board`,
  `noprice`, `sffl-2026` `.xlsx`): columns `Rank | Name | Team/Bye | Pos | Tier | AVG | MY$ |
  EST$`, nothing else. Rank and `Pos`'s positional rank are by MY$; Tier is our
  natural-break tiers (`render/rows.py`); AVG is our scoring engine's points per game
  (`score_season[_calibrated]`, not a vendor points column); MY$ is VORP dollars; EST$ is
  our price curve fitted on the league's own prices. Key & Intel is model and league
  figures only.
- **PDFs** (`before`, `after`, `final`, `sffl-2026`, `page17`): `# | PLAYER | TM/BYE | MY$ |
  EST$ | PAID` (PAID is blank, for marking up); K/DST sort by MY$ then our points. `page17`
  is the Auction Management page (league bid history).
- **Excluded and ignored by name: `output/sffl-cheatsheet-poc.pdf`** (08-04,
  `poc/render_poc.py`). Its Kickers & Team Defense page passes the 2025 FantasyPros
  cheatsheet straight through: the `THEIR$` column is FantasyPros' auction value, and the
  K/DST order is FantasyPros' own (MY$ is a flat $1 there). Its skill rows are MY$ from
  2024 Draft Sharks projections, which is fine, but the page isn't. Nobody has decided to
  strip or delete it; it stays on disk, untracked.
- AVG is the closest thing to vendor content (vendor stat projections through our scoring
  and curves). It's derived, and Jeff's "derived from our model" covers it.

**Every new render gets this check from `tests/test_output_guard.py` since 2027-01-01** (stage
it, then run that test; its docstring says what still needs a person): a new column or a new
source (a vendor's auction value, ADP or rank shown beside ours) would go public on the
next commit. All files are under 600 KB, well inside the planned 1 MB blob limit; a
17-page PDF is about 0.6 MB, so one render a season is no size problem.

## ROSTER IDS AND STALE-SEASON WARNINGS (2026-10-21): merged 10-24, live runs checked clean 10-30

**Merged and pushed 2026-10-24 as `2758ae4`, on Jeff's C&P** (a fast-forward of `main` from
`d21c19c`). The branch `fix/roster-id-and-stale-defaults` and its worktree are removed. Two
board items (Jeff's go, 10-21):

- **Roster rows with a game keep their CBS id.** `capture` puts a row's id at the start of
  its last non-blank line, which on the team page is a playing row's stats line, so those
  rows parsed with no id (on 10-20 only bye rows had one) and the roster ↔ projections join
  fell back to name, team and position. `cbs_roster._iter_lines` now gives an id-less row
  line the id of the first id-carrying line below it, and stops at the next line that
  starts like a row (a bye row's line included), RESERVES, the footer, or 4 lines down (3 since 11-11, which also stops at any row's bullet), so
  an id never crosses rows. Fixed in the parser, not `capture`: every saved roster page
  reads its ids too, and the projection pages' prefixing is untouched.
  - **Why no test saw it:** the capture's first anchor rule (08-30, `060cda0`) put roster
    ids on the row line, the shape `tests/fixtures/cbs_team_page.txt` was built in, and
    review round 2 (`9e63c02`, the same day) moved the anchor. The fixture is now in the
    live shape (prefixes moved, same bytes).
  - **Replayed on every saved real roster page**, the old parser (`d21c19c`) against the
    new: on 10-21 the 10-19 snapshot, both week-6 Tuesday units and the live 10-20
    capture, and on 10-24, on `main`, Friday 10-23's page too (Ultron's check, board
    2a268bf1). On every page: 13 of 13 rows identical (name, slot, team); ids go from 2 or 3
    to 13, all unique, with every old id unchanged; each id sits 2 lines down (a row with a
    game: the row line, its kickoff time, its stats line) or on its own row (a bye row);
    every row joins the same projection row as before; and every recovered id is the id of
    the projection row the composite key matched. Friday's page: 10 ids 2 lines down, 3 on
    their own row, 13 of 13 joined. So the digest doesn't change.
  - **A finished game keeps the same shape.** Friday's page has two rows whose game
    (Thursday's) was over. The two 10-19 pages, week 6 captured on the Monday, already had
    ten. Every one keeps its kickoff time on its own line, so its id is still 2 lines down.
    No capture has caught a game in progress yet, and Sunday's 11:45 run won't on the
    current roster: its earliest Sunday kickoff is 1:00pm.
  - The ids matter at the switch: the roster's CBS labels (`cbs_icons.roster_rows`) and the
    direct feed's id matching need them, and three end-to-end tests fail without the fix.
- **The season-bound defaults warn when stale (`src/sffl/season.py`).** Stale means the
  value's season is older than the run's: `--year` for ingest, value, render, plan and
  fit-market; otherwise the season of today's date, with January and February still the
  previous season's (`season_for`, moved here from `direct_injuries`, so the repo has one
  rule). January 2027 is the 2026 season; 2027-03-01 starts 2027. A value newer than the
  run's season is flagged too ("AHEAD").
  - Checked: the league profile's `season:` (every command that loads it), the bye file's
    new `season:` key (render, plan), and `WEEK1` in `ops/run_alert.sh` (its `WEEK1=` line; the
    script passes it as `sffl alert --week1`).
  - Shown: a `** STALE SEASON VALUE **` banner on the terminal with the fix and the runbook
    step; `render` also puts it atop the Key & Intel sheet; `sffl alert` opens the pushed
    digest with `!! STALE SEASON VALUES` and exits non-zero. Nothing refuses to run. Not yet
    on the PDF board, which prints byes too (a board idea).
  - Silent today: the real defaults against today's date, 2027-01-05, 2027-01-12 and
    2027-02-28 give nothing; 2027-03-01 gives all three. The tests pin
    `sffl.season.today` (`tests/conftest.py`) so the suite can't go red by the calendar.
- **Verified in the worktree (10-21):** full suite (the main tree's venv and 2025 game logs,
  read only), `ops/lint_run_alert.sh`, the production `value` board.csv md5 unchanged
  (`676a25ba…`), the 2026 render's Key & Intel unchanged (41 of 45 rows), a 2027 rehearsal
  render shows the note (42 of 45). **Not run:** `run_alert.sh` end to end (it captures CBS
  and starts `claude -p`); its week formula gives the same week as before (7 on 10-21).
- **On `main` after the merge (10-24):** every test passed except the fixture guard's
  10-23 false alarm, which was unrelated and was fixed on 10-30 (DATA ARCHIVE, "Same-player rule").
  For Sunday 10-25, the first run to pass `--week1`: the stale-season check
  finds nothing, the week formula gives 7, and the alert parses the exact arguments
  `run_alert.sh` builds (checked without running it).
- **The first live runs on it are clean (checked 10-30, board 2a268bf1 closed).** Sunday
  10-25, Tuesday 10-27 and Friday 10-30 all exited 0 (launchd's last exit code; the `.err`
  files are empty), with no `SEASON VALUE`, `ID COVERAGE`, `UNFILLED` or `DEGRADED` line in
  their blocks, and each collected its unit under the right week (Sunday under `wk07`;
  Tuesday and Friday under `wk08`, plus a `wk07` results unit). The old-vs-new replay on the
  saved roster pages of 10-23, 10-25, 10-27 and 10-30: 13 of 13 rows identical on each, ids
  from 3 to 13 (unique, old ids kept), and all 13 rows join the same projection row as
  before, every one by id. The `UNFILLED`/`DEGRADED` lines that a grep finds in
  `logs/alert-*.log` are from August and early-September runs at the top of those
  append-only logs (no timestamps before 11-11's dated run lines), not from these runs. The real week-8 hole is a kicker:
  Dominic Zvada is on bye and is the only K rostered, so the digests since Sunday say so.

## STATSDECK REPLACEMENT (2026-10-20): Jeff said go

**The plan is `docs/plans/2026-10-20-replace-statsdeck.md`, and its section 11 holds Jeff's
decisions.** The alerts' injuries move to nflverse (the record), Sleeper (same-day
statuses), CBS's own designation (read from the capture) and ESPN's public injury feed (the
news text). Yahoo Pick 6s moves to the Yahoo Fantasy Sports API with Read access. There's
no two-week trial; a replay test against the three saved StatsDeck files takes its place
(Jeff confirmed it 10-20). StatsDeck's four write tools have been denied by exact name since
10-20, and `get_injuries` still works, so the alerts run on StatsDeck until the switch. The
Sunday alert runs at 11:45 since 10-20, so the 1 pm inactives (out at 11:30) can make it.

**What the read-only CBS probe found (10-20):**

- CBS's injury designations are in the league pages' markup, not in their text. Each
  player cell has a `span.playerIconsWrapper` whose `title` and `aria-label` read like
  `Injury Report: <body part>: Questionable for Week 7 at <opponent>`, with an icon class
  (`icon-red_cross`, `icon-player-status-ir`, `icon-player-status-pup`, `icon-suspended`).
  The captured text loses them, so **`cbs_weekly.OUT_STATUSES` has never fired on a live
  capture**. Step 1 (built, below) reads them in the capture's existing `page.evaluate`
  call.
- A label applies only to the week it names. Bye players' labels name their next game's
  week, and on 10-20 seven stale labels still named week 5 or 6.
- The icon carries only a news headline. The news body is RotoWire's, on the player page.
- Saved under `.superpowers/sdd/2026-10-20-replace-statsdeck/cbs-probe-2026-10-20/`
  (gitignored).

**STRIPES's playoffs are weeks 15 to 17.** CBS's `/rules` page, "SCHEDULE & PLAYOFFS",
read 10-20: Playoffs Start Week 15, Playoffs Last 3 Weeks, Automatic Playoffs No. The
regular season is weeks 1 to 14 (the team schedule lists periods 1 to 14), and the
commissioner enters the playoff matchups by hand (`/standings/playoff-race`). NFL week 15
starts Wed 2026-12-16, and week 17 ends Tue 2027-01-05. The plan's freeze means no
injury-source switch from week 13 (Wed 12-02) on.

**Built 2026-10-20: steps 1 to 3, pushed (`d5643d0`), NOT live.** The jobs run from this
working tree, so every new behaviour is off by default and the scheduled runs do exactly
what they did. Ultron's fixes and Jeff's two calls (below) followed on 10-21 as `d21c19c`,
after his re-vet:

- **CBS designations: `sffl alert --cbs-designations`**, off until the switch.
  - `capture(..., icons=True)` asks the same `page.evaluate` call for each row's icon
    links and writes a sidecar `<page>.icons.json` keyed by CBS id. A stale sidecar is
    deleted before each fetch.
  - `sffl.cbs_icons` maps the labels to the parser's tags: Questionable Q, Doubtful D,
    Out, Retired and Did Not Report O, Injured Reserve and NFI-R IR, PUP, SUSP. An unknown
    phrase gets no tag, so it can't bench anyone.
  - A label applies only to the week it names; a label naming no week (IR, PUP, a
    suspension) always applies, past its expected return too ("keep benching", below).
    The most severe label that applies wins: SUSP, IR, PUP or O, then D, then Q. It sets
    `PlayerProjection.status`, so `is_out` finally excludes CBS's Out/IR/PUP/SUSP players.
    The roster's labels join the injury block as "cbs" intel. A sidecar that can't be
    read, or a 200-plus-row page with no designation icon at all, is a banner and a
    non-zero exit. A row holding another row or linking two players gets no icons.
  - Checked offline against the probe's saved pages: all 197 designation labels on the
    week-7 RB/WR/TE page parse (Q 84, IR 90, O 15, PUP 6, D 1, SUSP 1, none unknown).
    Called without icons, the script returns exactly today's rows.
- **The direct feed: `sffl injuries-fetch --out <file>`** (`sffl.direct_injuries`).
  - The sources are nflverse (the record), the ffverse crosswalk (cached a week), Sleeper
    (cached 24 hours) and ESPN.
  - ESPN gets at most one call per run and per 12 hours (`--force-espn` overrides), with
    a User-Agent that names the tool and says personal, non-commercial. A 401, 403, 429
    or 451, a redirect off the allowlist, or a 200 that isn't JSON writes
    `data/cache/espn-off.json`, and ESPN stays off until someone deletes it. Manual runs
    leave ESPN out unless given `--espn`. ESPN's "Active" rows (mostly game recaps) are
    kept only as a change, i.e. a return.
  - Requests go over HTTPS to six allowed hosts only, redirects included, with a 60-second
    socket timeout, a 120-second limit per request, a byte cap, and a refusal of any body
    shorter than its Content-Length. Only CSV and JSON are parsed, with the standard
    library. Third-party text is capped (notes at about 300 characters); error notes name
    hosts, never URLs.
  - Only nflverse can fail the run, and then no file is written at all; that includes a
    week that shrank below half of the previous scheduled run's rows. Each optional source
    (crosswalk, Sleeper, ESPN) runs in its own guard and is left out, with its error type,
    on any failure; a bad row is skipped and counted. A cached copy is replaced only by a
    body that parses, else the previous good copy is used. The digest prints the Sleeper
    statuses' age.
  - `--out` must be a `.json` file inside `data/captures/` (resolved against the repo
    root), never the live `injuries-<kind>.json` (by name in any case, or as the same file)
    without `--allow-live-path`, and an existing file is replaced only if it is an earlier
    fetcher output. Scheduled kinds cache and keep the change state in `data/cache/`;
    manual runs cache in `data/cache/manual/` and never touch the state. All gitignored,
    and so is every `*.direct.json` and `*.icons.json`.
- **Matching: `injuries.for_roster(..., roster_rows=)`.** CBS id first, then name and team.
  A TQB unit gets its quarterbacks' lines. It is used only for files whose rows carry CBS
  ids, so StatsDeck's file keeps its name match. Change fields come from the fetcher's own
  last snapshot. The stale docstrings in `injuries.py` and `alert.py` are fixed.

**Ultron vetted `d5643d0` on 10-20: OK to switch on after fixes; 0 critical or high, 2
medium, 7 low.** What changed per finding, re-vetted by him and committed 10-21 as
`d21c19c`:

| # | Finding | What changed | Tests |
|---|---|---|---|
| 1 | medium: one bad optional response aborts the feed | each optional source in `except Exception` with its error type; `http.client.HTTPException` becomes `FetchError`; typed fields and per-row skips in `sleeper_rows`/`espn_rows`; parse before cache, previous good copy on failure; only nflverse fatal | `test_direct_injuries.py`: one bad source, bad rows, parse-before-cache, IncompleteRead |
| 2 | medium: third-party text could reach the repo | `*.direct.json`/`*.icons.json` ignored everywhere; `--out` only inside `data/captures/`; the fixture guard and the private rescan fail on ESPN-shaped rows and "Update:" headlines (the rescan also on 40 characters of real ESPN/CBS text) | `test_fixture_guard.py`; rescan self-test by planting |
| 3 | low: CBS label rules | most severe label wins; no-week labels per "keep benching"; a nested or two-player row gets no icons; banner for a long page with no designation | `test_cbs_icons.py`, `test_capture.py`, `test_cli_alert.py` |
| 4 | low: time limits and short bodies | 120-second wall limit per request; short body refused; a shrunken week refused; plan section 9 says no retries; the `run_alert.sh` hard timeout comes with the switch | `test_direct_injuries.py` |
| 5 | low: the output file and the cache | case-insensitive and `samefile` live-path guard; `.json` only; never deletes a file without `meta.generated_at`; cache default from the repo root | `test_direct_injuries.py` (command and output tests) |
| 6 | low: when ESPN counts as blocked | also 401, 451, an off-allowlist redirect, a non-JSON 200; at most once per 12 hours unless forced; manual runs default to no ESPN | `test_direct_injuries.py` |
| 7 | low: manual runs and the scheduled state | only scheduled kinds read or write the state; manual runs cache on their own; the digest prints the Sleeper age | `test_direct_injuries.py`, `test_injuries.py` |
| 8 | low: caps on third-party text | as-of zone only as a short code or an offset; notes capped near 300 characters; hosts, not URLs, in error notes | `test_direct_injuries.py` |
| 9 | low: no test may reach the network | `tests/conftest.py` refuses every internet connection in every test; the command tests stub the fetch | the whole suite |

**Jeff's two calls (10-20, 21:48 ET):** "keep benching" (a no-week IR, PUP or suspension
label benches until CBS removes it, past the expected return, which is still shown), and
the public repo describes the news text only as ESPN's public injury feed, as decided on
10-20; the User-Agent names the tool and says personal, non-commercial. The decision
record is in the private data repo (`records/decisions/2026-10-20-espn-injury-feed.md`).

**The replay (plan section 7) ran on 10-20.** All 376 official week-6 rows match StatsDeck's
Sunday and Tuesday files on status, practice, team, position and body part. The display name
differs on 9 rows: 8 are punctuation or a suffix, and 1 is a defensive end's nickname. For
Jeff's roster, the official block is the same rows labelled "as of 08:41 EDT, via nflverse",
and intel gains four real items. The full result is in the plan, and the files are in
`.superpowers/sdd/2026-10-20-replace-statsdeck/replay-2026-10-20/` (gitignored).

**Found while building, and what happened to each:**

- **FIXED 10-20: the roster parser dropped every bye-week row.** `cbs_roster._ROW`
  required the line to end after the opponent, but a bye row is a single line with its
  stats on it. The 10-16 digest left out Chase and Jameson Williams, and Friday 10-23 would
  have left out McConkey (a CBS starter on bye in week 7), the Chargers TQB and Vidal.
  `_ROW` now accepts anything after the opponent's own tab. Today's `roster.txt` parses to
  all 13 rows (it gave 10), and every roster capture in the data repo keeps every row it
  matched before, adding only its BYE rows. A bye starter now shows under SIT, or under
  "ON BYE BUT STILL IN YOUR LINEUP" when nobody can replace him.
- **FIXED 10-21, merged 10-24 as `2758ae4` (section above): the roster's CBS ids were
  missing on rows with a game.** The game time sits on its own line, so `capture`'s id
  prefix lands on the stats line, and `parse_lineup_rows` read no id; on 10-20 only bye
  rows carried one. `cbs_roster` now reads it back from the stats line.
- **FIXED 10-20: on Tuesdays the alert scored the week just played.** `run_alert.sh`'s
  formula gives week 6 on Tue 10-20, so the projections, best lineup, waiver ranking and
  trade games-left all came from week 6's page, games already played. `cli._projection_week`
  now makes a Tuesday run project week+1 (clamped to 18). Friday and Sunday are unchanged,
  and so is `run_alert.sh`. Results stay on the week just played, and the bye look-ahead
  keeps `--week`+1, the week the Tuesday-night claim is for. `sffl collect` files a Tuesday
  run's pages under the week they project (Tue 10-27, in week 7, files them under wk08),
  with its results unit still under the week just played.

**The switch is LIVE: merged into `main` Mon 11-09 08:49 as `154807f`.** The first four
switched runs were checked from the logs on 11-19 (read-only): Tue 11-10, Fri 11-13, Sun
11-15 and Tue 11-17 all sent (ntfy and Discord), collect pushed each unit, and every
source read `ok` each time: nflverse dated that morning, Sleeper `age_hours=0.0`, ESPN 800
rows, CBS roster and projections 0 hours old, CBS labels in the intel block. Exit 0 for
11-13, 11-15 and 11-17 (dated log lines); 11-10 predates the dated lines and has no WARN
or ERROR. No `claude -p` transcript after 11-08, so StatsDeck is no longer called. Sun
11-15 at 11:45 had game-day news (ESPN: Stevenson active in Munich) and a working change
block against Friday's state (Questionable -> cleared/Active). **One display wart, not a
regression** (StatsDeck's file did the same): on Tuesday nflverse's newest report is the
week just played, and OFFICIAL STATUS showed it as "official as of <today>" with no week
(11-10 showed week 9's Doubtful for Skattebo, 11-17 week 10's Questionables). The lineup
gate reads CBS's week-scoped labels, not this, so no lineup advice was wrong. **Fixed in
`44b1521` (11-19, live; board c9c9c5ea):** see "OFFICIAL REPORT WEEK" above.
**Still to do:** remove the merged `switch/direct-injuries` worktree
(`~/.local/state/jarvis/worktrees/fantasy-football-switch`, clean; Jeff's OK, a deletion),
then removal (plan section 10), which also waits for the Yahoo API for Pick 6s (not built).
The branch's description, kept for the record:

- `run_alert.sh` removes `injuries-<kind>.json`, then runs `sffl injuries-fetch --kind
  <kind> --allow-live-path` under a 300-second perl `alarm` kill (a dry run fetches as
  `--kind manual`, no ESPN), and passes `--cbs-designations`. The rollback is one line
  (`INJURY_FEED`, default `direct`; `statsdeck` runs `fetch_injuries.sh` again), and the
  designations have their own (`SFFL_CBS_DESIGNATIONS`).
- `sffl collect` files each fresh `<page>.icons.json` with its page.
- The runbook's injury sections are rewritten, and the runbooks name `run_alert.sh`'s
  lines by their text, not their number.
- `tests/test_run_alert.py` runs the real `run_alert.sh` in a scratch tree with stubs: the
  default path, the dry run, a hung fetch killed, a failed fetch, the rollback line.
- **Found by the 10-30 dry run and fixed on the branch:** CBS's late-week labels read
  "Injury Report: <part>: Did Not Practice on Friday. Questionable for Week 8 at <team>",
  and Sunday's read "Inactive for Week 8". The parser knew only the Tuesday form (the
  10-20 probe), so 24 of the 208 labels on the 10-30 pages came out untagged (shown, never
  benching). Now the practice sentence is read and shown, and Inactive gates like Out.
- Verified 10-30 against scratch output: one real fetch (every source ok, 2.6 s) and one
  read-only Friday dry run with the designations on, into the scratchpad. The 162 official
  rows in StatsDeck's 16:45 file are all in the direct file with the same status and
  practice; the direct file carries nflverse's whole week-8 report (278 rows). Not
  verifiable before the switch: how fresh Sleeper, ESPN and CBS are at Fri 16:45 and Sun
  11:45 (inactives), and the scheduled change state across runs.

**Done:** merged Mon 11-09; the first switched runs were clean (above). Next is removal
(plan section 10).

- **`fetch_injuries.sh` rebuilt with no shell and no writes (10-30, committed as
  `11c9464`; Jeff's option (a)).** The switch retires it; it stays a week as the
  rollback. Why: Ultron's 10-30 hooks inventory (finding 1) found the fetch's
  `claude -p` inheriting auto mode in this public repo while it reads third-party news, and
  every scheduled fetch since 10-20 had used **Bash** to read the saved result: get_injuries
  returns 85 to 140 KB, which Claude Code saves to a `tool-results/` file instead of
  returning it, so locking the flags down alone wrote no file. Now:
  - The session gets `--tools ""` (no built-in tools), `--allowedTools
    mcp__claude_ai_StatsDeck__get_injuries` (nothing else runs without a prompt, and nobody
    can answer one), `--permission-mode manual`, `--setting-sources user` and
    `--output-format stream-json --verbose`. No `--strict-mcp-config`: StatsDeck is a
    claude.ai connector, which it would drop (from `claude --help`, not run). The model only
    calls the tool; its prompt no longer mentions a file.
  - The script, not the model, writes the file: `src/sffl/injury_stream.py` (stdlib only)
    reads the stream into a temp file, refuses a session whose init event lists any
    built-in tool or a mode other than default/manual (manual shows as `"default"`), finds
    the get_injuries `tool_result` and lifts `data.report` and `data.intel` unchanged,
    writing via a temp file and a rename. A failed parse leaves no file, as before.
  - **Claude Code 2.1.310 saves an over-size result two ways**, both handled, and the path
    is followed only inside a `tool-results/` folder under `~/.claude/projects`:
    by default (the MCP token limit) the tool_result reads `Error: result (...) exceeds
    maximum allowed tokens. Output has been saved to <...>.txt.` and the file is the plain
    result text; under a raised `MAX_MCP_OUTPUT_TOKENS` it is a `<persisted-output>`
    pointer to a `.json` list of content blocks, and the stream's `tool_use_result` also
    carries the full text. The first real run of the rebuilt script (18:33) failed because
    the parser knew only the second shape; this morning's test run had hit that one.
  - Verified: `tests/test_fetch_injuries.py` (the real script with a stub `CLAUDE_BIN`
    that records its arguments: the flags above, no shell or file tool named anywhere,
    no stale file left on failure, a session listing Bash refused) and
    `tests/test_injury_stream.py` (both pointer shapes, paths outside `tool-results`
    refused, a path quoted in the preview never followed, permissive modes and built-in
    tools refused, rows copied exactly), on the synthetic `tests/fixtures/
    injury_stream.jsonl` (invented players). Real run 18:34 into a scratch file: 162
    report and 100 intel rows, arrays and key order identical to the 16:45 Friday file
    (only a trailing newline differs), and the session's one tool call was get_injuries.
    No alert was run and no live file written.
  - Live from 10-30 18:40. The Friday 10-30 16:45 run was still the old script (its
    transcript shows Bash calls); the rebuilt one's first scheduled run was Sun 11-01
    11:45, clean: 150 report and 100 intel rows, the digest sent, and its transcript's only
    tool calls were get_injuries (checked 11-19). Tue 11-03 and Sun 11-08 were the same,
    and the switch retired it after that. Its own rollback is `git checkout 4a9f2d9 --
    ops/fetch_injuries.sh`.

## DATA ARCHIVE AND THE 2027 RUNBOOK (2026-10-19)

**Next season starts from `docs/operations/preseason-runbook.md`.** It has every step and
command, the season-bound values (league profile, byes, TQB map, `--market`, curves, the
alert's week-1 date) and the weekly collect-and-archive routine.

**The gitignored data is archived privately, in two copies, checksum-verified on
2026-10-19** (82 files, manifest `MANIFEST-2026-10-19.sha256`):

- Mac: `~/Archive/fantasy-football-data/2026/` (dir 700, files 600).
- piNAS: `Documents/fantasy-football-data/2026/` (on the Pi, the Documents
  folder on the data disk's `/srv/dev-disk-by-uuid-…/` mount).

It holds `data/extracts/` (including `rankings-2026-08-23.csv`, the file `market/2026.yaml`
was fitted on; sha256 matches the pin), `data/weekly/2025/`, a snapshot of
`data/captures/`, the 6 real CBS test fixtures, and `.superpowers/`. Not the CBS login.

**The private data repo is the main copy:** `jmill72x/fantasy-football-data` (private),
cloned at `~/Projects/fantasy-football-data`. Jeff created it 2026-10-19 and it was loaded
the same day from the archive above (manifest verified first), organised by season,
source and week, with its own `MANIFEST.sha256` and two verified `git bundle --all`s of
this repo's old history (below). Its README says how to add each week and how to restore
this checkout's `data/` from it. The Pi stays the fallback. Its main is `0dca832` on
GitHub (checked with `ls-remote` 2026-10-19; the manifest verifies).

**Today's files hold no licensed or real CBS content (HEAD cleanup, 2026-10-19).** Ordinary
commits, no history change:

- The six CBS fixtures (`tests/fixtures/cbs_weekly_*.txt`, `cbs_team_page.txt`) are now
  **constructed**: the real layout, names, teams, opponents and byes, with invented ids and
  numbers. Each row scores exactly what the real row scored, so every test kept its
  meaning. `tests/fixtures/README.md` has the rules. The real pages are in the data repo
  (`2026/cbs/snapshot-2026-10-19/test-fixtures/`, sha256-checked before the swap).
- The Draft Sharks rows and figures left in the scoring-and-ingest plan, `pool.py`'s
  docstring and the design spec now quote the invented fixture. NEXT.md's lost-fumble
  figures are rounded to ranges.
- Real CBS rows quoted in the in-season-core and full-position-coverage plan and spec,
  in `sources/cbs-weekly.yaml`'s comments and inline in the tests are gone too.
- Verified by a rescan of every tracked file against the private originals (the vendor
  extracts, the real fixtures, all CBS captures, the old licensed fixture blobs): 0
  findings. The same scan found 445 at the pre-rewrite `a4dacd3` (that id exists only in
  the pre-rewrite bundle now). The script, which reads the private data and so stays out
  of this repo, is `~/.local/state/jarvis/reports/fantasy-rewrite-tools/rescan.py` (run it
  with the repo's venv Python and the repo path; `--tree` scans HEAD, `--why` names what
  each finding matched, `--refs <main checkout>` when scanning a worktree). Since the rewrite it reads the old fixture
  blobs from the pre-rewrite bundle in the data repo. `history_scan.py` beside it scans
  every blob and commit message. The generator and repair scripts that built the fixtures
  sit beside it too.
- **Reading a finding:** run it again with `--why`, which names the reference file, line,
  tier and player behind each match (never a value). Since 2026-11-11 the live
  `data/captures/` and the data repo's weekly pages are read with the fixture guard's
  weekly rule, so a constructed row's short run with *another* player's new CBS row is no
  longer a finding (on 10-19 two were, and 13 by 11-11). A strict-tier finding (vendor,
  snapshot, old blob) is never a coincidence to wave through; a weekly one may be, so
  check the player and the run's columns first.
- **The fixture guard runs in the suite (2026-10-19):** `tests/test_fixture_guard.py`
  checks every file in `tests/fixtures/` against the data repo, read at runtime, for real
  CBS ids, number runs from a vendor or CBS row, and a player's name with his real values.
  A failure names file, line and kind only, never the content. Without the data repo
  (fresh clone, CI) it skips with the reason; `SFFL_DATA_REPO` points it at another clone.
  The weekly pages `sffl collect` adds grow all season and already hold 16 short
  coincidences with *other* players' rows (weeks 1 to 6, at most 5 numbers long), so
  against weekly pages a run counts only at 8+ numbers (`LONG_RUN`, raw), or for the same
  player when it holds 4+ *independent* numbers (`SAME_PLAYER_MIN`, since 10-30, below).
  Against the vendor exports, the 10-19 snapshot and the 2025 game logs any 4-number run
  counts. The rescan's two 10-19 coincidences fall under that rule, so `ALLOWLIST` is
  empty; add an entry (file, kind, sha256 of the line) only after checking the match is
  another player's row. `weekly_sample.csv` is exempt (below). Four self-tests plant, in
  memory, a real CBS row, the same row with its id and name changed, a real row cut to 6
  numbers under its own name, and a Draft Sharks row, and must see each flagged. The
  rescan above reads them with this same rule since 11-11 (CODE HYGIENE, top).
- **Same-player rule in independent numbers (fixed 2026-10-30, Jeff's pick (a), board
  8e7e9333).** From the 10-23 Friday collect until this fix the suite was red at
  `cbs_weekly_tab_rbwrte.txt:3` (JSN). His constructed row ran 4 numbers with his own
  new wk07 row: rush att, rush yds, rush avg (= yds/att) and targets, only 3 independent
  values, 2 of them unscored. It was chance: the page post-dates the row. The 10-19
  repair rule had also let small real values stay singly (his rush yds 2.0 is his August
  value). CBS's averages (yds/att, yds/rec) and DST's AVG = TOTAL pairs pad most chance
  runs. Measured 10-23: 23% of RB-WR-TE players share a 4+ run with their own row from
  another week, and simulated constructed sets got about 0.2 same-player alarms per new
  unit under the old rule. The fix (`_independent` in the guard): a repeat counts once,
  and a decimal that rounding allows to be *the last counted number over the one before
  it* (CBS's att, yds, avg layout) is not counted. Only that pair is tried; trying any
  pair also dropped chance ratios of small decimals (0.7 ≈ 5.8 / 8.4) and would let a short
  paste through. `LONG_RUN` (8 raw) and the strict tiers are unchanged. Tests: synthetic
  rules that need no data repo (the JSN shape passes; 4 independent same-player numbers,
  a longer run with an average, another player's 8-run and any strict-tier run are
  flagged) and the real 6-number paste above. Mutation-checked 10-30: the old rule
  brings the JSN failure back, and dropping the same-player clause, the order rule,
  `LONG_RUN` or the repeat rule each fails its own tests. **Re-measured 11-11** (CODE
  HYGIENE, top): the fixtures' closest same-player run is 3 independent numbers, one
  line. The guard can still go red by chance as the season adds pages; if it does, run
  the rescan with `--why` and check the player and the run's columns before touching
  thresholds.
- **Not cleaned, by decision:** the 2025 CBS game logs behind the scoring validation
  (`tests/fixtures/weekly_sample.csv`, `tests/test_scoring.py`'s golden lines, the
  `poc/validate_*.py` and `seed_weekly.py` logs). They're Jeff's call (the history-risk
  report, section 3c). Single real CBS ids in `src/` docstrings and NEXT.md prose stay,
  as public identifiers.

**The history rewrite is DONE (2026-10-19).** `git-filter-repo --sensitive-data-removal`
ran in a fresh clone (never here) and was force-pushed the same day: GitHub main went from
`1a7cfee` to `2a84de7`, and the tree is unchanged (`2085f1a`). What changed: the licensed
and real CBS content in 140 old blob versions (old CBS fixture versions were swapped
for the constructed ones), the personal author email (now the GitHub noreply address), and
**every commit id**, from the root commit on. Commit count (291), merges (18), dates,
names and parents are all identical. 2025 game logs are kept, by decision. The three
local branches (`wire-consensus`, `in-season-automation`, `jarvis/discord-feed`) were
bundled, then deleted; main is the only branch, and this checkout has been gc'd, so the
old commits are gone from it.

- **The old history lives only in the pre-rewrite bundle:**
  `bundles/fantasy-football-pre-rewrite-2026-10-19.bundle` in the private data repo
  (sha256 `08e9c8a4…f97e`, main `1a7cfee` plus the three branches; the only copy of
  `wire-consensus`), with the same file on the Pi under
  `Documents/fantasy-football-data/bundles/` (checksum re-checked 2026-10-19). The data
  repo's earlier `fantasy-football-2026-10-19.bundle` (main at the pre-rewrite `d378a31`)
  is an older subset of it. Restore with `git clone <bundle>`.
- **Old ids:** a commit id quoted before 2026-10-19 (in a chat, a report, an old note) is
  dead on GitHub. Map it with
  `~/.local/state/jarvis/reports/fantasy-rewrite-tools/rewrite-2026-10-19/filter-repo-commit-map`
  (old full id, new full id; match on the prefix). Every id quoted in this repo's tracked
  files was updated on 2026-10-19, except where a line describes the bundle's own
  contents (`d378a31`, `a4dacd3` above).
- **GitHub's cached views:** GitHub Support ran its cache clearance and GC on 2026-10-21
  and closed the request (filed 2026-10-19). Old commit URLs may still render on
  github.com.
- The plan, with the run's record and the section-E checks, is
  `~/.local/state/jarvis/reports/fantasy-history-rewrite-plan-2026-10-19.md`.
  `history_scan.py` over this checkout on 2026-10-19: 779 blobs, 0 commit messages
  flagged, and the 2 blob hits were the coincidence described above.

**The weekly CBS collection is automatic (built 2026-10-19).** Every scheduled alert run
ends with `sffl collect` (`ops/run_alert.sh`, after the digest; skipped on dry runs). It
keeps that run's pages and CBS's actual results in dated units that are never
overwritten, in the archive, on the Pi and in the data repo, then commits and pushes the
data repo itself. That push is Jeff's standing exception to C&P (2026-10-19: "yes do a
fully automatic data download. you don't need my permission each time for that"), for
the private data repo and the job's own commits only. How it works and what to do when
it fails: `docs/operations/in-season-alerting.md`, "Weekly data collection". Layout and
the season-results plan: the preseason runbook, "Collect and archive" and "End of season".

- **Collected so far (2026-10-19, all three copies checksum-verified, data repo main
  `401fa0f` on GitHub):** weeks 1 to 5 backfilled (projections and actual results; CBS
  still served both, each week with its own opponents), and week 6's captures from that
  day's Tuesday-kind rehearsal (`wk06/2026-10-19-tuesday`). Week 6 results come with the
  Tuesday 10-20 run.
- **Results** are CBS's stats pages (`/stats/stats-main/all:<scope>/<wk>:p/standard/stats`,
  with FPTS): Tuesday takes the week just played, Friday takes it again after stat
  corrections. They're raw pages, not yet the game-log CSVs `poc/build_calibration.py`
  reads; converting them (and checking that they carry every scored stat) is part of the
  step-6 work.
- **Season results:** week 18's first copy arrives with the Tuesday 2027-01-12 run. Since
  board bc8b3b96 the Friday after it takes week 18's corrected copy; two backfill sweeps
  follow as the backstop (see
  "END OF SEASON 2026" at the top of this file, and the runbook's "End of season").
- **Auth from launchd:** `~/.ssh/id_ed25519` has no passphrase, so the Pi and GitHub
  accept it with no agent and no TTY. Both were checked from an empty environment.
- Code: `src/sffl/collect.py`, `_cmd_collect` in `src/sffl/cli.py`, `tests/test_collect.py`
  (a temp archive and a temp bare repo, a fake Pi).

**2027 readiness audit (2026-10-19).** The runbook was walked as if in August 2027, with
the 2026 files standing in for 2027:

| Step | Result |
|---|---|
| Data restore | OK: every gitignored file in `data/extracts/` and `data/weekly/` has a byte-identical copy in the data repo (sha256 matched), and `data/league/` is tracked. The runbook now gives the copy commands from the data repo's layout (it gave only the archive's). A full restore into a fresh clone was not run: the auto-mode classifier blocked running code in a scratch clone |
| 1. Environment | Fixed: the runbook now covers a fresh machine (venv, Chromium for capture, the data restore). 918 passed in this checkout |
| 2, 3. League profile, byes | OK: `DEFAULT_LEAGUE` and `DEFAULT_BYES` at the lines named |
| 4, 5. Draft Sharks export, ingest | OK: the 08-23 file is 47 columns and 552 rows; ingest runs |
| 6. Curves | OK as documented: `poc/build_calibration.py` reads `data/weekly/2025` and reproduces `calibration/2025.yaml` byte for byte |
| 7, 8. Price the board, plan | OK: `render` and `plan` run as written and print the CROSS-SEASON note. Fixed: `value` takes no `--byes` |
| 9, 10, 11. Print, sealed bid, league data | Unchanged: needs Jeff (the two-sheet print has still never been verified) |
| 12. Out-of-sample test, refit | Gap closed 2026-11-21: `sffl score-auction` (SCORE-AUCTION above) does the out-of-sample price scoring and reproduces the 2026 result. `fit-market` runs and reproduces `market/2026.yaml` (only `fitted_on` differs) |
| 13. In-season switch-over | OK: `ops/run_alert.sh`'s `WEEK1=` and `--curves` lines (cited by name since 11-11: line numbers drift with every edit). `ops/run_alert.sh tuesday --dry-run` ran (injury fetch stubbed, see below) |
| Collect and archive | Built 2026-10-19 after the audit (above) |
| Removed files | OK: nothing in the runbook, the in-season runbook, README or CLAUDE.md names a file the cleanup or rewrite removed |

The dry run calls `ops/fetch_injuries.sh`, which starts a `claude -p` session. An agent
that may not start sessions can rehearse with `CLAUDE_BIN=<a stub that exits 1>` (honoured
exactly since 2026-10-19; before that only the stub's folder went on PATH, so a stub not
named `claude` let the real one run): the
fetch fails as designed, the digest is marked DEGRADED and exits 1, and the rest of the
run is real. The fetch deletes `data/captures/injuries-<kind>.json` first, so back that
file up and put it back afterwards.

## Where things stand

Auction cheatsheet pipeline for the STRIPES Fantasy Football League (CBS). Four plans;
**all four plans are merged and done.** Valuation is validated against real prices; both
artifacts render. **TODO B is done and answered NO** (see below). What remains is the
08-21→08-23 data refresh, which needs Jeff at the Mac.

**A fifth, later addition beyond the four auction plans: the read-only in-season core**
(`sffl week` — weekly waivers and start/sit). It had three pre-merge fix waves, all on
2026-08-28: a review wave (C1/I1-I5/I8), a verification-pass wave (F1/F3/F4/F5/F8), and a
second C1 wave (the monotone-envelope fix). **MERGED to `main` 2026-08-29 as commit
`77ac839` ("Merge in-season core: sffl week --waivers and --start-sit"); the
`in-season-core` branch is gone.** (This paragraph and the status table below both said
"lives on branch `in-season-core` and is still UNMERGED" until 2026-08-30 — that was
already false when written; verify with `git merge-base --is-ancestor 77ac839 main`.)
See the status table below and "What works today."

**A sixth: in-season automation** — capture, StatsDeck injury extraction, and the
scheduled ntfy alerts (Friday and Sunday at merge; a Tuesday run was added 2026-09-16).
**Also MERGED to `main` 2026-08-29, as commit `0e67d04`.** Its runbook is
`docs/operations/in-season-alerting.md`.

**What the alerts gained in September and October, all on `main`:**

- **2026-09-02, byes.** Bye players are marked BYE, and one still in the lineup gets a
  loud warning. A HOLE (a slot nobody rostered can play once next week's byes are out)
  is warned on every run, found by re-running the optimizer rather than by counting
  positions; the full next-week bye list rides on the planning digest.
- **2026-09-04, capture timeout.** Since 2026-08-31 every projections page is fetched
  with `?print_rows=9999` (CBS otherwise returns 100 rows, and no smaller value returns
  more). The full page takes ~33 s to load, so the navigation timeout is now 90 s with
  one retry; at 30 s the first scheduled Friday run lost 5 of 8 lineup slots.
- **2026-09-16, the Tuesday job** (`com.sffl.alert.tuesday`, 16:45, when drop/add
  opens). It carries the claim advice: the bye list, the top 3 trade targets (moved off
  Friday), and waiver targets ranked by marginal lineup gain, each with the drop that
  pays for it and an ADD link that opens CBS with the add staged.
- **2026-10-02, Friday waiver targets and stale intel.** Friday carries waiver targets
  too, each tagged with its own CBS clear date; Sunday has none. Intel older than 7 days
  is hidden from the digest, with the hidden count printed; official-report rows and
  undated intel are always kept.

**A seventh, still later addition: full position coverage (TQB/K/DST) — MERGED to
`main` 2026-08-30 as `1838df0`; the `position-coverage` branch is gone.** (This
paragraph read "lives on branch `position-coverage`, UNMERGED, as of 2026-08-30"
until 2026-08-31, when it was already false — the same drift the in-season-core
paragraph above records. Verify with `git merge-base --is-ancestor 1838df0 main`.) `sffl alert`/`sffl week` now capture
and score all eight lineup slots, not five - see `docs/superpowers/specs/
2026-08-30-full-position-coverage.md` and the plan alongside it.

**DUPLICATE-ENTITY DATA-INTEGRITY FIX — DONE 2026-08-30 — every stated weekly player
count above and below this note was WRONG until today.** Four gitignored weekly-data
files carried the SAME real entity under two different `player_id`s, with byte-identical
week-by-week stats under both: `data/weekly/2025/RB.csv` (TreVeyon Henderson, Kyle
Monangai - two separate pairs), `_held_back/TQB.full.csv` (Eagles), `_held_back/
WR.full.csv` (Jaxon Smith-Njigba), `_held_back/DST.full.csv` (Vikings, ids 1916/1918 -
but 1918 is the Giants' CBS id carrying a copy of the Vikings' season, and the dedup
keeps 1918, the wrong one; see Open questions, item 8).
**The corrected real per-file player counts are TQB 31 (not 32), DST 21 (not 22), WR 28
(not 29), RB 34 (not 36), TE 12 (unaffected).** The build-set total is **46 players / 777
player-weeks** (was quoted as 48/811) and the full dataset (build set + held-back) is
**127 players / 2,339 player-weeks** (was quoted as 132/2424) - see `calibration/
2025.provenance.yaml`'s corrected `player_count` fields and `data/weekly/2025/
_held_back/README.md`'s CORRECTION section.
**Why it mattered:** `calibrate_eval.player_folds` splits fit/holdout by `player_id`
specifically so a player's own weeks can never land on both sides of a cross-validation -
but the duplicate ids were genuinely distinct, so the splitter separated them into
different folds while the held-out id's identical twin sat in the fit set, letting
interpolation "predict" it almost exactly. This flattered the BASELINE in the isotonic-
adoption comparison below (leaked measurements favor whichever candidate looks most like
raw interpolation).
**The fix** (narrowed 2026-12-22: the name and position must match too, see "SHORT FIELD
GOALS AND FALSE DUPLICATES"): `sffl.weekly.load_weekly` now collapses byte-identical-history
duplicate ids at load - the one chokepoint every caller (`poc/build_calibration.py`, `poc/
compare_calibration_methods.py`, `poc/measure_dst_ranking.py`, `calibrate_eval`'s own
tests) already goes through, so this cannot be silently bypassed by a future script. Every
collapse fires a `DuplicateEntityWarning` naming the file/ids/player AND prints to stderr -
never a silent drop. Tested in `tests/test_weekly.py` (collapse fires; two real players who
merely SHARE A NAME with different stat histories are proven to survive uncollapsed).
**`calibration/2025.yaml` is UNCHANGED and NOT to be regenerated as part of this fix** -
`build_curves`/`build_curves_isotonic` merge anchors by rounded mean, so a duplicate
pair's identical rows were already landing on one anchor; every adopted stat's anchor list
was verified byte-identical with and without the duplicates.
**RESOLVED 2026-08-30: `calibration/2025.yaml`'s header comment is NOT stale.** It was
briefly stale (reading "132 distinct players... 48 distinct players..."), and this note
used to say so and to instruct a future reader to leave it alone — but the file was
legitimately regenerated for an unrelated reason a few hours later, by the `pass_yds`
revert (commit `6bdc5c3`), and its header now correctly reads **127 distinct players /
2339 player-weeks** (isotonic) and **46 distinct players / 777 player-weeks**
(interpolated). Verified by re-running `poc/build_calibration.py`, which reproduces both
generated files byte-for-byte (`git status` clean afterwards).
**The cross-validated isotonic-adoption comparison was re-run on de-duplicated data**
(`poc/compare_calibration_methods.py`, full dataset, `predict_weekly` - the harness's
default and what `score_week` actually calls): isotonic still beats the baseline
(`build_curves`) for `pass_cmp` (0.1253 vs 0.1333), `rec_ct` (0.0864 vs 0.1205), `rec_yds`
(0.0588 vs 0.0700), and `rush_yds` (0.0718 vs 0.0926). **`pass_yds` FLIPS: isotonic now
LOSES to the baseline (0.1572 vs 0.1520)** - under the leaked data it had appeared to win
(0.1524 vs 0.1659). Under `predict_raw` (the auction-board predictor), all five still
hold post-dedup, `pass_yds` included (0.1420 vs 0.1713). **ACTED ON 2026-08-30 (commit
`6bdc5c3`):** `pass_yds`'s isotonic adoption was no longer justified by an honest
cross-validation under the predictor that actually matters for `sffl week`'s weekly path
(`predict_weekly`), so it was **reverted** to `build_curves`/interpolation — the shipped
curve is NOT unaffected by this: `calibration/2025.yaml`, `market/2026.yaml`, and the
adopted-stat list all changed (see the isotonic-adoption checklist item below for the
current numbers). The adopted isotonic bundle is now four stats: `pass_cmp`, `rec_ct`,
`rec_yds`, `rush_yds`. Full report:
`.superpowers/sdd/2026-08-30-full-position-coverage/dedup-report.md` (the original
measurement) and `.superpowers/sdd/2026-08-30-full-position-coverage/pass-yds-revert-
report.md` (the revert).

**TASK 3b (2026-08-30) CLOSED THE CBS ↔ CBS IDENTITY GAP WITH REAL CBS PLAYER IDs -
the composite key below is now only the FALLBACK, not the primary mechanism.**
`sffl.capture.capture` no longer saves `page.inner_text("body")` verbatim: it pairs each
`<tr>` it can with its own `playerpage/<id>` link (`tr a[href*='playerpage/']`) and
prefixes that row's saved text with `id=<id>\t` (see `capture._prefix_ids`/
`_capture_page_text`). `cbs_weekly.parse` and `cbs_roster.parse_lineup_rows` strip and
carry that id onto `PlayerProjection.player_id`/`RosterRow.player_id`; `identity.
resolve_key(player_id, name, team, pos)` is the join every CBS ↔ CBS lookup in
`_merge_projection_groups` and `_cmd_alert` now uses - a real id when BOTH sides have
one, `player_key`'s (name, team, pos) composite as the documented fallback otherwise.
**A genuine surprise verified live 2026-08-30, correcting an assumption in this task's own
brief: TQB and DST rows get an id too, not just individual players** - CBS gives each
team's TQB unit and DST unit its own synthetic `playerpage/<id>` (Chargers' TQB unit is
`1974`, its DST unit a DIFFERENT `1924` - never a shared team id that would re-collide the
two). On a real live capture, 100/100 RB-WR-TE rows, 98/98 K, 32/32 TQB, and 32/32 DST all
carried one; only page furniture and pre-existing hand-saved fixtures fall back to the
composite. The Chargers TQB+DST case was re-verified live end to end: both slots resolve
independently via id, no residual collision, no degradation.

**THE MERGE/LOOKUP IDENTITY KEY IS STILL A HEURISTIC WHEREVER AN ID IS ABSENT** - record
this so it is not re-discovered the hard way. Merging TQB/K/DST meant a projection row and
a roster row can legitimately share a display name (CBS's TQB and DST pages both use the
NFL TEAM NICKNAME as a row's "player name"), and separately, two different real NFL
players can share a name at the same position on different teams (two players both named
Mike Williams, both WRs, in the same season, is real). `player_key`'s (name, team, pos)
triple resolves both of those without an id, but **is still NOT provably unique** for two
same-named players at the same position on the SAME team (a churn artifact, a data error) -
`resolve_key`'s id-first preference actually closes that residual case wherever both rows
carry an id (two different ids can never collide), but a row with NO id still falls all the
way back to the composite. `_merge_projection_groups` and `_cmd_alert` detect a residual
collision on this key (an id shared by two rows counts too) and report it loudly (a
WARNING, the pushed alert body, and a non-zero exit) rather than silently keeping one row
and dropping the other.

**THE REMAINING HEURISTIC IS CBS ↔ STATSDECK INJURY MATCHING, NOT CBS ↔ CBS.**
StatsDeck's injury feed uses nflverse ids (`00-0036900` for Ja'Marr Chase) - a different
namespace CBS's `playerpage/<id>` has no relationship to - so `sffl.injuries.for_roster`
stays name-based (`identity.normalize_name`), by design; see that module's own docstring
for why this is judged an acceptable, narrower residual (wrong news beside a player, never
a silently dropped lineup slot). The cross-source id mapping exists: ffverse's
`db_playerids.csv` carries `cbs_id` beside the nflverse id (checked 2026-10-20). The
StatsDeck replacement matches by CBS id with it (plan step 3); until that lands, matching
stays name-based.

**Jeff is not attending the auction.** A surrogate drafts for him on 08-26. **Jeff owns the
BID; the surrogate owns the SELECTION.** The Excel + `Key & Intel` sheet is the deliverable;
the PDF/iPad path is no longer the primary artifact and no annotation app needs buying.

| | Status |
|---|---|
| **Plan 1 — scoring foundation & ingest** | ✅ merged, 64 tests |
| **Plan 2 — value engine (VORP → dollars)** | ✅ merged, plus valuation corrections, lineup floors and market calibration — 165 tests |
| **Plan 3 — Excel + PDF renderers** | ✅ merged — 203 tests. `sffl render` writes both |
| **Plan 4 — silent auction planner** | ✅ merged — 279 tests. `sffl plan`; the table is on PDF p17 |
| **In-season core — weekly waivers & start/sit (read-only)** | ✅ **merged 2026-08-29 (`77ac839`)** — 409 tests at merge, three pre-merge fix waves. `sffl week --waivers` / `--start-sit`. **Deferred:** the write path (waiver submit, lineup set), `--trade`, the state file, and — not previously recorded — `(add, drop)` pairing: `--waivers` ranks additions only and does not yet choose which rostered player to drop. **ALL OF THIS IS NOW DONE — see the row below** |
| **Write path + trades** | ✅ **DONE 2026-09-01/02.** `sffl trade` (rest-of-season valuation, targets by owner, give/get evaluation, drafted proposals — never contacts a manager); `sffl lineup` (live-verified round trip on the real team, atomic commit); `sffl claim` (waiver add+drop, dry-run verified). All three: DRY RUN by default, `--confirm` to act, and `--confirm` REFUSED when stdin is not a TTY so a scheduled job can never submit. The Tuesday digest carries the top 3 trade targets (moved from Friday 2026-09-16). **`(add, drop)` pairing done 2026-08-31.** THE ONE UNPROVEN PATH: `sffl claim` has never pressed Submit — every layer beneath it is verified, but the final POST is unexercised because it ends in a real drop and Jeff declined to spend one. Add/drop IS open (CBS: "5 waiver offers remaining", "processed on 9/16") |
| **In-season automation — capture, injury fetch, scheduled alerts** | ✅ **merged 2026-08-29 (`0e67d04`)** — `sffl alert`, `ops/run_alert.sh`, three launchd LaunchAgents (the Tuesday one added 2026-09-16). Runbook: `docs/operations/in-season-alerting.md`. (ntfy/launchd delivery was listed as "deferred" on the row above until 2026-08-30; it is not — it shipped here) |
| **Full position coverage — TQB/K/DST** | ✅ MERGED (`1838df0`) — 909 tests. All eight lineup slots captured and scored |

Verify state in one command:

```bash
cd ~/Projects/fantasy-football && ./.venv/bin/pytest -q && git log --oneline -3
```

**What works today — this is the production command** (rewritten 2026-10-19; it used to
show a `--policy fit --prices auction-rosters-2025.csv` form on the 08-03 extract, which
the season guard refuses in 2027). It reads the extract, scores it against league rules,
and prices the pool with the persisted market model instead of refitting:

```bash
PYTHONPATH=src ./.venv/bin/python -m sffl.cli value \
  --source sources/draftsharks.yaml \
  --file "data/extracts/Draft Sharks/2026/rankings-2026-08-23.csv" --year 2026 \
  --market market/2026.yaml --curves calibration/2025.yaml --out board.csv
```

Run 2026-10-19: board.csv md5 `676a25ba1ce71591a3cb8bbbcaac9893`, the same board the
`--prices data/league/auction-rosters-2026.csv --tqb-starters identity/tqb-2026-starters.yaml`
path gives. Every row carries **MY$** (worth against replacement) and **EST$** (what the
room will pay). Swap `value` for `render` and add `--pdf`/`--xlsx` to write the artifacts.
**For 2027, use `docs/operations/preseason-runbook.md`**: it has every step, the
season-bound values and the exact `--year 2027 --market market/2026.yaml` command.

**What works today, in-season (read-only).** `sffl week` ranks waiver targets and flags
start/sit changes from a saved CBS weekly-projections page — this module does no network
I/O, so the page is fetched by a browser tool and saved first, same discipline as every
other extract in this project:

```bash
PYTHONPATH=src ./.venv/bin/python -m sffl.cli week \
  --projections tests/fixtures/cbs_weekly_rbwrte.txt --group RB-WR-TE --week 1 \
  --roster roster.txt --curves calibration/2025.yaml --waivers
```

`--roster` (and, for `--start-sit`, `--current`) is a text file of one player name per
line, saved the same way. The `--projections` path above is the tracked test fixture —
8 real CBS rows, captured 2026-08-28 — since no full saved page is committed yet; a real
week points this at a saved page under `data/weekly/` (gitignored). Swap `--waivers` for
`--start-sit --current current.txt` to check whether the lineup currently set on CBS is
already optimal.
**CORRECTED 2026-08-30 — this paragraph used to say "only the `RB-WR-TE` group is defined
in `sources/cbs-weekly.yaml` so far — TQB/K/DST would each need their own entry there."
That is done.** `sources/cbs-weekly.yaml` now defines **eight** groups — the four weekly
ones `RB-WR-TE`, `TQB`, `DST`, `K`, plus a REST-OF-SEASON twin of each
(`*-ROS`, added 2026-09-01 for `sffl trade`). The ROS pages carry one extra
column (FPTS/G before FPTS) and `parse` slices the stat block off the RIGHT,
so reusing a weekly map reads every field one place out — the weekly
`expect_tokens` caught exactly that on the first real run. Original text
follows: `RB-WR-TE`, `TQB`,
`DST`, `K` — each with its own measured column map and its own `expect_tokens`
(17/17/16/21 respectively). `sffl week` takes `--projections-tqb`, `--projections-k` and
`--projections-dst` alongside `--projections`, and `sffl alert` builds all four page URLs
from `--week`. The `expect_tokens` warning still stands for any group added in future: it
is opt-in (`groups[group].get("expect_tokens")` in `cbs_weekly.py`), not required by the
schema, so a group added without it silently loses the whole-width layout guard — the
exact Critical already fixed once, where a shifted column made a 0.9-reception back read
as 7.9. **Ranks adds only:**
it does not yet choose which rostered player to drop to make room, so the spec's
`(add, drop)` pairing is half-built (see the plan's Self-Review).

## GOAL — the dry run is DONE. What is left is the refresh.

The dry run's purpose was to make the week of 08-23 a pure data swap with no code changes
and no surprises. **That is achieved**: both artifacts generate end to end from archived
extracts, at the best fit measured (mae $5.66, top10_mae $11.22).

Done now means: Jeff re-pulls both extracts Fri 08-21 → Sun 08-23, re-runs one command,
prints the Excel, and sends it to the surrogate with his sealed bid decided.

### Current position

Update this block at the end of every session so the next one can resume blind.

- [x] Plan 1 — scoring foundation & ingest (merged, 64 tests)
- [x] TODO A — execute plan 2, the value engine (all 8 tasks)
- [x] Valuation corrections — K/DST flat at $1, TQB + DST markets joined to the fit
- [x] Lineup floors — 1 RB and 1 WR enforced at flex replacement (WR/TE until 2026-11-26)
- [x] Market calibration — EST$ (what the room pays) beside MY$ (what he's worth), 165 tests
- [x] **Plan 3 — renderers MERGED** (203 tests). PDF 17 pages, Excel 2 pages
- [x] **Full dry run — DONE.** Both artifacts generate end to end from archived extracts.
      The 08-21 refresh is now a pure data swap with no code changes, which was the point.
- [x] Plan 4 — silent auction planner MERGED. 5 years of real bids on the management page
- [x] **Excel format fixes — Jeff's review 2026-08-05, all three FIXED 2026-08-06.**
      Every one was found by opening the generated file, not by a test; all three are now
      asserted so they cannot regress.
      1. **Cell borders and fills were missing entirely.** The spec had recorded "gridlines
         off" from `showGridLines: False` — that is the SCREEN setting, true of the template
         too. The template switches Excel's gridlines off and draws **explicit cell
         borders**, which is what makes it read as a ruled table. **Keep this trap in mind
         for any future template work: `showGridLines` tells you nothing about how a sheet
         looks printed.** Now draws 2,388 thin-bordered cells.
      2. Section boundaries now align to the page break after row 63.
      3. Positions no longer interleave across the break, and blocks fill **left to right**
         — WR1 was landing to the right of WR29.
      Widths, fonts and the three column groups are unchanged.
- [x] **K and DST depth raised** — the list had been trimmed to 12 each.
- [~] **iPad/PDF annotation — DROPPED, do not spend money here.** Jeff has work travel the
      night of the auction and is not attending, so nothing gets marked up on an iPad. The
      PDF still generates and is still useful as a printed reference for the surrogate; only
      the annotation-app purchase is off. Research is kept in git history if it ever returns
      (conclusion was iAnnotate 4 at $9.99 one-time, chosen because it navigates the PDF's
      own embedded outline — GoodNotes loses imported outlines, PDF Expert is $79.99/yr, and
      Notability has an undisclosed free-tier edit cap).
- [x] **TODO B — DONE 2026-08-18, and the answer is NO.** Scraped 1,428 more weekly rows
      (84 players: WR/TE/DST/TQB) via Chrome, hitting the ~120-player target. **The wider
      curves measured WORSE and are not shipped.** Full reasoning below under *TODO B —
      ANSWERED*. Shipping 48 players / 811 player-weeks (18 seed + 30 stratified RB) -
      **corrected 2026-08-30 to 46/777**, RB.csv carried a duplicate-entity pair; see
      the dedup note near the top of this file.
- [x] **DATA REFRESH — DONE 2026-08-23.** Fresh Draft Sharks extract pulled and installed
      at `data/extracts/Draft Sharks/2026/rankings-2026-08-23.csv` (552 players, page stamped
      Aug 23 7:15pm). Both artifacts regenerated. 324 tests pass.
      **THE EXPORT PATH, since it took a while to find again:**
      draftsharks.com -> **RANKINGS -> Redraft** (`/rankings`) -> the **Projections** tab
      (beside Rankings/Analysis) -> export icon at the far right of the NON-PPR row.
      Downloads as `rankings.csv`. **47 columns, ~550 rows** - that is the shape to check.
      **DO NOT use RANKINGS -> Auction (`/auction-values`).** Its export is only 13 columns
      and 250 rows: vendor totals and vendor auction values, NO per-stat lines, so the
      scoring engine has nothing to score. It also prices Nacua at $103 against a $110
      per-team budget - the ~$200-cap THEIR$ problem, present even with the league synced.
      **The real integrity check is the 47-column header, not the AUCTION/Snake setting.**
      The profile reads `by_index: true`, so a renamed column is harmless but an added,
      removed or reordered one silently shifts every stat after it. The 08-23 header was
      verified byte-identical to the 08-03 one before any number was trusted.
      Fit on fresh data: mae $5.68, top10_mae $11.41 (was $5.66 / $11.22) - unchanged in
      substance. 153 of 156 prices join. 17 unrostered dropped.
      **What moved:** top three unchanged (Nacua, Chase, St. Brown). Rashee Rice -$7.3
      (#8 -> #13) is the largest move on the board; Kenneth Walker III +$5.5 (#45 -> #33);
      Josh Jacobs -$3.9; CIN TQB -$3.7; Gibbs +$2.7 to #4.
      **Draft Sharks has NOT downgraded Nacua** - still #1, so the injury/suspension news
      is not in their projection. The Nacua-Chase gap TIGHTENED to $1.05 (was $1.30).
      **Footballguys was NOT re-pulled** - it feeds only the declined consensus path, so it
      does not affect the board. Not a gap.
- [x] **SEALED BID — SETTLED 2026-08-24: $42, BUMP $0.** Submitted deadline was Mon 08-24.
      **$42 is the cleanest number on the board.** Buys rank 1-2 in all 5 years on record,
      20% TIE1+, **0% TIE2+**. It strictly dominates $43 and $44 (identical rank range and
      tie profile, $2 cheaper). $41 drops to rank 1-3 with 40%/20% tie exposure; $39 is
      80%/20% and went live in '23. $45 buys rank 1 outright but pays $3 for the Nacua-Chase
      difference, which is $1.10.
      **Why NOT the bottom-4 zone Jeff first leaned toward.** The flexibility worry does not
      survive the league's own data: the four franchises that spent MOST on their top player
      in 2025 paid $43/$41/$40/$39 and filled their remaining 12 spots with **$67-71**. A $42
      bid leaves $68 - the normal shape of an aggressive roster here, not a squeeze. Median
      price paid across all 156 spots was **$3**; 49% went at $1-2.
      Also: the top of the board is genuinely scarce ($56.5/$55.4/$48.2/$47.4, then a step to
      $42.3 and a long flat run), and **a rank 1-2 pick makes the surrogate's job trivial** -
      take the best name, and the top two are $1.05 apart so he cannot really get it wrong.
      At rank 10-11 he would face the hardest choice on the board on live news Jeff cannot
      brief him on. Bidding high REMOVES the decision Jeff is least able to help with.
- [x] **BUMP $0 — Jeff was right, and the first recommendation here ($3) was WRONG.**
      Recorded because the reasoning generalises and the raw tie history is misleading.
      A $0 bump has never won a tie (0-for-7), which looks damning until you price the
      outcomes. **Losing a tie is nearly free: the loser pays only their original bid and
      still takes the next rank.** And a bump tie escalating to a live auction is NOT
      unbounded - every live resolution on record settled at a small increment with the
      loser paying +$0:
        2025 $33  both bumped 1 -> winner $34 (+1), loser $33 (+0), kept rank 8
        2023 $39  four-way      -> $42/$41/$40/$39, an orderly +3/+2/+1/+0 ladder by rank
        2021 $35  both bumped 4 -> winner $39 (+4), loser $35 (+0)
      So from $42/$0 the branches are: take #2 at $42, or take #1 at $43. Bumping $3 blind
      costs $45 for that same #1. **The sealed bump is a BLIND commitment; the live auction
      is an OPEN one where you keep control** - paying a premium to avoid the branch where
      you have MORE information is backwards. With the prize only $1.10, nothing is worth
      insuring.
      **If it goes live, it is the SURROGATE'S call, unconstrained — ruled by Jeff
      2026-08-24.** A scripted dollar limit was drafted here and Jeff declined it: the
      tiebreak is a real-time read in a room he will not be in, and the whole cap
      difference between winning and losing it is $1-2. Do not re-add a limit.
      Noted once for the record: a live tiebreak spends CAP, so by the "Jeff owns the BID,
      the surrogate owns the SELECTION" split it technically sits on Jeff's side of the
      line. At $1-2 that is a distinction without a difference, and over-constraining an
      experienced leaguemate costs more than it saves.
- [x] **Room intel — CLOSED 2026-08-18, nothing to add and nothing missing.** Jeff has no
      owner-by-owner tells worth writing down, and **the surrogate has played in this league
      before, so he already knows these owners.** Do not re-open this or prompt him for it.
      It costs the sheet nothing: `Key & Intel`'s room section is titled *"WHAT THIS ROOM
      DOES — FROM ITS OWN PRICES"* and is derived entirely from the tracked price and bid
      history (K/DST at $1, top-end compression, the record bid, the ~third of all capital
      spent in round one). No item on that page was ever sourced from owner gossip.
      **This is the right division of labour** — the surrogate brings the people-read; the
      sheet brings what he cannot have: Jeff's valuations, the MY$/EST$ gap, where the model
      is weak, and the Snapshot caveat that the board predates auction night.
- [~] **Nacua — RULED 2026-08-18: leave him where he is** until there is a real update on
      the injury or the suspension. Jeff's call, and it is cheap to be wrong about:
      **Nacua $55.9 and Chase $54.6 are $1.30 apart**, ~2%, well inside the model's own
      error. If Nacua drops out entirely, Chase slides up and the top of the board barely
      changes shape. **The bid buys pick ORDER, not a specific player**, so the Nacua risk
      does not move the bid.
      The exposure is the SELECTION, and it is a calendar problem: the board freezes
      Sun 08-23, Jeff travels 08-25, the auction is 08-26 — so news can break in a window
      where nobody can regenerate anything. Handled in the sheet, not by picking for the
      surrogate: `Key & Intel` now carries a **Snapshot** item stating the board predates
      the night and measuring how tight the top is. Still worth re-checking the news on
      08-23 before printing.
- [x] **Licensed values cleaned out of the tracked fixtures — DONE 2026-08-18.** Also out of
      the copy quoted in the plan doc. Names kept deliberately; see FOLLOW-UP below. One
      related question is left open there: the CBS golden file in `tests/test_scoring.py`.
- [ ] **Add a lost-fumble term to `leagues/sffl/2026.yaml`** — found 2026-08-18, see below.
      Deferred past the auction deliberately, now with a MEASURED size (2026-08-19):
      Footballguys projects about 3 to 4 lost fumbles a season for a lead RB against about 1
      for a top WR (per-player figures left out: they're licensed). At the observed ~-1/fumble that is
      about **-$2.4 on a top RB and -$1.0 on a top WR**, so the missing term quietly favours
      **RBs over receivers by ~$1.50**. Systematic, but too small to reorder the top.
      **BLOCKER when it is picked up: Draft Sharks — the production source — does not publish
      offensive fumbles at all** (only defensive `Fum Rec`/`Forced Fumble`). Footballguys has
      `fum-lost`. So adding the term needs an FBG join, not just a YAML line.
- [x] **Isotonic calibration curves ADOPTED for 4 stats — DONE 2026-08-30 (revised).** The
      fitted/regularised-curve follow-up TODO B called for actually ran. It cleared its
      gate for FIVE stats on 2026-08-30 — and later the same day one of the five,
      `pass_yds`, was withdrawn, leaving FOUR. Read the sequence, not either number
      alone: **five adopted, then four from commit `6bdc5c3` onward; four is what
      ships.** Measured on the full dataset (build set + held-back, 132/2424 -
      **corrected 2026-08-30 to 127/2339**, four files carried duplicate entities;
      see the dedup note near the top of this file). `pass_yds`'s cross-validated win
      over the baseline did NOT survive de-duplication under the weekly predictor
      (`predict_weekly`: 0.1572 vs baseline 0.1520, a loss) and was **reverted**
      (commit `6bdc5c3`) - the shipped curve is back to interpolated, byte-identical to
      the pre-adoption version. **The adopted set is four stats: `pass_cmp`, `rec_ct`,
      `rec_yds`, `rush_yds`.** Re-measured with `pass_yds` removed: `top10_cost` 15.1681 →
      13.2633, `mae` 4.3392 → 4.4154, `top10_bias` stays positive at +4.1025.
      `def_pa`/`def_ya` deliberately NOT adopted (DST is flat-priced, structurally
      inert on the board). `market/2026.yaml` refit accordingly: `a=2.028495994199789,
      b=0.6511171620237226, mae=4.4154, top10_bias=4.1025`.
      **Resolved:** whether `def_pa`/`def_ya` should move to isotonic for the weekly
      (`sffl week`) path WAS measured (commit `a27a452`, pre-registered gate,
      `docs/superpowers/specs/2026-08-30-def-curve-weekly-gate.md`) - **underpowered at
      n=21, keep the baseline.** No combination of `build_curves_isotonic`/
      `build_curves_pooled` cleared the pre-registered +0.15 Spearman margin on both
      k=5 and leave-one-out; this is underpowered evidence, not a claim the candidates
      are worse. Pooled residual estimation is eliminated, do not revisit. See the full
      section further down and
      `.superpowers/sdd/2026-08-30-regularised-calibration-curves/`.
      **RE-RUN 2026-08-31 AT n=32 - THE FULL LEAGUE. Same verdict, and 2025 is now
      exhausted.** The missing 11 defenses were reconstructed
      (`data/weekly/2025/_reconstructed/DST.boxscore32.csv`) and the identical
      pre-registered gate re-run against all 32, threshold untouched at 0.15:
      nothing cleared. The largest margin any candidate achieved on any fold count
      was **+0.0048**, roughly an order of magnitude short of the bar and well inside
      the noise floor - so this is NOT a near miss that more data would resolve in the
      candidates' favour. Do not spend another session collecting 2025 DST data; n=32
      is every defense in the league. Only another SEASON adds power here.

Work top to bottom. Each unchecked box is the next thing to do.

### Renderers — MERGED 2026-08-04

`sffl render` writes both artifacts. Production command is in "What works today" above,
plus `--pdf output/x.pdf --xlsx output/x.xlsx`.

**PDF — 17 pages**, the iPad layout ported verbatim from `poc/render_poc.py`. Row is
`# | PLAYER | TM/BYE | MY$ | EST$ | PAID`. Six bookmarks. Footer carries the EST$-is-a-floor
caveat.

**Excel — 3 printed pages in 2 SHEETS.** `Board` is the board (2 pages, 126 rows, unchanged);
`Key & Intel` is a third page in the same workbook — what the columns mean, what this room
pays, where the model is weak, and how round one works, for the **surrogate drafting on
2026-08-26 while Jeff travels**. Jeff owns the BID; the surrogate owns the SELECTION, and the
sheet is intel for a peer, not an instruction list. Every figure on it is derived from the run
that printed the board (`src/sffl/render/intel.py`); a figure the run cannot produce prints as
"not measured", never as a stale constant. Its one-page fit is arithmetic on the same geometry
as the board's (41 of 45 rows used on the production extract) and `render_xlsx` raises rather
than spilling onto a fourth page.
**CORRECTED 2026-08-30 — the sentence that stood here was wrong twice over.** It said
"only three numbers are hardcoded — the 48 players/811 player-weeks behind the calibration
curves ... and the direction of the TQB residuals (BAL/WAS/PHI under, DAL/CIN/MIN over)."
Neither half holds. The TQB-residual direction constants (`TQB_UNDERPRICED`/
`TQB_OVERPRICED`) were **REMOVED on 2026-08-27** — `intel.py` carries a comment explaining
that the pattern was real but the causal story invented, and `_tqb_dispersion` now derives
it. And the calibration counts are **four** constants, not one pair, since the isotonic
adoption split them into two regimes: `CALIBRATION_PLAYERS_ISOTONIC = 127` /
`CALIBRATION_PLAYER_WEEKS_ISOTONIC = 2339` and `CALIBRATION_PLAYERS_INTERPOLATED = 46` /
`CALIBRATION_PLAYER_WEEKS_INTERPOLATED = 777`. Those four are the only hardcoded numbers
on the page, they match `calibration/2025.yaml`'s header comment (which is current, not
stale), and `tests/test_render_intel.py::test_the_calibration_provenance_matches_the_curve_file`
fails if they drift from it.

**Excel — 2 pages**, the 2022 template's shape. **126 rows is the budget**: 63 rows/page at
the template's 9.95pt row height, landscape letter, 97% scale. Jeff's 2022 file is 118 rows —
it was ALWAYS a curated cheat sheet, never the full pool. 520 players need ~174 rows even
packed perfectly, so no column-width change can fit them; it is a row-count problem.

Per-section on the 2026 data: Overall 124/453, TQB 32/32, RB 77/122, Receivers 103/299,
K 12/35, DST 12/32. **23 of 543 players dropped** as unrostered (`UNS` ×22 unsigned free
agents, `RK` ×1) — no NFL team means no bye; all below replacement so no dollar value moves.
The count is printed, never silent.

**Two things needing Jeff's eyes, not more code:**
1. **Is 124 rows the right depth for the overall board?** The cross-position "who's next best
   regardless of position" view stops ~32 short of the 156 drafted. That view is what matters
   for late-auction bid timing. Only visible on a printed page.
2. **Does it actually print on two sheets?** `soffice` is not installed, so 126 rows = 2 pages
   is arithmetic, not verification.

The workbook took three fix rounds, every defect caught by opening the generated file rather
than by a passing test. All three are now asserted: no position missing, no column short of
budget, no interior gaps. A committed capacity-boundary sweep pins it.

**Carry into plan 3 — the caveats that must survive onto the printed page:**
EST$ is a *floor* at the very top, not a point estimate. Spread is unmeasured, so render
it blank and never `$0`. Both are explained below; the person bidding reads the board,
not the source.

## Timeline — hard deadline

| Date | What |
|---|---|
| 2026-08-03 | Plan 1 merged. Extracts archived to iCloud as insurance. |
| 2026-08-04 | Plan 2 merged. K/DST at $1, 154 of 156 prices joining, lineup floors, MY$/EST$ two-column board. |
| 2026-08-06 | Plans 3 and 4 merged. Excel format fixes from Jeff's review. |
| 2026-08-18 | ✅ **Full dry run complete.** TODO B answered NO — wider curves measured worse. Board at mae $5.66 / top10 $11.22. |
| **Fri 2026-08-21 → Sun 2026-08-23** | **THE REFRESH — needs Jeff at the Mac.** Re-pull fresh extracts from Draft Sharks and Footballguys. Confirm Draft Sharks still reads **AUCTION**, not Snake — every sync imports as Snake and a reverted setting yields a plausible file with a worthless value column. Re-run `sffl render`, print the Excel. |
| **Sun 2026-08-23** | **Board must be baked and printed.** Re-check the Nacua news before printing. |
| **Mon 2026-08-24** | **Jeff's sealed bid due.** The last deliverable he owes. |
| 2026-08-25 | Jeff travels, early. Nothing can be regenerated from here. |
| **2026-08-26** | **AUCTION.** Jeff is absent; the surrogate drafts from the printed Excel + `Key & Intel`. Jeff's sealed bid must be submitted by him beforehand. |

Nothing in the pipeline blocks the refresh — it is a data swap by design. The remaining
risk is entirely on the 08-21 re-pull, and specifically on the AUCTION/Snake setting.

## Facts a fresh session must NOT re-derive

- **The scoring engine is validated and must not be modified.** 44 of 45 bands proven
  against ~250 real CBS weekly observations. Details in the spec.
- **Never mix seasons.** 2024 CBS points use different scoring rules. Only 2025 may
  calibrate 2026.
- **Touchdowns are not symmetric across positions.** Goal-line rushing scores 3 where a
  short receiving TD scores 5; 36-74 yard rushing scores 8 where receiving scores 6.
- **WR and TE are ONE position.** Never split them for valuation.
- **The repo is public.** `data/extracts/` and `data/weekly/` are gitignored because they
  hold licensed vendor and CBS data. Never commit from either. `output/` IS tracked
  since 2026-10-30; check each new render for vendor columns first (section at the top).
- **Python 3.9.6 only.** No `match`, no `int | None`. Use the venv at `.venv/`.
- **A zero is not a no-op for `def_pa` and `def_ya`.** Both band the value `0` at their
  MAXIMUM (6 points). Any code that loops over `lg.bands` for every player pays a phantom
  shutout to every receiver and kicker. `score_game` gates its defense block on
  `pos == "DST"` for exactly this reason, and the same trap was caught twice more during
  plan 2 — once in `build_curves`, once in `score_season_calibrated`. Both are now gated
  by `calibrate.STAT_POSITIONS`. Do not "simplify" those gates away.
- **`band_points` floors, `expected_points` clamps.** Below the first band, `band_points`
  returns 0; `expected_points` returns the curve's lowest anchor. Swapping one for the
  other without a position gate paid every non-passer 72 phantom season points. Producer
  and consumer must agree on `STAT_POSITIONS`.
- **Replacement level is `starter`, fitted, not chosen.** See the table above.

## TODO A — DONE. Plan 2 results (2026-08-04)

*(TODO B below is a data-collection chore that produces no code. The numbered plans are
the implementation roadmap above.)*

The value engine is built and works on real data. What you can run today:

```bash
PYTHONPATH=src ./.venv/bin/python -m sffl.cli value \
  --source sources/draftsharks.yaml \
  --file "data/extracts/Draft Sharks/2026/rankings (1).csv" --year 2026 \
  --policy fit --prices data/league/auction-rosters-2025.csv \
  --curves calibration/2025.yaml --out board.csv
```

**The replacement-level open question is now answered empirically — and on a much wider
base of evidence than the first pass gave it.** Fitted against **154 of 156** real 2025
prices (production path, i.e. run WITH `--curves` as above):

| policy | mae | rmse | top10_mae |
|---|---|---|---|
| **starter** (chosen) | $5.73 | $9.46 | **$11.24** |
| draftable | $5.44 | $8.12 | $16.32 |

Per pool, starter policy:

| pool | n | mae |
|---|---|---|
| DST | 12 | $0.58 (flat $1 — see below) |
| K | 12 | $0.25 (flat $1 — see below) |
| FLEX | 109 | $6.28 |
| TQB | 21 | $8.98 |

**154 of 156 joins, up from 108 — and the 108 was never a whole-board number.** The roster
sheet writes defenses as `PHILLY D` and Team QB units by their 2025 starting quarterback's
name, so before this branch neither the DST nor the TQB market matched anything in the
pool at all. The old $11.68 top10_mae was computed on RB/WR/TE/K only; nothing said so at
the time. The only two prices that still don't join — Joe Mixon and Ricky Pearsall — are
genuinely absent from the 2026 Draft Sharks extract, not a resolution failure.

`draftable` wins slightly on overall error but is far worse at the top of the board, and
the top is where a mispriced board costs real money — so `choose_policy` tiebreaks on
`top10_mae` and picks **starter**. Do not re-litigate this without new price data.

Replacement levels under starter: DST 63.9, FLEX 63.8, K 141.1, TQB 239.9 pts, at
**$0.7273 per VORP point** (up from $0.6465 — flat-pricing K/DST returns their VORP share
to the pools people actually bid on).

New modules: `weekly.py`, `calibrate.py`, `consensus.py`, `value.py`, `fit.py`, plus
`score_season_calibrated` in `pool.py` and the `value` CLI command.
`calibration/2025.yaml` is committed derived data (aggregate curve points only, no
player data) generated by `poc/build_calibration.py`.

### Things plan 3 must know

- **TWO numbers render, not one.** `_dollars` (MY$) is worth against replacement;
  `_est_price` (EST$) is what the room will pay. Both go on the board — the gap between
  them is the edge. Also on each record: `_season_points`, `_vorp`. `_est_price` is
  absent when the run had no `--prices`, so plan 3 must render it blank, never $0.
- **`_spread_<stat>` and `_n_sources` are NOT populated yet.** Only `consensus.merge`
  writes them and nothing calls it — see the wiring gap below. The CLI now writes an
  **empty string**, not `0.0`, for those columns so a zero can never be mistaken for a
  measurement. Plan 3 must handle empty.
- **Kickers and defenses are now priced flat at $1, closing the earlier open question.**
  21 real 2025 prices back this: K n=9 ranged $1–$3 (seven of nine at exactly $1); DST
  n=12 ranged $1–$3. Their projected point spreads are real but not actionable, and the
  league already prices them as fungible $1 fillers, so the model now matches the market
  instead of paying one of them ~$20. Configured via `flat_priced_pools` in
  `leagues/sffl/2026.yaml`; validated at load time in `src/sffl/league.py`. No K or DST
  appears in the top 25 by dollar value anymore. On today's archived extract the top 25
  is 6 RB, 3 TE, 3 TQB, 13 WR — re-measure against whatever extract is live when this is
  read, since the position mix will shift as projections refresh.
- **Flat-pricing K/DST also silences the documented DST sack-zeroing limitation**
  (`src/sffl/pool.py:23-35` — season-averaging zeroes every defense's sack points) **for
  pricing purposes.** DST dollars no longer depend on DST points at all, which is fine for
  the auction but means the per-pool fit table can never again surface that failure. If
  the DST model itself is ever revisited, don't look to the fit table for evidence either
  way.

### Known gaps carried forward

1. **`consensus.py` is written, tested, and wired to nothing.** The `value` command reads
   one extract. Merging Draft Sharks + Footballguys into a consensus with the spread
   preserved is the single biggest remaining edge and is not yet reachable from the CLI.
2. **The calibration curves rest on 48 players** (811 player-weeks) - **corrected
   2026-08-30 to 46 players / 777 player-weeks for the three interpolated stats
   (`def_pa`, `def_ya`, `pass_yds`); the four isotonic stats rest on the full
   127 players / 2339 player-weeks. See the dedup note near the top of this file.
   `calibration/2025.yaml`'s own header comment is CURRENT and records both regimes.**
   **This is settled —
   widening it was tried and measured worse; see TODO B — ANSWERED.** `expected_points`
   still clamps silently outside the observed range. The remaining improvement is a
   *fitted* curve, not more points.
3. Sacks are still uncorrected (see Open questions).

### Plan 3 — decisions Jeff settled on 2026-08-04

1. **Columns.** Derive `Tier` and `AVG PTS` from data already modelled. `AVG PTS` is
   `_season_points / games`. `Tier` comes from natural breaks in `_dollars` within each
   position group — the gaps between clusters are the useful thing at the table ("if I
   miss him, the next one is $8 cheaper"). The 2022 sheet ran tiers 1-6; match that depth
   unless the breaks say otherwise.
2. **Bye weeks — SOLVED.** Neither vendor has them: verified against the Draft Sharks
   header and all 61 Footballguys columns. Now in `leagues/nfl-byes-2026.yaml`, keyed by
   canonical team code, two independent sources agreeing on all 32. **Jeff should
   spot-check it before the auction** — it is the only file here sourced from outside the
   pipeline. Note the file quotes its keys deliberately: unquoted `NO` parses as boolean
   false under YAML 1.1 and silently dropped New Orleans on the first pass.
3. **THEIR$ — DROP IT.** Decided. It was FantasyPros' `VALUES` column, read at
   `poc/render_poc.py:123` from `~/Library/Mobile Documents/com~apple~CloudDocs/Fantasy
   Football/cheatsheet (3).csv`, rendered at `:207`/`:237`, and populated for K/DST only
   (Draft Sharks rows set `"their": None` at `:75` because that vendor's auction column is
   broken). Jeff's reason for dropping it is the important part and generalises: **those
   numbers are not customised to this league** — they assume a ~$200 cap, so FantasyPros
   prices Ja'Marr Chase at $62 when $43 is the highest price this league has ever paid.
   An uncalibrated vendor number is not defendable at the table. Do not reintroduce it
   from another vendor without calibrating to this league's capital first.
4. **RB / WR floors — DONE**, merged (the second floor was WR/TE until 2026-11-26; CBS
   requires a WR, and the floors now come from the YAML `lineup`). Both are hard lineup requirements and are now
   enforced in `replacement_levels`. **No dollar values changed:** the natural top 60 flex
   is 19 RB and 41 WR/TE against floors of 12 and 12, so the floors do not bind on this
   extract. It is a guard for a future one.

   Worth recording so nobody re-derives it: forcing a floor can only **raise** the flex
   replacement level, never lower it. A floored-in player displaces a higher-ranked one,
   so the best *excluded* player improves. An early draft of the brief asserted the
   opposite and was provably wrong.

### RESOLVED — MY$ / EST$, the two-column board (2026-08-04)

Jeff chose option C below. `_dollars` (MY$) keeps its meaning: worth against
replacement. `_est_price` (EST$) is what the room will actually charge, fitted from
this league's own prices in `src/sffl/market.py`, and it occupies the column THEIR$
vacated. **The gap between the two columns is the edge.**

Fitted curve: `price = 2.248 * value^0.551`, from **130** observations — K and DST are
excluded from the fit because their `_dollars` is $1 by policy, not by model, so they
were 24 points at `x = log(1) = 0` anchoring the intercept. Excluding them measured
better or equal in **all six** bands.

| model band | MY$ bias | EST$ bias |
|---|---|---|
| $30+ | +$13.2 | **+$0.2** |
| $20-30 | +$7.4 | +$4.3 |
| $10-20 | +$0.5 | +$1.1 |
| $5-10 | -$4.2 | -$1.6 |
| $2-5 | -$4.3 | -$1.2 |
| $1-2 | -$2.6 | -$1.1 |

**EST$ is a floor at the very top, not a point estimate.** The fit is concave, so it
compresses range; the $30+ band average is excellent while the single most expensive
player still runs above the estimate. Top EST$ is $32.27 against a $43 record high.
Budget above EST$ for your number-one target. This caveat is in `market.py`'s docstring
and on the printed board header — **plan 3 must carry it onto the PDF**, because the
person bidding reads the board, not the module.

Correcting the tail is **cheap and deferred, not unaffordable**: weighting the four
existing closed-form sums (~4 lines) measured Pareto-better at both ends
(`b` 0.551 → 0.653; MAE on paid ≥ $25 $13.42 → $12.34 AND on paid ≤ $3 $3.96 → $3.50).
Not adopted three weeks out on in-sample single-year evidence. Revisit with 2026 prices.

### FOLLOW-UP — licensed values in two tracked fixtures

**DONE 2026-08-18.** `tests/fixtures/draftsharks_sample.csv` and
`draftsharks_value_sample.csv` carried verbatim Draft Sharks projections, committed since
`99936ed` (`55d5d49` before the 2026-10-19 rewrite, which replaced those versions
too) in a PUBLIC repo. Both now hold invented round numbers matching the
already-cleaned `draftsharks_market_fit_sample.csv`, as does the copy of the fixture
quoted in `docs/superpowers/plans/2026-08-03-scoring-and-ingest.md`.

**Player NAMES were kept deliberately** — they are public fact, not vendor output, and
`test_cli_value` needs Ja'Marr Chase to join a real price from the tracked roster file.
Only the figures were licensed, and only the figures are gone.

DST sacks are 35 over 17 games (2.06/gm), still under the 3-sack threshold, so
`test_known_limitation_season_path_zeroes_all_dst_sacks` keeps exercising the limitation
it documents. Verified the production board is byte-identical before and after
(md5 `d7b6dfe0`), because fixtures touch no production path.

**Still outstanding, and a different question:** `tests/test_scoring.py:88` carries a
golden file of real CBS weekly stat lines (Eagles DST 2025 wks 13-17). That is the ground
truth validating the scoring engine, not vendor output, and `data/weekly/` is gitignored
for the same class of data. Decide whether the golden file belongs in the repo — do NOT
"clean" it casually: the engine's validation rests on it.

### Original finding — the model's top end is hotter than this league has ever paid

Found 2026-08-04 while checking Jeff's remark that "$47 or $48 would be a record high."
He is right, and it is measurable. Highest price ever paid in this league: **$43**
(Ja'Marr Chase, 2025). The model's top three are $54.2, $53.7, $47.0.

Bias against the 154 matched 2025 prices, by model dollar band:

| model band | n | model avg | actually paid | bias |
|---|---|---|---|---|
| $30+ | 13 | $40.1 | $26.9 | **+$13.2** |
| $20-30 | 10 | $22.9 | $15.5 | +$7.4 |
| $10-20 | 19 | $14.7 | $14.3 | +$0.5 |
| $5-10 | 7 | $8.8 | $13.0 | -$4.2 |
| $2-5 | 13 | $3.5 | $7.8 | -$4.3 |
| $1-2 | 92 | $1.0 | $3.6 | -$2.6 |

Monotonic and systematic. The board still totals exactly $1,320 — the total is right, the
**distribution is too steep**. This is the whole of the $11.24 top10_mae. Cause is
structural, not a bug: linear VORP-to-dollars assumes points are fungible currency, but a
real auction is budget-constrained (nobody spends $54 and still fills 13 spots) and needs
to fill every roster spot, so the top compresses and the $1 tail is bid up.

**Design question to settle before plan 3 renders anything**, because it decides what the
column means:

- **A — MY$ = what it will cost.** Calibrate to observed prices. Best for budgeting.
- **B — MY$ = what he is worth to me.** Leave it. The board then says "Nacua is worth $54,
  he will go for $43, bid." Best for finding edges. This is what it does today.
- **C — both.** Keep MY$ as value, add EST$ calibrated to this league.

Recommendation is **C, using the column THEIR$ just vacated** — swap an uncalibrated
vendor guess for a league-calibrated price prediction fitted on 154 real prices. Same page
width, far better column. Fit a monotone transform from model dollars to observed price
and renormalise so the board still sums to `total_capital()`.

This is a value-engine change, so like the lineup floors it lands **before** the renderers.

### Still blocking plan 3

**Excel target is now known.** Jeff supplied the 2022 workbook, preserved (gitignored) at
`data/extracts/_templates/stripes-2022-rankings-template.xlsx`. Requirement: **prints on
2 letter sheets, back to back.** Measured format:

| | |
|---|---|
| One sheet, landscape letter, 97% scale, gridlines off | |
| Three 6-column groups: `A-F`, `H-M`, `O-T`, separated by 0.9-wide spacers `G`, `N` | |
| Calibri 8pt throughout, bold headers, conditional formatting drives tier shading | |
| Widths: rank 2.8, name 11.6, Team/Bye 5.1, pos 3.8, tier 3.8, pts 3.5 | |
| 118 rows. OVERALL spans groups 1+2 (ranks 1-116, rows 1-59); position blocks stack below and fill group 3 | |
| 2022 columns were `Rank, Name, Team/Bye, Pos, Tier, AVG PTS` — the QB block alone had a `$` column | |

- **Confirm the THEIR$ recommendation** above (drop it, widen PAID). One-line answer.
- **`reportlab` and `openpyxl` are not installed in `.venv/`**, and there is no
  `requirements.txt`. `poc/render_poc.py` cannot run today. Installing them is the first
  task of plan 3; pin a `requirements.txt` at the same time, since the repo has no
  dependency manifest and the 08-23 refresh must not surprise anyone.
- **`poc/render_poc.py` still carries its own `load_ds`, `load_fp_kdst` and `value_pool`.**
  Plan 3 replaces all three with the real engine — `build_pool`, `score_season_calibrated`,
  `replacement_levels`, `assign_vorp`, `assign_dollars` — and keeps only the `Sheet` class,
  which is the settled, iPad-reviewed layout. The poc's own valuation is now obsolete and
  must not be carried forward: it predates flat-priced K/DST, the TQB/DST price joins, and
  the calibration curves.

## SILENT AUCTION — mechanic and data (confirmed with Jeff 2026-08-04)

**`data/league/silent-auction-bids.csv` is tracked and holds 5 complete years, 60 rows.**
Columns: `year, rank, franchise, bid, bump, cap_cost, player, note`.

**Mechanic:** sealed bid, floor **$26**. Bids ranked; you pay your own bid; you pick a
player in bid order, highest first. That order also governs nomination for the rest of the
draft. Ties are broken by a sealed **bump**, charged only if it wins the tie (matches
`bump_charged_only_on_winning_tie` in the league YAML).

**A sub-$26 bid is DISCARDED and the team forfeits its silent pick.** Hard constraint with
teeth — the planner must never suggest less.

**Jeff does not know whether finishing first buys a real advantage beyond the silent round.**
Do not assume it does. Present the order consequence factually and let him weigh it.

**Jeff wants the tradeoff shown, not a recommendation.** A table of candidate bids with what
each likely wins and what it leaves.

**TWO tie numbers, ruled 2026-08-05 — do not collapse them back into one.** `TIE2+`
(`field_tie_rate_at`) is the share of years two or more franchises tied EACH OTHER at a bid;
`TIE1+` (`join_tie_rate_at`) is the share of years at least ONE was already there, which is
what a bidder joining that number is exposed to. The second is never smaller and is much
larger where it matters: $30 is 40% against **100%**, and $33/$35/$38/$39 are all 20%
against **80%**. Both print on the management page and in `sffl plan`, and both go
`no data` — never `0%` — at $28, $29 and $36, which nobody has ever bid.

Empirical rank -> bid, all five years:

| rank | 2021 | 2022 | 2023 | 2024 | 2025 |
|---|---|---|---|---|---|
| 1 | 44 | 45 | 39 | 41 | 43 |
| 2 | 41 | 42 | 39 | 41 | 40 |
| 3 | 40 | 39 | 39 | 40 | 40 |
| 4 | 40 | 38 | 39 | 39 | 39 |
| 5 | 38 | 38 | 38 | 35 | 38 |
| 6 | 37 | 35 | 35 | 34 | 37 |
| 7 | 35 | 33 | 33 | 33 | 33 |
| 8 | 35 | 30 | 31 | 31 | 33 |
| 9 | 32 | 30 | 30 | 31 | 30 |
| 10 | 30 | 27 | 30 | 30 | 27 |
| 11 | 26 | 26 | 26 | 26 | 26 |
| 12 | 26 | 26 | 26 | 26 | 26 |

Total spent is stable at **$412-432** of the league's $1,320 — roughly a third of all capital
goes in round one. Ranks 11-12 tie at the floor every single year, so the bump decides them.

### THIS CHANGES HOW TO READ EST$ AT THE TOP

**The top 12 prices in `auction-rosters-2025.csv` ARE the silent auction results.** Verified
by matching `cap_cost` exactly: Bijan $41, Henry $39, Barkley $38, Lamb $37, McCaffrey $34,
Jeanty $33, Jefferson $30, St. Brown $27, Nabers $27, Collins $26.

So the market curve `price = 2.248 * value^0.551` was fitted on data whose top end is
**sealed-bid prices, not open-auction prices** — formed by a $26 floor, competition for pick
order rather than for the player, and first-price sealed bidding that induces shading.

Consequences:
1. **EST$ at the top is more trustworthy than the earlier "it under-predicts the $43 record"
   note suggested** — the top players genuinely ARE bought in the silent auction, so EST$
   approximates what you must bid there.
2. **The tail compression is substantially the MECHANISM, not just curve concavity.** The
   twelve best players span only $26-$43 because the floor compresses from below and sealed
   bidding from above.
3. **Plan 4 should quote the empirical rank->bid table above, not infer from the curve.**

## TODO B — ANSWERED 2026-08-18. More weekly data does NOT improve the curves.

**Do not redo this. Do not "finish widening the collection."** It was finished, measured,
and rejected on the evidence.

The collection was widened to the spec's ~120-player target: 1,428 rows scraped from CBS
for 84 more players (WR/TE/DST/TQB) on top of the 30 RBs, giving 2,239 player-weeks across
120 players. **Corrected 2026-08-30 — these four figures were never re-derived after the
duplicate-entity fix, and none of them survives it.** Measured through `load_weekly`
today, the held-back files hold **92 distinct players / 1,562 rows** (the "1,428" was
84 × 17 assumed, not counted), and the full dataset — build set plus held-back, deduped —
is **127 players / 2,339 player-weeks**, not 120/2,239. The 2,239 figure was the old
build-set 811 plus the assumed 1,428. The verdict below is unaffected: it turns on the
held-out comparison, not on these counts. The curves got far denser — `rush_yds` 13 → 77 points, `rec_yds` 9 → 61,
`def_pa` 3 → 19, `pass_yds` 4 → 31.

**They also got worse.** Held out on players *no* candidate curve had been built from, the
18-player curve beat the widened curve on **6 of 7 banded stats** (mean abs error):

| stat | n | naive band | 18-player | widened |
|---|---|---|---|---|
| rush_yds | 289 | 0.181 | **0.074** | 0.085 |
| rec_yds | 205 | 0.137 | **0.053** | 0.072 |
| rec_ct | 205 | 0.264 | **0.075** | 0.101 |
| pass_yds | 84 | 0.443 | **0.150** | 0.173 |
| pass_cmp | 84 | 0.361 | 0.144 | **0.107** |
| def_pa | 53 | 0.716 | **0.120** | 0.143 |
| def_ya | 53 | 0.495 | **0.106** | 0.155 |

The price fit agreed: top10_mae **$11.22** (48-player) < $11.24 (18) < $11.32 (120), and
TQB mae degraded $8.98 → $9.95.

**Why, and this is the part worth keeping:** each curve point is *one player's whole noisy
season*, not one observation. Adding points lets the piecewise-linear interpolation chase
individual players' variance instead of the underlying mean-to-points relationship. More
data would help a *fitted* curve; it hurts a *interpolated* one. Smoothing and
usage-filtering (floors of 0/2/4 fpg) were both tried and neither recovered it.

**Shipped: 48 players, 811 player-weeks** — the 18 seed plus 30 stratified RBs. Best on
BOTH accuracy (0.683 vs 0.693 held out) and price fit. `calibration/2025.yaml`'s header
comment records this and a test pins it. **Corrected 2026-08-30: the real count is 46
players / 777 player-weeks — RB.csv carried a duplicate-entity pair (TreVeyon
Henderson, Kyle Monangai); see the dedup note near the top of this file. The shipped
curve itself is unaffected; only the header comment (left unregenerated) and this
count are stale.**

The 84 extra players' rows are kept at `data/weekly/2025/_held_back/` (gitignored) with a
README repeating this reasoning. They are real and expensive to re-collect. **The right way
to use them is a fitted/regularised curve rather than raw interpolation — a genuine
follow-up, and a good one, but not an auction-week change.**

## THE FOLLOW-UP RAN — isotonic curves ADOPTED for 5 stats, later revised to 4 (2026-08-30)

**REVISED 2026-08-30 (commit `6bdc5c3`): `pass_yds` was REMOVED from the isotonic bundle
after re-measurement on de-duplicated data showed it losing to the baseline under
`predict_weekly` (0.1572 vs 0.1520). The section below is left as the historical record of
the ORIGINAL five-stat adoption; wherever it describes what is currently shipped (the stat
list, the `market/2026.yaml` coefficients, the "shipped curve is unaffected" claim, the test
count), read the correction in the isotonic-adoption checklist item above instead — this
section's numbers for those are stale.**

**DONE.** The follow-up TODO B predicted ("a fitted/regularised curve rather than raw
interpolation") was built, measured through three pre-registered gates, and adopted. Full
history: `docs/superpowers/specs/2026-08-30-curve-adoption-third-measurement.md` (the gate
that cleared) and `.superpowers/sdd/2026-08-30-regularised-calibration-curves/` (all five
task reports). Do not re-run this experiment; read the record instead.

**What changed.** `calibrate.build_curves_isotonic` (monotone/PAVA fit, already in
`src/sffl/calibrate.py` and untouched by this adoption) replaces `build_curves`
(interpolation) for exactly five stats **— as adopted on 2026-08-30; `pass_yds` was
withdrawn later that same day (commit `6bdc5c3`), so the shipped count is FOUR. The list
immediately below is the ORIGINAL five, kept as the record of what was adopted; it is not
what ships** — built on the FULL dataset — the original 48-player
build set plus this held-back data folded in (132 distinct players, 2,424 player-weeks -
**corrected 2026-08-30 to 127/2339**, three held-back files carried a duplicate entity
each; see the dedup note near the top of this file):

    pass_cmp, pass_yds, rec_ct, rec_yds, rush_yds

**`def_pa` and `def_ya` are explicitly NOT adopted** and remain `build_curves` on the
build-set-only 48/811 (**corrected 2026-08-30 to 46/777**). Two independent, binding
reasons — do not revisit this "for
consistency" without a new gate:
1. DST sits in `flat_priced_pools`, so its curve never reaches `_dollars` — structurally
   inert on the auction board.
2. The weekly (in-season, `sffl week`) path where a DST curve DOES matter was never covered
   by any pre-registered gate in this experiment. **RESOLVED 2026-08-30 (commit `a27a452`):**
   a pre-registered gate (`docs/superpowers/specs/2026-08-30-def-curve-weekly-gate.md`) was
   run — **underpowered at n=21, keep the baseline.** No candidate cleared the pre-registered
   +0.15 Spearman margin on both k=5 and leave-one-out; this is underpowered evidence, not a
   finding that the candidates are worse.

**Pooled residual estimation (`build_curves_pooled`) was tried and eliminated** — it failed
the bundle gate outright (`top10_cost` change of -0.05, i.e. no improvement) and does not
return as a candidate.

**Measured effect on the real 2026 board**, policy held at `starter` throughout:

| | shipped (interpolated) | isotonic bundle (adopted) | Δ |
|---|---:|---:|---:|
| `top10_cost` | 15.1681 | 12.5436 | **-2.6244 (-17%)** |
| `mae` | 4.3392 | 4.4758 | +0.1366 (within the ≤0.25 guard) |
| `top10_bias` | +5.1042 | +3.7312 | shrinks toward zero, same sign — no flip |

Leave-one-out over the top-10 priced players, corrected framing (an earlier draft of this
result claimed "10 of 10 replicates improve" — that overstated it): three of the ten
replicates (dropping Jonathan Taylor, dropping BUF, or the resulting promotion of Saquon
Barkley into the top ten) reproduce a `top10_cost` figure IDENTICAL to the no-drop case for
BOTH curve sets — a real identity of the metric (both players and their replacement sit on
the same side of the pricing bias), not evidence of ten independent perturbations. **The
honest count is 7 of 7 genuine perturbations improved, by +2.04 to +2.50, against a full
effect of +2.62** — the gain does not concentrate in one or two players.

**Files changed to adopt this:**
- `poc/build_calibration.py` — now the single source of truth, per-stat: `build_curves_isotonic`
  on build-set + held-back for the five stats above, `build_curves` on the build set only for
  `def_pa`/`def_ya`. Re-running it reproduces the committed files byte-for-byte (re-verified
  2026-08-30). **Superseded 2026-08-30 by commit `6bdc5c3`: it is now isotonic for FOUR
  stats and `build_curves` for THREE — `pass_yds` moved to the interpolated side.**
- `calibration/2025.yaml` — regenerated. `def_pa`/`def_ya` are byte-identical to the prior
  shipped file (verified); the other five changed as measured above. **Superseded
  2026-08-30 (`6bdc5c3`): `pass_yds` was regenerated back to its pre-adoption interpolated
  curve, so three stats — `def_pa`, `def_ya`, `pass_yds` — are byte-identical to the
  pre-adoption file and four changed.**
- `calibration/2025.provenance.yaml` — NEW, sibling file. `calibrate.load_curves` crashes on
  any key whose value is not a list of (mean, expected) pairs, so provenance cannot live
  inside `calibration/2025.yaml` itself. Records per-stat method, dataset, player count,
  anchor count. `tests/test_calibrate.py::test_every_curve_stat_has_provenance_and_vice_versa`
  keeps the two files from drifting apart.
- `market/2026.yaml` — refit with `sffl fit-market --force` against the same evidence
  (same extract, same prices, same league profile) recorded in its own `evidence` block,
  since the curves it depends on changed. **HISTORICAL — NOT WHAT IS COMMITTED. These are
  the five-stat bundle's coefficients, superseded the same day; the committed values are
  quoted at the end of this bullet.** New curve at the time:
  `a=2.0482551357513357, b=0.6459690793595126` (was `a=2.0115481304265863,
  b=0.6620227660597623`). New `diagnostics`: `mae=4.4758, top10_mae=8.8124,
  top10_bias=3.7312` (was `mae=4.3392, top10_mae=10.0638, top10_bias=5.1042`).
  **SUPERSEDED 2026-08-30 (commit `6bdc5c3`, `pass_yds` reverted): the COMMITTED
  `market/2026.yaml` today is the four-stat refit, `a=2.028495994199789,
  b=0.6511171620237226`, `mae=4.4154, top10_bias=4.1025` — the numbers just above are
  historical, not what is currently shipped.**
- `tests/test_market_model.py::test_the_committed_2026_artifact_is_pinned` — updated to the
  new coefficients (a deliberate refit, not drift — see the test's own comment).
- `tests/test_calibrate_eval.py::test_the_harness_reproduces_the_shipped_curves` — updated:
  it used to assume one dataset/one method for every stat, which the shipped file no longer
  follows: it now rebuilds each stat with whichever method/dataset actually produced it.
- `src/sffl/render/intel.py` — the "Curves" disclosure item on the printed `Key & Intel`
  sheet said "widening it further was tried and measured WORSE" for every stat, which is now
  false for five of seven. Rewritten to describe the two-regime split; constants renamed
  `CALIBRATION_PLAYERS_ISOTONIC`/`_INTERPOLATED` (was one pair, `CALIBRATION_PLAYERS`/
  `CALIBRATION_PLAYER_WEEKS`). `tests/test_render_intel.py`'s provenance-drift test updated
  to match (two regimes, two regex matches, not one).
- `data/weekly/2025/_held_back/README.md` — amended (not rewritten): the original finding is
  marked TRUE FOR INTERPOLATION and superseded for these five stats by the isotonic result
  above, with a pointer back to the full experiment record. **Superseded 2026-08-30
  (`6bdc5c3`): four stats, not five — that README carries its own dated
  `REVISION 2026-08-30` block recording the `pass_yds` withdrawal.**

**Full test suite: 654 passed** (was 653 — one added, `test_every_curve_stat_has_
provenance_and_vice_versa`). **Stale as of 2026-08-30: the current full suite (after the
`pass_yds` revert, the duplicate-entity fix, and full position coverage, and the all-13 roster board) is **909 passed**,
measured by `./.venv/bin/pytest -q` on `position-coverage` on 2026-08-30. (This line read
"770 passed" until the docs audit later that day: 770 predated the final review round's
three tests, which took it to 773, and the audit itself added the eight in
`tests/test_docs_match_artifacts.py`. The count is now asserted mechanically against the
run — see the machine-checked block at the top of this file.) See the isotonic-adoption
checklist item above and the top of this file.**

### Also found while checking the new data — a real scoring gap

An integrity check over all 2,239 rows (the pre-dedup count as it stood on 2026-08-18; the
deduped figure is 2,339 — see the correction in TODO B above) found exactly
**2 over-scoring rows** (Cooper Kupp
wk7, Chris Olave wk4), both off by exactly **−1**. Cause: **the league penalises a lost
fumble ~−1, and `leagues/sffl/2026.yaml` has no offensive fumble term at all.**

Real, but low urgency: fumbles touch no banded stat, so no curve and no price moves. It is
a small negative on a handful of players. Fix it with the 2026 rules pass, not this week.
**Note this is a league-YAML gap, NOT a `scoring.py` bug** — the engine stays untouched.

## Open questions

1. `rush_yds 250+` is the one unproven band — no 2025 game reached it (season high 244).
   Unprovable for now, not wrong.
2. Sacks are not corrected by the calibration curves; they use a threshold rule rather
   than a band table, so a defense averaging 2.5 sacks per game still scores zero across
   a season. Pinned by a characterization test. Needs a threshold-aware curve.
3. Which subscription to buy. Draft Sharks and Footballguys both export per-stat
   projections and are already ingested. See `docs/research/2026-service-evaluation.md`.
4. **TQB is the worst-fitting pool. ANSWERED 2026-12-16** ("TEAM QB DOLLARS" at the top).
   The text here once blamed rushing-QB averaging under the 50-yard band and
   year-over-year turnover, on the mismatched 2025-prices fit ($8.98). Both are gone: the
   fit is year-matched now, and on the 2026 game logs the calibrated scoring does not
   under-score rushing units (the bias is real only in `score_season`, which the board
   doesn't use). What remains: MY$ spreads Team QB wider than the room pays, and the room
   orders the units differently from the board. No out-of-sample rule beat MY$ and EST$,
   so the Key & Intel caveat stays, and the market model now carries it to the 2027 board.
5. **The fixture cannot witness an in-season page.** `tests/fixtures/cbs_weekly_rbwrte.txt`
   was captured 12 days before kickoff, in a week with no byes, no injury designations,
   and no rows owned by other managers. Verified on the real parser: a manager's 2-letter
   team abbreviation, or one with lowercase/digits, fails the `avail` regex and the whole
   page is REFUSED; an injury tag between position and bullet ("Nick Chubb RB Q • CLE")
   also refuses the page; a tag after the name silently renames the player ("Nick Chubb
   Q"); a bye row parses only if it still totals 17 tokens. Failing loudly is the right
   behavior — but the first bye week is exactly when this tool is most needed, and
   nothing today warns that the regex may need widening on first live use.
6. **`--week` is required but inert.** `cbs_weekly.parse(path, group, week, ...)` accepts
   `week` and never reads it in the function body; nothing stores it on the returned
   `PlayerProjection`, echoes it, or validates it against the page, and nothing reads the
   page's "REPORT UPDATED AS OF" stamp that the spec names as the staleness signal.
   Saving week 3's page and running `sffl week --week 4 ...` exits 0 with no warning.
   **FIXED 2026-08-31.** `parse` now records `week` and the opponent on every
   `PlayerProjection`, `cbs_weekly.read_report_stamp` reads the page's own
   "REPORT UPDATED AS OF" line, and `sffl alert` runs two independent checks:
   cross-page opponent agreement (a mixed-week pair disagrees on ~every shared
   team — measured 32/32, against a 2/32 noise floor from a real CBS TQB-page
   OPP defect, hence the ratio threshold `WEEK_MISMATCH_RATIO`) and page
   freshness against `STALE_PROJECTIONS_HOURS`. Both warn at the TOP of the
   digest and make the exit code non-zero; neither refuses to send, because an
   unattended job that produces nothing before kickoff is worse than one that
   flags its own inputs.

7. **`--waivers` names the drop. DONE 2026-08-31.** `lineup.best_add_drop`
   picks the cheapest release and the waiver board prints a DROP column.
   **Measured, and NOT what was assumed:** the drop is FREE at this league's
   geometry — 8 lineup slots against a 13-man roster always leave spare
   non-starters, so `net == delta` exactly (3000 randomised rosters: 3000
   equal, 0 different, pinned by
   `test_the_drop_is_free_at_this_league_s_roster_size`). An earlier draft of
   that function claimed `delta` overstated the gain; it does not. The value
   is naming the release, not correcting the number.

8. **`_held_back/DST.full.csv` carries the Vikings' season twice, and the dedup keeps
   the wrong id.** Their real CBS id is `1916`; the other 17 rows are a pasted copy
   under `1918`, which CBS's own page says is the **Giants**. `load_weekly` keeps
   whichever id appears first in the file, and `1918` does, so the loaded data carries
   Vikings stats under the Giants' id. Harmless where it sits (the id only drives
   fold-splitting), but appending real Giants rows under `1918` would put two different
   stat lines under one id that the dedup cannot collapse - the fit/holdout leak again.
   **Open: delete the 17 `1918` rows, pending Jeff's OK.** The file is licensed and
   gitignored, and the sandbox blocked the edit; `data/weekly/2025/_reconstructed/
   README.md` documents the defect.

## OUTSIDE RANKINGS — the standing rule (reaffirmed 2026-08-19)

**Do not adopt an outside ranking or projection as a validating source unless it is
calibrated to THIS league's scoring.** This is the THEIR$ ruling generalised, and it keeps
coming up because outside sources are easy to find and feel like confirmation.

Worked example, the CBS/SportsLine "2026 busts" article Jeff raised on 08-19
(`cbssports.com/.../fantasy-football-rankings-2026-busts-by-model-that-projected-terry-
mclaurins-tough-season/`). Why it was DECLINED as validation:

1. **It is PPR.** This league bands receptions (7-8 catches = a flat 3 points) and does not
   pay per catch, and its TDs are not symmetric across positions. A PPR ranking cannot
   confirm or refute a banded-scoring valuation.
2. **It quotes ADP** — snake pick order — not auction dollars against a $1,320 cap.
   Different currency, and this league's round one is a sealed bid on top of that.
3. **No point totals and no dollar values are published**, so there is nothing to compare
   numerically even if the scoring matched.
4. **n=3 named players.**
5. **Its track record is a hand-picked list of hits with no denominator** (McLaurin 2025,
   A.J. Brown 2020, Jonathan Taylor 2021). This board quotes mae against 154 real prices.

**Directional agreement is not validation.** It happened to agree on 3 of 4 here — Nabers
outside the top 15 (board: WR20), Smith over Nabers (board: WR19 over WR20), Collins over
Nabers (board: WR10) — and disagreed on James Cook (their RB10, board RB4). Agreeing on a
few names using an incompatible yardstick tells you nothing about the model.

**What outside coverage IS good for: news, not numbers.** Injury, suspension and
depth-chart items are exactly what the board cannot know — that is the `Snapshot` item on
`Key & Intel`. Read it for events; never for values.

**Firecrawl's "Alexandria" fantasy tool — passed on, 2026-10-07** (the session's verdict
after Jeff asked for research; he did not reply). It is a points-and-rankings layer, not
a stat-line feed: three of its six sources publish rankings only, its per-player endpoint
hands back finished PPR/half/standard points (formats this league doesn't use), and its
board was a week stale. Only FFToday (staff weekly projections) and StartWho (sportsbook
props) might carry raw stat lines.

**Optional, not started: FFToday directly as a second weekly source**, to flag
low-confidence start/sit calls by how far the two sources disagree. Only worth building
if close calls are costing points. Under the rule above it must be validated against
real results before it touches a lineup, and its data stays gitignored like the other
vendor extracts.

## NEXT UP — the 2026 prices are the first OUT-OF-SAMPLE test

Jeff is collecting the real 2026 auction prices (2026-08-27). **This is the most valuable
data this project can receive**, and it is worth being clear why: every number the model
currently reports was fitted on 2025 prices and measured against those same 2025 prices.
It is all in-sample. 2026 prices are a genuine holdout — the first honest answer to
whether any of this works.

**Capture format** — as `data/league/auction-rosters-2026.csv` has it:
`franchise,pick_order,player_as_written,price,season`, 156 rows (12 franchises x 13
spots). The `season` column is required: `fit-market` checks it against `--year`, and
without it the prices' season can only be taken on trust from the TQB map. (The 2025 file
predates the column; this line said "same as 2025, four columns" until 2026-10-19.)

**Write `player_as_written` EXACTLY as the roster sheet shows it. Do not clean it up.**
The 2025 sheet wrote `PHILLY D`, `JAMAAR CHASE` (a typo), and Team QB units under their
starting quarterback's name. Those raw forms are what drove `identity/aliases.yaml` and
`identity/tqb-2025-starters.yaml` and took price joins from 108 to 154. Hand-normalising
them silently destroys the evidence about what still needs an alias.

Also extend `data/league/silent-auction-bids.csv` (`year,rank,franchise,bid,bump,cap_cost,
player,note`) with 2026 - six years of bid history instead of five.

### What the comparison actually tests, in priority order

1. **Is EST$ any good out of sample?** The headline question. `price = a * value^b` was
   fitted on 130 non-flat 2025 observations. Scoring 2026 prices against the CURRENT curve
   — before refitting — is the only clean measurement this project will ever get. Do that
   FIRST and record it, because once the curve is refitted on both years the holdout is
   gone forever.
2. **Was the +$13.9 top-end bias structural or a 2025 artifact?** The reasoning said it is
   structural: linear VORP-to-dollars assumes fungible currency while a real auction is
   budget-constrained and must fill every spot. If 2026 shows the same monotone pattern,
   that is confirmed on independent data. If it does not, the explanation was a
   just-so story fitted to one year.
3. **The deferred tail reweighting** (NEXT.md line ~433). Weighting the four closed-form
   sums measured Pareto-better on 2025 (`b` 0.551 -> 0.653, better at BOTH ends) and was
   not adopted on in-sample single-year evidence. 2026 is the evidence it was waiting for.
4. **starter vs draftable replacement policy.** The current rule says do not re-litigate
   without new price data. This is new price data. Re-run `choose_policy` on both years.
5. **TQB**, the worst-fitting pool at mae $8.70. Its residuals were structured (rushing-QB
   franchises under-priced, pocket-passers over). A second year says whether that shape
   repeats or was noise.

**Doubles the price base: 154 joined observations -> ~310.** Every fit in the project gets
better, and `MIN_OBSERVATIONS = 8` stops being anywhere near binding.

### Jeff's own 2026 roster, for reference when the prices land

Won the silent auction outright at **$42, bump $0** (rank 1; winning top bids over five
years were $44/$45/$39/$41/$43, median $43). Surrogate took **Ja'Marr Chase** over Nacua -
both carried unpriced injury risk the board could not see (Nacua injury/suspension talk
Draft Sharks had NOT priced; Chase hyperextended a knee in practice 08-25, two days after
the board was built).

QB LAC + SF · RB Skattebo, Stevenson, Henderson, Dowdle · WR/TE Chase, McConkey, Bowers,
Jameson Williams, Sutton · K McPherson · D Patriots.

$118 of board value against a $110 cap. Chase ($55.4) and Bowers ($24.9) are 68% of it.
**The RB room is entirely at or below replacement** (best is Skattebo at 65 projected
points against a 64.5 FLEX replacement), which the 1-RB lineup floor forces into the
starting lineup every week. Worth checking in-season whether that cost what the model
implies - it is a live test of the flex/replacement machinery.

## 2026 PRICES — THE HOLDOUT RESULT (measured 2026-08-27). READ THIS.

The 2026 auction happened and the real prices are in
`data/league/auction-rosters-2026.csv` (156 rows, 12 franchises x 13). **Scored against
the curve fitted on 2025 BEFORE any refit** - this is the one clean out-of-sample
measurement this project will ever get, and it is now spent.

**156 of 156 prices join the board**, up from 154 of 156 in 2025, after 29 new aliases and
a season-matched `identity/tqb-2026-starters.yaml`.

| | mae | rmse | bias |
|---|---|---|---|
| **EST$** | **$3.94** | **$5.65** | +$0.03 |
| MY$ | $4.34 | $7.01 | +$0.06 |

| band | n | EST$ mae | EST$ bias | MY$ mae | MY$ bias |
|---|---|---|---|---|---|
| $26+ (round one) | 16 | $8.74 | **-$8.74** | $9.78 | **-$0.25** |
| $10-25 | 28 | $5.50 | -$0.90 | $8.23 | +$0.18 |
| $4-9 | 40 | $3.62 | +$0.62 | $4.49 | -$1.31 |
| $1-3 | 72 | $2.45 | +$2.01 | **$1.53** | +$0.84 |

### FINDING 1 — the "+$13.2 top-end bias" was an ARTIFACT. Do not act on it again.

That figure (recorded at length further down this file, with a whole causal story about
budget-constrained auctions and linear VORP-to-dollars over-separating the top) came from
comparing **2026 projections against 2025 prices** - mismatched years, the same player
priced off a different season's expectations. Measured properly, 2026 against 2026,
**MY$ bias in the $26+ band is -$0.25.** There is no top-end bias to correct.

**The deferred tail reweighting was explicitly waiting on 2026 prices. The answer is NO -
do not adopt it.** It was tuned to remove a bias that does not exist.

Keep this as a method lesson: the explanation was coherent, quantitative, monotone across
six bands, and wrong. A story that good is exactly the kind that survives unchallenged
until someone measures it out of sample.

### FINDING 2 — EST$ is OVER-corrected at the top, and the printed caveat was right.

EST$ was fitted to remove that artifactual bias, so at the top it now under-predicts by a
systematic **-$8.74 on all 16 round-one prices**. The board's printed caveat - "EST$ is a
floor at the very top, not a point estimate" - is confirmed out of sample and now has a
number on it.

**Practical rule for 2027: use MY$ for round-one targets, EST$ for the $4-25 range, and
MY$ again at $1-3.** EST$ earns its keep in the middle, which is most of the board.

### What is now available that was not before

- Price base doubles: 154 -> 310 joined observations. `MIN_OBSERVATIONS = 8` is no longer
  anywhere near binding, and both the market curve and `choose_policy` can be refit on two
  independent years.
- **Re-run `choose_policy` on both years.** The old rule said do not re-litigate starter vs
  draftable without new price data. There is now new price data.
- TQB's structured residuals (rushing-QB franchises under-priced, pocket-passers over) can
  be tested for whether the shape repeats or was one year of noise.

### 2026 round one, for the bid history

All twelve bids DISTINCT - no ties, the first tie-free year in six. Bump was moot.
$42 / $39 / $38 / $36 / $35 / $33 / $32 / $31 / $30 / $28 / $27 / $26, total **$397**
(below the $412-432 of the prior five years). Jeff won outright at $42 by $3.
Still to do: append 2026 to `data/league/silent-auction-bids.csv` for a sixth year.

## REFIT ON THE 2026 PRICES (2026-08-27). What changed and why.

**The production command now takes the season's OWN price file and TQB map:**

```bash
PYTHONPATH=src ./.venv/bin/python -m sffl.cli value \
  --source sources/draftsharks.yaml \
  --file "data/extracts/Draft Sharks/2026/rankings-2026-08-23.csv" --year 2026 \
  --policy fit --prices data/league/auction-rosters-2026.csv \
  --tqb-starters identity/tqb-2026-starters.yaml \
  --curves calibration/2025.yaml --out board.csv
```

**There is no 2025 projection file anywhere in `data/extracts/` - only 2026.** So the 154
"2025 observations" the model shipped on were never year-matched and never could be. The
fit is now 156 of 156 year-matched observations, and the old price file is history, not
training data. Do not "combine both years" to double the sample: without 2025 projections
there is no 2025 value to pair a 2025 price with, and pairing it with a 2026 value is
exactly what manufactured the phantom bias.

08-27 figures, before the 08-30 curves; today's are in the facts block and "POLICY RECORD"
above (starter mae $4.42, top-10 mae $9.16 on the current curves).

| | old (mismatched) | new (year-matched, 08-27) |
|---|---|---|
| joins | 153 of 156 | **156 of 156** |
| starter mae / top10 | $5.68 / $11.41 | **$4.34 / $10.06** |
| market curve | 2.273 x value^0.556 | **2.012 x value^0.662** |
| FLEX mae | $6.27 | $4.55 |
| TQB mae | $8.70 | $7.55 |

The curve's concavity fell (b 0.556 -> 0.662) because it was largely fitted to the
artifact. EST$ at the top improved: band bias -$8.74 -> **-$6.55**, overall mae $3.94 ->
$3.85. **It did NOT go away** - a power curve with b < 1 still compresses the top, so the
printed "EST$ is a floor at the very top" caveat still holds, just smaller.

### `choose_policy` had a real defect, now fixed (`fit.top10_cost`)

On the year-matched data of 08-27 (before the 08-30 curves) `draftable` beat `starter` on
the old tiebreak, top10_mae $9.08 against $10.06. Measured on the ten highest prices, the
set `score_fit` uses: starter $10.06 with bias +$5.10, draftable $9.08 with bias -$9.08,
so every one of draftable's ten was under-priced. (This section used to show a $26+ band
table with starter at -$0.25 and draftable at -$10.34 over sixteen players and call
starter "noise around zero". That table was a different cut and never the top 10; the
-$0.25 is close to starter's bias over the top 16, not 10.)

`top10_mae` cannot tell one-way error from error in both directions, so
`top10_cost = top10_mae + |top10_bias|` charges noise once and one-way error twice. It
picked `starter` on 08-27 (at any weight on |bias| above 0.248) and still does on today's
curves (at every weight: "POLICY RECORD" above).

What this section used to argue, that "noise averages out over thirteen roster spots" while
one-way error loses every expensive player, was too simple. Two things lean the bias:
nine of the ten highest prices were round-one slot bids, the highest of twelve sealed
bids, so the winner's curse puts them above the room's average view of the player; and
ranking by the price paid picks the players whose price overshot. Both make a board that
predicts expected prices exactly look low at the top, so |bias| on this set rewards
over-pricing the top. And neither direction averages out: under-pricing the top loses
those players, over-pricing wins them at the winner's price. The check by a pre-auction
order ("POLICY RECORD") measures the lean: about $1.3 to $1.6 of draftable's -$9.26.

### Tests no longer break every August

Twenty tests asserted exact tie rates and rank ranges against the LIVE
`silent-auction-bids.csv`, so appending 2026 broke them all at once - not a regression,
just the data doing its job. Behaviour is now pinned against a frozen five-year snapshot
at `tests/fixtures/silent_bids_2021_2025.csv`, and the live file has three growth-proof
structural tests instead (row count is years x 12, every bid clears the floor, 2026 is
present and tie-free). **Do not re-point those assertions at the live file.**

### Still open

- **TQB residuals**: answered. The constants were dropped 08-27 (item 4 of "THE YEAR'S
  LESSONS"), and the two-year test on 2026-12-16 ("TEAM QB DOLLARS") found the shape is
  spread plus order, not quarterback style.
- **`market.py`'s tail-reweighting note is answered: do not adopt it.** It was tuned to
  remove the artifact.
- **The `choose_policy` review: Ultron did it on 2026-12-16.** Verdict: starter is probably
  right, but the rule isn't reusable as it stands. Items (3) and (4) of the old checklist
  (the dead mae tie-break, the mutate-the-pool side effect, the stale pinned figures) and
  the measurement Ultron asked for are done in "POLICY RECORD" at the top. Still open: the
  rule itself (the weight on |bias|, ranking the ten by price, k=10), waiting on Jeff's two
  calls from that review (board 4247bd79) and board item 342594d4; and the latent gaming
  hole, before any third policy joins `POLICIES`. The ladder and order terms (2c91eac2)
  were tested on 2026-12-17 and do not close it ("LADDER AND ORDER TERMS" at the top).

## THE YEAR'S LESSONS, BAKED IN (2026-08-27)

Three guards and one derived figure, so the mistakes found this season cannot recur
silently. Each replaces something that failed WITHOUT an error message - the whole class
of bug this project keeps hitting is "plausible wrong board", never a crash.

**1. Cross-season fits are refused** (`fit.tqb_starters_season`, checked in `cli`).
Both starter maps now carry `season:`, and valuing year N projections against year M's map
exits with an explanation. This is the guard the whole refit paid for: pairing 2025 prices
with 2026 projections manufactured a $13.2 phantom bias, an EST$ curve fitted to remove it,
and a deferred code change waiting on evidence that never existed - with nothing in the
output looking wrong.

**2. Policy choice is bias-aware** (`fit.top10_cost`). `top10_mae` alone could not tell a
policy wrong in both directions from one wrong in a single direction, and picked the
latter. Bias is now charged twice, noise once.

**3. Index-mapped extracts are width-checked** (`ingest.profiles._check_width`,
`expect_columns: 47` in `sources/draftsharks.yaml`). A `by_index` profile reads stats by
POSITION, and `_cell` returns "" for an out-of-range index - so a vendor adding or removing
a column shifts every stat after it and the run still completes.
**Width, not a header hash, ON PURPOSE:** Draft Sharks renamed "3D Proj" to "DS Proj"
mid-preseason with the layout unchanged, and a hash would have refused a good file. The
honest cost: a pure REORDER at unchanged width is still undetectable, so a refreshed
extract still wants one known player's stat line eyeballed.

**4. The Team QB shape is derived, not frozen** (`intel._tqb_dispersion`). The hardcoded
`TQB_UNDERPRICED`/`TQB_OVERPRICED` tuples named six franchises and blamed quarterback
style. All six DO land in the claimed direction against the 2026 prices - and the cause was
invented. corr(MY$, residual) across all 21 units is 0.773 (r^2 0.598); the six named teams
are just the extremes of the MY$ scale, all three "rushing" ones sitting at the $1
replacement floor, and **nine of the nine units at that floor are under-priced, not the
three named**. What the model really does is OVER-DISPERSE Team QB dollars. The sheet now
says so, split at the pool's own median, and degrades to "too few units to say" rather than
inventing a shape.

**The method lesson, hit twice in one week:** a coherent causal story fitted to a pattern
that a duller explanation covers better. Both times the story was quantitative, monotone,
and survived until someone measured it out of sample. When a finding explains itself too
well, check whether a boring variable already accounts for it.

## SURROGATE FEEDBACK, AND THE POSITIONAL BIAS IT SURFACED (2026-08-27)

Christopher drafted the board on 08-26 and reported back. **His observation was right and
his explanation was wrong**, and chasing the difference found the most actionable defect
of the season.

**What he said:** "a lot of times, auction prices didn't fall within the range of predicted
spend... In a silo, those ranges make sense, but when you get a couple of guys who have
missed out on early targets and have a higher max than most everyone else, the pricing
guide pretty much goes out the window." He also stuck closely to the rankings, and outside
Chase went into double digits only twice.

**His diagnosis - late-draft budget divergence - is not what the data shows.** The guide is
at its BEST late and worst early:

| pick | n | EST$ mae | errors > $5 |
|---|---|---|---|
| 1 | 10 | $6.84 | 50% |
| 2-3 | 14 | $7.23 | 57% |
| 4-6 | 22 | $4.38 | 36% |
| 7-9 | 22 | $2.51 | 14% |
| 10-13 | 30 | $2.12 | 7% |

**The real cause is POSITIONAL.** Every one of the eight largest overpays was a running
back, and the whole-auction split is unambiguous:

| pos | n | mae | bias |
|---|---|---|---|
| **RB** | 34 | $5.03 | **-$3.92** (room pays MORE than the model says) |
| WR | 46 | $3.73 | +$1.56 |
| TE | 7 | $4.74 | +$4.65 (model overprices) |

On picks 1-3: **RB bias -$8.29, TE +$8.26.** Across the auction the room put **+$133 into
RB** against the model's valuation and **-$104 into WR/TE** - about 10% of league capital
allocated differently by position than the board advised.

**Likely mechanism:** RB and WR/TE share one FLEX pool and therefore one replacement level.
If RB falls off more steeply than WR/TE, a shared replacement understates RB scarcity. The
lineup floors added in plan 2 were a guard for exactly this and were measured as NOT
binding on this extract - so they did not catch it.

**The consequence is on Jeff's own roster.** He finished with Skattebo, Stevenson,
Henderson and Dowdle - all four at or below FLEX replacement - while spending his only
double-digit non-Chase money on McConkey and Bowers, both from the pool the model
overprices. The surrogate followed the board faithfully; the board's positional skew is
what he inherited.

### DO NOT change the valuation on this yet

One season, year-matched. It is consistent across every pick range and large, which is more
than the phantom top-end bias ever had - but that finding is exactly why this one waits for
2027 prices. **Test it first, with the pooled-replacement hypothesis stated in advance:**
split FLEX replacement by position and re-measure, rather than fitting a positional fudge
factor to a single year.

**Also worth recording about the bid.** Jeff won at $42; second was $39, so $40 would have
taken it and he paid ~$2-3 more than the minimum. That was still correct ex ante: $40
carried 60% TIE1+ / 40% TIE2+ against $42's 20%/0%, and he bought certainty in what turned
out to be the first tie-free year in six. Hindsight is not evidence the decision was wrong.

## Weekly calibration — measured (2026-08-28, Task 7 of the in-season-core plan)

The design spec's case for `score_week` rests on +4.88 across eight **hand-picked**
low-projection lines (band edges bite hardest there). `poc/measure_weekly_calibration.py`
measures the same comparison — `scoring.score_game` (CBS's banded point estimate) against
`pool.score_week` (the calibrated expectation, `calibration/2025.yaml`, 48 players / 811
player-weeks — **corrected 2026-08-30 to 46/777**, see the dedup note near the top of
this file) — on real data instead of a chosen sample.

**The input is the 8 real rows from one saved CBS week-1 projections page, not a real
full page.** It was the only real weekly projection data captured before the season
started. Since 2026-10-19 it lives in the private data repo (`2026/cbs/snapshot-2026-10-19/
test-fixtures/cbs_weekly_rbwrte.txt`), and the script reads it from there by default. The
tracked `tests/fixtures/cbs_weekly_rbwrte.txt` is a constructed copy with the same league
scores. The script's calibrated figures from that copy are illustrative only, and it says so
when the data repo is missing. Re-run on the real page 2026-10-19 after the swap: same
output as below.

**RE-RUN 2026-10-19 — the result below replaces the 08-28 one, which had gone stale.** The
curves changed after 08-28 (the isotonic adoption and the `pass_yds` revert, `6bdc5c3`,
08-30) and nobody re-ran this. Today's output:

```
n=8   CBS total 20.70   calibrated 27.87   diff +7.17
players moved by >= 0.5 pts: 7 of 8
```

Every one of the 7 movers moved **up**, as before. That direction is expected, not a bias
finding: this fixture is all low-volume TE/WR/RB lines sitting below several band floors,
exactly where `E[band(X)] > band(E[X])`.

**Pairwise order, all 28 pairs: one pair reorders.** 27 pairs have a definite CBS order,
and calibration agrees on 26 of them. It flips **Braelon Allen over Woody Marks (CBS) to
Marks over Allen (calibrated)**. The 28th pair (Elic Ayomanor and Kyle Pitts) is an exact
CBS tie, which calibration separates, Pitts first. (Per-player figures are deliberately not
copied here: they're real CBS projections; run the script to see them.)

**Read this as unstable, not as evidence.** That same Allen/Marks pair has now flipped
three times as the curves changed: it reordered before the C1 monotone-envelope fix
(`7ad665e`), agreed with CBS after it (the 08-28 reading of this section: "zero
reorder"), and reorders again on today's curves. The two are a tenth of a point apart on
both scorers. On this sample, calibration doesn't move a real ranking decision by a
margin that means anything.

This 8-row sample is itself low-projection and TE/WR/RB-only, so it still cannot speak
to whether calibration changes orderings among higher-projection players, whose
CBS-banded estimates sit further from band floors — that needs more saved CBS pages
than exist right now, which is a data-collection gap, same shape as TODO B above.
Extending the fixture to another position group is a separate, smaller gap: adding one
to `sources/cbs-weekly.yaml` is not the one-entry, no-Python-change addition it might
look like — the new entry must also set `expect_tokens`, which is opt-in
(`.get("expect_tokens")` in `cbs_weekly.py`). Skip it and the whole-width layout guard is
silently disabled for that group, which is exactly the Critical already fixed once on
this branch (a shifted column made a 0.9-reception back read as 7.9).

**Re-run this measurement after any change to `score_week` or the calibration curves.**
It has now gone stale silently once already — do not assume the numbers above still hold:

```
PYTHONPATH=src ./.venv/bin/python poc/measure_weekly_calibration.py
```

## AUCTION-PATH AUDIT (2026-08-28) — findings that must survive the branch cleanup

An independent audit of the MERGED auction pipeline, run because the 2026 auction is
over but the code runs again in 2027 and may be pointed at a second league. Everything
below was MEASURED against the real production board, not argued.

### CRITICAL — the 2027 pre-auction run cannot be done legitimately today

`cli.py`'s cross-season guard checks only `tqb_starters_season(--tqb-starters) != --year`.
**The prices CSV carries no season metadata at all**, so the TQB map is only a PROXY for
the prices' season. Three verified holes:

1. **Mismatched prices with a matched map passes silently.** `--year 2026 --prices
   auction-rosters-2025.csv --tqb-starters tqb-2026-starters.yaml` runs to completion and
   refits the artifact-era curve: **b = 0.531** against the year-matched truth of 0.662,
   TQB joins silently degrade 21 -> 15. This is byte-for-byte the configuration that
   manufactured the phantom +$13.2 bias.
2. **A starter map with no `season:` key skips the guard entirely** (`_map_season is None`).
3. **The guard exists only in `cli._value_pool`.** Direct `fit.load_prices` callers get
   `DEFAULT_TQB_STARTERS` (the 2025 map) forever with no check.

**The structural problem:** before auction night 2027 there is no 2027 price file, so
`--policy fit` must use 2026 prices. Pass the 2026 map (correct for those prices) and the
guard REFUSES. Pass a 2027 map and you get hole #1 — a silent cross-season fit. A
year-matched EST$ is therefore only computable AFTER the auction it was meant to inform.

**The fix, and it is architectural, not a patch: SEPARATE FITTING FROM APPLYING.** Fit the
curve now, on year-matched 2026 prices and 2026 projections, and PERSIST the coefficients
(e.g. `market/2026.yaml`). In 2027, APPLY that saved curve to 2027 projections. That is
what you actually want — last year's model of how this room behaves — and it makes the
guard honest: refuse a cross-season FIT, permit a cross-season APPLY, and print which
curve is in use and from which year. It also removes the prices file from the pre-auction
run entirely, which closes all three holes at once.

### The `expected_points` clamp does NOT affect the 2026 board — but the margin is thin

Measured across all 1,477 curve consultations on the real board: **no FLEX player is out
of span on any stat** (max rush_yds mean is Bijan at 85.1 against a 93.8 anchor; max
rec_yds Nacua 99.0 vs 107.2). Only LAR TQB is materially understated, by ~$2-3. Under the
defensible counterfactual, **zero dollars move on any player**.

**The 2027 latency:** the clamp becomes material when a projected mean crosses the next
scoring-band boundary above an anchor. Realistic trigger is a **100+ rush-yd/game RB
projection** (a 1,700-yard season, which vendors do project) — clamp 3.18/gm against a
true ~4.2/gm, i.e. **~17 season points ~ $13 understated on the #1 RB, silently.** Today's
margin is 15 yd/game and nothing warns when it erodes. TQB is already sitting on the
anchor (LAR 104%, CIN 101%). **Warning added 2026-12-16** (`john/anchor-warn-1216`, see
"SILENT-WRONG-BOARD HOLES" at the top): every `--curves` auction run lists projections
within 10% of, or past, a curve's top anchor. `score_season_calibrated` still clamps;
the warning makes the clamp visible, and new curves (runbook step 6) are the fix. The
in-season path solved the same problem differently (`_monotone_envelope` in `pool.py`).

### `fit.top10_cost` is sound — but its tests pin a fabricated number

The metric and the reasoning hold: draftable's top-10 error is entirely one-directional
(mae $10.34 = |bias| $10.34), starter's is noise, and starter wins for any bias weight
above 0.25, so the choice is not knife-edge. The top-10 set is chosen BY PRICE, so
policies cannot reshuffle their own scoring population.

**But `tests/test_fit.py` (~lines 244-251, 276-285) pins "the real 2026 numbers" with
starter `top10_bias = -0.25`. The real value is +5.10.** The -0.25 belongs to the $26+
band from a different table. The decision the tests pin is right either way, but a green
test asserting starter's top-10 is unbiased when it over-prices by $5.10 is this
codebase's signature failure in miniature. **Fix the numbers or drop them.**

**Latent gaming hole:** `top10_cost` has no term for spread or ordering fidelity. A future
third policy that compresses the top AND recenters it (bias ~0, mae ~ spread) would beat
starter while destroying discrimination among the best players. Harmless while POLICIES is
(starter, draftable); a trap the day a "calibrated" policy is added. (2026-12-17: the
ladder and order terms Ultron proposed for it were tested and failed on 2026; still open,
see "LADDER AND ORDER TERMS" at the top.)

### SECOND LEAGUE — what silently produces a plausible wrong board

Ordered most-silent first. A crash is fine; these do not crash.

1. **The calibration curves ARE this league's scoring table.** `score_season_calibrated`
   replaces the banded portion of scoring ENTIRELY with curve values. **Demonstrated:
   doubling one band table and zeroing another in a copied league YAML changes the
   no-curves score by 51 points and the with-curves score by 0.000 — identical to 13
   decimals.** A second league running with `--curves` gets STRIPES scoring regardless of
   its own YAML, and nothing warns: no league name, no band hash, no season in the curve
   file, and `load_curves` validates nothing. **A second league needs its own weekly
   ground truth and its own `poc/build_calibration.py` run.**
2. **Team QB is hardwired, not configured.** `build_pool` unconditionally drops individual
   QBs and fabricates franchise units. A normal-QB league gets a board of 32 team units
   and every other position reshaped around them.
3. **Lineup structure and floors live in CODE, not the YAML.** `value._starter_counts`
   hardcodes 1 TQB + flex + 1 K + 1 DST; `_select_flex_starters` hardcoded the 1 RB /
   1 WR-TE floor (since 2026-11-26 it reads the YAML `lineup`'s narrow slots, 1 RB / 1 WR); WR/TE-as-one-position is baked into the FLEX tuple. `starters: 8` in the
   YAML is loaded and used for nothing on the auction path.
4. **Season-bound defaults.** `DEFAULT_BYES` is the 2026 bye file, so a 2027 render on
   the default prints 2026 byes, and `DEFAULT_LEAGUE` is the 2026 profile. Until 2026-10-21
   nothing said so and `lg.season` was never compared to `--year`; now `sffl.season` warns
   (the terminal, the Key & Intel sheet, the alert digest; see the 10-21 section at the top).
5. **`DEFAULT_BIDS` is an absolute path into THIS repo's bid history** — a second league
   with a `silent_auction:` key renders STRIPES' five-year bid table on its page.
6. **Price joining is keyed to this league's artifacts** — `identity/aliases.yaml` holds
   this room's typos; join keys are name-only, so same-named players collide.

What DOES fail loudly and should stay that way: `flat_priced_pools` validation,
`fit_price_curve`'s refusals, `build_curves`' STAT_POSITIONS check, profile stat-key
validation, `_check_width`. `league.py` validates TYPES, not SEMANTICS.

### The RB positional gap — hypothesis strengthened, plus an unrecorded confounder

The pooled-replacement mechanism is real and measured: moving flex demand from 19 RB /
41 WRTE to 24/36 drops RB replacement 64.6 -> 54.0 while WRTE moves only +2.0 — RB
drop-off at the margin is ~5x steeper. The residual shape matches a level effect, not a
slope (RB residual vs MY$ slope is -0.09, flat). **A 24 RB / 36 WRTE split reproduces
about 80% of the observed gap with the right shape.** The room's RB capital share was
42.9% in 2025 and 39.6% in 2026 against the model's 24.9% — two independent years.

**UNRECORDED CONFOUNDER: the calibration curves themselves redistribute points by
position.** Calibration adds **+33% to top-12 TEs**, +33% to mid WRs, -3% to top WRs, +21%
to mid RBs. The rec-stat curves were built from a 48-player set of 30 RBs plus an 18-player
seed with few TEs, so the low-catch region driving the TE boost is WR-shaped. That is the
likely source of the recorded TE +$4.65 overprice. **Any split-replacement test must
separate "replacement is pooled" from "WR/TE mid-tier points are calibration-inflated" —
both push dollars the same way.**

**The distinguishing test does NOT need 2027 prices.** Prices only reveal the room's
beliefs again. The 2026 SEASON, scored under this league's own rules, settles which side
was wrong: if the mid-tier RBs bought at +$10 over model fail to clear flex replacement's
weekly output, the room burned money and the board's fade was an edge worth keeping; if
they beat it comfortably, the shared replacement (or the calibration) understates RBs and
the split ships for 2027. **The in-season core can measure this weekly.** Stating it now,
before results exist, is the pre-registration this file has been asking for.

### One more, and it is the same trap as the artifact

`cli.py`'s printed "bias against observed prices, by model dollar band" table conditions on
MODEL DOLLARS — the same selection geometry that produced the phantom bias — and on fully
year-matched 2026 data it still prints **+$12.7 at $30+**, two screens below a fit whose
top-10-by-price bias is +$5.10. No caveat is printed. **A future session could re-fit
something to remove that number and repeat the 2026 mistake with year-matching intact.**
**Relabelled 2026-12-16** (`john/anchor-warn-1216`): the table is now headed as model minus
paid grouped by MY$, "NOT a bias to correct", prints the fit's own top-10-by-price row
beside it and a caveat saying why the two differ.
