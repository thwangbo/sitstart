"""Today (home) and Lineup pages, in the shared look from ui.py."""

from __future__ import annotations

from html import escape

from . import ui
from .sleeper import card_value
from .ui import fmt, icon, pill, pt, pts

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
        st = card["injury_status"]
        if st == "Questionable":
            tags.append('<span class="tag warn" title="Questionable">Q</span>')
        else:
            tags.append(f'<span class="tag bad">{escape(st)}</span>')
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
    if (card or {}).get("close_call") and len(tags) < 2:
        tags.append('<span class="tag blue">Close call</span>')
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
    tier = vg["tier"] if vg["tier"] in ("good", "bad") else "mid"
    return (f'<span class="vg" title="{escape(describe(card.get("team") or "", vg))}">Vegas <b class="{tier}">'
            f'{vg["implied"]:.1f}{arrow}</b></span>')


def opp_html(card: dict) -> str:
    """'vs WAS (13th)': matchup_html without his own team."""
    opp = card.get("opponent")
    if not opp:
        return ""
    d = card.get("dvp")
    if not d:
        return escape(opp)
    title = f'{d["opp"]} allows {d["ppg"]:.1f} {d["pos"]} pts a game (NFL avg {d["avg"]:.1f})'
    return f'<span class="mu {d["tier"]}" title="{escape(title)}">{escape(opp)} ({_ordinal(d["rank"])})</span>'


def _ordinal(n: int) -> str:
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def _meta(card: dict, slot: str = "", locked: bool = False) -> str:
    """Second line of a player row: kickoff (or Locked), opponent with matchup rank, Vegas total."""
    if card.get("bye"):
        return "No game this week"
    is_locked = locked or card.get("locked")
    parts = ["Locked" if is_locked else pt(card.get("kickoff_utc"), "%a %-I:%M %p"), opp_html(card)]
    if not is_locked:
        parts.append(vegas_html(card))
    if not card.get("opponent") and not card.get("bye"):
        parts.append(escape(card.get("team") or ""))
    return " · ".join(p for p in parts if p)


LINK_PLAYERS = {"on": False}   # set per render: player pages exist this run


def _pname(card: dict) -> str:
    name = escape(card["name"])
    if LINK_PLAYERS["on"] and card.get("player_id"):
        return f'<a href="player-{escape(str(card["player_id"]))}.html" style="color:inherit;text-decoration:none">{name}</a>'
    return name


def _pill_for(slot: str, card: dict | None) -> str:
    if slot == "BN" and card:
        return pill(card.get("position") or "BN")
    return pill(slot)


def _row(slot: str, card: dict | None, flag: str | None = None, locked: bool = False, scale: float = 25.0) -> str:
    """One player: position pill, name + team + tags (line 1), game line (line 2), Score over Sleeper · experts."""
    if not card:
        return (f'<div class="pr">{pill(slot)}<div class="pm"><div class="l1"><span class="pn">Empty</span>'
                f'{_status(None, flag)}</div></div><div class="ps"><b>&ndash;</b></div></div>')
    v = card_value(card) if slot == "BN" else _playing_value(card)
    tags = _status(card, flag, False)
    lv = card.get("live")
    score = (f'<div class="ps"><b>{pts(v)}</b><span>{pts(card.get("proj_pts"))} · {pts(card.get("expert_pts"))}</span></div>'
             if not lv else
             f'<div class="ps"><b class="lv">{lv["pts"]:.1f}</b><span class="lvs">{"final" if lv["final"] else "live"}</span></div>')
    link = LINK_PLAYERS["on"] and card.get("player_id")
    tag, end = ((f'a class="pr" href="player-{escape(str(card["player_id"]))}.html"', "a") if link else ('div class="pr"', "div"))
    return (f'<{tag}>{_pill_for(slot, card)}<div class="pm"><div class="l1"><span class="pn">{escape(card["name"])}</span>'
            f'<span class="tm">{escape(card.get("team") or "")}</span>{tags}</div>'
            f'<div class="l2">{_meta(card, slot, locked)}</div></div>{score}</{end}>')


def _table(rows: str, head: str = "Starters", total: str = "") -> str:
    return (f'<div class="list"><div class="lh"><span class="label">{head}</span><span class="sh"><b>SCORE</b>'
            f'<span>Sleeper · experts</span></span></div>{rows}{total}</div>')


TEAM_SD = 25.0   # typical spread of a team's weekly score around its projection (league history ~24-27)


def _playing_value(card: dict):
    """His Score, or 0 if he's ruled out: an Out starter shouldn't prop up the projected total or the win odds."""
    from .sleeper import OUT_STATUSES
    return 0.0 if card.get("injury_status") in OUT_STATUSES and not card.get("live") else card_value(card)


