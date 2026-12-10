"""Today (home) and Lineup pages, in the shared look from ui.py."""

from __future__ import annotations

from html import escape

from . import ui
from .sleeper import card_value
from .ui import fmt, icon, pt, pts

FLAG_WORDS = {
    "EMPTY_SLOT": "Empty slot",
    "STARTER_ON_BYE": "On bye",
    "STARTER_OUT": "Out",
    "STARTER_IR": "On IR",
    "STARTER_DOUBTFUL": "Doubtful",
    "STARTER_SUS": "Suspended",
    "STARTER_PUP": "PUP",
    "NO_NFL_TEAM": "No NFL team",
    "INELIGIBLE_FOR_SLOT": "Can't play this slot",
}
SLOT_SHORT = {"SUPER_FLEX": "SF", "FLEX": "FLX", "REC_FLEX": "RFX", "WRRB_FLEX": "W/R", "IDP_FLEX": "IDP"}
INJURED = ("Out", "IR", "Doubtful", "PUP", "Sus")


def _slot(s: str) -> str:
    return SLOT_SHORT.get(s, s.replace("_", " ")[:4])


def _status(card: dict | None, flag: str | None = None, locked: bool = False) -> str:
    tags = []
    if flag and flag in FLAG_WORDS:
        tags.append(f'<span class="tag bad">{FLAG_WORDS[flag]}</span>')
    elif card and card.get("bye"):
        tags.append('<span class="tag muted">Bye</span>')
    elif card and card.get("injury_status"):
        cls = "warn" if card["injury_status"] == "Questionable" else "bad"
        tags.append(f'<span class="tag {cls}">{escape(card["injury_status"])}</span>')
    elif card and not card.get("team"):
        tags.append('<span class="tag muted">No team</span>')
    pr = (card or {}).get("practice")
    if pr and not (card or {}).get("bye"):
        if pr["rest"]:
            tags.append('<span class="tag muted" title="Did not practice: not injury related">Rest</span>')
        elif pr["status"] == "DNP":
            tags.append(f'<span class="tag bad" title="Did not practice">DNP</span>')
        elif pr["status"] == "Limited":
            tags.append(f'<span class="tag warn" title="Limited in practice">Ltd</span>')
        elif card.get("injury_status"):
            tags.append('<span class="tag good" title="Full practice">Full</span>')
    icons = ui.weather_icons((card or {}).get("weather"))
    if icons:
        tags.append(icons)
    return " ".join(tags)   # "locked" is shown in the game line instead of a tag


def matchup_html(card: dict) -> str:
    """'TEN vs WAS (13th)' with the opponent colored by how many points his defense allows to this position:
    32nd = most allowed (easiest, green), 1st = fewest (toughest, red), as Sleeper shows it."""
    team, opp = card.get("team"), card.get("opponent")
    if not opp:
        return escape(team or "")
    d = card.get("dvp")
    if not d:
        return escape(" ".join(x for x in (team, opp) if x))
    title = f'{d["opp"]} allows {d["ppg"]:.1f} {d["pos"]} pts a game (NFL avg {d["avg"]:.1f})'
    return (f'{escape(team or "")} <span class="mu {d["tier"]}" title="{escape(title)}">{escape(opp)} '
            f'({_ordinal(d["rank"])})</span>')


def vegas_html(card: dict) -> str:
    """'Vegas 24.5' = his team's implied points; green = top third of the week's slate, red = bottom third.
    An arrow shows a big move since the line was first seen this week."""
    vg = card.get("vegas")
    if not vg:
        return ""
    from .lines import describe
    arrow = ""
    if vg.get("flag"):
        from .lines import IMPLIED_MOVE
        mv = vg["move_implied"] if abs(vg["move_implied"]) >= IMPLIED_MOVE else vg["move_total"]
        arrow = f' {"&#9650;" if mv > 0 else "&#9660;"}{abs(mv):g}'
    cls = {"good": "mu good", "bad": "mu bad"}.get(vg["tier"], "mu mid")
    return (f'<span class="{cls}" title="{escape(describe(card.get("team") or "", vg))}">Vegas {vg["implied"]:.1f}'
            f'{arrow}</span>')


def _ordinal(n: int) -> str:
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def _meta(card: dict, slot: str = "", locked: bool = False) -> str:
    """Short game line: position only where the slot doesn't say it, then game, then kickoff or 'locked'."""
    parts = []
    if slot not in ("QB", "RB", "WR", "TE", "K", "DEF"):
        parts.append(escape(card.get("position") or ""))
    game = matchup_html(card)
    if game:
        parts.append(game)
    vg = vegas_html(card) if not (locked or card.get("locked")) else ""
    if vg:
        parts.append(vg)
    if locked or card.get("locked"):
        parts.append("locked")
    else:
        when = pt(card.get("kickoff_utc"), "%a %-I:%M%p").replace("AM", "a").replace("PM", "p")
        if when:
            parts.append(f'<span style="white-space:nowrap">{when}</span>')
    return " · ".join(p for p in parts if p)


LINK_PLAYERS = {"on": False}   # set per render: player pages exist this run


def _pname(card: dict) -> str:
    name = escape(card["name"])
    if LINK_PLAYERS["on"] and card.get("player_id"):
        return f'<a href="player-{escape(str(card["player_id"]))}.html" style="color:inherit;text-decoration:none">{name}</a>'
    return name


