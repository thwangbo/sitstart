"""Practice reports, snap share and position-specific context from free nflverse files.

    practice   injuries_{season}.csv: each player's latest practice status this week
               (did not practice / limited / full) and the injury listed. One row per player
               per week, so the app keeps its own trail of the statuses it has seen.
    snaps      snap_counts_{season}.csv: % of his team's offensive plays, game by game.
    context    display only, on player pages:
               QB      pressured % (PFR), the opponent's pressure rate, completion % over
                       expected, time to throw, depth of throw (Next Gen Stats)
               RB      red-zone and goal-line share (play-by-play), 8+ in the box, rush yards
                       over expected (NGS), yards after contact (PFR)
               WR/TE   red-zone target share (play-by-play), depth of target, separation,
                       catch-and-run yards over expected (NGS)

None of this changes the score or the lineup; snap share sits in the stats view (shadow).
"""

from __future__ import annotations

import csv
import gzip
import io
import json
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

BASE = "https://github.com/nflverse/nflverse-data/releases/download/"
URLS = {
    "injuries": BASE + "injuries/injuries_{season}.csv",
    "snaps": BASE + "snap_counts/snap_counts_{season}.csv",
    "pfr_pass": BASE + "pfr_advstats/advstats_week_pass_{season}.csv",
    "pfr_rush": BASE + "pfr_advstats/advstats_week_rush_{season}.csv",
    "ngs_pass": BASE + "nextgen_stats/ngs_passing.csv.gz",
    "ngs_rec": BASE + "nextgen_stats/ngs_receiving.csv.gz",
    "ngs_rush": BASE + "nextgen_stats/ngs_rushing.csv.gz",
    "pbp": BASE + "pbp/play_by_play_{season}.csv.gz",
}
PRACTICE = {"Did Not Participate In Practice": "DNP", "Limited Participation in Practice": "Limited",
            "Full Participation in Practice": "Full"}
FLAG_WITHIN_DAYS = 3.5   # a DNP this close to kickoff is Thursday's or Friday's report for a Sunday game
SNAP_GAMES = 4


def fetch_bytes(url: str, timeout: int = 120) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "sitstart/0.3"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def text(raw: bytes, url: str = "") -> str:
    return gzip.decompress(raw).decode("utf-8") if url.endswith(".gz") or raw[:2] == b"\x1f\x8b" else raw.decode("utf-8")


def parse_pfr_map(ids_csv_text: str) -> dict[str, str]:
    """pfr_id -> sleeper_id (DynastyProcess db_playerids.csv)."""
    out = {}
    for r in csv.DictReader(io.StringIO(ids_csv_text)):
        p, s = (r.get("pfr_id") or "").strip(), (r.get("sleeper_id") or "").strip()
        if p and s and p != "NA" and s != "NA":
            out[p] = s
    return out


def _f(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------- practice

def parse_practice(csv_text: str, week: int, gsis_to_sleeper: dict[str, str]) -> dict[str, dict]:
    """{sleeper_id: {"status": DNP|Limited|Full, "injury": str, "rest": bool}} for this week's report."""
    out = {}
    for r in csv.DictReader(io.StringIO(csv_text)):
        if r.get("week") != str(week) or r.get("game_type", "REG") not in ("REG", ""):
            continue
        sid = gsis_to_sleeper.get(r.get("gsis_id") or "")
        status = PRACTICE.get(r.get("practice_status") or "")
        if not sid or not status:
            continue
        injury = (r.get("practice_primary_injury") or r.get("report_primary_injury") or "").strip()
        # a rest or personal day only explains a missed practice, not a later Full or Limited one
        rest = injury.lower().startswith("not injury related") and status == "DNP"
        if injury.lower().startswith("not injury related") and status != "DNP":
            injury = ""
        out[sid] = {"status": status, "injury": injury, "rest": rest}
    return out


def update_trail(path: Path, season: int, week: int, current: dict[str, dict]) -> dict[str, list[str]]:
    """Statuses seen this week per player, in order, with repeats collapsed (the file only keeps the latest)."""
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        saved = {}
    trails = saved.get("players", {}) if saved.get("season") == season and saved.get("week") == week else {}
    for sid, p in current.items():
        t = trails.setdefault(sid, [])
        if not t or t[-1] != p["status"]:
            t.append(p["status"])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"season": season, "week": week, "players": trails}), encoding="utf-8")
    return trails