def team_live(rows: list[dict]) -> dict:
    """Projected final = points banked by started players + projection still to come."""
    banked = left = full = 0.0
    started, finals, n = False, True, 0
    for r in rows:
        c = r.get("player")
        if not c:
            continue
        n += 1
        val = max(_playing_value(c) or 0.0, 0.0)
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


def _seeds(snap: dict, bracket: dict | None) -> tuple[str, str]:
    """' (3)' after each team name in the playoffs."""
    if not bracket or bracket.get("status") not in ("playing", "bye"):
        return "", ""
    mine = f' <i>({bracket["my_seed"]})</i>' if bracket.get("my_seed") else ""
    o = bracket.get("opponent") or {}
    theirs = f' <i>({o["seed"]})</i>' if o.get("seed") else ""
    return mine, theirs


def _scoreboard(snap: dict, bracket: dict | None = None, note: str = "projected", result: str | None = None) -> str:
    """Matchup card body: names on one row, scores on the next, win bar, then the odds."""
    me_name = escape(snap["me"].get("team_name") or snap["me"].get("display_name") or "You")
    opp = snap.get("opponent") or {}
    me = team_live(snap["lineup"])
    s_me, s_opp = _seeds(snap, bracket)
    if not opp.get("lineup"):
        label = "live" if me["started"] else "projected"
        return (f'<div class="mx"><div class="mx-n"><span>{me_name}{s_me}</span></div>'
                f'<div class="mx-s"><b class="me">{me["proj"]:.1f}</b></div><div class="mx-c"><span>{label}</span></div></div>')
    th = team_live(opp["lineup"])
    opp_name = escape(opp.get("team_name") or opp.get("display_name") or "Opponent")
    diff = me["proj"] - th["proj"]
    p = win_prob(me, th)
    if me["started"] or th["started"]:
        a, b, cls = f'{me["banked"]:.1f}', f'{th["banked"]:.1f}', "lv"
        if me["final"] and th["final"]:
            left = (f'<span class="{"good" if diff > 0 else "bad" if diff < 0 else ""}">'
                    f'{"Won" if diff > 0 else "Lost" if diff < 0 else "Tied"}{f" by {abs(diff):.1f}" if diff else ""}</span>')
            right, p = "final", (1.0 if diff > 0 else 0.0 if diff < 0 else 0.5)
        elif result in ("won", "lost"):
            left = (f'<span class="{"good" if result == "won" else "bad"}">'
                    f'{"Win locked up" if result == "won" else "Lost"}</span>')
            right, p = f'proj {me["proj"]:.1f}&ndash;{th["proj"]:.1f}', 1.0 if result == "won" else 0.0
        else:
            left = f'<span class="{"good" if p >= 0.5 else "bad"}">live · {_wp(p)} to win</span>'
            right = f'proj {me["proj"]:.1f}&ndash;{th["proj"]:.1f}'
    else:
        a, b, cls = f'{me["proj"]:.1f}', f'{th["proj"]:.1f}', "me"
        left = f'<span class="{"good" if p >= 0.5 else "bad"}">{_wp(p)} to win</span>'
        right = note
    w = max(2, min(98, round(p * 100)))
    return (f'<div class="mx"><div class="mx-n"><span>{me_name}{s_me}</span><span>{opp_name}{s_opp}</span></div>'
            f'<div class="mx-s"><b class="{cls}">{a}</b><span class="vs">VS</span><b>{b}</b></div>'
            f'<div class="wbar" role="img" aria-label="{_wp(p)} chance to win"><i style="width:{w}%"></i><u></u></div>'
            f'<div class="mx-c">{left}<span>{right}</span></div></div>')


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
        return f'<div class="banner act">{icon("alert", 20, 2.4)}<span><b>Projections unavailable this run</b></span></div>'
    if sug.get("blocked") == "schedule":
        return (f'<div class="banner act">{icon("alert", 20, 2.4)}<span><b>Kickoff times didn\'t load</b><span class="bs">'
                'Locked players are unknown. No changes recommended this run; tap refresh.</span></span></div>')
    if not sug.get("actionable"):
        return f'<div class="banner ok">{icon("check", 20, 2.6)}<span><b>Best lineup. Nothing to change.</b></span></div>'
    rows = "".join(f'<div class="row"><span>{m}</span></div>' for m in _moves(sug))
    slots = ""
    if sug.get("slot_moves"):
        slots = ('<div class="sub small">Then set slots: ' + escape(", ".join(
            f'{_slot(r["slot"])} {r["name"]}' for r in sug["lineup"] if r["name"])) + "</div>")
    return (f'<div class="card"><div class="row"><span class="label warn">Make these changes</span>'
            f'<span class="gain">+{sug["gain"]:.1f} pts</span></div><div class="lines" style="margin-top:8px">{rows}</div>'
            f'{slots}</div>')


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
    """One line per flagged game that involves your players or your opponent's starters. With no flags, one quiet
    line, so clear weather never looks the same as a forecast that didn't load."""
    games, checked, missing = {}, {}, set()
    mine = [r["player"] for r in snap["lineup"] if r.get("player")] + list(snap.get("bench") or [])
    theirs = [r["player"] for r in (snap.get("opponent") or {}).get("lineup", []) if r.get("player")]
    for who, cards in (("you", mine), ("opp", theirs)):
        for c in cards:
            wx = c.get("weather") or {}
            if wx.get("missing"):
                missing.add(wx["stadium"])
            elif wx.get("detail"):
                checked[wx["stadium"]] = wx.get("as_of")
            if not wx.get("flags"):
                continue
            key = wx.get("stadium") or c.get("team")
            g = games.setdefault(key, {"wx": wx, "game": " ".join(x for x in (c.get("team"), c.get("opponent")) if x),
                                       "you": [], "opp": []})
            g[who].append(c["name"])
    if not games and not checked and not missing:
        return ""
    gap = f'No forecast for {escape(", ".join(sorted(missing)))}. ' if missing else ""
    if not games:
        text = (f'Clear for the {len(checked)} outdoor game{"s" if len(checked) != 1 else ""} your matchup is in.'
                if checked else "")
        when = f'forecast {pt(min(checked.values()), "%a %-I:%M %p")}' if checked else "didn't load"
        return (f'<div class="card"><div class="row"><span class="label">Weather</span><span class="sub small">{when}</span></div>'
                f'<div class="sub" style="margin-top:6px">{gap}{text}</div></div>')
    lines = []
    for g in games.values():
        wx = g["wx"]
        who = []
        if g["you"]:
            who.append("Yours: " + ", ".join(escape(n) for n in g["you"]))
        if g["opp"]:
            who.append("Opponent's: " + ", ".join(escape(n) for n in g["opp"]))
        roof = " Retractable roof: may close." if wx.get("roof") == "retractable" else ""
        lines.append(f'<div class="wxr"><span class="wxi">{ui.weather_icons(dict(wx, roof=None), big=True)}</span><span class="pm">'
                     f'<b>{escape(", ".join(wx["flags"]))} <span class="sub">· {escape(g["game"])}</span></b>'
                     f'<span class="body small">{escape(wx.get("detail") or "")} · {escape(wx.get("stadium") or "")}.{roof}</span>'
                     f'<span class="sub small">{"; ".join(who)}</span></span></div>')
    as_of = pt(min(g["wx"].get("as_of") or "" for g in games.values()), "%a %-I:%M %p")
    sources = " and ".join(sorted({g["wx"].get("source") or "Open-Meteo" for g in games.values()}))
    return ('<div class="card"><div class="row"><span class="label">Weather</span>'
            f'<span class="sub small">forecast {as_of}</span></div><div class="wxs">{"".join(lines)}'
            f'</div><p class="foot" style="margin:6px 0 0">{gap}Context only: Vegas totals already reflect most weather, so Score '
            f'isn\'t changed. Kickoff plus 3 hours at the stadium ({sources}). Outline = flag, filled = strong.</p></div>')


