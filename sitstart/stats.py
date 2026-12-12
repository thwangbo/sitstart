"""Advanced-stats view (shadow mode): usage-based expected points x Vegas matchup.

Expected fantasy points (xFP) come from ffverse's ffopportunity model, which values
every target, carry and pass attempt by down, distance, field position and air yards.
xFP measures a player's role, which predicts next week better than his actual points:
it ignores touchdown luck. It's scored here with your league's settings.

    stat_pts  = recency-weighted xFP over his last 4 games  x  matchup factor
    matchup   = 1 + 0.5 x (team implied total / average implied total this week - 1)
    stat_adj  = stat_pts / score - 1, capped at +/-15%

Shadow mode: stat_adj is shown and logged but doesn't change recommendations until
the weekly report card shows it beats the main score.
"""

from __future__ import annotations

import csv
import io

EP_URL = "https://github.com/ffverse/ffopportunity/releases/download/latest-data/ep_weekly_{season}.csv"
POSITIONS = ("QB", "RB", "WR", "TE")
RECENCY_WEIGHTS = (0.4, 0.3, 0.2, 0.1)  # most recent game first
CAP = 0.15
MIN_GAMES = 2

# ffopportunity expected columns -> Sleeper scoring keys
EXP_TO_SCORING = {
    "pass_yards_gained_exp": "pass_yd",
    "pass_touchdown_exp": "pass_td",
    "pass_interception_exp": "pass_int",
    "pass_two_point_conv_exp": "pass_2pt",
    "rush_yards_gained_exp": "rush_yd",
    "rush_touchdown_exp": "rush_td",
    "rush_two_point_conv_exp": "rush_2pt",
    "receptions_exp": "rec",
    "rec_yards_gained_exp": "rec_yd",
    "rec_touchdown_exp": "rec_td",
    "rec_two_point_conv_exp": "rec_2pt",
}
REC_BONUS = {"TE": "bonus_rec_te", "RB": "bonus_rec_rb", "WR": "bonus_rec_wr"}


def _f(v) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def expected_points(row: dict, scoring: dict) -> float:
    pts = sum(_f(row.get(col)) * float(scoring.get(key, 0) or 0) for col, key in EXP_TO_SCORING.items())
    bonus = REC_BONUS.get(row.get("position") or "")
    if bonus and scoring.get(bonus):
        pts += _f(row.get("receptions_exp")) * float(scoring[bonus])
    return pts


def parse_ep(csv_text: str, scoring: dict) -> dict[str, list[tuple[int, float]]]:
    """{nfl_gsis_id: [(week, xFP in league scoring), ...]} for QB/RB/WR/TE, sorted by week."""
    out: dict[str, list[tuple[int, float]]] = {}
    for r in csv.DictReader(io.StringIO(csv_text)):
        if r.get("position") not in POSITIONS or not r.get("player_id"):
            continue
        try:
            wk = int(r["week"])
        except (KeyError, ValueError):
            continue
        out.setdefault(r["player_id"], []).append((wk, expected_points(r, scoring)))
    for v in out.values():
        v.sort()
    return out


def parse_gsis_map(ids_csv_text: str) -> dict[str, str]:
    """nfl gsis_id -> sleeper_id (from DynastyProcess db_playerids.csv)."""
    out = {}
    for r in csv.DictReader(io.StringIO(ids_csv_text)):
        g, s = (r.get("gsis_id") or "").strip(), (r.get("sleeper_id") or "").strip()
        if g and s and g != "NA" and s != "NA":
            out[g] = s
    return out


def recent_games(history: list[tuple[int, float]], before_week: int) -> list[list]:
    """[[week, xfp], ...] for the games used, newest first."""
    return [[wk, round(x, 1)] for wk, x in [h for h in history if h[0] < before_week][-len(RECENCY_WEIGHTS):][::-1]]