def _row(slot: str, card: dict | None, flag: str | None = None, locked: bool = False, scale: float = 25.0) -> str:
    if not card:
        return (f'<div class="grid5 trow"><span class="slot">{escape(slot)}</span>'
                f'<div><div class="pn">Empty</div><div class="meta">{_status(None, flag)}</div></div>'
                '<span></span><span></span><div class="sc"><b>&ndash;</b></div></div>')
    v = card_value(card)
    width = 0 if not isinstance(v, (int, float)) or scale <= 0 else max(0, min(100, round(v / scale * 100)))
    tags = _status(card, flag, False)
    lv = card.get("live")
    score_cell = (f'<div class="sc"><b>{pts(v)}</b><div class="bar"><i style="width:{width}%"></i></div></div>' if not lv else
                  f'<div class="sc"><b class="lv">{lv["pts"]:.1f}</b><div class="lvs">'
                  f'{"final" if lv["final"] else "live"}</div></div>')
    return (f'<div class="grid5 trow"><span class="slot">{escape(slot)}</span>'
            f'<div style="min-width:0"><div class="pn">{_pname(card)}</div>'
            f'<div class="meta">{_meta(card, slot, locked)}{" " + tags if tags else ""}</div></div>'
            f'<span class="c3 r">{pts(card.get("proj_pts"))}</span><span class="c3 r">{pts(card.get("expert_pts"))}</span>'
            f'{score_cell}</div>')


def _table(rows: str, head_slot: str = "SLOT") -> str:
    return (f'<div class="card flush"><div class="grid5 thead"><span>{head_slot}</span><span>PLAYER</span>'
            f'<span class="r">SLPR</span><span class="r">EXP</span><span class="r">SCORE</span></div>{rows}</div>')


TEAM_SD = 25.0   # typical spread of a team's weekly score around its projection (league history ~24-27)


def team_live(rows: list[dict]) -> dict:
    """Projected final = points banked by started players + projection still to come."""
    banked = left = full = 0.0
    started, finals, n = False, True, 0
    for r in rows:
        c = r.get("player")
        if not c:
            continue
        n += 1
        val = max(card_value(c) or 0.0, 0.0)
        full += val
        lv = c.get("live")
        if lv:
            started = True
            banked += lv["pts"]
            left += lv["left"]
            finals = finals and lv["final"]
        else:
            left += val
            finals = False
    return {"proj": banked + left, "banked": banked, "left": left, "full": full or 1.0,
            "started": started, "final": started and finals and n > 0}


def win_prob(me: dict, opp: dict) -> float:
    """Normal approximation; each side's uncertainty shrinks with the share of its projection still to play."""
    import math
    sd2 = sum((TEAM_SD ** 2) * (t["left"] / t["full"]) for t in (me, opp))
    diff = me["proj"] - opp["proj"]
    if sd2 <= 1e-9:
        return 1.0 if diff > 0 else 0.0 if diff < 0 else 0.5
    return 0.5 * (1 + math.erf(diff / math.sqrt(2 * sd2)))


def _totals(snap: dict) -> tuple[float, float | None]:
    mine = team_live(snap["lineup"])["proj"]
    opp = snap.get("opponent") or {}
    return mine, (team_live(opp["lineup"])["proj"] if opp.get("lineup") else opp.get("proj_total"))


def _wp(p: float) -> str:
    return "&gt;99%" if p > 0.99 else "&lt;1%" if p < 0.01 else f"{p:.0%}"


def _scoreboard(snap: dict, in_hero: bool = False) -> str:
    me_name = escape(snap["me"].get("team_name") or snap["me"].get("display_name") or "You")
    opp = snap.get("opponent") or {}
    me = team_live(snap["lineup"])
    if not opp.get("lineup"):
        label = "live" if me["started"] else "projected"
        return (f'<div class="score3"><div><div class="nm">{me_name}</div><div class="big me">{me["proj"]:.1f}</div></div>'
                f'<div class="mid"><span class="small">{label}</span></div><div></div></div>')
    th = team_live(opp["lineup"])
    opp_name = escape(opp.get("team_name") or opp.get("display_name") or "Opponent")
    diff = me["proj"] - th["proj"]
    p = win_prob(me, th)
    if me["started"] or th["started"]:
        if me["final"] and th["final"]:
            mid = (f'<b class="{"" if diff >= 0 else "behind"}">{"Won" if diff > 0 else "Lost" if diff < 0 else "Tied"}'
                   f'</b><span class="small sub">final, by {abs(diff):.1f}</span>')
        else:
            mid = (f'<b class="{"" if diff >= 0 else "behind"}">{diff:+.1f}</b>'
                   f'<span class="small sub">live · {_wp(p)} to win</span>')

        def side(t, cls, name, align=""):
            sub = "" if t["final"] else f'<div class="small sub">proj {t["proj"]:.1f}</div>'
            return (f'<div{align}><div class="nm">{name}</div><div class="big {cls}">{t["banked"]:.1f}</div>{sub}</div>')
        return (f'<div class="score3">{side(me, "me", me_name)}<div class="mid">{mid}</div>'
                f'{side(th, "", opp_name, " class=r")}</div>')
    return (f'<div class="score3"><div><div class="nm">{me_name}</div><div class="big me">{me["proj"]:.1f}</div></div>'
            f'<div class="mid"><b class="{"" if diff >= 0 else "behind"}">{diff:+.1f}</b>'
            f'<span class="small sub">projected · {_wp(p)} to win</span></div>'
            f'<div class="r"><div class="nm">{opp_name}</div><div class="big">{th["proj"]:.1f}</div></div></div>')


