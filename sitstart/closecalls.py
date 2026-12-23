"""Close calls: lineup spots where a bench RB, WR or TE scores about the same as the starter.

Each candidate gets the odds of a dud (under 6 points) and a big week (15+), reasons for and against that
Score doesn't show, and the chance of winning the week with him in. The odds come from Score alone: across
9,073 player-games (2023-2026) a player's own boom/bust history added nothing once his projection was known.
Concerns are counted by the same rules for every player. Concerns and news never change Score.
"""

from __future__ import annotations

import csv
import io
import json
import math
from datetime import datetime, timedelta, timezone
from itertools import permutations
from pathlib import Path

GAP = 3.0            # points: how far behind a starter still counts as a close call (Tim's choice, Dec 23)
TOGETHER = 1.0       # starters this close to the weakest one are part of the same decision
POSITIONS = ("RB", "WR", "TE")
MAX_PLAYERS = 8
DUD, BIG = 6, 15
NEWS_DAYS = 5
_DUD_FIT, _BIG_FIT = (2.019, -0.2636), (-3.889, 0.2395)     # logistic in projected points


def odds(score: float | None) -> tuple[int, int]:
    """(% under 6 points, % 15 or more) for a player with this Score."""
    s = max(0.0, float(score or 0.0))
    f = lambda c: round(100 / (1 + math.exp(-(c[0] + c[1] * s))))
    return f(_DUD_FIT), f(_BIG_FIT)


def _value(c: dict) -> float:
    v = c.get("score") if isinstance(c.get("score"), (int, float)) else c.get("proj_pts")
    return float(v) if isinstance(v, (int, float)) else 0.0


def _open(c: dict | None) -> bool:
    from .optimizer import can_play
    return bool(c) and c.get("position") in POSITIONS and not c.get("locked") and not c.get("live") and can_play(c) \
        and bool(c.get("kickoff_utc"))


def find_groups(snap: dict) -> list[dict]:
    """[{"spots": [lineup index], "ids": [player ids by Score]}]. A bench player challenges the weakest starter he
    could replace, plus any other within TOGETHER of that one; overlapping challenges are one decision."""
    from .sleeper import can_fill
    if not (snap.get("data_status") or {}).get("schedule_loaded", True):
        return []
    starters = [(i, r["slot"], r["player"]) for i, r in enumerate(snap["lineup"]) if _open(r.get("player")) and not r.get("locked")]
    groups: list[dict] = []
    for b in sorted((c for c in snap["bench"] if _open(c)), key=_value, reverse=True):
        mine = [(i, p) for i, slot, p in starters if can_fill(slot, b)]
        if not mine or _value(b) <= 0:
            continue
        low = min(_value(p) for _, p in mine)
        if low - _value(b) > GAP:
            continue
        spots = {i for i, p in mine if _value(p) - low <= TOGETHER}
        hit = [g for g in groups if g["spots"] & spots]
        new = {"spots": set(spots), "bench": [b]}
        for g in hit:
            new["spots"] |= g["spots"]
            new["bench"] = g["bench"] + new["bench"]
            groups.remove(g)
        groups.append(new)
    out = []
    for g in groups:
        spots = sorted(g["spots"])
        start = [snap["lineup"][i]["player"] for i in spots]
        bench = sorted(g["bench"], key=_value, reverse=True)[:max(1, MAX_PLAYERS - len(start))]
        ps = sorted(start + bench, key=_value, reverse=True)
        out.append({"spots": spots, "ids": [str(p["player_id"]) for p in ps]})
    return sorted(out, key=lambda g: (-len(g["ids"]), g["spots"]))


def best_with(snap: dict, spots: list[int], pool: list[dict], must: dict | None = None) -> list[tuple[int, dict]] | None:
    """The highest-Score way to fill these spots from the pool, with `must` in one of them."""
    from .sleeper import can_fill
    best, top = None, -1.0
    for combo in permutations(pool, len(spots)):
        if must is not None and must not in combo:
            continue
        if all(can_fill(snap["lineup"][i]["slot"], p) for i, p in zip(spots, combo)):
            total = sum(_value(p) for p in combo)
            stay = sum(snap["lineup"][i]["player"] is p for i, p in zip(spots, combo)) * 1e-6
            if total + stay > top:
                best, top = list(zip(spots, combo)), total + stay
    return best


