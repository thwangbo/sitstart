"""Shared look for every page: theme, header, bottom tab bar.

Design: "Asst GM" in the Clubhouse style, approved Dec 16 (canvas "Sit/Start UI prototypes",
Asst GM page). Dark theme, Barlow (bundled, SIL Open Font License), colored position pills.
Phone first; on a desktop the same column is centered.
"""

from __future__ import annotations

from datetime import datetime
from html import escape

from . import pwa
from .schedule import utc_to_pacific

APP_NAME = "Asst GM"
FONT_WEIGHTS = (400, 500, 600, 700, 800)
FONTS = ('<link rel="preload" href="fonts/barlow-latin-600-normal.woff2" as="font" type="font/woff2" crossorigin>'
         '<style>' + "".join(
             f"@font-face{{font-family:Barlow;font-style:normal;font-weight:{w};font-display:swap;"
             f"src:url(fonts/barlow-latin-{w}-normal.woff2) format('woff2')}}" for w in FONT_WEIGHTS) + '</style>')

THEME = ("--bg:#141A24;--card:#1D2532;--card2:#222B3A;--nav:#0F141C;--ink:#F2F4F8;--body:#C7CEDA;--sub:#9AA4B5;"
         "--muted:#7F8A9C;--line:#263042;--line2:#2E3846;--rule:#263042;--track:#3A4458;--good:#6FD597;--warn:#F2BC6B;"
         "--bad:#F48A8A;--blue:#6DB6EE;--hero:#1B3A2C;--hero2:#3A2E1B;--okbg:#1B3A2C;--okfg:#DDF5E6;--oksub:#A9D9BC;"
         "--warnbg:#3A2E1B;--warnfg:#F6E2BF;--onpill:#10151E")
# Position pills: the slot's color (FLX and SF have their own)
POS_COLORS = {"QB": "#EC8AA8", "RB": "#5ED0B0", "WR": "#6DB6EE", "TE": "#F3AE6B", "FLX": "#A99BEA", "SF": "#EC8AA8",
              "K": "#C7CEDA", "DEF": "#C7CEDA", "BN": "#C7CEDA"}
FONT = "Barlow,system-ui,-apple-system,Segoe UI,Roboto,sans-serif"

