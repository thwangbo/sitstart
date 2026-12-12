"""Player usage detail pages (player-<id>.html) and the roster trends heatmap (trends.html).

Usage = expected fantasy points from a player's targets, carries and pass attempts
(ffopportunity), scored in league settings. It measures role and ignores touchdown luck.
"""

from __future__ import annotations

from html import escape

from . import ui
from .sleeper import card_value
from .ui import pt, pts

EXTRA_CSS = """
.tiles{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px}
.tile{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:10px 12px;display:flex;flex-direction:column}
.tile .k{font-size:11px;font-weight:600;color:var(--sub);letter-spacing:.04em}
.tile .v{font-family:'Space Grotesk',Inter,sans-serif;font-size:22px;font-weight:700}
.tile .s{font-size:11px;color:var(--sub)}
.chart{display:grid;gap:4px;align-items:end;height:150px;border-bottom:1px solid var(--line)}
.col{position:relative;height:150px;display:flex;flex-direction:column;justify-content:flex-end;align-items:center}
.col .b{width:100%;border-radius:3px 3px 0 0;background:var(--xbar)}
.col .d{position:absolute;left:50%;margin-left:-4px;width:8px;height:8px;border-radius:999px;background:var(--ink)}
.col .o{font-size:9px;color:var(--sub);padding-bottom:4px}
.axis{display:grid;gap:4px;margin-top:4px}.axis span{font-size:10px;color:var(--sub);text-align:center}
.legend{display:flex;gap:10px;font-size:11px;color:var(--sub);align-items:center}
.legend i{display:inline-block;width:10px;height:10px;border-radius:2px;background:var(--xbar);margin-right:4px;vertical-align:-1px}
.legend i.dot{width:8px;height:8px;border-radius:999px;background:var(--ink)}
.log{width:100%;border-collapse:collapse;font-size:13px;font-variant-numeric:tabular-nums}
.log td{padding:6px 2px;border-top:1px solid var(--rule)}.log tr:first-child td{border-top:none}
.log .h td{font-size:10px;font-weight:600;color:var(--sub)}.log tr.tot td{font-weight:600}.log td.r{text-align:right;white-space:nowrap}
.heat{width:100%;border-collapse:separate;border-spacing:3px;font-variant-numeric:tabular-nums}
.heat td{font-size:13px}.heat .h td{font-size:10px;font-weight:600;color:var(--sub);text-align:center}
.heat td.c{width:30px;height:26px;border-radius:4px;text-align:center;font-size:10px;font-weight:600}
.heat td.nm{max-width:130px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.heat td.nm a{color:var(--ink);text-decoration:none}
.heat tr.bn td{border-top:0}.heat tr.sep td{height:6px}
.h0{background:var(--h0);color:var(--ink)}.h1{background:var(--h1);color:var(--ink)}.h2{background:var(--h2);color:var(--ink)}
.h3{background:var(--h3);color:#fff}.h4{background:var(--h4);color:#fff}.hx{background:var(--rule);color:var(--sub)}
.up{color:var(--good)}.down{color:var(--bad)}
.duo{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}
.duo>div{border-radius:12px;padding:10px 12px;font-size:13px}
.duo .rise{background:var(--okbg);color:var(--okfg)}.duo .fall{background:var(--warnbg);color:var(--warnfg)}
:root{--xbar:#9FD0B1;--h0:#EEF5F0;--h1:#CFE7D8;--h2:#9FD0B1;--h3:#5FAE81;--h4:#1F7A4D}
@media (prefers-color-scheme:dark){:root{--xbar:#2F6B4B;--h0:#17251D;--h1:#1E3A2A;--h2:#2F6B4B;--h3:#3F9466;--h4:#5CC98E}
.h4{color:#0E1116}}
"""


def player_href(pid: str) -> str:
    return f"player-{escape(str(pid))}.html"