def win_with(snap: dict, fill: list[tuple[int, dict]] | None) -> float | None:
    from .page import team_live, win_prob
    opp = (snap.get("opponent") or {}).get("lineup")
    if not fill or not opp:
        return None
    rows = [dict(r) for r in snap["lineup"]]
    for i, p in fill:
        rows[i] = {**rows[i], "player": p}
    return win_prob(team_live(rows), team_live(opp))


# ------------------------------------------------------------------ signals
def qb_changes(players: dict[str, dict], ep_csv: str | None, gsis: dict[str, str], week: int) -> dict[str, dict]:
    """{team: {"new", "old", "why"}} where this week's expected quarterback isn't the one who threw the most passes in the
    team's last three games. Expected = first on Sleeper's depth chart who isn't ruled out or doubtful."""
    att: dict[str, dict[int, dict[str, float]]] = {}
    for r in csv.DictReader(io.StringIO(ep_csv or "")):
        if r.get("position") != "QB":
            continue
        try:
            w, a = int(float(r["week"])), float(r.get("pass_attempt") or 0)
        except (KeyError, ValueError):
            continue
        sid = gsis.get(r.get("player_id") or "")
        if sid and w < week:
            att.setdefault(TEAM_FIX.get(r["posteam"], r["posteam"]), {}).setdefault(w, {})[sid] = a
    depth: dict[str, list[tuple]] = {}
    for pid, p in players.items():
        if p.get("position") == "QB" and p.get("team") and p.get("depth_chart_order"):
            depth.setdefault(p["team"], []).append((p["depth_chart_order"], str(pid), p))
    out = {}
    name = lambda pid: (players.get(pid) or {}).get("full_name") or "his quarterback"
    for team, weeks in att.items():
        recent = sorted(weeks)[-3:]
        tot: dict[str, float] = {}
        for w in recent:
            for sid, a in weeks[w].items():
                tot[sid] = tot.get(sid, 0) + a
        up = [x for x in sorted(depth.get(team, []), key=lambda x: x[0])
              if x[2].get("injury_status") not in ("Out", "Doubtful", "IR", "PUP", "Sus", "NA", "COV")]
        if not tot or not up:
            continue
        old, new = max(tot, key=tot.get), up[0][1]
        if old != new:
            out[team] = {"new": name(new), "old": name(old), "why": (players.get(old) or {}).get("injury_status")}
    return out


TEAM_FIX = {"LA": "LAR", "WSH": "WAS", "JAC": "JAX"}


def last_name(n: str) -> str:
    """'Joe Milton III' -> 'Milton'."""
    parts = [x for x in n.split() if x.rstrip(".").lower() not in ("jr", "sr", "ii", "iii", "iv", "v")]
    return " ".join(parts[1:]) or n


def _weather_words(wx: dict) -> str:
    out = []
    for f in wx["flags"]:
        low = f.lower()
        if "wind" in low and wx.get("wind") is not None:
            out.append(f'{f}: {wx["wind"]:.0f} mph, gusts to {wx["gust"]:.0f}')
        elif "rain" in low and wx.get("rain") is not None:
            out.append(f'{f} likely: {wx["rain"]:.1f} in during the game')
        elif "snow" in low and wx.get("snow") is not None:
            out.append(f'{f} likely: {wx["snow"]:.1f} in during the game')
        else:
            out.append(f)
    return "; ".join(out)


def _nth(n: int, word: str) -> str:
    return word if n == 1 else f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}-{word}"


