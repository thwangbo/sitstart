"""Player pages (player-<id>.html) and the roster trends heatmap (trends.html).

A player page reads like a scouting report: a verdict, then five findings (workload, scoring
chances, efficiency, matchup, health), each rated and backed by a small trend line. Below,
a collapsible Weekly trends section (closed by default, remembered on the phone) holds one small
bar chart per stat, a game picker with that game's full line, and the full tables.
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


def _log(pos: str, games: list[dict], snaps: dict | None = None) -> str:
    snaps = snaps or {}
    sn = lambda g: f'{snaps[str(g["week"])]}%' if str(g["week"]) in snaps else "&ndash;"
    if pos == "QB":
        head = ["ATT", "CAR"]
        cells = lambda g: [g["att"], g["car"]]
    elif pos == "RB":
        pc = lambda v: f"{v}%" if v is not None else "&ndash;"
        head = ["SNAP", "CAR", "CAR %", "TGT %"]
        cells = lambda g: [sn(g), g["car"], pc(g["car_share"]), pc(g["tgt_share"])]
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
        + f'<td class="r"><b>{g["pts"]:.1f}</b></td></tr>' for g in reversed(games))
    return ('<table class="log"><tr class="h"><td>WK</td><td>OPP</td>' + "".join(f'<td class="r">{h}</td>' for h in head)
            + f'<td class="r">PTS</td></tr>{rows}</table>')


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


# ---------------------------------------------------------------- per-game series

def _series(pos: str, games: list[dict], weekly: dict, snaps: dict) -> list[dict]:
    """Charts for Weekly trends, by position: [{id, title, vals: {week: value}, avg, fmt, short}].
    avg is the season figure (ratios are season totals divided, not averages of games)."""
    wk = lambda g: str(g["week"])
    d = lambda g: weekly.get(wk(g)) or {}
    tot = lambda k: sum(g.get(k, 0) or 0 for g in games)
    dt = lambda k: sum(d(g).get(k, 0) or 0 for g in games)
    f1, f0, pc = (lambda v: f"{v:.1f}"), (lambda v: f"{v:.0f}"), (lambda v: f"{v:.0f}%")
    n = len(games) or 1

    def mk(id_, title, fn, avg, fmt=f0):
        vals = {}
        for g in games:
            try:
                v = fn(g)
            except (TypeError, ZeroDivisionError, KeyError):
                v = None
            if v is not None:
                vals[g["week"]] = v
        return {"id": id_, "title": title, "vals": vals, "avg": avg, "fmt": fmt}

    out = [mk("pts", "Points", lambda g: g["pts"], tot("pts") / n, f1)]
    if pos == "QB":
        att = tot("att") or 1
        out += [mk("att", "Pass attempts", lambda g: g["att"], tot("att") / n),
                mk("cmp", "Completion %", lambda g: 100 * g["cmp"] / g["att"] if g["att"] else None, 100 * tot("cmp") / att, pc),
                mk("ypa", "Yards per attempt", lambda g: g["pass_yd"] / g["att"] if g["att"] else None, tot("pass_yd") / att, f1),
                mk("pyd", "Passing yards", lambda g: g["pass_yd"], tot("pass_yd") / n),
                mk("ptd", "TD passes", lambda g: g["pass_td"], tot("pass_td") / n, f1),
                mk("int", "Interceptions", lambda g: g["int"], tot("int") / n, f1),
                mk("ryd", "Rushing yards", lambda g: g["rush_yd"], tot("rush_yd") / n)]
    elif pos == "RB":
        car = tot("car") or 1
        snap_vals = [snaps[wk(g)] for g in games if wk(g) in snaps]
        out += [mk("car", "Carries", lambda g: g["car"], tot("car") / n),
                mk("snap", "Snap %", lambda g: snaps.get(wk(g)), _avg(snap_vals), pc),
                mk("cs", "Carry share", lambda g: g["car_share"], _avg([g["car_share"] for g in games]), pc),
                mk("ts", "Target share", lambda g: g["tgt_share"], _avg([g["tgt_share"] for g in games]), pc),
                mk("ypc", "Yards per carry", lambda g: g["rush_yd"] / g["car"] if g["car"] else None, tot("rush_yd") / car, f1),
                mk("yaco", "After contact", lambda g: d(g)["yaco"] / d(g)["yaco_car"] if d(g).get("yaco_car") else None,
                   (dt("yaco") / dt("yaco_car")) if dt("yaco_car") else None, f1),
                mk("rz", "Red-zone carries", lambda g: d(g)["rz_car"] if d(g) else None, dt("rz_car") / n, f1)]
    else:
        rec = tot("rec") or 1
        snap_vals = [snaps[wk(g)] for g in games if wk(g) in snaps]
        out += [mk("tgt", "Targets", lambda g: g["tgt"], tot("tgt") / n, f1),
                mk("snap", "Snap %", lambda g: snaps.get(wk(g)), _avg(snap_vals), pc),
                mk("ts", "Target share", lambda g: g["tgt_share"], _avg([g["tgt_share"] for g in games]), pc),
                mk("ay", "Air-yard share", lambda g: g["ay_share"], _avg([g["ay_share"] for g in games]), pc),
                mk("ypr", "Yards per catch", lambda g: g["rec_yd"] / g["rec"] if g["rec"] else None, tot("rec_yd") / rec, f1),
                mk("adot", "Depth of target", lambda g: d(g)["ay"] / d(g)["tgt_ay"] if d(g).get("tgt_ay") else None,
                   (dt("ay") / dt("tgt_ay")) if dt("tgt_ay") else None, f1),
                mk("rz", "Red-zone targets", lambda g: d(g)["rz_tgt"] if d(g) else None, dt("rz_tgt") / n, f1)]
    for c in out:
        # chart scale: a little above the biggest value or the average, never below 1
        top = max([v for v in c["vals"].values() if v is not None] + [c["avg"] or 0, 1])
        c["max"] = top * 1.1
    return out


def _spark(vals: list[float], color: str, label: str) -> str:
    vals = [v for v in vals if isinstance(v, (int, float))][-8:]
    if len(vals) < 2:
        return ""
    lo, hi = min(vals), max(vals)
    span = (hi - lo) or 1
    xs = [3 + i * 58 / (len(vals) - 1) for i in range(len(vals))]
    ys = [23 - (v - lo) / span * 20 for v in vals]
    pts_ = " ".join(f"{x:.1f},{y:.1f}" for x, y in zip(xs, ys))
    return (f'<span class="spk"><svg width="64" height="26" viewBox="0 0 64 26" role="img" aria-label="{escape(label)}, '
            f'last {len(vals)} games: {lo:g} to {hi:g}"><polyline points="{pts_}" fill="none" stroke="{color}" stroke-width="2" '
            f'stroke-linejoin="round" stroke-linecap="round"></polyline><circle cx="{xs[-1]:.1f}" cy="{ys[-1]:.1f}" r="2.5" '
            f'fill="{color}"></circle></svg><span>{escape(label)}</span></span>')


# ---------------------------------------------------------------- findings

LEVEL = {"good": ("var(--good)", "okc"), "mid": ("var(--sub)", "dash"), "watch": ("var(--warn)", "tri"),
         "bad": ("var(--bad)", "xc")}


def _ordinal(n: int) -> str:
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def _rate(v, avg, hi=1.08, lo=0.92):
    if v is None or not avg:
        return "mid", "Average"
    r = v / avg
    return ("good", "Efficient") if r >= hi else ("watch", "Below average") if r <= lo else ("mid", "Average")


def findings(pos: str, card: dict, games: list[dict], weekly: dict, snaps: dict, adv_p: dict | None,
             pos_avg: dict | None) -> list[dict]:
    """[{key, title, tag, level, text, spark}] for the scouting report."""
    out = []
    adv_p, pos_avg = adv_p or {}, (pos_avg or {}).get(pos, {})
    team = card.get("team") or "his team"
    last = games[-1] if games else None
    last2 = games[-2:]
    sn = card.get("snaps") or {}
    tot = lambda k: sum(g.get(k, 0) or 0 for g in games)
    dsum = lambda k: sum((weekly.get(str(g["week"])) or {}).get(k, 0) or 0 for g in games)
    n = len(games)
    snap_txt = ""
    if sn.get("last") is not None:
        snap_txt = f' and {sn["last"]}% of snaps'
        if isinstance(sn.get("trend"), (int, float)) and abs(sn["trend"]) >= 10:
            snap_txt += f', {"up" if sn["trend"] > 0 else "down"} {abs(sn["trend"])} points over his last 2 games'

    if games:
        # 1. Workload
        if pos == "RB":
            share = _avg([g["car_share"] for g in last2])
            level, tag = (("good", "Heavy") if share and share >= 65 else ("mid", "Shared") if share and share >= 40
                          else ("watch", "Light"))
            text = f'{last["car_share"] or 0}% of carries last game ({last["car"]}){snap_txt}.'
            spark = _spark([g["car"] for g in games], LEVEL[level][0], "carries")
        elif pos in ("WR", "TE"):
            share = _avg([g["tgt_share"] for g in last2])
            hi, lo = (24, 15) if pos == "WR" else (20, 12)
            level, tag = (("good", "Featured") if share and share >= hi else ("mid", "Steady") if share and share >= lo
                          else ("watch", "Light"))
            text = f'{last["tgt_share"] or 0}% of targets last game ({last["tgt"]}){snap_txt}.'
            spark = _spark([g["tgt"] for g in games], LEVEL[level][0], "targets")
        else:
            att = _avg([g["att"] for g in last2]) or 0
            rush = _avg([g["car"] for g in games]) or 0
            plays = att + (_avg([g["car"] for g in last2]) or 0)     # throws plus runs: a running QB's volume counts
            level, tag = ("good", "High volume") if plays >= 38 else ("mid", "Normal") if plays >= 31 else ("watch", "Low volume")
            text = (f'{last["att"]} pass attempts last game, {att:.0f} a game over his last 2.'
                    + (f' Adds {rush:.1f} carries a game.' if rush >= 3 else ""))
            spark = _spark([g["att"] for g in games], LEVEL[level][0], "attempts")
        out.append({"key": "work", "title": "Workload", "tag": tag, "level": level, "text": text, "spark": spark})

        # 2. Scoring chances
        td = tot("td")
        if pos == "RB":
            rz, gl = dsum("rz_car"), dsum("gl_car")
            per = rz / n if n else 0
            level, tag = ("good", "Strong") if per >= 3 else ("mid", "Some") if per >= 1.5 else ("watch", "Few")
            gl_share = adv_p.get("gl_share")
            text = (f'{gl} carries inside the 5' + (f', {gl_share}% of {team}\'s' if gl_share is not None else "")
                    + f'; {per:.1f} red-zone carries a game. {td} touchdown{"s" if td != 1 else ""} this season.')
            spark = _spark([(weekly.get(str(g["week"])) or {}).get("rz_car") for g in games], LEVEL[level][0], "red zone")
        elif pos in ("WR", "TE"):
            rz = dsum("rz_tgt")
            per = rz / n if n else 0
            level, tag = ("good", "Strong") if per >= 1.0 else ("mid", "Some") if per >= 0.5 else ("watch", "Few")
            share = adv_p.get("rz_tgt_share")
            text = (f'{rz} red-zone target{"" if rz == 1 else "s"}' + (f', {share}% of {team}\'s' if share is not None else "")
                    + f'. {td} touchdown{"s" if td != 1 else ""} this season.')
            spark = _spark([(weekly.get(str(g["week"])) or {}).get("rz_tgt") for g in games], LEVEL[level][0], "red zone")
        else:
            ptd, it = tot("pass_td"), tot("int")
            per = ptd / n if n else 0
            level, tag = ("good", "Strong") if per >= 1.8 else ("mid", "Some") if per >= 1.2 else ("watch", "Few")
            rtd = max(0, td - ptd)
            text = (f'{ptd} TD passes and {it} interceptions in {n} games' + (f', plus {rtd} rushing TD{"s" if rtd != 1 else ""}' if rtd else "")
                    + (f'. {adv_p["rz_att"]} red-zone throws.' if adv_p.get("rz_att") is not None else "."))
            spark = _spark([g["pass_td"] for g in games], LEVEL[level][0], "TD passes")
        out.append({"key": "score", "title": "Scoring chances", "tag": tag, "level": level, "text": text, "spark": spark})

        # 3. Efficiency
        if pos == "RB":
            car = tot("car")
            ypc = tot("rush_yd") / car if car else None
            level, tag = _rate(ypc, pos_avg.get("ypc"))
            lastypc = last["rush_yd"] / last["car"] if last["car"] else None
            yac = adv_p.get("yaco")
            text = (f'{ypc:.1f} yards a carry this season (RB avg {pos_avg.get("ypc", 0):.1f})' if ypc is not None else "No carries yet")
            text += (f', {lastypc:.1f} last game.' if lastypc is not None else ".")
            if yac is not None:
                text += f' {yac:.1f} after contact a carry.'
            spark = _spark([g["rush_yd"] / g["car"] if g["car"] else None for g in games], LEVEL[level][0], "yds/carry")
        elif pos in ("WR", "TE"):
            tg = tot("tgt")
            ypt = tot("rec_yd") / tg if tg else None
            level, tag = _rate(ypt, pos_avg.get("ypt"))
            rec = tot("rec")
            ypr = tot("rec_yd") / rec if rec else None
            ay, ta = dsum("ay"), dsum("tgt_ay")
            text = (f'{ypt:.1f} yards a target ({pos} avg {pos_avg.get("ypt", 0):.1f})' if ypt is not None else "No targets yet")
            text += (f', {ypr:.1f} a catch.' if ypr is not None else ".")
            if ta:
                text += f' Targets average {ay / ta:.1f} yards downfield.'
            spark = _spark([g["rec_yd"] / g["tgt"] if g["tgt"] else None for g in games], LEVEL[level][0], "yds/target")
        else:
            att = tot("att")
            ypa = tot("pass_yd") / att if att else None
            level, tag = _rate(ypa, pos_avg.get("ypa"))
            cmp_ = 100 * tot("cmp") / att if att else None
            text = (f'{ypa:.1f} yards an attempt (QB avg {pos_avg.get("ypa", 0):.1f})' if ypa is not None else "No attempts yet")
            text += (f', {cmp_:.0f}% completions.' if cmp_ is not None else ".")
            if adv_p.get("pressured") is not None:
                text += f' Pressured on {adv_p["pressured"]}% of dropbacks.'
            spark = _spark([g["pass_yd"] / g["att"] if g["att"] else None for g in games], LEVEL[level][0], "yds/att")
        out.append({"key": "eff", "title": "Efficiency", "tag": tag, "level": level, "text": text, "spark": spark})

    # 4. Matchup
    vg, dv = card.get("vegas") or {}, card.get("dvp") or {}
    if card.get("bye"):
        out.append({"key": "match", "title": "Matchup", "tag": "Bye", "level": "bad", "text": "No game this week.", "spark": ""})
    elif vg or dv:
        # Vegas total, defense vs position, and (RBs) a big underdog's game script each push one way
        plus = (vg.get("tier") == "good") + ((dv.get("rank") or 0) >= 25)
        script = pos == "RB" and (vg.get("margin") or 0) <= -7
        minus = (vg.get("tier") == "bad") + ((dv.get("rank") or 99) <= 8) + script
        net = plus - minus
        if net >= 1:
            level, tag = "good", "Favorable"
        elif net <= -1:
            level, tag = "watch", "Game script risk" if script and minus == 1 else "Tough"
        else:
            level, tag = "mid", "Mixed" if plus else "Neutral"
        parts = []
        if vg:
            fav = (f'favored by {vg["margin"]:g}' if vg["margin"] > 0 else f'a {abs(vg["margin"]):g}-point underdog'
                   if vg["margin"] < 0 else "a pick'em")
            parts.append(f'{team} is {fav}, expected to score {vg["implied"]:.1f} ({_ordinal(vg["rank"])} of {vg["of"]}).')
            if vg.get("flag"):
                mv = vg.get("move_implied") or 0
                parts.append(f'Down {abs(mv):g} since the line opened.' if mv < 0 else f'Up {mv:g} since the line opened.')
        if dv:
            parts.append(f'{dv["opp"]} is {_ordinal(dv["rank"])} in points allowed to {dv["pos"]}s (32nd allows the most).')
        big = (f'<span class="spk"><b class="big {level}">{_ordinal(dv["rank"])}</b><span>vs {escape(dv["pos"])}s</span></span>'
               if dv else "")
        out.append({"key": "match", "title": "Matchup", "tag": tag, "level": level, "text": " ".join(parts), "spark": big})

    # 5. Health
    inj = card.get("injury_status")
    pr = card.get("practice") or {}
    wx = card.get("weather") or {}
    from .advstats import practice_words
    bits = []
    if inj in ("Out", "IR", "PUP", "Sus", "Doubtful"):
        level, tag = "bad", inj
    elif inj == "Questionable":
        level, tag = "watch", "Questionable"
    elif pr and not pr.get("rest") and pr.get("status") in ("DNP", "Limited"):
        level, tag = "watch", "Limited" if pr["status"] == "Limited" else "Didn't practice"
    else:
        level, tag = "good", "Good to go"
    if pr:
        bits.append(practice_words(pr) + ".")
    elif not inj:
        bits.append("No injury designation.")
    if wx.get("flags"):
        bits.append(f'Weather: {", ".join(wx["flags"]).lower()} ({wx.get("detail", "")}).')
        if level == "good":
            level, tag = "watch", "Weather"
    out.append({"key": "health", "title": "Health", "tag": tag, "level": level, "text": " ".join(bits), "spark": ""})
    return out


def verdict(card: dict, call: str | None, items: list[dict]) -> tuple[str, str, str]:
    """(label, css class, one-line reason)."""
    good = [f["title"].lower() for f in items if f["level"] == "good" and f["key"] != "health"]
    watch = [f["title"].lower() for f in items if f["level"] in ("watch", "bad")]
    reason = " ".join(x for x in (
        f'Strengths: {", ".join(good)}.' if good else "",
        f'Watch: {", ".join(watch)}.' if watch else "") if x) or "Nothing stands out either way."
    if card.get("live"):
        lv = card["live"]
        return ("FINAL" if lv["final"] else "PLAYING"), "mid", f'{lv["pts"]:.1f} points so far.' if not lv["final"] else f'Scored {lv["pts"]:.1f}.'
    if card.get("bye"):
        return "BYE", "bad", "No game this week."
    if card.get("injury_status") in ("Out", "IR", "PUP", "Sus"):
        return "OUT", "bad", reason
    label = call or "BENCH"
    return label, {"START": "good", "SIT": "watch", "BENCH": "mid"}.get(label, "mid"), reason


# ---------------------------------------------------------------- weekly trends

TRENDS_JS = """<script>
(function(){
  var d=document.getElementById('trends'); if(!d) return;
  try{ if(localStorage.getItem('sitstart.trends')==='1') d.open=true; }catch(e){}
  d.addEventListener('toggle',function(){ try{ localStorage.setItem('sitstart.trends', d.open?'1':'0'); }catch(e){} });
  function pick(w){
    document.querySelectorAll('[data-w]').forEach(function(el){
      var on = el.getAttribute('data-w')===w;
      if(el.tagName==='I') el.classList.toggle('sel', on);
      if(el.tagName==='BUTTON'){ el.classList.toggle('on', on); el.setAttribute('aria-pressed', on?'true':'false'); }
      if(el.classList.contains('game')) el.hidden = !on;
    });
    document.querySelectorAll('.mc b[data-v]').forEach(function(b){
      var v = JSON.parse(b.getAttribute('data-v')); b.textContent = (w in v) ? v[w] : '\\u2013';
    });
  }
  document.querySelectorAll('.wk button').forEach(function(b){ b.addEventListener('click', function(){ pick(b.getAttribute('data-w')); }); });
})();
</script>"""


def _game_card(pos: str, g: dict, d: dict, snaps: dict, selected: bool) -> str:
    sn = snaps.get(str(g["week"]))
    if pos == "QB":
        rows = [("Completions", f'{g["cmp"]}/{g["att"]}'), ("Passing yards", f'{g["pass_yd"]} ({_div(g["pass_yd"], g["att"])}/att)'),
                ("TD-INT", f'{g["pass_td"]}-{g["int"]}'), ("Rushing", f'{g["car"]} for {g["rush_yd"]}')]
    elif pos == "RB":
        rows = [("Snaps", f"{sn}%" if sn is not None else "&ndash;"), ("Carries", f'{g["car"]} ({g["car_share"] or 0}%)'),
                ("Rush yards", f'{g["rush_yd"]} ({_div(g["rush_yd"], g["car"])})'),
                ("After contact", f'{_div(d["yaco"], d["yaco_car"])}/car' if d.get("yaco_car") else "&ndash;"),
                ("Red zone", f'{d.get("rz_car", 0)}' + (f' ({d["gl_car"]} inside 5)' if d.get("gl_car") else "") if d else "&ndash;"),
                ("Targets", f'{g["tgt"]} ({g["tgt_share"] or 0}%)'), ("Rec yards", str(g["rec_yd"])), ("Touchdowns", str(g["td"]))]
    else:
        rows = [("Snaps", f"{sn}%" if sn is not None else "&ndash;"), ("Targets", f'{g["tgt"]} ({g["tgt_share"] or 0}%)'),
                ("Catches", f'{g["rec"]}'), ("Yards", f'{g["rec_yd"]} ({_div(g["rec_yd"], g["rec"])}/rec)'),
                ("After catch", f'{_div(d["yac"], g["rec"])}/rec' if d else "&ndash;"),
                ("Depth of target", f'{_div(d["ay"], d["tgt_ay"])} yd' if d and d.get("tgt_ay") else "&ndash;"),
                ("Red zone", (f'{d.get("rz_tgt", 0)} target' + ("" if d.get("rz_tgt", 0) == 1 else "s")) if d else "&ndash;"), ("Touchdowns", str(g["td"]))]
    cells = "".join(f'<div class="gr"><span>{k}</span><b>{v}</b></div>' for k, v in rows)
    return (f'<div class="card game" data-w="{g["week"]}"{"" if selected else " hidden"}><div class="row"><h2>Week {g["week"]} vs '
            f'{escape(g["opp"])}</h2><span class="sub small"><b class="gp">{g["pts"]:.1f}</b> pts</span></div>'
            f'<div class="gg">{cells}</div></div>')


def trends_section(pos: str, games: list[dict], weekly: dict, snaps: dict, week: int, full: str) -> str:
    if not games:
        return ""
    series = _series(pos, games, weekly, snaps)
    weeks = list(range(1, max(max(g["week"] for g in games), week - 1) + 1))
    sel = games[-1]["week"]
    charts = []
    for c in series:
        bars = []
        for w in weeks:
            v = c["vals"].get(w)
            if v is None:
                bars.append('<i class="x"></i>')
                continue
            h = max(2, round(max(v, 0) / c["max"] * 56))
            hi = " hi" if c["avg"] is not None and v >= c["avg"] else ""
            s_ = " sel" if w == sel else ""
            bars.append(f'<i class="b{hi}{s_}" data-w="{w}" style="height:{h}px" title="Week {w}: {c["fmt"](v)}"></i>')
        avg_line = (f'<span class="avg" style="bottom:{round(c["avg"] / c["max"] * 56)}px"></span>' if c["avg"] is not None else "")
        vals = {str(w): c["fmt"](v) for w, v in c["vals"].items()}
        import json as _json
        cur = vals.get(str(sel), "&ndash;")
        charts.append(
            f'<div class="mc"><div class="mh"><span>{escape(c["title"])}</span>'
            f'<b data-v=\'{escape(_json.dumps(vals))}\'>{cur}</b></div>'
            f'<div class="mini" style="grid-template-columns:repeat({len(weeks)},minmax(0,1fr))">{avg_line}{"".join(bars)}</div>'
            f'<div class="mf"><span>Wk 1</span><span>avg {c["fmt"](c["avg"]) if c["avg"] is not None else "&ndash;"}</span>'
            f'<span>Wk {weeks[-1]}</span></div></div>')
    on_cls = ' class="on"'
    chips = "".join(f'<button type="button" data-w="{g["week"]}" aria-pressed="{"true" if g["week"] == sel else "false"}"'
                    f'{on_cls if g["week"] == sel else ""}>Wk {g["week"]}</button>' for g in games)
    cards = "".join(_game_card(pos, g, weekly.get(str(g["week"])) or {}, snaps, g["week"] == sel) for g in games)
    n = len(series)
    return (f'<details class="trends" id="trends"><summary><span><b>Weekly trends</b><span class="sub small">'
            f'{n} charts, a game picker and full stats</span></span>{ui.icon("chev", 20, 2)}</summary>'
            f'<div class="stack" style="margin-top:10px"><div class="legend" style="justify-content:flex-end">'
            f'<i class="avgk"></i>his season average · stronger green = at or above it</div>'
            f'<div class="mcs">{"".join(charts)}</div>'
            f'<div class="sub small" style="font-weight:600">Pick a game</div><div class="wk">{chips}</div>{cards}'
            f'<details class="fold"><summary>Full game log and season detail</summary><div class="stack" style="margin-top:8px">'
            f'{full}</div></details></div></details>')


def render_player(card: dict, profile: dict | None, week: int, generated_at: str | None, where: str,
                  adv: dict | None = None, call: str | None = None) -> str:
    """call: START / SIT / BENCH from the lineup recommendation."""
    pos = card.get("position") or ""
    profile = profile or {}
    base = {"att": 0, "cmp": 0, "pass_yd": 0, "pass_td": 0, "int": 0, "car": 0, "rush_yd": 0, "tgt": 0, "rec": 0,
            "rec_yd": 0, "td": 0, "pts": 0.0, "car_share": None, "tgt_share": None, "ay_share": None, "opp": ""}
    games = [{**base, **g} for g in profile.get("games") or []]
    weekly = profile.get("weekly") or {}
    snaps = profile.get("snaps") or {}
    adv = adv or {}
    inj = card.get("injury_status")
    tag = f' <span class="tag {"warn" if inj == "Questionable" else "bad"}">{escape(inj)}</span>' if inj else ""
    from .page import matchup_html
    when = "locked" if card.get("locked") else pt(card.get("kickoff_utc"), "%a %-I:%M %p")
    meta = " · ".join(x for x in (escape(pos), matchup_html(card), when, where) if x)
    items = findings(pos, card, games, weekly, snaps, (adv.get("players") or {}).get(str(card.get("player_id"))),
                     adv.get("pos_avg"))
    label, cls, reason = verdict(card, call, items)
    score = card_value(card)
    lv = card.get("live")
    big = f'{lv["pts"]:.1f}' if lv else pts(score)
    sub = ("live points" if lv and not lv["final"] else "final points" if lv else
           f'Sleeper {pts(card.get("proj_pts"))} · experts {pts(card.get("expert_pts"))}')
    hero = (f'<div class="verdict"><div><span class="vl {cls}">{label}</span><span class="vr">{escape(reason)}</span></div>'
            f'<div class="vs"><b>{big}</b><span>{sub}</span></div></div>')
    rows = []
    for i, f in enumerate(items):
        color, ic = LEVEL[f["level"]]
        rows.append(f'<div class="fd"><div class="ft"><span class="fh"><span style="color:{color};display:inline-flex">'
                    f'{ui.icon(ic, 16, 2.6)}</span>{escape(f["title"])} <span style="color:{color}">· {escape(f["tag"])}</span>'
                    f'</span><span class="fx">{escape(f["text"])}</span></div>{f["spark"]}</div>')
    report = f'<div class="card fds">{"".join(rows)}</div>'
    full = (f'<div class="card flush">{_log(pos, games, snaps)}</div>{_production(pos, games, weekly)}'
            f'{advanced_card(pos, card, adv)}') if games else ""
    trends = trends_section(pos, games, weekly, snaps, int(week), full) if games else \
        '<div class="card"><div class="body">No game stats for him this season yet.</div></div>'
    body = (f'<div class="stack"><div class="sub">{meta}</div>{hero}{report}{trends}'
            + ui.footer("Findings compare him with his own season and with the NFL average at his position (volume-weighted, "
                        "this season). Workload, red zone, efficiency: nflverse play-by-play and ffopportunity; yards after "
                        "contact: Pro Football Reference; snaps: nflverse. Matchup: Vegas lines and points allowed to his "
                        "position, scored your way. Practice: the NFL injury report. Points are in your league's scoring.")
            + '<p><a href="lineup.html">&larr; Lineup</a> &middot; <a href="trends.html">Roster trends</a></p></div>')
    return ui.page(f"{escape(card['name'])}", "lineup", f'<a href="lineup.html">&larr; Lineup</a>',
                   f'{escape(card["name"])}{tag}', generated_at, body, extra_css=EXTRA_CSS + PLAYER_CSS, script=TRENDS_JS)


PLAYER_CSS = """
.verdict{background:var(--ink);color:var(--bg);border-radius:16px;padding:14px 16px;display:flex;justify-content:space-between;gap:12px;align-items:center}
.verdict>div:first-child{display:flex;flex-direction:column;gap:6px}
.vl{align-self:flex-start;font-size:11px;font-weight:700;letter-spacing:.06em;border-radius:999px;padding:3px 9px}
.vl.good{background:#9FD0B1;color:#0E3B24}.vl.watch{background:#F2C98B;color:#4A2A03}.vl.mid{background:#D5D7DB;color:#1E2127}.vl.bad{background:#F0B4AE;color:#5A1510}
.vr{font-size:13px;line-height:1.35;opacity:.85}
.vs{display:flex;flex-direction:column;align-items:flex-end;flex-shrink:0}
.vs b{font-family:'Space Grotesk',Inter,sans-serif;font-size:32px;line-height:1}.vs span{font-size:11px;opacity:.75}
.fds{padding:2px 14px}
.fd{display:flex;gap:12px;align-items:flex-start;padding:12px 0;border-bottom:1px solid var(--rule)}.fd:last-child{border-bottom:none}
.ft{flex-grow:1;display:flex;flex-direction:column;gap:3px;min-width:0}
.fh{display:flex;align-items:center;gap:6px;font-size:14px;font-weight:600;flex-wrap:wrap}
.fx{font-size:13px;line-height:1.4;color:var(--body)}
.spk{display:flex;flex-direction:column;align-items:center;gap:2px;flex-shrink:0;width:64px}.spk>span{font-size:10px;color:var(--sub)}
.spk .big{font-family:'Space Grotesk',Inter,sans-serif;font-size:20px}.spk .big.watch{color:var(--warn)}.spk .big.good{color:var(--good)}
details.trends{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:0 14px}
details.trends[open]{padding-bottom:14px}
details.trends>summary{list-style:none;display:flex;justify-content:space-between;align-items:center;gap:10px;min-height:52px;cursor:pointer}
details.trends>summary::-webkit-details-marker{display:none}
details.trends>summary>span{display:flex;flex-direction:column;gap:1px}
details.trends>summary b{font-family:'Space Grotesk',Inter,sans-serif;font-size:17px}
details.trends>summary svg{transition:transform .15s;color:var(--sub)}details.trends[open]>summary svg{transform:rotate(180deg)}
.legend .avgk{display:inline-block;width:14px;border-top:2px dashed var(--warn);margin-right:2px;vertical-align:middle;height:0;background:none}
.mcs{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}
.mc{border:1px solid var(--line);border-radius:12px;padding:9px 9px 7px;display:flex;flex-direction:column;gap:6px}
.mh{display:flex;justify-content:space-between;align-items:baseline;gap:4px;font-size:12px;font-weight:600}
.mh b{font-family:'Space Grotesk',Inter,sans-serif;font-size:16px}
.mini{position:relative;display:grid;gap:2px;align-items:end;height:56px;border-bottom:1px solid var(--line)}
.mini i{display:block;border-radius:3px 3px 0 0;background:var(--xbar)}.mini i.hi{background:var(--good)}.mini i.sel{background:var(--ink)}
.mini i.x{height:0}
.mini .avg{position:absolute;left:0;right:0;border-top:2px dashed var(--warn);pointer-events:none}
.mf{display:flex;justify-content:space-between;font-size:10px;color:var(--sub)}
.wk{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));gap:6px}
.wk button{min-height:44px;border-radius:10px;border:1px solid var(--line);background:var(--card);color:var(--ink);font:500 13px Inter,system-ui,sans-serif;cursor:pointer}
.wk button.on{background:var(--ink);color:var(--bg);border-color:var(--ink);font-weight:600}
.gg{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px 14px;margin-top:8px}
.gr{display:flex;justify-content:space-between;gap:6px;border-bottom:1px solid var(--rule);padding-bottom:6px;font-size:13px}
.gr span{color:var(--sub)}.gr b{font-variant-numeric:tabular-nums;text-align:right}
.gp{font-family:'Space Grotesk',Inter,sans-serif;font-size:20px;color:var(--ink)}
"""


def points_trend(games: list[dict]) -> float | None:
    """Points a game, his last 2 games played vs the 2 before."""
    if len(games) < 4:
        return None
    last, before = [g["pts"] for g in games[-2:]], [g["pts"] for g in games[-4:-2]]
    return round(sum(last) / 2 - sum(before) / 2, 1)


def render_trends(snap: dict, profiles: dict) -> str:
    """Heatmap of each player's fantasy points by week (your scoring), with rising and falling players."""
    week = int(snap["week"])
    weeks = [w for w in range(max(1, week - 6), week)]
    starters = [(r["slot"], r["player"]) for r in snap["lineup"] if r["player"]]
    bench = sorted([c for c in snap["bench"] if c["player_id"] in profiles and (card_value(c) or 0) > 0],
                   key=lambda c: -(card_value(c) or 0))[:6]
    from .page import _slot
    rows, movers = [], []
    for i, (slot, c) in enumerate(starters + [("BN", b) for b in bench]):
        games = (profiles.get(c["player_id"]) or {}).get("games") or []
        by_wk = {g["week"]: g["pts"] for g in games}
        cells = "".join(f'<td class="c {_bin(by_wk[w])}">{by_wk[w]:.0f}</td>' if w in by_wk else '<td class="c hx">&ndash;</td>'
                        for w in weeks)
        t = points_trend(games)
        if isinstance(t, (int, float)) and abs(t) >= 3:
            movers.append((t, c["name"]))
        ts = (f'<td class="r {"up" if t >= 3 else "down" if t <= -3 else "sub"}"><b>{t:+.1f}</b></td>'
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
    legend = ('<div class="legend"><span>Fewer points</span>' + "".join(f'<i class="{b}" style="width:16px;height:12px;background:var(--{b})"></i>'
                                                             for b in ("h0", "h1", "h2", "h3", "h4")) + '<span>More</span></div>')
    body = (f'<div class="stack">{duo}<div class="card flush" style="overflow-x:auto"><table class="heat">{head}{"".join(rows)}</table></div>'
            f'{legend}' + ui.footer("Fantasy points per game in your league's scoring. Shades: under 8, 8&ndash;12, 12&ndash;16, "
                                    "16&ndash;20, 20+. Trend: points a game, his last 2 games played vs the 2 before; rising or "
                                    "falling at 3+ points. A dash means he didn't play. Tap a name for his scouting report.")
            + '</div>')
    return ui.page(f"Roster trends &middot; Week {week}", "lineup", f'<a href="lineup.html">&larr; Lineup</a> · Points, Weeks '
                   f'{weeks[0]}&ndash;{weeks[-1]}' if weeks else "Points", "Roster trends", snap.get("generated_at"), body,
                   extra_css=EXTRA_CSS)
