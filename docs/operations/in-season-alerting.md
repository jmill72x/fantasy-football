# In-season alerting: what it does, and what to do when it doesn't

Three unattended jobs run `sffl alert` against the live CBS league site and send Jeff a
digest: to JarvisOS (its Feed, and a push to his devices), with ntfy as the backup. This doc is the runbook: what runs when, how to set it up the
first time, and what each failure mode means and how to fix it.

## What runs when

| Job | Fires | Carries |
|---|---|---|
| `com.sffl.alert.tuesday` | Tuesday 16:45 local | **The claim run.** Drop/add opens Tuesday in this league and most free agents clear that night (CBS processes claims overnight, Tuesday to Saturday). Carries the bye look-ahead and, until the league's trade deadline (`trade_deadline` in the league profile, 2026-12-10), the trade targets. It projects the COMING week: `run_alert.sh`'s week on a Tuesday is the week just played, so `sffl alert` adds one for a Tuesday run (since 2026-10-20; before that, Tuesday scored the week already played). |
| `com.sffl.alert.friday` | Friday 16:45 local | Practice participation (DNP / limited / full), which only exists after Wednesday-to-Friday practices - so Tuesday cannot carry it. Also carries waiver targets (added 2026-10-02), each tagged with its own CBS clear date, as Tuesday's are. |
| `com.sffl.alert.sunday` | Sunday 11:45 local | Official inactives, 75 minutes before the 1pm kickoff window. Teams announce inactives 90 minutes before kickoff (11:30 for 1pm games), so the run moved from 11:30 to 11:45 on 2026-10-20 to give them time to land (Jeff: "Yes, change the sun run to 11:45."). |

**Why Tuesday was added (2026-09-16).** The planning content used to ride on the
Friday run, after the week's first and biggest claims had been processed. Friday keeps
the hole warning ("you will be a man short"); the shopping list moved to Tuesday.

## The login check, and digests on holidays and Saturdays

Built 2026-12-23 (board 16e1b6e7), after CBS signed us out and two digests went out with
no advice. Their LaunchAgents are `ops/com.sffl.cbs-login.plist` and
`ops/com.sffl.gameday.plist`; `launchctl list | grep com.sffl` shows whether they are
loaded. When each job rests for the off-season: the preseason runbook, "The jobs rest by
themselves".

| Command | When it should fire | What it does |
|---|---|---|
| `ops/run_gameday.sh login` | every day at 09:00 | `sffl login-check`: opens the CBS team page once. Signed in: one line in the log, no alert. Signed out: one alert with the next digest's time and the login command, again each morning until it's fixed. Then `sffl sweep`, which takes the season's last numbers on two days in January and does nothing on any other (the runbook, "End of season"). It is killed after three hours |
| `ops/run_gameday.sh digest` | Wednesday to Saturday at 11:45, 15:15 and 18:45 | `sffl kickoffs --due`: reads the last saved team page, offline. On most days nothing is due. When it is, runs `ops/run_alert.sh sunday` headed by today's name. When the check itself crashes, Jeff is told that a digest may be missing |

