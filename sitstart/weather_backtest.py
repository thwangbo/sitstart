"""Weather backtest: does wind, rain or snow change scoring beyond what Vegas already prices in?

For every outdoor (or open-roof) regular-season game 2015-2025:
  - weather over the 3 hours from kickoff, from Open-Meteo's historical archive (free, no key)
  - game total minus the closing Vegas total (nflverse games.csv)
  - passing and rushing efficiency: actual minus expected fantasy points per team-game
    (ffopportunity's expected points account for down, distance and field position, not weather,
    so the gap shows what weather did to efficiency), plus pass attempts vs the team's season average.

Run: python -m sitstart.weather_backtest  (GitHub Actions; the archive isn't reachable from everywhere)
Writes backtest/WEATHER.md and backtest/weather.json.
"""

from __future__ import annotations

import csv
import io
import json
import statistics
import sys
import time
import urllib.request
from collections import defaultdict
from datetime import timedelta
from pathlib import Path

from .schedule import GAMES_URL, eastern_to_utc
from .stadiums import STADIUMS

ARCHIVE = ("https://archive-api.open-meteo.com/v1/archive?latitude={lat}&longitude={lon}&start_date={start}"
           "&end_date={end}&hourly=temperature_2m,precipitation,rain,snowfall,wind_speed_10m,wind_gusts_10m"
           "&wind_speed_unit=mph&precipitation_unit=inch&temperature_unit=fahrenheit&timezone=UTC")
EP_URL = "https://github.com/ffverse/ffopportunity/releases/download/latest-data/ep_weekly_{season}.csv"
SEASONS = range(2015, 2026)
WINDOW_HOURS = 3


def get(url: str, timeout: int = 120) -> bytes:
    for attempt in range(4):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "sitstart-backtest"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except Exception as e:
            if attempt == 3:
                raise
            print(f"  retry after {e}", file=sys.stderr)
            time.sleep(10 * (attempt + 1))
    return b""


def game_weather(hourly: dict, kickoff_iso: str) -> dict | None:
    """Mean wind/gusts/temp and total rain/snow over the window starting at kickoff (UTC, on the hour)."""
    idx = {t: i for i, t in enumerate(hourly["time"])}
    start = kickoff_iso[:13] + ":00"
    if start not in idx:
        return None
    i = idx[start]
    sl = slice(i, i + WINDOW_HOURS)
    vals = lambda k: [v for v in hourly[k][sl] if v is not None]
    if not vals("wind_speed_10m"):
        return None
    return {"wind": statistics.mean(vals("wind_speed_10m")), "gust": max(vals("wind_gusts_10m") or [0]),
            "temp": statistics.mean(vals("temperature_2m") or [0]), "rain": sum(vals("rain")),
            "snow": sum(vals("snowfall")), "precip": sum(vals("precipitation"))}


def buckets(w: dict) -> dict[str, str]:
    return {
        "wind": "<10 mph" if w["wind"] < 10 else "10-14 mph" if w["wind"] < 15 else "15-19 mph" if w["wind"] < 20 else "20+ mph",
        "gust": "<25 mph" if w["gust"] < 25 else "25-34 mph" if w["gust"] < 35 else "35+ mph",
        "rain": "none" if w["rain"] < 0.01 else "light (<0.1 in)" if w["rain"] < 0.1 else "moderate (0.1-0.3 in)" if w["rain"] < 0.3 else "heavy (0.3+ in)",
        "snow": "none" if w["snow"] < 0.05 else "light (<0.5 in)" if w["snow"] < 0.5 else "0.5-2 in" if w["snow"] < 2 else "2+ in",
        "temp": "50F+" if w["temp"] >= 50 else "33-49F" if w["temp"] > 32 else "32F or colder",
    }


def summarize(vals: list[float]) -> dict:
    n = len(vals)
    if not n:
        return {"n": 0}
    mean = statistics.mean(vals)
    se = statistics.pstdev(vals) / n ** 0.5 if n > 1 else None
    return {"n": n, "mean": round(mean, 2), "se": round(se, 2) if se else None}


