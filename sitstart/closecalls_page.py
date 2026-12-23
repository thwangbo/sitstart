"""Close calls pages: calls.html (ranked cards) and call-<player_id>.html (one player opened).
Design approved Dec 23 (canvas "Sit/Start UI prototypes", Close calls page)."""

from __future__ import annotations

import json
from html import escape

from . import ui
from .closecalls import BIG, DUD, last_name
from .ui import icon, pill, pt

UP = '<svg class="ar up" width="14" height="14" viewBox="0 0 24 24" aria-label="For"><path d="M12 19V6M6 11l6-6 6 6"></path></svg>'
DOWN = '<svg class="ar dn" width="14" height="14" viewBox="0 0 24 24" aria-label="Against"><path d="M12 5v13M6 13l6 6 6-6"></path></svg>'


def href(pid) -> str:
    return f"call-{escape(str(pid))}.html"


def _cards(snap: dict) -> dict[str, dict]:
    return {str(c["player_id"]): c for c in [r["player"] for r in snap["lineup"] if r["player"]] + snap["bench"]}


def _and(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + (" and " if len(names) == 2 else ", and ") + names[-1]


def _slot(snap: dict, i: int) -> str:
    from .page import _slot as short
    return short(snap["lineup"][i]["slot"])


def points(p: dict) -> list[tuple[bool, str, bool]]:
    """(for?, text, from news?) in reading order. News about something the data already caught is merged into it."""
    news = {}
    extra = []
    keys = {s["key"] for s in p["for"] + p["against"]}
    for n in p.get("news") or []:
        if n.get("key") in keys:
            news[n["key"]] = True
        elif n.get("dir") in ("up", "down") and len(extra) < 2:
            extra.append((n["dir"] == "up", n.get("short") or n["text"], True))
    ups = [(True, s["text"], bool(news.get(s["key"]))) for s in p["for"][:3]] + [e for e in extra if e[0]]
    downs = [(False, s["text"], bool(news.get(s["key"]))) for s in p["against"]] + [e for e in extra if not e[0]]
    return ups + downs


def _top(card: dict, p: dict, snap: dict, tag: bool = True) -> str:
    from .page import _meta
    at = f'<span class="tag muted">At {escape(_slot(snap, p["spot"]))}</span>' if tag and p.get("spot") is not None else ""
    return (f'<div class="cc-top">{pill(card.get("position") or "BN")}<span class="pm"><span class="l1"><span class="pn">'
            f'<b>{escape(card["name"])}</b></span><span class="tm">{escape(card.get("team") or "")}</span>{at}</span>'
            f'<span class="l2">{_meta(card)}</span></span><b class="cc-s">{p["score"]:.1f}</b></div>')


def _odds(p: dict) -> str:
    return (f'<div class="cc-o"><div class="cc-b" role="img" aria-label="{p["dud"]}% chance of a dud, {p["big"]}% chance of a big week">'
            f'<i style="width:{p["dud"]}%"></i><u></u><b style="width:{p["big"]}%"></b></div>'
            f'<div class="cc-w"><span class="d">{p["dud"]}% dud</span><span class="g">{p["big"]}% big week</span></div></div>')


def _pct(w: float | None) -> str:
    return "" if w is None else "over 99%" if w > .99 else "under 1%" if w < .01 else f"{w:.0%}"


def _card(pid: str, card: dict, p: dict, snap: dict, hidden: bool = False) -> str:
    pts = "".join(f'<div class="cc-p">{UP if up else DOWN}<span>{escape(t)}{" <em>NEWS</em>" if nw else ""}</span></div>'
                  for up, t, nw in points(p)) or '<div class="cc-p"><span class="sub">Nothing stands out either way.</span></div>'
    win = f'You win the week <b>{_pct(p["win"])}</b> with him in' if p.get("win") is not None else "More about him"
    return (f'<a class="card cc" href="{href(pid)}" data-id="{escape(pid)}" data-name="{escape(last_name(card["name"]))}" '
            f'data-big="{p["big"]}" data-dud="{p["dud"]}" data-score="{p["score"]}" data-n="{len(p["against"])}"{" hidden" if hidden else ""}>'
            f'{_top(card, p, snap)}{_odds(p)}<div class="cc-ps">{pts}</div>'
            f'<div class="cc-f"><span>{win}</span>{icon("chevr", 18, 2.2)}</div></a>')


def _concerns(n: int) -> str:
    return f'{n or "no"} concern{"s" if n != 1 else ""}'


def _advice(g: dict, rep: dict, snap: dict, cards: dict) -> str:
    """What the numbers say to do with these spots, in one or two sentences."""
    nm = lambda pid: last_name(cards[pid]["name"])
    now = {i: str(snap["lineup"][i]["player"]["player_id"]) for i in g["spots"]}
    best = {i: p for i, p in g["best"]}
    ins, outs = [p for p in best.values() if p not in now.values()], [p for p in now.values() if p not in best.values()]
    if not ins:
        rest = [p for p in g["ids"] if p not in now.values()]
        gap = min(rep["players"][p]["score"] for p in now.values()) - max(rep["players"][p]["score"] for p in rest)
        lead = f"<b>Your lineup already has the best Score{'s' if len(now) > 1 else ''}.</b>"
        return f'{lead} {escape(_and([nm(p) for p in now.values()]))} {"lead" if len(now) > 1 else "leads"} by {gap:.1f}.' if gap >= .05 else lead
    both = g["upside"] != g["calm"] and {g["upside"], g["calm"]} <= set(best.values())
    swap = f'{_and([nm(p) for p in ins])} for {_and([nm(p) for p in outs])}'
    close = ", basically a coin flip" if g["gain"] < 1 else ""
    text = f'Best by Score: {escape(swap)}, worth {g["gain"]:.1f} points{close}.'
    return f"<b>You can start both.</b> {text}" if both else text


def _group(g: dict, k: int, rep: dict, snap: dict, cards: dict) -> str:
    P = rep["players"]
    spots = _and([_slot(snap, i) for i in g["spots"]])
    n = len(g["spots"])
    tile = lambda cls, key, pid, sub: (f'<div class="tile {cls}"><span class="ck">{key}</span><b>{escape(last_name(cards[pid]["name"]))}</b>'
                                       f'<span class="cs">{sub}</span></div>')
    u, c = g["upside"], g["calm"]
    tiles = (tile("up", "Most upside", u, f'{P[u]["big"]}% big week, {_concerns(len(P[u]["against"]))}')
             + tile("calm", "Fewest concerns", c, f'{_concerns(len(P[c]["against"])).capitalize()}, {P[c]["dud"]}% dud'))
    locks = "".join(f'<div class="{"on" if i == 0 else ""}"><b>{pt(t, "%a %-I:%M %p")}</b><span>'
                    f'{escape(", ".join(last_name(cards[p]["name"]) for p in ids))}</span></div>' for i, (t, ids) in enumerate(g["locks"]))
    head = (f'<div class="card cc-g"><div class="row"><span class="label">{len(g["ids"])} players for {n} spot{"s" if n != 1 else ""}</span>'
            f'<span class="sub small">{escape(spots)}</span></div><div class="tiles two" data-tiles="{k}">{tiles}</div>'
            f'<div class="body cc-a">{_advice(g, rep, snap, cards)}</div>'
            f'<div class="cc-l"><span class="label">Decide by</span><div class="cc-t">{locks}</div></div></div>')
    return head + f'<div class="stack" data-g="{k}">' + "".join(_card(p, cards[p], P[p], snap) for p in g["ids"]) + "</div>"


def render_calls(rep: dict, snap: dict, news_checked: str | None = None) -> str:
    cards = _cards(snap)
    used = {p for g in rep["groups"] for p in g["ids"]}
    order = sorted(rep["players"], key=lambda p: -rep["players"][p]["score"])
    body = "".join(_group(g, k, rep, snap, cards) for k, g in enumerate(rep["groups"]))
    if not rep["groups"]:
        body = ('<div class="card"><div class="title">No close calls right now</div><div class="body">No bench RB, WR or TE is within '
                '3 points of a starter he could replace. Pick players below to compare them anyway.</div></div>')
    extra = "".join(_card(p, cards[p], rep["players"][p], snap, hidden=True) for p in order if p not in used)
    chips = "".join(f'<button type="button" class="chip" data-p="{escape(p)}" aria-pressed="{"true" if p in used else "false"}">'
                    f'{escape(last_name(cards[p]["name"]))} <span class="num">{rep["players"][p]["score"]:.1f}</span></button>' for p in order)
    news = f" News checked {pt(news_checked, '%a %-I:%M %p')}." if news_checked else ""
    page = (f'<div class="stack">{body}<div class="section" id="cc-h" hidden>Added by you</div><div class="stack" id="cc-x">{extra}</div>'
            f'<details class="fold" id="cc-pick"><summary><h2>Add or remove players</h2><span class="twisty"><span class="o">Show</span>'
            f'<span class="c">Hide</span></span></summary><div class="in"><div class="chips">{chips}</div>'
            f'<p class="sub small">Saved on this phone for Week {rep["week"]}. Players who have kicked off, or can\'t play, aren\'t listed.</p></div></details>'
            + ui.footer(f'Dud = under {DUD} points. Big week = {BIG} or more. Odds come from how 9,073 past games with similar projections turned '
                        'out; a player\'s own hot and cold streaks added nothing. Concerns follow the same rules for everyone: losing work, a new '
                        'quarterback, a bottom-third Vegas total, a top-8 defense, injury, weather, or experts and Sleeper 2+ points apart. '
                        f'Concerns and news don\'t change Score.{news}') + '</div>')
    return ui.page(f"Close calls &middot; Week {rep['week']}", "lineup", '<a href="lineup.html">&#8249; Lineup</a>', "Close calls",
                   snap.get("generated_at"), page, extra_css=CC_CSS, brand=False,
                   script=CC_JS.replace("__KEY__", json.dumps(f'gm.calls.{rep["season"]}.{rep["week"]}')))


# ------------------------------------------------------------------ one player
def _bars(games: list[dict]) -> str:
    gs = [g for g in games if isinstance(g.get("pts"), (int, float))][-5:]
    if len(gs) < 2:
        return ""
    top = max(20.0, max(g["pts"] for g in gs))
    bars = "".join(f'<div><b>{g["pts"]:.1f}</b><i class="{"g" if g["pts"] >= BIG else "d" if g["pts"] < DUD else ""}" '
                   f'style="height:{max(2, g["pts"] / top * 110):.0f}px"></i><span>Wk {g["week"]}</span></div>' for g in gs)
    return (f'<div class="card"><div class="row"><span class="label">Last {len(gs)} games</span><span class="sub small">avg '
            f'{sum(g["pts"] for g in gs) / len(gs):.1f}</span></div><div class="cc-g5">{bars}</div>'
            '<div class="sub small">A streaky past doesn\'t mean a streaky week: past swings didn\'t predict duds or big games once the '
            'projection is known.</div></div>')


def _facts(card: dict, p: dict, prof: dict | None, qb: dict | None) -> list[tuple[str, str, str, str]]:
    """(title, word, color class, sentence) for everything beyond the projection."""
    out = []
    has = lambda key: next((s["text"] for s in p["against"] if s["key"] == key), None)
    good = lambda key: next((s["text"] for s in p["for"] if s["key"] == key), None)
    games, snaps = (prof or {}).get("games") or [], (prof or {}).get("snaps") or {}
    if games:
        g = games[-1]
        share = (f'{g.get("car_share") or 0:.0f}% of carries' if card["position"] == "RB" else f'{g.get("tgt_share") or 0:.0f}% of targets')
        sn = snaps.get(str(g["week"]))
        last = f'Week {g["week"]}: {share}' + (f", {sn}% of snaps." if sn is not None else ".")
        bad, ok = has("role"), good("role") or good("snaps")
        out.append(("Role", "Shrinking" if bad else "Strong" if ok else "Steady", "warn" if bad else "good" if ok else "sub",
                    f"{bad or ok}. {last}" if bad or ok else last))
    if card["position"] in ("WR", "TE") and qb:
        out.append(("Quarterback", "Changed", "warn", f'{has("qb")}.'))
    pr, inj = card.get("practice") or {}, card.get("injury_status")
    if has("health"):
        out.append(("Health", "Questionable" if inj == "Questionable" else "Minor" if pr.get("status") == "Full" else "Watch", "warn", f'{has("health")}.'))
    else:
        out.append(("Health", "Good to go", "good", "No injury listed."))
    v = card.get("vegas")
    if v:
        fav = (f'{abs(v["margin"]):g}-point {"favorites" if v["margin"] > 0 else "underdogs"}' if v["margin"] else "an even game")
        out.append(("Scoring outlook", {"good": "Strong", "bad": "Poor"}.get(v["tier"], "Average"), {"good": "good", "bad": "bad"}.get(v["tier"], "sub"),
                    f'{card["team"]} is projected for {v["implied"]:.1f} points, {v["rank"]} of {v["of"]} this week. {fav[0].upper() + fav[1:]}.'))
    d = card.get("dvp")
    if d:
        word, cls = ("Good", "good") if d["rank"] >= 25 else ("Tough", "bad") if d["tier"] == "bad" else ("Average", "sub")
        out.append(("Matchup", word, cls, f'{d["opp"]} allows {d["ppg"]:.1f} points a game to {card["position"]}s (NFL average {d["avg"]:.1f}).'))
    if has("weather"):
        out.append(("Weather", "Watch", "warn", f'{has("weather")}.'))
    if has("split"):
        out.append(("Projections", "Split", "warn", f'{has("split")}.'))
    out.append(("Timing", pt(card["kickoff_utc"], "%a %-I:%M %p"), "sub", "Once this game kicks off you can't switch to him or away from him."))
    return out


def _summary(p: dict) -> str:
    n = len(p["against"])
    odds = "better odds of a big week than a dud" if p["big"] > p["dud"] else "a dud is likelier than a big week"
    return f"<b>{_concerns(n).capitalize()}.</b> By Score, {odds}: {p['big']}% against {p['dud']}%."


def render_call(pid: str, rep: dict, snap: dict, prof: dict | None, qb: dict | None = None, news_checked: str | None = None,
                player_page: bool = False) -> str:
    card, p = _cards(snap)[pid], rep["players"][pid]
    facts = "".join(f'<div class="cc-k"><div class="row"><b>{escape(t)}</b><span class="{c}">{escape(w)}</span></div>'
                    f'<div class="sub">{escape(x)}</div></div>' for t, w, c, x in _facts(card, p, prof, qb))
    items = "".join(
        f'<div class="cc-k"><div class="body">{escape(n["text"])}</div><div class="small">'
        + (f'<a href="{escape(n["url"])}" rel="noopener">{escape(n["source"])}</a>' if str(n.get("url") or "").startswith("https://")
           else f'<span class="sub">{escape(n["source"])}</span>')
        + f'<span class="sub"> · {pt(n["ts"], "%a")}</span></div></div>' for n in p.get("news") or [])
    when = f'<span class="sub small">checked {pt(news_checked, "%a %-I:%M %p")}</span>' if news_checked else ""
    news = (f'<div class="card cc-ks"><div class="row"><span class="label">News</span>{when}</div>{items}</div>' if items else "")
    more = (f'<a class="go" href="player-{escape(pid)}.html"><span><b>Full player page</b><span class="sub">Weekly trends and game log</span>'
            f'</span>{icon("chevr", 18, 2.2)}</a>') if player_page else ""
    body = (f'<div class="stack"><div class="card">{_top(card, p, snap)}<div style="margin-top:11px">{_odds(p)}</div>'
            f'<div class="body" style="margin-top:11px">{_summary(p)}</div></div>{news}'
            f'<div class="card cc-ks"><span class="label">Beyond the projection</span>{facts}</div>{_bars((prof or {}).get("games") or [])}{more}</div>')
    return ui.page(f'{escape(card["name"])} &middot; Close calls', "lineup", '<a href="calls.html">&#8249; Close calls</a>',
                   escape(card["name"]), snap.get("generated_at"), body, extra_css=CC_CSS, brand=False)


def lineup_link(rep: dict | None, snap: dict) -> str:
    """The way in from Lineup: a blue banner when there are close calls, otherwise nothing."""
    if not rep or not rep["groups"]:
        return ""
    n = sum(len(g["spots"]) for g in rep["groups"])
    ids = {p for g in rep["groups"] for p in g["ids"]}
    first = min(g["locks"][0][0] for g in rep["groups"])
    spots = _and([_slot(snap, i) for g in rep["groups"] for i in g["spots"]])
    return (f'<a class="banner cc-in" href="calls.html">{SCALE}<span><b>{n} close call{"s" if n != 1 else ""}: {escape(spots)}</b>'
            f'<span class="bs">Compare {len(ids)} players · first one locks {pt(first, "%a %-I:%M %p")}</span></span>{icon("chevr", 18, 2.2)}</a>')


SCALE = ('<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" '
         'stroke-linejoin="round" aria-hidden="true"><path d="M12 4v16M5 7h14M5 7l-3 7h6zM19 7l-3 7h6z"></path></svg>')

CC_CSS = """
a.card.cc{display:flex;flex-direction:column;gap:11px;padding:14px 16px}a.card.cc[hidden]{display:none}
.cc-top{display:flex;align-items:center;gap:12px}.cc-top .pn b{font-weight:700}.cc-s{font-size:22px;font-weight:800;flex-shrink:0;font-variant-numeric:tabular-nums}
.cc-top .l2{white-space:normal}
.cc-o{display:flex;flex-direction:column;gap:5px}.cc-b{display:flex;height:10px;border-radius:999px;overflow:hidden;gap:2px}
.cc-b i{background:var(--bad)}.cc-b u{flex-grow:1;background:var(--track)}.cc-b b{background:var(--good)}
.cc-w{display:flex;justify-content:space-between;font-size:12.5px;font-weight:600}.cc-w .d{color:var(--bad)}.cc-w .g{color:var(--good)}
.cc-ps{display:flex;flex-direction:column;gap:5px}.cc-p{display:flex;gap:8px;font-size:13.5px;line-height:1.4;color:var(--body)}
.cc-p em{font-style:normal;font-size:11px;font-weight:700;color:var(--blue)}
.ar{flex-shrink:0;margin-top:3px;fill:none;stroke-width:3;stroke-linecap:round;stroke-linejoin:round}.ar.up{stroke:var(--good)}.ar.dn{stroke:var(--warn)}
.cc-f{display:flex;justify-content:space-between;align-items:center;border-top:1px solid var(--line);padding-top:9px;font-size:13px;color:var(--sub)}.cc-f b{color:var(--ink)}
.cc-g{display:flex;flex-direction:column;gap:12px}.tiles.two{grid-template-columns:repeat(2,minmax(0,1fr))}
.cc-g .tile{gap:2px;padding:11px 12px}.cc-g .tile b{font-size:17px;font-weight:700}.ck{font-size:11px;font-weight:700;letter-spacing:.05em;text-transform:uppercase}
.tile.up .ck{color:var(--good)}.tile.calm .ck{color:var(--blue)}.cs{font-size:12px;color:var(--sub)}.cc-a b{color:var(--ink)}
.cc-l{border-top:1px solid var(--line);padding-top:12px;display:flex;flex-direction:column;gap:8px}.cc-t{display:flex;gap:8px}
.cc-t div{flex:1;min-width:0;display:flex;flex-direction:column;gap:2px;border-top:3px solid var(--track);padding-top:7px}
.cc-t b{font-size:12px;color:var(--sub)}.cc-t span{font-size:13px;line-height:1.35}.cc-t .on{border-color:var(--warn)}.cc-t .on b{color:var(--warn)}
#cc-pick .chip .num{color:var(--sub);font-weight:500}#cc-pick .chip[aria-pressed=true] .num{color:inherit}
.cc-ks{padding:14px 16px 4px}.cc-k{border-top:1px solid var(--line);padding:11px 0;margin-top:8px}.cc-k+.cc-k{margin-top:0}
.cc-k .row b{font-size:15px;font-weight:600}.cc-k .row span{font-size:13.5px;font-weight:700}
.cc-k .good{color:var(--good)}.cc-k .warn{color:var(--warn)}.cc-k .bad{color:var(--bad)}
.cc-g5{display:flex;gap:10px;align-items:flex-end;margin:12px 0 10px}.cc-g5 div{flex:1;display:flex;flex-direction:column;align-items:center;gap:4px}
.cc-g5 b{font-size:12.5px}.cc-g5 i{width:100%;max-width:38px;border-radius:5px 5px 0 0;background:#5B677D}.cc-g5 i.g{background:var(--good)}.cc-g5 i.d{background:var(--bad)}
.cc-g5 span{font-size:12px;color:var(--sub)}
"""

CC_JS = """<script>
(function () {
  var KEY = __KEY__, st = {};
  try { st = JSON.parse(localStorage.getItem(KEY)) || {}; } catch (e) {}
  var $ = function (q, r) { return [].slice.call((r || document).querySelectorAll(q)); };
  var words = function (n) { return (n || 'no') + ' concern' + (n === 1 ? '' : 's'); };
  function set(id, on) {
    $('.cc[data-id="' + id + '"]').forEach(function (c) { c.hidden = !on; });
    $('#cc-pick .chip[data-p="' + id + '"]').forEach(function (b) { b.setAttribute('aria-pressed', on ? 'true' : 'false'); });
  }
  function tiles() {
    var added = $('#cc-x .cc').filter(function (c) { return !c.hidden; });
    document.getElementById('cc-h').hidden = !added.length;
    $('[data-tiles]').forEach(function (t) {
      var k = t.getAttribute('data-tiles');
      var cs = $('[data-g="' + k + '"] .cc').filter(function (c) { return !c.hidden; });
      var a = t.parentNode.querySelector('.cc-a');
      if (a) a.hidden = $('[data-g="' + k + '"] .cc').length !== cs.length;   // written for the full group
      if (k === '0') cs = cs.concat(added);
      if (!cs.length) return;
      var v = function (c, a) { return parseFloat(c.getAttribute('data-' + a)); };
      var up = cs.slice().sort(function (a, b) { return v(b, 'big') - v(a, 'big') || v(b, 'score') - v(a, 'score'); })[0];
      var calm = cs.slice().sort(function (a, b) { return v(a, 'n') - v(b, 'n') || v(a, 'dud') - v(b, 'dud') || v(b, 'score') - v(a, 'score'); })[0];
      var put = function (cls, c, txt) { var e = t.querySelector('.' + cls); e.querySelector('b').textContent = c.getAttribute('data-name'); e.querySelector('.cs').textContent = txt; };
      put('up', up, v(up, 'big') + '% big week, ' + words(v(up, 'n')));
      var w = words(v(calm, 'n')); put('calm', calm, w.charAt(0).toUpperCase() + w.slice(1) + ', ' + v(calm, 'dud') + '% dud');
    });
  }
  Object.keys(st).forEach(function (id) { set(id, st[id]); });
  tiles();
  $('#cc-pick .chip').forEach(function (b) {
    b.addEventListener('click', function () {
      var id = b.getAttribute('data-p'), on = b.getAttribute('aria-pressed') !== 'true';
      st[id] = on; set(id, on); tiles();
      try { localStorage.setItem(KEY, JSON.stringify(st)); } catch (e) {}
    });
  });
})();
</script>"""