def recent_xfp(history: list[tuple[int, float]], before_week: int) -> tuple[float | None, int, float | None]:
    """(weighted xFP, games used, trend). Trend = last 2 games' avg minus the 2 before, in points."""
    games = [x for wk, x in history if wk < before_week][-len(RECENCY_WEIGHTS):][::-1]  # newest first
    if not games:
        return None, 0, None
    w = RECENCY_WEIGHTS[:len(games)]
    val = sum(g * wt for g, wt in zip(games, w)) / sum(w)
    trend = None
    if len(games) >= 4:
        trend = round((games[0] + games[1]) / 2 - (games[2] + games[3]) / 2, 1)
    return round(val, 2), len(games), trend


def matchup_factor(team: str | None, games: dict[str, dict]) -> float:
    totals = [g["implied_total"] for g in games.values() if isinstance(g.get("implied_total"), (int, float))]
    g = games.get(team or "")
    if not totals or not g or not isinstance(g.get("implied_total"), (int, float)):
        return 1.0
    avg = sum(totals) / len(totals)
    return round(1 + 0.5 * (g["implied_total"] / avg - 1), 3)


def stat_estimates(ep: dict[str, list[tuple[int, float]]], gsis_to_sleeper: dict[str, str], before_week: int,
                   games: dict[str, dict], players: dict[str, dict]) -> dict[str, dict]:
    """{sleeper_id: {"stat_pts", "xfp", "games", "trend", "matchup"}} for players with history."""
    out = {}
    for gsis, hist in ep.items():
        sid = gsis_to_sleeper.get(gsis)
        if not sid:
            continue
        xfp, n, trend = recent_xfp(hist, before_week)
        if xfp is None:
            continue
        team = (players.get(sid) or {}).get("team")
        m = matchup_factor(team, games)
        out[sid] = {"stat_pts": round(xfp * m, 2), "xfp": xfp, "games": n, "trend": trend, "matchup": m,
                    "recent": recent_games(hist, before_week)}
    return out


def stat_adjustment(score: float | None, est: dict | None) -> float | None:
    """Capped fractional adjustment the stats view would apply to `score`, or None if not enough data."""
    if not est or est.get("games", 0) < MIN_GAMES or not isinstance(score, (int, float)) or score < 1.0:
        return None
    adj = est["stat_pts"] / score - 1
    return round(max(-CAP, min(CAP, adj)), 3)


def actual_points(row: dict, scoring: dict) -> float:
    """The same plays scored by what actually happened, in league scoring (no fumbles on passes)."""
    pts = sum(_f(row.get(col[:-4])) * float(scoring.get(key, 0) or 0) for col, key in EXP_TO_SCORING.items())
    bonus = REC_BONUS.get(row.get("position") or "")
    if bonus and scoring.get(bonus):
        pts += _f(row.get("receptions")) * float(scoring[bonus])
    pts += (_f(row.get("rec_fumble_lost")) + _f(row.get("rush_fumble_lost"))) * float(scoring.get("fum_lost", 0) or 0)
    return pts


def _opponent(game_id: str, team: str) -> str:
    parts = (game_id or "").split("_")
    if len(parts) < 4:
        return ""
    away, home = parts[2], parts[3]
    return home if team == away else away