`login-check` exits 0 when signed in, **3** when signed out and **4** when CBS gave no
usable answer (CBS or the network is down, or the page isn't the team page). A 4 sends
nothing and never says "signed out"; its reason is in the `.err`. It never writes to CBS or
signs in, and prints no address that could hold a token.

**Where the kickoffs come from.** The repo has no NFL schedule. CBS's team page prints each
rostered player's kickoff, so `./.venv/bin/python -I ops/run_module.py sffl.cli kickoffs`
lists this week's for Jeff's players and says whether today needs an extra digest
(`--now 2026-12-25T11:45` asks about another moment). A game with none of his players in it
isn't seen. It takes the newer of the alert's own page and the login check's, and refuses
one from before Tuesday 16:00, when the page still showed last week.

**When one is due** (`src/sffl/gameday.py`): Wednesday to Saturday, for every kickoff of his
that isn't at least 45 minutes after a regular digest of the same day. It goes out at the
last of the three times that leaves 45 minutes, just after the inactives: 11:45 for a 13:00
game, 15:15 for 16:30, 18:45 for 20:00. Since 2026-12-31 that is **one digest per kickoff
window** (board 4e4ff354), so Saturday of week 17 gets two; before, a day got one, for its
first kickoff. Games with the same time of the three (16:05 and 16:25) share a digest.
On the 2026 pages collected so far the days are Thanksgiving, Black Friday, Christmas Friday
and the Saturdays of weeks 15 to 17, and no other.

- **Friday's skip ESPN's news**, because ESPN allows one call per 12 hours and the 16:45 run
  needs it. Any other day's second digest finds it used too. Both say so in one line.
- **The second digest of a day is not filed.** An archive unit is a date and a kind, so
  `sffl collect` finds the first one there, checks it and says `COLLECT EXISTS`.
- **Left out on purpose:** a Thursday with night games only, every week's game, which Tuesday
  covers. With an earlier game of his that day (Thanksgiving) the night game gets its digest.
- **Not covered: Sunday after 11:45, and Monday.** The game-day job doesn't run then, so nothing
  checks a starter in Sunday's 16:05 to 20:20 games or Monday's after his inactives are out:
  look on CBS. The design for 2027 is in `NEXT.md`, "A DIGEST BEFORE SUNDAY'S LATE GAMES AND
  MONDAY'S".

The three times are in `SLOTS` and in the LaunchAgent: change both together (a test compares
them). The logs are
`logs/cbs-login.*` and `logs/gameday.*`.

The three digests are `launchd` **LaunchAgent**s too (`ops/com.sffl.alert.<kind>.plist`), each
running `ops/run_alert.sh <tuesday|friday|sunday>`.

The script runs from the repo root, but **nothing it runs imports from there**
(2026-11-21, board 1d0ce259). Every Python call is `./.venv/bin/python -I`, and each
sffl step starts as `-I ops/run_module.py sffl.cli <command>` (the injury fetch's
rollback script likewise for `sffl.injury_stream`), which puts the absolute `src/` first
and then does what `-m` does. Before, `-m`/`-c` put the repo root first on `sys.path`,
so a stray `json.py` there would have run in the job. `-I` also ignores `PYTHONPATH`
and every other `PYTHON*` variable; Python 3.9 has no `-P`. To run a step by hand
exactly as the job does, use the same form: `./.venv/bin/python -I ops/run_module.py
sffl.cli alert ...`. It refuses to run without `-I`, and when `src/` holds anything at
its top level but the `sffl` package (it names the entry: remove it); `src/` goes on
the path after the standard library and before the venv's site-packages.

`StartCalendarInterval`'s `Hour`/`Minute` are the **machine's local time**. This Mac's
local time is already Eastern, which is the league's timezone, so 16:45/11:45 fire at
4:45pm/11:45am ET exactly as intended and this needs **no timezone handling anywhere in
the code**. If a future reader is tempted to add TZ conversion because "launchd surely
means UTC" - it doesn't; leave it alone.

These jobs are LaunchAgents, not LaunchDaemons, **on purpose**: a LaunchAgent runs inside
the user's logged-in GUI session, which is what gives it access to the unlocked login
Keychain (see "delivery failed" below). A LaunchDaemon runs outside any user session and
would lose that access entirely. Do not "promote" these to daemons later - it would
silently break every delivery.

## First-time setup

1. Install Playwright (already required by `sffl alert`'s capture step):
   ```
   ./.venv/bin/pip install playwright
   ./.venv/bin/python -m playwright install chromium
   ```
2. Log in to CBS once, by hand, so the automation has a session to reuse:
   ```
   ./.venv/bin/python ops/cbs_login.py
   ```
   This opens a real, visible browser window - it needs a GUI session and **cannot be
   completed over SSH** (there's no window server to show you the page), and is awkward
   over VNC too. Do it at the machine, logged in to the desktop.
3. Put the ntfy topic in the login Keychain. **Generate an all-lowercase topic** -
   ```
   LC_ALL=C tr -dc 'a-z0-9' </dev/urandom | head -c 24; echo
   ```
   Uppercase is legal per ntfy's own spec, but **the ntfy iOS app fails on a mixed-case
   topic**: it displays the subscription as `?/?`, receives nothing, and gives no error,
   while the server stores the messages perfectly well (confirmed by polling ntfy.sh
   directly for a 24-character mixed-case topic that never reached the phone; an
   all-lowercase probe topic to the same phone delivered instantly). Do not tighten
   `notify._TOPIC_RE` to lowercase-only in response to this - it would reject topics the
   server accepts and other clients handle. This is a client bug, worked around here.

   **Do this at the machine (Terminal.app), not over SSH** - `security` needs the window
   server to be able to unlock/write the keychain, and an SSH session (e.g. Termius) does
   not have one:
   ```
   security add-generic-password -a sffl-alert-ntfy-topic -s sffl -w <your-topic> -U
   ```
   The `-U` flag is required to **update** an entry that already exists - without it,
   `security` refuses and reports "the specified item already exists in the keychain"
   instead of silently overwriting the old topic. Both mistakes below have already
   happened once on this machine, in this order:
   - Ran the command over SSH -> `SecKeychainItemModifyContent: User interaction is not
     allowed.` Fix: run it at the machine instead.
   - Ran it again at the machine but without `-U` on an entry that already existed ->
     "already exists" error. Fix: add `-U`.
4. Copy the plists into place and load them (a human's decision, not something an agent
   should do automatically - see the note at the end of this section):
   ```
   cp ops/com.sffl.alert.*.plist ~/Library/LaunchAgents/
   launchctl load ~/Library/LaunchAgents/com.sffl.alert.tuesday.plist
   launchctl load ~/Library/LaunchAgents/com.sffl.alert.friday.plist
   launchctl load ~/Library/LaunchAgents/com.sffl.alert.sunday.plist
   ```
   Then the two newer ones, the 09:00 sign-in check and the game-day digest ("The login
   check", above):
   ```
   cp ops/com.sffl.cbs-login.plist ops/com.sffl.gameday.plist ~/Library/LaunchAgents/
   launchctl load ~/Library/LaunchAgents/com.sffl.cbs-login.plist
   launchctl load ~/Library/LaunchAgents/com.sffl.gameday.plist
   launchctl list | grep com.sffl
   ```
   The list must name all five. None is unloaded after the season: they rest by themselves
   (the preseason runbook, "The jobs rest by themselves").

Before loading, rehearse the exact scheduled command without editing anything:
```
ops/run_alert.sh friday --dry-run
```
(or `DRY_RUN=1 ops/run_alert.sh friday`). This runs the real capture and scoring
pipeline and prints the full digest to stdout, but passes `--dry-run` through to `sffl
alert` so nothing is pushed to the phone. Confirm the roster names are Jeff's, the
digest reads sensibly for the current week, and no Yahoo point values appear anywhere
in the text. Two age lines are printed for exactly this check: the roster age (captured
by this run, so `0 days`) and the injury-data age (`fetched N minutes ago`) - if the
second reads in the hours, or the message says `STALE INJURY DATA`, the fetch step did
not run.

## The week number

`ops/run_alert.sh` computes the NFL week from today's date rather than a hardcoded
number, anchored on the season's Week 1 start, `WEEK1` (its `WEEK1=` line; Wednesday 2026-09-09 for
2026):

```
week = (today - WEEK1).days // 7 + 1
```

It's clamped to a minimum of **1**, so a run before the season starts (or a manual
rehearsal during preseason) asks CBS for week 1 instead of a zero or negative week. It's
clamped to a maximum of **18**, the last week of the NFL regular season, so a bug in this
arithmetic - or a run long after the season ends - can't ask CBS for a week that doesn't
exist. Both bounds are simple `min`/`max` calls in the script; there's no fallback logic
if a week outside `[1, 18]` would otherwise have been computed, it's just clamped.

**The date is 2026's and must be changed every season.** In 2027 the 2026 date makes every
run clamp to week 18. Before week 1, set `WEEK1` (the `WEEK1=` line of `ops/run_alert.sh`) to the
Wednesday of the new season's week-1 week, and change `--curves` (the `--curves calibration/` line) if the curves
changed. `docs/operations/preseason-runbook.md`, step 13, has the whole switch-over.

**A stale date or league profile now says so (since 2026-10-21).** The script passes
`WEEK1` to `sffl alert --week1`, which checks it and the league profile's `season:`
against the season of today's date (`sffl.season`; January and February count as the
previous season, so the 2026 season's January runs, the 2027-01-12 results run included,
stay silent). From 2027-03-01, a run still on 2026's values opens the digest with
`!! STALE SEASON VALUES`, one line per value with its runbook step, and exits non-zero;
the digest still goes out. The same run's `sffl collect` prints the warning too and still
files its unit, under the profile's season, so a unit collected that way may need moving
by hand once the values are fixed. The jobs rest from January to the end of July, so the
banner first shows on a scheduled run in August, until steps 2 and 13 are done.

## How an alert reaches Jeff

Since 2026-12-21 (board 3ca52078). `sffl.notify.deliver` is the one place the order lives,
for the three digests and for a failed collection:

1. **JarvisOS.** The Jarvis command `~/Projects/.worktrees/jarvis-release/bin/job-alert`
   gets the whole digest with tables ("What the Feed shows" below) and a last line
   `Sent <date, time>` (it takes the same words within ten minutes for one alert). The
   lock screen shows a fixed title for the kind; the digest is in the Feed, a tap away.
2. **ntfy, unless the command exited 0 and its JSON line says `"send_ntfy": false`.**
   Since 2027-01-01 it is fixed words (`notify.fallback_words`): which alert it was, whether
   JarvisOS reached the phone, and where to read it: the Feed when the command says that it
   has it, else the log on the mini (`logs/alert-<kind>.log`; `logs/gameday.log` for an extra
   game-day digest, `logs/cbs-login.log` for a sign-in or January sweep alert). It never carries the digest, a link or a button, so an ntfy
   with a link is not ours. A missing command, a crash, 120 seconds without an answer or an
   exit 0 without that line all send it.
3. **#john-madden** is the command's job: while Discord is on it posts there itself (and
   exits 1, so ntfy goes too). `deliver` posts there only when the command's JSON line
   doesn't say that it dealt with Discord: missing, crashed, timed out or refused. After a
   timeout that can post twice. It gets the plain text, since it draws no tables.