def _bin(v: float) -> str:
    return "h0" if v < 8 else "h1" if v < 12 else "h2" if v < 16 else "h3" if v < 20 else "h4"


def _avg(xs):
    xs = [x for x in xs if isinstance(x, (int, float))]
    return sum(xs) / len(xs) if xs else None


def role_line(pos: str, games: list[dict]) -> str:
    """Last 2 games vs the games before, on the stat that defines the role."""
    if len(games) < 3:
        return ""
    last, before = games[-2:], games[:-2]
    if pos == "QB":
        a, b, what = _avg([g["att"] for g in last]), _avg([g["att"] for g in before]), "pass attempts a game"
        return f"{a:.0f} {what} in his last 2 games, vs {b:.0f} before." if a is not None and b is not None else ""
    if pos == "RB":
        a, b = _avg([g["car_share"] for g in last]), _avg([g["car_share"] for g in before])
        ta, tb = _avg([g["tgt"] for g in last]), _avg([g["tgt"] for g in before])
        if a is None or b is None:
            return ""
        return (f"{a:.0f}% of his team's carries in his last 2 games, vs {b:.0f}% before; "
                f"{ta:.1f} targets a game, vs {tb:.1f}.")
    a, b = _avg([g["tgt_share"] for g in last]), _avg([g["tgt_share"] for g in before])
    if a is None or b is None:
        return ""
    return f"{a:.0f}% of his team's targets in his last 2 games, vs {b:.0f}% before."


def luck_line(season: dict) -> str:
    td, xtd = season.get("td", 0), season.get("xtd", 0.0)
    diff = season["pts"] - season["xfp"]
    if abs(diff) < 1 and abs(td - xtd) < 1:
        return f"Scoring in line with his usage: {season['pts']:.1f} points a game on {season['xfp']:.1f} expected."
    lean = "ahead of" if diff > 0 else "behind"
    return (f"{td} touchdowns on {xtd:.1f} expected; he's scored {season['pts']:.1f} a game on {season['xfp']:.1f} "
            f"expected, running {lean} his usage" + (" (expect some give-back)." if diff > 1.5 else
                                                     " (room to bounce back)." if diff < -1.5 else "."))


def _chart(games: list[dict], week: int) -> str:
    by_wk = {g["week"]: g for g in games}
    weeks = list(range(1, max(week, 2)))
    top = max([g["xfp"] for g in games] + [g["pts"] for g in games] + [10.0]) * 1.08
    cols, axis = [], []
    for w in weeks:
        g = by_wk.get(w)
        if g:
            bh = max(2, round(g["xfp"] / top * 150))
            dh = max(0, round(max(0.0, g["pts"]) / top * 150) - 4)
            cols.append(f'<div class="col" title="Week {w}: {g["xfp"]:.1f} expected, {g["pts"]:.1f} actual">'
                        f'<div class="b" style="height:{bh}px"></div><div class="d" style="bottom:{dh}px"></div></div>')
        else:
            cols.append('<div class="col"><span class="o">&ndash;</span></div>')
        axis.append(f"<span>{w}</span>")
    n = len(weeks)
    return (f'<div class="chart" style="grid-template-columns:repeat({n},minmax(0,1fr))">{"".join(cols)}</div>'
            f'<div class="axis" style="grid-template-columns:repeat({n},minmax(0,1fr))">{"".join(axis)}</div>')