def practice_card(p: dict | None, trail: list[str] | None, kickoff_utc: str | None, now: datetime | None = None) -> dict | None:
    """What a card carries: status, injury, trail, and flag = an injury DNP close enough to kickoff to matter."""
    if not p:
        return None
    now = now or datetime.now(timezone.utc)
    days = None
    try:
        days = (datetime.fromisoformat(kickoff_utc) - now).total_seconds() / 86400 if kickoff_utc else None
    except ValueError:
        pass
    flag = p["status"] == "DNP" and not p["rest"] and days is not None and 0 < days <= FLAG_WITHIN_DAYS
    return {"status": p["status"], "injury": p["injury"], "rest": p["rest"],
            "trail": (trail or [p["status"]])[-3:], "flag": flag}


def practice_words(pr: dict | None) -> str:
    """'Did not practice (hamstring)', 'Limited (ankle), after DNP', 'Rest day (not injury related)'."""
    if not pr:
        return ""
    if pr["rest"]:
        why = "rest day" if "rest" in pr["injury"].lower() else pr["injury"].replace("Not injury related - ", "").lower()
        return f"Did not practice: {why}, not an injury"
    word = {"DNP": "Did not practice", "Limited": "Limited in practice", "Full": "Full practice"}[pr["status"]]
    inj = f" ({pr['injury'].lower()})" if pr["injury"] else ""
    earlier = [s for s in pr.get("trail", [])[:-1]]
    after = f", after {' then '.join(earlier)} earlier this week" if earlier else ""
    return f"{word}{inj}{after}"


# ---------------------------------------------------------------- snaps

def snap_shares(csv_text: str, pfr_to_sleeper: dict[str, str], wanted: set[str] | None = None) -> dict[str, list[list]]:
    """{sleeper_id: [[week, offense snap %], ...]} sorted by week (regular season)."""
    out: dict[str, list[list]] = {}
    for r in csv.DictReader(io.StringIO(csv_text)):
        if r.get("game_type") not in ("REG", None, ""):
            continue
        sid = pfr_to_sleeper.get(r.get("pfr_player_id") or "")
        pct, wk = _f(r.get("offense_pct")), _f(r.get("week"))
        if not sid or (wanted is not None and sid not in wanted) or pct is None or wk is None:
            continue
        out.setdefault(sid, []).append([int(wk), round(pct * 100 if pct <= 1 else pct)])
    for v in out.values():
        v.sort()
    return out


def snap_summary(history: list[list], before_week: int) -> dict | None:
    """{"last": %, "avg": % over his last 4 games, "trend": last 2 minus the 2 before, "recent": [[wk, %], ...]}."""
    games = [g for g in history if g[0] < before_week and g[1] > 0][-SNAP_GAMES:]
    if not games:
        return None
    pcts = [p for _, p in games]
    trend = None
    if len(pcts) >= 4:
        trend = round((pcts[-1] + pcts[-2]) / 2 - (pcts[-3] + pcts[-4]) / 2)
    return {"last": pcts[-1], "avg": round(sum(pcts) / len(pcts)), "trend": trend, "recent": games[::-1]}


# ---------------------------------------------------------------- context

