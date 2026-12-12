"""Game-day keeper: dispatches lineup refreshes at the right times without relying on GitHub's cron.

GitHub's schedule trigger is unreliable (runs hours late, some never created; on Dec 10, 2026
none fired for 19 hours). workflow_dispatch is reliable, and a workflow may dispatch another
with its own token. So during game weeks one job stays up, checks the clock every 5 minutes,
and dispatches lineup.yml when gate.decide() says a refresh is due (after inactives, every ~30
minutes during games, after finals). Before its 6-hour job limit it starts its successor, as long
as a kickoff is within KEEP_HOURS. While up it also refreshes if nothing has run for STALE_HOURS.
Any lineup run starts the keeper if none is up.

    python -m sitstart.keeper          run the watch loop (gameday.yml)
    python -m sitstart.keeper --start  start the keeper if games are near and none is running
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .gate import GAME_LENGTH, decide, kickoffs
from .schedule import eastern_to_utc

REPO = "thwangbo/sitstart"
# Stay up while a kickoff is this close. 62h bridges Thursday night -> Sunday (59h once the Thursday
# game's window closes). In season that keeps the keeper up all week except ~4 hours late Monday
# night (Monday night -> Thursday is 66h); after the last regular-season game it rests.
KEEP_HOURS = 62
STALE_HOURS = 12         # while up, refresh if nothing has run for this long (at least twice a day)
LOOP_MINUTES = 340       # job limit is 360
CHECK_EVERY = 300        # seconds


def gh(*args: str) -> str:
    return subprocess.run(["gh", *args], check=True, capture_output=True, text=True).stdout


def all_kickoffs(data_dir: Path) -> list[datetime]:
    files = sorted(data_dir.glob("schedule_*.csv"))
    if not files:
        return []
    import csv
    out = set()
    for r in csv.DictReader(files[-1].read_text().splitlines()):
        try:
            out.add(eastern_to_utc(r["gameday"], r.get("gametime") or "13:00"))
        except Exception:
            pass
    return sorted(out)


def games_near(kicks: list[datetime], now: datetime, hours: float = KEEP_HOURS) -> bool:
    return any(now - GAME_LENGTH - timedelta(hours=2) <= k <= now + timedelta(hours=hours) for k in kicks)


def last_refresh() -> tuple[datetime | None, bool]:
    """(start time of the newest lineup run that didn't fail, whether one is queued or running)."""
    runs = json.loads(gh("api", f"repos/{REPO}/actions/workflows/lineup.yml/runs?per_page=10",
                         "-q", "[.workflow_runs[] | {created_at, status, conclusion}]"))
    busy = any(r["status"] in ("queued", "in_progress", "waiting", "pending") for r in runs)
    ok = [r for r in runs if r["status"] != "completed" or r["conclusion"] == "success"]
    last = datetime.fromisoformat(ok[0]["created_at"].replace("Z", "+00:00")) if ok else None
    return last, busy


def keeper_running() -> bool:
    runs = json.loads(gh("api", f"repos/{REPO}/actions/workflows/gameday.yml/runs?per_page=5",
                         "-q", "[.workflow_runs[] | .status]"))
    return any(s in ("queued", "in_progress", "waiting", "pending") for s in runs)


def start(data_dir: Path, now: datetime | None = None) -> str:
    now = now or datetime.now(timezone.utc)
    if not games_near(all_kickoffs(data_dir), now):
        return f"no games within {KEEP_HOURS} hours"
    if keeper_running():
        return "keeper already up"
    gh("workflow", "run", "gameday.yml", "--repo", REPO, "--ref", "main")
    return "keeper started"


def watch(data_dir: Path) -> None:
    began = datetime.now(timezone.utc)
    kicks = all_kickoffs(data_dir)
    while True:
        now = datetime.now(timezone.utc)
        if now - began >= timedelta(minutes=LOOP_MINUTES):
            break
        if not games_near(kicks, now):
            print(f"{now:%a %H:%M} UTC: no games within {KEEP_HOURS}h, stopping")
            return
        try:
            last, busy = last_refresh()
            run, why = decide([k for k in kicks if abs(k - now) <= timedelta(days=1)], last, now)
            if not run and (last is None or now - last >= timedelta(hours=STALE_HOURS)):
                run, why = True, f"no refresh for {STALE_HOURS}+ hours"
            if run and not busy:
                gh("workflow", "run", "lineup.yml", "--repo", REPO, "--ref", "main")
                print(f"{now:%a %H:%M} UTC: refresh dispatched ({why})", flush=True)
        except subprocess.CalledProcessError as e:
            print(f"{now:%a %H:%M} UTC: GitHub API error, retrying next check ({e.stderr.strip()[:200]})", flush=True)
        time.sleep(CHECK_EVERY)
    # hand over to a successor before the job limit
    if games_near(kicks, datetime.now(timezone.utc)):
        gh("workflow", "run", "gameday.yml", "--repo", REPO, "--ref", "main")
        print("successor keeper dispatched")


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    data_dir = Path("data")
    if "--start" in argv:
        try:
            print(start(data_dir))
        except subprocess.CalledProcessError as e:
            print(f"Keeper not started ({e.stderr.strip()[:200]})", file=sys.stderr)
        return 0
    watch(data_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
