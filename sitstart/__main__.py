"""Command line entry point.

    py -m sitstart --username YOUR_SLEEPER_NAME
    py -m sitstart --username YOUR_SLEEPER_NAME --html site/index.html --notify
"""

import argparse
import json
import os
import sys
from pathlib import Path

from .schedule import load_schedule
from .sleeper import SleeperClient, SleeperError, build_snapshot, format_summary, save_snapshot



WARNINGS: list[dict] = []


def warn(source: str, detail: str) -> None:
    """Log a data problem and keep it for the Data check card on Today."""
    print(f"Warning: {detail}", file=sys.stderr)
    if not any(w["source"] == source for w in WARNINGS):
        WARNINGS.append({"source": source, "detail": detail})

def load_ids_text():
    from .consensus import IDS_URL, fetch
    try:
        return fetch(IDS_URL)
    except Exception as e:
        warn('Player IDs', f"player ID crosswalk unavailable ({e}). Experts and stats are off.")
        return None


def load_stats_source(season, ids_text):
    """(ffopportunity csv text, gsis->sleeper map) or None."""
    from .consensus import fetch
    from .stats import EP_URL, parse_gsis_map
    if not ids_text:
        return None
    try:
        return fetch(EP_URL.format(season=season), timeout=120), parse_gsis_map(ids_text)
    except Exception as e:
        warn('Usage stats', f"usage stats unavailable ({e}). Stats view is off.")
        return None


def run_advanced(snap, season, week, ids_text, gsis_map, out_dir, usage, usage_csv=None):
    """Practice status (my players + opponent's starters), snap share and position context (my players).
    Each source is optional; a missing file just leaves its rows off. Returns the context for player pages."""
    from .advstats import (URLS, build_context, fetch_bytes, parse_practice, parse_pfr_map, practice_card,
                           snap_shares, snap_summary, text, update_trail)
    if not ids_text:
        return {}
    if not gsis_map:
        from .stats import parse_gsis_map
        gsis_map = parse_gsis_map(ids_text)
    pfr_map = parse_pfr_map(ids_text)
    mine = [r["player"] for r in snap.lineup if r["player"]] + snap.bench + snap.taxi + snap.reserve
    theirs = [r["player"] for r in (snap.opponent or {}).get("lineup", []) if r.get("player")]
    wanted = {str(c["player_id"]) for c in mine}
    src, missing = {}, []
    for key, url in URLS.items():
        u = url.format(season=season)
        try:
            src[key] = text(fetch_bytes(u, timeout=180), u)
        except Exception as e:
            missing.append(key)
            warn({"injuries": "Practice reports", "snaps": "Snap counts"}.get(key, "Player detail stats"), f"{key} unavailable ({e})")
    status = {"advanced_missing": missing}
    if src.get("injuries"):
        try:
            current = parse_practice(src["injuries"], int(week), gsis_map)
            trails = update_trail(Path(out_dir) / "practice_latest.json", int(season), int(week), current)
            for c in mine + theirs:
                sid = str(c["player_id"])
                c["practice"] = None if c.get("locked") else practice_card(current.get(sid), trails.get(sid),
                                                                          c.get("kickoff_utc"))
            status["practice_players"] = len(current)
        except Exception as e:
            warn('Practice reports', f"practice reports not added ({e})")
    if src.get("snaps"):
        try:
            hist = snap_shares(src["snaps"], pfr_map, wanted)
            for c in mine:
                c["snaps"] = snap_summary(hist.get(str(c["player_id"]), []), int(week))
            for sid, h in hist.items():
                if sid in usage:
                    usage[sid]["snaps"] = {str(w): p for w, p in h}
        except Exception as e:
            warn('Snap counts', f"snap share not added ({e})")
    if usage_csv:
        try:
            from .advstats import matchup_rank, points_allowed
            allowed = points_allowed(usage_csv, snap.league.get("scoring_settings") or {}, int(week))
            for c in mine + theirs:
                c["dvp"] = None if c.get("bye") else matchup_rank(c, allowed)
        except Exception as e:
            warn('Matchup ranks', f"matchup ranks not added ({e})")
    try:
        from .advstats import weekly_detail
        detail = weekly_detail(src.get("pbp"), src.get("pfr_rush"), gsis_map, pfr_map, wanted)
        for sid, weeks in detail.items():
            if sid in usage:
                usage[sid]["weekly"] = weeks
    except Exception as e:
        warn("Player detail stats", f"weekly player detail not added ({e})")
    ctx = {}
    try:
        ctx = build_context(src, int(season), gsis_map, pfr_map, wanted)
        (Path(out_dir) / "advanced_latest.json").write_text(json.dumps(ctx), encoding="utf-8")
    except Exception as e:
        warn('Player detail stats', f"player context not built ({e})")
    snap.data_status.update(status)
    return ctx