def _log(pos: str, games: list[dict], snaps: dict | None = None) -> str:
    snaps = snaps or {}
    sn = lambda g: f'{snaps[str(g["week"])]}%' if str(g["week"]) in snaps else "&ndash;"
    if pos == "QB":
        head = ["ATT", "CAR"]
        cells = lambda g: [g["att"], g["car"]]
    elif pos == "RB":
        pc = lambda v: f"{v}%" if v is not None else "&ndash;"
        head = ["SNAP", "CAR", "CAR %", "TGT %", "OPP %"]
        cells = lambda g: [sn(g), g["car"], pc(g["car_share"]), pc(g["tgt_share"]), pc(g.get("opp_share"))]
    else:
        head = ["SNAP", "TGT", "TGT %", "AIR %"]
        cells = lambda g: [sn(g), g["tgt"], f'{g["tgt_share"]}%' if g["tgt_share"] is not None else "&ndash;",
                           f'{g["ay_share"]}%' if g["ay_share"] is not None else "&ndash;"]
    if not snaps and pos != "QB":
        head, cells0 = head[1:], cells
        cells = lambda g: cells0(g)[1:]
    rows = "".join(
        f'<tr><td class="sub">{g["week"]}</td><td>{escape(g["opp"])}</td>'
        + "".join(f'<td class="r">{c}</td>' for c in cells(g))
        + f'<td class="r">{g["xfp"]:.1f} / {g["pts"]:.1f}</td></tr>' for g in reversed(games))
    return ('<table class="log"><tr class="h"><td>WK</td><td>OPP</td>' + "".join(f'<td class="r">{h}</td>' for h in head)
            + f'<td class="r">XFP / PTS</td></tr>{rows}</table>')


def _div(a, b, nd=1):
    return f"{a / b:.{nd}f}" if b else "&ndash;"


def _pct(a, b):
    return f"{100 * a / b:.0f}%" if b else "&ndash;"


# Production by game: (header, footnote, cell(game, weekly detail)) per position
def _production_cols(pos: str):
    if pos == "QB":
        return [("CMP%", "completion %", lambda g, d: _pct(g.get("cmp", 0), g["att"])),
                ("Y/A", "passing yards per attempt", lambda g, d: _div(g.get("pass_yd", 0), g["att"])),
                ("YDS", "passing yards", lambda g, d: g.get("pass_yd", 0)),
                ("TD-INT", "passing touchdowns and interceptions", lambda g, d: f'{g.get("pass_td", 0)}-{g.get("int", 0)}'),
                ("RUSH", "rushing yards", lambda g, d: g.get("rush_yd", 0))]
    if pos == "RB":
        return [("YDS", "rushing yards", lambda g, d: g.get("rush_yd", 0)),
                ("YPC", "yards per carry", lambda g, d: _div(g.get("rush_yd", 0), g["car"])),
                ("YAC", "yards after contact per carry (Pro Football Reference)",
                 lambda g, d: _div(d["yaco"], d["yaco_car"]) if d and d.get("yaco_car") else "&ndash;"),
                ("RZ", "carries inside the 20 (inside the 5 in brackets)",
                 lambda g, d: (f'{d["rz_car"]}' + (f' ({d["gl_car"]})' if d["gl_car"] else "")) if d else "&ndash;"),
                ("REC YD", "receiving yards", lambda g, d: g.get("rec_yd", 0))]
    return [("REC", "catches", lambda g, d: g["rec"]),
            ("YDS", "receiving yards", lambda g, d: g.get("rec_yd", 0)),
            ("Y/R", "yards per catch", lambda g, d: _div(g.get("rec_yd", 0), g["rec"])),
            ("YAC", "yards after the catch per catch", lambda g, d: _div(d["yac"], g["rec"]) if d else "&ndash;"),
            ("ADOT", "average depth of target (air yards per target)",
             lambda g, d: _div(d["ay"], d["tgt_ay"]) if d and d.get("tgt_ay") else "&ndash;"),
            ("RZ", "targets inside the 20", lambda g, d: d["rz_tgt"] if d else "&ndash;")]