CSS = f"""
:root{{{THEME};color-scheme:dark}}
*{{box-sizing:border-box}}
body{{margin:0;background:var(--bg);color:var(--ink);font:16px/1.4 {FONT};-webkit-text-size-adjust:100%}}
button{{font-family:inherit}}
a{{color:var(--blue)}}
.wrap{{max-width:720px;margin:0 auto;padding:14px 12px calc(96px + env(safe-area-inset-bottom))}}
.top{{display:flex;justify-content:space-between;align-items:center;gap:12px;margin:0 4px 12px}}
.eyebrow{{font-size:12px;font-weight:600;color:var(--muted);letter-spacing:.04em;text-transform:uppercase}}
.eyebrow a{{text-transform:none;letter-spacing:0;font-size:14px;color:var(--sub);text-decoration:none}}
.brand{{color:var(--ink);font-weight:800;letter-spacing:.01em;text-transform:none}}
h1{{font-size:26px;font-weight:800;margin:0;line-height:1.15}}
h2{{font-size:17px;font-weight:700;margin:0}}
.reload{{min-height:40px;padding:0 14px;border-radius:999px;border:none;background:var(--card2);color:var(--ink);
font:600 13px {FONT};display:flex;align-items:center;gap:6px;cursor:pointer;white-space:nowrap}}
.reload .stale{{color:var(--bad);font-weight:700}}
.stack{{display:flex;flex-direction:column;gap:12px}}
.card{{background:var(--card);border-radius:18px;padding:16px}}
.card.flush{{padding:4px 16px}}
a.card{{display:block;text-decoration:none;color:var(--ink)}}
.label{{font-size:12px;font-weight:700;letter-spacing:.05em;text-transform:uppercase;color:var(--muted)}}
.label.good{{color:var(--good)}}.label.warn{{color:var(--warn)}}.label.blue{{color:var(--blue)}}.label.sub{{color:var(--muted)}}
.label.bad{{color:var(--bad)}}
.section{{font-size:12px;font-weight:700;color:var(--muted);letter-spacing:.05em;text-transform:uppercase;margin:6px 4px -2px}}
.row{{display:flex;justify-content:space-between;align-items:baseline;gap:10px}}
.title{{font-size:19px;font-weight:700;margin:4px 0;line-height:1.25}}
.body{{font-size:14px;color:var(--body);line-height:1.4}}
.sub{{color:var(--sub);font-size:13px}}.small{{font-size:12.5px}}
.gain{{color:var(--good);font-weight:700;font-variant-numeric:tabular-nums}}
.num{{font-variant-numeric:tabular-nums}}
.go{{display:flex;justify-content:space-between;align-items:center;gap:10px;min-height:52px;padding:8px 16px;background:var(--card);
border-radius:14px;text-decoration:none;color:var(--ink)}}
.go>span{{display:flex;flex-direction:column;min-width:0}}.go b{{font-size:15px;font-weight:600}}
.go .sub{{font-size:12.5px}}.go svg{{color:var(--sub);flex-shrink:0}}
.banner{{display:flex;align-items:center;gap:10px;padding:12px 14px;border-radius:14px;min-height:48px;text-decoration:none;
background:var(--okbg);color:var(--okfg)}}
.banner svg{{flex-shrink:0}}.banner>span{{flex-grow:1;display:flex;flex-direction:column;gap:2px;min-width:0}}
.banner b{{font-size:15px;font-weight:600}}.banner .bs{{font-size:12.5px;color:var(--oksub)}}
.banner.ok>svg:first-child{{color:var(--good)}}
.banner.cc-in{{background:#1C3045;color:var(--ink)}}.banner.cc-in>svg:first-child{{color:var(--blue)}}.banner.cc-in .bs{{color:#A9CBE6}}
.banner.act{{background:var(--warnbg);color:var(--warnfg)}}.banner.act .bs{{color:var(--warnfg);opacity:.85}}
.banner.act>svg:first-child{{color:var(--warn)}}
.banner .moves{{font-size:14px;line-height:1.5;margin-top:2px}}
.mx{{display:flex;flex-direction:column;gap:10px}}
.mx-n{{display:flex;justify-content:space-between;gap:8px}}
.mx-n span{{max-width:calc(50% - 4px);font-size:13.5px;font-weight:600;color:var(--body);line-height:18px;white-space:nowrap;
overflow:hidden;text-overflow:ellipsis}}
.mx-n span:last-child{{text-align:right}}.mx-n i{{font-style:normal;color:var(--muted)}}
.mx-s{{display:grid;grid-template-columns:minmax(0,1fr) auto minmax(0,1fr);column-gap:10px;align-items:center;margin-top:-8px}}
.mx-s b{{font-size:32px;font-weight:800;line-height:36px;font-variant-numeric:tabular-nums}}.mx-s b:last-child{{text-align:right}}
.mx-s b.me{{color:var(--good)}}.mx-s b.lv{{color:var(--blue)}}
.vs{{font-size:12px;font-weight:700;color:var(--onpill);background:var(--ink);border-radius:999px;padding:4px 9px}}
.wbar{{display:flex;height:8px;border-radius:999px;overflow:hidden;gap:2px}}.wbar i{{background:var(--good)}}
.wbar u{{flex-grow:1;background:var(--track)}}
.mx-c{{display:flex;justify-content:space-between;gap:8px;font-size:12.5px;font-weight:600;color:var(--sub)}}
.mx-c .good{{color:var(--good)}}.mx-c .bad{{color:var(--bad)}}
.strip{{display:flex;align-items:center;gap:8px;padding:12px 14px;border-radius:14px;font-size:15px;font-weight:600}}
.strip.ok{{background:var(--okbg);color:var(--okfg)}}.strip.ok svg{{color:var(--good)}}
.strip.warn{{background:var(--warnbg);color:var(--warnfg)}}.strip.warn svg{{color:var(--warn)}}
.note{{display:flex;gap:10px;align-items:flex-start;padding:12px 14px;border-radius:14px;background:var(--warnbg);color:var(--warnfg);font-size:14px;line-height:1.4}}
.note svg{{flex-shrink:0}}.note.quiet{{background:var(--card);color:var(--sub);font-size:13px}}
.tag{{display:inline-block;font-size:11px;font-weight:700;padding:1px 7px;border-radius:999px;border:1px solid currentColor;
white-space:nowrap;vertical-align:1px;line-height:1.4}}
.mu{{font-weight:600;white-space:nowrap}}.mu.good{{color:var(--good)}}.mu.ok{{color:var(--warn)}}.mu.bad{{color:var(--bad)}}.mu.mid{{color:var(--sub);font-weight:500}}
.vg{{color:var(--sub);white-space:nowrap}}.vg b{{font-weight:700}}.vg b.good{{color:var(--good)}}.vg b.bad{{color:var(--bad)}}.vg b.mid{{color:var(--ink)}}
.tag.bad{{color:var(--bad)}}.tag.warn{{color:var(--warn)}}.tag.muted{{color:var(--sub)}}.tag.good{{color:var(--good)}}.tag.blue{{color:var(--blue)}}
.lbl-rebuilder{{color:var(--blue);font-weight:600}}.lbl-middle{{color:var(--sub);font-weight:600}}.lbl-contender{{color:var(--warn);font-weight:600}}
.pos{{width:38px;height:30px;border-radius:9px;display:inline-flex;align-items:center;justify-content:center;flex-shrink:0;
font-size:13px;font-weight:700;color:var(--onpill);background:#C7CEDA}}
.pos.sm{{width:34px;height:26px;font-size:12px;border-radius:8px}}
{"".join(f".pos.p-{k}{{background:{v}}}" for k, v in POS_COLORS.items())}
.list{{background:var(--card);border-radius:18px;overflow:hidden}}
.lh{{display:flex;justify-content:space-between;align-items:flex-end;padding:12px 14px 8px}}
.lh .sh{{display:flex;flex-direction:column;align-items:flex-end;gap:1px;font-size:10.5px;color:var(--muted)}}
.lh .sh b{{font-size:11px;font-weight:700;letter-spacing:.05em}}
.pr{{display:flex;align-items:center;gap:12px;min-height:64px;padding:10px 14px;border-top:1px solid var(--line);
text-decoration:none;color:var(--ink)}}
.pm{{flex-grow:1;display:flex;flex-direction:column;gap:2px;min-width:0}}
.l1{{display:flex;align-items:center;gap:6px;min-height:21px;white-space:nowrap;min-width:0}}
.pn{{font-size:16px;font-weight:600;line-height:21px;overflow:hidden;text-overflow:ellipsis;min-width:0}}
.tm{{font-size:12px;font-weight:500;color:var(--sub)}}
.l2{{font-size:12.5px;color:var(--sub);line-height:18px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}
.ps{{display:flex;flex-direction:column;align-items:flex-end;gap:2px;flex-shrink:0;font-variant-numeric:tabular-nums}}
.ps b{{font-size:18px;font-weight:700;line-height:21px}}.ps span{{font-size:12px;color:var(--sub);line-height:18px}}
.ps b.lv{{color:var(--blue)}}.ps span.lvs{{letter-spacing:.04em;text-transform:uppercase;font-size:11px}}
.ltot{{display:flex;justify-content:space-between;align-items:center;min-height:52px;padding:0 14px;border-top:1px solid var(--line)}}
.ltot span{{font-size:15px;font-weight:600}}.ltot b{{font-size:18px;font-weight:800;font-variant-numeric:tabular-nums}}
.meta{{font-size:12px;color:var(--sub)}}
.r{{text-align:right}}.c3{{font-size:13px;color:var(--body)}}
.thead{{padding:10px 0 6px;font-size:11px;font-weight:700;color:var(--muted);letter-spacing:.04em;border-bottom:1px solid var(--line)}}
.trow{{padding:9px 0;border-bottom:1px solid var(--line);font-variant-numeric:tabular-nums}}
.trow:last-child{{border-bottom:none}}
.chips{{display:flex;gap:6px;flex-wrap:wrap}}
.chip{{min-height:36px;padding:0 14px;border-radius:999px;border:none;background:var(--card2);color:var(--ink);
font:600 13px {FONT};cursor:pointer}}
.chip[aria-pressed=true]{{background:var(--ink);color:var(--onpill)}}
.oc{{display:inline-block;font-size:12.5px;font-weight:600;background:var(--card2);border-radius:999px;padding:6px 10px}}
details.item{{border-bottom:1px solid var(--line)}}details.item:last-of-type{{border-bottom:none}}
details.item>summary{{list-style:none;cursor:pointer;padding:12px 0;display:flex;flex-direction:column;gap:4px}}
details.item>summary::-webkit-details-marker{{display:none}}
details.item>summary .pname{{font-size:16px;font-weight:600}}
details.item[open]>summary{{padding-bottom:6px}}
.more{{padding:2px 0 14px;display:flex;flex-direction:column;gap:10px}}
.lines{{display:flex;flex-direction:column;gap:6px}}
.lines .row{{font-size:14px}}
.vbar{{height:8px;border-radius:999px;background:var(--track);overflow:hidden}}.vbar i{{display:block;height:8px;background:var(--good)}}
.twisty{{color:var(--sub);font-size:13px;font-weight:600}}
details[open] .twisty .o{{display:none}}details:not([open]) .twisty .c{{display:none}}
details.fold{{background:var(--card);border-radius:14px}}
details.fold>summary{{list-style:none;cursor:pointer;padding:14px 16px;min-height:52px;display:flex;justify-content:space-between;align-items:center;gap:8px}}
details.fold>summary::-webkit-details-marker{{display:none}}
details.fold>summary h2{{font-size:15px;font-weight:600}}
details.fold>.in{{padding:0 16px 14px}}
details.fold>.in>.list{{margin:0 -16px;border-radius:0;background:none}}
table.plain{{width:100%;border-collapse:collapse;font-size:13px;font-variant-numeric:tabular-nums}}
table.plain td{{padding:7px 4px;border-top:1px solid var(--line)}}table.plain tr:first-child td{{border-top:none}}
table.plain .h td{{color:var(--muted);font-size:11px;font-weight:700}}table.plain td.r{{text-align:right;white-space:nowrap}}
table.plain tr.bt td{{color:var(--sub)}}table.plain tr.me td{{background:var(--okbg)}}table.plain tr.tot td{{font-weight:700;border-top:2px solid var(--line2)}}
.tiles{{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px}}
.tile{{background:var(--card2);border-radius:12px;padding:10px;display:flex;flex-direction:column;min-width:0}}
.tile .k{{font-size:12px;color:var(--sub)}}.tile .v{{font-size:20px;font-weight:800;font-variant-numeric:tabular-nums}}
.tile .v.good{{color:var(--good)}}.tile .s{{font-size:11px;color:var(--sub)}}
.wx{{display:inline-flex;align-items:center;justify-content:center;width:18px;height:18px;border-radius:999px;flex-shrink:0;
border:1.5px solid var(--blue);color:var(--blue);vertical-align:-4px;box-sizing:border-box}}
.wx.strong{{background:var(--blue);color:var(--onpill)}}.wx.roof{{border-color:transparent;color:var(--sub);width:16px}}
.wx.big{{width:26px;height:26px}}
.foot{{font-size:12px;color:var(--muted);line-height:1.5;margin:4px 4px 0}}
.foot a{{color:var(--sub)}}
nav.tabs{{position:fixed;left:0;right:0;bottom:0;background:var(--nav);border-top:1px solid var(--card2);z-index:5;
padding:4px 4px calc(6px + env(safe-area-inset-bottom))}}
nav.tabs .in{{max-width:720px;margin:0 auto;display:grid;grid-template-columns:repeat(4,minmax(0,1fr))}}
nav.tabs a{{text-decoration:none;color:var(--muted);display:flex;flex-direction:column;align-items:center;justify-content:center;
gap:3px;min-height:56px;font-size:11.5px;font-weight:500}}
nav.tabs a[aria-current=page]{{color:var(--ink);font-weight:700}}
@media (min-width:760px){{.wrap{{padding-top:28px}}}}
"""

