"""Playoff race: standings, remaining schedule and simulated playoff/bye odds.

Each team's score in each remaining regular-season week is projected from its best healthy
lineup under Sleeper's projections for that week (league scoring), blended 70/30 with its
average actual score this season, then simulated as a normal draw with the team's own
week-to-week spread (shrunk halfway to the league's). Head-to-head results come from
Sleeper's pre-set matchups; leagues with a median game also award a win to the top half
of scores each week. Seeds go by wins, then points for, as Sleeper does.

A week already in progress uses actual points for players whose games have kicked off.
"""

from __future__ import annotations

import random
import statistics
from datetime import datetime, timezone

from .projections import fetch_projections, league_points

INJURED = ("Out", "IR", "PUP", "Sus", "Doubtful")
ELIGIBLE = {"FLEX": ("RB", "WR", "TE"), "SUPER_FLEX": ("QB", "RB", "WR", "TE"), "REC_FLEX": ("WR", "TE"),
            "WRRB_FLEX": ("WR", "RB")}
PROJ_WEIGHT = 0.7


def best_total(player_ids, slots: list[str], pts: dict[str, float], positions: dict[str, str]) -> float:
    """Best lineup total: fill the strictest slots first."""
    pool = sorted(((pts.get(p, 0.0), p) for p in player_ids if positions.get(p)), reverse=True)
    used, total = set(), 0.0
    order = sorted(slots, key=lambda s: len(ELIGIBLE.get(s, (s,))))
    for slot in order:
        ok = ELIGIBLE.get(slot, (slot,))
        for v, p in pool:
            if p not in used and positions.get(p) in ok:
                used.add(p)
                total += v
                break
    return total


def _sd(values: list[float]) -> float | None:
    return statistics.pstdev(values) if len(values) >= 3 else None