def signals(card: dict, prof: dict | None, qb: dict | None, first_lock: str | None = None) -> dict:
    """{"for": [...], "against": [...]}: each {"key", "text"}. "against" are the concerns, by fixed rules."""
    pos, team = card.get("position"), card.get("team")
    games = (prof or {}).get("games") or []
    snaps = {int(w): p for w, p in ((prof or {}).get("snaps") or {}).items()}
    plus, minus = [], []
    add = lambda box, key, text: box.append({"key": key, "text": text})
    last4 = games[-4:]
    avg = lambda k, gs: sum(g.get(k) or 0 for g in gs) / len(gs) if gs else 0

    # role
    sw = sorted(snaps)
    drop = len(sw) >= 2 and snaps[sw[-2]] - snaps[sw[-1]] >= 20
    rise = len(sw) >= 4 and snaps[sw[-1]] - sum(snaps[w] for w in sw[-4:-1]) / 3 >= 15
    if pos == "RB":
        prior = avg("car_share", games[-4:-1])
        if len(games) >= 3 and prior - (games[-1].get("car_share") or 0) >= 15:
            add(minus, "role", f'Losing work: {games[-1].get("car_share") or 0:.0f}% of carries last game, down from {prior:.0f}%')
        elif drop:
            add(minus, "role", f"Losing work: snaps fell from {snaps[sw[-2]]}% to {snaps[sw[-1]]}%")
        elif len(last4) >= 3 and avg("car_share", last4) >= 55:
            add(plus, "role", f'Lead back: {avg("car_share", last4):.0f}% of carries the last {len(last4)} games')
    else:
        if drop:
            add(minus, "role", f"Losing work: snaps fell from {snaps[sw[-2]]}% to {snaps[sw[-1]]}%")
        elif len(last4) >= 3 and avg("tgt_share", last4) >= 25:
            add(plus, "role", f'{avg("tgt_share", last4):.0f}% of targets the last {len(last4)} games')
        elif len(sw) >= 4 and min(snaps[w] for w in sw[-4:]) >= 80:
            add(plus, "role", f"On the field for {min(snaps[w] for w in sw[-4:])}% of snaps or more the last 4 games")
    if rise and not any(m["key"] == "role" for m in minus):
        add(plus, "snaps", f"Playing more: {snaps[sw[-1]]}% of snaps last game")
    # quarterback
    if qb and pos in ("WR", "TE"):
        why = {"Out": "out", "IR": "on IR", "Doubtful": "doubtful"}.get(qb.get("why"))
        add(minus, "qb", f'New quarterback: {last_name(qb["new"])} expected' + (f', {last_name(qb["old"])} {why}' if why else f' for {last_name(qb["old"])}'))
    # scoring outlook
    v = card.get("vegas") or {}
    if v.get("tier") == "bad":
        add(minus, "vegas", f'{team} projected for {v["implied"]:.1f} points, {_nth(v["of"] - v["rank"] + 1, "fewest").replace("-", " ")} this week')
    elif v.get("tier") == "good":
        add(plus, "vegas", f'{team} projected for {v["implied"]:.1f} points, {_nth(v["rank"], "most").replace("-", " ")} this week')
    # matchup
    d = card.get("dvp") or {}
    if d.get("rank") and d["rank"] >= 25:
        add(plus, "matchup", f'{d["opp"]} allows the {_nth(d["of"] - d["rank"] + 1, "most")} points to {pos}s')
    elif d.get("tier") == "bad":
        add(minus, "matchup", f'{d["opp"]} allows the {_nth(d["rank"], "fewest")} points to {pos}s')
    # health
    pr, inj = card.get("practice") or {}, card.get("injury_status")
    hurt = bool(inj) or bool(pr.get("injury") and not pr.get("rest"))
    if hurt:
        what = f'{pr["injury"]} injury' if pr.get("injury") else "Injury"
        st = {"DNP": "didn't practice", "Limited": "limited in practice", "Full": "full practice"}.get(pr.get("status"))
        add(minus, "health", ", ".join(x for x in (what, inj.lower() if inj else None, st) if x))
    # weather, sources
    wx = card.get("weather") or {}
    if wx.get("flags"):
        add(minus, "weather", _weather_words(wx))
    s, e = card.get("proj_pts"), card.get("expert_pts")
    if isinstance(s, (int, float)) and isinstance(e, (int, float)) and abs(s - e) >= 2:
        add(minus, "split", f"Sources split: experts {e:.1f}, Sleeper {s:.1f}")
    if first_lock and card.get("kickoff_utc") and not hurt:
        k = datetime.fromisoformat(card["kickoff_utc"])
        if k - datetime.fromisoformat(first_lock) > timedelta(hours=12):
            from .ui import pt
            add(plus, "timing", f'Healthy, and you can wait until {pt(card["kickoff_utc"], "%A")}')
    return {"for": plus, "against": minus}


