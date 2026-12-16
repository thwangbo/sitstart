"""Waivers page (waivers.html) in the shared look from ui.py."""

from __future__ import annotations

from html import escape

from . import ui
from .trades_page import _age, _fmt
from .ui import icon, pill


def _bid_more(b: dict) -> str:
    ex = "".join(
        f'<div class="row small"><span>{escape(e["name"])}, Wk {e["week"]}</span><span class="num">${e["bid"]}'
        + (f' (beat ${e["runner_up"]})' if e["runner_up"] is not None else " (no other bids)") + '</span></div>'
        for e in b.get("examples") or [])
    capped = (f'<div class="sub small">Capped at ${b["cap"]} to keep money for the weeks left.</div>'
              if b.get("capped") else "")
    outbid = (f'{b["teams_can_outbid"]} team{"s" if b["teams_can_outbid"] != 1 else ""} can still outbid this.'
              if b.get("teams_can_outbid") is not None else "")
    return (f'<div class="body">{escape(b["reason"])} {outbid}</div>{capped}'
            + (f'<div><span class="label sub">Similar claims</span><div class="lines" style="margin-top:6px">{ex}</div></div>'
               if ex else ""))


def _items(rows: list[dict], kind: str) -> str:
    out = []
    for r in rows:
        tags = ""
        if r.get("injury_status"):
            tags += f' <span class="tag bad">{escape(r["injury_status"])}</span>'
        if r.get("hot"):
            tags += f' <span class="tag good">trending #{r["hot"]}</span>'
        if kind == "adds":
            why = []
            if r["ros_gain"] > 0:
                why.append(f'<span class="gain">+{_fmt(r["ros_gain"])}</span> rest of season')
            if (r.get("playoff_gain") or 0) >= 1:
                why.append(f'<span class="gain">+{r["playoff_gain"]:.1f} pts/week</span> in your playoff weeks')
            if r.get("handcuff_for"):
                why.append(f'backup to your RB {escape(r["handcuff_for"])}')
            if r["dynasty"] > 0:
                why.append(f'stash value {_fmt(r["dynasty"])}')
            why_s = " · ".join(why) or "depth"
        else:
            why_s = f'<span class="gain">+{r["week_gain"]:.1f} pts</span> this week'
        b = r["bid"]
        rank = f' · {escape(r["consensus_rank"])}' if r.get("consensus_rank") else ""
        safe = f'${b["aggressive"]} to be safe' if b["aggressive"] > b["bid"] else "bid"
        out.append(
            f'<details class="item"><summary><div class="pick">{pill(r["pos"] or "BN")}<span class="pm">'
            f'<span class="nm"><b>{escape(r["name"])}</b>{tags}</span><span class="sub small">{escape(r.get("nfl_team") or "FA")}'
            f' · {_age(r.get("age"))}{rank}</span></span>'
            f'<span class="ps"><b class="gain">${b["bid"]}</b><span>{safe}</span></span></div>'
            f'<div class="body small">{why_s[:1].upper() + why_s[1:]}</div></summary>'
            f'<div class="more"><div class="sub small">This week: {r["proj"]:.1f} projected, Score {r["score"]:.1f}</div>'
            f'{_bid_more(b)}</div></details>')
    return "".join(out)


