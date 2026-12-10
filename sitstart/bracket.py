"""Playoff mode: where you stand in Sleeper's winners bracket.

Sleeper's league/{id}/winners_bracket is a list of matches:
    {"r": round, "m": match id, "t1": roster_id, "t2": roster_id, "w": winner, "l": loser,
     "t1_from": {"w"|"l": match id}, "t2_from": ..., "p": placement (1 = title game, 3 = 3rd place...)}
Bye teams are placed straight into round 2. Seeds come from the final regular-season standings
(wins, then points for), as Sleeper seeds them.
"""

from __future__ import annotations


def weeks_for_round(r: int, p_start: int, rounds: int, round_type: int = 0) -> list[int]:
    """round_type 0: one week per round; 1: two-week championship; 2: two weeks per round."""
    if round_type == 2:
        return [p_start + 2 * (r - 1), p_start + 2 * (r - 1) + 1]
    w = p_start + r - 1
    return [w, w + 1] if round_type == 1 and r == rounds else [w]


def round_for_week(week: int, p_start: int, rounds: int, round_type: int = 0) -> int | None:
    for r in range(1, rounds + 1):
        if week in weeks_for_round(r, p_start, rounds, round_type):
            return r
    return None


def round_name(r: int, rounds: int, placement=None) -> str:
    if placement and placement != 1:
        return f"{_ord(placement)}-place game"
    return {0: "Championship", 1: "Semifinal", 2: "Quarterfinal"}.get(rounds - r, f"Round {r}")


def seeds_from_rosters(rosters: list[dict], n: int) -> dict[int, int]:
    def key(r):
        s = r.get("settings") or {}
        return (-(s.get("wins") or 0), -((s.get("fpts") or 0) + (s.get("fpts_decimal") or 0) / 100))
    return {r["roster_id"]: i + 1 for i, r in enumerate(sorted(rosters, key=key)[:n])}


def build(bracket: list[dict], rosters: list[dict], names: dict[int, str], me: int, week: int,
          p_start: int, playoff_teams: int, round_type: int = 0) -> dict:
    """Everything the Today card needs. status: pending | playing | bye | eliminated | champion | out."""
    seeds = seeds_from_rosters(rosters, playoff_teams)
    if not bracket:
        return {"status": "pending", "week": week, "my_seed": seeds.get(me)}
    rounds = max(m["r"] for m in bracket)
    cur_r = round_for_week(week, p_start, rounds, round_type) or rounds
    by_id = {m["m"]: m for m in bracket}

    def team(rid):
        return {"roster_id": rid, "name": names.get(rid, f"Team {rid}"), "seed": seeds.get(rid)} if rid else None

    def side(m, k):
        rid = m.get(k)
        if rid:
            return team(rid)
        src = m.get(f"{k}_from") or {}
        mid = src.get("w") or src.get("l")
        sm = by_id.get(mid)
        if not sm:
            return None
        a, b = team(sm.get("t1")), team(sm.get("t2"))
        how = "Winner" if "w" in src else "Loser"
        if a and b:
            return {"roster_id": None, "name": f"{how} of {_label(a)} vs {_label(b)}", "seed": None}
        return {"roster_id": None, "name": f"{round_name(sm['r'], rounds, sm.get('p')).lower()} {how.lower()}"
                .capitalize(), "seed": None}

    def feeds(m, kind):
        return next((x for x in bracket if (x.get("t1_from") or {}).get(kind) == m["m"]
                     or (x.get("t2_from") or {}).get(kind) == m["m"]), None)

    def other(m):
        return side(m, "t2") if m.get("t1") == me else side(m, "t1")

    rounds_out = []
    for r in range(1, rounds + 1):
        ms = []
        for m in sorted((x for x in bracket if x["r"] == r), key=lambda x: (x.get("p") or 0, x["m"])):
            ms.append({"m": m["m"], "p": m.get("p"), "t1": side(m, "t1"), "t2": side(m, "t2"), "w": m.get("w"),
                       "mine": me in (m.get("t1"), m.get("t2"))})
        rounds_out.append({"r": r, "name": round_name(r, rounds), "weeks": weeks_for_round(r, p_start, rounds, round_type),
                           "matches": ms})
    base = {"week": week, "round": cur_r, "rounds": rounds, "round_name": round_name(cur_r, rounds),
            "my_seed": seeds.get(me), "bracket": rounds_out}

    mine = [m for m in bracket if me in (m.get("t1"), m.get("t2"))]
    if not mine and seeds.get(me) is None:
        return {**base, "status": "out"}
    title_win = next((m for m in mine if m.get("p") == 1 and m.get("w") == me), None)
    if title_win:
        return {**base, "status": "champion"}
    current = next((m for m in mine if m["r"] == cur_r), None)
    lost_main = any(m.get("l") == me and m.get("p") in (None, 1) for m in mine)
    if current is None:
        if not lost_main and not any(m["r"] < cur_r for m in mine):   # bye: placed into a later round
            nxt = min((m for m in mine if m["r"] > cur_r), key=lambda m: m["r"], default=None)
            return {**base, "status": "bye",
                    "next": {"round_name": round_name(nxt["r"], rounds), "weeks": weeks_for_round(nxt["r"], p_start, rounds, round_type),
                             "opponent": other(nxt)} if nxt else None}
        return {**base, "status": "eliminated"}
    out = {**base, "status": "consolation" if current.get("p") not in (None, 1) else "playing",
           "placement": current.get("p"), "round_name": round_name(cur_r, rounds, current.get("p")),
           "opponent": other(current), "decided": current.get("w") is not None, "won": current.get("w") == me}
    win_next, lose_next = feeds(current, "w"), feeds(current, "l")
    if win_next:
        out["if_win"] = {"round_name": round_name(win_next["r"], rounds, win_next.get("p")),
                         "weeks": weeks_for_round(win_next["r"], p_start, rounds, round_type),
                         "opponent": side(win_next, "t1" if (win_next.get("t2_from") or {}).get("w") == current["m"] else "t2")}
    if lose_next:
        out["if_lose"] = {"round_name": round_name(lose_next["r"], rounds, lose_next.get("p")),
                          "weeks": weeks_for_round(lose_next["r"], p_start, rounds, round_type)}
    return out


def build_report(client, snap, playoff_teams: int | None = None) -> dict | None:
    """None before the playoffs start."""
    lid = snap.league["league_id"]
    league = client.get(f"league/{lid}") or {}
    st = league.get("settings") or {}
    p_start = int(st.get("playoff_week_start") or 0)
    week = int(snap.week)
    if not p_start or week < p_start:
        return None
    rosters = client.get(f"league/{lid}/rosters") or []
    names = {r["roster_id"]: (r.get("team_name") or r.get("display_name") or f"Team {r['roster_id']}").strip()
             for r in snap.league_rosters}
    bracket = client.get(f"league/{lid}/winners_bracket") or []
    rep = build(bracket, rosters, names, snap.me["roster_id"], week, p_start,
                int(playoff_teams or st.get("playoff_teams") or 6), int(st.get("playoff_round_type") or 0))
    rep["generated_at"] = snap.generated_at
    return rep


def _label(t: dict | None) -> str:
    if not t:
        return "TBD"
    return f"{t['name']} ({t['seed']})" if t.get("seed") else t["name"]


def _ord(n: int) -> str:
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"