def red_zone(pbp_text: str, gsis_to_sleeper: dict[str, str], wanted: set[str]) -> dict[str, dict]:
    """Season red-zone (inside 20) and goal-line (inside 5) opportunities and shares of his team's.
    {sid: {"rz_car", "rz_tgt", "rz_share", "gl_car", "gl_share", "rz_att"}}"""
    team = {}
    player = {}
    for r in csv.DictReader(io.StringIO(pbp_text)):
        if r.get("season_type") != "REG" or r.get("two_point_attempt") == "1":
            continue
        yl = _f(r.get("yardline_100"))
        if yl is None or yl > 20:
            continue
        rush, pas = r.get("rush_attempt") == "1", r.get("pass_attempt") == "1"
        if not (rush or pas):
            continue
        t = team.setdefault(r.get("posteam"), {"car": 0, "tgt": 0, "gl": 0})
        gl = yl <= 5
        if rush and r.get("qb_scramble") != "1":
            t["car"] += 1
            t["gl"] += gl
            sid = gsis_to_sleeper.get(r.get("rusher_player_id") or "")
            if sid in wanted:
                p = player.setdefault(sid, {"team": r.get("posteam"), "car": 0, "tgt": 0, "gl": 0, "att": 0})
                p["car"] += 1
                p["gl"] += gl
        if pas:
            sid = gsis_to_sleeper.get(r.get("passer_player_id") or "")
            if sid in wanted:
                player.setdefault(sid, {"team": r.get("posteam"), "car": 0, "tgt": 0, "gl": 0, "att": 0})["att"] += 1
            if r.get("receiver_player_id"):
                t["tgt"] += 1
                sid = gsis_to_sleeper.get(r.get("receiver_player_id") or "")
                if sid in wanted:
                    player.setdefault(sid, {"team": r.get("posteam"), "car": 0, "tgt": 0, "gl": 0, "att": 0})["tgt"] += 1
    out = {}
    for sid, p in player.items():
        t = team.get(p["team"], {})
        opp = t.get("car", 0) + t.get("tgt", 0)
        out[sid] = {"rz_car": p["car"], "rz_tgt": p["tgt"], "rz_att": p["att"], "gl_car": p["gl"],
                    "rz_share": round(100 * (p["car"] + p["tgt"]) / opp) if opp else None,
                    "rz_tgt_share": round(100 * p["tgt"] / t["tgt"]) if t.get("tgt") else None,
                    "gl_share": round(100 * p["gl"] / t["gl"]) if t.get("gl") else None}
    return out


def weekly_detail(pbp_text: str | None, pfr_rush_text: str | None, gsis_to_sleeper: dict[str, str],
                  pfr_to_sleeper: dict[str, str], wanted: set[str]) -> dict[str, dict[str, dict]]:
    """Per game, for the game log: {sid: {week: {...}}}
        rz_car     carries inside the 20 (play-by-play; scrambles and 2-pt tries excluded)
        gl_car     of those, inside the 5
        rz_tgt     targets inside the 20
        yac        receiving yards after the catch (play-by-play)
        adot_ay    air yards on his targets (for depth of target)
        yaco/yaco_car  rushing yards after contact and the carries they came on (PFR)"""
    out: dict[str, dict[str, dict]] = {}

    def slot(sid, wk):
        return out.setdefault(sid, {}).setdefault(str(wk), {"rz_car": 0, "gl_car": 0, "rz_tgt": 0, "yac": 0.0,
                                                            "ay": 0.0, "tgt_ay": 0})
    if pbp_text:
        for r in csv.DictReader(io.StringIO(pbp_text)):
            if r.get("season_type") != "REG" or r.get("two_point_attempt") == "1":
                continue
            wk = r.get("week")
            yl = _f(r.get("yardline_100"))
            rsid = gsis_to_sleeper.get(r.get("rusher_player_id") or "")
            if rsid in wanted and r.get("rush_attempt") == "1" and r.get("qb_scramble") != "1" and yl is not None and yl <= 20:
                d = slot(rsid, wk)
                d["rz_car"] += 1
                d["gl_car"] += yl <= 5
            csid = gsis_to_sleeper.get(r.get("receiver_player_id") or "")
            if csid in wanted:
                d = slot(csid, wk)
                if yl is not None and yl <= 20:
                    d["rz_tgt"] += 1
                ay = _f(r.get("air_yards"))
                if ay is not None:
                    d["ay"] += ay
                    d["tgt_ay"] += 1
                if r.get("complete_pass") == "1":
                    d["yac"] += _f(r.get("yards_after_catch")) or 0.0
    if pfr_rush_text:
        for r in csv.DictReader(io.StringIO(pfr_rush_text)):
            sid = pfr_to_sleeper.get(r.get("pfr_player_id") or "")
            car, yaco = _f(r.get("carries")), _f(r.get("rushing_yards_after_contact"))
            if sid in wanted and car and yaco is not None and r.get("game_type") in ("REG", None, ""):
                d = slot(sid, r.get("week"))
                d["yaco"], d["yaco_car"] = yaco, car
    for weeks in out.values():
        for d in weeks.values():
            d["yac"] = round(d["yac"])
            d["ay"] = round(d["ay"])
    return out