def _moves(sug: dict) -> list[str]:
    starts, sits = sug.get("start") or [], sug.get("sit") or []
    out = []
    for i, c in enumerate(starts):
        over = f" over {escape(sits[i]['name'])}" if i < len(sits) else ""
        q = " (Questionable)" if c.get("injury_status") == "Questionable" else ""
        out.append(f"Start <b>{escape(c['name'])}</b>{q}{over}")
    for c in sits[len(starts):]:
        out.append(f"Bench <b>{escape(c['name'])}</b>")
    if not out and sug.get("slot_moves"):
        out.append("Rearrange slots: " + escape(", ".join(f'{_slot(r["slot"])} {r["name"]}' for r in sug["lineup"] if r["name"])))
    return out


def _verdict(sug: dict | None) -> str:
    if not sug:
        return f'<div class="strip warn">{icon("alert", 16, 2.4)}Projections unavailable this run</div>'
    if sug.get("blocked") == "schedule":
        return (f'<div class="strip warn">{icon("alert", 16, 2.4)}Kickoff times didn\'t load, so locked players are '
                'unknown. No changes recommended this run; tap refresh.</div>')
    if not sug.get("actionable"):
        return f'<div class="strip ok">{icon("check", 16, 2.6)}Best lineup · no changes</div>'
    rows = "".join(f'<div class="row"><span>{m}</span></div>' for m in _moves(sug))
    slots = ""
    if sug.get("slot_moves"):
        slots = ('<div class="sub small">Then set slots: ' + escape(", ".join(
            f'{_slot(r["slot"])} {r["name"]}' for r in sug["lineup"] if r["name"])) + "</div>")
    return (f'<div class="card"><div class="row"><span class="label warn">Make these changes</span>'
            f'<span class="gain">+{sug["gain"]:.1f} pts</span></div><div class="lines" style="margin-top:8px">{rows}</div>'
            f'{slots}</div>')


def _stats_row(slot: str, c: dict) -> str:
    est, score = c.get("stat_pts"), card_value(c)
    cls = ""
    if isinstance(est, (int, float)) and isinstance(score, (int, float)) and score > 0:
        cls = "good" if est > score * 1.05 else "bad" if est < score * 0.95 else ""
    m = c.get("matchup")
    match = f'{(m - 1) * 100:+.0f}%' if isinstance(m, (int, float)) else "&ndash;"
    recent = " · ".join(f'{x:.1f}' for _, x in (c.get("xfp_recent") or []))
    trend = c.get("usage_trend")
    trend_s = (f'<span style="color:var(--{"good" if trend > 0 else "bad"})">usage {"up" if trend > 0 else "down"} '
               f'{trend:+.1f}</span>') if isinstance(trend, (int, float)) and abs(trend) >= 1 else ""
    total = f'team total {c["implied_total"]:.1f}' if isinstance(c.get("implied_total"), (int, float)) else ""
    sn = c.get("snaps") or {}
    snaps_s = f'snaps {sn["last"]}%' if sn.get("last") is not None and c.get("position") != "QB" else ""
    if snaps_s and isinstance(sn.get("trend"), (int, float)) and abs(sn["trend"]) >= 10:
        snaps_s += f' ({sn["trend"]:+d})'
    meta = " · ".join(x for x in (f"last {len(c.get('xfp_recent') or [])}: {recent}" if recent else "no usage data",
                                  snaps_s, trend_s, total) if x)
    color = f' style="color:var(--{cls})"' if cls else ""
    return (f'<div class="grid5 trow"><span class="slot">{escape(slot)}</span>'
            f'<div style="min-width:0"><div class="pn">{_pname(c)}</div><div class="meta">{meta}</div></div>'
            f'<span class="c3 r">{pts(c.get("xfp"))}</span><span class="c3 r">{match}</span>'
            f'<div class="sc"><b{color}>{pts(est)}</b><span class="meta">vs {pts(score)}</span></div></div>')


def _stats_view(snap: dict) -> str:
    """Tap-to-open shadow view: each player's usage, matchup and what the stats view would do."""
    starters = [(r["slot"], r["player"]) for r in snap["lineup"] if r["player"]]
    if not any(c.get("xfp") is not None for _, c in starters):
        return ""
    sv, sug = snap.get("stats_view") or {}, snap.get("suggestion") or {}
    main = {c["player_id"] for c in sug.get("start", [])} if sug.get("actionable") else set()
    if sv.get("actionable") and {c["player_id"] for c in sv["start"]} != main:
        starts = ", ".join(escape(c["name"]) for c in sv["start"])
        sits = ", ".join(escape(c["name"]) for c in sv["sit"])
        verdict = f'Would start <b>{starts}</b>' + (f' over <b>{sits}</b>' if sits else "")
        if isinstance(sv.get("gain"), (int, float)):
            verdict += f' (+{sv["gain"]:.1f})'
    else:
        verdict = "Agrees with the main lineup"
    bench = sorted([c for c in snap["bench"] if c.get("xfp") is not None and (card_value(c) or 0) > 0],
                   key=lambda c: -(c.get("score_with_stats") or 0))[:6]
    rows = "".join(_stats_row(_slot(s), c) for s, c in starters)
    rows += "".join(_stats_row("BN", c) for c in bench)
    head = ('<div class="grid5 thead"><span></span><span>PLAYER</span><span class="r">USAGE</span>'
            '<span class="r">MATCH</span><span class="r">STATS</span></div>')
    return ('<details class="fold" id="stats"><summary><div><h2>Stats view <span class="tag muted">not applied</span></h2>'
            f'<div class="sub small">{verdict}</div></div><span class="twisty"><span class="o">Usage &amp; matchups</span>'
            f'<span class="c">Hide</span></span></summary><div class="in"><div class="card flush" style="padding:4px 0;border:none">'
            f'{head}{rows}</div>'
            + ('<p style="margin:8px 0"><a href="trends.html"><b>Roster trends &rarr;</b></a> '
               '<span class="sub small">Tap a player for his game-by-game usage.</span></p>' if LINK_PLAYERS["on"] else "")
            + '<p class="sub small"><b>Usage</b>: expected fantasy points from his targets, carries and pass attempts '
            '(ffopportunity), averaged over his last 4 games with the newest weighted most and scored in your league\'s '
            'settings. It measures role and ignores touchdown luck. "Usage up/down" is the change, last 2 games vs the 2 '
            'before. <b>Snaps</b>: share of his team\'s offensive plays last game, with the change (last 2 games vs the 2 before) '
            'when it\'s 10+ points. Context only: it added nothing to Usage in a 2024&ndash;2026 backtest. <b>Match</b>: his team\'s Vegas implied total vs this week\'s average, at half '
            'weight. <b>Stats</b> = Usage &times; Match, shown against his Score (green: stats like him more, red: less). '
            'The stats view moves Score toward Stats by at most 15%. It isn\'t used for recommendations because it lost to '
            'the main Score in the Weeks 1&ndash;9 backtest; the report card tracks it each week.</p></div></details>')


