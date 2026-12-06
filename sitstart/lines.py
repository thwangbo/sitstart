"""Vegas lines on the Lineup: each team's implied points, ranked against the week's slate, and line moves.

Implied team total = game over/under split by the spread (TEN -3.5 in a 45.5 game -> 24.5).
The app refreshes 12 times a day, so it keeps the first line it saw for each game this week
(data/lines_latest.json) and flags big moves, which usually mean news: a QB out, wind, a
defender back. Display only; Score is unchanged.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

TOTAL_MOVE = 3.0      # game over/under
IMPLIED_MOVE = 2.5    # one team's implied points (catches spread moves the total hides)
PT = ZoneInfo("America/Los_Angeles")


def track(path: Path, season: int, week: int, games: dict[str, dict], now: datetime | None = None) -> dict[str, dict]:
    """Update the first/last line per game and return {team: vegas card}. `games` is Schedule.games."""
    now = now or datetime.now(timezone.utc)
    try:
        saved = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        saved = {}
    seen = saved.get("games", {}) if saved.get("season") == season and saved.get("week") == week else {}
    for g in games.values():
        if g.get("total_line") is None or g.get("spread_line") is None:
            continue
        line = {"total": g["total_line"], "spread": g["spread_line"], "ts": now.isoformat(timespec="minutes")}
        rec = seen.setdefault(g["game_id"], {"first": line})
        rec["last"] = line
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps({"season": season, "week": week, "games": seen}, indent=0), encoding="utf-8")

    ranked = sorted((t for t, g in games.items() if g.get("implied_total") is not None),
                    key=lambda t: -games[t]["implied_total"])
    n = len(ranked)
    out = {}
    for team, g in games.items():
        if g.get("implied_total") is None:
            continue
        rank = ranked.index(team) + 1
        margin = g["spread_line"] if g["home"] else -g["spread_line"]      # + = this team favored
        card = {"implied": g["implied_total"], "total": g["total_line"], "margin": margin,
                "rank": rank, "of": n,
                "tier": "good" if rank <= n / 3 else "bad" if rank > n - n / 3 else "mid"}
        first = (seen.get(g["game_id"]) or {}).get("first")
        if first:
            f_margin = first["spread"] if g["home"] else -first["spread"]
            f_implied = round(first["total"] / 2 + f_margin / 2, 1)
            card.update({"first_total": first["total"], "first_implied": f_implied, "first_seen": first["ts"],
                         "move_total": round(g["total_line"] - first["total"], 1),
                         "move_implied": round(g["implied_total"] - f_implied, 1)})
            card["flag"] = abs(card["move_total"]) >= TOTAL_MOVE or abs(card["move_implied"]) >= IMPLIED_MOVE
        out[team] = card
    return out


def seen_day(ts: str | None) -> str:
    try:
        return datetime.fromisoformat(ts).astimezone(PT).strftime("%a")
    except (TypeError, ValueError):
        return ""


def describe(team: str, v: dict) -> str:
    """'TEN is expected to score 24.5 (8th most of 28) in a 45.5-point game, favored by 3.5.
    Total down 3.5 since Wed (49.0).'"""
    fav = (f"favored by {v['margin']:g}" if v["margin"] > 0 else f"a {abs(v['margin']):g}-point underdog"
           if v["margin"] < 0 else "a pick'em")
    s = (f"{team} is expected to score {v['implied']:.1f} ({_ord(v['rank'])} most of {v['of']}) in a "
         f"{v['total']:g}-point game, {fav}.")
    if v.get("flag"):
        day = seen_day(v.get("first_seen"))
        parts = []
        if v["move_total"]:
            parts.append(f"total {'up' if v['move_total'] > 0 else 'down'} {abs(v['move_total']):g} (was {v['first_total']:g})")
        if v["move_implied"]:
            parts.append(f"{team}'s points {'up' if v['move_implied'] > 0 else 'down'} {abs(v['move_implied']):g} "
                         f"(was {v['first_implied']:.1f})")
        moved = "; ".join(p for p in parts if p)
        if moved:
            s += f" Line moved since {day or 'earlier this week'}: {moved}."
    return s


def _ord(n: int) -> str:
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"