def _report_card(grades: list[dict]) -> str:
    if not grades:
        return ""
    rows = "".join(
        f'<tr class="{"bt" if g.get("source") == "backtest" else ""}"><td>Wk {g["week"]}</td>'
        f'<td class="r">{pts(g.get("you"))}</td><td class="r">{pts(g.get("app"))}</td><td class="r">{pts(g.get("sleeper"))}</td>'
        f'<td class="r">{pts(g.get("best"))}</td></tr>'
        for g in sorted(grades, key=lambda g: -g["week"]))
    tot = lambda k: sum(g.get(k) or 0 for g in grades)
    return ('<details class="fold"><summary><h2>Report card</h2><span class="twisty"><span class="o">Show</span>'
            '<span class="c">Hide</span></span></summary><div class="in">'
            '<table class="plain"><tr class="h"><td>Week</td><td class="r">You</td><td class="r">Asst GM</td>'
            '<td class="r">Sleeper</td><td class="r">Best</td></tr>'
            f'{rows}<tr class="tot"><td>Season</td><td class="r">{tot("you"):.1f}</td><td class="r">{tot("app"):.1f}</td>'
            f'<td class="r">{tot("sleeper"):.1f}</td><td class="r">{tot("best"):.1f}</td></tr></table>'
            '<p class="sub small">Points your lineup scored under each approach. Gray rows are backtest weeks (before the '
            'app existed, no injury info). Asst GM and Sleeper = the lineup you\'d have had by following each one all week, up to every kickoff.</p></div></details>')