def _production(pos: str, games: list[dict], weekly: dict | None) -> str:
    """Box-score efficiency by game, with a season line on top."""
    weekly = weekly or {}
    cols = _production_cols(pos)
    if not games:
        return ""
    keys = ("att", "cmp", "pass_yd", "pass_td", "int", "rush_yd", "car", "rec", "rec_yd")
    tot = {k: sum(g.get(k, 0) or 0 for g in games) for k in keys}
    dsum = {}
    for g in games:
        for k, v in (weekly.get(str(g["week"])) or {}).items():
            dsum[k] = dsum.get(k, 0) + v
    season_g = {**tot, "week": "", "opp": ""}
    row = lambda label, g, d, cls="": (f'<tr{cls}><td class="sub">{label}</td><td>{escape(str(g["opp"]))}</td>'
                                       + "".join(f'<td class="r">{f(g, d)}</td>' for _, _, f in cols) + "</tr>")
    body = row("SZN", season_g, dsum or None, ' class="tot"')
    body += "".join(row(g["week"], g, weekly.get(str(g["week"]))) for g in reversed(games))
    notes = " · ".join(f"{h} = {n}" for h, n, _ in cols)
    return (f'<div class="card flush"><table class="log"><tr class="h"><td>WK</td><td>OPP</td>'
            + "".join(f'<td class="r">{h}</td>' for h, _, _ in cols) + f'</tr>{body}</table>'
            f'<div class="sub small" style="padding:6px 2px 0">{notes}. SZN = season.</div></div>')


def snap_line(sn: dict | None) -> str:
    if not sn or sn.get("last") is None:
        return ""
    out = f"On the field for {sn['last']}% of his team's plays last game ({sn['avg']}% over his last {len(sn['recent'])})"
    t = sn.get("trend")
    if isinstance(t, (int, float)) and abs(t) >= 10:
        out += f"; {'up' if t > 0 else 'down'} {abs(t)} points, last 2 games vs the 2 before"
    return out + "."


def advanced_card(pos: str, card: dict, adv: dict | None) -> str:
    from .advstats import context_lines
    adv = adv or {}
    rows = context_lines(pos, (adv.get("players") or {}).get(str(card.get("player_id"))), card,
                         adv.get("defense_pressure") or {}, adv.get("avg") or {})
    if not rows:
        return ""
    body = "".join(f'<tr><td>{escape(k)}<div class="sub small">{escape(n)}</div></td><td class="r"><b>{escape(v)}</b></td></tr>'
                   for k, v, n in rows)
    return (f'<div class="card"><div class="row"><h2>{escape(pos)} detail</h2><span class="sub small">season to date</span></div>'
            f'<table class="plain" style="margin-top:6px">{body}</table></div>')