def run(out_dir: str = "backtest") -> dict:
    games = list(csv.DictReader(io.StringIO(get(GAMES_URL).decode("utf-8"))))
    games = [g for g in games if g["season"].isdigit() and int(g["season"]) in SEASONS and g["game_type"] == "REG"
             and g["roof"] in ("outdoors", "open") and g["total"] not in ("", "NA") and g["total_line"] not in ("", "NA")]
    print(f"{len(games)} outdoor/open-roof games", file=sys.stderr)

    # Weather: one archive call per stadium for its date range
    by_stadium = defaultdict(list)
    for g in games:
        by_stadium[g["stadium_id"]].append(g)
    weather, missing = {}, defaultdict(int)
    for sid, gs in sorted(by_stadium.items()):
        st = STADIUMS.get(sid)
        if not st:
            missing[sid] += len(gs)
            continue
        days = sorted(g["gameday"] for g in gs)
        url = ARCHIVE.format(lat=st[0], lon=st[1], start=days[0], end=days[-1])
        hourly = json.loads(get(url))["hourly"]
        for g in gs:
            ko = eastern_to_utc(g["gameday"], g["gametime"])
            w = game_weather(hourly, ko.strftime("%Y-%m-%dT%H"))
            if w:
                weather[g["game_id"]] = w
        print(f"  {sid}: {len(gs)} games", file=sys.stderr)
        time.sleep(1)

    # Usage: passing/rushing actual vs expected per team-game
    eff = {}
    for season in SEASONS:
        try:
            text = get(EP_URL.format(season=season)).decode("utf-8")
        except Exception as e:
            print(f"  no ep data for {season}: {e}", file=sys.stderr)
            continue
        acc = defaultdict(lambda: defaultdict(float))
        for r in csv.DictReader(io.StringIO(text)):
            k = (r["game_id"], r["posteam"])
            f = lambda c: float(r[c]) if r.get(c) not in (None, "", "NA") else 0.0
            acc[k]["pass"] += f("pass_fantasy_points")
            acc[k]["pass_exp"] += f("pass_fantasy_points_exp")
            acc[k]["rush"] += f("rush_fantasy_points")
            acc[k]["rush_exp"] += f("rush_fantasy_points_exp")
            acc[k]["att"] += f("pass_attempt")
            acc[k]["season"] = season
        avg_att = defaultdict(list)
        for (gid, team), v in acc.items():
            avg_att[(season, team)].append(v["att"])
        for (gid, team), v in acc.items():
            v["att_vs_avg"] = v["att"] - statistics.mean(avg_att[(season, team)])
            eff[(gid, team)] = dict(v)

    results = {}
    for dim in ("wind", "gust", "rain", "snow", "temp"):
        groups = defaultdict(lambda: {"total": [], "pass": [], "rush": [], "att": []})
        for g in games:
            w = weather.get(g["game_id"])
            if not w:
                continue
            b = buckets(w)[dim]
            groups[b]["total"].append(float(g["total"]) - float(g["total_line"]))
            for team in (g["away_team"], g["home_team"]):
                e = eff.get((g["game_id"], team))
                if e:
                    groups[b]["pass"].append(e["pass"] - e["pass_exp"])
                    groups[b]["rush"].append(e["rush"] - e["rush_exp"])
                    groups[b]["att"].append(e["att_vs_avg"])
        results[dim] = {b: {k: summarize(v) for k, v in m.items()} for b, m in groups.items()}

    out = {"games": len(games), "with_weather": len(weather), "missing_stadiums": dict(missing), "results": results}
    Path(out_dir).mkdir(exist_ok=True)
    Path(out_dir, "weather.json").write_text(json.dumps(out, indent=1))
    Path(out_dir, "WEATHER.md").write_text(report(out))
    return out


ORDER = {"wind": ["<10 mph", "10-14 mph", "15-19 mph", "20+ mph"], "gust": ["<25 mph", "25-34 mph", "35+ mph"],
         "rain": ["none", "light (<0.1 in)", "moderate (0.1-0.3 in)", "heavy (0.3+ in)"],
         "snow": ["none", "light (<0.5 in)", "0.5-2 in", "2+ in"], "temp": ["50F+", "33-49F", "32F or colder"]}


def report(out: dict) -> str:
    fmt = lambda s: (f'{s["mean"]:+.1f} (±{2 * s["se"]:.1f})' if s.get("se") else f'{s["mean"]:+.1f}') if s.get("n") else "–"
    lines = ["# Weather backtest", "",
             f'{out["with_weather"]} of {out["games"]} outdoor/open-roof regular-season games, 2015-2025, with weather '
             "over the 3 hours from kickoff (Open-Meteo archive).", "",
             "Columns: **Total vs line** = final combined points minus the closing Vegas total (per game). "
             "**Pass eff / Rush eff** = actual minus expected fantasy points per team-game (ffopportunity; full-PPR "
             "scale). **Pass att** = pass attempts vs the team's season average. ± is a 95% range.", ""]
    for dim, order in ORDER.items():
        res = out["results"].get(dim, {})
        lines += [f"## {dim.capitalize()}", "", "| Bucket | Games | Total vs line | Team-games | Pass eff | Rush eff | Pass att |",
                  "|---|---|---|---|---|---|---|"]
        for b in order:
            r = res.get(b)
            if not r:
                continue
            lines.append(f'| {b} | {r["total"]["n"]} | {fmt(r["total"])} | {r["pass"]["n"]} | {fmt(r["pass"])} | '
                         f'{fmt(r["rush"])} | {fmt(r["att"])} |')
        lines.append("")
    if out["missing_stadiums"]:
        lines.append("Stadiums without coordinates (skipped): " + ", ".join(f"{k} ({v})" for k, v in out["missing_stadiums"].items()))
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    o = run()
    print(report(o))