def load_consensus(client, schedule, ids_text, quiet=False):
    """This week's expert consensus mapped to Sleeper ids, or None (with a warning) if unavailable or stale."""
    from .consensus import WEEKLY_URL, fetch, map_to_sleeper, matches_week, parse_ecr, parse_id_map
    if not ids_text:
        return None
    try:
        ecr = parse_ecr(fetch(WEEKLY_URL))
        ids = parse_id_map(ids_text)
    except Exception as e:
        warn('Expert rankings', f"expert consensus unavailable ({e}). Using Sleeper projections only.")
        return None
    if schedule is not None and not matches_week(ecr, schedule.games):
        if quiet:
            return None
        warn('Expert rankings', "expert consensus file is for a different week (not updated yet). "
              "Using Sleeper projections only.")
        return None
    return map_to_sleeper(ecr, ids, client.players())


def run_waivers(client, snap, args, ctx, consensus):
    """Waiver targets and FAAB bids. Never fails the weekly run."""
    from .waivers import build_waiver_report
    from .waivers_page import render as render_waivers
    try:
        rep = build_waiver_report(client, snap.to_dict(), ctx, consensus, args.expert_weight)
    except Exception as e:
        warn('Waivers', f"waiver targets not updated ({e})")
        return None
    Path(args.out, "waivers_latest.json").write_text(json.dumps(rep, indent=1, default=str), encoding="utf-8")
    out = Path(args.waivers)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render_waivers(rep), encoding="utf-8")
    print(f"\nWaivers: ${rep['my_left']} FAAB left; {len(rep['adds'])} season adds, {len(rep['streamers'])} streamers. Wrote {out}")
    for r in (rep["adds"][:3] + rep["streamers"][:2]):
        print(f"  {r['name']} ({r['pos']}, {r['nfl_team']}): bid ${r['bid']['bid']} (up to ${r['bid']['aggressive']})")
    return rep


def run_playoffs(client, snap, args, ctx, schedule):
    """Playoff race odds. Never fails the run."""
    try:
        from .playoffs import build_playoff_report
        rep = build_playoff_report(client, snap, ctx, schedule)
    except Exception as e:
        warn('Playoff odds', f"playoff odds not updated ({e})")
        return None
    if rep:
        out = Path(args.out) / "playoffs_latest.json"
        out.write_text(json.dumps(rep, indent=2), encoding="utf-8")
        m = rep["me"]
        print(f"Playoff race: {m['wins']}-{m['losses']}, rank {m['rank']}; playoffs {m['playoff_pct']:.0%}, "
              f"bye {m['bye_pct']:.0%} ({rep['sims']} sims of weeks {rep['weeks_simulated']})")
    return rep


def run_bracket(client, snap, args):
    """Playoff mode (from the first playoff week): your round, opponent, path. Never fails the run."""
    try:
        from .bracket import build_report
        rep = build_report(client, snap)
    except Exception as e:
        warn("Playoff bracket", f"playoff bracket not updated ({e})")
        return None
    if rep:
        (Path(args.out) / "bracket_latest.json").write_text(json.dumps(rep, indent=2), encoding="utf-8")
        print(f"Playoffs: {rep.get('status')} ({rep.get('round_name', '')})")
    return rep


