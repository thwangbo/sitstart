"""Weather flags for this week's outdoor games (context only: they never change Score or Stats).

Forecast: Open-Meteo (free, no key), hourly, averaged over the 3 hours from kickoff at the
stadium. Vegas totals already price in most weather, so flags are a heads-up for close calls.
Thresholds come from the 2015-2025 weather backtest (backtest/WEATHER.md).
"""

from __future__ import annotations

import json
import sys
import urllib.request
from datetime import datetime, timedelta, timezone

from .stadiums import STADIUMS

FORECAST = ("https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}"
            "&hourly=temperature_2m,precipitation_probability,precipitation,rain,snowfall,wind_speed_10m,wind_gusts_10m"
            "&wind_speed_unit=mph&precipitation_unit=inch&temperature_unit=fahrenheit&timezone=UTC&forecast_days=10")
WINDOW_HOURS = 3
HORIZON_DAYS = 7          # forecasts further out aren't worth flagging

# Thresholds over the game window, from the 2015-2025 backtest (outdoor games, observed weather):
#   20+ mph sustained: totals 6.2 under the line, 3.6 fewer pass attempts per team
#   gusts 25-34 mph:   totals 2.8 under, passing efficiency down
#   0.1-0.3 in rain:   totals 4.5 under, passing 1.6 pts/team below expected; under 0.1 in: no effect
#   any snow:          2.7-4.6 fewer pass attempts per team, more rushing (small sample: 42 games)
#   cold alone:        no reliable effect, so not flagged
WIND, HIGH_WIND = 15.0, 20.0        # mph, mean sustained
GUST = 25.0                          # mph, max gust
RAIN, HEAVY_RAIN = 0.10, 0.30        # inches over the window, with RAIN_PROB
RAIN_PROB = 60                       # % max probability in the window
SNOW, HEAVY_SNOW = 0.25, 1.0         # inches over the window


def window(hourly: dict, kickoff: datetime) -> dict | None:
    start = kickoff.replace(minute=0, second=0, microsecond=0).strftime("%Y-%m-%dT%H:00")
    times = hourly.get("time") or []
    if start not in times:
        return None
    i = times.index(start)
    sl = slice(i, i + WINDOW_HOURS)
    vals = lambda k: [v for v in (hourly.get(k) or [])[sl] if v is not None]
    if not vals("wind_speed_10m"):
        return None
    return {"wind": round(sum(vals("wind_speed_10m")) / len(vals("wind_speed_10m")), 1),
            "gust": round(max(vals("wind_gusts_10m") or [0]), 1),
            "rain": round(sum(vals("rain")), 2), "snow": round(sum(vals("snowfall")), 2),
            "precip_prob": max(vals("precipitation_probability") or [0]),
            "temp": round(sum(vals("temperature_2m") or [0]) / max(1, len(vals("temperature_2m"))))}


def classify(w: dict) -> list[str]:
    flags = []
    if w["wind"] >= HIGH_WIND:
        flags.append("High wind")
    elif w["wind"] >= WIND or w["gust"] >= GUST:
        flags.append("Windy")
    if w["snow"] >= HEAVY_SNOW:
        flags.append("Heavy snow")
    elif w["snow"] >= SNOW:
        flags.append("Snow")
    elif w["rain"] >= HEAVY_RAIN and w["precip_prob"] >= RAIN_PROB:
        flags.append("Heavy rain")
    elif w["rain"] >= RAIN and w["precip_prob"] >= RAIN_PROB:
        flags.append("Rain")
    return flags


def describe(w: dict) -> str:
    parts = [f'{w["wind"]:.0f} mph wind (gusts {w["gust"]:.0f})', f'{w["temp"]}°F']
    if w["snow"] >= 0.1:
        parts.append(f'{w["snow"]:.1f} in snow')
    elif w["rain"] >= 0.02:
        parts.append(f'{w["rain"]:.2f} in rain ({w["precip_prob"]}% chance)')
    return ", ".join(parts)


def _get(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "sitstart-weather"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def game_flags(games: dict[str, dict], now: datetime | None = None, fetch=_get) -> dict[str, dict]:
    """{team: {"flags", "detail", "roof", "stadium", "as_of"}} for this week's games.
    Domes: nothing. Unknown stadium: {"unknown": True}. Games already started or more than
    HORIZON_DAYS out: skipped."""
    now = now or datetime.now(timezone.utc)
    out, cache = {}, {}
    seen = {}
    for team, g in games.items():
        gid = g.get("game_id")
        if gid in seen:
            if seen[gid]:
                out[team] = seen[gid]
            continue
        ko = datetime.fromisoformat(g["kickoff_utc"])
        info = None
        st = STADIUMS.get(g.get("stadium_id") or "")
        if not st:
            info = {"unknown": True}
        elif st[2] == "dome" or (g.get("roof") in ("dome", "closed") and st[2] != "retractable"):
            info = None
        elif ko <= now or ko - now > timedelta(days=HORIZON_DAYS):
            info = None
        else:
            key = (st[0], st[1])
            try:
                if key not in cache:
                    cache[key] = fetch(FORECAST.format(lat=st[0], lon=st[1]))["hourly"]
                w = window(cache[key], ko)
            except Exception as e:
                print(f"Warning: no forecast for {st[3]} ({e})", file=sys.stderr)
                w = None
            if w:
                info = {"flags": classify(w), "detail": describe(w), "stadium": st[3],
                        "roof": "retractable" if st[2] == "retractable" else "outdoor",
                        "as_of": now.isoformat(timespec="minutes"), **w}
        seen[gid] = info
        if info:
            out[team] = info
    return out