### What the Feed shows

Since 2027-01-01 the digest has two forms, made from the same blocks
(`alert.compose_blocks`), so they can't disagree:

- **The log and the terminal** print the plain text, as before. It holds everything, so
  the digest can still be read there when JarvisOS is down.
- **JarvisOS** gets Markdown (`sffl.feed_text`): warnings, what Jeff can still do (Tuesday
  waivers first, other days start/sit first), the lineup and the bench, then the news. A `*`
  by a name means his game has started.

Every name and every piece of news is escaped (`feed_text.esc`), so a page can't break a
table or make a link or a heading. The only links are `notify.allowed_actions`'s, in a table of
their own under the waivers: in a cell the Feed shows `Name (address)` as the name and the
address's host, and our host is too long to stand beside the numbers. A new block in `compose_blocks` reaches the Feed by itself, as plain paragraphs.

**It needs a Feed that draws Markdown tables.** The live one did not on 2027-01-01; the
Control Room's update (`pepper/feed-tap-0101`) does, and has to be live first. Without it a
table shows as its bare `|` lines.

`[FEED TEXT FAILED]` in the log means the tables could not be made. JarvisOS then got the
plain text, and the run exits 1.

| Alert | `--kind` | `--severity` | Why |
|---|---|---|---|
| Sunday | `sunday` | `critical`, always | 75 minutes to kickoff and nothing follows it. A run that read nothing is critical too: it can't know the inactives are harmless |
| Friday | `friday` | `critical` when a player CBS labels Out, IR, PUP or SUSP is still in the CBS starting lineup, or the run couldn't check every starter (a failed capture, a starter with no projection, unreadable designations); else `warning` | Games may be hours away, and not knowing isn't "nobody is out" |
| Tuesday | `tuesday` | `warning` | The claim deadline is that night, not that minute |
| Failed collection | `collect-failed` | `info` | Only the data copy failed and Jeff has nothing to do at once |
| A January sweep is in | `season-sweep` | `info` | One line. Its title is "Fantasy season's last numbers". It is also how "CBS has rolled over" goes out, once, on the second morning that shows it. A sweep that failed goes as `collect-failed`: once, again when the outcome changes or the next sweep comes due, and on the last morning |
| Extra game-day digest | `sunday` | `critical`, always | Kickoff is close, usually 75 minutes away |
| A digest crashed or hung | `digest-failed` | `critical`, on Tuesday `warning` | Nothing checked the lineup ("The alert says the digest failed") |
| CBS signed out | `cbs-signed-out` | `warning` | Hours remain before the next digest. Its title is "CBS is signed out" |

Two cases change the `--kind`, and so the lock screen's title, but not the severity:
`digest-failed` when the roster or the RB-WR-TE projections couldn't be read (its lock-screen
title, "Fantasy alert failed to read CBS", also covers a crash), and
`lineup-fix` on Friday or Sunday when CBS has a starter who won't play or an open slot. A
`job-alert` too old to know them shows "New alert".