def _blend_note(ds: dict) -> str:
    if ds.get("consensus_players"):
        w = ds.get("blend_weight", 0.5)
        return (f"Score blends Sleeper's projection in your scoring ({1 - w:.0%}) with the expert consensus ({w:.0%}, "
                f"FantasyPros via DynastyProcess, {ds.get('consensus_scrape_date')}). Under each Score: Sleeper · experts.")
    return "Score = Sleeper projection in your league scoring. Expert consensus was unavailable this run."


def _week_switch(this_week: int, next_week: int, on_next: bool) -> str:
    """Two chips at the top of Lineup while next week's preview exists."""
    chip = lambda href, wk, on: (f'<a class="chip" href="{href}"{" aria-current=page" if on else ""}>Week {wk}</a>')
    return f'<div class="chips wks">{chip("lineup.html", this_week, not on_next)}{chip("next.html", next_week, on_next)}</div>'


def render_next(snap: dict, this_week: int) -> str:
    """Next week's lineup (next.html), built once this week's matchup is decided."""
    from .nextweek import bracket_view
    return render(snap, bracket_view(snap["data_status"]["plan"]), other_week={"week": this_week}, preview=True)


def _preview_note(snap: dict) -> str:
    ds, opp = snap.get("data_status") or {}, snap.get("opponent") or {}
    bits = ["Injury tags are from this week's games until new practice reports come out."]
    if not ds.get("consensus_players"):
        bits.append("Expert ranks for next week aren't out yet, so Score is Sleeper's projection only.")
    if opp.get("best_guess"):
        bits.append(f"{escape((opp.get('team_name') or 'Your opponent').strip())} is shown with their best lineup.")
    elif not opp.get("lineup"):
        bits.append("Your opponent isn't set yet.")
    return f'<div class="note quiet">{icon("clock", 20, 2.2)}<span>{" ".join(bits)}</span></div>'


def render(snap: dict, bracket: dict | None = None, other_week: dict | None = None, preview: bool = False,
           calls: dict | None = None) -> str:
    """The Lineup page (lineup.html). bracket: the playoff bracket report, for seeds and the round name.
    other_week: {"week": n} adds the week switch; preview: this is next week's page."""
    ds = snap.get("data_status") or {}
    LINK_PLAYERS["on"] = bool(ds.get("usage_pages"))
    br = bracket if bracket and "status" in bracket else None
    starters = [r for r in snap["lineup"]]
    rows = "".join(_row(_slot(r["slot"]), r["player"], r["flag"], r.get("locked")) for r in starters)
    mine, _ = _totals(snap)
    total = f'<div class="ltot"><span>Projected total</span><b>{mine:.1f}</b></div>'

    bench = sorted(snap["bench"], key=lambda c: -(card_value(c) or 0))
    nxt = next((c for c in bench if (card_value(c) or 0) > 0), None)
    top = f'· {escape(nxt["name"])} {pts(card_value(nxt))} is next up' if nxt else "· no bench points"
    hurt = {}
    for c in bench + list(snap.get("reserve") or []):
        s_ = c.get("injury_status") or ("IR" if c in (snap.get("reserve") or []) else None)
        if s_ in INJURED:
            hurt.setdefault(s_, []).append(escape(c["name"]))
    hurt_line = " · ".join(f'{k}: {", ".join(n)}' for k, n in hurt.items())
    bench_rows = "".join(_row("BN", c) for c in bench)
    taxi = ", ".join(escape(c["name"]) for c in snap.get("taxi") or [])
    bench_html = (f'<details class="fold"><summary><div><h2>Bench <span class="sub">{top}</span></h2>'
                  + (f'<div class="small" style="color:var(--warn)">{hurt_line}</div>' if hurt_line else "")
                  + f'</div><span class="twisty"><span class="o">All&nbsp;{len(bench)}</span><span class="c">Hide</span></span>'
                  f'</summary><div class="in">{_table(bench_rows, "Bench")}'
                  + (f'<p class="sub small">Taxi: {taxi}</p>' if taxi else "") + '</div></details>')

    opp_html = ""
    opp = snap.get("opponent")
    if opp:
        orows = "".join(_row(_slot(r["slot"]), r["player"], r["flag"], r.get("locked")) for r in opp["lineup"])
        opp_html = (f'<details class="fold"><summary><h2>{escape(opp.get("team_name") or "Opponent")} '
                    f'<span class="sub">· {pts(_totals(snap)[1])}</span></h2><span class="twisty"><span class="o">Show lineup</span>'
                    f'<span class="c">Hide</span></span></summary><div class="in">{_table(orows, "Their starters")}</div></details>')

    from .closecalls_page import lineup_link
    result = None
    if other_week and not preview:
        result = other_week.get("result")
    switch = ""
    if other_week:
        a, b = (other_week["week"], snap["week"]) if preview else (snap["week"], other_week["week"])
        switch = _week_switch(a, b, preview)
    byes = ", ".join(ds.get("bye_teams") or []) or "none"
    note = f'projected · {escape(br["round_name"].lower())}' if br and br.get("status") == "playing" else "projected"
    body = f"""<div class="stack">
{switch}
<div class="card">{_scoreboard(snap, br, note, result)}</div>
{_verdict(snap.get("suggestion"))}
{lineup_link(calls, snap)}
{_preview_note(snap) if preview else ""}
{_table(rows, "Starters", total)}
{_practice_note(snap)}
{_weather_note(snap)}
{bench_html}
{opp_html}
{"" if preview else _report_card(snap.get("grades") or [])}
<details class="fold"><summary><h2>How to read this page</h2><span class="twisty"><span class="o">Show</span><span class="c">Hide</span></span></summary><div class="in">
{ui.footer(escape(_blend_note(ds)) + ' Matchup rank (e.g. "@ NO (30th)"): fantasy points the defense '
           'has allowed to his position per game this season, scored your way; 32nd allows the most. Green 17th&ndash;32nd, '
           'amber 9th&ndash;16th, red 1st&ndash;8th. Context only: it didn\'t improve predictions beyond Vegas in a '
           '2024&ndash;2026 backtest, so Score isn\'t changed. Vegas 24.5: points his team is expected to score '
           '(the over/under split by the spread); green = top third of the week, red = bottom third; an arrow marks '
           'a move of 2.5+ points since the app first saw the line this week (usually news). Context only.' + f' Projections: Sleeper ({escape(str(ds.get("projections_source")))}, '
           f'{ds.get("projections_count")} players). Byes: {escape(byes)}. Times are Pacific.')}
</div></details>
</div>"""
    return ui.page(f"Lineup &middot; Week {snap['week']}", "lineup",
                   f"Week {snap['week']}", "Lineup", snap.get("generated_at"), body, extra_css=LINEUP_CSS)