def _ngs_season(csv_text: str, season: int, gsis_to_sleeper: dict[str, str], wanted: set[str],
                fields: dict[str, str], weight: str, avg: dict | None = None) -> dict[str, dict]:
    """Season-to-date NGS figures: the week-0 season row when NGS publishes one, else a weighted mean of weeks.
    League averages by position (from the season rows of every qualifying player) go into `avg`."""
    weekly: dict[str, list[dict]] = {}
    season_rows: dict[str, dict] = {}
    league: dict[str, list[float]] = {}
    for r in csv.DictReader(io.StringIO(csv_text)):
        if r.get("season") != str(season) or r.get("season_type") != "REG":
            continue
        if r.get("week") == "0":
            for k, col in fields.items():
                v = _f(r.get(col))
                if v is not None:
                    league.setdefault(f'{r.get("player_position")}:{k}', []).append(v)
        sid = gsis_to_sleeper.get(r.get("player_gsis_id") or "")
        if not sid or sid not in wanted:
            continue
        (season_rows.__setitem__(sid, r) if r.get("week") == "0" else weekly.setdefault(sid, []).append(r))
    out = {}
    for sid in set(season_rows) | set(weekly):
        if sid in season_rows:
            r = season_rows[sid]
            vals = {k: _f(r.get(col)) for k, col in fields.items()}
        else:
            rows = weekly[sid]
            vals = {}
            for k, col in fields.items():
                pairs = [(_f(r.get(col)), _f(r.get(weight)) or 0) for r in rows]
                pairs = [(v, w) for v, w in pairs if v is not None and w > 0]
                vals[k] = sum(v * w for v, w in pairs) / sum(w for _, w in pairs) if pairs else None
        out[sid] = {k: round(v, 2) for k, v in vals.items() if v is not None}
    if avg is not None:
        avg.update({k: round(sum(v) / len(v), 2) for k, v in league.items() if len(v) >= 5})
    return out


def pressure(pfr_pass_text: str, pfr_to_sleeper: dict[str, str], wanted: set[str]) -> tuple[dict, dict]:
    """(my QBs' season pressured %, {defense team: (pressure % of dropbacks, rank 1 = most)})."""
    qb, defense = {}, {}
    for r in csv.DictReader(io.StringIO(pfr_pass_text)):
        if r.get("game_type") not in ("REG", None, ""):
            continue
        n, pct = _f(r.get("times_pressured")), _f(r.get("times_pressured_pct"))
        if n is None or not pct:
            continue
        dropbacks = n / pct
        d = defense.setdefault(r.get("opponent"), [0.0, 0.0])
        d[0] += n
        d[1] += dropbacks
        sid = pfr_to_sleeper.get(r.get("pfr_player_id") or "")
        if sid in wanted:
            q = qb.setdefault(sid, [0.0, 0.0])
            q[0] += n
            q[1] += dropbacks
    rates = {t: 100 * v[0] / v[1] for t, v in defense.items() if v[1] >= 50}
    order = sorted(rates, key=lambda t: -rates[t])
    defense_out = {t: (round(rates[t]), order.index(t) + 1) for t in rates}
    tot = [sum(v[0] for v in defense.values()), sum(v[1] for v in defense.values())]
    defense_out["_league"] = (round(100 * tot[0] / tot[1]), 0) if tot[1] else (None, 0)
    return {s: round(100 * v[0] / v[1]) for s, v in qb.items() if v[1] >= 30}, defense_out