**For now a critical alert goes both ways** (Jeff, 2026-12-21: "do both in the short term but
let's plan to sunset after a couple weeks of it working"). The command does that by exiting
1 for `critical`; when Jarvis ends it there, nothing changes in this repo.

**Is JarvisOS reliable enough to end that?** `[JarvisOS reached no device]` in
`logs/alert-<kind>.log` marks each run whose push didn't reach Jeff's phone and ntfy covered
(it doesn't make the run fail). It's never printed while Discord is on, when no push is
tried: `grep -n 'reached no device\|^=== run_alert' logs/alert-*.log`. A command that
broke is `[JOB ALERT FAILED]` instead.

A rehearsal (`--dry-run`) runs the command with its own `--dry-run`: it checks the digest
and sends nothing.

## The line on the JarvisOS Overview

Since 2026-12-25 (board e06aac0a, `src/sffl/outside.py`). After the alert has gone out, the
job leaves one to three short lines in
`~/.local/state/jarvis-os/outside/fantasy-football.json`, and the Control Room shows them:
"Week 17: lineup set. The season ends Tue, Jan 5." They carry the week, whether CBS has
eight starters who will play, Jeff's record and the season's end; never a ranking or a
projection.

- **Every digest writes it**, `run_gameday.sh digest`'s extra ones included. The login check
  writes only when CBS has signed us out, and once more when it is signed in again. A dry run
  never does.
- **The Control Room makes the folder.** Without it there is no file, no message and no
  error. A link, someone else's folder or one others can write to is refused.
- **It can't fail an alert.** It runs after the sends. Any problem is one line in the job's
  `.log`: `[JarvisOS Overview line not written (<why>)]`. Success reads
  `[JarvisOS Overview line written]`.
- **It is as old as the last digest.** "The lineup needs you" stays after Jeff fixes the
  lineup, until the next digest. `goodForHours` ends an hour after the next digest is due, so
  a missed job shows as old.
- **"Won week 16"** compares the record on the team page with the last one kept in
  `data/cache/outside-line.json`. With no earlier record it gives the record alone.
- **After the season** a resting job writes "The season is over. The jobs rest until August."
  each time it runs, good for 72 hours, with his final record when it was kept. While
  Tuesday and Friday still work, a third line says so, and their own digests write "The 2026
  season is over. Next up: the 2027 draft."

## "I got no alert"

The digest **always sends**, even when capture or scoring fails outright - `sffl alert`
composes a message describing exactly what went wrong and still tries to push it (see
"CAPTURE FAILED" below). Since 2026-12-31 a run that crashes or hangs says so too ("The
alert says the digest failed"). So an absent notification almost always means **the job
itself never ran**, or it was stopped by a restart. The exception: the internet was down.
Then no channel takes the digest, and the job makes a new one after 5, 10 and 20 minutes
(`the digest could not leave the mini` in the `.err`). After the last,
`ERROR: the digest never left the mini` stays in the `.err` and the text in the `.log`.
An ntfy counts as sent although it holds none of the text, so after one there are no
retries: read the digest where it says, in the Feed or the log.

Check:
```
launchctl list | grep com.sffl
```
If a label is missing, the job isn't loaded - re-run the `launchctl load` command from
setup. If it's listed, check the last exit status in that same output (a non-zero last
exit status without a queued next run can indicate the job crashed before reaching
`sffl alert` at all - e.g. the `cd` in `run_alert.sh` failing), then read the error log:
```
tail logs/alert-tuesday.err
tail logs/alert-friday.err
tail logs/alert-sunday.err
tail logs/cbs-login.err     # the 09:00 sign-in check
tail logs/gameday.err       # the game-day digest
```
Since 2026-12-23 a run that failed but finished says why in one `ERROR:` line there:
`ERROR: friday alert: CBS signed us out, ...` names the problem, a failed delivery included,
and `ERROR: the alert failed (exit 1)` follows any failed alert. That second line alone
means the alert crashed or was killed: read what is above it and the `.log`. A job stopped
by a signal leaves only its `finished, killed by SIG...` line.
The logs are append-only and keep every run since August. Since 2026-11-11 each run
starts and ends with a dated line in both files (`=== run_alert friday (live) started
2026-11-13 16:45:02 EST ===`, then `... finished, exit 0 <date> ===`, or `... finished,
killed by SIGTERM <date> ===` when the job was stopped; an EXIT trap writes it since 11-12,
so an early abort still gets one). Since 11-21 a stop during the fetch, the alert or
collect ends that step at once and logs this line, well inside launchd's 20 s before its
SIGKILL; a block with no "finished" line at all means a SIGKILL (or a crash of the shell
itself). After its SIGTERM the script gives the step `SFFL_STOP_WAIT_S` seconds to exit
(launchd sets nothing, so 10; a test may set 0 to 15, and any other value logs a WARN and
uses 10), and sends it a second SIGTERM about 1 s in if it is still running, in case the
first was lost. The signal logged and re-raised is the first one bash handles; if two land
at once, the lower-numbered (bash 3.2 runs pending traps in signal-number order).
`grep -n '^=== run_alert' logs/alert-friday.log` lists the runs, and the latest one is
everything below the last `started`. Blocks from before that date have no such line, so
a grep hit above the first one (an `UNFILLED`, a `DEGRADED`) is an old run.

**If a run is simply missing, look for a restart first.** FileVault is on, so after a
restart (a power cut or crash included: `pmset autorestart` is 1) the mini boots to the
FileVault unlock screen. There's no GUI session, so no LaunchAgent is loaded and nothing
fires until Jeff logs in. A fire time that passes before that login is never made up:
launchd only catches up on runs missed during sleep, not runs missed before the job was
loaded. Compare `sysctl -n kern.boottime` and `last | grep console` with the fire time.
After a login, `launchctl print gui/$(id -u)/com.sffl.alert.<kind>` shows `runs = 0` and
`last exit code = (never exited)` until the job's first fire. That's normal and doesn't
mean the job is broken. This happened on 2026-11-06: the mini rebooted Thu 11-05 16:06,
the console login came Fri 11-06 16:49, and the Friday 16:45 run never happened.

## "The alert says the digest failed"

Since 2026-12-31 (board 4e4ff354). `sffl alert` ended with nothing sent, and not in a way it
knows how to report. Jeff gets one short alert, `SFFL Sunday: digest failed`, which tells him
not to go by an older digest and to check CBS. It never quotes the error. Look for the cause in
the job's `.err`:

- **"It stopped on an error nobody foresaw"**: a traceback, code that wouldn't load, or the
  script dying on its own.
- **"It got stuck and was stopped at its time limit"** (exit 142): the alert has 20 minutes, 30
  on a Tuesday (`ALERT_LIMIT_S` in `run_alert.sh`). A normal run takes one to two.
- **"The check that starts it stopped"**: `sffl kickoffs --due` crashed, so nobody knows
  whether a game-day digest was due. The next of the day's three times checks again.

How it works: `sffl alert --outcome FILE` writes `sent` or `not sent` once the digest was offered
to every channel, because exit 1 can't tell a digest that reports a problem from a crash. No
file and a failed exit means `ops/digest_failed.sh` runs, once a run, before the collection.
It sends through `sffl.last_resort`, which loads none of the digest's code, and when that fails
through the Jarvis command alone. Each has a time limit. **Don't run `digest_failed.sh` to try it
out: it sends a real alert.** A dry run and a job stopped by a signal send nothing.

## "The alert says CAPTURE FAILED / session expired"

The stored CBS browser session has gone stale - this is expected to happen every few
months. Fix:
```
./.venv/bin/python ops/cbs_login.py
```
Log in when the browser window opens, then press Return as prompted. No further action
needed; the next scheduled run reuses the refreshed session. The daily login check (above)
is there to say so before a digest does. A session that ends after the roster page was read
gets the same fix: the digest and the `.err` line both name the sign-out. The digest gives
the login command only when CBS answered with its sign-in page.

**`the browser could not read CBS`** is any other browser error: the network is down, or
another Chrome has `data/browser-profile` open. Playwright's own words follow in brackets
(`net::ERR_INTERNET_DISCONNECTED`). Until 2026-12-23 this ended the run in a traceback with
no digest. Since 2026-12-31 a network error is tried once more after five seconds, and an error
that came of CBS sending the browser to its sign-in page is reported as the sign-out it is.

**`reading CBS stopped on an error nobody foresaw`**: most likely the program that drives the
browser crashed. The traceback is in the `.err`; the next run starts a new one.

**A navigation timeout is a different failure.** The message reads `timed out navigating
to <url> after 90000ms x 2 attempt(s)`: CBS was slow, unreachable, or stuck on an
interstitial. The timeout is 90 s with one retry on purpose. Every projections page is
fetched with `?print_rows=9999` (otherwise CBS returns only its top 100 rows), and the
full RB/WR/TE page takes ~33 s to load. Don't tighten it: at 30 s the first scheduled
Friday run (2026-09-04) lost five of eight lineup slots.

## "The alert says a page was refused"

This means the weekly-stats parser (`sffl.cbs_weekly`) met a row shape it doesn't
recognize - most often a manager abbreviation missing from `owner_codes` in
`sources/cbs-weekly.yaml`. The error text **names the offending line** (the first
unmatched row), e.g.:

```
<path>: 1 line(s) contain ' • ' (look like a player row) but do not match the
expected layout ... First offending line: '...'
```

Add the missing code to `owner_codes` and re-run. Do not loosen the matching pattern
itself to "fix" this - the parser refusing a shape it doesn't recognize, instead of
guessing, is deliberate (see the comments in `src/sffl/cbs_weekly.py`).

The other known cause was a player CBS lists at two positions (`Name RB,WR • PIT`): it
refused the whole RB-WR-TE page on Tuesday 2026-11-24, so every RB, WR and TE went
unscored and the waiver block printed `KeyError: 'RB-WR-TE'`. Since
`john/multi-position-rows` a bare comma-joined list of known codes is read. The player is
identified and scored under the FIRST listed code (scoring is the same for RB, WR and TE),
and since `john/empty-multipos` the optimizer may start him in any slot one of his listed
positions fits (an RB,WR player can fill the WR slot). `sffl lineup` still uses CBS's edit-mode
position only. Any other spelling (`RB, WR`, `RB/WR`, `RB,`) is still refused, as is a
name that ends in a position code. When the RB-WR-TE page fails, the waiver block now
says so by name instead of printing a `KeyError`.

A code that looks like a number (`12`) is YAML-parsed as an integer rather than a string.
That is handled - the loader coerces every code with `str()` - so it neither crashes the
command nor silently fails to match. Quoting it (`"12"`) is still clearer.

## "The digest says N STARTING SLOT(S) OPEN ON CBS"

Fewer players are starting on the CBS team page than the league's eight
(`leagues/sffl/2026.yaml` `starters`), counted from the page's starter rows (which its
`ACTIVE: n` footer must agree with). An open slot scores 0 that week, whatever the BEST
LINEUP block says, because that block is the optimum, not what CBS has set. CBS allows it
(5 to 8 active), so nothing else warns. Fill it on CBS by hand: `sffl lineup` refuses a
page whose starter count differs from the plan's ("target lineup has 8 starters but the
page shows 7"), so it can't fill an open slot. The warning heads the digest on every run
that read the roster, including a run where every projections page failed. It doesn't
change the exit code.

**An EMPTY row on the page is not an open slot** (board da76847f). CBS has no lineup slots;
it counts positions. Its team page's own check (`is_roster_legal`, in the page HTML saved
2026-10-20) allows 5 to 8 active players: TQB exactly 1, RB 1 to 4, WR 1 to 4, TE 0 to 4,
K 1, DST 1. The page holds a hidden EMPTY row for every unused place up to each position's
maximum (`display:none`), and one shows as `\tTE\tEMPTY\t...` when a position has nobody
active: on 2026-11-24 four WRs started, no TE, and the footer said `ACTIVE: 8`. That lineup
was full and legal. The digest reads such a row as nobody and says nothing about it (from
`cc352e8` until `john/slot-count` it printed `!! EMPTY TE SLOT ON CBS ... Fill it.`, which
was wrong).