# ------------------------------------------------------------------ news (written by a scheduled Claude task)
def load_news(path: str | Path, season, week, now: datetime | None = None) -> dict[str, list[dict]]:
    """{player_id: [{"text", "source", "url", "ts", "dir": "up"|"down"|"info"}]} for this week, newest first."""
    now = now or datetime.now(timezone.utc)
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        if str(raw.get("season")) != str(season) or int(raw.get("week")) != int(week):
            return {}
    except (OSError, ValueError, TypeError, AttributeError):
        return {}
    out = {}
    for pid, items in (raw.get("players") or {}).items():
        ok = []
        for n in items if isinstance(items, list) else []:
            try:
                ts = datetime.fromisoformat(n["ts"])
                fresh = now - (ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)) <= timedelta(days=NEWS_DAYS)
            except (KeyError, TypeError, ValueError):
                continue
            if fresh and n.get("text") and n.get("source"):
                ok.append(n)
        if ok:
            out[str(pid)] = sorted(ok, key=lambda n: n["ts"], reverse=True)
    return out


# ------------------------------------------------------------------ report
def build(snap: dict, usage: dict, qbs: dict | None = None, news: dict | None = None) -> dict:
    """Everything the pages need. players covers every open RB/WR/TE, so any of them can be added by hand."""
    qbs, news = qbs or {}, news or {}
    cards = {str(c["player_id"]): c for c in [r["player"] for r in snap["lineup"] if r["player"]] + snap["bench"] if _open(c)}
    slot_of = {str(r["player"]["player_id"]): i for i, r in enumerate(snap["lineup"]) if r["player"]}
    groups = find_groups(snap)
    first = {}
    for g in groups:
        ks = [cards[p]["kickoff_utc"] for p in g["ids"]]
        for p in g["ids"]:
            first[p] = min(ks)
    earliest = min((c["kickoff_utc"] for c in cards.values()), default=None)
    out = {"season": snap["season"], "week": snap["week"], "generated_at": snap["generated_at"], "groups": [], "players": {}}
    for pid, c in cards.items():
        dud, big = odds(_value(c))
        sig = signals(c, usage.get(pid), qbs.get(c.get("team")), first.get(pid, earliest))
        out["players"][pid] = {"score": round(_value(c), 2), "dud": dud, "big": big, "news": news.get(pid, []), **sig,
                               "spot": slot_of.get(pid), "win": None}
    flex = [i for i, r in enumerate(snap["lineup"]) if len(_elig(r["slot"])) > 1 and _open(r.get("player")) and not r.get("locked")]
    for g in groups:
        pool = [cards[p] for p in g["ids"]]
        for p in g["ids"]:
            out["players"][p]["win"] = win_with(snap, best_with(snap, g["spots"], pool, cards[p]))
        best = best_with(snap, g["spots"], pool) or []
        now_total = sum(_value(snap["lineup"][i]["player"]) for i in g["spots"])
        rows = [out["players"][p] | {"id": p} for p in g["ids"]]
        upside = max(rows, key=lambda r: (r["big"], r["score"]))
        calm = min(rows, key=lambda r: (len(r["against"]), r["dud"], -r["score"]))
        locks: dict[str, list[str]] = {}
        for p in g["ids"]:
            locks.setdefault(cards[p]["kickoff_utc"], []).append(p)
        out["groups"].append({**g, "best": [[i, str(p["player_id"])] for i, p in best],
                              "gain": round(sum(_value(p) for _, p in best) - now_total, 2),
                              "upside": upside["id"], "calm": calm["id"],
                              "locks": [[k, locks[k]] for k in sorted(locks)]})
    used = {p for g in groups for p in g["ids"]}
    for pid, c in cards.items():           # players added by hand: in at the flex spot, or where he starts now
        if pid in used:
            continue
        i = slot_of.get(pid)
        spot = i if i is not None else (flex[0] if flex else None)
        if spot is not None:
            out["players"][pid]["win"] = win_with(snap, [(spot, c)])
    return out


def _elig(slot: str) -> set:
    from .sleeper import SLOT_ELIGIBILITY
    return SLOT_ELIGIBILITY.get(slot) or set()