def usage_profiles(csv_text: str, scoring: dict, gsis_to_sleeper: dict[str, str], wanted: set[str]) -> dict[str, dict]:
    """Game-by-game usage for the Sleeper ids in `wanted`:
    {sleeper_id: {"games": [{week, opp, team, xfp, pts, tgt, tgt_share, ay_share, car, car_share, att, rec, td, xtd}],
                  "season": {xfp, pts, td, xtd, games}}}
    Shares are of the player's team in that game."""
    rows = [r for r in csv.DictReader(io.StringIO(csv_text)) if r.get("position") in POSITIONS]
    team = {}
    for r in rows:
        t = team.setdefault((r.get("game_id"), r.get("posteam")), [0.0, 0.0, 0.0])
        t[0] += _f(r.get("rec_attempt"))
        t[1] += _f(r.get("rush_attempt"))
        t[2] += max(0.0, _f(r.get("rec_air_yards")))
    out: dict[str, dict] = {}
    for r in rows:
        sid = gsis_to_sleeper.get(r.get("player_id") or "")
        if not sid or sid not in wanted:
            continue
        try:
            wk = int(r["week"])
        except (KeyError, ValueError):
            continue
        tg, ca, ay = team.get((r.get("game_id"), r.get("posteam")), [0.0, 0.0, 0.0])
        share = lambda x, tot: round(100 * x / tot) if tot > 0 else None
        out.setdefault(sid, {"games": []})["games"].append({
            "week": wk, "team": r.get("posteam"), "opp": _opponent(r.get("game_id"), r.get("posteam")),
            "xfp": round(expected_points(r, scoring), 1), "pts": round(actual_points(r, scoring), 1),
            "tgt": int(_f(r.get("rec_attempt"))), "tgt_share": share(_f(r.get("rec_attempt")), tg),
            "ay_share": share(max(0.0, _f(r.get("rec_air_yards"))), ay),
            "car": int(_f(r.get("rush_attempt"))), "car_share": share(_f(r.get("rush_attempt")), ca),
            "opp_share": share(_f(r.get("rush_attempt")) + _f(r.get("rec_attempt")), ca + tg),
            "att": int(_f(r.get("pass_attempt"))), "rec": int(_f(r.get("receptions"))),
            "cmp": int(_f(r.get("pass_completions"))), "pass_yd": int(_f(r.get("pass_yards_gained"))),
            "pass_td": int(_f(r.get("pass_touchdown"))), "int": int(_f(r.get("pass_interception"))),
            "rush_yd": int(_f(r.get("rush_yards_gained"))), "rec_yd": int(_f(r.get("rec_yards_gained"))),
            "td": int(_f(r.get("total_touchdown"))), "xtd": round(_f(r.get("total_touchdown_exp")), 1)})
    for p in out.values():
        p["games"].sort(key=lambda g: g["week"])
        g = p["games"]
        p["season"] = {"games": len(g), "xfp": round(sum(x["xfp"] for x in g) / len(g), 1),
                       "pts": round(sum(x["pts"] for x in g) / len(g), 1),
                       "td": sum(x["td"] for x in g), "xtd": round(sum(x["xtd"] for x in g), 1)}
    return out


def position_averages(csv_text: str) -> dict[str, dict[str, float]]:
    """League-wide rates by position this season, volume-weighted (for 'vs NFL average' comparisons):
    QB cmp% and yards per attempt; RB yards per carry; WR/TE yards per catch and per target."""
    tot: dict[str, dict[str, float]] = {}
    for r in csv.DictReader(io.StringIO(csv_text)):
        pos = r.get("position")
        if pos not in POSITIONS:
            continue
        t = tot.setdefault(pos, {})
        for k in ("pass_attempt", "pass_completions", "pass_yards_gained", "rush_attempt", "rush_yards_gained",
                  "rec_attempt", "receptions", "rec_yards_gained"):
            t[k] = t.get(k, 0.0) + _f(r.get(k))
    div = lambda a, b: round(a / b, 2) if b else None
    out = {}
    for pos, t in tot.items():
        out[pos] = {k: v for k, v in {
            "cmp": div(100 * t.get("pass_completions", 0), t.get("pass_attempt", 0)) if pos == "QB" else None,
            "ypa": div(t.get("pass_yards_gained", 0), t.get("pass_attempt", 0)) if pos == "QB" else None,
            "ypc": div(t.get("rush_yards_gained", 0), t.get("rush_attempt", 0)) if pos in ("RB", "QB") else None,
            "ypr": div(t.get("rec_yards_gained", 0), t.get("receptions", 0)) if pos in ("WR", "TE", "RB") else None,
            "ypt": div(t.get("rec_yards_gained", 0), t.get("rec_attempt", 0)) if pos in ("WR", "TE", "RB") else None,
        }.items() if v is not None}
    return out