def _practice_note(snap: dict) -> str:
    """Starters with an injury DNP close to kickoff (Thursday's or Friday's report for a Sunday game)."""
    from .advstats import practice_words
    flagged = [(r["slot"], r["player"]) for r in snap["lineup"] if r.get("player") and (r["player"].get("practice") or {}).get("flag")]
    if not flagged:
        return ""
    lines = "".join(f'<div class="body"><b>{_pname(c)}</b> <span class="sub small">{escape(_slot(slot))}</span> · '
                    f'{escape(practice_words(c["practice"]))}</div>' for slot, c in flagged)
    return ('<div class="card"><div class="row"><span class="label warn">Didn\'t practice</span></div>'
            f'<div class="lines" style="margin-top:6px">{lines}</div><p class="sub small">Game designations come out the day '
            'before the game (Friday for Sunday); inactives 90 minutes before kickoff. Have a backup ready.</p></div>')


def _weather_note(snap: dict) -> str:
    """One line per flagged game that involves your players or your opponent's starters."""
    games = {}
    mine = [r["player"] for r in snap["lineup"] if r.get("player")] + list(snap.get("bench") or [])
    theirs = [r["player"] for r in (snap.get("opponent") or {}).get("lineup", []) if r.get("player")]
    for who, cards in (("you", mine), ("opp", theirs)):
        for c in cards:
            wx = c.get("weather") or {}
            if not wx.get("flags"):
                continue
            key = wx.get("stadium") or c.get("team")
            g = games.setdefault(key, {"wx": wx, "game": " ".join(x for x in (c.get("team"), c.get("opponent")) if x),
                                       "you": [], "opp": []})
            g[who].append(c["name"])
    if not games:
        return ""
    lines = []
    for g in games.values():
        wx = g["wx"]
        who = []
        if g["you"]:
            who.append("yours: " + ", ".join(escape(n) for n in g["you"]))
        if g["opp"]:
            who.append("opponent's: " + ", ".join(escape(n) for n in g["opp"]))
        roof = " Retractable roof: may close." if wx.get("roof") == "retractable" else ""
        lines.append(f'<div class="body">{ui.weather_icons(wx)} <b>{escape(", ".join(wx["flags"]))}</b> · {escape(g["game"])} at '
                     f'{escape(wx.get("stadium") or "")}: {escape(wx.get("detail") or "")}.{roof}'
                     f'<div class="sub small">{"; ".join(who)}</div></div>')
    as_of = pt(next(iter(games.values()))["wx"].get("as_of"), "%a %-I:%M %p")
    legend = (f'<div class="sub small" style="margin-top:6px">{ui.icon("wind", 12, 2.4)} wind &nbsp;{ui.icon("rain", 12, 2.4)} rain '
              f'&nbsp;{ui.icon("snow", 12, 2.4)} snow &nbsp;·&nbsp; outline = flag, filled = strong</div>')
    return ('<div class="card"><div class="row"><span class="label blue">Weather</span>'
            f'<span class="sub small">forecast {as_of}</span></div>{legend}<div class="lines" style="margin-top:6px">{"".join(lines)}'
            '</div><p class="sub small">Context only: Vegas totals already reflect most weather, so Score isn\'t changed. '
            'Kickoff plus 3 hours at the stadium (Open-Meteo).</p></div>')


def _report_card(grades: list[dict]) -> str:
    if not grades:
        return ""
    from .grades import stats_streak
    rows = "".join(
        f'<tr class="{"bt" if g.get("source") == "backtest" else ""}"><td>Wk {g["week"]}</td>'
        f'<td class="r">{pts(g.get("you"))}</td><td class="r">{pts(g.get("app"))}</td><td class="r">{pts(g.get("sleeper"))}</td>'
        f'<td class="r">{pts(g.get("stats"))}</td><td class="r">{pts(g.get("best"))}</td></tr>'
        for g in sorted(grades, key=lambda g: -g["week"]))
    tot = lambda k: sum(g.get(k) or 0 for g in grades)
    note = ("Stats view has beaten the app 3 weeks running. Consider switching it on."
            if stats_streak(grades) else
            "Gray rows are backtest weeks (before the app existed, no injury info). Stats view is shadow-only.")
    return ('<details class="fold"><summary><h2>Report card</h2><span class="twisty"><span class="o">Show</span>'
            '<span class="c">Hide</span></span></summary><div class="in">'
            '<table class="plain"><tr class="h"><td>Week</td><td class="r">You</td><td class="r">App</td>'
            '<td class="r">Sleeper</td><td class="r">Stats</td><td class="r">Best</td></tr>'
            f'{rows}<tr class="tot"><td>Season</td><td class="r">{tot("you"):.1f}</td><td class="r">{tot("app"):.1f}</td>'
            f'<td class="r">{tot("sleeper"):.1f}</td><td class="r">&ndash;</td><td class="r">{tot("best"):.1f}</td></tr></table>'
            f'<p class="sub small">Points your lineup scored under each approach. {note}</p></div></details>')