LINEUP_CSS = """
.wxs{display:flex;flex-direction:column;margin-top:4px}
.wxr{display:flex;gap:10px;align-items:flex-start;padding:10px 0;border-top:1px solid var(--line)}.wxr:first-child{border-top:none}
.wxr .wxi{display:flex;gap:4px;flex-shrink:0;padding-top:1px}
.wks{margin:0 2px}.wks a{display:inline-flex;align-items:center;text-decoration:none}
.wks a[aria-current=page]{background:var(--ink);color:var(--onpill)}
.wxr .pm{gap:3px}.wxr b{font-size:15px;font-weight:600}
"""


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
    mood = {"rebuilder": "rebuilding", "middle": "in between", "contender": "contending"}.get(t["owner_label"], "")
    offer = "".join(f'<span class="oc">{escape(a["label"])}' + (f' ({escape(a["injury_status"])})' if a.get("injury_status") else "")
                    + '</span>' for a in t["offer"]["assets"])
    return (f'<a class="card" href="trades.html#t1"><div class="row"><span class="label good">Top trade</span>'
            f'<span class="sub small">1 of {len(targets)} targets</span></div>'
            f'<div class="pick">{pill(t.get("pos") or "BN")}<span class="pm"><b>{escape(t["name"])}</b>'
            f'<span class="sub small">from {escape(t["owner"])} · <span class="lbl-{escape(t["owner_label"])}">{mood}</span></span></span>'
            f'<span class="ps"><b class="gain">+{fmt(t["gain"])}</b><span>lineup value</span></span></div>'
            f'<div class="chips" style="margin-top:10px">{offer}</div></a>')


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
    "Usage stats": "player pages and roster trends not updated",
    "Practice reports": "no practice tags this run",
    "Weather": "some or all forecasts missing, so weather flags may be incomplete",
    "Vegas lines": "no Vegas numbers this run",
    "Matchup ranks": "no matchup ranks this run",
    "Snap counts": "no snap share this run",
    "Player detail stats": "player-page detail partly missing",
    "Player pages": "player pages not updated",
    "Report card": "report card not updated",
    "Close calls": "close calls missing or incomplete",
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


ROUND_SHORT = {"Quarterfinal": "QF", "Semifinal": "SF", "Final": "Final", "Championship": "Final"}