The yaml's slots are the same rule: TQB, RB, WR, FLEX x3, K, DST. The third slot was `WR/TE`
until `john/slot-count`, which let the optimizer clear the WR floor with a TE, a lineup CBS
refuses. No archived week's optimum changed (16 of 16 units, wk06 to wk12).

## "The digest says LOCKED"

Since 2026-12-26 (board 13979830). CBS locks each player five minutes before his own game,
and one whose team has played can't be added or dropped until the week is over (the league's
`/rules` page). So the digest takes a locked player as fixed: a starter keeps his place, a
reserve can't come in, and neither is a drop. `BEST LINEUP YOU CAN STILL SET` is the best one
left; locked players are marked, and their points are still CBS's projection, not the result.

Kickoffs come from the team page this run saved. It prints weekdays only, so the date comes
from `--week1` (or `week1` in the league file) and the page's own week, on Eastern time
whatever the Mac's zone. A player on a bye never locks. On a Tuesday the coming week hasn't
begun, so nobody is locked and no kickoff is needed.

**Pickups** go by CBS's own tag on each free agent, `W (12/30)`: the day he clears. When his
game comes before the next claims run, CBS puts that on the Wednesday after the week. So the
digest offers only those who clear this week, before their own game. That covers all 32 teams,
also the games with none of Jeff's players in them, and claims that would clear too late.

What it can't tell is never taken as "not started". The digest still goes out, with the same
exit code:

- `Couldn't tell which games have started (<why>), so no moves or pickups are suggested`: the
  page shows another week, no kickoff on it could be read, the week-1 date is missing or can't
  be used (in quotes in the league profile, say), or the Mac's clock can't be used.
  `BEST LINEUP IF NO GAME HAS STARTED` is then only that. No readable kickoff at all means CBS
  changed the page: see `cbs_roster.parse_games`.
- `Couldn't read the kickoff for <player>`: only his line, and no teammate or opponent on the
  roster gives it. He stays where he is, marked `kickoff not known`.
- `Left out, as CBS didn't say if he clears in time: <pickup>`: his tag has no date, or an old
  one. Everybody named there means CBS changed the tag: see `gameday.clear_date`.
- `WAIVER TARGETS unavailable: no player on CBS's pages reads as a free agent`: a tag that no
  longer starts with `W` reads as another team's name (`cbs_weekly.classify_avail_tab`). The
  fewest on any RB-WR-TE page saved up to 2026-12-29 was 1,606, so CBS has changed it.

**By hand**, `sffl week` and `sffl lineup` follow the same rules. When `week` can't tell, it says
so in the same words, prints the lineup alone and exits 0. It takes the kickoffs from
`data/captures/roster.txt`, the page the last alert saved (`--team-page` names another), and
prints when that was: a game the NFL moved since isn't seen. Without `--current` it takes who is
starting from that page too (`kickoffs and starters from the team page saved ...`), so a change
you made on CBS since isn't seen either. `the day they clear has passed` means that the
projection pages may be older than the last claims run: save them again. `lineup` reads the page
live, and refuses if that shows another week than `--week` or no kickoff can be read.

A locked starter who is out doesn't make a Friday critical or change the lock screen's title:
nothing can be done about him. The LOCKED line shows him as `Name [Out]`. If his game was
postponed and CBS still prints the old time, that is where it shows: check him on CBS.

`WAIVER TARGETS: none. The players you could drop for one have already played, or are worth
more.` means a pickup would help, but nobody can be dropped for him at a profit.

## Players who won't play

Since 2026-12-31 (board ec25415e). A player CBS lists as Out, inactive, on injured reserve, PUP,
suspended or on the commissioner's exempt list, and one on a bye, is never a start, **whatever his
projection says**. CBS doesn't always set it to zero: 203 of the 2,637 such rows on the archived
pages were above it, the highest a kicker at 8.1. CBS shows the status only as an icon, saved
beside each page as `<page>.icons.json`; `cbs_icons.mark_page` is the one place it is read.