def after_contact(pfr_rush_text: str, pfr_to_sleeper: dict[str, str], wanted: set[str]) -> tuple[dict[str, float], float | None]:
    """(my players' yards after contact per carry, league average for players with 50+ carries)."""
    tot: dict[str, list[float]] = {}
    for r in csv.DictReader(io.StringIO(pfr_rush_text)):
        car, yac = _f(r.get("carries")), _f(r.get("rushing_yards_after_contact"))
        if car and yac is not None and r.get("game_type") in ("REG", None, ""):
            t = tot.setdefault(r.get("pfr_player_id") or "", [0.0, 0.0])
            t[0] += yac
            t[1] += car
    big = [v for v in tot.values() if v[1] >= 50]
    league = round(sum(v[0] for v in big) / sum(v[1] for v in big), 2) if big else None
    mine = {pfr_to_sleeper[p]: round(v[0] / v[1], 2) for p, v in tot.items()
            if pfr_to_sleeper.get(p) in wanted and v[1] >= 20}
    return mine, league


NGS_PASS = {"cpoe": "completion_percentage_above_expectation", "ttt": "avg_time_to_throw",
            "adot": "avg_intended_air_yards", "aggr": "aggressiveness"}
NGS_REC = {"sep": "avg_separation", "adot": "avg_intended_air_yards", "yacoe": "avg_yac_above_expectation",
           "ay_share": "percent_share_of_intended_air_yards"}
NGS_RUSH = {"box8": "percent_attempts_gte_eight_defenders", "ryoe": "rush_yards_over_expected_per_att"}


def build_context(sources: dict[str, str], season: int, gsis_to_sleeper: dict[str, str],
                  pfr_to_sleeper: dict[str, str], wanted: set[str]) -> dict:
    """{"players": {sid: {...}}, "defense_pressure": {team: [pct, rank]}}. Each source optional."""
    players: dict[str, dict] = {}

    def add(part: dict[str, dict] | dict[str, float], key: str | None = None):
        for sid, v in part.items():
            players.setdefault(sid, {}).update(v if key is None else {key: v})

    defense, avg = {}, {}
    if sources.get("pbp"):
        add(red_zone(sources["pbp"], gsis_to_sleeper, wanted))
    if sources.get("pfr_pass"):
        qb, defense = pressure(sources["pfr_pass"], pfr_to_sleeper, wanted)
        add(qb, "pressured")
        avg["QB:pressured"] = defense.pop("_league", (None, 0))[0]
    if sources.get("pfr_rush"):
        mine, avg["RB:yaco"] = after_contact(sources["pfr_rush"], pfr_to_sleeper, wanted)
        add(mine, "yaco")
    for key, fields, weight in (("ngs_pass", NGS_PASS, "attempts"), ("ngs_rec", NGS_REC, "targets"),
                                ("ngs_rush", NGS_RUSH, "rush_attempts")):
        if sources.get(key):
            add(_ngs_season(sources[key], season, gsis_to_sleeper, wanted, fields, weight, avg))
    return {"players": players, "defense_pressure": defense, "avg": {k: v for k, v in avg.items() if v is not None}}


def opponent_team(card: dict) -> str:
    return (card.get("opponent") or "").replace("vs", "").replace("@", "").strip()


def _num(v: float, fmt: str) -> str:
    out = fmt.format(v)
    return out.replace("-0.0", "0.0").replace("+0.0", "0.0").replace("-0.00", "0.00")