def render(rep: dict) -> str:
    m = rep["market"]
    others = rep["others_left"]
    left, budget = rep["my_left"], rep["budget"] or 100
    pct = max(0, min(100, round(left / budget * 100))) if budget else 0
    stats = [(f'{m["won_at_zero"]} of {m["claims"]}', "claims won at $0")]
    if m.get("median_contested_bid") is not None:
        stats.append((f'${m["median_contested_bid"]:.0f}', "median contested bid"))
    stats.append((f'${others[0] if others else 0}', "most another team has"))
    stat_html = "".join(f'<div class="tile"><span class="v" style="font-size:18px">{v}</span><span class="s">{k}</span></div>'
                        for v, k in stats)
    richer = [o for o in others if o > left]
    outbid = (f'Only {len(richer)} team{"s" if len(richer) != 1 else ""} can outbid you '
              f'({", ".join(f"${o}" for o in richer)}).' if richer and len(richer) <= 3 else
              f'{len(richer)} teams have more than you.' if richer else "Nobody can outbid you.")
    cadence = "daily waivers" if rep.get("daily_waivers") else "weekly waivers"
    faab = (f'<div class="card"><div class="row"><span class="label">FAAB</span>'
            f'<span class="sub small">{rep["weeks_left"]} weeks left · {cadence}</span></div>'
            f'<div style="display:flex;align-items:baseline;gap:8px;margin-top:6px"><span style="font-size:34px;font-weight:800">'
            f'${left}</span><span class="sub" style="font-size:14px">of ${budget} left</span></div>'
            f'<div class="vbar blue" style="margin:8px 0 10px"><i style="width:{pct}%"></i></div>'
            f'<div class="sub" style="margin-bottom:10px">{outbid} {rep["teams_out_of_faab"]} teams have nothing left.</div>'
            f'<div class="tiles" style="grid-template-columns:repeat({len(stats)},minmax(0,1fr))">{stat_html}</div></div>')

    adds, streams, rest = rep.get("adds") or [], rep.get("streamers") or [], rep.get("rest") or []
    verdict = ""
    if not adds and not streams:
        verdict = (f'<div class="note">{icon("alert", 18, 2.2)}<span><b>No bids recommended.</b> Nobody on the wire '
                   'would start for you or is worth stashing. Save the FAAB.</span></div>')
    pw = rep.get("playoff_weeks") or []
    weeks_s = f"Weeks {pw[0]}&ndash;{pw[-1]}" if len(pw) > 1 else (f"Week {pw[0]}" if pw else "")
    adds_html = (f'<div class="card flush"><div class="lab"><span class="label good">Worth a claim</span>'
                 f'<span class="sub small">{len(adds)} player{"s" if len(adds) != 1 else ""}</span></div>{_items(adds, "adds")}</div>'
                 + (f'<p class="sub small" style="margin:0 4px">Ranked on rest-of-season value plus what each player adds '
                    f'to your best lineup in your playoff weeks ({weeks_s}), and backups to the RBs you start.</p>' if pw else "")
                 ) if adds else ""
    str_html = (f'<div class="card flush"><div class="lab"><span class="label blue">This week\'s streamers</span></div>'
                f'{_items(streams, "streamers")}</div>'
                ) if streams else ""
    rest_html = ""
    if rest:
        rows = "".join(
            f'<div class="rr">{pill(r["pos"] or "BN", small=True)}<span class="nm"><b>{escape(r["name"])}</b> '
            f'<span class="tm">{escape(r.get("nfl_team") or "FA")}</span>'
            + (f' <span class="tag {"warn" if r["injury_status"] == "Questionable" else "bad"}">{escape(r["injury_status"])}</span>'
               if r.get("injury_status") else "")
            + f'</span><span class="num sub">{r["proj"]:.1f}</span><b class="num">${r["bid"]["bid"]}</b></div>' for r in rest)
        rest_html = ('<div class="card flush"><div class="lab"><span class="label">Best of the rest</span>'
                     '<span class="sub small">depth only · proj · bid</span></div>'
                     f'{rows}</div>')
    cuffs = rep.get("handcuffs") or []
    cuff_html = ""
    if cuffs:
        def where(c):
            if not c["backup"]:
                return '<span class="oc">none listed</span>'
            if c["owner"] == "you":
                return '<span class="oc">yours</span>'
            if c["owner"]:
                return f'<span class="oc">on {escape(c["owner"])}</span>'
            return '<span class="oc free">Free agent</span>'
        lines = "".join(
            f'<div class="cf"><span class="pm"><span class="sub small">{escape(c["starter"])} ({escape(c["team"])})</span>'
            f'<b>{escape(c["backup"] or "No clear backup")}</b></span>{where(c)}</div>' for c in cuffs)
        cuff_html = (f'<details class="fold"><summary><div><h2>Your RB backups</h2><div class="sub small">Playoff insurance: '
                     f'who steps in if one of your RBs goes down</div></div><span class="twisty"><span class="o">Show</span>'
                     f'<span class="c">Hide</span></span></summary><div class="in">{lines}'
                     f'<p class="sub small">From Sleeper\'s depth charts. Free-agent backups show up in the adds above.</p>'
                     f'</div></details>')
    drop = rep.get("drop")
    drop_html = (f'<div class="body" style="padding:0 4px">Drop if needed: <b>{escape(drop["name"])}</b> '
                 f'<span class="sub">(lowest value on your roster)</span></div>') if drop else ""
    econ = (f'{m["claims"]} claims since Week 2, {m["contested"]} with competing bids'
            + (f' (median runner-up ${m["median_runner_up"]:.0f})' if m.get("median_runner_up") is not None else "")
            + f'; biggest bid ${m["max_bid"]}. {rep["teams_out_of_faab"]} teams are out of FAAB. ')
    body = f"""<div class="stack">
{faab}
{verdict}
{adds_html}
{str_html}
{rest_html}
{drop_html}
{cuff_html}
{ui.footer(econ + "Bids come from your league's own claims on players with a similar projection that week: $1 more "
           "than what beat 3 in 4 runners-up when similar claims drew competition, otherwise $1, which beats every $0 bid. "
           "Bids are capped by what the player is worth to you ($1 for depth, 10% of your budget for a stash) and by "
           "what you need for the weeks left. A player with no waiver clock is a free agent: just add him.")}
</div>"""
    return ui.page(f"Waivers &middot; Week {rep['week']}", "waivers", f"Week {rep['week']}", "Waivers",
                   rep.get("generated_at"), body, extra_css=WAIVERS_CSS)


WAIVERS_CSS = """
.lab{display:flex;justify-content:space-between;align-items:baseline;padding:12px 0 2px}
.pick{display:flex;align-items:center;gap:12px}
.pick .nm{font-size:16px;line-height:22px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.pick .nm b{font-weight:600}
.pick .pm .sub{line-height:17px}
.pick .ps b{font-size:20px;font-weight:800;line-height:22px}.pick .ps span{white-space:nowrap}
.rr{display:flex;align-items:center;gap:12px;min-height:48px;border-top:1px solid var(--line)}
.rr .nm{flex-grow:1;font-size:15px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;min-width:0}.rr .nm b{font-weight:500}
.rr .num.sub{width:36px;text-align:right;font-size:15px}.rr b.num{width:30px;text-align:right}
.cf{display:flex;align-items:center;gap:10px;min-height:52px;border-top:1px solid var(--line)}.cf:first-child{border-top:none}
.cf b{font-size:15px;font-weight:600}.oc.free{background:var(--okbg);color:var(--good)}
.vbar.blue i{background:var(--blue)}
"""