| | Won't play | Doubtful, questionable | Can't tell |
|---|---|---|---|
| Digest | Left out, listed under `EXCLUDED`. A starter on a bye with nobody to replace him stays, at 0.00, marked BYE | Ranked as if he plays; his news is under INTEL | `CBS DESIGNATIONS UNAVAILABLE`, exit 1; one label: `CAN'T READ CBS's label for ...` |
| `sffl week` | Left out: `is O - excluded`, `is on a bye - excluded` | Ranked as if he plays, and named | `CAN'T TELL WHO IS OUT on the K page: ...`, `CAN'T READ CBS's label for ...` |
| `sffl lineup` | `WON'T PLAY, so never a start:` with CBS's reason | Ranked as if he plays, listed under `YOUR CALL` with what the plan does | `CAN'T TELL: ...` |

- **He still counts on the team**, at 0 points: a pickup in his place is worth all of that
  pickup's points, and a claim needs a drop.
- **`lineup` reads the team page's labels live** and the saved projection pages' as well. The team
  page wins. When it shows none but the saved page has him out, he stays out and the plan says so;
  save the projection pages again if he was cleared. `Injuries were checked on CBS's team page
  only for: ...` means that a projections page has no labels beside it.
- **`... STAYS IN and won't play`**: CBS moves players in pairs, and nobody on the bench can take
  his place. Pick somebody up.
- **CBS's plain "Inactive"** (no injury and no week beside it) means Out: on a game day it can be
  all CBS shows for a rested or scratched player. Because it names no week, an old one must not
  count. It is said, and he is ranked as if he plays, when the page was saved on a Tuesday, more
  than three hours before his own kickoff (known for the games Jeff has a player in) or in his bye
  week, or when another label has him inactive in another week: `CAN'T READ CBS's label for ...:
  "Inactive (maybe from last week)"`. In the archive that never happened: all 201 such icons sat on
  a game played or about to start, and none was left on the 8 Tuesday pages.
- **An unknown label or icon on one of Jeff's players is said, never guessed**, and he is ranked as
  if he plays, unless another label has him out. "Roster Exemption" (seen in weeks 10 and 11) is
  one: the team can lift it before the game. A new phrase goes in `cbs_icons._TAGS`. News and
  hot/cold icons say nothing about playing and are left out.
- **`SOME LABELS ... can't be told apart (1 of 1714 rows)`**: the other labels on that page still
  count, and the run doesn't fail. From half the rows on, the page counts as unavailable.
- **`the team page shows no icon beside anybody`** (`lineup`): every archived team page had icons
  on two players or more, so CBS may have changed the page.
- **A DROP marked `(out this week)` or `(on a bye this week)`** costs nothing only because he counts
  0 now. Think twice: on 10-20 the digest named Ja'Marr Chase, who was on his bye.
- **A defense on a bye scores 0.** Until 2026-12-31 it scored 12.00, because CBS's empty bye row
  reads as a shutout. Nine digests between 10-23 and 12-11 offered such a defense as a pickup.
- **A Team QB's bye comes from the defense page** (`cbs_weekly.settle_team_qb_byes`), as CBS's Team
  QB page can print a wrong opponent: on 12-01 it gave a team on its bye a game.

## Where the injury news comes from

Since the StatsDeck switch, `ops/run_alert.sh` runs `sffl injuries-fetch` (no Claude
session, standard library only) and passes `--cbs-designations` to the alert. The feed
(`src/sffl/direct_injuries.py`; the plan is `docs/plans/2026-10-20-replace-statsdeck.md`):

- **nflverse** (the official report, the record). The only source that can fail the fetch.
  It's published once a day, so Friday's digest carries Thursday's report and says "as of".
- **Sleeper** (same-day statuses; cached 24 hours, the digest prints its age) and
  **ESPN's public injury feed** (the news text; at most one call per 12 hours, and switched
  off by `data/cache/espn-off.json` after a refusal). Either can drop out alone; its line
  in `logs/alert-<kind>.log` says why, and the digest goes on without it.
- **CBS's own designations** (Q, D, O, IR, PUP, SUSP), read from the pages' icons by the
  capture itself. An Out, IR, PUP or SUSP label keeps a player out of the recommended
  lineup; a label naming no week benches until CBS removes it.

The fetch is removed before it runs and killed after 300 seconds (`FETCH_TIMEOUT_S`). A
dry run fetches as `--kind manual`: it leaves ESPN out and never touches the scheduled
change state.

**Don't call ESPN by hand within 12 hours of a scheduled run** (`sffl injuries-fetch
--espn`). The 12-hour marker is shared, so the scheduled run would skip ESPN and go out
without its news text. Sleeper and nflverse don't have this limit.

**Rollback.** In `ops/run_alert.sh`, change `INJURY_FEED="${SFFL_INJURY_FEED:-direct}"` to
`statsdeck`: the next run uses `ops/fetch_injuries.sh` (a headless `claude -p` with
StatsDeck's `get_injuries` only) as before the switch. CBS's designations have their own
switch: change the default of `SFFL_CBS_DESIGNATIONS` from 1 to 0. Both stay possible until
StatsDeck is removed (plan section 10).

## "The alert says INJURY DATA UNAVAILABLE"

The injury fetch produced no file, so the digest has its lineup half but no injury news -
and says so, in the message body, rather than printing "no designations on your roster"
the way a genuinely quiet week does. The run exits non-zero. The alert is still sent: a
lineup with no news beats no digest at all.

Read `logs/alert-<kind>.err` (the `WARN` line) and `.log` (the fetch's own lines):

- `WARN: injury fetch killed after 300s`: a source hung. Each request also has its own
  timeouts; check which host was slow before raising the limit.
- `injuries-fetch: nflverse failed (...)`: the official report couldn't be read (GitHub
  down, the file moved or changed shape). Nothing is written on purpose: an empty report
  would read as a clean roster.
- `... under half of the previous run's ...; refusing it as truncated`: nflverse served a
  short week. The next run usually clears it.
- `injuries-fetch: ... is not an earlier injuries-fetch output`: something other than the
  fetcher left a file at that path, and `run_alert.sh` didn't remove it first. Check the
  script wasn't edited.

On the rollback path (`INJURY_FEED=statsdeck`) the messages are `fetch_injuries:` ones:
the session never called the tool, `get_injuries` returned an error or a shape the parser
doesn't know (it knows CLI 2.1.310's `Error: result ... saved to <.txt>` and
`<persisted-output>` pointers), or the session had tools or a mode it shouldn't, which
the script refuses.

Whichever feed runs, the file is removed **before** fetching and again on any failure, so
a failed fetch can never leave the previous run's file to be rendered as today's news.