def _blend_note(ds: dict) -> str:
    if ds.get("consensus_players"):
        w = ds.get("blend_weight", 0.5)
        return (f"Score blends Sleeper's projection in your scoring ({1 - w:.0%}) with the expert consensus ({w:.0%}, "
                f"FantasyPros via DynastyProcess, {ds.get('consensus_scrape_date')}). SLPR = Sleeper, EXP = experts.")
    return "Score = Sleeper projection in your league scoring. Expert consensus was unavailable this run."


def render(snap: dict) -> str:
    """The Lineup page (lineup.html)."""
    ds = snap.get("data_status") or {}
    LINK_PLAYERS["on"] = bool(ds.get("usage_pages"))
    starters = [r for r in snap["lineup"]]
    scale = max([card_value(r["player"]) or 0 for r in starters] + [1.0])
    rows = "".join(_row(_slot(r["slot"]), r["player"], r["flag"], r.get("locked"), scale) for r in starters)
    mine, _ = _totals(snap)
    rows += (f'<div class="grid5 trow"><span></span><b class="pn">Projected total</b><span></span><span></span>'
             f'<div class="sc"><b>{mine:.1f}</b></div></div>')

    bench = sorted(snap["bench"], key=lambda c: -(card_value(c) or 0))
    top3 = " · ".join(f'{escape(c["name"])} {pts(card_value(c))}' for c in bench[:3] if (card_value(c) or 0) > 0)
    hurt = {}
    for c in bench + list(snap.get("reserve") or []):
        s = c.get("injury_status") or ("IR" if c in (snap.get("reserve") or []) else None)
        if s in INJURED:
            hurt.setdefault(s, []).append(escape(c["name"]))
    hurt_line = " · ".join(f'{s}: {", ".join(n)}' for s, n in hurt.items())
    bench_rows = "".join(_row("BN", c, scale=scale) for c in bench)
    taxi = ", ".join(escape(c["name"]) for c in snap.get("taxi") or [])
    bench_html = (f'<details class="fold"><summary><div><h2>Bench</h2><div class="sub small">{top3 or "No bench points"}</div>'
                  + (f'<div class="small" style="color:var(--warn)">{hurt_line}</div>' if hurt_line else "")
                  + f'</div><span class="twisty"><span class="o">All {len(bench)}</span><span class="c">Hide</span></span>'
                  f'</summary><div class="in">{_table(bench_rows, "")}'
                  + (f'<p class="sub small">Taxi: {taxi}</p>' if taxi else "") + '</div></details>')

    opp_html = ""
    opp = snap.get("opponent")
    if opp:
        oscale = max([card_value(r["player"]) or 0 for r in opp["lineup"]] + [1.0])
        orows = "".join(_row(_slot(r["slot"]), r["player"], r["flag"], r.get("locked"), oscale) for r in opp["lineup"])
        opp_html = (f'<details class="fold"><summary><h2>{escape(opp.get("team_name") or "Opponent")} '
                    f'<span class="sub">{pts(opp.get("proj_total"))}</span></h2><span class="twisty"><span class="o">Show lineup</span>'
                    f'<span class="c">Hide</span></span></summary><div class="in">{_table(orows)}</div></details>')

    byes = ", ".join(ds.get("bye_teams") or []) or "none"
    body = f"""<div class="stack">
<div class="card">{_scoreboard(snap)}</div>
{_verdict(snap.get("suggestion"))}
{_table(rows)}
{_practice_note(snap)}
{_weather_note(snap)}
{bench_html}
{_stats_view(snap)}
{opp_html}
{_report_card(snap.get("grades") or [])}
{ui.footer(escape(_blend_note(ds)) + ' Matchup rank (e.g. "@ NO (30th)"): fantasy points the defense '
           'has allowed to his position per game this season, scored your way; 32nd allows the most. Green 17th&ndash;32nd, '
           'amber 9th&ndash;16th, red 1st&ndash;8th. Context only: it didn\'t improve predictions beyond Vegas in a '
           '2024&ndash;2026 backtest, so Score isn\'t changed. Vegas 24.5: points his team is expected to score '
           '(the over/under split by the spread); green = top third of the week, red = bottom third; an arrow marks '
           'a move of 2.5+ points since the app first saw the line this week (usually news). Context only.' + f' Projections: Sleeper ({escape(str(ds.get("projections_source")))}, '
           f'{ds.get("projections_count")} players). Byes: {escape(byes)}. Times are Pacific.')}
</div>"""
    return ui.page(f"Lineup &middot; Week {snap['week']}", "lineup",
                   f"Week {snap['week']}", "Lineup", snap.get("generated_at"), body)


def _record(trades: dict | None) -> str:
    me = (trades or {}).get("me") or {}
    if "wins" not in me:
        return ""
    r = me.get("record_rank")
    suffix = "th" if r and 10 <= r % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get((r or 0) % 10, "th")
    return f" · {me['wins']}-{me['losses']}" + (f", {r}{suffix}" if r else "")