ICONS = {
    "today": '<path d="M3 11 12 4l9 7"></path><path d="M5 10v10h14V10"></path>',
    "lineup": '<rect x="4" y="3" width="16" height="18" rx="2"></rect><path d="M8 8h8M8 12h8M8 16h5"></path>',
    "trades": '<path d="M7 7h13l-4-4M17 17H4l4 4"></path>',
    "waivers": '<path d="M12 5v14M5 12h14"></path>',
    "check": '<path d="M20 6 9 17l-5-5"></path>',
    "alert": '<circle cx="12" cy="12" r="9"></circle><path d="M12 8v5M12 16.5v.01"></path>',
    "reload": '<path d="M21 12a9 9 0 1 1-2.6-6.4"></path><path d="M21 4v5h-5"></path>',
    "wind": '<path d="M3 8h11a3 3 0 1 0-3-3"></path><path d="M3 12h15a3 3 0 1 1-3 3"></path><path d="M3 16h7"></path>',
    "rain": '<path d="M17 14a4 4 0 0 0-.8-7.9A6 6 0 0 0 4.6 8.4 3.5 3.5 0 0 0 5.5 14z"></path><path d="M8 17l-1 3M12 17l-1 3M16 17l-1 3"></path>',
    "snow": '<path d="M12 3v18M4.2 7.5l15.6 9M19.8 7.5l-15.6 9"></path><path d="M9.5 4.5 12 7l2.5-2.5M9.5 19.5 12 17l2.5 2.5"></path>',
    "roof": '<path d="M3 18a9 9 0 0 1 18 0z"></path><path d="M3 18h18"></path>',
    "chev": '<path d="M6 9l6 6 6-6"></path>',
    "chevr": '<path d="M9 6l6 6-6 6"></path>',
    "clock": '<circle cx="12" cy="12" r="9"></circle><path d="M12 7v5l3 2"></path>',
    "okc": '<circle cx="12" cy="12" r="10"></circle><path d="M8 12.5l2.5 2.5L16 9.5"></path>',
    "dash": '<circle cx="12" cy="12" r="10"></circle><path d="M8 12h8"></path>',
    "tri": '<path d="M12 3l10 18H2z"></path><path d="M12 10v4"></path><path d="M12 17.5v.5"></path>',
    "xc": '<circle cx="12" cy="12" r="10"></circle><path d="M9 9l6 6M15 9l-6 6"></path>',
}
TABS = [("today", "Today", "./"), ("lineup", "Lineup", "lineup.html"),
        ("trades", "Trades", "trades.html"), ("waivers", "Waivers", "waivers.html")]