def simulate(teams: dict, weeks: list[dict], playoff_teams: int, byes: int, median_game: bool,
             me: int, sims: int = 10000, seed: int = 7) -> dict:
    """teams: {rid: {"wins", "fpts"}}; weeks: [{"week", "mean": {rid}, "sd": {rid}, "pairs": [(a, b)]}]."""
    rng = random.Random(seed)
    rids = list(teams)
    made = {r: 0 for r in rids}
    bye = {r: 0 for r in rids}
    seed_sum = {r: 0 for r in rids}
    my_seed = [0] * (len(rids) + 1)
    wins_sum = {r: 0.0 for r in rids}
    cond = {"win_all": [0, 0], "lose_all": [0, 0]}
    game = {(w["week"]): [0, 0] for w in weeks}          # my head-to-head wins per week
    for _ in range(sims):
        wins = {r: float(teams[r]["wins"]) for r in rids}
        pf = {r: float(teams[r]["fpts"]) for r in rids}
        my_h2h = []
        for w in weeks:
            score = {r: rng.gauss(w["mean"][r], w["sd"][r]) for r in rids}
            for r in rids:
                pf[r] += score[r]
            for a, b in w["pairs"]:
                if score[a] >= score[b]:
                    wins[a] += 1
                else:
                    wins[b] += 1
                if me in (a, b):
                    won = (score[a] >= score[b]) == (me == a)
                    my_h2h.append(won)
                    game[w["week"]][0] += won
                    game[w["week"]][1] += 1
            if median_game:
                ranked = sorted(rids, key=lambda r: -score[r])
                for r in ranked[:len(rids) // 2]:
                    wins[r] += 1
        order = sorted(rids, key=lambda r: (-wins[r], -pf[r]))
        for i, r in enumerate(order):
            seed_sum[r] += i + 1
            if r == me:
                my_seed[i + 1] += 1
            wins_sum[r] += wins[r]
            if i < playoff_teams:
                made[r] += 1
            if i < byes:
                bye[r] += 1
        if my_h2h:
            key = "win_all" if all(my_h2h) else "lose_all" if not any(my_h2h) else None
            if key:
                cond[key][0] += me in order[:playoff_teams]
                cond[key][1] += 1
    return {
        "playoff_pct": {r: made[r] / sims for r in rids},
        "bye_pct": {r: bye[r] / sims for r in rids},
        "avg_seed": {r: seed_sum[r] / sims for r in rids},
        "avg_wins": {r: wins_sum[r] / sims for r in rids},
        "if_win_all": cond["win_all"][0] / cond["win_all"][1] if cond["win_all"][1] else None,
        "if_lose_all": cond["lose_all"][0] / cond["lose_all"][1] if cond["lose_all"][1] else None,
        "game_win": {wk: (v[0] / v[1] if v[1] else None) for wk, v in game.items()},
        "my_seed": {k: my_seed[k] / sims for k in range(1, len(rids) + 1) if my_seed[k]},
    }


def clinch_status(teams: dict, rid: int, games_left: int, places: int) -> str | None:
    """'clinched' / 'eliminated' by math alone (points-for tiebreaks count as still open), else None."""
    mine = teams[rid]["wins"]
    can_catch = sum(1 for r, t in teams.items() if r != rid and t["wins"] + games_left >= mine)
    if can_catch < places:
        return "clinched"
    surely_ahead = sum(1 for r, t in teams.items() if r != rid and t["wins"] > mine + games_left)
    if surely_ahead >= places:
        return "eliminated"
    return None


def build_playoff_report(client, snap, ctx: dict, schedule=None, now: datetime | None = None,
                         sims: int = 10000) -> dict | None:
    """None once the regular season is over (or the league has no playoff settings)."""
    now = now or datetime.now(timezone.utc)
    lid = snap.league["league_id"]
    league = client.get(f"league/{lid}") or {}
    st = league.get("settings") or {}
    p_start = int(st.get("playoff_week_start") or 0)
    week = int(snap.week)
    if not p_start or week >= p_start:
        return None
    playoff_teams = int(st.get("playoff_teams") or 6)
    byes = 2 if playoff_teams == 6 else 0
    median_game = bool(st.get("league_average_match"))
    per_week = 2 if median_game else 1

    rosters = client.get(f"league/{lid}/rosters") or []
    users = {u["user_id"]: u for u in client.get(f"league/{lid}/users") or []}
    teams = {}
    for r in rosters:
        s = r.get("settings") or {}
        u = users.get(r.get("owner_id")) or {}
        name = ((u.get("metadata") or {}).get("team_name") or u.get("display_name") or f"Team {r['roster_id']}").strip()
        out = set(r.get("reserve") or [])
        players = [p for p in (r.get("players") or []) if p not in out and
                   ((ctx["players"].get(p) or {}).get("injury_status") not in INJURED)]
        teams[r["roster_id"]] = {"name": name, "wins": s.get("wins", 0), "losses": s.get("losses", 0),
                                 "ties": s.get("ties", 0),
                                 "fpts": (s.get("fpts") or 0) + (s.get("fpts_decimal") or 0) / 100,
                                 "players": players}
    played = max((t["wins"] + t["losses"] + t["ties"]) for t in teams.values()) // per_week
    first = max(week, played + 1)
    sim_weeks = list(range(first, p_start))
    if not sim_weeks:
        return None

    # Season history: each team's actual weekly scores, for its average and spread
    history = {rid: [] for rid in teams}
    for w in range(1, played + 1):
        for m in client.get(f"league/{lid}/matchups/{w}") or []:
            if m.get("roster_id") in history and m.get("points") is not None:
                history[m["roster_id"]].append(float(m["points"]))
    all_scores = [x for v in history.values() for x in v]
    league_sd = _sd(all_scores) or 25.0
    league_avg = statistics.mean(all_scores) if all_scores else None

    scoring = snap.league.get("scoring_settings") or {}
    positions = ctx["positions"]
    slots = ctx["slots"]
    weeks = []
    for w in sim_weeks:
        raw, _ = fetch_projections(client.get_url, snap.season, w)
        pts = {pid: v["proj_pts"] for pid, v in league_points(raw, scoring, positions).items()}
        matchups = client.get(f"league/{lid}/matchups/{w}") or []
        by_mid = {}
        for m in matchups:
            if m.get("matchup_id"):
                by_mid.setdefault(m["matchup_id"], []).append(m["roster_id"])
        pairs = [tuple(v) for v in by_mid.values() if len(v) == 2]
        mean, sd = {}, {}
        in_progress = False
        live = {m["roster_id"]: m for m in matchups}
        for rid, t in teams.items():
            hist = history[rid]
            team_sd = _sd(hist)
            spread = (0.5 * team_sd + 0.5 * league_sd) if team_sd else league_sd
            m = live.get(rid) or {}
            started = [p for p in (m.get("starters") or []) if p and p != "0"]
            kicked = [p for p in started if schedule is not None and w == week and
                      schedule.is_locked((ctx["players"].get(p) or {}).get("team"), now)]
            if kicked:   # week in progress: banked points plus projections for the rest
                in_progress = True
                banked = sum(float((m.get("players_points") or {}).get(p) or 0) for p in kicked)
                rest = sum(pts.get(p, 0.0) for p in started if p not in kicked)
                full = sum(pts.get(p, 0.0) for p in started) or 1.0
                mean[rid] = banked + rest
                sd[rid] = spread * (rest / full) ** 0.5
                continue
            proj = best_total(t["players"], slots, pts, positions)
            avg = statistics.mean(hist) if hist else proj
            mean[rid] = PROJ_WEIGHT * proj + (1 - PROJ_WEIGHT) * avg if proj > 0 else avg
            sd[rid] = spread
        weeks.append({"week": w, "mean": mean, "sd": sd, "pairs": pairs, "in_progress": in_progress})

    me = snap.me["roster_id"]
    res = simulate(teams, weeks, playoff_teams, byes, median_game, me, sims)
    standing = sorted(teams, key=lambda r: (-teams[r]["wins"], -teams[r]["fpts"]))
    games_left = len(weeks) * per_week
    rows = [{"roster_id": r, "name": teams[r]["name"], "wins": teams[r]["wins"], "losses": teams[r]["losses"],
             "status": clinch_status(teams, r, games_left, playoff_teams),
             "bye_status": clinch_status(teams, r, games_left, byes) if byes else None,
             "avg_seed": round(res["avg_seed"][r], 1),
             "fpts": round(teams[r]["fpts"], 1), "rank": i + 1, "playoff_pct": round(res["playoff_pct"][r], 3),
             "bye_pct": round(res["bye_pct"][r], 3), "avg_wins": round(res["avg_wins"][r], 1),
             "me": r == me} for i, r in enumerate(standing)]
    remaining = []
    for w in weeks:
        opp = next((b if a == me else a for a, b in w["pairs"] if me in (a, b)), None)
        remaining.append({"week": w["week"], "opponent": teams[opp]["name"] if opp else None,
                          "opp_rank": standing.index(opp) + 1 if opp else None,
                          "my_proj": round(w["mean"].get(me, 0), 1),
                          "opp_proj": round(w["mean"].get(opp, 0), 1) if opp else None,
                          "win_pct": round(res["game_win"].get(w["week"]) or 0, 3),
                          "in_progress": w["in_progress"]})
    mine = next(x for x in rows if x["me"])
    return {
        "generated_at": snap.generated_at, "week": week, "playoff_week_start": p_start,
        "playoff_teams": playoff_teams, "byes": byes, "median_game": median_game, "sims": sims,
        "weeks_simulated": sim_weeks, "league_avg": round(league_avg, 1) if league_avg else None,
        "standings": rows, "me": mine, "remaining": remaining,
        "if_win_all": round(res["if_win_all"], 3) if res["if_win_all"] is not None else None,
        "if_lose_all": round(res["if_lose_all"], 3) if res["if_lose_all"] is not None else None,
        "my_seed": {str(k): round(v, 3) for k, v in res["my_seed"].items()},
    }