def _trade_card(trades: dict | None) -> str:
    targets = (trades or {}).get("targets") or []
    if not targets:
        return ""
    t = targets[0]
    phrase = {"rebuilder": "is rebuilding", "middle": "is in between", "contender": "is contending"}.get(t["owner_label"], "")
    offer = ", ".join(escape(a["label"]) + (f' ({escape(a["injury_status"])})' if a.get("injury_status") else "")
                      for a in t["offer"]["assets"])
    return (f'<a class="card" href="trades.html#t1"><div class="row"><span class="label good">Top trade</span>'
            f'<span class="sub small">1 of {len(targets)} targets</span></div>'
            f'<div class="title">{escape(t["name"])} is gettable</div>'
            f'<div class="body">{escape(t["owner"])} {phrase}. Offer {offer}.</div>'
            f'<div class="row" style="margin-top:6px"><span class="gain">+{fmt(t["gain"])} lineup value</span>'
            f'<span class="gain">See offer &rarr;</span></div></a>')


def _pct(x, status: str | None = None) -> str:
    """Simulated odds, never shown as 100% or 0% unless it's settled by math."""
    if x is None:
        return "&ndash;"
    if status == "clinched":
        return "In"
    if status == "eliminated":
        return "Out"
    if x >= 0.995:
        return ">99%"
    if x <= 0.005:
        return "<1%"
    return f"{x:.0%}"


# What a failed source means for you, shown on Today when it happens.
DATA_IMPACT = {
    "Schedule": "kickoff times unknown, so no lineup changes are recommended",
    "Schedule (saved copy used)": "kickoff times from the last good run; locks still work",
    "Sleeper projections": "no projections, so no lineup advice",
    "Expert rankings": "Score uses Sleeper projections only",
    "Player IDs": "Score uses Sleeper projections only; usage stats off",
    "Usage stats": "stats view and player pages not updated",
    "Practice reports": "no practice tags this run",
    "Weather": "no weather flags this run",
    "Vegas lines": "no Vegas numbers this run",
    "Matchup ranks": "no matchup ranks this run",
    "Snap counts": "no snap share this run",
    "Player detail stats": "player-page detail partly missing",
    "Player pages": "player pages not updated",
    "Report card": "report card not updated",
    "Waivers": "Waivers tab not updated",
    "Trade targets": "Trades tab not updated",
    "KeepTradeCut": "trade values use FantasyCalc only",
    "Playoff odds": "playoff card not updated",
    "Playoff bracket": "playoff card not updated",
}
CRITICAL = {"Schedule", "Sleeper projections"}


def _data_check(snap: dict) -> str:
    """Today's first card when any data source failed this run; nothing when all loaded."""
    ws = (snap.get("data_status") or {}).get("warnings") or []
    if not ws:
        return ""
    bad = any(w["source"] in CRITICAL for w in ws)
    items = "".join(f'<div class="body small"><b>{escape(w["source"])}</b>: '
                    f'{escape(DATA_IMPACT.get(w["source"], "not updated this run"))}</div>' for w in ws)
    head = ("Lineup advice is affected" if bad else
            f'{len(ws)} source{"s" if len(ws) != 1 else ""} didn\'t load this run')
    return (f'<div class="card"><div class="row"><span class="label {"bad" if bad else "warn"}">Data check</span>'
            f'<span class="sub small">tap refresh to retry</span></div><div class="title">{head}</div>'
            f'<div class="lines" style="margin-top:4px">{items}</div></div>')


def _bracket_card(br: dict, snap: dict) -> str:
    """Playoff mode: this round, the opponent, win chance, what a win or loss leads to, and the bracket."""
    from .bracket import _label
    st = br.get("status")
    seed = f' as the {br["my_seed"]} seed' if br.get("my_seed") else ""
    head, body = "", ""
    if st == "pending":
        head, body = "Playoffs start this week", f"Sleeper hasn't published the bracket yet. You're in{seed}."
    elif st == "out":
        head, body = "Missed the playoffs", "Lineup advice still runs for the rest of the season."
    elif st == "champion":
        head, body = "League champion", "You won the title."
    elif st == "eliminated":
        head, body = "Eliminated", "Season's over for the title. Dynasty mode: trades and waivers still update."
    elif st == "bye":
        nx = br.get("next") or {}
        head = f'First-round bye{seed}'
        body = (f'{escape(nx.get("round_name", "Next round"))} in Week {nx["weeks"][0]} vs '
                f'{escape(_label(nx.get("opponent")))}.' if nx else "")
    else:
        opp = br.get("opponent") or {}
        head = f'{escape(br["round_name"])} vs {escape(_label(opp))}'
        parts = []
        o = snap.get("opponent") or {}
        if br.get("decided"):
            parts.append("You won this round." if br.get("won") else "You lost this round.")
        elif o.get("lineup"):
            me, th = team_live(snap["lineup"]), team_live(o["lineup"])
            parts.append(f'{_wp(win_prob(me, th))} to win, {me["proj"]:.0f}&ndash;{th["proj"]:.0f} '
                         f'{"live projection" if me["started"] or th["started"] else "projected"}.')
        if br.get("if_win") and not (br.get("decided") and not br.get("won")):
            w = br["if_win"]
            parts.append(f'Win: {escape(w["round_name"].lower())} vs {escape(_label(w.get("opponent")))} '
                         f'in Week {w["weeks"][0]}.')
        if br.get("if_lose") and not (br.get("decided") and br.get("won")):
            parts.append(f'Lose: {escape(br["if_lose"]["round_name"].lower())} in Week {br["if_lose"]["weeks"][0]}.')
        elif st == "playing" and not br.get("decided") and br["round"] < br["rounds"]:
            parts.append("Lose: you're out of the title race.")
        body = f'You\'re the {br["my_seed"]} seed. ' * bool(br.get("my_seed")) + " ".join(parts)
    rows = ""
    for rd in br.get("bracket") or []:
        ms = "".join(
            f'<div class="row small"><span>{"<b>" if m["mine"] else ""}{escape(_label(m["t1"]))} vs '
            f'{escape(_label(m["t2"]))}{"</b>" if m["mine"] else ""}'
            + (f' <span class="sub">({escape(_ord_place(m["p"]))})</span>' if m.get("p") and m["p"] != 1 else "")
            + f'</span><span class="num">{"&#10003; " + escape(_winner(m)) if m.get("w") else ""}</span></div>'
            for m in rd["matches"] if m["mine"] or not m.get("p") or m["p"] == 1)
        rows += (f'<div class="sub small" style="margin-top:8px">{escape(rd["name"])} &middot; Week '
                 f'{"&ndash;".join(str(w) for w in rd["weeks"])}</div>{ms}')
    fold = (f'<details style="margin-top:8px"><summary class="sub small" style="cursor:pointer">Bracket</summary>'
            f'{rows}</details>') if rows else ""
    return (f'<div class="card"><div class="row"><span class="label blue">Playoffs</span>'
            f'<span class="sub small">Week {br["week"]}</span></div><div class="title">{head}</div>'
            f'<div class="body">{body}</div>{fold}</div>')