def render_player(card: dict, profile: dict | None, week: int, generated_at: str | None, where: str,
                  adv: dict | None = None) -> str:
    pos = card.get("position") or ""
    games = (profile or {}).get("games") or []
    inj = card.get("injury_status")
    tag = f' <span class="tag {"warn" if inj == "Questionable" else "bad"}">{escape(inj)}</span>' if inj else ""
    from .page import matchup_html
    game = matchup_html(card)
    when = "locked" if card.get("locked") else pt(card.get("kickoff_utc"), "%a %-I:%M %p")
    meta = " · ".join(x for x in (escape(pos), game, when, where) if x)
    trend = card.get("usage_trend")
    trend_s = (f'<span class="s {"up" if trend > 0 else "down"}">usage {"up" if trend > 0 else "down"} {trend:+.1f}</span>'
               if isinstance(trend, (int, float)) and abs(trend) >= 1 else '<span class="s">last 4 games</span>')
    m = card.get("matchup")
    match_s = f'match {(m - 1) * 100:+.0f}%' if isinstance(m, (int, float)) else "usage × match"
    tiles = (f'<div class="tiles"><div class="tile"><span class="k">USAGE</span><span class="v">{pts(card.get("xfp"))}</span>{trend_s}</div>'
             f'<div class="tile"><span class="k">STATS</span><span class="v">{pts(card.get("stat_pts"))}</span><span class="s">{match_s}</span></div>'
             f'<div class="tile"><span class="k">SCORE</span><span class="v">{pts(card_value(card))}</span><span class="s">Sleeper + experts</span></div></div>')
    if not games:
        body_usage = '<div class="card"><div class="body">No usage data for him this season yet.</div></div>'
    else:
        last = games[-1]
        cap = (f'Week {last["week"]} vs {escape(last["opp"])}: {last["xfp"]:.1f} expected, {last["pts"]:.1f} actual'
               + (f', {last["td"]} TD on {last["xtd"]:.1f} expected.' if last["td"] or last["xtd"] >= 0.5 else "."))
        role = " ".join(x for x in (role_line(pos, games), snap_line(card.get("snaps")) if pos != "QB" else "") if x)
        notes = "".join(f'<div class="body"><b>{k}:</b> {v}</div>' for k, v in
                        (("Role", role), ("Luck", luck_line(profile["season"]))) if v)
        body_usage = (f'<div class="card"><div class="row"><h2>Usage by game</h2><span class="legend"><span><i></i>expected</span>'
                      f'<span><i class="dot"></i>actual</span></span></div><div style="margin-top:10px">{_chart(games, week)}</div>'
                      f'<div class="sub small" style="margin-top:8px">{cap}</div></div>'
                      f'<div class="card flush">{_log(pos, games, profile.get("snaps"))}</div>'
                      f'{_production(pos, games, profile.get("weekly"))}{notes}')
    vegas = ""
    from .advstats import practice_words
    if card.get("practice"):
        vegas += f'<div class="body"><b>Practice:</b> {escape(practice_words(card["practice"]))}.</div>'
    d = card.get("dvp")
    dvp = ""
    if d:
        from .page import _ordinal
        dvp = (f' <span class="mu {d["tier"]}">{escape(d["opp"])}</span> allows {d["ppg"]:.1f} {escape(d["pos"])} points a '
               f'game, {_ordinal(d["rank"])} of {d["of"]} (32nd allows the most; NFL avg {d["avg"]:.1f}).')
    if card.get("vegas"):
        from .lines import describe
        vegas += (f'<div class="body"><b>Matchup:</b> {escape(describe(card.get("team") or "", card["vegas"]))}'
                  + (f' Match {(m - 1) * 100:+.0f}%.' if isinstance(m, (int, float)) else "") + dvp + '</div>')
    elif isinstance(card.get("implied_total"), (int, float)):
        vegas += (f'<div class="body"><b>Matchup:</b> {escape(card.get("team") or "")} is expected to score '
                 f'{card["implied_total"]:.1f} this week' + (f' (Match {(m - 1) * 100:+.0f}%).' if isinstance(m, (int, float)) else ".")
                 + dvp + '</div>')
    elif dvp:
        vegas += f'<div class="body"><b>Matchup:</b>{dvp}</div>'
    wx = card.get("weather") or {}
    if wx.get("flags") or wx.get("detail"):
        flags = f'<b>{escape(", ".join(wx["flags"]))}</b> · ' if wx.get("flags") else ""
        roof = " Retractable roof: may close." if wx.get("roof") == "retractable" else ""
        vegas += f'<div class="body"><b>Weather:</b> {flags}{escape(wx.get("detail") or "")} at {escape(wx.get("stadium") or "")}.{roof}</div>'
    body = (f'<div class="stack"><div class="sub">{meta}</div>{tiles}{body_usage}{vegas}{advanced_card(pos, card, adv)}'
            + ui.footer("Usage = expected fantasy points from his targets, carries and throws (ffopportunity), scored your "
                        "league's way; it ignores touchdown luck. Stats = usage over his last 4 games, newest weighted most, "
                        "times Match (his team's Vegas total vs this week's average, half weight). Score = Sleeper + experts. "
                        "A dash means he didn't play that week. Snap = share of his team's offensive plays. Opp % = his carries plus targets as a share of his team's. Detail: Next Gen Stats, "
                        "Pro Football Reference and play-by-play via nflverse, season to date; NFL averages are for "
                        "qualifying players at his position. Practice: the NFL injury report via nflverse.")
            + '<p><a href="lineup.html">&larr; Lineup</a> &middot; <a href="trends.html">Roster trends</a></p></div>')
    return ui.page(f"{escape(card['name'])} &middot; usage", "lineup", f'<a href="lineup.html">&larr; Lineup</a>',
                   f'{escape(card["name"])}{tag}', generated_at, body, extra_css=EXTRA_CSS)