def add_weather(snap, schedule, saved_path):
    """Put this week's forecast on every player card, and warn if any outdoor game has none."""
    from .weather import game_flags
    wx = game_flags(schedule.games, saved_path=saved_path)
    for c in ([r["player"] for r in snap.lineup if r["player"]] + snap.bench + snap.taxi + snap.reserve
              + [r["player"] for r in (snap.opponent or {}).get("lineup", []) if r.get("player")]):
        c["weather"] = wx.get(c.get("team"))
    missing = sorted({w["stadium"] for w in wx.values() if w.get("missing")})
    snap.data_status["weather_games"] = len({w["stadium"] for w in wx.values() if w.get("detail")})
    snap.data_status["weather_flagged"] = sorted({t for t, w in wx.items() if w.get("flags")})
    snap.data_status["weather_sources"] = sorted({w["source"] for w in wx.values() if w.get("source")})
    if missing:
        warn("Weather", f"no forecast for {', '.join(missing)}")


def run_next_week(client, snap, args, bracket, ids_text, stats_source):
    """Next week's lineup once this week's matchup is decided. Returns (snapshot, plan, consensus) or
    (None, None, None). Never fails the run."""
    out = Path(args.out) / "next_latest.json"
    try:
        from .nextweek import plan
        p = plan(snap.to_dict(), bracket)
        if not p:
            out.unlink(missing_ok=True)
            return None, None, None
        sched = load_schedule(snap.season, p["week"], backup=Path(args.out) / f"schedule_{snap.season}.csv")
        cons = None if args.no_experts else load_consensus(client, sched, ids_text, quiet=True)
        nxt = build_snapshot(client, args.username, snap.season, p["week"], args.league_id, schedule=sched,
                             consensus=cons, weight=args.expert_weight, stats_source=stats_source,
                             opponent_roster_id=(p.get("opponent") or {}).get("roster_id"))
        cards = ([r["player"] for r in nxt.lineup if r["player"]] + nxt.bench + nxt.taxi + nxt.reserve
                 + [r["player"] for r in (nxt.opponent or {}).get("lineup", []) if r.get("player")])
        from .lines import track
        vegas = track(Path(args.out) / "lines_next.json", int(snap.season), p["week"], sched.games)
        for c in cards:
            c["vegas"] = None if c.get("bye") else vegas.get(c.get("team"))
        if stats_source:
            from .advstats import matchup_rank, points_allowed
            allowed = points_allowed(stats_source[0], nxt.league.get("scoring_settings") or {}, p["week"])
            for c in cards:
                c["dvp"] = None if c.get("bye") else matchup_rank(c, allowed)
        try:
            add_weather(nxt, sched, Path(args.out) / "weather_next.json")
        except Exception as e:
            warn("Weather", f"next week's weather not updated ({e})")
        nxt.data_status["plan"] = p
        out.write_text(json.dumps(nxt.to_dict(), indent=1), encoding="utf-8")
        opp = (nxt.opponent or {}).get("team_name") or "opponent not set yet"
        print(f"\nNext week: matchup {p['result']}; Week {p['week']} preview vs {opp}"
              f"{'' if cons else ' (experts not updated yet)'}")
        return nxt, p, cons
    except Exception as e:
        warn("Next week's preview", f"next week's lineup not built ({e})")
        return None, None, None


def run_close_calls(client, snap, args, usage, stats_source):
    """Bench players close to a starter, with odds, concerns and news. Never fails the run."""
    try:
        from .closecalls import build, load_news, qb_changes
        qbs = {}
        if stats_source:
            try:
                qbs = qb_changes(client.players(), stats_source[0], stats_source[1], int(snap.week))
            except Exception as e:
                warn("Close calls", f"quarterback changes not checked ({e})")
        path = Path(args.out) / "news_latest.json"
        news = load_news(path, snap.season, snap.week)
        rep = build(snap.to_dict(), usage, qbs, news)
        rep["qbs"] = qbs
        rep["news_checked"] = json.loads(path.read_text(encoding="utf-8")).get("checked") if news else None
        for g in rep["groups"]:
            for i in g["spots"]:
                snap.lineup[i]["player"]["close_call"] = True
        (Path(args.out) / "calls_latest.json").write_text(json.dumps(rep, indent=1), encoding="utf-8")
        print(f"\nClose calls: {len(rep['groups'])} decisions, {sum(len(g['ids']) for g in rep['groups'])} players; "
              f"new QBs: {', '.join(sorted(qbs)) or 'none'}")
        return rep
    except Exception as e:
        warn("Close calls", f"close calls not built ({e})")
        return None


