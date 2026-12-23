# Asst GM (sitstart): dynasty lineup, trade and waiver helper for Sleeper

Pulls your dynasty Superflex league from Sleeper and the NFL schedule from nflverse, then saves a JSON snapshot for the scoring model (step 3). It's free, needs no API keys, and uses only the Python standard library.

For you and every player on your roster, it pulls:
- League scoring settings and starting slots.
- Your lineup as set for this week, plus bench, taxi, IR and your opponent's lineup.
- **Projected points in your league's exact scoring.** Sleeper's projected stat lines are multiplied by your `scoring_settings`, with Sleeper's own half-PPR number kept as a cross-check.
- **Opponent, kickoff time and Vegas implied team total.**
- **Bye and lock status:** players whose game has kicked off are marked `[locked]`.
- Warnings for empty slots, starters on bye, starters who are Out, and players in slots they can't fill.

## Run it on Windows

1. Install Python 3.10 or newer if you don't have it. In PowerShell, run `py --version`. If that fails, run `winget install Python.Python.3.12`.
2. Unzip this folder, e.g. to `Documents\sitstart`.
3. In PowerShell:

```powershell
cd $HOME\Documents\sitstart
py -m sitstart --username YOUR_SLEEPER_USERNAME
```

Output is saved to `data\sleeper_2026_wk10.json` and `data\sleeper_latest.json`.

If you're in more than one dynasty Superflex league, it lists them and asks for `--league-id <id>`.

## Options

| Flag | Default | Use |
| --- | --- | --- |
| `--username` | required | Your Sleeper username |
| `--league-id` | auto-detected | Pick a league when you have several |
| `--week` | current NFL week | Look at a past or future week |
| `--season` | current season | |
| `--out` | `data` | Where snapshots go |
| `--no-projections` | off | Skip Sleeper projections |

## Tests

```powershell
py -m unittest discover -s tests
```

## Things to check on your first real run

- **The `Projections:` line.** It should say `app` with a few hundred players. `v1` means the fallback endpoint worked. `none` means neither endpoint returned data; everything else still runs.
- **Projected points vs Sleeper's app.** For a few starters, `proj` should be close to what Sleeper shows. Small differences are expected where your league's scoring differs from standard half-PPR.
- **Byes** should match this week's actual byes (Week 10: CHI, DEN, PHI, TB).

## How the score works

**Score = 50% Sleeper projection + 50% expert consensus.** Sleeper's projected stat lines are scored with your league's settings. The expert half comes from this week's FantasyPros consensus rankings (free, via DynastyProcess). A consensus WR12 gets the 12th-best WR projection, which puts ranks on the same points scale. If the consensus file hasn't updated for the current week yet, the score falls back to Sleeper alone, and the page says so.

The 50/50 weight comes from the Weeks 1–9 backtest (`backtest/REPORT.md`). Across all 108 team-weeks in the league:
- Blends beat either source alone by about 0.4–0.5 points per team-week.
- Any weight from 0.4 to 0.9 performed about the same.

To re-run the backtest, go to **Actions**, then **Backtest**, then **Run workflow**.

## Automatic runs on GitHub

`.github/workflows/lineup.yml` runs the check four times a week:

- Tuesday midday and evening, plus Wednesday morning.
- Thursday at 6:07 AM, 10:07 AM and 2:37 PM PT, before Thursday night kickoff.
- Saturday at 11:07 AM and 7:07 PM PT.
- Sunday at 1:10, 4:10, 6:40 and 8:40 AM PT. GitHub often starts scheduled runs hours late, so each check has earlier backups.

Each run does three things:
1. Publishes the results page to `https://thwangbo.github.io/sitstart/`.
2. Saves the snapshot in `data/`, which builds a history for the weekly grader.
3. Sends a phone alert through [ntfy](https://ntfy.sh), but only when a recommendation or a starter's status changes.

To run it on demand, go to the repo's **Actions** tab, choose **Lineup check**, then **Run workflow**.

Settings it uses:
- **Secret `NTFY_TOPIC`:** your private alert topic. Keep it secret; anyone who knows it can read your alerts.
- **Variable `SLEEPER_USERNAME`:** optional. It defaults to `thwangbo`.

## Notes

- The player list (~5 MB) is cached in `.cache` for 24 hours, and the schedule for 6 hours.
- Sleeper's projections endpoints are undocumented. The connector tries `api.sleeper.com` first, then the old `api.sleeper.app/v1` path, which started returning empty data in September 2026.
- If the schedule can't be downloaded, the run continues with bye and lock checks turned off.

## Close calls news file

`data/news_latest.json` is written by a scheduled Claude task the evening before games, never by the app. The app reads it on
every refresh and ignores anything for another week or older than 5 days.

```json
{"season": "2026", "week": 16, "checked": "<UTC ISO time>",
 "players": {"<sleeper player_id>": [
   {"dir": "up|down|info", "key": "qb|role|health|weather|matchup (optional)", "text": "one plain sentence",
    "short": "optional, under 60 characters", "source": "Outlet", "url": "https://...", "ts": "<UTC ISO time published>"}]}}
```

`up` and `down` show on the comparison card; `info` only on the player's page. `key` ties the item to a concern the app already
found, so it isn't listed twice.