def render_trends(snap: dict, profiles: dict) -> str:
    week = int(snap["week"])
    weeks = [w for w in range(max(1, week - 6), week)]
    starters = [(r["slot"], r["player"]) for r in snap["lineup"] if r["player"]]
    bench = sorted([c for c in snap["bench"] if c["player_id"] in profiles and (card_value(c) or 0) > 0],
                   key=lambda c: -(card_value(c) or 0))[:6]
    from .page import _slot
    rows, movers = [], []
    for i, (slot, c) in enumerate(starters + [("BN", b) for b in bench]):
        prof = profiles.get(c["player_id"]) or {}
        by_wk = {g["week"]: g["xfp"] for g in prof.get("games") or []}
        cells = "".join(f'<td class="c {_bin(by_wk[w])}">{by_wk[w]:.0f}</td>' if w in by_wk else '<td class="c hx">&ndash;</td>'
                        for w in weeks)
        t = c.get("usage_trend")
        if isinstance(t, (int, float)) and abs(t) >= 1:
            movers.append((t, c["name"]))
        ts = (f'<td class="r {"up" if t >= 1 else "down" if t <= -1 else "sub"}"><b>{t:+.1f}</b></td>'
              if isinstance(t, (int, float)) else '<td class="r sub">&ndash;</td>')
        sep = '<tr class="sep"><td></td></tr>' if slot == "BN" and i == len(starters) else ""
        rows.append(f'{sep}<tr><td class="small sub">{escape(_slot(slot))}</td>'
                    f'<td class="nm"><a href="{player_href(c["player_id"])}">{escape(c["name"])}</a></td>{cells}{ts}</tr>')
    rise = sorted([m for m in movers if m[0] > 0], reverse=True)[:3]
    fall = sorted([m for m in movers if m[0] < 0])[:3]
    duo = ('<div class="duo">'
           f'<div class="rise"><b class="small">RISING</b><br>{"<br>".join(f"{escape(n)} {t:+.1f}" for t, n in rise) or "Nobody"}</div>'
           f'<div class="fall"><b class="small">FALLING</b><br>{"<br>".join(f"{escape(n)} {t:+.1f}" for t, n in fall) or "Nobody"}</div></div>')
    head = '<tr class="h"><td></td><td style="text-align:left">PLAYER</td>' + "".join(f"<td>{w}</td>" for w in weeks) + '<td style="text-align:right">TREND</td></tr>'
    legend = ('<div class="legend"><span>Less</span>' + "".join(f'<i class="{b}" style="width:16px;height:12px;background:var(--{b})"></i>'
                                                             for b in ("h0", "h1", "h2", "h3", "h4")) + '<span>More</span></div>')
    body = (f'<div class="stack">{duo}<div class="card flush" style="overflow-x:auto"><table class="heat">{head}{"".join(rows)}</table></div>'
            f'{legend}' + ui.footer("Usage points per game: what each player's targets, carries and throws were worth, scored "
                                    "your league's way. Trend: his last 2 games played vs the 2 before. A dash means he didn't "
                                    "play. Tap a name for his game-by-game detail.") + '</div>')
    return ui.page(f"Roster trends &middot; Week {week}", "lineup", f'<a href="lineup.html">&larr; Lineup</a> · Usage, Weeks '
                   f'{weeks[0]}&ndash;{weeks[-1]}' if weeks else "Usage", "Roster trends", snap.get("generated_at"), body,
                   extra_css=EXTRA_CSS)