def _bracket_rows(br: dict) -> str:
    from .bracket import _label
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
    return (f'<details style="margin-top:4px"><summary class="sub small" style="cursor:pointer">Full bracket</summary>'
            f'{rows}</details>') if rows else ""


def _path_card(br: dict, result: str | None = None) -> str:
    """Playoff path: this round and the rounds after it, what a loss means, and the full bracket."""
    from .bracket import _label
    st = br.get("status")
    nxt = br.get("if_win") if st == "playing" else br.get("next")
    if br.get("decided"):
        result = "won" if br.get("won") else "lost"
    won = result == "won"
    steps = []
    for rd in br.get("bracket") or []:
        if rd["r"] < br["round"]:
            continue
        if rd["r"] == br["round"]:
            who, cur = ("Bye" if st == "bye" else "Won" if won else "Lost" if result == "lost" else _label(br.get("opponent"))), not won
        elif rd["r"] == br["round"] + 1 and nxt and (nxt.get("opponent") or {}).get("roster_id"):
            who, cur = (_label(nxt["opponent"]) if result != "lost" else "Out"), won
        elif rd["r"] == br["round"] + 1:
            who, cur = ("Out" if result == "lost" else "TBD"), won
        else:
            who, cur = ("Out" if result == "lost" else "TBD"), False
        steps.append(f'<div class="step{" cur" if cur else ""}"><span>{escape(ROUND_SHORT.get(rd["name"], rd["name"]))} · '
                     f'Wk {rd["weeks"][0]}</span><b>{escape(who)}</b></div>')
    if won and br.get("if_win"):
        tail = f"You're in the {br['if_win']['round_name'].lower()}, Week {br['if_win']['weeks'][0]}."
    elif won:
        tail = "You won the title."
    elif result == "lost" and br.get("if_lose"):
        rn = br["if_lose"]["round_name"]
        tail = (f"Next: {'the ' if rn[0].isdigit() else ''}{rn if rn[0].isdigit() else rn.lower()}, "
                f"Week {br['if_lose']['weeks'][0]}.")
    elif result == "lost":
        tail = "Your season is over."
    elif st == "bye":
        tail = "First-round bye: you play next week."
    elif br.get("if_lose"):
        import re
        rn = br["if_lose"]["round_name"]
        m = re.match(r"(\d+\w\w)-place game", rn)
        tail = (f'Lose this week and you play for {m.group(1)} in Week {br["if_lose"]["weeks"][0]}.' if m
                else f'Lose this week: {escape(rn.lower())} in Week {br["if_lose"]["weeks"][0]}.')
    elif br["round"] < br["rounds"]:
        tail = "Lose this week and you're out of the title race."
    else:
        tail = "Win this week for the title."
    seed = f'{br["my_seed"]} seed' if br.get("my_seed") else ""
    return (f'<div class="card"><div class="row"><span class="label">Your path</span><span class="sub small">{seed}</span></div>'
            f'<div class="steps">{"".join(steps)}</div><div class="sub" style="margin-top:10px">{tail}</div>'
            f'{_bracket_rows(br)}</div>')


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
    fold = _bracket_rows(br)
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
    meta = f'${w["my_left"]} left · {w["weeks_left"]} week{"s" if w["weeks_left"] != 1 else ""}'
    adds, streams = w.get("adds") or [], w.get("streamers") or []
    r = adds[0] if adds else streams[0] if streams else None
    if r:
        if adds:
            why = (f'+{fmt(r["ros_gain"])} rest of season' if r["ros_gain"] > 0
                   else f'+{r["playoff_gain"]:.1f} pts/week in your playoff weeks' if (r.get("playoff_gain") or 0) >= 1
                   else f'Backup to {escape(r["handcuff_for"])}' if r.get("handcuff_for")
                   else f'Stash value {fmt(r["dynasty"])}')
        else:
            why = f'+{r["week_gain"]:.1f} points to this week\'s best lineup'
        b = r["bid"]
        safe = f'<span>${b["aggressive"]} to be safe</span>' if b.get("aggressive", 0) > b["bid"] else '<span>bid</span>'
        more = len(adds) - 1 if adds else len(streams) - 1
        main = (f'<div class="pick">{pill(r.get("pos") or "BN")}<span class="pm"><b>{escape(r["name"])} '
                f'<span class="tm">{escape(r.get("nfl_team") or "FA")}</span></b><span class="sub small">{why}</span></span>'
                f'<span class="ps"><b class="gain">${b["bid"]}</b>{safe}</span></div>')
        link = f'All waiver options' + (f' · {more} more worth a claim' if more > 0 else "")
    else:
        main = ('<div class="title">Nothing worth a bid</div><div class="body">Nobody on the wire would start for you. '
                'Depth options are $1 claims.</div>')
        link = "All waiver options"
    return (f'<div class="card"><div class="row"><span class="label">Waivers</span><span class="sub small">{meta}</span></div>'
            f'{main}<a class="more-link" href="waivers.html"><span>{link}</span>{ui.icon("chevr", 18, 2.2)}</a></div>')