def _winner(m: dict) -> str:
    for k in ("t1", "t2"):
        t = m.get(k) or {}
        if t.get("roster_id") == m.get("w"):
            return t["name"]
    return ""


def _ord_place(p: int) -> str:
    return f"{p}{'th' if 10 <= p % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(p % 10, 'th')} place"


def _playoff_card(po: dict | None) -> str:
    if not po:
        return ""
    me = po["me"]
    tied = [r for r in po["standings"] if r["wins"] == me["wins"] and not r["me"]]
    pos = f'{me["rank"]}{"th" if 10 <= me["rank"] % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(me["rank"] % 10, "th")}'
    tie_s = f' (tied on record with {len(tied)} other team{"s" if len(tied) != 1 else ""})' if tied else ""
    nxt = po["remaining"][0] if po["remaining"] else None
    nxt_s = ""
    if nxt and nxt["opponent"]:
        live = " (in progress)" if nxt.get("in_progress") else ""
        nxt_s = (f' Week {nxt["week"]}{live} vs {escape(nxt["opponent"])}: {_pct(nxt["win_pct"])} to win, '
                 f'{nxt["my_proj"]:.0f}&ndash;{nxt["opp_proj"]:.0f} projected.')
    swing = ""
    if po.get("if_win_all") is not None and po.get("if_lose_all") is not None and po["remaining"]:
        n = len(po["weeks_simulated"])
        swing = (f' Win {"out" if n > 1 else "this week"}: {_pct(po["if_win_all"])}. '
                 f'Lose {"out" if n > 1 else "this week"}: {_pct(po["if_lose_all"])}.')
    bye = f' Bye (top {po["byes"]}): {_pct(me["bye_pct"], me.get("bye_status"))}.' if po.get("byes") else ""
    seeds = sorted(((float(v), int(k)) for k, v in (po.get("my_seed") or {}).items()), reverse=True)
    likely = [k for v, k in seeds[:2] if v >= 0.15]
    seed_s = ""
    if likely:
        sfx = lambda n: f'{n}{"th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")}'
        seed_s = " Most likely seed: " + " or ".join(sfx(k) for k in sorted(likely)) + "."
    if me.get("status") == "clinched":
        title, swing = "Playoff spot clinched", ""
    elif me.get("status") == "eliminated":
        title, swing = "Out of the playoff race", ""
    elif me["playoff_pct"] >= 0.995:
        title, swing = "Playoff spot all but clinched", ""
    else:
        title = f'{_pct(me["playoff_pct"])} to make the playoffs'
    weeks = po["weeks_simulated"]
    left = f'{len(weeks)} regular-season week{"s" if len(weeks) != 1 else ""} left'
    rows = "".join(
        f'<tr{" class=me" if r["me"] else ""}><td>{r["rank"]}</td><td>{"<b>" if r["me"] else ""}{escape(r["name"])}'
        f'{"</b>" if r["me"] else ""}</td><td class="r">{r["wins"]}-{r["losses"]}</td><td class="r">{r["fpts"]:,.0f}</td>'
        f'<td class="r">{_pct(r["playoff_pct"], r.get("status"))}</td>'
        + (f'<td class="r">{_pct(r["bye_pct"], r.get("bye_status"))}</td>' if po.get("byes") else "")
        + '</tr>' for r in po["standings"])
    cut = po["playoff_teams"]
    sched = "".join(
        f'<div class="row small"><span>Wk {x["week"]} vs {escape(x["opponent"] or "?")} ({x["opp_rank"]})</span>'
        f'<span class="num">{x["my_proj"]:.0f}&ndash;{x["opp_proj"]:.0f} · {_pct(x["win_pct"])}</span></div>'
        for x in po["remaining"] if x["opponent"])
    return (f'<div class="card"><div class="row"><span class="label blue">Playoff race</span>'
            f'<span class="sub small">{left}</span></div>'
            f'<div class="title">{title}</div>'
            f'<div class="body">{me["wins"]}-{me["losses"]}, {pos}{tie_s}. Top {cut} get in.{bye}{seed_s}{nxt_s}{swing}</div>'
            f'<details style="margin-top:8px"><summary class="sub small" style="cursor:pointer">Standings and odds</summary>'
            f'<table class="plain" style="margin-top:6px"><tr class="h"><td></td><td>Team</td><td class="r">W-L</td>'
            f'<td class="r">PF</td><td class="r">Playoffs</td>' + ('<td class="r">Bye</td>' if po.get("byes") else "")
            + f'</tr>{rows}</table>'
            + (f'<div class="lines" style="margin-top:8px">{sched}</div>' if sched else "")
            + f'<p class="sub small">{po["sims"]:,} simulations of the remaining weeks from Sleeper projections '
            f'(blended with each team\'s season average){" and the weekly median game" if po.get("median_game") else ""}. '
            f'Ties go to points for.</p></details></div>')


