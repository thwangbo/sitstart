"""Should a game-day refresh run now? Called every 15 minutes on game days; prints run=true|false.

A refresh runs when
  - a kickoff is under 75 minutes away and nothing has run inside that window. Inactives come out 90
    minutes before kickoff, but Sleeper takes a while to show them: in Weeks 14-15 all five late status
    changes were still missing 82-91 minutes out;
  - a kickoff is under 40 minutes away and nothing has run inside that window (the last look);
  - games are in progress and the last run is 28+ minutes old (live scores);
  - a game slot has just finished and nothing has run since (final scores).
Kickoff times come from the schedule copy each run saves (data/schedule_{season}.csv).
"""

from __future__ import annotations

import csv
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .schedule import eastern_to_utc

PRE_CHECKS = ((timedelta(minutes=40), "last injury check"), (timedelta(minutes=75), "inactives"))
GAME_LENGTH = timedelta(hours=3, minutes=45)
LIVE_EVERY = timedelta(minutes=28)
FINAL_WINDOW = timedelta(hours=2, minutes=15)


def kickoffs(schedule_csv: str, now: datetime) -> list[datetime]:
    out = set()
    for r in csv.DictReader(schedule_csv.splitlines()):
        if not r.get("gameday"):
            continue
        try:
            k = eastern_to_utc(r["gameday"], r.get("gametime") or "13:00")
        except Exception:
            continue
        if abs(k - now) <= timedelta(days=1):
            out.add(k)
    return sorted(out)


def decide(kicks: list[datetime], last: datetime | None, now: datetime) -> tuple[bool, str]:
    for k in kicks:
        for window, what in PRE_CHECKS:
            if k - window <= now < k and (last is None or last < k - window):
                return True, f"{what} for the {k:%H:%M} UTC kickoff"
    if any(k <= now <= k + GAME_LENGTH for k in kicks) and (last is None or now - last >= LIVE_EVERY):
        return True, "games in progress"
    for k in kicks:
        end = k + GAME_LENGTH
        if end <= now <= end + FINAL_WINDOW and (last is None or last < end):
            return True, f"final scores for the {k:%H:%M} UTC kickoff"
    return False, "nothing due"


def main(data_dir: str = "data", now: datetime | None = None) -> int:
    now = now or datetime.now(timezone.utc)
    d = Path(data_dir)
    files = sorted(d.glob("schedule_*.csv"))
    try:
        last = datetime.fromisoformat(json.loads((d / "sleeper_latest.json").read_text())["generated_at"])
    except Exception:
        last = None
    run, why = (True, "no saved schedule") if not files else decide(kickoffs(files[-1].read_text(), now), last, now)
    print(f"run={'true' if run else 'false'}")
    print(f"Gate: {why} (last refresh {last:%Y-%m-%d %H:%M} UTC)" if last else f"Gate: {why}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(*sys.argv[1:2]))
