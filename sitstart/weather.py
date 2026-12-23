"""Weather flags for this week's outdoor games (context only: they never change Score or Stats).

Forecast: hourly, averaged over the 3 hours from kickoff at the stadium. Open-Meteo first (free, no
key; one request for all stadiums), but it limits requests per address and GitHub's machines share
theirs, so any game it doesn't answer for comes from the National Weather Service, then from the last
good forecast (data/weather_latest.json, up to SAVED_HOURS old). Vegas totals already price in most weather, so flags are a heads-up for close calls.
Thresholds come from the 2015-2025 weather backtest (backtest/WEATHER.md).
"""

from __future__ import annotations

import json
import re
import sys
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .stadiums import STADIUMS

FORECAST = ("https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}"
            "&hourly=temperature_2m,precipitation_probability,precipitation,rain,snowfall,wind_speed_10m,wind_gusts_10m"
            "&wind_speed_unit=mph&precipitation_unit=inch&temperature_unit=fahrenheit&timezone=UTC&forecast_days=10")
NWS_POINT = "https://api.weather.gov/points/{lat:.4f},{lon:.4f}"
SAVED_HOURS = 24          # how old a saved forecast may be when both services fail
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


def _get(url: str):
    req = urllib.request.Request(url, headers={"User-Agent": "sitstart-weather (github.com/thwangbo/sitstart)",
                                               "Accept": "application/geo+json, application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def _nws_values(prop: dict | None, hours: list[datetime], spread: bool = False) -> list[float]:
    """An NWS grid series ([{"validTime": "2026-12-25T18:00:00+00:00/PT6H", "value": 3.1}]) at each hour.
    spread: the value is a total over its period, so an hour gets its share."""
    out = []
    for h in hours:
        for v in (prop or {}).get("values") or []:
            start, _, dur = v["validTime"].partition("/")
            m = re.fullmatch(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:\d+M)?)?", dur)
            n = max(1, int(m.group(1) or 0) * 24 + int(m.group(2) or 0)) if m else 1
            t = datetime.fromisoformat(start)
            if t <= h < t + timedelta(hours=n):
                if v.get("value") is not None:
                    out.append(v["value"] / n if spread else v["value"])
                break
    return out


def nws_window(grid: dict, kickoff: datetime) -> dict | None:
    """The same numbers as window(), from National Weather Service gridpoint data (metric)."""
    p = grid.get("properties") or {}
    h0 = kickoff.replace(minute=0, second=0, microsecond=0)
    hours = [h0 + timedelta(hours=i) for i in range(WINDOW_HOURS)]
    wind = _nws_values(p.get("windSpeed"), hours)
    temp = _nws_values(p.get("temperature"), hours)
    if not wind or not temp:
        return None
    mph, inch = 0.621371, 1 / 25.4
    snow = sum(_nws_values(p.get("snowfallAmount"), hours, spread=True)) * inch
    wet = sum(_nws_values(p.get("quantitativePrecipitation"), hours, spread=True)) * inch   # melted total, snow included
    return {"wind": round(sum(wind) / len(wind) * mph, 1),
            "gust": round(max(_nws_values(p.get("windGust"), hours) or wind) * mph, 1),
            "rain": 0.0 if snow >= 0.1 else round(wet, 2), "snow": round(snow, 2),
            "precip_prob": round(max(_nws_values(p.get("probabilityOfPrecipitation"), hours) or [0])),
            "temp": round(sum(temp) / len(temp) * 9 / 5 + 32)}


def _open_meteo(need: dict[str, tuple], fetch) -> dict[str, dict]:
    """{game_id: window} from one request covering every stadium."""
    places = sorted({(st[0], st[1]) for st, _ in need.values()})
    r = fetch(FORECAST.format(lat=",".join(str(a) for a, _ in places), lon=",".join(str(b) for _, b in places)))
    by = dict(zip(places, [x["hourly"] for x in (r if isinstance(r, list) else [r])]))
    out = {gid: window(by[(st[0], st[1])], ko) for gid, (st, ko) in need.items() if (st[0], st[1]) in by}
    return {g: w for g, w in out.items() if w}


def _nws(need: dict[str, tuple], fetch) -> dict[str, dict]:
    out, grids = {}, {}
    for gid, (st, ko) in need.items():
        try:
            key = (st[0], st[1])
            if key not in grids:
                grids[key] = fetch(fetch(NWS_POINT.format(lat=st[0], lon=st[1]))["properties"]["forecastGridData"])
            w = nws_window(grids[key], ko)
            if w:
                out[gid] = w
        except Exception as e:
            print(f"Warning: no National Weather Service forecast for {st[3]} ({e})", file=sys.stderr)
    return out


def forecasts(need: dict[str, tuple], now: datetime, fetch=_get, saved: dict | None = None) -> dict[str, dict]:
    """{game_id: {window numbers, "as_of", "source"}} for {game_id: (stadium, kickoff)}."""
    out = {}
    stamp = now.isoformat(timespec="minutes")
    for source, load in (("Open-Meteo", _open_meteo), ("National Weather Service", _nws)):
        left = {g: v for g, v in need.items() if g not in out}
        if not left:
            break
        try:
            out.update({g: {**w, "as_of": stamp, "source": source} for g, w in load(left, fetch).items()})
        except Exception as e:
            print(f"Warning: no {source} forecast ({e})", file=sys.stderr)
    for g in need:
        old = (saved or {}).get(g)
        if g not in out and old and now - datetime.fromisoformat(old["as_of"]) <= timedelta(hours=SAVED_HOURS):
            out[g] = old
    return out


def game_flags(games: dict[str, dict], now: datetime | None = None, fetch=_get,
               saved_path: str | Path | None = None) -> dict[str, dict]:
    """{team: {"flags", "detail", "roof", "stadium", "as_of", "source"}} for this week's games.
    Domes: nothing. Unknown stadium: {"unknown": True}. No forecast from any source: {"missing": True, "stadium"}.
    Games already started or more than HORIZON_DAYS out: skipped."""
    now = now or datetime.now(timezone.utc)
    need, unknown, teams = {}, set(), {}
    for team, g in games.items():
        gid = g.get("game_id")
        teams[team] = gid
        ko = datetime.fromisoformat(g["kickoff_utc"])
        st = STADIUMS.get(g.get("stadium_id") or "")
        if not st:
            if g.get("roof") not in ("dome", "closed"):
                unknown.add(gid)
        elif st[2] == "dome" or (g.get("roof") in ("dome", "closed") and st[2] != "retractable"):
            continue
        elif now < ko <= now + timedelta(days=HORIZON_DAYS):
            need[gid] = (st, ko)
    saved = {}
    if saved_path:
        try:
            saved = json.loads(Path(saved_path).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
    got = forecasts(need, now, fetch, saved) if need else {}
    if saved_path and need:
        Path(saved_path).write_text(json.dumps(got, indent=1), encoding="utf-8")
    info = {gid: {"unknown": True} for gid in unknown}
    for gid, (st, _) in need.items():
        w = got.get(gid)
        info[gid] = ({"flags": classify(w), "detail": describe(w), "stadium": st[3],
                      "roof": "retractable" if st[2] == "retractable" else "outdoor", **w}
                     if w else {"missing": True, "stadium": st[3]})
    return {team: info[gid] for team, gid in teams.items() if gid in info}