def icon(name: str, size: int = 22, width: float = 2) -> str:
    return (f'<svg width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
            f'stroke-width="{width}" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{ICONS[name]}</svg>')


def pt(iso: str | None, fmt: str = "%a %-I:%M %p") -> str:
    """UTC ISO timestamp -> Pacific time text."""
    if not iso:
        return ""
    local = utc_to_pacific(datetime.fromisoformat(iso))
    try:
        return local.strftime(fmt)
    except ValueError:  # Windows strftime lacks %-I
        return local.strftime(fmt.replace("%-I", "%I").replace("%-d", "%d"))


def fmt(v) -> str:
    return f"{v:,.0f}" if isinstance(v, (int, float)) else "&ndash;"


def pts(v) -> str:
    return f"{v:.1f}" if isinstance(v, (int, float)) else "&ndash;"


WX_ICON = {"Windy": ("wind", False), "High wind": ("wind", True), "Rain": ("rain", False),
           "Heavy rain": ("rain", True), "Snow": ("snow", False), "Heavy snow": ("snow", True)}


def weather_icons(wx: dict | None, big: bool = False) -> str:
    """Icon-only weather flags: outline = flag, filled = strong. The label and forecast are in
    the tooltip and screen-reader text; the Weather card on Lineup spells them out."""
    if not wx or not wx.get("flags"):
        return ""
    out = []
    for f in wx["flags"]:
        name, strong = WX_ICON.get(f, ("wind", False))
        label = escape(f"{f}: {wx.get('detail') or ''}".strip(": "))
        out.append(f'<span class="wx{" strong" if strong else ""}{" big" if big else ""}" role="img" aria-label="{label}" '
                   f'title="{label}">{icon(name, 16 if big else 11, 2.4)}</span>')
    if wx.get("roof") == "retractable":
        out.append(f'<span class="wx roof" role="img" aria-label="Retractable roof: may close" '
                   f'title="Retractable roof: may close">{icon("roof", 12, 2.2)}</span>')
    return " ".join(out)