## "The alert says STALE INJURY DATA"

The injuries file exists and parsed, but is older than an hour - so it was not written by
this run's fetch, and the news in the digest is from an earlier run. Each row carries its
own `reported_date`, so the message can be read with that in mind. This normally means
the fetch step was skipped entirely (`sffl alert --injuries` pointed by hand at an old
file); a *failed* fetch removes the file rather than leaving it behind. The run counts as
degraded and exits non-zero.

## "The digest says older item(s) hidden"

Working as intended. A news feed keeps a player's latest item until there's a newer one,
so for a player nobody has written about lately the newest item is an old one, about a
game already played. Since 2026-10-02 the digest drops intel older than 7 days
(`injuries.INTEL_MAX_AGE_DAYS`, one game cycle) and prints how many it hid, so a hidden
item never reads as a quiet week. Official-report rows are never aged out, and undated
intel is kept, because unknown age is not "old".

## "The alert lists players under NOT EVALUATED"

Working as intended, and deliberately not phrased as advice. Players that could not be
scored used to fall out of the START/SIT diff into the SIT column every single week, which
read as "bench your kicker". They are now named in their own section instead.

**Updated 2026-08-30 (full position coverage).** This section used to say the job captures
"RB/WR/TE only", so "the Team QB, the kicker and the defense are never scored" and a
TQB/K/DST line here is "expected every week". **That is no longer true and should not be
used to dismiss one.** `sffl alert` now captures **four** pages - `RB-WR-TE`, `TQB`, `K`
and `DST`, all four groups defined in `sources/cbs-weekly.yaml` - and scores all eight
starting slots. A kicker under NOT EVALUATED is now a signal, not the weekly norm.

**Four** distinct things are reported there, and telling them apart is the whole point of
the section:

- *Their position is not in the projections page this job captures* - a **permanent**
  scope limit, no reflection on the player. With all four groups wired, no position on a
  legal CBS roster should land here any more; if one does, a group is missing from
  `sources/cbs-weekly.yaml`.
- *Their position IS ordinarily captured, but that page failed to capture or parse on this
  run* - **transient, this-run-only**. The digest also carries a `PROJECTIONS DEGRADED`
  note. Check back next run; if it repeats, read `logs/alert-<kind>.err`.
- *Their position IS captured, that page succeeded, and they still had no projection* - a
  **data problem**. Check the projections capture; a rostered player should have a row.
- *The roster row itself was ambiguous* - a **roster-parsing** problem, not a projections
  problem at all: two roster rows resolved to the same identity key.

The four reasons are `POSITION_NOT_CAPTURED`, `PROJECTION_PAGE_FAILED`,
`PROJECTION_MISSING` and `ROSTER_NAME_AMBIGUOUS` in `src/sffl/alert.py`, which carries the
full rationale for keeping them distinct.

## "The ADD link opened a plain player list"

Each waiver target in the Tuesday and Friday digests carries an ADD link that opens CBS
with the add already staged (`?default_add=<POS>:<id>`): the player's name
under "Tap a name to add him on CBS" in the JarvisOS Feed. Two things to know on the phone:

- **If it lands on a plain player list, tap the link again.** You were probably not
  logged in: CBS sent you through its login page and lost the staged add on the way. The
  second tap goes straight through on the session you now have.
- **The staged add sits in the collapsed TRANSACTION DETAILS bar** at the bottom of the
  page. Tap it to open it and pick the drop.

## "The roster is wrong" (wrong manager's team)

`sffl alert`'s `--team-url` defaults to the bare CBS `/teams` URL with **no team
number** - CBS resolves that to whoever is logged in, which is identity-derived and
can't drift onto another manager's roster. If a numbered `/teams/<N>` URL is ever passed
explicitly, confirm `<N>` is Jeff's team and not another manager's before trusting any
output - a wrong team number captures a different roster and every downstream number is
confidently wrong. There is normally no reason to pass `--team-url` at all.

## "Delivery failed"

`sffl alert` still prints the full digest and exits non-zero when the push itself fails,
so this shows up as `[DELIVERY FAILED] <reason>` in the log, with a real digest above it.
Three distinct causes produce keychain-flavored errors and are easy to mix up:

1. **The scheduled job's keychain read genuinely fails** because the login keychain is
   locked (e.g. the screen was locked long enough for auto-relock, or auto-lock is
   configured aggressively). Fix: unlock it -
   `security unlock-keychain ~/Library/Keychains/login.keychain-db` - or just unlock the
   screen; being logged in to the GUI session normally keeps it unlocked, which is why
   these jobs are LaunchAgents (see "What runs when" above), not LaunchDaemons.
2. **The setup command was run over SSH**, not at the machine - this produces the
   `User interaction is not allowed` error at *setup* time, not at alert time. It is not
   something a scheduled LaunchAgent run will hit (it has GUI-session access an SSH
   session lacks); it only bites the human running `security add-generic-password` by
   hand. Fix: run that command at the machine.
3. **A topic mismatch** between what's in the Keychain and what's configured in the ntfy
   app on the phone - the push succeeds server-side but never reaches the phone because
   nothing is subscribed to that topic. Fix: confirm both sides reference the same topic
   string.
4. **The topic is mixed-case and the ntfy iOS app is silently dropping it** - the
   subscription shows as `?/?` in the app with zero notifications while the server holds
   the messages fine. Fix: switch to an all-lowercase topic on both sides (see
   "First-time setup" step 3).

`topic_from_keychain()` tells these apart rather than guessing: a genuinely missing entry
names the exact `security add-generic-password ... -U` command to create one (see
"First-time setup"), while a **locked** keychain says so explicitly and tells you NOT to
re-create the entry. If you see the create-it message, the entry really is absent; if you
see the unlock message, the entry is fine and creating a new one would only overwrite a
working topic. Any other failure is reported with `security`'s own message and its exit
code, unclassified, rather than being filed under "missing entry".

**`[JOB ALERT FAILED] <reason>`** means the JarvisOS command is missing, crashed, timed
out, refused the call, or lost its Discord post. The ntfy still went (and the Discord post,
except for "its Discord post failed"), but the run exits 1 so it gets fixed. The command's
own words are in `logs/alert-<kind>.err`, and its answer is the `[job-alert] {...}` line in
the `.log`: `why` says what happened. `"send_ntfy": true` alone is not a failure.

**The Discord fallback** goes through the Jarvis poster,
`~/Projects/.worktrees/jarvis-release/bin/discord-post`, and neither channel's failure
skips the other. A failure is its own line in `logs/alert-<kind>.log`,
`[DISCORD DELIVERY FAILED] <reason>` - usually `discord-post exited N`. The poster's own reason goes to `logs/alert-<kind>.err`:
`[discord] not posted: <reason>` for a refusal or a configuration problem (exit 2, e.g.
no webhook in the Keychain), or
`[discord] post to #john-madden failed on message N of M: <status>` when Discord or the
network failed (exit 3). A Discord-only failure still makes the run exit 1, even though
the phone push went out.