def context_lines(pos: str, ctx: dict | None, card: dict, defense: dict, avg: dict | None = None
                  ) -> list[tuple[str, str, str]]:
    """[(label, value, note)] rows for the player page, by position; notes carry the league average."""
    c, avg = ctx or {}, avg or {}
    rows: list[tuple[str, str, str]] = []

    def put(label, key, fmt, note=""):
        if c.get(key) is None:
            return
        a = avg.get(f"{pos}:{key}")
        lg = f"NFL {pos} avg {_num(a, fmt)}" if a is not None else ""
        rows.append((label, _num(c[key], fmt), " · ".join(x for x in (note, lg) if x)))

    if pos == "QB":
        put("Pressured", "pressured", "{:.0f}%", "of dropbacks")
        opp = opponent_team(card)
        if opp in defense:
            pct, rank = defense[opp]
            n = len(defense)
            where = f"{_ordinal(rank)} most of {n}" if rank <= n / 2 else f"{_ordinal(n + 1 - rank)} least of {n}"
            lg = avg.get("QB:pressured")
            rows.append((f"Opponent pass rush ({opp})", f"{pct}%", f"pressure rate, {where}" + (f" · NFL avg {lg}%" if lg else "")))
        put("Completion vs expected", "cpoe", "{:+.1f}%")
        put("Time to throw", "ttt", "{:.2f}s")
        put("Depth of throw", "adot", "{:.1f} yd")
        if c.get("rz_att") is not None:
            rows.append(("Red-zone throws", str(c["rz_att"]), "this season"))
    elif pos == "RB":
        if c.get("rz_share") is not None:
            rows.append(("Red-zone share", f'{c["rz_share"]}%', f'{c["rz_car"]} carries, {c["rz_tgt"]} targets inside the 20'))
        if c.get("gl_share") is not None:
            rows.append(("Goal-line carries", f'{c["gl_car"]}', f'{c["gl_share"]}% of his team\'s inside the 5'))
        put("8+ in the box", "box8", "{:.0f}%", "of his carries")
        put("Rush yards vs expected", "ryoe", "{:+.1f}", "per carry")
        put("Yards after contact", "yaco", "{:.1f}", "per carry")
    elif pos in ("WR", "TE"):
        if c.get("rz_tgt_share") is not None:
            rows.append(("Red-zone targets", f'{c["rz_tgt"]}', f'{c["rz_tgt_share"]}% of his team\'s inside the 20'))
        put("Depth of target", "adot", "{:.1f} yd")
        put("Separation", "sep", "{:.1f} yd", "at the catch")
        put("Catch-and-run vs expected", "yacoe", "{:+.1f} yd", "per catch")
    return rows


def _ordinal(n: int) -> str:
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


# ---------------------------------------------------------------- matchup rank (defense vs position)

def points_allowed(ep_csv_text: str, scoring: dict, before_week: int) -> dict[str, dict[str, list]]:
    """Fantasy points each defense has allowed to each position per game, in league scoring, through this week.
    {pos: {team: [points per game, rank]}} where rank 1 = fewest allowed (toughest), 32 = most (easiest),
    the same way Sleeper ranks it."""
    from .stats import POSITIONS, _opponent, actual_points
    games: dict[tuple, float] = {}
    for r in csv.DictReader(io.StringIO(ep_csv_text)):
        pos = r.get("position")
        try:
            wk = int(r.get("week") or 0)
        except ValueError:
            continue
        if pos not in POSITIONS or not 0 < wk <= before_week:   # this week's games already played count too
            continue
        opp = _opponent(r.get("game_id") or "", r.get("posteam") or "")
        if opp:
            key = (pos, opp, wk)
            games[key] = games.get(key, 0.0) + actual_points(r, scoring)
    totals: dict[str, dict[str, list[float]]] = {}
    for (pos, team, _), pts in games.items():
        totals.setdefault(pos, {}).setdefault(team, []).append(pts)
    out: dict[str, dict[str, list]] = {}
    for pos, teams in totals.items():
        ppg = {t: sum(v) / len(v) for t, v in teams.items()}
        order = sorted(ppg, key=lambda t: ppg[t])          # fewest allowed first
        out[pos] = {t: [round(ppg[t], 1), order.index(t) + 1] for t in ppg}
        out[pos]["_avg"] = [round(sum(ppg.values()) / len(ppg), 1), 0]
    return out


def matchup_rank(card: dict, allowed: dict) -> dict | None:
    """{"opp", "rank", "of", "ppg", "avg", "tier"} for the card's opponent vs his position; tier good/ok/bad."""
    pos, opp = card.get("position"), opponent_team(card)
    table = allowed.get(pos or "") or {}
    if not opp or opp not in table:
        return None
    ppg, rank = table[opp]
    n = len([t for t in table if t != "_avg"])
    tier = "bad" if rank <= 8 else "ok" if rank <= 16 else "good"
    return {"opp": opp, "rank": rank, "of": n, "ppg": ppg, "avg": (table.get("_avg") or [None])[0], "tier": tier,
            "pos": pos}