def _grade_card(grades: list[dict]) -> str:
    live = [g for g in grades if isinstance(g.get("you"), (int, float)) and isinstance(g.get("best"), (int, float))]
    if not live:
        return ""
    g = max(live, key=lambda g: g["week"])
    app = g.get("app") if isinstance(g.get("app"), (int, float)) else None
    tiles = [("You", g["you"], ""), ("Asst GM's lineup", app, " good" if app is not None and app > g["you"] + 0.05 else ""),
             ("Best possible", g["best"], "")]
    tiles_html = "".join(f'<div class="tile"><span class="k">{k}</span><span class="v{c}">{pts(v)}</span></div>'
                         for k, v, c in tiles if v is not None)
    if g["best"] - g["you"] < 0.05:
        line = "Perfect lineup: you scored the most your roster could."
    elif app is not None and app - g["you"] >= 0.05:
        line = f'Following Asst GM would have added {app - g["you"]:.1f} points.'
    elif app is not None:
        line = f'Your lineup matched or beat Asst GM\'s; {g["best"] - g["you"]:.1f} points were left on the bench.'
    else:
        line = f'{g["best"] - g["you"]:.1f} points were left on the bench.'
    return (f'<a class="card" href="lineup.html"><div class="row"><span class="label">Week {g["week"]} report card</span></div>'
            f'<div class="tiles" style="margin-top:10px">{tiles_html}</div><div class="sub" style="margin-top:10px">{line}</div></a>')


def _first_kickoff(snap: dict) -> str:
    """'First kickoff Sat 2:00 PM · Charbonnet': your earliest starter still to play."""
    left = [r["player"] for r in snap["lineup"] if r.get("player") and r["player"].get("kickoff_utc")
            and not (r.get("locked") or r["player"].get("locked") or r["player"].get("live"))]
    if not left:
        return "All your starters have kicked off."
    c = min(left, key=lambda c: c["kickoff_utc"])
    who = c["name"].split(" ", 1)[-1]
    return f'{"First" if len(left) == len([r for r in snap["lineup"] if r.get("player")]) else "Next"} kickoff ' \
           f'{pt(c["kickoff_utc"], "%a %-I:%M %p")} · {escape(who)}'


def _status_banner(snap: dict) -> str:
    sug = snap.get("suggestion")
    chev = ui.icon("chevr", 18, 2.2)
    if not sug:
        return (f'<a class="banner act" href="lineup.html">{icon("alert", 20, 2.4)}<span><b>Projections unavailable</b>'
                f'<span class="bs">Sleeper didn\'t return projections this run.</span></span>{chev}</a>')
    if sug.get("blocked") == "schedule":
        return (f'<a class="banner act" href="lineup.html">{icon("alert", 20, 2.4)}<span><b>Check before moving anyone</b>'
                f'<span class="bs">Kickoff times didn\'t load, so the app can\'t tell who has already played. Refresh in a '
                f'few minutes.</span></span>{chev}</a>')
    if sug.get("actionable"):
        mv = _moves(sug)
        return (f'<a class="banner act" href="lineup.html">{icon("alert", 20, 2.4)}<span><b>{len(mv)} change'
                f'{"s" if len(mv) != 1 else ""} to make · +{sug["gain"]:.1f} pts</b><span class="moves">{"<br>".join(mv)}</span>'
                f'</span>{chev}</a>')
    return (f'<a class="banner ok" href="lineup.html">{icon("check", 20, 2.6)}<span><b>Lineup set. Nothing to change.</b>'
            f'<span class="bs">{_first_kickoff(snap)}</span></span>{chev}</a>')


def _next_card(nxt: dict) -> str:
    """Next week's matchup and whether anything needs moving; replaces the status banner once this week is decided."""
    from .nextweek import bracket_view
    p = nxt["data_status"]["plan"]
    head = f'Next · {p["round_name"]} · Week {p["week"]}' if p.get("round_name") else f'Next · Week {p["week"]}'
    sug = nxt.get("suggestion") or {}
    if sug.get("actionable"):
        mv = _moves(sug)
        body = (f'<div class="nx act"><b>{len(mv)} change{"s" if len(mv) != 1 else ""} to make · +{sug["gain"]:.1f} pts</b>'
                f'<span>{"<br>".join(mv)}</span></div>')
    elif sug:
        body = f'<div class="nx"><b>Lineup set</b><span>{_first_kickoff(nxt)}</span></div>'
    else:
        body = '<div class="nx"><span>Projections for next week aren\'t out yet.</span></div>'
    return (f'<div class="card"><div class="row" style="margin-bottom:10px"><span class="label blue">{escape(head)}</span>'
            f'<span class="sub small" style="font-weight:600">{_when(nxt)}</span></div>'
            f'{_scoreboard(nxt, bracket_view(p))}{body}'
            f'<a class="more-link" href="next.html"><span>Week {p["week"]} lineup</span>{ui.icon("chevr", 18, 2.2)}</a></div>')