def write_close_calls(out: Path, rep, snap_d, usage):
    from .closecalls_page import href, render_call, render_calls
    cards = {str(c["player_id"]): c for c in [r["player"] for r in snap_d["lineup"] if r["player"]] + snap_d["bench"]}
    (out / "calls.html").write_text(render_calls(rep, snap_d, rep.get("news_checked")), encoding="utf-8")
    for pid in rep["players"]:
        (out / href(pid)).write_text(render_call(pid, rep, snap_d, usage.get(pid), rep["qbs"].get(cards[pid].get("team")),
                                                 rep.get("news_checked"), player_page=bool(usage)), encoding="utf-8")


def run_trades(client, snap, args, consensus=None, schedule=None, bracket=None, waiver_week=None):
    """v2 trade finder. Never fails the weekly run. Returns (trades report, waivers report, playoffs report); any may
    be None. waiver_week: (snapshot, consensus) to judge waivers on instead, once this week is decided."""
    from .consensus import fetch
    from .market import FC_URL
    from .trades import build_report
    from .trades_page import render as render_trades
    lg = snap.league
    ktc_rows = None
    try:
        from . import ktc
        ktc_rows = ktc.fetch_rows(lg["is_superflex"])
    except Exception as e:
        warn('KeepTradeCut', f"KeepTradeCut values unavailable ({e}). Using FantasyCalc only.")
    try:
        url = FC_URL.format(qbs=2 if lg["is_superflex"] else 1, teams=lg["total_rosters"] or 12,
                            ppr=lg["scoring_summary"]["points_per_reception"])
        report, ctx = build_report(client, snap.to_dict(), json.loads(fetch(url)), ktc_rows, load_ids_text(),
                                   return_context=True)
    except Exception as e:
        warn('Trade targets', f"trade targets not updated ({e})")
        return None, None, bracket
    Path(args.out, "trades_latest.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    out = Path(args.trades)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render_trades(report), encoding="utf-8")
    me = report["me"]
    vs = report.get("value_sources") or {}
    print(f"\nTrade targets: you're a {me['label']}; {len(report['targets'])} targets with offers. Wrote {out}")
    print(f"  Values: FantasyCalc {vs.get('fantasycalc_players')} players; KTC {vs.get('ktc')}"
          + (f" ({vs.get('ktc_players_mapped')} matched, {vs.get('ktc_players_unmapped')} unmatched, {vs.get('ktc_picks')} picks)"
             if vs.get("ktc") == "blended" else ""))
    wsnap, wcons = waiver_week or (snap, consensus)
    waivers = run_waivers(client, wsnap, args, ctx, wcons) if getattr(args, "waivers", None) else None
    for t in report["targets"][:3]:
        print(f"  {t['name']} ({t['owner']}): offer " + ", ".join(a["label"] for a in t["offer"]["assets"]))
    playoffs = run_playoffs(client, snap, args, ctx, schedule) or bracket
    return report, waivers, playoffs


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Pull your Sleeper league, roster, lineup and projections.")
    ap.add_argument("--username", required=True, help="Your Sleeper username")
    ap.add_argument("--league-id", help="Only needed if you have more than one dynasty Superflex league")
    ap.add_argument("--season", help="Defaults to the current NFL season")
    ap.add_argument("--week", type=int, help="Defaults to the current NFL week")
    ap.add_argument("--out", default="data", help="Folder for the snapshot JSON (default: data)")
    ap.add_argument("--no-projections", action="store_true", help="Skip Sleeper projections")
    ap.add_argument("--no-experts", action="store_true", help="Skip expert consensus (Sleeper projections only)")
    ap.add_argument("--expert-weight", type=float, default=0.5,
                    help="Weight on expert consensus in the score, 0-1 (default 0.5, from the Weeks 1-9 backtest)")
    ap.add_argument("--no-stats", action="store_true", help="Skip the advanced-stats view")
    ap.add_argument("--html", help="Also write the results page to this path, e.g. site/index.html")
    ap.add_argument("--waivers", help="Also write the waivers page to this path (needs --trades), e.g. site/waivers.html")
    ap.add_argument("--trades", help="Also write the trade-targets page to this path, e.g. site/trades.html")
    ap.add_argument("--notify", action="store_true",
                    help="Send a phone alert via ntfy when something changes (topic from NTFY_TOPIC)")
    args = ap.parse_args(argv)
    WARNINGS.clear()

    try:
        sys.stdout.reconfigure(encoding="utf-8")  # Windows console: accented player names
    except Exception:
        pass

    last_sent = None
    sent_path = Path(args.out) / "last_alert.json"
    if sent_path.exists():
        try:
            last_sent = json.loads(sent_path.read_text(encoding="utf-8"))
        except Exception:
            last_sent = None

    client = SleeperClient()
    try:
        state = client.get("state/nfl") or {}
        season = args.season or state.get("league_season") or state.get("season")
        week = args.week or state.get("display_week") or state.get("week")

        schedule = None
        try:
            schedule = load_schedule(season, int(week), backup=Path(args.out) / f"schedule_{season}.csv")
            if schedule.source == "backup":
                warn('Schedule (saved copy used)', "NFL schedule download failed; using the copy saved by the last good run.")
        except Exception as e:  # no schedule at all: lineup changes are withheld (locks unknown)
            warn('Schedule', f"couldn't load the NFL schedule ({e}). Lineup changes withheld.")

        ids_text = load_ids_text()
        consensus = None
        if not args.no_experts:
            consensus = load_consensus(client, schedule, ids_text)
        stats_source = None if args.no_stats else load_stats_source(season, ids_text)

        snap = build_snapshot(client, args.username, season, week, args.league_id,
                              schedule=schedule, fetch_proj=not args.no_projections,
                              consensus=consensus, weight=args.expert_weight, stats_source=stats_source)

        from . import grades as grades_mod
        try:
            snap.grades = grades_mod.update(args.out, snap.season, snap.week, snap.league["league_id"],
                                            snap.me["roster_id"], client.get)
        except Exception as e:  # the report card is an extra; never fail the run over it
            warn('Report card', f"report card not updated ({e})")
    except SleeperError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1

    if snap.data_status.get("projections_source") == "none":
        warn('Sleeper projections', "Sleeper returned no projections from either endpoint.")

    if schedule is not None:
        snap.data_status["decision_cutoff_utc"] = schedule.main_slate_utc()
        try:
            add_weather(snap, schedule, Path(args.out) / "weather_latest.json")
        except Exception as e:
            warn('Weather', f"weather flags not updated ({e})")
    usage = {}
    if stats_source:
        try:
            from .stats import usage_profiles
            mine = [r["player"] for r in snap.lineup if r["player"]] + snap.bench + snap.taxi + snap.reserve
            usage = usage_profiles(stats_source[0], snap.league.get("scoring_settings") or {}, stats_source[1],
                                   {str(c["player_id"]) for c in mine})
            (Path(args.out) / "usage_latest.json").write_text(json.dumps(usage), encoding="utf-8")
            snap.data_status["usage_pages"] = bool(usage) and bool(args.html)
        except Exception as e:
            warn('Player pages', f"usage pages not built ({e})")
    if schedule is not None:
        try:
            from .lines import track
            vegas = track(Path(args.out) / "lines_latest.json", int(season), int(week), schedule.games)
            for c in ([r["player"] for r in snap.lineup if r["player"]] + snap.bench + snap.taxi + snap.reserve
                      + [r["player"] for r in (snap.opponent or {}).get("lineup", []) if r.get("player")]):
                c["vegas"] = None if c.get("bye") else vegas.get(c.get("team"))
            snap.data_status["lines_flagged"] = sorted({t for t, v in vegas.items() if v.get("flag")})
        except Exception as e:
            warn('Vegas lines', f"Vegas lines not tracked ({e})")
    adv_ctx = {}
    if not args.no_stats:
        adv_ctx = run_advanced(snap, season, week, ids_text, stats_source[1] if stats_source else None, args.out, usage,
                               stats_source[0] if stats_source else None)
        if usage:
            (Path(args.out) / "usage_latest.json").write_text(json.dumps(usage), encoding="utf-8")
        if stats_source:
            try:
                from .stats import position_averages
                adv_ctx = {**(adv_ctx or {}), "pos_avg": position_averages(stats_source[0])}
            except Exception as e:
                warn("Player detail stats", f"position averages not computed ({e})")
    if args.trades:
        snap.data_status["trades_page"] = True
        if args.waivers:
            snap.data_status["waivers_page"] = True
    snap.data_status["warnings"] = WARNINGS   # same list: later warnings (trades, playoffs) still reach the pages
    path = save_snapshot(snap, args.out)
    print(format_summary(snap))
    print(f"\nSaved {path}")
    try:
        from .advice import track as track_advice
        track_advice(args.out, snap.to_dict())
    except Exception as e:
        warn('Report card', f"this week's advice not recorded ({e})")

    bracket = run_bracket(client, snap, args)
    nxt, nxt_plan, nxt_cons = run_next_week(client, snap, args, bracket, ids_text, stats_source)
    trades_rep, waivers_rep, playoffs_rep = None, None, bracket
    if args.trades:
        trades_rep, waivers_rep, playoffs_rep = run_trades(client, snap, args, consensus, schedule, bracket,
                                                           (nxt, nxt_cons) if nxt else None)

    if args.html:
        # index.html is the Today page; the full lineup sits beside it as lineup.html
        from .page import render, render_today
        from .pwa import write_static
        html_path = Path(args.html)
        html_path.parent.mkdir(parents=True, exist_ok=True)
        lineup_path = html_path.parent / "lineup.html"
        nxt_d = nxt.to_dict() if nxt else None
        calls = run_close_calls(client, snap, args, usage, stats_source)
        if calls:
            write_close_calls(html_path.parent, calls, snap.to_dict(), usage)
        lineup_path.write_text(render(snap.to_dict(), playoffs_rep, other_week=nxt_plan, calls=calls), encoding="utf-8")
        if nxt_d:
            from .page import render_next
            (html_path.parent / "next.html").write_text(render_next(nxt_d, snap.week), encoding="utf-8")
        html_path.write_text(render_today(snap.to_dict(), trades_rep, waivers_rep, playoffs_rep, nxt_d), encoding="utf-8")
        if usage:
            from .usage_page import player_href, render_player, render_trends
            d = snap.to_dict()
            sug = d.get("suggestion") or {}
            ins = {str(c["player_id"]) for c in sug.get("start") or []} if sug.get("actionable") else set()
            outs = {str(c["player_id"]) for c in sug.get("sit") or []} if sug.get("actionable") else set()
            for r in d["lineup"]:
                if r["player"]:
                    (html_path.parent / player_href(r["player"]["player_id"])).write_text(
                        render_player(r["player"], usage.get(str(r["player"]["player_id"])), d["week"],
                                      d.get("generated_at"), f"starting at {r['slot'].replace('SUPER_FLEX', 'SF')}",
                                      adv_ctx, "SIT" if str(r["player"]["player_id"]) in outs else "START"),
                        encoding="utf-8")
            for c in d["bench"] + d["taxi"] + d["reserve"]:
                (html_path.parent / player_href(c["player_id"])).write_text(
                    render_player(c, usage.get(str(c["player_id"])), d["week"], d.get("generated_at"), "on your bench",
                                  adv_ctx, "START" if str(c["player_id"]) in ins else "BENCH"),
                    encoding="utf-8")
            (html_path.parent / "trends.html").write_text(render_trends(d, usage), encoding="utf-8")
        write_static(html_path.parent)
        print(f"Wrote {html_path} and {lineup_path}")

    if args.notify:
        from .notify import alert_key, build_alert, send
        topic = os.environ.get("NTFY_TOPIC", "").strip()
        alert = build_alert(snap.to_dict(), last_sent)
        if not topic:
            print("Alerts skipped: NTFY_TOPIC is not set.")
        elif alert is None:
            print("No alert: nothing changed since the last run.")
        else:
            try:
                send(topic, alert[0], alert[1], os.environ.get("PAGE_URL") or None)
                sent_path.parent.mkdir(parents=True, exist_ok=True)
                sent_path.write_text(json.dumps(alert_key(snap.to_dict())), encoding="utf-8")
                print(f"Alert sent: {alert[0]}")
            except Exception as e:  # an alert failure shouldn't fail the run
                print(f"Warning: alert not sent ({e})", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
