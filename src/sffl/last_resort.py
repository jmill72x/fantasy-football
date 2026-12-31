"""The alert that says a digest failed. `python -I ops/run_module.py
sffl.last_resort --kind sunday --why crashed [--game-day Saturday]`, run by
ops/digest_failed.sh when `sffl alert` ended with nothing sent.

`sffl alert` turns every failure it foresees into a digest that says so. This
is for the rest: a crash, a hang the job had to stop, code that won't load.
Until 2026-12-31 those left a line in a log and Jeff heard nothing, so an old
digest still looked good.

It imports only `sffl.notify` (standard library), never `sffl.cli`: whatever
broke the digest must not break this too. The words are fixed here. What went
wrong is one of WHYS, never an error's own text, which could quote a page, an
address or a token.
"""

import argparse
import sys

DAYS = ("Wednesday", "Thursday", "Friday", "Saturday")

WHYS = {
    "crashed": "It stopped on an error nobody foresaw.",
    "hung": "It got stuck and was stopped at its time limit.",
    # ops/run_gameday.sh could not tell whether a digest is due.
    "unsure": "The check that starts it stopped on an error nobody foresaw.",
}


def words(kind, why, game_day=None):
    """(title, body, severity)."""
    if game_day:
        title, name = "SFFL %s game day" % game_day, "%s game-day" % game_day
    else:
        title = "SFFL %s" % kind.title()
        name = kind.title()
    if why == "unsure":
        body = ("There may be no %s digest. If one of your players has a game "
                "today, check your lineup on CBS before it starts." % name)
    elif kind == "tuesday":
        body = ("The Tuesday digest failed, so there are no waiver tips. "
                "Claims run tonight: look at the free agents on CBS yourself.")
    else:
        body = ("The %s digest failed, so nothing checked your lineup. Don't "
                "go by an older digest: players may have been ruled out since. "
                "Check your lineup on CBS before the next kickoff." % name)
    return (title + ": digest failed",
            "%s\n\n%s It is not tried again. The job's log has the cause, for "
            "John." % (body, WHYS[why]),
            "warning" if kind == "tuesday" else "critical")


def main(argv=None):
    """0: at least one channel took it. 1: none did."""
    from sffl.notify import deliver

    ap = argparse.ArgumentParser(prog="sffl.last_resort")
    ap.add_argument("--kind", required=True,
                    choices=["tuesday", "friday", "sunday"])
    ap.add_argument("--why", required=True, choices=sorted(WHYS))
    ap.add_argument("--game-day", choices=DAYS, default=None)
    args = ap.parse_args(argv)
    title, body, severity = words(args.kind, args.why, args.game_day)
    print("%s\n\n%s" % (title, body))
    sent = []
    deliver("digest-failed", title, body, severity=severity,
            on_sent=lambda: sent.append(True))
    return 0 if sent else 1


if __name__ == "__main__":
    sys.exit(main())