def _when(snap: dict) -> str:
    me, th = team_live(snap["lineup"]), team_live(((snap.get("opponent") or {}).get("lineup")) or [])
    if me["final"] and (th["final"] or not snap.get("opponent")):
        return "final"
    if me["started"] or th["started"]:
        return "live"
    ks = [r["player"]["kickoff_utc"] for r in snap["lineup"] + ((snap.get("opponent") or {}).get("lineup") or [])
          if r.get("player") and r["player"].get("kickoff_utc")]
    return f'starts {pt(min(ks), "%a")}' if ks else ""


def render_today(snap: dict, trades: dict | None = None, waivers: dict | None = None,
                 playoffs: dict | None = None, nxt: dict | None = None) -> str:
    """The home page (index.html): the matchup, what needs doing, one card each.
    nxt: next week's snapshot, once this week's matchup is decided."""
    result = nxt["data_status"]["plan"]["result"] if nxt else None
    br = playoffs if playoffs and "status" in playoffs else None
    head = (f'{br["round_name"]} · Week {snap["week"]}' if br and br.get("status") == "playing"
            else f'Week {snap["week"]} matchup')
    matchup = (f'<div class="card"><div class="row" style="margin-bottom:10px"><span class="label">{escape(head)}</span>'
               f'<span class="sub small" style="font-weight:600">{_when(snap)}</span></div>{_scoreboard(snap, br, result=result)}</div>')
    if br and br.get("status") in ("playing", "bye"):
        po_card = _path_card(br, result)
    elif br:
        po_card = _bracket_card(br, snap)
    else:
        po_card = _playoff_card(playoffs)
    trade = _trade_card(trades) if _trade_window_open(trades) else ""
    trades_link = ""
    if trades and not trade:
        n = len(trades.get("targets") or [])
        trades_link = (f'<a class="go" href="trades.html"><span><b>Trades</b><span class="sub">Deadline passed · '
                       f'{n} offseason target{"s" if n != 1 else ""}</span></span>{ui.icon("chevr", 18, 2.2)}</a>')
    cards = "".join(c for c in (po_card, trade, _waiver_card(waivers), _grade_card(snap.get("grades") or []), trades_link) if c)
    body = (f'<div class="stack">{_data_check(snap)}{matchup}{_next_card(nxt) if nxt else _status_banner(snap)}{cards}'
            + ui.footer(f'Updated {pt(snap.get("generated_at"), "%a %b %-d, %-I:%M %p PT")}.') + '</div>')
    return ui.page(f"Today &middot; Week {snap['week']}", "today", f"Week {snap['week']}{_record(trades)}", "Today",
                   snap.get("generated_at"), body, extra_css=TODAY_CSS)


TODAY_CSS = """
.pick{display:flex;align-items:center;gap:12px;margin-top:10px}
.pick .pm b{font-size:16px;font-weight:600;line-height:22px}.pick .pm .sub{line-height:17px}
.pick .ps b{font-size:20px;font-weight:800;line-height:22px}.pick .ps span{white-space:nowrap}
.more-link{display:flex;justify-content:space-between;align-items:center;min-height:44px;margin:12px 0 -6px;
border-top:1px solid var(--line);text-decoration:none;color:var(--ink);font-size:14px;font-weight:600}
.more-link svg{color:var(--sub)}
.nx{display:flex;flex-direction:column;gap:2px;margin-top:12px;padding:10px 12px;border-radius:12px;background:var(--okbg);color:var(--okfg)}
.nx b{font-size:15px;font-weight:600}.nx span{font-size:13px;line-height:1.5}.nx.act{background:var(--warnbg);color:var(--warnfg)}
.steps{display:flex;gap:6px;margin-top:10px}
.step{flex:1;display:flex;flex-direction:column;gap:4px;padding:10px;border-radius:12px;background:var(--card2);min-width:0}
.step span{font-size:11px;font-weight:700;letter-spacing:.05em;color:var(--muted);text-transform:uppercase}
.step b{font-size:13.5px;font-weight:600;line-height:1.25}
.step.cur{background:#2A3A55;outline:2px solid var(--blue)}.step.cur span{color:var(--blue)}
"""