SLOT_PILL = {"SUPER_FLEX": "SF", "FLEX": "FLX", "REC_FLEX": "FLX", "WRRB_FLEX": "FLX", "IDP_FLEX": "IDP"}


def pill(label: str, small: bool = False, color_key: str | None = None) -> str:
    """Colored position bubble. label = what it says (QB, FLX, BN...); color_key picks the color if different."""
    key = color_key or label
    return (f'<span class="pos{" sm" if small else ""} p-{escape(key if key in POS_COLORS else "BN")}">'
            f'{escape(label)}</span>')


def tabs(active: str) -> str:
    links = "".join(
        f'<a href="{href}"{" aria-current=page" if key == active else ""}>{icon(key)}{label}</a>'
        for key, label, href in TABS)
    return f'<nav class="tabs" aria-label="Main"><div class="in">{links}</div></nav>'


def header(eyebrow: str, title: str, generated_at: str | None, brand: bool = True) -> str:
    eb = f'<span class="brand">{APP_NAME}</span> · {eyebrow}' if brand else eyebrow
    return (f'<div class="top"><div><div class="eyebrow">{eb}</div><h1>{title}</h1></div>'
            f'<button id="reload" class="reload" type="button" aria-label="Reload data">{icon("reload", 16)}'
            f'<span id="age" data-ts="{escape(generated_at or "")}"></span></button></div>')


def footer(extra: str = "") -> str:
    run = pwa.actions_url()
    link = f' &middot; <a href="{escape(run)}" target="_blank" rel="noopener">Run a refresh</a>' if run else ""
    return f'<p class="foot">{extra}{link}</p>'


def page(title: str, active: str, eyebrow: str, heading: str, generated_at: str | None, body: str,
         extra_css: str = "", script: str = "", brand: bool = True) -> str:
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="color-scheme" content="dark"><title>{title} · {APP_NAME}</title>{pwa.HEAD}{FONTS}
<style>{CSS}{extra_css}</style></head><body>
<main class="wrap">
{header(eyebrow, heading, generated_at, brand)}
{body}
</main>
{tabs(active)}
{pwa.SCRIPT}{script}</body></html>
"""