## Weekly data collection, and "COLLECT FAILED"

After `sffl alert` has run (never on a dry run), `ops/run_alert.sh` runs
`sffl collect`, which keeps this run's CBS pages before the next run overwrites
`data/captures/`. Added 2026-10-19: Jeff's words, "yes do a fully automatic data
download. you don't need my permission each time for that."

- **What:** the pages this run refreshed (the four weekly groups, the four
  rest-of-season pages when the run took them, the roster, the injury file), plus
  CBS's actual results for a week (`/stats/stats-main/all:<scope>/<wk>:p/standard/stats`):
  Tuesday takes the week just played, Friday takes it again after CBS's stat
  corrections, Sunday takes none. A page older than the run's start is left out
  and named in the unit's `COLLECTED.txt`.
- **Where:** one dated folder per unit (`<date>-<kind>` or `<date>-results`) under
  `wkNN/` - for a Tuesday run's pages, the week they project (the run's `--week` plus
  one), and for results, the week the results are for - in the local archive (`~/Archive/fantasy-football-data/<season>/cbs-weekly/`),
  on the Pi (`Documents/fantasy-football-data/<season>/cbs-weekly/`) and in the
  private data repo (`<season>/cbs/weekly/`), each with a `MANIFEST.sha256`. The data
  repo's top-level manifest gets the new files, and the job commits only those paths
  (`chore: automated: ...`) and pushes main. That commit and push is Jeff's standing
  exception to C&P, for the private data repo only.
- **Never overwrites:** a unit already at a destination is checked against its manifest
  and left alone. Re-running the same day fills in only the missing copies.
- **Auth:** the Pi and GitHub take `~/.ssh/id_ed25519` directly, with no agent and no
  prompt (`BatchMode=yes`). Checked from an empty environment on 2026-10-19.

**If it fails,** the digest has already gone out (when the digest failed too, as with a
signed-out CBS session, the `.err` line says so). The log shows `COLLECT FAILED <where>
<unit>: <reason>`, the `.err` log says `ERROR: weekly data collection failed`, a short
"SFFL data collection FAILED" note goes to Jeff the way the digests do (it says the digest
went out only when the alert before it exited 0: `--alert-rc`), and the job exits
non-zero. A push that failed goes out with the next run's push.

**A note `The league file has a typing mistake`** is no failure: every page was filed. A date
in the league file is in quotes or has a time, or `last_week` isn't a bare number, so it counts
as missing. It comes once; the `.err` log names it on every run (`WARN: ... can't be read`).
Type it bare (preseason runbook, step 13). While `trade_deadline` can't be read the Tuesday
digest has one line in place of its trade tips.

**`COLLECT FAILED archive <unit>: checksum mismatch in <folder>`** means that the mini's own
copy is damaged. The line ends in where a good backup is; what to do is in the preseason
runbook, "End of season" (`The Mac mini's own copy of week 3 is damaged`).

**`COLLECT FAILED check wk<NN>/<unit> <page>: kept, but it may not be this week's`** means
a results page doesn't fit the week's earlier copies or the other weeks. The copy is on
file and the game logs skip it. **`COLLECT FAILED check results: no good copy on file for
week <n>`** means that week still has no results that can be used. Take it by hand while CBS
serves it, on a later day than the bad copy (a day's unit is never overwritten) and never
beside a job: `PYTHONPATH=src ./.venv/bin/python -m sffl.cli collect --results-week <n>`.
After the league's last week a doubtful copy reads `COLLECT SKIPPED check` and sends no
note, as long as that week has a good copy: it is most likely CBS rolling over. The rules are in the preseason runbook, "End of season".

**`COLLECT FAILED commit -: MANIFEST.sha256 ... holds changes this run didn't make`**
means someone edited the data repo's top-level manifest by hand (staged or not). The job
commits that file whole, so it stops rather than publish the edit: it commits only a
manifest that is HEAD's plus its own units' lines. Commit your edit yourself, or undo it
(`git -C ~/Projects/fantasy-football-data checkout HEAD -- MANIFEST.sha256` is fine: the next
run writes its units' lines back), and the next run commits the waiting units.

**`COLLECT FAILED repo <unit>: ... files differ from HEAD`** means a unit the data repo
already committed was changed by hand (a file edited, added or removed). A collected unit
never changes, so the job refuses rather than re-hash it into its commit. Undo it with
`git -C ~/Projects/fantasy-football-data checkout HEAD -- <the unit's path>` (and delete
any file you added there). **`MANIFEST.sha256 line <n> is malformed`** means that line of
the top-level manifest isn't `<sha256>  <path>` (two spaces); fix or remove that line.
**`COLLECT FAILED repo <unit>: git ls-tree failed (exit <n>)`** (or `git status`) means
git didn't answer while the job checked a unit that is already on disk, so it couldn't
tell whether that unit was committed; nothing is copied or committed. Run
`git -C ~/Projects/fantasy-football-data status` to see why (a lock file, a broken
index), fix that, and the next run carries on.
**`fatal: Unable to create '.../fantasy-football-data/.git/index.lock': File exists`**
(in a collect line) means a git in an earlier run was killed mid-write, most likely a
job stopped harder than run_alert.sh's 10 s wait for its running step. First make sure
no git is still running there (`pgrep -fl 'git -C .*fantasy-football-data'` prints
nothing), then remove the stale lock with
`rm ~/Projects/fantasy-football-data/.git/index.lock` and check
`git -C ~/Projects/fantasy-football-data status`; the next run carries on.

To retry by hand, same day, from the repo root:
```
./.venv/bin/python -I ops/run_module.py sffl.cli collect --kind tuesday --week <N> \
  --since <epoch the run started> --results-week <N>
```
`<N>` is the run's own week, as `run_alert.sh` computed it: a Tuesday run's pages land
under week N+1 and its results under week N. `--since 0` takes whatever is in
`data/captures/` now, so check the files' dates first.
`--no-pi`, `--no-repo` and `--no-push` turn a destination off. `--backfill-weeks 1-5`
captures past weeks' projections and results as CBS serves them today.

## What is deliberately NOT automated

The alert **recommends, it never acts**. Waiver-wire submission and lineup edits stay
strictly read-only: `sffl alert` reads the roster and projections, composes a digest,
and pushes it - it never submits a claim or changes a lineup on CBS. Every start/sit or
waiver decision the digest surfaces is still Jeff's to execute by hand.
