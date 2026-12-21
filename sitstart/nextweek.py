"""Next week's lineup, as soon as this week's matchup is decided.

Sleeper doesn't roll to the new week until about Wednesday, but waivers run daily and some weeks start
on Thursday. Once your matchup can't change (or you're on a bye), the app builds next week's lineup too:
your roster, next week's projections and kickoffs, and the opponent, from the bracket if Sleeper hasn't
posted the matchup.
"""

from __future__ import annotations

SAFE_LEAD = 5.0     # points: enough that a late negative score or a stat correction won't flip a decided game


def outcome(snap: dict, playoffs: bool = False) -> str | None:
    """'won' / 'lost' once this week's matchup can't change, else None. In the playoffs it's decided as soon as
    the team that's behind has nobody left to play. In the regular season your other starters can still matter
    (median-game leagues), so both lineups must be finished."""
    from .page import team_live
    opp = (snap.get("opponent") or {}).get("lineup")
    if not opp:
        return None
    me, th = team_live(snap["lineup"]), team_live(opp)
    if not (me["started"] and th["started"]):
        return None
    diff = me["banked"] - th["banked"]
    if me["final"] and th["final"]:
        return "won" if diff > 0 else "lost" if diff < 0 else None
    if playoffs and th["final"] and diff >= SAFE_LEAD:
        return "won"
    if playoffs and me["final"] and diff <= -SAFE_LEAD:
        return "lost"
    return None


def plan(snap: dict, bracket: dict | None) -> dict | None:
    """What next week is, or None if this week isn't settled or there's no game next week.
    {"week", "result", "round_name", "opponent" (bracket team or None), "my_seed"}"""
    week = int(snap["week"])
    br = bracket if bracket and bracket.get("bracket") else None
    if not br:
        if bracket:
            return None
        res = outcome(snap)
        return {"week": week + 1, "result": res, "round_name": None, "opponent": None, "my_seed": None} if res else None
    st = br.get("status")
    if st == "bye":
        res, nxt = "bye", br.get("next")
    elif st == "playing":
        res = ("won" if br.get("won") else "lost") if br.get("decided") else outcome(snap, playoffs=True)
        nxt = br.get("if_win") if res == "won" else br.get("if_lose") if res == "lost" else None
    else:
        return None
    if not res or not nxt or (week + 1) not in (nxt.get("weeks") or []):
        return None
    opp = nxt.get("opponent") or {}
    return {"week": week + 1, "result": res, "round_name": nxt["round_name"],
            "opponent": opp if opp.get("roster_id") else None, "my_seed": br.get("my_seed")}


def bracket_view(p: dict) -> dict:
    """The bits of a bracket report the matchup card needs (seeds, round name) for next week."""
    return {"status": "playing", "my_seed": p.get("my_seed"), "opponent": p.get("opponent") or {},
            "round_name": p.get("round_name") or f"Week {p['week']}"}