def _trade_window_open(trades: dict | None) -> bool:
    """False between the trade deadline and the end of the season: no point showing trade ideas."""
    if not trades:
        return False
    dl, wk = trades.get("deadline_week"), trades.get("week")
    return not (dl and wk and int(dl) < int(wk) <= 18)


def _waiver_card(w: dict | None) -> str:
    if not w:
        return ""
    meta = f'${w["my_left"]} left · {w["weeks_left"]} weeks'
    adds, streams = w.get("adds") or [], w.get("streamers") or []
    if adds:
        r = adds[0]
        title = f'Bid ${r["bid"]["bid"]} on {escape(r["name"])}'
        body = (f'{escape(r["pos"] or "")}, {escape(r.get("nfl_team") or "FA")}. '
                + (f'Improves your lineup by {fmt(r["ros_gain"])} for the rest of the season.' if r["ros_gain"] > 0
                   else f'Adds {r["playoff_gain"]:.1f} pts/week to your playoff lineup.' if (r.get("playoff_gain") or 0) >= 1
                   else f'Backup to your RB {escape(r["handcuff_for"])}.' if r.get("handcuff_for")
                   else f'Stash value {fmt(r["dynasty"])}.')
                + (f' {len(adds) - 1} more worth a claim.' if len(adds) > 1 else ""))
    elif streams:
        r = streams[0]
        title = f'Stream {escape(r["name"])}'
        body = f'+{r["week_gain"]:.1f} points to this week\'s best lineup. Bid ${r["bid"]["bid"]}.'
    else:
        title = "Nothing worth a bid"
        body = "Nobody on the wire would start for you. Depth options are $1 claims."
    return (f'<a class="card" href="waivers.html"><div class="row"><span class="label warn">Waivers</span>'
            f'<span class="sub small">{meta}</span></div><div class="title">{title}</div><div class="body">{body}</div></a>')


def _grade_card(grades: list[dict]) -> str:
    live = [g for g in grades if isinstance(g.get("you"), (int, float)) and isinstance(g.get("best"), (int, float))]
    if not live:
        return ""
    g = max(live, key=lambda g: g["week"])
    if g["best"] - g["you"] < 0.05:
        title, body = f'Week {g["week"]}: perfect lineup', f'You scored {g["you"]:.1f}, the most your roster could have scored.'
    else:
        app = f' The app\'s lineup would have scored {g["app"]:.1f}.' if isinstance(g.get("app"), (int, float)) else ""
        title = f'Week {g["week"]}: {g["you"]:.1f} points'
        body = f'Best possible was {g["best"]:.1f}.{app}'
    return (f'<a class="card" href="lineup.html"><span class="label blue">Report card</span>'
            f'<div class="title">{title}</div><div class="body">{body}</div></a>')


def render_today(snap: dict, trades: dict | None = None, waivers: dict | None = None,
                 playoffs: dict | None = None) -> str:
    """The home page (index.html): what needs doing, one card each."""
    sug = snap.get("suggestion")
    if not sug:
        top, msg, cls, moves = "PROJECTIONS UNAVAILABLE", "Sleeper didn't return projections this run.", "act", ""
    elif sug.get("blocked") == "schedule":
        top, msg, cls, moves = ("CHECK BEFORE MOVING ANYONE", "Kickoff times didn't load, so the app can't tell who has "
                                "already played. Refresh in a few minutes.", "act", "")
    elif sug.get("actionable"):
        mv = _moves(sug)
        top = f'{len(mv)} CHANGE{"S" if len(mv) != 1 else ""} TO MAKE'
        msg = f'Your best lineup scores {sug["gain"]:.1f} more.'
        cls = "act"
        moves = '<div class="moves">' + "<br>".join(mv) + "</div>"
    else:
        top, msg, cls, moves = "LINEUP IS SET", "No changes needed. You're starting the best possible lineup.", "", ""
    hero = (f'<a class="hero {cls}" href="lineup.html"><div class="h-top"><span style="display:flex;align-items:center;gap:8px">'
            f'{icon("check" if not cls else "alert", 18, 2.4)}{top}</span><span style="font-weight:500">View &rarr;</span></div>'
            f'<div class="h-msg">{msg}</div>{moves}{_scoreboard(snap, in_hero=True)}</a>')
    trade = _trade_card(trades) if _trade_window_open(trades) else ""
    po_card = _bracket_card(playoffs, snap) if playoffs and "status" in playoffs else _playoff_card(playoffs)
    cards = "".join(c for c in (po_card, trade, _waiver_card(waivers),
                                _grade_card(snap.get("grades") or [])) if c)
    body = (f'<div class="stack">{_data_check(snap)}{hero}' + (f'<div class="section">Worth a look</div>{cards}' if cards else "")
            + ui.footer(f'Updated {pt(snap.get("generated_at"), "%a %b %-d, %-I:%M %p PT")}.') + '</div>')
    return ui.page(f"Today &middot; Week {snap['week']}", "today", f"Week {snap['week']}{_record(trades)}", "Today",
                   snap.get("generated_at"), body)
