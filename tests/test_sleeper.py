"""Tests against Sleeper- and nflverse-shaped sample data (no network).

    py -m unittest discover -s tests
"""

import json
import tempfile
import unittest
import io
from unittest import mock
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sitstart.projections import normalize, score_stats
from sitstart.schedule import Schedule, eastern_to_utc, parse_week
from sitstart.sleeper import (
    SleeperError, build_snapshot, format_summary, pick_league, save_snapshot,
    scoring_summary, starting_slots,
)

SLOTS = ["QB", "RB", "RB", "WR", "WR", "WR", "TE", "FLEX", "SUPER_FLEX", "BN", "BN", "BN", "BN", "BN"]
SCORING = {"rec": 0.5, "pass_td": 4.0, "pass_yd": 0.04, "pass_int": -2.0, "rush_yd": 0.1,
           "rush_td": 6.0, "rec_yd": 0.1, "rec_td": 6.0, "fum_lost": -2.0, "bonus_rec_te": 0}

PLAYERS = {
    "100": {"full_name": "Qb One", "position": "QB", "fantasy_positions": ["QB"], "team": "WAS", "age": 26},
    "101": {"full_name": "Qb Two", "position": "QB", "fantasy_positions": ["QB"], "team": "LAR", "age": 24},
    "200": {"full_name": "Rb One", "position": "RB", "fantasy_positions": ["RB"], "team": "ATL", "age": 24},
    "201": {"full_name": "Rb Two", "position": "RB", "fantasy_positions": ["RB"], "team": "DET", "age": 26,
            "injury_status": "Questionable"},
    "202": {"full_name": "Rb Three", "position": "RB", "fantasy_positions": ["RB"], "team": "NYJ", "age": 22},
    "300": {"full_name": "Wr One", "position": "WR", "fantasy_positions": ["WR"], "team": "CIN", "age": 26},
    "301": {"full_name": "Wr Two", "position": "WR", "fantasy_positions": ["WR"], "team": "CHI", "age": 24},
    "302": {"full_name": "Wr Three", "position": "WR", "fantasy_positions": ["WR"], "team": "DAL", "age": 25,
            "injury_status": "Out"},
    "303": {"full_name": "Wr Four", "position": "WR", "fantasy_positions": ["WR"], "team": "JAX", "age": 25},
    "304": {"full_name": "Wr Rookie", "position": "WR", "fantasy_positions": ["WR"], "team": "TEN", "age": 21},
    "400": {"full_name": "Te One", "position": "TE", "fantasy_positions": ["TE"], "team": "NYG", "age": 23},
    "401": {"full_name": "Te Two", "position": "TE", "fantasy_positions": ["TE"], "team": "ATL", "age": 22},
    "500": {"full_name": "Opp Qb", "position": "QB", "fantasy_positions": ["QB"], "team": "KC", "age": 31},
}

# Sleeper app-endpoint shape: a list of entries with nested stats.
PROJ_APP = [
    {"player_id": "100", "stats": {"pass_yd": 250, "pass_td": 1.8, "pass_int": 0.7, "rush_yd": 30, "pts_half_ppr": 17.8}},
    {"player_id": "200", "stats": {"rush_yd": 80, "rush_td": 0.6, "rec": 3, "rec_yd": 20, "pts_half_ppr": 15.1}},
    {"player_id": "202", "stats": {"rush_yd": 50, "rec": 2, "rec_yd": 12, "pts_half_ppr": 7.2}},
    {"player_id": "400", "stats": {"rec": 5, "rec_yd": 55, "rec_td": 0.4, "pts_half_ppr": 10.4}},
    {"player_id": "301", "stats": {"rec": 6, "rec_yd": 70, "pts_half_ppr": 10.0}},
]

ROUTES = {
    "state/nfl": {"week": 10, "display_week": 10, "season": "2026", "league_season": "2026"},
    "user/tim": {"user_id": "u1", "display_name": "tim"},
    "user/u1/leagues/nfl/2026": [
        {"league_id": "L-redraft", "name": "Work League", "settings": {"type": 0},
         "roster_positions": ["QB", "RB", "RB", "WR", "WR", "TE", "FLEX", "BN"]},
        {"league_id": "L-dyn", "name": "The Dynasty", "total_rosters": 12,
         "settings": {"type": 2, "taxi_slots": 3, "reserve_slots": 2, "playoff_week_start": 15},
         "roster_positions": SLOTS, "scoring_settings": SCORING},
    ],
    "league/L-dyn/rosters": [
        {"roster_id": 1, "owner_id": "u1",
         "players": ["100", "101", "200", "201", "202", "300", "301", "302", "303", "304", "400", "401"],
         "starters": ["100", "200", "201", "300", "301", "302", "400", "303", "101"],
         "taxi": ["304"], "reserve": [], "settings": {"wins": 6, "losses": 3}},
        {"roster_id": 2, "owner_id": "u2", "players": ["500"], "starters": ["500"] + ["0"] * 8,
         "settings": {"wins": 7, "losses": 2}},
    ],
    "league/L-dyn/users": [
        {"user_id": "u1", "display_name": "tim", "metadata": {"team_name": "Tim's Team"}},
        {"user_id": "u2", "display_name": "rival", "metadata": {}},
    ],
    # This week's lineup differs from the roster default: Rb Three over Rb Two, Superflex empty.
    "league/L-dyn/matchups/10": [
        {"roster_id": 1, "matchup_id": 3,
         "starters": ["100", "200", "202", "300", "301", "302", "400", "303", "0"]},
        {"roster_id": 2, "matchup_id": 3, "starters": ["500"] + ["0"] * 8},
    ],
}

# Trimmed from the real nflverse games.csv, 2026 Week 10 (CHI, DEN, PHI, TB on bye).
GAMES_CSV = """game_id,season,game_type,week,gameday,weekday,gametime,away_team,away_score,home_team,home_score,spread_line,total_line
2026_10_WAS_NYG,2026,REG,10,2026-11-12,Thursday,20:15,WAS,,NYG,,2.5,40.5
2026_10_NE_DET,2026,REG,10,2026-11-15,Sunday,09:30,NE,,DET,,2.5,51.5
2026_10_KC_ATL,2026,REG,10,2026-11-15,Sunday,13:00,KC,,ATL,,-3.5,45.5
2026_10_NYJ_CIN,2026,REG,10,2026-11-15,Sunday,13:00,NYJ,,CIN,,6.5,44.5
2026_10_LA_DAL,2026,REG,10,2026-11-15,Sunday,16:25,LA,,DAL,,-2.5,48.5
2026_10_TEN_JAX,2026,REG,10,2026-11-16,Monday,20:15,TEN,,JAX,,3.0,41.0
2026_09_CHI_PHI,2026,REG,9,2026-11-08,Sunday,13:00,CHI,,PHI,,1.5,44.0
2026_09_DEN_TB,2026,REG,9,2026-11-08,Sunday,13:00,DEN,,TB,,1.5,44.0
"""

# Friday after the Thursday game: WAS and NYG players are locked, nobody else.
FRIDAY = datetime(2026, 11, 13, 18, 0, tzinfo=timezone.utc)


class FakeClient:
    def __init__(self, routes, proj=PROJ_APP):
        self.routes = routes
        self.proj = proj
        self.urls = []

    def get(self, path):
        return json.loads(json.dumps(self.routes.get(path)))

    def get_url(self, url):
        self.urls.append(url)
        return json.loads(json.dumps(self.proj)) if "api.sleeper.com" in url else {}

    def players(self):
        return PLAYERS


def make_schedule():
    parsed = parse_week(GAMES_CSV, 2026, 10)
    return Schedule(parsed["games"], parsed["teams"])


class LeagueTests(unittest.TestCase):
    def setUp(self):
        self.snap = build_snapshot(FakeClient(ROUTES), "tim", schedule=make_schedule(), now=FRIDAY)

    def row(self, i):
        return self.snap.lineup[i]

    def test_picks_dynasty_superflex_league(self):
        self.assertEqual(self.snap.league["league_id"], "L-dyn")
        self.assertTrue(self.snap.league["is_superflex"] and self.snap.league["is_dynasty"])

    def test_current_season_and_week(self):
        self.assertEqual((self.snap.season, self.snap.week), ("2026", 10))

    def test_scoring_summary(self):
        sc = self.snap.league["scoring_summary"]
        self.assertEqual((sc["format"], sc["pass_yd_per_point"], sc["interception"]), ("Half-PPR", 25.0, -2.0))

    def test_starting_slots_drop_bench(self):
        self.assertEqual(starting_slots(SLOTS), SLOTS[:9])

    def test_uses_this_weeks_lineup_not_roster_default(self):
        self.assertEqual(self.row(2)["player"]["name"], "Rb Three")
        self.assertIsNone(self.row(8)["player"])

    def test_bench_taxi_split(self):
        self.assertEqual({c["name"] for c in self.snap.bench}, {"Qb Two", "Rb Two", "Te Two"})
        self.assertEqual([c["name"] for c in self.snap.taxi], ["Wr Rookie"])

    def test_opponent(self):
        self.assertEqual(self.snap.opponent["display_name"], "rival")
        self.assertEqual(self.snap.opponent["lineup"][0]["player"]["name"], "Opp Qb")

    def test_league_rosters_for_v2(self):
        self.assertEqual(len(self.snap.league_rosters), 2)

    def test_ambiguous_league_lists_options(self):
        leagues = [{"league_id": "a", "name": "Dynasty A", "settings": {"type": 2}, "roster_positions": ["SUPER_FLEX"]},
                   {"league_id": "b", "name": "Dynasty B", "settings": {"type": 2}, "roster_positions": ["SUPER_FLEX"]}]
        with self.assertRaises(SleeperError) as ctx:
            pick_league(leagues)
        self.assertIn("--league-id", str(ctx.exception))
        self.assertEqual(pick_league(leagues, "b")["league_id"], "b")

    def test_unknown_user(self):
        with self.assertRaises(SleeperError):
            build_snapshot(FakeClient(ROUTES), "nobody", fetch_proj=False)

    # --- new in 0.2: byes, locks, projections -------------------------------- #

    def test_bye_flag_beats_other_flags(self):
        wr_two = self.row(4)  # CHI is on bye in Week 10
        self.assertEqual(wr_two["flag"], "STARTER_ON_BYE")
        self.assertEqual(wr_two["player"]["proj_pts"], 0.0)

    def test_out_flag_still_fires(self):
        self.assertEqual(self.row(5)["flag"], "STARTER_OUT")

    def test_empty_slot_flag(self):
        self.assertEqual(self.row(8)["flag"], "EMPTY_SLOT")

    def test_thursday_players_locked_on_friday(self):
        self.assertTrue(self.row(0)["locked"])   # Qb One, WAS
        self.assertTrue(self.row(6)["locked"])   # Te One, NYG
        self.assertFalse(self.row(1)["locked"])  # Rb One, ATL plays Sunday

    def test_nothing_locked_before_thursday(self):
        snap = build_snapshot(FakeClient(ROUTES), "tim", schedule=make_schedule(),
                              now=datetime(2026, 11, 12, 12, 0, tzinfo=timezone.utc))
        self.assertFalse(any(r["locked"] for r in snap.lineup))

    def test_opponent_and_implied_total(self):
        rb = self.row(1)["player"]  # ATL home vs KC, KC favored by 3.5, total 45.5
        self.assertEqual(rb["opponent"], "vs KC")
        self.assertEqual(rb["implied_total"], 21.0)

    def test_rams_code_mapped(self):
        self.assertEqual(make_schedule().game("LAR")["opponent"], "DAL")

    def test_league_scored_projection(self):
        qb = self.row(0)["player"]  # 250*.04 + 1.8*4 - .7*2 + 30*.1 = 18.8
        self.assertAlmostEqual(qb["proj_pts"], 18.8)
        self.assertEqual(qb["proj_pts_sleeper_half"], 17.8)

    def test_projection_status_recorded(self):
        ds = self.snap.data_status
        self.assertEqual((ds["projections_source"], ds["projections_count"]), ("app", 5))
        self.assertEqual(ds["bye_teams"], ["CHI", "DEN", "PHI", "TB"])

    def test_summary_and_save(self):
        text = format_summary(self.snap)
        self.assertIn("Half-PPR, Superflex, dynasty", text)
        self.assertIn("[locked]", text)
        self.assertIn("STARTER_ON_BYE", text)
        with tempfile.TemporaryDirectory() as d:
            path = save_snapshot(self.snap, d)
            self.assertTrue(path.name.endswith("wk10.json"))
            self.assertTrue((Path(d) / "sleeper_latest.json").exists())

    def test_runs_without_schedule_or_projections(self):
        snap = build_snapshot(FakeClient(ROUTES, proj=[]), "tim")
        self.assertEqual(snap.data_status["projections_source"], "none")
        self.assertFalse(any(r["locked"] for r in snap.lineup))
        self.assertIn("Lineup warnings", format_summary(snap))


class OptimizerTests(unittest.TestCase):
    def setUp(self):
        from sitstart.optimizer import best_lineup
        self.best_lineup = best_lineup
        self.snap = build_snapshot(FakeClient(ROUTES), "tim", schedule=make_schedule(), now=FRIDAY)

    def test_locked_starters_stay_put(self):
        best = self.best_lineup(self.snap.lineup, self.snap.bench)
        self.assertEqual(best[0]["player"]["name"], "Qb One")
        self.assertEqual(best[6]["player"]["name"], "Te One")

    def test_bye_and_out_starters_replaced(self):
        spare = [{"player_id": f"9{i}", "name": f"Spare Wr {i}", "position": "WR", "fantasy_positions": ["WR"],
                  "team": "SEA", "proj_pts": 4.0} for i in range(2)]
        names = [r["player"]["name"] for r in self.best_lineup(self.snap.lineup, self.snap.bench + spare) if r["player"]]
        self.assertNotIn("Wr Two", names)    # CHI on bye
        self.assertNotIn("Wr Three", names)  # Out

    def test_flex_player_slides_into_wr_when_wr_cant_play(self):
        best = self.best_lineup(self.snap.lineup, self.snap.bench)
        wr_names = {r["player"]["name"] for r in best if r["slot"] == "WR"}
        self.assertIn("Wr Four", wr_names)                         # moved from FLEX
        self.assertEqual(len(wr_names & {"Wr Two", "Wr Three"}), 1)  # only one dead WR slot left, no spare WR
        self.assertEqual(best[7]["player"]["name"], "Te Two")      # bench TE fills FLEX

    def test_superflex_filled_from_bench(self):
        best = self.best_lineup(self.snap.lineup, self.snap.bench)
        self.assertEqual(best[8]["player"]["name"], "Qb Two")

    def test_suggestion_recorded(self):
        sug = self.snap.suggestion
        self.assertEqual({c["name"] for c in sug["start"]}, {"Qb Two", "Te Two"})
        self.assertEqual(len(sug["sit"]), 1)
        self.assertIn(sug["sit"][0]["name"], {"Wr Two", "Wr Three"})
        self.assertTrue(sug["slot_moves"])

    def test_later_kickoff_never_costs_points(self):
        def card(pid, pos, pts, ko):
            return {"player_id": pid, "name": pid, "position": pos, "fantasy_positions": [pos],
                    "team": "X", "proj_pts": pts, "kickoff_utc": ko}
        lineup = [{"slot": "FLEX", "player": card("early", "RB", 10.0, "2026-11-15T18:00:00+00:00"), "locked": False}]
        ko = "2026-11-16T01:20:00+00:00"
        self.assertEqual(self.best_lineup(lineup, [card("late", "WR", 9.7, ko)])[0]["player"]["name"], "early")
        self.assertEqual(self.best_lineup(lineup, [card("bit", "WR", 10.04, ko)])[0]["player"]["name"], "early")  # not worth it
        self.assertEqual(self.best_lineup(lineup, [card("late", "WR", 10.2, ko)])[0]["player"]["name"], "late")

    def test_week_14_kelce_upgrade_isnt_hidden(self):
        """Dec 13: a later-kickoff preference for Jacobs cancelled out Kelce over LaPorta: 'nothing to change'."""
        from sitstart.optimizer import suggested_changes
        def card(pid, pos, pts, ko):
            return {"player_id": pid, "name": pid, "position": pos, "fantasy_positions": [pos],
                    "team": "X", "score": pts, "kickoff_utc": ko}
        early, late = "2026-12-13T18:00:00+00:00", "2026-12-14T01:20:00+00:00"
        lineup = [{"slot": "TE", "player": card("LaPorta", "TE", 10.57, early), "locked": False},
                  {"slot": "FLEX", "player": card("Monangai", "RB", 13.13, early), "locked": False}]
        bench = [card("Kelce", "TE", 10.98, early), card("Jacobs", "RB", 12.70, late)]
        sug = suggested_changes(lineup, self.best_lineup(lineup, bench))
        self.assertTrue(sug["actionable"])
        self.assertEqual(([c["name"] for c in sug["start"]], [c["name"] for c in sug["sit"]]), (["Kelce"], ["LaPorta"]))

    def test_keeps_current_slots_when_only_one_player_changes(self):
        def card(pid, pos, pts):
            return {"player_id": pid, "name": pid, "position": pos, "fantasy_positions": [pos],
                    "team": "X", "proj_pts": pts}
        lineup = [{"slot": "WR", "player": card("weak", "WR", 6.7), "locked": False},
                  {"slot": "WR", "player": card("star", "WR", 13.0), "locked": False}]
        best = self.best_lineup(lineup, [card("better", "WR", 8.6)])
        self.assertEqual([r["player"]["name"] for r in best], ["better", "star"])

    def test_questionable_counts_at_full_value(self):
        def card(pid, pts, inj=None):
            return {"player_id": pid, "name": pid, "position": "WR", "fantasy_positions": ["WR"],
                    "team": "X", "proj_pts": pts, "injury_status": inj}
        lineup = [{"slot": "WR", "player": card("healthy", 7.5), "locked": False}]
        self.assertEqual(self.best_lineup(lineup, [card("q", 8.6, "Questionable")])[0]["player"]["name"], "q")

    def test_later_kickoff_moves_into_flex_at_no_cost(self):
        def card(pid, pts, ko):
            return {"player_id": pid, "name": pid, "position": "TE", "fantasy_positions": ["TE"],
                    "team": "X", "proj_pts": pts, "kickoff_utc": ko}
        lineup = [{"slot": "TE", "player": card("late", 10.3, "2026-11-15T18:00:00+00:00"), "locked": False},
                  {"slot": "FLEX", "player": card("early", 10.5, "2026-11-15T14:30:00+00:00"), "locked": False}]
        best = self.best_lineup(lineup, [])
        self.assertEqual([r["player"]["name"] for r in best], ["early", "late"])

    def test_locked_bench_player_cannot_enter(self):
        def card(pid, pts, locked):
            return {"player_id": pid, "name": pid, "position": "RB", "fantasy_positions": ["RB"],
                    "team": "X", "proj_pts": pts, "locked": locked}
        lineup = [{"slot": "RB", "player": card("starter", 5.0, False), "locked": False}]
        self.assertEqual(self.best_lineup(lineup, [card("benched", 20.0, True)])[0]["player"]["name"], "starter")


class PageAndAlertTests(unittest.TestCase):
    def setUp(self):
        self.snap = build_snapshot(FakeClient(ROUTES), "tim", schedule=make_schedule(), now=FRIDAY).to_dict()

    def test_page_renders(self):
        from sitstart.page import render
        html = render(self.snap)
        self.assertIn("<h1>Lineup</h1>", html)
        self.assertIn("Make these changes", html)
        self.assertIn("On bye", html)
        self.assertIn("Locked · @ NYG", html)  # Thursday game, already kicked off
        self.assertIn("Asst GM", html)

    def test_page_escapes_names(self):
        from sitstart.page import render
        snap = json.loads(json.dumps(self.snap))
        snap["me"]["team_name"] = "<script>x</script>"
        self.assertNotIn("<script>x", render(snap))

    def test_first_run_alerts(self):
        from sitstart.notify import build_alert
        title, msg = build_alert(self.snap, None)
        self.assertIn("Week 10", title)
        self.assertIn("Start", msg)

    def test_no_alert_when_nothing_changed(self):
        from sitstart.notify import alert_key, build_alert
        self.assertIsNone(build_alert(self.snap, alert_key(json.loads(json.dumps(self.snap)))))

    def test_alert_when_starter_newly_out(self):
        from sitstart.notify import alert_key, build_alert
        prev = json.loads(json.dumps(self.snap))
        prev["lineup"][5]["flag"] = None  # Wr Three wasn't Out when the last alert went out
        self.assertIsNotNone(build_alert(self.snap, alert_key(prev)))

    def test_utc_to_pacific(self):
        from sitstart.schedule import utc_to_pacific
        self.assertEqual(utc_to_pacific(datetime(2026, 11, 13, 1, 15, tzinfo=timezone.utc)).hour, 17)  # PST
        self.assertEqual(utc_to_pacific(datetime(2026, 10, 4, 17, 0, tzinfo=timezone.utc)).hour, 10)   # PDT


class ProjectionTests(unittest.TestCase):
    def test_normalize_app_list_shape(self):
        self.assertEqual(set(normalize(PROJ_APP)), {"100", "200", "202", "400", "301"})
        self.assertIn("_week", normalize([{"player_id": "1", "week": 3, "stats": {"rec": 1}}])["1"])

    def test_normalize_v1_map_shape_drops_empty_entries(self):
        self.assertEqual(normalize({"6462": {}, "100": {"pass_yd": 200}}), {"100": {"pass_yd": 200}})

    def test_te_premium_applied_when_stats_lack_bonus(self):
        stats = {"rec": 5, "rec_yd": 50}
        scoring = {"rec": 0.5, "rec_yd": 0.1, "bonus_rec_te": 0.5}
        self.assertEqual(score_stats(stats, scoring, "TE"), 10.0)
        self.assertEqual(score_stats(stats, scoring, "WR"), 7.5)

    def test_falls_back_to_v1_when_app_empty(self):
        class C:
            def get_url(self, url):
                return {"100": {"pass_yd": 200}} if "api.sleeper.app" in url else []
        from sitstart.projections import fetch_projections
        data, src = fetch_projections(C().get_url, 2026, 10)
        self.assertEqual((src, list(data)), ("v1", ["100"]))


class ScheduleTests(unittest.TestCase):
    def test_eastern_to_utc_standard_time(self):
        self.assertEqual(eastern_to_utc("2026-11-15", "13:00").hour, 18)  # EST, UTC-5

    def test_eastern_to_utc_daylight_time(self):
        self.assertEqual(eastern_to_utc("2026-10-04", "13:00").hour, 17)  # EDT, UTC-4

    def test_dst_ends_first_sunday_of_november(self):
        self.assertEqual(eastern_to_utc("2026-11-01", "13:00").hour, 18)

    def test_scoring_summary_te_premium(self):
        self.assertEqual(scoring_summary({"rec": 1, "bonus_rec_te": 0.5})["te_premium"], 0.5)


if __name__ == "__main__":
    unittest.main()


class ConsensusTests(unittest.TestCase):
    ECR = ('"page","page_pos","scrape_date","fantasypros_id","player_name","pos","team","rank","ecr","sd","best","worst","player_opponent_id","pos_rank"\n'
           '"qb","QB",2026-11-12,"1","Qb One","QB","WAS",1,1.2,0.5,1,2,"NYG","QB1"\n'
           '"ppr-wr","WR",2026-11-12,"3","Wr Two","WR","CHI",2,2.4,0.9,1,4,"NA","WR2"\n'
           '"ppr-wr","WR",2026-11-12,"4","D.J. Wr-One Jr.","WR","CIN",1,1.1,0.3,1,2,"NYJ","WR1"\n'
           '"k","K",2026-11-12,"9","Kicker","K","CIN",1,1,0,1,1,"NYJ","K1"\n')

    def test_parse_skips_non_skill_positions(self):
        from sitstart.consensus import parse_ecr
        rows = parse_ecr(self.ECR)
        self.assertEqual([r["pos"] for r in rows], ["QB", "WR", "WR"])
        self.assertEqual(rows[2]["rank"], 1)

    def test_map_by_id_then_name(self):
        from sitstart.consensus import map_to_sleeper, parse_ecr
        players = {"100": {"full_name": "Qb One", "position": "QB"},
                   "300": {"full_name": "DJ Wr One", "position": "WR"}}
        m = map_to_sleeper(parse_ecr(self.ECR), {"1": "100"}, players)
        self.assertEqual(m["100"]["rank"], 1)          # by crosswalk
        self.assertEqual(m["300"]["name"], "D.J. Wr-One Jr.")  # by normalized name

    def test_expert_points_use_projection_ladder(self):
        from sitstart.consensus import expert_points
        cons = {"a": {"pos": "WR", "rank": 1}, "b": {"pos": "WR", "rank": 3}, "c": {"pos": "WR", "rank": 9}}
        P = {"a": 10.0, "b": 15.0, "x": 12.0}
        E = expert_points(cons, P, {"a": "WR", "b": "WR", "c": "WR", "x": "WR"})
        self.assertEqual(E, {"a": 15.0, "b": 10.0, "c": 0.0})

    def test_blend(self):
        from sitstart.consensus import blend
        self.assertEqual(blend(10, 14, 0.5), 12.0)
        self.assertEqual(blend(10, None, 0.5), 10.0)
        self.assertEqual(blend(None, 8, 0.0), 0.0)

    def test_stale_snapshot_detected(self):
        from sitstart.consensus import matches_week, parse_ecr
        games = make_schedule().games
        rows = parse_ecr(self.ECR) * 10
        self.assertTrue(matches_week(rows, games))
        for r in rows:
            r["opponent"] = "BUF"
        self.assertFalse(matches_week(rows, games))


class BacktestTests(unittest.TestCase):
    def test_week_scoring(self):
        from sitstart.backtest import run_week, summarize
        players = {"q1": {"full_name": "Q1", "position": "QB"}, "q2": {"full_name": "Q2", "position": "QB"},
                   "w1": {"full_name": "W1", "position": "WR"}, "w2": {"full_name": "W2", "position": "WR"}}
        slots = ["QB", "WR"]
        m = [{"roster_id": 1, "players": ["q1", "q2", "w1", "w2"], "starters": ["q1", "w1"],
              "players_points": {"q1": 10, "q2": 25, "w1": 5, "w2": 12}}]
        P = {"q1": 18, "q2": 16, "w1": 9, "w2": 10}      # Sleeper likes q1, w2
        E = {"q1": 15, "q2": 20, "w1": 8, "w2": 11}      # experts like q2, w2
        rows = run_week(1, slots, m, players, P, E, set())
        r = rows[0]
        self.assertEqual((r["actual"], r["hindsight"]), (15.0, 37.0))
        self.assertEqual(r["w0.0"], 22.0)   # q1 + w2
        self.assertEqual(r["w1.0"], 37.0)   # q2 + w2
        s = summarize(rows, 1)
        self.assertEqual(s["best_weight"], 0.5)  # 0.5..1.0 tie at 37; pick the one nearest 0.5
        self.assertEqual(s["my_team"]["totals"]["actual"], 15.0)

    def test_taxi_players_excluded(self):
        from sitstart.backtest import run_week
        players = {"q1": {"full_name": "Q1", "position": "QB"}, "q2": {"full_name": "Q2", "position": "QB"}}
        m = [{"roster_id": 1, "players": ["q1", "q2"], "starters": ["q1"], "players_points": {"q1": 5, "q2": 30}}]
        rows = run_week(1, ["QB"], m, players, {"q1": 1, "q2": 20}, {}, {"q2"})
        self.assertEqual(rows[0]["hindsight"], 5.0)


class BlendInSnapshotTests(unittest.TestCase):
    def test_score_blends_and_drives_suggestion(self):
        # Experts rank Qb Two as QB1 (expert pts = best QB projection 18.8); Sleeper gives him nothing.
        cons = {"101": {"pos": "QB", "rank": 1, "scrape_date": "2026-11-12"},
                "100": {"pos": "QB", "rank": 2, "scrape_date": "2026-11-12"}}
        proj = PROJ_APP + [{"player_id": "101", "stats": {"pass_yd": 100}}]   # 4.0 pts
        snap = build_snapshot(FakeClient(ROUTES, proj=proj), "tim", schedule=make_schedule(), now=FRIDAY,
                              consensus=cons, weight=0.5)
        qb2 = next(c for c in snap.bench if c["name"] == "Qb Two")
        self.assertEqual(qb2["consensus_rank"], "QB1")
        self.assertEqual(qb2["expert_pts"], 18.8)
        self.assertAlmostEqual(qb2["score"], 11.4)   # 4.0 + 0.5 * (18.8 - 4.0)
        self.assertEqual(snap.data_status["blend_weight"], 0.5)
        self.assertIn("50% expert consensus", format_summary(snap))

    def test_without_consensus_score_equals_projection(self):
        snap = build_snapshot(FakeClient(ROUTES), "tim", schedule=make_schedule(), now=FRIDAY)
        qb = snap.lineup[0]["player"]
        self.assertEqual(qb["score"], qb["proj_pts"])
        self.assertIn("unavailable", format_summary(snap))


class StatsTests(unittest.TestCase):
    EP = ("season,week,player_id,full_name,position,receptions_exp,rec_yards_gained_exp,rec_touchdown_exp,"
          "rush_yards_gained_exp,rush_touchdown_exp,pass_yards_gained_exp,pass_touchdown_exp,pass_interception_exp\n"
          "2026,1,G1,Wr One,WR,4,50,0.2,0,0,0,0,0\n"      # 2 + 5 + 1.2 = 8.2
          "2026,2,G1,Wr One,WR,6,80,0.5,0,0,0,0,0\n"      # 3 + 8 + 3 = 14.0
          "2026,3,G1,Wr One,WR,8,100,0.5,0,0,0,0,0\n"     # 4 + 10 + 3 = 17.0
          "2026,1,G2,Te One,TE,4,40,0,0,0,0,0,0\n"
          "2026,2,G9,Kicker Guy,K,0,0,0,0,0,0,0,0\n")

    def test_expected_points_in_league_scoring(self):
        from sitstart.stats import parse_ep
        ep = parse_ep(self.EP, SCORING)
        self.assertEqual([round(x, 1) for _, x in ep["G1"]], [8.2, 14.0, 17.0])
        self.assertNotIn("G9", ep)

    def test_te_premium_in_expected_points(self):
        from sitstart.stats import parse_ep
        ep = parse_ep(self.EP, {**SCORING, "bonus_rec_te": 0.5})
        self.assertAlmostEqual(ep["G2"][0][1], 4 * 0.5 + 40 * 0.1 + 4 * 0.5)

    def test_recency_weighting_uses_only_prior_weeks(self):
        from sitstart.stats import parse_ep, recent_xfp
        hist = parse_ep(self.EP, SCORING)["G1"]
        val, n, trend = recent_xfp(hist, before_week=3)   # weeks 1-2 only: (14*.4 + 8.2*.3) / .7
        self.assertEqual(n, 2)
        self.assertAlmostEqual(val, round((14.0 * 0.4 + 8.2 * 0.3) / 0.7, 2))
        self.assertIsNone(trend)

    def test_matchup_factor(self):
        from sitstart.stats import matchup_factor
        games = {"A": {"implied_total": 30.0}, "B": {"implied_total": 20.0}}
        self.assertEqual(matchup_factor("A", games), 1.1)
        self.assertEqual(matchup_factor("B", games), 0.9)
        self.assertEqual(matchup_factor("Z", games), 1.0)

    def test_adjustment_capped_and_needs_two_games(self):
        from sitstart.stats import stat_adjustment
        self.assertEqual(stat_adjustment(10.0, {"stat_pts": 20.0, "games": 3}), 0.15)
        self.assertEqual(stat_adjustment(10.0, {"stat_pts": 9.0, "games": 3}), -0.1)
        self.assertIsNone(stat_adjustment(10.0, {"stat_pts": 20.0, "games": 1}))
        self.assertIsNone(stat_adjustment(0.5, {"stat_pts": 5.0, "games": 3}))

    def test_snapshot_carries_shadow_fields_without_changing_suggestion(self):
        stats = {"100": {"stat_pts": 30.0, "xfp": 28.0, "games": 4, "trend": 2.0, "matchup": 1.07}}
        base = build_snapshot(FakeClient(ROUTES), "tim", schedule=make_schedule(), now=FRIDAY)
        snap = build_snapshot(FakeClient(ROUTES), "tim", schedule=make_schedule(), now=FRIDAY, stats=stats)
        qb = snap.lineup[0]["player"]
        self.assertEqual(qb["stat_adj"], 0.15)
        self.assertAlmostEqual(qb["score_with_stats"], round(qb["score"] * 1.15, 2))
        self.assertEqual(snap.suggestion, base.suggestion)     # shadow: recommendations unchanged
        self.assertIsNotNone(snap.stats_view)


class GradeTests(unittest.TestCase):
    def setUp(self):
        self.snap = build_snapshot(FakeClient(ROUTES), "tim", schedule=make_schedule(), now=FRIDAY).to_dict()
        # Actual results: Qb Two (bench) blew up; Wr One scored 20.
        self.mine = {"roster_id": 1, "starters": ["100", "200", "202", "300", "301", "302", "400", "303", "0"],
                     "players_points": {"100": 15, "101": 30, "200": 10, "202": 4, "300": 20, "301": 0,
                                        "302": 0, "303": 6, "400": 8, "401": 1, "201": 12}}

    def test_grade_week(self):
        from sitstart.grades import grade_week
        g = grade_week(self.snap, self.mine)
        self.assertEqual(g["you"], 63.0)
        self.assertEqual(g["app"], 94.0)    # app also starts Qb Two (Superflex) and Te Two (FLEX)
        self.assertGreaterEqual(g["best"], g["app"])
        self.assertIsNone(g["stats"])       # no stats data in this snapshot

    def test_update_grades_finished_weeks_and_seeds_backtest(self):
        from sitstart import grades
        with tempfile.TemporaryDirectory() as d:
            snap9 = dict(self.snap, week=9)
            Path(d, "sleeper_2026_wk09.json").write_text(json.dumps(snap9))
            Path(d, "sleeper_2026_wk10.json").write_text(json.dumps(self.snap))   # current week: not graded
            bt = Path(d, "results.json")
            bt.write_text(json.dumps({"rows": [
                {"week": 1, "roster_id": 1, "actual": 100, "w0.0": 98, "w0.5": 101, "hindsight": 130},
                {"week": 1, "roster_id": 2, "actual": 90, "w0.0": 91, "w0.5": 92, "hindsight": 120}]}))
            get = lambda path: [self.mine] if path.endswith("/matchups/9") else []
            out = grades.update(d, "2026", 10, "L-dyn", 1, get, backtest_results=bt)
            self.assertEqual([(g["week"], g["source"]) for g in out], [(1, "backtest"), (9, "live")])
            self.assertEqual(out[1]["you"], 63.0)
            self.assertEqual(json.loads(Path(d, "grades.json").read_text())[0]["app"], 101)

    def test_stats_streak(self):
        from sitstart.grades import stats_streak
        g = [{"week": w, "app": 100, "stats": 101} for w in (7, 8, 9)]
        self.assertTrue(stats_streak(g))
        g[1]["stats"] = 99
        self.assertFalse(stats_streak(g))

    def test_page_shows_report_card(self):
        from sitstart.page import render
        snap = dict(self.snap, grades=[{"week": 9, "source": "live", "you": 63, "app": 94, "sleeper": 90, "stats": None, "best": 99}])
        html = render(snap)
        self.assertIn("Report card", html)
        self.assertIn("94.0", html)


class MarketTests(unittest.TestCase):
    FC = [
        {"player": {"sleeperId": "q1", "name": "Vet QB", "position": "QB", "maybeAge": 33, "maybeTeam": "AAA"}, "value": 3000, "redraftValue": 6000},
        {"player": {"sleeperId": "q2", "name": "Young QB", "position": "QB", "maybeAge": 23, "maybeTeam": "BBB"}, "value": 7000, "redraftValue": 4000},
        {"player": {"sleeperId": "q3", "name": "Backup QB", "position": "QB", "maybeAge": 28, "maybeTeam": "CCC"}, "value": 1500, "redraftValue": 2000},
        {"player": {"sleeperId": "q4", "name": "Bench QB", "position": "QB", "maybeAge": 27, "maybeTeam": "DDD"}, "value": 1400, "redraftValue": 1800},
        {"player": {"sleeperId": "r1", "name": "Old RB", "position": "RB", "maybeAge": 29, "maybeTeam": "EEE"}, "value": 2500, "redraftValue": 5000},
        {"player": {"sleeperId": "r2", "name": "Weak RB", "position": "RB", "maybeAge": 25, "maybeTeam": "FFF"}, "value": 1200, "redraftValue": 900},
        {"player": {"sleeperId": "r3", "name": "Kid RB", "position": "RB", "maybeAge": 22, "maybeTeam": "GGG"}, "value": 2600, "redraftValue": 800},
        {"player": {"name": "2027 1st (Early)", "position": "PICK"}, "value": 5000},
        {"player": {"name": "2027 1st (Late)", "position": "PICK"}, "value": 2500},
        {"player": {"name": "2027 1st", "position": "PICK"}, "value": 3000},
        {"player": {"name": "2028 1st", "position": "PICK"}, "value": 2200},
        {"player": {"name": "2028 2nd", "position": "PICK"}, "value": 1400},
    ]
    SLOTS = ["QB", "RB", "SUPER_FLEX"]

    def market(self):
        from sitstart.market import parse_fantasycalc
        return parse_fantasycalc(self.FC)

    def teams(self):
        from sitstart.market import build_profiles
        m = self.market()
        pos = {pid: p["pos"] for pid, p in m.players.items()}
        rosters = [
            {"roster_id": 1, "owner_id": "me", "players": ["q2", "q3", "q4", "r2", "r3"], "settings": {"wins": 8, "losses": 1, "fpts": 900}},
            {"roster_id": 2, "owner_id": "u2", "players": ["q1"], "settings": {"wins": 1, "losses": 8, "fpts": 500}},
            {"roster_id": 3, "owner_id": "u3", "players": ["r1"], "settings": {"wins": 5, "losses": 4, "fpts": 700}},
        ]
        users = [{"user_id": "me", "display_name": "me"}, {"user_id": "u2", "display_name": "seller"},
                 {"user_id": "u3", "display_name": "mid"}]
        traded = [{"season": "2027", "round": 1, "roster_id": 2, "owner_id": 1}]   # I own the seller's 2027 1st
        return m, pos, build_profiles(rosters, users, m, self.SLOTS, pos, traded, [], 2026, 2)

    def test_pick_values_and_fallback(self):
        m = self.market()
        self.assertEqual(m.pick_value("2027", 1, "Early"), 5000)
        self.assertEqual(m.pick_value("2028", 1, "Early"), 2200)    # no tiers listed for 2028
        self.assertEqual(m.pick_value("2030", 1), 2200)             # unlisted season: latest listed
        self.assertEqual(m.pick_value("2028", 2), 1400)

    def test_pick_ownership_and_tiers(self):
        m, pos, teams = self.teams()
        mine = {p["label"] for p in teams[1].picks}
        self.assertIn("2027 1st (Early)", mine)     # seller is last in standings -> early pick
        self.assertIn("2027 1st (Late)", mine)      # my own, I'm first
        self.assertFalse(any(p["season"] == "2027" and p["round"] == 1 for p in teams[2].picks))

    def test_lifecycle_labels(self):
        _, _, teams = self.teams()
        self.assertEqual(teams[1].label, "contender")
        self.assertEqual(teams[2].label, "rebuilder")

    def test_targets_buy_vet_from_rebuilder_with_surplus(self):
        from sitstart.trades import find_targets
        m, pos, teams = self.teams()
        res = find_targets(teams, teams[1], m, self.SLOTS, pos)
        names = [t["name"] for t in res["targets"]]
        self.assertEqual(names[0], "Vet QB")         # biggest win-now gain, rebuilding seller, he's 33
        t = res["targets"][0]
        self.assertEqual(t["motive"], 1.0)
        offered = {a["label"] for a in t["offer"]["assets"]}
        self.assertNotIn("Young QB", offered)        # my starters are never offered
        self.assertTrue(1.0 <= t["offer"]["ratio"] <= 1.2)

    def test_qb_guard_and_protect(self):
        from sitstart.trades import my_assets, qb_safe
        m, pos, teams = self.teams()
        me = teams[1]
        assets = my_assets(me, m, pos, protect={"q4"})
        self.assertNotIn("Bench QB", [a["label"] for a in assets])
        backup = next(a for a in my_assets(me, m, pos) if a["label"] == "Bench QB")
        self.assertFalse(qb_safe(me, m, [backup], "RB"))   # would leave 2 startable QBs
        self.assertTrue(qb_safe(me, m, [backup], "QB"))    # unless a QB comes back

    def test_offer_rejects_pile_of_small_pieces(self):
        from sitstart.trades import build_offer
        m, pos, teams = self.teams()
        small = [{"kind": "pick", "id": str(i), "label": f"p{i}", "pos": None, "age": None, "value": 1000, "redraft": 0}
                 for i in range(3)]
        self.assertIsNone(build_offer(3000, "RB", teams[2], teams[1], m, small))

    def test_trades_page_renders(self):
        from sitstart.trades import find_targets, position_needs
        from sitstart.trades_page import render
        m, pos, teams = self.teams()
        me = teams[1]
        res = find_targets(teams, me, m, self.SLOTS, pos)
        row = lambda t: {"roster_id": t.roster_id, "name": t.name, "wins": t.wins, "losses": t.losses,
                         "record_rank": t.record_rank, "win_now_rank": t.win_now_rank, "dynasty_rank": t.dynasty_rank,
                         "age": t.age, "youth": t.youth, "label": t.label, "reasons": t.reasons, "picks": []}
        rep = {"week": 10, "deadline_week": 12, "me": row(me), "needs": position_needs(teams, me, m),
               "targets": res["targets"], "out_of_reach": res["out_of_reach"], "my_assets": res["assets"],
               "teams": [row(t) for t in teams.values()], "generated_at": "2026-11-12T17:00:00+00:00"}
        html = render(rep)
        self.assertIn("Vet QB", html)
        self.assertIn("2 weeks left", html)
        rep["targets"][0]["injury_status"] = "Questionable"
        self.assertIn('<span class="tag bad">Questionable</span>', render(rep))


class KtcTests(unittest.TestCase):
    HTML = ('<html><body><script type="application/json" id="ktc-players">'
            + json.dumps([
                {"playerName": "Vet QB", "position": "QB", "team": "AAA", "age": 33, "mflid": 111,
                 "superflexValues": {"value": 6000}, "oneQBValues": {"value": 3000}},
                {"playerName": "Young QB", "position": "QB", "team": "BBB", "age": 23, "mflid": 222,
                 "superflexValues": {"value": 9000}, "oneQBValues": {"value": 5000}},
                {"playerName": "Kid RB", "position": "RB", "team": "GGG", "age": 22, "mflid": 0,
                 "superflexValues": {"value": 3000}, "oneQBValues": {"value": 3000}},
                {"playerName": "Only In KTC", "position": "WR", "team": "HHH", "age": 21, "mflid": 999,
                 "superflexValues": {"value": 500}, "oneQBValues": {"value": 500}},
                {"playerName": "2027 Early 1st", "position": "RDP", "superflexValues": {"value": 7000}, "oneQBValues": {"value": 7000}},
                {"playerName": "2028 Mid 1st", "position": "RDP", "superflexValues": {"value": 4000}, "oneQBValues": {"value": 4000}},
                {"playerName": "Kicker", "position": "PK", "superflexValues": {"value": 100}},
            ]) + '</script></body></html>')

    def test_parse(self):
        from sitstart.ktc import parse
        rows = parse(self.HTML, superflex=True)
        self.assertEqual(len(rows), 6)                       # kicker dropped
        picks = {r["pick_label"]: r["value"] for r in rows if r["pick_label"]}
        self.assertEqual(picks, {"2027 1st (Early)": 7000.0, "2028 1st (Mid)": 4000.0})
        self.assertEqual(parse(self.HTML, superflex=False)[0]["value"], 3000.0)

    def test_layout_change_raises(self):
        from sitstart.ktc import parse
        with self.assertRaises(ValueError):
            parse("<html>nothing here</html>")

    def test_rank_scaler_is_rank_for_rank(self):
        from sitstart.market import rank_scaler
        sc = rank_scaler([900, 800, 700, 600, 500], [100, 90, 80])
        self.assertEqual(sc(900), 100)
        self.assertEqual(sc(800), 90)
        self.assertEqual(sc(850), 95)          # halfway between 1st and 2nd
        self.assertAlmostEqual(sc(600), 80 * 600 / 700)   # deeper than the target list: tapered

    def test_blend(self):
        from sitstart.ktc import parse
        from sitstart.market import blend_ktc, parse_fantasycalc
        fc_rows = [dict(r) for r in MarketTests.FC]
        fc_rows[0] = {**fc_rows[0], "player": {**fc_rows[0]["player"], "mflId": "111"}}
        fc_rows[1] = {**fc_rows[1], "player": {**fc_rows[1]["player"], "mflId": "222"}}
        fc = parse_fantasycalc(fc_rows)
        m, status = blend_ktc(fc, fc_rows, parse(self.HTML), mfl_to_sleeper={"999": "w9"})
        self.assertEqual(status["ktc_players_mapped"], 4)            # by MFL id (3) and by name (Kid RB)
        yq = m.player("q2")
        self.assertEqual(yq["fc_value"], 7000)
        self.assertIsNotNone(yq["ktc_value"])
        self.assertAlmostEqual(yq["value"], (yq["fc_value"] + yq["ktc_value"]) / 2, places=1)
        self.assertEqual(m.redraft("q1"), 6000)                      # win-now stays FantasyCalc
        self.assertIn("w9", m.players)                               # KTC-only player added
        self.assertEqual(m.players["w9"]["fc_value"], None)
        self.assertIn("2028 1st (Mid)", m.picks)
        from sitstart.market import rank_scaler
        sc = rank_scaler([k["value"] for k in parse(self.HTML)], list(fc.picks.values()) + [p["value"] for p in fc.players.values()])
        self.assertAlmostEqual(m.pick_value("2027", 1, "Early"), round((5000 + sc(7000)) / 2, 1))   # averaged
        self.assertAlmostEqual(m.pick_value("2028", 1), round((2200 + sc(4000)) / 2, 1))            # generic = KTC Mid

    def test_unmapped_counted_not_crashing(self):
        from sitstart.ktc import parse
        from sitstart.market import blend_ktc, parse_fantasycalc
        fc = parse_fantasycalc(MarketTests.FC)
        m, status = blend_ktc(fc, MarketTests.FC, parse(self.HTML))
        self.assertGreaterEqual(status["ktc_players_unmapped"], 1)    # "Only In KTC" has no match


class OfferRuleTests(unittest.TestCase):
    def setUp(self):
        self.m, self.pos, self.teams = MarketTests().teams()

    def asset(self, label, value, kind="player", age=29, pos="WR"):
        return {"kind": kind, "id": label, "label": label, "pos": None if kind == "pick" else pos,
                "age": None if kind == "pick" else age, "value": value, "redraft": 0 if kind == "pick" else value * 0.6}

    def test_prefers_giving_least_win_now_depth(self):
        from sitstart.trades import build_offer
        mid = self.teams[3]   # "middle" team: fit is equal for players and picks
        assets = [self.asset("2028 1st", 3000, "pick"), self.asset("Depth WR", 3000)]
        o = build_offer(2900, "RB", mid, self.teams[1], self.m, assets)
        self.assertEqual([a["label"] for a in o["assets"]], ["2028 1st"])   # the WR still covers injuries and byes

    def test_injury_fill_in_is_protected(self):
        from sitstart.trades import core_players, my_assets
        m, pos, teams = self.m, self.pos, self.teams
        me = teams[1]
        # Young QB (a starter) is hurt: Bench QB now fills in, so he's core and can't be offered.
        core = core_players(me, m, MarketTests.SLOTS, pos, unavailable={"q2"})
        self.assertIn("q4", core)
        self.assertNotIn("Bench QB", [a["label"] for a in my_assets(me, m, pos, core=core)])
        healthy_core = core_players(me, m, MarketTests.SLOTS, pos)
        self.assertNotIn("q4", healthy_core)

    def test_seller_motive_ignores_bench_status(self):
        from sitstart.trades import seller_motive
        m, teams = self.m, self.teams
        mid = teams[3]
        on_lineup = seller_motive(mid, "r1", m)[0]
        mid.starters = []           # same player, now "benched"
        self.assertEqual(seller_motive(mid, "r1", m)[0], on_lineup)
        self.assertNotIn("bench", seller_motive(mid, "r1", m)[1])

    def test_consolidation_premium(self):
        from sitstart.trades import build_offer
        mid = self.teams[3]
        assets = [self.asset("A", 3000), self.asset("B", 2600)]
        self.assertIsNone(build_offer(5600, "RB", mid, self.teams[1], self.m, assets))   # 5600 < 5600 x 1.08
        o = build_offer(5150, "RB", mid, self.teams[1], self.m, assets)
        self.assertEqual(len(o["assets"]), 2)

    def test_no_bench_pile_for_star(self):
        from sitstart.trades import build_offer
        mid = self.teams[3]
        assets = [self.asset(n, 2700) for n in ("A", "B", "C")]
        self.assertIsNone(build_offer(6000, "WR", mid, self.teams[1], self.m, assets))  # best piece < 50%


class SwingAndReuseTests(unittest.TestCase):
    def setUp(self):
        self.m, self.pos, self.teams = MarketTests().teams()
        self.me = self.teams[1]

    def test_reuse_flagged_with_alternative(self):
        from sitstart.trades import flag_reuse
        A = {"kind": "pick", "id": "A", "label": "2028 1st", "pos": None, "age": None, "value": 3000, "redraft": 0}
        B = {"kind": "pick", "id": "B", "label": "2029 1st", "pos": None, "age": None, "value": 3000, "redraft": 0}
        mk = lambda name: {"name": name, "value": 2900, "pos": "RB", "owner_roster_id": 3,
                           "offer": {"assets": [{"id": "A", "label": "2028 1st"}]}}
        targets = [mk("T1"), mk("T2")]
        flag_reuse(targets, self.teams, self.me, self.m, lambda _t: [A, B])
        self.assertEqual(targets[0]["shared"], [{"label": "2028 1st", "offers": 2}])
        self.assertEqual([a["label"] for a in targets[0]["alt_offer"]["assets"]], ["2029 1st"])

    def test_no_reuse_no_flag(self):
        from sitstart.trades import flag_reuse
        t = [{"name": "T1", "value": 2900, "pos": "RB", "owner_roster_id": 3,
              "offer": {"assets": [{"id": "A", "label": "2028 1st"}]}}]
        flag_reuse(t, self.teams, self.me, self.m, lambda _t: [])
        self.assertEqual(t[0]["shared"], [])
        self.assertIsNone(t[0]["alt_offer"])

    def test_bigger_swing_sends_a_starter_only_if_lineup_improves(self):
        from sitstart.trades import bigger_swings
        m = self.m
        m.players["s1"] = {"name": "Star QB", "pos": "QB", "age": 27, "team": "ZZZ", "value": 6500.0, "redraft": 9000.0,
                           "trend": None, "tier": None}
        cand = {"player_id": "s1", "name": "Star QB", "pos": "QB", "age": 27, "nfl_team": "ZZZ", "owner": "seller",
                "owner_label": "rebuilder", "owner_roster_id": 2, "value": 6500, "fc_value": 6500, "ktc_value": None,
                "disagree": False, "motive": 1.0, "why": "", "ppg": 25.0}
        core = {"q2", "q3", "r2"}
        swings = bigger_swings(self.teams, self.me, m, MarketTests.SLOTS, self.pos, [cand], lambda _t: [], core,
                               {"q2": 18.0, "s1": 25.0})
        self.assertEqual(len(swings), 1)
        s = swings[0]
        self.assertEqual(s["gives_starter"], [{"name": "Young QB", "ppg": 18.0}])
        self.assertEqual(s["net_gain"], 5000)      # 9000 in, 4000 out (Young QB's win-now)
        self.assertTrue(s["offer"]["assets"][0]["core"])
        # A lineup-neutral swap is not shown
        m.players["s1"]["redraft"] = 4100.0
        self.assertEqual(bigger_swings(self.teams, self.me, m, MarketTests.SLOTS, self.pos, [cand], lambda _t: [], core, None), [])


class QbGuardTests(unittest.TestCase):
    def test_short_on_qbs_still_allows_non_qb_trades(self):
        from sitstart.trades import qb_safe
        m, pos, teams = MarketTests().teams()
        me = teams[1]
        me.players = ["q2", "q3", "r2", "r3"]          # only 2 startable QBs
        pick = {"kind": "pick", "id": "P", "label": "2028 1st", "pos": None, "age": None, "value": 2200, "redraft": 0}
        self.assertTrue(qb_safe(me, m, [pick], "RB"))                      # doesn't make it worse
        backup = {"kind": "player", "id": "q3", "label": "Backup QB", "pos": "QB", "age": 28, "value": 1500, "redraft": 2000}
        self.assertFalse(qb_safe(me, m, [backup], "RB"))                   # would make it worse
        self.assertTrue(qb_safe(me, m, [backup], "QB"))                    # QB comes back


class PwaTests(unittest.TestCase):
    def test_pages_are_installable_and_have_appbar(self):
        from sitstart.page import render
        from sitstart.trades_page import render as render_trades
        snap = build_snapshot(FakeClient(ROUTES), "tim", schedule=make_schedule(), now=FRIDAY).to_dict()
        for html in (render(snap),):
            self.assertIn('rel="manifest" href="manifest.webmanifest"', html)
            self.assertIn('id="reload"', html)
            self.assertIn('data-ts="' + snap["generated_at"], html)
            self.assertIn("visibilitychange", html)

    def test_refresh_link_only_when_configured(self):
        import os
        from sitstart.pwa import appbar
        os.environ.pop("ACTIONS_URL", None)
        self.assertNotIn("Run a refresh", appbar("2026-11-18T19:00:00+00:00"))
        os.environ["ACTIONS_URL"] = "https://github.com/x/y/actions/workflows/lineup.yml"
        try:
            self.assertIn('href="https://github.com/x/y/actions/workflows/lineup.yml"', appbar(None))
        finally:
            os.environ.pop("ACTIONS_URL", None)

    def test_static_files_written(self):
        from sitstart.pwa import write_static
        with tempfile.TemporaryDirectory() as d:
            files = write_static(d)
            names = {f.name for f in files}
            self.assertIn("manifest.webmanifest", names)
            m = json.loads(Path(d, "manifest.webmanifest").read_text())
            self.assertEqual(m["display"], "standalone")
            self.assertEqual({i["sizes"] for i in m["icons"]}, {"192x192", "512x512"})
            self.assertTrue(any(i["purpose"] == "maskable" for i in m["icons"]))
            for i in m["icons"]:
                self.assertTrue(Path(d, i["src"]).exists())


class InjuredCoreTests(unittest.TestCase):
    def test_injured_star_stays_core_but_injured_depth_does_not(self):
        from sitstart.trades import core_players
        m, pos, teams = MarketTests().teams()
        me = teams[1]
        # Young QB (value 7000) is hurt: still core. A hurt depth piece worth less than the
        # weakest starter (300 vs 1200) is not.
        m.players["x9"] = {"name": "Depth WR", "pos": "WR", "age": 26, "team": "ZZZ", "value": 300.0,
                           "redraft": 200.0, "trend": None, "tier": None}
        me.players.append("x9")
        core = core_players(me, m, MarketTests.SLOTS, pos, unavailable={"q2", "x9"})
        self.assertIn("q2", core)
        self.assertNotIn("x9", core)


class WaiverTests(unittest.TestCase):
    TX = [
        # Week 3: contested. Winner $25 over $10 and $1; a roster-full failure doesn't count.
        {"type": "waiver", "status": "complete", "leg": 3, "roster_ids": [7], "adds": {"p1": 7}, "settings": {"waiver_bid": 25}},
        {"type": "waiver", "status": "failed", "leg": 3, "roster_ids": [2], "adds": {"p1": 2}, "settings": {"waiver_bid": 10},
         "metadata": {"notes": "This player was claimed by another owner."}},
        {"type": "waiver", "status": "failed", "leg": 3, "roster_ids": [3], "adds": {"p1": 3}, "settings": {"waiver_bid": 1},
         "metadata": {"notes": "This player was claimed by another owner."}},
        {"type": "waiver", "status": "failed", "leg": 3, "roster_ids": [4], "adds": {"p1": 4}, "settings": {"waiver_bid": 40},
         "metadata": {"notes": "Unfortunately, your roster will have too many players after this transaction."}},
        # Week 4: uncontested $0
        {"type": "waiver", "status": "complete", "leg": 4, "roster_ids": [5], "adds": {"p2": 5}, "settings": {"waiver_bid": 0}},
        # Week 1 (preseason) and free-agent adds are ignored by the summary
        {"type": "waiver", "status": "complete", "leg": 1, "roster_ids": [5], "adds": {"p3": 5}, "settings": {"waiver_bid": 50}},
        {"type": "free_agent", "status": "complete", "leg": 4, "roster_ids": [6], "adds": {"p4": 6}},
    ]

    def test_parse_claims(self):
        from sitstart.waivers import parse_claims
        cl = {c.player_id: c for c in parse_claims(self.TX)}
        self.assertEqual((cl["p1"].bid, cl["p1"].runner_up, cl["p1"].bidders), (25, 10, 3))
        self.assertIsNone(cl["p2"].runner_up)
        self.assertNotIn("p4", cl)

    def test_market_summary_skips_week_1(self):
        from sitstart.waivers import market_summary, parse_claims
        m = market_summary(parse_claims(self.TX))
        self.assertEqual((m["claims"], m["won_at_zero"], m["contested"], m["max_bid"]), (2, 1, 1, 25))

    def history(self, contested_bids):
        from sitstart.waivers import Claim
        h = []
        for i, (bid, runner) in enumerate(contested_bids):
            h.append({"claim": Claim(5, f"x{i}", 1, bid, runner, 2 if runner is not None else 1),
                      "proj": 10.0, "pos": "RB", "name": f"Guy {i}"})
        return h

    def test_uncontested_comparables_bid_one_dollar(self):
        from sitstart.waivers import comparables, recommend_bid
        comps = comparables(10.0, "RB", self.history([(0, None)] * 7 + [(4, 2)]))
        b = recommend_bid(comps, hot=False, my_left=64, others_left=[100, 0, 0], weeks_left=7)
        self.assertEqual(b["bid"], 1)
        self.assertEqual(b["teams_can_outbid"], 1)

    def test_contested_comparables_price_off_runner_up(self):
        from sitstart.waivers import comparables, recommend_bid
        comps = comparables(10.0, "RB", self.history([(30, 8), (20, 12), (15, 4), (9, 2), (0, None)]))
        b = recommend_bid(comps, hot=False, my_left=64, others_left=[100], weeks_left=7)
        self.assertEqual(b["bid"], 9)            # runner-ups 2,4,8,12 -> 75th pct 8, +$1
        self.assertGreaterEqual(b["aggressive"], b["bid"])
        self.assertEqual(len(b["examples"]), 3)

    def test_bid_capped_to_keep_money(self):
        from sitstart.waivers import comparables, recommend_bid
        comps = comparables(10.0, "RB", self.history([(60, 50), (55, 45), (50, 40)]))
        b = recommend_bid(comps, hot=False, my_left=20, others_left=[100], weeks_left=7)
        self.assertTrue(b["capped"])
        self.assertEqual(b["bid"], 7)            # 35% of $20
        self.assertLessEqual(b["aggressive"], 20)

    def test_comparables_prefer_similar_projection_and_position(self):
        from sitstart.waivers import Claim, comparables
        h = [{"claim": Claim(5, "a", 1, 1, None, 1), "proj": 10.0, "pos": "WR", "name": "WR10"},
             {"claim": Claim(5, "b", 1, 1, None, 1), "proj": 9.0, "pos": "RB", "name": "RB9"},
             {"claim": Claim(5, "c", 1, 1, None, 1), "proj": 3.0, "pos": "RB", "name": "RB3"}]
        self.assertEqual([x["name"] for x in comparables(10.0, "RB", h, k=2)], ["RB9", "WR10"])

    def test_week_gain_and_drop_candidate(self):
        from sitstart.waivers import drop_candidate, week_gain
        snap = build_snapshot(FakeClient(ROUTES, proj=PROJ_APP), "tim", schedule=make_schedule(), now=FRIDAY).to_dict()
        star = {"player_id": "fa1", "name": "FA QB", "position": "QB", "fantasy_positions": ["QB"], "team": "SEA",
                "injury_status": None, "score": 25.0, "proj_pts": 25.0}
        self.assertGreater(week_gain(snap, star), 0)   # fills the empty Superflex
        m, _, _ = MarketTests().teams()
        d = drop_candidate(snap, m, core=set())
        self.assertIn(d["name"], {c["name"] for c in snap["bench"]})

    def test_page_renders(self):
        from sitstart.waivers_page import render
        row = {"player_id": "fa1", "name": "FA RB", "pos": "RB", "nfl_team": "SEA", "age": 24, "injury_status": None,
               "proj": 11.2, "score": 10.8, "week_gain": 2.5, "ros_gain": 900, "dynasty": 1500, "consensus_rank": "RB30",
               "hot": 4, "value": 1275,
               "bid": {"bid": 9, "aggressive": 15, "reason": "x", "capped": False, "cap": 22, "contested_share": 0.5,
                       "teams_can_outbid": 3, "examples": [{"name": "Guy", "week": 5, "bid": 12, "runner_up": 8, "proj": 10.0}]}}
        rep = {"generated_at": "2026-11-18T20:00:00+00:00", "week": 11, "budget": 100, "my_left": 64, "weeks_left": 7,
               "others_left": [100, 93, 0], "teams_out_of_faab": 1, "daily_waivers": True, "min_bid": 0,
               "market": {"claims": 80, "won_at_zero": 50, "contested": 25, "median_contested_bid": 4.0,
                          "median_runner_up": 1.0, "max_bid": 86},
               "drop": {"player_id": "d", "name": "Bench Guy", "value": 120}, "adds": [row], "streamers": []}
        html = render(rep)
        for s in ("FA RB", "$9", "trending #4", "Bench Guy", "$64", "beat $8"):
            self.assertIn(s, html)


class WaiverValueCapTests(unittest.TestCase):
    def test_value_cap_overrides_league_competition(self):
        from sitstart.waivers import comparables, recommend_bid
        comps = comparables(0.0, "QB", WaiverTests().history([(30, 13), (20, 12), (15, 14), (9, 2)]))
        b = recommend_bid(comps, hot=False, my_left=64, others_left=[100], weeks_left=7,
                          max_bid=1, max_reason="Depth only.")
        self.assertEqual((b["bid"], b["aggressive"]), (1, 1))
        self.assertTrue(b["value_capped"])
        self.assertTrue(b["reason"].startswith("Depth only."))

    def test_zero_runner_up_wording(self):
        from sitstart.waivers import comparables, recommend_bid
        comps = comparables(5.0, "WR", WaiverTests().history([(3, 0), (2, 0), (1, 0), (0, None)]))
        b = recommend_bid(comps, hot=False, my_left=64, others_left=[100], weeks_left=7)
        self.assertEqual(b["bid"], 1)
        self.assertIn("$1 should win", b["reason"])


class InjuredSellTests(unittest.TestCase):
    def setup(self):
        m, pos, teams = MarketTests().teams()
        # Young QB is out for the season: his rest-of-season value collapses, dynasty value holds.
        m.players["q2"]["redraft"] = 300.0
        # The rebuilder has two win-now vets that would start for me.
        for pid, name, p, age, v, rd in [("w1", "Vet WR", "RB", 30, 2400, 4200), ("w2", "Vet RB2", "RB", 29, 2100, 3800)]:
            m.players[pid] = {"name": name, "pos": p, "age": age, "team": "ZZZ", "value": float(v),
                              "redraft": float(rd), "trend": None, "tier": None}
            pos[pid] = p
            teams[2].players.append(pid)
        sleeper = {"q2": {"injury_status": "Out", "status": "Active"}, "q3": {"injury_status": "Questionable"}}
        return m, pos, teams, sleeper

    def test_long_term_detection(self):
        from sitstart.trades import long_term_injured
        m, pos, teams, sleeper = self.setup()
        S = MarketTests.SLOTS
        self.assertEqual(long_term_injured(teams[1], m, sleeper, S, pos), {"q2"})
        m.players["q2"]["redraft"] = 4000.0        # back in time to start for you: stays protected
        self.assertEqual(long_term_injured(teams[1], m, sleeper, S, pos), set())

    def test_long_term_injured_not_core_not_filler_and_sold_to_rebuilder(self):
        from sitstart.market import best_win_now
        from sitstart.trades import find_targets
        m, pos, teams, sleeper = self.setup()
        me = teams[1]
        me.win_now = sum(m.redraft(p) for p in best_win_now(me.players, MarketTests.SLOTS, m, pos))
        res = find_targets(teams, me, m, MarketTests.SLOTS, pos, unavailable={"q2"}, long_term={"q2"})
        self.assertNotIn("Young QB", [a["label"] for a in res["assets"]])
        for t in res["targets"] + res["bigger_swings"]:
            if t["owner_label"] == "contender":
                self.assertNotIn("Young QB", [a["label"] for a in t["offer"]["assets"]])
        sells = res["injured_sells"]
        self.assertEqual(sells[0]["name"], "Young QB")
        deal = sells[0]["deals"][0]
        self.assertEqual(deal["owner_label"], "rebuilder")
        self.assertGreater(deal["net_gain"], 0)
        self.assertTrue(0.8 <= deal["ratio"] <= 1.16)

    def test_injured_sells_render_inside_bigger_swings(self):
        from sitstart.trades_page import _swing_items, _swing_rows
        rep = {"bigger_swings": [], "injured_sells": [{
            "name": "Young QB", "pos": "QB", "age": 23, "nfl_team": "BBB", "value": 7000, "redraft": 0,
            "injury_status": "Out", "deals": [{"owner": "seller", "owner_label": "rebuilder", "net_gain": 900,
                                               "ratio": 1.0, "score": 900, "get": [
                {"label": "Vet WR", "value": 4000, "kind": "player", "pos": "WR", "age": 30, "ppg": 14.0},
                {"label": "2028 1st", "value": 3000, "kind": "pick", "pos": None, "age": None, "ppg": None}]}]}]}
        items = _swing_items(rep)
        self.assertEqual(len(items), 1)
        html = _swing_rows(items)
        self.assertIn("Young QB", html)
        self.assertIn("Vet WR", html)
        self.assertIn("100% of what you get", html)


class InjuredPoolTests(unittest.TestCase):
    def test_injured_offered_only_to_non_contenders(self):
        from sitstart.trades import build_offer, partner_pool
        m, pos, teams = MarketTests().teams()
        m.players["q2"]["redraft"] = 0.0      # out for the season
        regular = [{"kind": "pick", "id": "pk", "label": "2028 2nd", "pos": None, "age": None, "value": 1400.0, "redraft": 0.0}]
        hurt = [{"kind": "player", "id": "q2", "label": "Young QB", "pos": "QB", "age": 23, "value": 7000.0,
                 "redraft": 0.0, "injured": True}]
        pool_for = partner_pool(regular, hurt)
        teams[3].label = "contender"
        self.assertEqual([a["label"] for a in pool_for(teams[3])], ["2028 2nd"])
        self.assertEqual([a["label"] for a in pool_for(teams[2])], ["Young QB", "2028 2nd"])
        o = build_offer(6500, "RB", teams[2], teams[1], m, pool_for(teams[2]))
        self.assertEqual([a["label"] for a in o["assets"]], ["Young QB"])
        self.assertTrue(o["assets"][0]["injured"])
        self.assertIsNone(build_offer(6500, "RB", teams[3], teams[1], m, pool_for(teams[3])))


class TodayPageTests(unittest.TestCase):
    def setUp(self):
        self.snap = build_snapshot(FakeClient(ROUTES), "tim", schedule=make_schedule(), now=FRIDAY).to_dict()

    def test_today_without_trades_or_waivers(self):
        from sitstart.page import render_today
        html = render_today(self.snap)
        self.assertIn("to make", html)              # the fixture lineup has changes to make
        self.assertIn('aria-current=page>', html.split('nav class="tabs"')[1].split("Today")[0] + ">")
        self.assertNotIn("Worth a look", html)

    def test_today_with_cards(self):
        from sitstart.page import render_today
        trades = {"me": {"wins": 14, "losses": 6, "record_rank": 5},
                  "targets": [{"name": "Star WR", "owner": "Rebuilders", "owner_label": "rebuilder", "gain": 7623,
                               "offer": {"assets": [{"label": "Hurt Guy", "injury_status": "IR"}, {"label": "2029 1st"}]}}]}
        waivers = {"my_left": 64, "weeks_left": 7, "adds": [], "streamers": []}
        snap = dict(self.snap, grades=[{"week": 10, "you": 92.8, "app": 92.8, "best": 92.8}])
        html = render_today(snap, trades, waivers)
        for s in ("14-6, 5th", "Star WR", "Hurt Guy (IR)", "2029 1st", "+7,623", "Nothing worth a bid",
                  "Perfect lineup", 'href="trades.html#t1"'):
            self.assertIn(s, html)

    def test_dark_mode_and_tabs_on_every_page(self):
        from sitstart.page import render, render_today
        for html in (render(self.snap), render_today(self.snap)):
            self.assertIn("color-scheme:dark", html)
            self.assertIn("fonts/barlow-latin-600-normal.woff2", html)
            for href in ('href="./"', 'href="lineup.html"', 'href="trades.html"', 'href="waivers.html"'):
                self.assertIn(href, html)


class KtcPoolTests(unittest.TestCase):
    def test_pool_url_and_rows(self):
        from sitstart.ktc import parse_rows, pool_url
        html = "<script> var playersVersion = '2611250000-8e8f'; var playersArray = []; </script>"
        js = "var KTC_DATA_CACHE_SCHEMA_REV = '2';"
        self.assertEqual(pool_url(html, js),
                         "https://keeptradecut.com/dynasty-rankings/player-pool?v=2611250000-8e8f&sr=2")
        rows = [{"playerName": "Ja'Marr Chase", "position": "WR", "team": "CIN", "age": 26.7, "mflid": 15232,
                 "superflexValues": {"value": 9197}, "oneQBValues": {"value": 9999}},
                {"playerName": "2027 Mid 1st", "position": "RDP", "superflexValues": {"value": 3500}}]
        out = parse_rows(rows)
        self.assertEqual(out[0]["value"], 9197.0)
        self.assertEqual(out[1]["pick_label"], "2027 1st (Mid)")
        with self.assertRaises(ValueError):
            pool_url("<html>new layout</html>")


class GradingFreezeTests(unittest.TestCase):
    def test_main_slate_skips_thursday_and_london(self):
        from sitstart.schedule import Schedule
        g = lambda day, t: {"weekday": day, "kickoff_utc": t}
        s = Schedule({"A": g("Thursday", "2026-11-27T01:15:00+00:00"), "B": g("Sunday", "2026-11-29T14:30:00+00:00"),
                      "C": g("Sunday", "2026-11-29T18:00:00+00:00"), "D": g("Sunday", "2026-11-29T21:25:00+00:00")}, set("ABCD"))
        self.assertEqual(s.main_slate_utc(), "2026-11-29T18:00:00+00:00")

    def test_weekly_snapshot_frozen_after_cutoff(self):
        import tempfile
        from pathlib import Path
        from sitstart.sleeper import _frozen
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "wk.json"
            cut = "2026-11-29T18:00:00+00:00"
            self.assertFalse(_frozen(p, cut, "2026-11-29T22:00:00+00:00"))          # nothing saved yet
            p.write_text(json.dumps({"generated_at": "2026-11-29T17:46:00+00:00"}))
            self.assertFalse(_frozen(p, cut, "2026-11-29T17:50:00+00:00"))          # still before kickoff
            self.assertTrue(_frozen(p, cut, "2026-11-29T22:00:00+00:00"))           # keep the pre-kickoff copy
            p.write_text(json.dumps({"generated_at": "2026-11-29T19:00:00+00:00"}))
            self.assertFalse(_frozen(p, cut, "2026-11-29T22:00:00+00:00"))          # no pre-kickoff copy to protect

    def test_hindsight_best_ignores_locks(self):
        from sitstart.grades import grade_week
        card = lambda pid, pos, s: {"player_id": pid, "name": pid, "position": pos, "fantasy_positions": [pos],
                                    "team": "X", "score": s, "proj_pts": s, "injury_status": None, "bye": False}
        snap = {"week": 5, "lineup": [{"slot": "WR", "locked": True, "player": card("a", "WR", 10)}],
                "bench": [card("b", "WR", 5)]}
        g = grade_week(snap, {"starters": ["a"], "players_points": {"a": 3, "b": 20}})
        self.assertEqual((g["you"], g["app"], g["best"]), (3, 3, 20))


class PlayoffTests(unittest.TestCase):
    def test_best_total_fills_strict_slots_first(self):
        from sitstart.playoffs import best_total
        pos = {"q1": "QB", "q2": "QB", "r1": "RB", "w1": "WR"}
        pts = {"q1": 20, "q2": 15, "r1": 10, "w1": 8}
        self.assertEqual(best_total(pos, ["QB", "RB", "SUPER_FLEX"], pts, pos), 45)

    def test_simulation_odds(self):
        from sitstart.playoffs import simulate
        teams = {1: {"wins": 10, "fpts": 1000}, 2: {"wins": 9, "fpts": 900}, 3: {"wins": 2, "fpts": 700},
                 4: {"wins": 1, "fpts": 600}}
        wk = {"week": 13, "mean": {1: 100, 2: 100, 3: 100, 4: 100}, "sd": {1: 20, 2: 20, 3: 20, 4: 20},
              "pairs": [(1, 3), (2, 4)]}
        res = simulate(teams, [wk], playoff_teams=2, byes=0, median_game=False, me=2, sims=2000)
        self.assertEqual(res["playoff_pct"][1], 1.0)         # 10 wins can't be caught with one week left
        self.assertEqual(res["playoff_pct"][2], 1.0)
        self.assertEqual(res["playoff_pct"][4], 0.0)
        self.assertAlmostEqual(res["game_win"][13], 0.5, delta=0.05)

    def test_median_game_adds_a_win_to_top_half(self):
        from sitstart.playoffs import simulate
        teams = {1: {"wins": 5, "fpts": 0}, 2: {"wins": 5, "fpts": 0}}
        wk = {"week": 13, "mean": {1: 150, 2: 50}, "sd": {1: 1, 2: 1}, "pairs": [(1, 2)]}
        res = simulate(teams, [wk], playoff_teams=1, byes=0, median_game=True, me=1, sims=200)
        self.assertEqual(res["avg_wins"][1], 7.0)
        self.assertEqual(res["if_win_all"], 1.0)


class PlayoffCardTests(unittest.TestCase):
    def test_card_and_trade_card_hidden_after_deadline(self):
        from sitstart.page import _playoff_card, _trade_window_open
        po = {"me": {"wins": 15, "losses": 7, "rank": 5, "playoff_pct": 0.62, "bye_pct": 0.08, "me": True},
              "standings": [{"roster_id": 1, "name": "Leader", "wins": 18, "losses": 4, "fpts": 2100.0, "rank": 1,
                             "playoff_pct": 1.0, "bye_pct": 0.9, "me": False},
                            {"roster_id": 8, "name": "Tim", "wins": 15, "losses": 7, "fpts": 1900.0, "rank": 5,
                             "playoff_pct": 0.62, "bye_pct": 0.08, "me": True},
                            {"roster_id": 3, "name": "Rival", "wins": 15, "losses": 7, "fpts": 1880.0, "rank": 6,
                             "playoff_pct": 0.5, "bye_pct": 0.05, "me": False}],
              "remaining": [{"week": 13, "opponent": "Rival", "opp_rank": 6, "my_proj": 110.2, "opp_proj": 104.9,
                             "win_pct": 0.58, "in_progress": False}],
              "weeks_simulated": [13, 14], "playoff_teams": 6, "byes": 2, "sims": 10000, "median_game": True,
              "if_win_all": 0.91, "if_lose_all": 0.18}
        html = _playoff_card(po)
        for s in ("62% to make the playoffs", "15-7, 5th (tied on record with 1 other team)", "Top 6 get in",
                  "Bye (top 2): 8%", "Week 13 vs Rival: 58% to win", "Win out: 91%", "Lose out: 18%", "Standings and odds"):
            self.assertIn(s, html)
        self.assertFalse(_trade_window_open({"deadline_week": 12, "week": 13}))
        self.assertTrue(_trade_window_open({"deadline_week": 12, "week": 12}))
        self.assertTrue(_trade_window_open({"deadline_week": 12, "week": 1}))


class LineupWithoutStatsViewTests(unittest.TestCase):
    def test_lineup_page_has_no_stats_view_and_report_card_has_no_stats_column(self):
        from sitstart.page import _report_card
        html = _report_card([{"week": 10, "you": 92.8, "app": 92.8, "sleeper": 90.1, "stats": 95.0, "best": 112.6}])
        self.assertNotIn(">Stats<", html)
        self.assertNotIn("95.0", html)
        self.assertIn("112.6", html)


class UsagePageTests(unittest.TestCase):
    CSV = ("season,posteam,week,game_id,player_id,full_name,position,pass_attempt,rec_attempt,rush_attempt,rec_air_yards,"
           "receptions,receptions_exp,rec_yards_gained,rec_yards_gained_exp,rec_touchdown,rec_touchdown_exp,"
           "total_touchdown,total_touchdown_exp,rec_fumble_lost,rush_fumble_lost\n"
           "2026,PHI,11,2026_11_PIT_PHI,G1,DeVonta Smith,WR,0,12,0,132,5,8,60,90,0,0.2,0,0.2,0,0\n"
           "2026,PHI,11,2026_11_PIT_PHI,G2,Other WR,WR,0,9,0,84,6,6,70,60,0,0.3,0,0.3,0,0\n"
           "2026,PHI,12,2026_12_PHI_DAL,G1,DeVonta Smith,WR,0,14,0,260,11,10,155,150,2,0.9,2,0.9,0,0\n"
           "2026,PHI,12,2026_12_PHI_DAL,G2,Other WR,WR,0,16,0,270,9,9,90,80,0,0.4,0,0.4,0,0\n")
    SCORING = {"rec": 0.5, "rec_yd": 0.1, "rec_td": 6}

    def test_profiles_shares_and_points(self):
        from sitstart.stats import usage_profiles
        prof = usage_profiles(self.CSV, self.SCORING, {"G1": "s1", "G2": "s2"}, {"s1"})
        self.assertEqual(set(prof), {"s1"})
        g11, g12 = prof["s1"]["games"]
        self.assertEqual((g11["opp"], g11["tgt"], g11["tgt_share"], g11["ay_share"]), ("PIT", 12, 57, 61))
        self.assertEqual(g12["opp"], "DAL")
        self.assertEqual(g12["pts"], round(11 * 0.5 + 15.5 + 12, 1))      # 5.5 + 155 yd + 2 TD
        self.assertEqual(g12["xfp"], round(10 * 0.5 + 15.0 + 0.9 * 6, 1))
        self.assertEqual(prof["s1"]["season"]["td"], 2)

    def test_lines_and_pages_render(self):
        from sitstart.stats import usage_profiles
        from sitstart.usage_page import render_player, render_trends
        prof = usage_profiles(self.CSV, self.SCORING, {"G1": "s1"}, {"s1"})["s1"]
        card = {"player_id": "s1", "name": "DeVonta Smith", "position": "WR", "team": "PHI", "opponent": "@ ARI",
                "score": 13.7, "proj_pts": 13.0, "expert_pts": 14.4, "usage_trend": 5.9, "injury_status": "Questionable",
                "vegas": {"implied": 21.5, "total": 45.5, "margin": -3.5, "rank": 20, "of": 28, "tier": "mid"},
                "dvp": {"opp": "ARI", "rank": 27, "of": 32, "ppg": 30.1, "avg": 26.0, "tier": "good", "pos": "WR"}}
        html = render_player(card, prof, 13, None, "starting at WR", {}, "START")
        for s in ("DeVonta Smith", ">START<", "Workload", "Scoring chances", "Efficiency", "Matchup", "Health",
                  "Questionable", "expected to score 21.5", "Weekly trends", 'id="trends"', "Full game log", "PIT"):
            self.assertIn(s, html)
        for s in ("XFP", "expected,", "Usage by game", "<details class=\"trends\" id=\"trends\" open"):
            self.assertNotIn(s, html)
        snap = {"week": 13, "lineup": [{"slot": "WR", "player": card}], "bench": []}
        pts_by_wk = {9: 6.0, 10: 8.0, 11: 15.0, 12: 21.0}
        games = [{**prof["games"][0], "week": w, "pts": v} for w, v in pts_by_wk.items()]
        t = render_trends(snap, {"s1": {"games": games}})
        self.assertIn('href="player-s1.html"', t)
        self.assertIn("RISING", t)
        self.assertIn("DeVonta Smith +11.0", t)       # (15 + 21) / 2 - (6 + 8) / 2
        self.assertIn(">21<", t)                      # cells show actual points
        self.assertNotIn("Usage", t)


class WeatherBacktestTests(unittest.TestCase):
    def test_window_and_buckets(self):
        from sitstart.weather_backtest import buckets, game_weather
        hourly = {"time": ["2024-12-01T18:00", "2024-12-01T19:00", "2024-12-01T20:00", "2024-12-01T21:00"],
                  "wind_speed_10m": [14, 16, 18, 40], "wind_gusts_10m": [20, 30, 26, 60], "temperature_2m": [30, 31, 32, 10],
                  "rain": [0.0, 0.1, 0.25, 1.0], "snowfall": [0.0, 0.0, 0.0, 5.0], "precipitation": [0, 0.1, 0.25, 1]}
        w = game_weather(hourly, "2024-12-01T18")
        self.assertEqual((w["wind"], w["gust"], round(w["rain"], 2), w["snow"]), (16, 30, 0.35, 0.0))
        b = buckets(w)
        self.assertEqual((b["wind"], b["gust"], b["rain"], b["snow"], b["temp"]),
                         ("15-19 mph", "25-34 mph", "heavy (0.3+ in)", "none", "32F or colder"))
        self.assertIsNone(game_weather(hourly, "2024-12-02T18"))

    def test_every_recent_outdoor_stadium_has_coordinates(self):
        from sitstart.stadiums import STADIUMS
        for sid in ("BOS00", "GNB00", "BUF00", "CHI98", "NYC01", "LON02", "MEX00", "GER00"):
            self.assertIn(sid, STADIUMS)


class WeatherFlagTests(unittest.TestCase):
    def hourly(self, wind, gust, rain=0.0, snow=0.0, prob=0):
        t = ["2026-12-06T18:00", "2026-12-06T19:00", "2026-12-06T20:00", "2026-12-06T21:00"]
        n = len(t)
        return {"time": t, "wind_speed_10m": [wind] * n, "wind_gusts_10m": [gust] * n, "rain": [rain] * n,
                "snowfall": [snow] * n, "precipitation_probability": [prob] * n, "temperature_2m": [30] * n}

    def test_classify(self):
        from sitstart.weather import classify, window
        from datetime import datetime, timezone
        ko = datetime(2026, 12, 6, 18, 0, tzinfo=timezone.utc)
        self.assertEqual(classify(window(self.hourly(22, 35), ko)), ["High wind"])
        self.assertEqual(classify(window(self.hourly(16, 22), ko)), ["Windy"])
        self.assertEqual(classify(window(self.hourly(8, 26), ko)), ["Windy"])            # gusts alone
        self.assertEqual(classify(window(self.hourly(8, 22), ko)), [])
        self.assertEqual(classify(window(self.hourly(5, 10, snow=0.3), ko)), ["Snow"])       # 0.9 in over 3 hours
        self.assertEqual(classify(window(self.hourly(5, 10, snow=0.5), ko)), ["Heavy snow"])
        self.assertEqual(classify(window(self.hourly(5, 10, rain=0.05, prob=80), ko)), ["Rain"])
        self.assertEqual(classify(window(self.hourly(5, 10, rain=0.05, prob=30), ko)), [])     # unlikely
        self.assertEqual(classify(window(self.hourly(5, 10), ko)), [])

    def test_game_flags_skip_domes_and_share_games(self):
        from sitstart.weather import game_flags
        from datetime import datetime, timezone
        now = datetime(2026, 12, 4, 0, 0, tzinfo=timezone.utc)
        g = lambda gid, sid, roof: {"game_id": gid, "kickoff_utc": "2026-12-06T18:00:00+00:00", "stadium_id": sid, "roof": roof}
        games = {"BUF": g("g1", "BOS00", "outdoors"), "NE": g("g1", "BOS00", "outdoors"),
                 "DET": g("g2", "DET00", "dome"), "ATL": g("g2", "DET00", "dome"), "XXX": g("g3", "ZZZ99", "outdoors")}
        calls = []
        def fetch(url):
            calls.append(url)
            return {"hourly": self.hourly(22, 35)}
        wx = game_flags(games, now, fetch)
        self.assertEqual(wx["BUF"]["flags"], ["High wind"])
        self.assertIs(wx["BUF"], wx["NE"])
        self.assertNotIn("DET", wx)
        self.assertNotIn("ATL", wx)          # second team in a dome game isn't stored as None
        self.assertTrue(wx["XXX"]["unknown"])
        self.assertEqual(len(calls), 1)

    GAME = {"BUF": {"game_id": "g1", "kickoff_utc": "2026-12-06T18:00:00+00:00", "stadium_id": "BOS00", "roof": "outdoors"},
            "MIA": {"game_id": "g2", "kickoff_utc": "2026-12-06T18:00:00+00:00", "stadium_id": "MIA00", "roof": "outdoors"},
            "LV": {"game_id": "g3", "kickoff_utc": "2026-12-06T21:05:00+00:00", "stadium_id": "NEW99", "roof": "dome"}}

    @staticmethod
    def nws(url):
        if "open-meteo" in url:
            raise OSError("HTTP Error 429: Too Many Requests")
        if "/points/" in url:
            return {"properties": {"forecastGridData": "https://api.weather.gov/gridpoints/BOX/1,1"}}
        v = lambda val, t="2026-12-06T12:00:00+00:00/PT12H": {"values": [{"validTime": t, "value": val}]}
        return {"properties": {"windSpeed": v(27.4), "windGust": v(50.0), "temperature": v(1.0),
                               "quantitativePrecipitation": v(30.48), "snowfallAmount": v(0),
                               "probabilityOfPrecipitation": v(90, "2026-12-06T12:00:00+00:00/P1D")}}

    def test_one_request_covers_every_stadium(self):
        from sitstart.weather import game_flags
        urls = []
        def fetch(url):
            urls.append(url)
            return [{"hourly": self.hourly(22, 35)}, {"hourly": self.hourly(5, 8)}]
        wx = game_flags(self.GAME, datetime(2026, 12, 4, tzinfo=timezone.utc), fetch)
        self.assertEqual(len(urls), 1)
        self.assertEqual({t: wx[t]["flags"] for t in wx}, {"MIA": ["High wind"], "BUF": []})   # sorted by latitude; dome left out

    def test_rate_limited_uses_weather_service_then_saved_then_says_so(self):
        from sitstart.weather import game_flags
        now = datetime(2026, 12, 4, tzinfo=timezone.utc)
        def down(url):
            raise OSError("HTTP Error 429: Too Many Requests")
        with tempfile.TemporaryDirectory() as d, mock.patch("sys.stderr", io.StringIO()):
            p = Path(d) / "weather_latest.json"
            wx = game_flags(self.GAME, now, self.nws, p)
            self.assertEqual(wx["BUF"]["flags"], ["Windy", "Heavy rain"])       # 17 mph, gusts 31, 0.30 in of rain
            self.assertEqual((wx["BUF"]["temp"], wx["BUF"]["source"]), (34, "National Weather Service"))
            later = game_flags(self.GAME, now + timedelta(hours=20), down, p)
            self.assertEqual(later["BUF"]["flags"], ["Windy", "Heavy rain"])
            self.assertEqual(later["BUF"]["as_of"], wx["BUF"]["as_of"])           # shown with its real time
            old = game_flags(self.GAME, now + timedelta(hours=30), down, p)
            self.assertEqual(old["BUF"], {"missing": True, "stadium": "Gillette Stadium"})

    def test_note_tells_clear_from_missing(self):
        from sitstart.page import _weather_note
        snap = lambda wx: {"lineup": [{"player": {"name": "A", "team": "BUF", "weather": wx}}], "bench": [], "opponent": None}
        clear = {"flags": [], "detail": "5 mph wind", "stadium": "Gillette Stadium", "as_of": "2026-12-04T00:00+00:00"}
        self.assertIn("Clear for the 1 outdoor game", _weather_note(snap(clear)))
        self.assertIn("No forecast for Gillette Stadium", _weather_note(snap({"missing": True, "stadium": "Gillette Stadium"})))
        self.assertEqual(_weather_note(snap(None)), "")

    def test_lineup_note(self):
        from sitstart.page import _weather_note
        wx = {"flags": ["High wind"], "detail": "22 mph wind (gusts 35), 30°F", "stadium": "Gillette Stadium",
              "roof": "outdoor", "as_of": "2026-12-04T00:00+00:00"}
        snap = {"lineup": [{"player": {"name": "Josh Allen", "team": "BUF", "opponent": "@ NE", "weather": wx}}],
                "bench": [], "opponent": {"lineup": [{"player": {"name": "Drake Maye", "team": "NE", "opponent": "vs BUF",
                                                                  "weather": wx}}]}}
        html = _weather_note(snap)
        for s in ("High wind", "Gillette Stadium", "22 mph wind", "Yours: Josh Allen", "Opponent's: Drake Maye"):
            self.assertIn(s, html)


class WeatherIconTests(unittest.TestCase):
    def test_icons_outline_and_filled(self):
        from sitstart.ui import weather_icons
        html = weather_icons({"flags": ["Windy", "Heavy rain"], "detail": "16 mph wind (gusts 42)", "roof": "retractable"})
        self.assertEqual(html.count('class="wx"'), 1)                 # Windy: outline
        self.assertEqual(html.count('class="wx strong"'), 1)          # Heavy rain: filled
        self.assertIn('aria-label="Heavy rain: 16 mph wind (gusts 42)"', html)
        self.assertIn("Retractable roof: may close", html)
        self.assertEqual(weather_icons({"flags": []}), "")
        self.assertEqual(weather_icons(None), "")


class AdvStatsTests(unittest.TestCase):
    INJ = ("season,game_type,team,week,gsis_id,position,full_name,report_primary_injury,report_status,"
           "practice_primary_injury,practice_status\n"
           "2026,REG,TEN,13,G1,RB,A,,,Hamstring,Did Not Participate In Practice\n"
           "2026,REG,TEN,13,G2,RB,B,,,Not injury related - resting player,Did Not Participate In Practice\n"
           "2026,REG,GB,13,G3,WR,C,Ankle,Questionable,Ankle,Limited Participation in Practice\n"
           "2026,REG,GB,12,G4,WR,D,,,Knee,Did Not Participate In Practice\n")
    GSIS = {"G1": "1", "G2": "2", "G3": "3", "G4": "4"}
    NOW = datetime(2026, 12, 4, 20, tzinfo=timezone.utc)   # Friday

    def test_practice_parse_rest_and_week(self):
        from sitstart.advstats import parse_practice
        p = parse_practice(self.INJ, 13, self.GSIS)
        self.assertEqual(set(p), {"1", "2", "3"})
        self.assertEqual(p["1"], {"status": "DNP", "injury": "Hamstring", "rest": False})
        self.assertTrue(p["2"]["rest"])
        self.assertEqual(p["3"]["status"], "Limited")

    def test_trail_collapses_repeats_and_resets_each_week(self):
        from sitstart.advstats import update_trail
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "practice.json"
            update_trail(path, 2026, 13, {"1": {"status": "DNP"}})
            update_trail(path, 2026, 13, {"1": {"status": "DNP"}})
            t = update_trail(path, 2026, 13, {"1": {"status": "Limited"}})
            self.assertEqual(t["1"], ["DNP", "Limited"])
            t = update_trail(path, 2026, 14, {"1": {"status": "Full"}})
            self.assertEqual(t["1"], ["Full"])

    def test_flag_only_injury_dnp_close_to_kickoff(self):
        from sitstart.advstats import parse_practice, practice_card, practice_words
        p = parse_practice(self.INJ, 13, self.GSIS)
        sunday = "2026-12-06T18:00:00+00:00"
        self.assertTrue(practice_card(p["1"], None, sunday, self.NOW)["flag"])
        self.assertFalse(practice_card(p["2"], None, sunday, self.NOW)["flag"])         # rest day
        self.assertFalse(practice_card(p["1"], None, "2026-12-10T18:00:00+00:00", self.NOW)["flag"])  # too early
        self.assertFalse(practice_card(p["3"], None, sunday, self.NOW)["flag"])         # limited
        self.assertEqual(practice_words(practice_card(p["2"], None, sunday, self.NOW)),
                         "Did not practice: rest day, not an injury")
        self.assertEqual(practice_words(practice_card(p["3"], ["DNP", "Limited"], sunday, self.NOW)),
                         "Limited in practice (ankle), after DNP earlier this week")

    def test_snap_summary(self):
        from sitstart.advstats import snap_shares, snap_summary
        csv_text = "game_type,week,pfr_player_id,offense_pct\n" + "".join(
            f"REG,{w},P1,{p}\n" for w, p in ((8, 0.5), (9, 0.55), (10, 0.7), (11, 0.8), (13, 0.9)))
        h = snap_shares(csv_text, {"P1": "1"})
        self.assertEqual(h["1"][0], [8, 50])
        s = snap_summary(h["1"], 13)        # week 13 not yet played as of week 13
        self.assertEqual(s["last"], 80)
        self.assertEqual(s["avg"], 64)
        self.assertEqual(s["trend"], 22)    # (80+70)/2 - (55+50)/2 = 22.5 -> 22
        self.assertIsNone(snap_summary([], 13))

    def test_red_zone_shares(self):
        from sitstart.advstats import red_zone
        head = "season_type,posteam,yardline_100,rush_attempt,pass_attempt,qb_scramble,two_point_attempt,rusher_player_id,receiver_player_id,passer_player_id\n"
        plays = ["REG,TEN,4,1,0,0,0,G1,,", "REG,TEN,15,1,0,0,0,G2,,", "REG,TEN,18,0,1,0,0,,G1,Q",
                 "REG,TEN,30,1,0,0,0,G1,,", "REG,TEN,3,1,0,0,1,G1,,"]   # 30 yd out and the 2-pt try don't count
        rz = red_zone(head + "\n".join(plays) + "\n", {"G1": "1", "G2": "2"}, {"1"})
        self.assertEqual(rz["1"]["rz_car"], 1)
        self.assertEqual(rz["1"]["rz_tgt"], 1)
        self.assertEqual(rz["1"]["rz_share"], 67)
        self.assertEqual(rz["1"]["gl_share"], 100)

    def test_context_lines_by_position(self):
        from sitstart.advstats import context_lines
        qb = context_lines("QB", {"pressured": 25, "cpoe": -0.04}, {"opponent": "@ NO"},
                           {"NO": (19, 2), "DAL": (30, 1)}, {"QB:pressured": 22})
        labels = [r[0] for r in qb]
        self.assertIn("Opponent pass rush (NO)", labels)
        self.assertIn("1st least of 2", dict((r[0], r[2]) for r in qb)["Opponent pass rush (NO)"])
        self.assertEqual(dict((r[0], r[1]) for r in qb)["Completion vs expected"], "0.0%")   # no "-0.0%"
        wr = context_lines("WR", {"sep": 2.3, "rz_tgt": 3, "rz_tgt_share": 15}, {}, {}, {"WR:sep": 2.84})
        self.assertEqual(wr[0][0], "Red-zone targets")
        self.assertIn("NFL WR avg 2.8 yd", wr[1][2])
        self.assertEqual(context_lines("K", {"sep": 1}, {}, {}), [])

    def test_lineup_tags_and_practice_note(self):
        from sitstart.page import _practice_note, _status
        dnp = {"name": "A", "team": "TEN", "practice": {"status": "DNP", "injury": "Hamstring", "rest": False,
                                                        "trail": ["DNP"], "flag": True}}
        rest = {"name": "B", "team": "TEN", "practice": {"status": "DNP", "injury": "Not injury related - resting player",
                                                         "rest": True, "trail": ["DNP"], "flag": False}}
        full = {"name": "C", "team": "GB", "injury_status": "Questionable",
                "practice": {"status": "Full", "injury": "", "rest": False, "trail": ["Full"], "flag": False}}
        self.assertIn(">DNP<", _status(dnp))
        self.assertIn(">Rest<", _status(rest))
        self.assertIn(">Full<", _status(full))
        self.assertNotIn(">Full<", _status({**full, "injury_status": None}))   # healthy + full: nothing to say
        note = _practice_note({"lineup": [{"slot": "RB", "player": dnp}, {"slot": "RB", "player": rest}]})
        self.assertIn("Did not practice (hamstring)", note)
        self.assertNotIn(">B<", note)
        self.assertEqual(_practice_note({"lineup": [{"slot": "RB", "player": rest}]}), "")

    def test_player_page_practice_snaps_and_detail(self):
        from sitstart.usage_page import render_player
        card = {"player_id": "1", "name": "A", "position": "RB", "team": "TEN", "opponent": "vs WAS",
                "snaps": {"last": 96, "avg": 82, "trend": 11, "recent": [[12, 96], [11, 80], [10, 72], [8, 82]]},
                "practice": {"status": "Limited", "injury": "Ankle", "rest": False, "trail": ["Limited"], "flag": False}}
        games = [{"week": w, "team": "TEN", "opp": "JAX", "xfp": 12.0, "pts": 10.0, "tgt": 2, "tgt_share": 10,
                  "ay_share": 5, "car": 18, "car_share": 70, "att": 0, "rec": 2, "td": 0, "xtd": 0.4} for w in (9, 10, 11, 12)]
        prof = {"games": games, "season": {"games": 4, "xfp": 12.0, "pts": 10.0, "td": 0, "xtd": 1.6},
                "snaps": {"12": 96, "11": 80}}
        adv = {"players": {"1": {"rz_share": 42, "rz_car": 35, "rz_tgt": 0, "gl_car": 11, "gl_share": 79}},
               "defense_pressure": {}, "avg": {}}
        html = render_player(card, prof, 13, None, "starting", adv, "START")
        self.assertIn("Limited in practice (ankle)", html)
        dnp = render_player({**card, "practice": {**card["practice"], "status": "DNP"}}, prof, 13, None, "x", adv, "START")
        self.assertIn("Didn&#x27;t practice", dnp)
        self.assertIn("and 96% of snaps", html)
        self.assertIn(">SNAP<", html)
        self.assertIn("RB detail", html)
        self.assertIn("Goal-line carries", html)
        self.assertIn('Workload <span class="ftag" style="background:var(--good)">Heavy', html)   # 70% of carries


class MatchupRankTests(unittest.TestCase):
    def test_points_allowed_ranks_like_sleeper(self):
        from sitstart.advstats import matchup_rank, points_allowed
        head = "game_id,posteam,week,position,player_id,rush_yards_gained\n"
        rows = ["2026_01_AAA_BBB,AAA,1,RB,p1,100", "2026_01_AAA_BBB,BBB,1,RB,p2,40",
                "2026_02_CCC_AAA,CCC,2,RB,p3,70", "2026_02_CCC_AAA,AAA,2,RB,p1,50",
                "2026_03_AAA_BBB,AAA,3,RB,p1,999"]   # week 3 is in the future: ignored
        al = points_allowed(head + "\n".join(rows) + "\n", {"rush_yd": 0.1}, 2)
        # allowed per game: BBB 10.0, AAA (4.0 + 7.0)/2 = 5.5, CCC 5.0 -> fewest first
        self.assertEqual(al["RB"]["CCC"], [5.0, 1])
        self.assertEqual(al["RB"]["AAA"], [5.5, 2])
        self.assertEqual(al["RB"]["BBB"], [10.0, 3])
        m = matchup_rank({"position": "RB", "opponent": "@ BBB"}, al)
        self.assertEqual((m["opp"], m["rank"], m["of"], m["tier"]), ("BBB", 3, 3, "bad"))
        self.assertIsNone(matchup_rank({"position": "RB", "opponent": "vs ZZZ"}, al))

    def test_tiers_and_render(self):
        from sitstart.page import matchup_html
        card = {"team": "GB", "opponent": "@ NO", "dvp": {"opp": "NO", "rank": 30, "of": 32, "ppg": 24.2,
                                                         "avg": 20.1, "tier": "good", "pos": "RB"}}
        html = matchup_html(card)
        self.assertIn('class="mu good"', html)
        self.assertIn("@ NO (30th)", html)
        self.assertEqual(matchup_html({"team": "GB", "opponent": "@ NO"}), "GB @ NO")
        self.assertIn("(22nd)", matchup_html({**card, "dvp": {**card["dvp"], "rank": 22}}))


class ScheduleFallbackTests(unittest.TestCase):
    CSV = ("game_id,season,game_type,week,gameday,weekday,gametime,away_team,home_team,spread_line,total_line,roof,stadium_id\n"
           "2026_13_KC_LA,2026,REG,13,2026-12-03,Thursday,20:15,KC,LA,-1.5,47.5,dome,LAX01\n"
           "2026_13_DET_ATL,2026,REG,13,2026-12-06,Sunday,13:00,DET,ATL,3.5,50.5,retractable,ATL97\n"
           "2025_13_DET_ATL,2025,REG,13,2025-11-30,Sunday,13:00,DET,ATL,3.5,50.5,retractable,ATL97\n")

    def test_uses_repo_backup_when_downloads_fail(self):
        from sitstart import schedule as sch
        with tempfile.TemporaryDirectory() as d:
            backup = Path(d) / "data" / "schedule_2026.csv"
            with mock.patch.object(sch, "_download", return_value=self.CSV.encode()):
                s = sch.load_schedule(2026, 13, cache_dir=Path(d) / "c1", backup=backup)
            self.assertEqual(s.source, "live")
            self.assertNotIn("2025_13", backup.read_text())          # backup keeps this season only
            with mock.patch.object(sch, "_download", side_effect=OSError("HTTP Error 404")):
                s = sch.load_schedule(2026, 13, cache_dir=Path(d) / "c2", backup=backup)
            self.assertEqual(s.source, "backup")
            self.assertTrue(s.is_locked("KC", datetime(2026, 12, 6, 17, 51, tzinfo=timezone.utc)))
            with mock.patch.object(sch, "_download", side_effect=OSError("HTTP Error 404")):
                with self.assertRaises(OSError):
                    sch.load_schedule(2026, 13, cache_dir=Path(d) / "c3", backup=Path(d) / "missing.csv")

    def test_download_tries_mirror(self):
        from sitstart import schedule as sch
        calls = []

        class Resp:
            def __init__(self, body): self.body = body
            def read(self): return self.body
            def __enter__(self): return self
            def __exit__(self, *a): return False

        def fake(req, timeout=60):
            calls.append(req.full_url)
            if "releases" in req.full_url:
                raise OSError("HTTP Error 404")
            return Resp(self.CSV.encode())
        with mock.patch.object(sch.urllib.request, "urlopen", side_effect=fake):
            raw = sch._download((sch.GAMES_URL,) + sch.FALLBACK_URLS, wait=0)
        self.assertTrue(raw.startswith(b"game_id"))
        self.assertEqual(len(calls), 3)    # release twice, then the mirror

    def test_no_schedule_withholds_changes(self):
        from sitstart.page import _verdict, render_today
        sug = {"actionable": False, "blocked": "schedule", "start": [], "sit": [], "slot_moves": [], "gain": 1.0,
               "lineup": []}
        self.assertIn("No changes recommended", _verdict(sug))


class VegasLineTests(unittest.TestCase):
    def games(self, total_gb=44.5):
        return {"GB": {"game_id": "g1", "home": False, "total_line": total_gb, "spread_line": -6.5,
                       "implied_total": round(total_gb / 2 + 3.25, 1)},
                "NO": {"game_id": "g1", "home": True, "total_line": total_gb, "spread_line": -6.5,
                       "implied_total": round(total_gb / 2 - 3.25, 1)},
                "DET": {"game_id": "g2", "home": False, "total_line": 50.5, "spread_line": -3.5, "implied_total": 27.0},
                "ATL": {"game_id": "g2", "home": True, "total_line": 50.5, "spread_line": -3.5, "implied_total": 23.5}}

    def test_first_line_kept_and_moves_flagged(self):
        from sitstart.lines import describe, track
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "lines.json"
            track(path, 2026, 13, self.games(48.0), datetime(2026, 12, 2, 18, tzinfo=timezone.utc))
            v = track(path, 2026, 13, self.games(44.5), datetime(2026, 12, 6, 17, tzinfo=timezone.utc))
            self.assertEqual(v["GB"]["first_total"], 48.0)
            self.assertEqual(v["GB"]["move_total"], -3.5)
            self.assertTrue(v["GB"]["flag"])
            self.assertFalse(v["DET"]["flag"])
            self.assertEqual(v["GB"]["margin"], 6.5)          # road favorite
            self.assertEqual(v["DET"]["rank"], 1)
            self.assertEqual(v["NO"]["tier"], "bad")
            self.assertIn("favored by 6.5", describe("GB", v["GB"]))
            self.assertIn("Line moved since Wed: total down 3.5 (was 48)", describe("GB", v["GB"]))
            v = track(path, 2026, 14, self.games(44.5))        # new week starts fresh
            self.assertFalse(v["GB"]["flag"])

    def test_row_chip(self):
        from sitstart.page import vegas_html
        card = {"team": "GB", "vegas": {"implied": 25.5, "total": 44.5, "margin": 6.5, "rank": 7, "of": 28,
                                        "tier": "good", "flag": True, "move_total": -3.5, "move_implied": -1.7,
                                        "first_total": 48.0, "first_implied": 27.2, "first_seen": "2026-12-02T18:00+00:00"}}
        html = vegas_html(card)
        self.assertIn('Vegas <b class="good">25.5', html)
        self.assertIn("&#9660;3.5", html)
        self.assertEqual(vegas_html({"team": "GB"}), "")


class SwapPairingTests(unittest.TestCase):
    def test_swaps_pair_by_position(self):
        from sitstart.optimizer import _pair
        ins = [{"name": "Kelce", "position": "TE"}, {"name": "Warren", "position": "RB"}]
        outs = [{"name": "LaPorta", "position": "TE"}, {"name": "Jacobs", "position": "RB"}]
        self.assertEqual([o["name"] for o in _pair(ins, outs)], ["LaPorta", "Jacobs"])
        ins2 = [{"name": "Warren", "position": "RB"}, {"name": "Kelce", "position": "TE"}]
        self.assertEqual([o["name"] for o in _pair(ins2, outs)], ["Jacobs", "LaPorta"])
        # no same-position match: weakest remaining (outs come sorted weakest first)
        self.assertEqual([o["name"] for o in _pair([{"name": "X", "position": "WR"}], outs)], ["LaPorta", "Jacobs"])


class GateTests(unittest.TestCase):
    SCHED = ("game_id,season,game_type,week,gameday,weekday,gametime,away_team,home_team\n"
             "2026_14_A_B,2026,REG,14,2026-12-13,Sunday,13:00,A,B\n"
             "2026_14_C_D,2026,REG,14,2026-12-13,Sunday,16:25,C,D\n"
             "2026_14_E_F,2026,REG,14,2026-12-13,Sunday,20:20,E,F\n")

    def at(self, h, m, day=13):
        return datetime(2026, 12, day, h, m, tzinfo=timezone.utc)

    def test_runs_after_each_slots_inactives_once(self):
        from sitstart.gate import decide, kickoffs
        now = self.at(16, 46)
        ks = kickoffs(self.SCHED, now)
        self.assertEqual(len(ks), 3)
        self.assertFalse(decide(ks, self.at(15, 0), self.at(16, 35))[0])    # 85 min out: Sleeper doesn't show them yet
        self.assertTrue(decide(ks, self.at(16, 33), now)[0])                # 74 min out; a run at 87 min doesn't count
        self.assertFalse(decide(ks, self.at(16, 46), self.at(17, 10))[0])   # had this window's run
        self.assertTrue(decide(ks, self.at(16, 46), self.at(17, 21))[0])    # 39 min out: last injury check
        self.assertFalse(decide(ks, self.at(17, 21), self.at(17, 45))[0])   # had both
        self.assertTrue(decide(ks, self.at(19, 40), self.at(20, 12))[0])    # 1:25p PT slot, between live refreshes

    def test_live_every_half_hour_and_after_finals(self):
        from sitstart.gate import decide, kickoffs
        ks = kickoffs(self.SCHED, self.at(18, 0))
        self.assertTrue(decide(ks, self.at(18, 30), self.at(19, 0))[0])
        self.assertFalse(decide(ks, self.at(18, 50), self.at(19, 0))[0])
        self.assertFalse(decide(ks, self.at(9, 0), self.at(12, 0))[0])      # Sunday morning: fixed crons cover it
        late = datetime(2026, 12, 14, 5, 10, tzinfo=timezone.utc)          # after the night game
        self.assertTrue(decide(kickoffs(self.SCHED, late), datetime(2026, 12, 14, 4, 50, tzinfo=timezone.utc), late)[0])

    def test_main_prints_output_line(self):
        from sitstart import gate
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "schedule_2026.csv").write_text(self.SCHED)
            (Path(d) / "sleeper_latest.json").write_text(json.dumps({"generated_at": "2026-12-13T15:00:00+00:00"}))
            buf = io.StringIO()
            with mock.patch("sys.stdout", buf):
                gate.main(d, self.at(16, 46))
            self.assertEqual(buf.getvalue().strip(), "run=true")


class LiveScoringTests(unittest.TestCase):
    def test_attach_live_and_totals(self):
        from sitstart.page import team_live, win_prob
        from sitstart.sleeper import attach_live
        now = datetime(2026, 12, 13, 19, 37, tzinfo=timezone.utc)
        rows = [{"slot": "QB", "player": {"player_id": "1", "locked": True, "score": 20.0,
                                          "kickoff_utc": "2026-12-13T18:00:00+00:00"}},          # 97 min in: half left
                {"slot": "RB", "player": {"player_id": "2", "locked": True, "score": 12.0,
                                          "kickoff_utc": "2026-12-11T01:15:00+00:00"}},          # Thursday: final
                {"slot": "WR", "player": {"player_id": "3", "locked": False, "score": 14.0,
                                          "kickoff_utc": "2026-12-14T01:20:00+00:00"}}]
        attach_live(rows, {"1": 11.5, "2": 18.2}, now)
        self.assertEqual(rows[0]["player"]["live"], {"pts": 11.5, "final": False, "left": 10.1})
        self.assertEqual(rows[1]["player"]["live"]["left"], 0.0)
        self.assertNotIn("live", rows[2]["player"])
        t = team_live(rows)
        self.assertAlmostEqual(t["proj"], 11.5 + 10.1 + 18.2 + 14.0)
        self.assertTrue(t["started"])
        self.assertFalse(t["final"])
        done = {"proj": 120, "left": 0, "full": 1, "started": True, "final": True}
        self.assertEqual(win_prob(done, {**done, "proj": 110}), 1.0)
        self.assertAlmostEqual(win_prob({"proj": 100, "left": 100, "full": 100}, {"proj": 100, "left": 100, "full": 100}), 0.5)

    def test_scoreboard_live_and_final(self):
        from sitstart.page import _scoreboard
        def lineup(pts, final):
            return [{"slot": "QB", "player": {"name": "x", "score": 20.0, "live": {"pts": pts, "final": final, "left": 0 if final else 5.0}}}]
        snap = {"me": {"team_name": "Me"}, "lineup": lineup(30.0, False),
                "opponent": {"team_name": "Them", "lineup": lineup(20.0, False)}}
        html = _scoreboard(snap)
        self.assertIn("live ·", html)
        self.assertIn("proj 35.0", html)
        snap = {"me": {"team_name": "Me"}, "lineup": lineup(30.0, True),
                "opponent": {"team_name": "Them", "lineup": lineup(20.0, True)}}
        self.assertIn("Won", _scoreboard(snap))


class BracketTests(unittest.TestCase):
    BRACKET = [
        {"r": 1, "m": 1, "t1": 3, "t2": 6, "w": None, "l": None},
        {"r": 1, "m": 2, "t1": 4, "t2": 5, "w": None, "l": None},
        {"r": 2, "m": 3, "t1": 1, "t2": None, "t2_from": {"w": 2}},
        {"r": 2, "m": 4, "t1": 2, "t2": None, "t2_from": {"w": 1}},
        {"r": 2, "m": 5, "t1": None, "t2": None, "t1_from": {"l": 1}, "t2_from": {"l": 2}, "p": 5},
        {"r": 3, "m": 6, "t1": None, "t2": None, "t1_from": {"w": 3}, "t2_from": {"w": 4}, "p": 1},
        {"r": 3, "m": 7, "t1": None, "t2": None, "t1_from": {"l": 3}, "t2_from": {"l": 4}, "p": 3},
    ]
    ROSTERS = [{"roster_id": rid, "settings": {"wins": w, "fpts": 1500 - rid}}
               for rid, w in ((1, 22), (2, 21), (3, 19), (4, 18), (5, 18), (6, 17), (7, 10), (8, 9))]
    NAMES = {i: f"T{i}" for i in range(1, 9)}

    def test_round_one_path(self):
        from sitstart.bracket import build
        b = build(self.BRACKET, self.ROSTERS, self.NAMES, 4, 15, 15, 6)
        self.assertEqual((b["status"], b["round_name"], b["my_seed"]), ("playing", "Quarterfinal", 4))
        self.assertEqual(b["opponent"]["name"], "T5")
        self.assertEqual(b["if_win"]["opponent"]["name"], "T1")
        self.assertEqual(b["if_win"]["round_name"], "Semifinal")
        self.assertEqual(b["if_lose"]["round_name"], "5th-place game")

    def test_bye_and_elimination_and_title(self):
        from sitstart.bracket import build
        b = build(self.BRACKET, self.ROSTERS, self.NAMES, 1, 15, 15, 6)
        self.assertEqual(b["status"], "bye")
        self.assertEqual(b["next"]["opponent"]["name"], "Winner of T4 (4) vs T5 (5)")
        played = [dict(m) for m in self.BRACKET]
        played[1].update(w=5, l=4)
        played[4].update(t2=4)
        b = build(played, self.ROSTERS, self.NAMES, 4, 16, 15, 6)
        self.assertEqual(b["status"], "consolation")
        self.assertIsNone(build([], self.ROSTERS, self.NAMES, 4, 15, 15, 6).get("bracket"))
        self.assertEqual(build(played, self.ROSTERS, self.NAMES, 8, 15, 15, 6)["status"], "out")
        title = [dict(m) for m in self.BRACKET]
        title[5].update(t1=1, t2=2, w=1, l=2)
        self.assertEqual(build(title, self.ROSTERS, self.NAMES, 1, 17, 15, 6)["status"], "champion")

    def test_card_renders(self):
        from sitstart.bracket import build
        from sitstart.page import _bracket_card
        b = build(self.BRACKET, self.ROSTERS, self.NAMES, 4, 15, 15, 6)
        snap = {"lineup": [{"player": {"score": 120.0}}], "opponent": {"lineup": [{"player": {"score": 110.0}}]}}
        html = _bracket_card(b, snap)
        self.assertIn("Quarterfinal vs T5 (5)", html)
        self.assertIn("to win, 120&ndash;110 projected", html)
        self.assertIn("Win: semifinal vs T1 (1) in Week 16", html)
        self.assertIn("Lose: 5th-place game in Week 16", html)


class DataCheckTests(unittest.TestCase):
    def test_card(self):
        from sitstart.page import _data_check
        self.assertEqual(_data_check({"data_status": {}}), "")
        html = _data_check({"data_status": {"warnings": [{"source": "Weather", "detail": "x"}]}})
        self.assertIn("1 source didn't load", html)
        self.assertIn("weather flags may be incomplete", html)
        html = _data_check({"data_status": {"warnings": [{"source": "Schedule", "detail": "x"}]}})
        self.assertIn("Lineup advice is affected", html)

    def test_warn_dedupes(self):
        from sitstart import __main__ as m
        m.WARNINGS.clear()
        with mock.patch("sys.stderr", io.StringIO()):
            m.warn("Weather", "a")
            m.warn("Weather", "b")
        self.assertEqual(len(m.WARNINGS), 1)
        m.WARNINGS.clear()


class KeeperTests(unittest.TestCase):
    SCHED = GateTests.SCHED

    def test_games_near_and_start(self):
        from sitstart import keeper
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "schedule_2026.csv").write_text(self.SCHED)
            kicks = keeper.all_kickoffs(Path(d))
            self.assertEqual(len(kicks), 3)
            self.assertTrue(keeper.games_near(kicks, datetime(2026, 12, 11, 20, tzinfo=timezone.utc)))   # 41h before
            # Thursday night game's window closes ~07:00 UTC Fri; Sunday 18:00 UTC is 59h later: stay up
            self.assertTrue(keeper.games_near(kicks, datetime(2026, 12, 11, 7, tzinfo=timezone.utc)))
            # Monday night -> Thursday (66h) rests
            self.assertFalse(keeper.games_near(kicks, datetime(2026, 12, 10, 3, tzinfo=timezone.utc)))
            self.assertFalse(keeper.games_near(kicks, datetime(2026, 12, 9, 12, tzinfo=timezone.utc)))
            self.assertFalse(keeper.games_near(kicks, datetime(2026, 12, 14, 12, tzinfo=timezone.utc)))  # all over
            with mock.patch.object(keeper, "keeper_running", return_value=False), \
                    mock.patch.object(keeper, "gh") as gh:
                self.assertEqual(keeper.start(Path(d), datetime(2026, 12, 13, 10, tzinfo=timezone.utc)), "keeper started")
                gh.assert_called_once()
            with mock.patch.object(keeper, "keeper_running", return_value=True), mock.patch.object(keeper, "gh") as gh:
                self.assertEqual(keeper.start(Path(d), datetime(2026, 12, 13, 10, tzinfo=timezone.utc)), "keeper already up")
                gh.assert_not_called()

    def test_last_refresh_skips_failures(self):
        from sitstart import keeper
        runs = [{"created_at": "2026-12-13T17:00:00Z", "status": "completed", "conclusion": "failure"},
                {"created_at": "2026-12-13T16:40:00Z", "status": "completed", "conclusion": "success"}]
        with mock.patch.object(keeper, "gh", return_value=json.dumps(runs)):
            last, busy = keeper.last_refresh()
        self.assertEqual(last, datetime(2026, 12, 13, 16, 40, tzinfo=timezone.utc))
        self.assertFalse(busy)


class ProductionLogTests(unittest.TestCase):
    def test_weekly_detail_from_pbp_and_pfr(self):
        from sitstart.advstats import weekly_detail
        head = ("season_type,week,yardline_100,rush_attempt,qb_scramble,two_point_attempt,rusher_player_id,"
                "receiver_player_id,complete_pass,yards_after_catch,air_yards\n")
        plays = ["REG,3,4,1,0,0,G1,,0,,", "REG,3,15,1,0,0,G1,,0,,", "REG,3,40,1,0,0,G1,,0,,",
                 "REG,3,15,1,1,0,G1,,0,,",                        # scramble: not a carry
                 "REG,3,30,0,0,0,,G2,1,7,12", "REG,3,18,0,0,0,,G2,0,,25", "REG,3,2,1,0,1,G1,,0,,"]  # 2-pt ignored
        pfr = "game_type,week,pfr_player_id,carries,rushing_yards_after_contact\nREG,3,P1,12,30\n"
        d = weekly_detail(head + "\n".join(plays) + "\n", pfr, {"G1": "1", "G2": "2"}, {"P1": "1"}, {"1", "2"})
        self.assertEqual((d["1"]["3"]["rz_car"], d["1"]["3"]["gl_car"]), (2, 1))
        self.assertEqual((d["1"]["3"]["yaco"], d["1"]["3"]["yaco_car"]), (30.0, 12.0))
        self.assertEqual((d["2"]["3"]["yac"], d["2"]["3"]["rz_tgt"], d["2"]["3"]["ay"]), (7, 1, 37))

    def test_tables_by_position(self):
        from sitstart.usage_page import _production
        g = {"week": 3, "opp": "NE", "att": 30, "cmp": 20, "pass_yd": 240, "pass_td": 2, "int": 1, "rush_yd": 15,
             "car": 12, "rec": 4, "rec_yd": 60, "tgt": 6}
        qb = _production("QB", [g], {})
        self.assertIn(">67%<", qb)
        self.assertIn(">8.0<", qb)
        self.assertIn(">2-1<", qb)
        rb = _production("RB", [g], {"3": {"rz_car": 3, "gl_car": 1, "yaco": 30.0, "yaco_car": 12.0, "yac": 0}})
        self.assertIn(">1.2<", rb)          # 15 / 12 per carry
        self.assertIn(">2.5<", rb)          # 30 after contact / 12
        self.assertIn(">3 (1)<", rb)
        self.assertIn(">15<", rb.split("SZN")[1])   # receiving yards... season line shows rushing 15 and rec 60
        self.assertIn(">60<", rb)
        wr = _production("WR", [g], {"3": {"yac": 22, "rz_car": 0, "gl_car": 0, "ay": 57, "tgt_ay": 6, "rz_tgt": 2}})
        self.assertIn(">15.0<", wr)         # 60 / 4
        self.assertIn(">5.5<", wr)          # 22 / 4
        self.assertIn(">9.5<", wr)          # 57 air yards / 6 targets
        self.assertIn(">2<", wr)
        self.assertIn("SZN", wr)
        self.assertEqual(_production("WR", [], {}), "")


class OppShareTests(unittest.TestCase):
    def test_opportunity_share_and_rb_columns(self):
        from sitstart.stats import usage_profiles
        from sitstart.usage_page import _log
        csv_text = ("game_id,posteam,week,position,player_id,rush_attempt,rec_attempt,rec_air_yards\n"
                    "2026_03_AAA_BBB,AAA,3,RB,g1,15,5,10\n2026_03_AAA_BBB,AAA,3,WR,g2,0,15,100\n"
                    "2026_03_AAA_BBB,AAA,3,RB,g3,5,0,0\n")
        u = usage_profiles(csv_text, {}, {"g1": "1"}, {"1"})
        g = u["1"]["games"][0]
        self.assertEqual((g["car_share"], g["tgt_share"], g["opp_share"]), (75, 25, 50))   # 20 of 40
        html = _log("RB", u["1"]["games"], {"3": 70})
        self.assertIn(">TGT %<", html)
        self.assertNotIn(">OPP %<", html)


class ScoutingReportTests(unittest.TestCase):
    def games(self, **kw):
        base = {"opp": "NE", "pts": 15.0, "att": 30, "cmp": 20, "pass_yd": 230, "pass_td": 2, "int": 1, "car": 3,
                "rush_yd": 20, "tgt": 0, "rec": 0, "rec_yd": 0, "td": 2, "car_share": None, "tgt_share": None, "ay_share": None}
        return [{**base, "week": w, **kw} for w in (1, 2, 3, 4)]

    def test_qb_volume_counts_runs_and_verdict_skips_health(self):
        from sitstart.usage_page import findings, verdict
        f = findings("QB", {"team": "BUF"}, self.games(att=26, car=8), {}, {}, None, {"QB": {"ypa": 7.2}})
        work = next(x for x in f if x["key"] == "work")
        self.assertEqual(work["tag"], "Normal")                     # 26 throws + 8 runs = 34 plays
        label, cls, reason = verdict({}, "START", f)
        self.assertEqual(label, "START")
        self.assertNotIn("health", reason)
        self.assertEqual(verdict({"bye": True}, "START", f)[0], "BYE")
        self.assertEqual(verdict({"live": {"pts": 12.3, "final": True, "left": 0}}, "START", f)[2], "Scored 12.3.")

    def test_matchup_weighs_vegas_against_defense(self):
        from sitstart.usage_page import findings
        m = lambda pos, vg, dv: next(x for x in findings(pos, {"team": "T", "vegas": vg, "dvp": dv}, [], {}, {}, None, None)
                                     if x["key"] == "match")["tag"]
        vg = lambda tier, margin=0: {"implied": 24, "total": 47, "margin": margin, "rank": 5, "of": 30, "tier": tier}
        dv = lambda rank: {"opp": "X", "rank": rank, "of": 32, "ppg": 20, "avg": 20, "tier": "ok", "pos": "QB"}
        self.assertEqual(m("QB", vg("good"), dv(5)), "Mixed")          # great Vegas total, tough defense
        self.assertEqual(m("QB", vg("good"), dv(15)), "Favorable")
        self.assertEqual(m("RB", vg("mid", -10), dv(15)), "Game script risk")
        self.assertEqual(m("WR", vg("bad"), dv(4)), "Tough")
        self.assertEqual(m("WR", vg("mid"), dv(15)), "Neutral")

    def test_trends_collapsed_by_default_with_one_card_per_game(self):
        from sitstart.usage_page import trends_section
        html = trends_section("QB", self.games(), {}, {}, 5, "")
        self.assertIn('<details class="trends" id="trends">', html)
        self.assertEqual(html.count('class="card game"'), 4)
        self.assertEqual(html.count(" hidden>"), 3)                 # only the latest game shows
        self.assertEqual(html.count('class="mc"'), 8)

    def test_full_practice_after_rest_day_is_not_rest(self):
        from sitstart.advstats import parse_practice
        csv_text = ("season,game_type,team,week,gsis_id,position,full_name,report_primary_injury,report_status,"
                    "practice_primary_injury,practice_status\n"
                    "2026,REG,TEN,14,G1,RB,A,,,Not injury related - resting player,Full Participation in Practice\n")
        p = parse_practice(csv_text, 14, {"G1": "1"})["1"]
        self.assertEqual((p["status"], p["rest"], p["injury"]), ("Full", False, ""))


class AsstGmDesignTests(unittest.TestCase):
    def test_path_card_and_seeds(self):
        from sitstart.bracket import build
        from sitstart.page import _path_card, _scoreboard
        b = build(BracketTests.BRACKET, BracketTests.ROSTERS, BracketTests.NAMES, 4, 15, 15, 6)
        html = _path_card(b)
        self.assertIn("QF · Wk 15", html)
        self.assertIn("T5 (5)", html)
        self.assertIn("SF · Wk 16", html)
        self.assertIn("T1 (1)", html)
        self.assertIn("play for 5th in Week 16", html)
        snap = {"me": {"team_name": "Me"}, "lineup": [{"player": {"score": 120.0}}],
                "opponent": {"team_name": "Them", "lineup": [{"player": {"score": 110.0}}]}}
        sb = _scoreboard(snap, b)
        self.assertIn("Me <i>(4)</i>", sb)
        self.assertIn("Them <i>(5)</i>", sb)
        self.assertIn("to win", sb)

    def test_grade_card_and_rows(self):
        from sitstart.page import _grade_card, _row
        html = _grade_card([{"week": 14, "you": 158.8, "app": 174.9, "best": 186.1}])
        self.assertIn("Following Asst GM would have added 16.1 points", html)
        row = _row("FLX", {"name": "Tony Pollard", "team": "TEN", "position": "RB", "score": 16.8, "proj_pts": 17.1,
                           "expert_pts": 16.4, "opponent": "vs IND", "injury_status": "Questionable"})
        self.assertIn('class="pos p-FLX">FLX', row)
        self.assertIn("17.1 · 16.4", row)
        self.assertIn('title="Questionable">Q<', row)
        self.assertNotIn(">RB<", row)

    def test_trades_show_three_then_all(self):
        from sitstart.trades_page import _target_items
        t = {"name": "X", "pos": "RB", "age": 24, "nfl_team": "TB", "owner": "WR U", "owner_label": "rebuilder",
             "value": 4000, "gain": 3000, "why": "WR U is rebuilding", "replaces": ["Saquon Barkley"], "ppg": 17.0,
             "replaces_ppg": [8.9], "offer": {"ratio": 1.1, "assets": [{"label": "Sam LaPorta", "value": 3000}]}}
        html = _target_items([dict(t, name=f"P{i}") for i in range(5)])
        self.assertEqual(html.count(" hidden>"), 2)
        self.assertIn("Replaces Saquon Barkley, 8.9 pts/game.", html)
        self.assertIn('<span class="oc">Sam LaPorta</span>', html)

    def test_manifest_renamed_and_font_shipped(self):
        from sitstart.pwa import MANIFEST, write_static
        self.assertEqual(MANIFEST["short_name"], "Asst GM")
        with tempfile.TemporaryDirectory() as d:
            write_static(d)
            self.assertTrue((Path(d) / "fonts" / "barlow-latin-600-normal.woff2").exists())
            self.assertTrue((Path(d) / "fonts" / "OFL.txt").exists())


class AdviceTests(unittest.TestCase):
    def card(self, pid, pos, pts, locked=False, sl=None):
        return {"player_id": pid, "name": pid, "position": pos, "fantasy_positions": [pos], "team": "X", "score": pts,
                "proj_pts": sl if sl is not None else pts, "locked": locked}

    def snap(self, lineup, bench, t, loaded=True):
        return {"season": "2026", "week": 16, "generated_at": t, "suggestion": {"actionable": False},
                "data_status": {"schedule_loaded": loaded}, "bench": bench,
                "lineup": [{"slot": s, "player": c, "locked": bool(c.get("locked"))} for s, c in lineup]}

    def test_thursday_advice_counts_after_he_locks(self):
        from sitstart.advice import step
        from sitstart.grades import grade_week
        te1, te2 = self.card("A", "TE", 9.0), self.card("B", "TE", 10.0, sl=8.0)
        st = step(None, self.snap([("TE", te1)], [te2], "2026-12-24T20:00"))
        self.assertEqual((st["app"], st["sleeper"]), (["B"], ["A"]))
        # B played Thursday; you kept A, who now projects higher. The app's lineup still has B in it.
        a, b = self.card("A", "TE", 12.0), self.card("B", "TE", 10.0, locked=True)
        sunday = self.snap([("TE", a)], [b], "2026-12-27T17:00")
        st = step(st, sunday)
        self.assertEqual((st["app"], st["sleeper"]), (["B"], ["A"]))
        g = grade_week(sunday, {"starters": ["A"], "players_points": {"A": 3.0, "B": 15.0}}, st)
        self.assertEqual((g["you"], g["app"], g["sleeper"], g["graded"]), (3.0, 15.0, 3.0, "each kickoff"))

    def test_no_schedule_changes_nothing(self):
        from sitstart.advice import step
        self.assertIsNone(step(None, self.snap([("TE", self.card("A", "TE", 1))], [], "t", loaded=False)))

    def test_old_grades_are_redone_once(self):
        from sitstart import advice, grades
        with tempfile.TemporaryDirectory() as d:
            snap = self.snap([("TE", self.card("A", "TE", 9.0))], [self.card("B", "TE", 8.0)], "2026-12-27T17:00")
            (Path(d) / "sleeper_2026_wk16.json").write_text(json.dumps(snap))
            grades.save(d, [{"week": 16, "source": "live", "you": 3.0, "app": 3.0, "sleeper": 3.0, "stats": None, "best": 15.0}])
            calls = []
            def get(p):
                calls.append(p)
                return [{"roster_id": 8, "starters": ["A"], "players_points": {"A": 3.0, "B": 15.0}}]
            grades.update(d, "2026", 17, "L", 8, get)
            self.assertEqual(calls, [])                       # nothing tracked: left alone
            advice.path(d, "2026", 16).write_text(json.dumps({"app": ["B"], "sleeper": ["A"], "stats": ["B"]}))
            self.assertEqual(grades.update(d, "2026", 17, "L", 8, get)[0]["app"], 15.0)
            grades.update(d, "2026", 17, "L", 8, get)
            self.assertEqual(len(calls), 1)


class NextWeekTests(unittest.TestCase):
    def rows(self, *cards):
        return [{"slot": "WR", "flag": None, "locked": bool(live),
                 "player": {"player_id": n, "name": n, "position": "WR", "team": "X", "score": 10.0, "proj_pts": 10.0,
                            "live": live}} for n, live in cards]

    def snap(self, mine, theirs, week=15):
        return {"week": week, "me": {"team_name": "Me"}, "lineup": self.rows(*mine), "bench": [],
                "opponent": {"team_name": "Them", "lineup": self.rows(*theirs)}}

    F = staticmethod(lambda p: {"pts": p, "final": True, "left": 0.0})

    def bracket(self):
        from sitstart.bracket import build
        return build(BracketTests.BRACKET, BracketTests.ROSTERS, BracketTests.NAMES, 4, 15, 15, 6)

    def test_decided_only_when_the_trailing_team_is_done(self):
        from sitstart.nextweek import outcome
        won = self.snap([("a", self.F(30.0)), ("kelce", None)], [("x", self.F(20.0))])
        self.assertEqual(outcome(won, playoffs=True), "won")
        self.assertIsNone(outcome(won))                                   # regular season: wait for your last starter
        self.assertIsNone(outcome(self.snap([("a", self.F(22.0)), ("b", None)], [("x", self.F(20.0))]), playoffs=True))
        self.assertIsNone(outcome(self.snap([("a", self.F(30.0))], [("x", self.F(5.0)), ("y", None)]), playoffs=True))
        self.assertEqual(outcome(self.snap([("a", self.F(5.0))], [("x", self.F(20.0)), ("y", None)]), playoffs=True), "lost")
        self.assertIsNone(outcome(self.snap([("a", None)], [("x", None)]), playoffs=True))

    def test_plan_follows_the_bracket(self):
        from sitstart.nextweek import plan
        won = self.snap([("a", self.F(30.0))], [("x", self.F(20.0))])
        p = plan(won, self.bracket())
        self.assertEqual((p["week"], p["result"], p["round_name"], p["opponent"]["name"]), (16, "won", "Semifinal", "T1"))
        lost = plan(self.snap([("a", self.F(3.0))], [("x", self.F(20.0))]), self.bracket())
        self.assertEqual((lost["result"], lost["round_name"], lost["opponent"]), ("lost", "5th-place game", None))
        self.assertIsNone(plan(won, {**self.bracket(), "status": "eliminated"}))
        self.assertIsNone(plan(won, {**self.bracket(), "if_win": None}))     # won the title: no next week

    def test_pages_switch_to_next_week(self):
        from sitstart.nextweek import plan
        from sitstart.page import render, render_next, render_today
        now, br = self.snap([("a", self.F(30.0)), ("kelce", None)], [("x", self.F(20.0))]), self.bracket()
        p = plan(now, br)
        nxt = self.snap([("a", None)], [("z", None)], week=16)
        nxt["data_status"] = {"plan": p}
        nxt["suggestion"] = {"actionable": False, "start": [], "sit": []}
        today = render_today({**now, "suggestion": nxt["suggestion"]}, None, None, br, nxt)
        for t in ("Win locked up", "Next · Semifinal · Week 16", "You&#x27;re in the semifinal", 'href="next.html"'):
            self.assertIn(t.replace("&#x27;", "'"), today)
        self.assertNotIn("Lose this week", today)
        lineup = render(now, br, other_week=p)
        self.assertIn('href="next.html"', lineup)
        self.assertIn("How to read this page", lineup)
        page = render_next(nxt, 15)
        self.assertIn("Expert ranks for next week aren't out yet", page)
        self.assertIn('href="lineup.html"', page)
        self.assertNotIn("next.html", render(now, br))

    def test_opponent_from_bracket_gets_their_best_lineup(self):
        routes = {k: v for k, v in ROUTES.items()}
        key = next(k for k in routes if "/matchups/10" in k)
        routes[key] = []
        mine = LeagueTests("test_scoring_summary"); mine.setUp()
        other = next(r["roster_id"] for r in mine.snap.league_rosters if r["roster_id"] != mine.snap.me["roster_id"])
        snap = build_snapshot(FakeClient(routes), "tim", schedule=make_schedule(), now=FRIDAY, opponent_roster_id=other)
        self.assertTrue(snap.opponent["best_guess"])
        self.assertEqual(snap.opponent["roster_id"], other)
        self.assertIsNone(build_snapshot(FakeClient(routes), "tim", schedule=make_schedule(), now=FRIDAY).opponent)

    def test_out_starter_counts_zero_until_he_has_played(self):
        from sitstart.page import team_live
        c = {"player_id": "1", "name": "A", "score": 13.6, "injury_status": "Out"}
        self.assertEqual(team_live([{"player": c}])["proj"], 0.0)
        self.assertEqual(team_live([{"player": {**c, "live": self.F(7.2)}}])["proj"], 7.2)   # hurt during the game


class CloseCallTests(unittest.TestCase):
    THU, SUN = "2026-12-25T01:15:00+00:00", "2026-12-27T18:00:00+00:00"

    def card(self, n, pos, score, ko=None, **k):
        return {"player_id": n, "name": f"X {n}", "position": pos, "fantasy_positions": [pos], "team": "AAA", "score": score,
                "proj_pts": score, "kickoff_utc": ko or self.SUN, "opponent": "vs BBB", **k}

    def snap(self, bench, lineup=None):
        lineup = lineup or [("RB", self.card("Rb1", "RB", 16)), ("WR", self.card("Wr1", "WR", 15)),
                            ("WR", self.card("Collins", "WR", 11.7, self.THU)), ("TE", self.card("Kelce", "TE", 9.7)),
                            ("FLEX", self.card("Warren", "RB", 11.8)), ("SUPER_FLEX", self.card("Qb", "QB", 23))]
        return {"season": "2026", "week": 16, "generated_at": "2026-12-23T21:00:00+00:00", "me": {"team_name": "Me"},
                "data_status": {"schedule_loaded": True}, "bench": bench,
                "lineup": [{"slot": s, "player": c, "flag": None, "locked": bool(c.get("locked"))} for s, c in lineup],
                "opponent": {"team_name": "Them", "lineup": [{"slot": "QB", "player": self.card("Opp", "QB", 70)}]}}

    def test_groups_target_the_weakest_spots(self):
        from sitstart.closecalls import build
        bench = [self.card("Smith", "WR", 12.2, self.THU), self.card("Monangai", "RB", 8.9), self.card("LaPorta", "TE", 8.7),
                 self.card("Far", "WR", 8.6), self.card("Hurt", "WR", 12.0, injury_status="Out"),
                 self.card("Played", "WR", 12.0, locked=True), self.card("Qb2", "QB", 22)]
        rep = build(self.snap(bench), {})
        self.assertEqual([g["ids"] for g in rep["groups"]],
                         [["Smith", "Warren", "Collins", "Monangai"], ["Kelce", "LaPorta"]])    # Far is 3.1 back; Hurt, Played can't
        g = rep["groups"][0]
        self.assertEqual((g["spots"], g["gain"]), ([2, 4], 0.5))
        self.assertEqual({p for _, p in g["best"]}, {"Smith", "Warren"})
        self.assertEqual(g["locks"][0], [self.THU, ["Smith", "Collins"]])
        P = rep["players"]
        self.assertGreater(P["Smith"]["win"], P["Monangai"]["win"])
        self.assertAlmostEqual(P["Smith"]["win"], P["Warren"]["win"])                # same best pair
        self.assertIn("Far", P)                                                       # can still be added by hand
        self.assertNotIn("Hurt", P)
        self.assertEqual(build({**self.snap(bench), "data_status": {"schedule_loaded": False}}, {})["groups"], [])

    def test_odds_follow_score(self):
        from sitstart.closecalls import odds
        self.assertEqual(odds(12.15), (23, 27))
        self.assertGreater(odds(8)[0], odds(9)[0])
        self.assertLess(odds(8)[1], odds(9)[1])

    def test_signals(self):
        from sitstart.closecalls import signals
        g = lambda w, car, tgt: {"week": w, "car_share": car, "tgt_share": tgt, "pts": 10.0}
        keys = lambda s, side: {x["key"]: x["text"] for x in s[side]}
        rb = signals(self.card("A", "RB", 11.8, expert_pts=14.0, dvp={"opp": "CAR", "rank": 30, "of": 32, "tier": "good", "ppg": 24, "avg": 20},
                               vegas={"tier": "bad", "implied": 19.8, "rank": 25, "of": 32, "margin": -3}),
                     {"games": [g(12, 65, 5), g(13, 64, 5), g(14, 62, 5), g(15, 38, 5)]}, {"new": "N Q", "old": "O Q", "why": None})
        self.assertEqual(keys(rb, "against")["role"], "Losing work: 38% of carries last game, down from 64%")
        self.assertEqual(keys(rb, "against")["vegas"], "AAA projected for 19.8 points, 8th fewest this week")
        self.assertIn("split", keys(rb, "against"))
        self.assertNotIn("qb", keys(rb, "against"))                                  # receivers only
        self.assertEqual(keys(rb, "for")["matchup"], "CAR allows the 3rd-most points to RBs")
        wr = signals(self.card("B", "WR", 12, practice={"status": "Full", "injury": "Glute", "rest": False},
                               weather={"flags": ["Rain"], "wind": 10, "gust": 23, "rain": .13, "snow": 0}),
                     {"games": [g(w, 0, 30) for w in (12, 13, 14, 15)], "snaps": {"14": 80, "15": 55}},
                     {"new": "Tanner McKee", "old": "Joe Milton III", "why": "Doubtful"}, self.THU)
        a = keys(wr, "against")
        self.assertEqual(a["qb"], "New quarterback: McKee expected, Milton doubtful")
        self.assertEqual(a["health"], "Glute injury, full practice")
        self.assertEqual(a["role"], "Losing work: snaps fell from 80% to 55%")
        self.assertIn("weather", a)
        self.assertNotIn("timing", keys(wr, "for"))                                   # hurt: waiting isn't a plus

    def test_qb_change(self):
        from sitstart.closecalls import qb_changes
        ep = ("player_id,position,posteam,week,pass_attempt\n" + "".join(f"m,QB,PHI,{w},25\n" for w in (13, 14, 15))
              + "k,QB,PHI,15,6\n" + "".join(f"s,QB,LA,{w},30\n" for w in (13, 14, 15)))
        q = lambda n, t, o, inj=None: {"position": "QB", "full_name": n, "team": t, "depth_chart_order": o, "injury_status": inj}
        players = {"1": q("Joe Milton III", "PHI", 1, "Doubtful"), "2": q("Tanner McKee", "PHI", 2), "3": q("Matt S", "LAR", 1)}
        out = qb_changes(players, ep, {"m": "1", "k": "2", "s": "3"}, 16)
        self.assertEqual(out, {"PHI": {"new": "Tanner McKee", "old": "Joe Milton III", "why": "Doubtful"}})

    def test_news_file_is_checked(self):
        from sitstart.closecalls import load_news
        now = datetime(2026, 12, 23, 22, tzinfo=timezone.utc)
        it = lambda ts, **k: {"text": "t", "source": "s", "ts": ts, "dir": "down", **k}
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "n.json"
            self.assertEqual(load_news(p, 2026, 16, now), {})
            p.write_text(json.dumps({"season": "2026", "week": 16, "players": {
                "1": [it("2026-12-22T00:00:00+00:00"), it("2026-12-23T00:00:00+00:00")], "2": [it("2026-12-01T00:00:00+00:00")],
                "3": [{"text": "no source", "ts": "2026-12-23T00:00:00+00:00"}], "4": "bad"}}))
            got = load_news(p, 2026, 16, now)
            self.assertEqual((list(got), got["1"][0]["ts"][:10]), (["1"], "2026-12-23"))
            self.assertEqual(load_news(p, 2026, 17, now), {})

    def test_pages(self):
        from sitstart.closecalls import build
        from sitstart.closecalls_page import lineup_link, render_call, render_calls
        news = {"Smith": [{"text": "New <QB>", "source": "Yahoo", "url": "javascript:x", "ts": "2026-12-23T00:00:00+00:00", "dir": "down"}]}
        snap = self.snap([self.card("Smith", "WR", 12.2, self.THU), self.card("Far", "WR", 5)])
        rep = build(snap, {}, {}, news)
        html = render_calls(rep, snap)
        for t in ("3 players for 2 spots", "Smith for Collins", "23% dud", 'href="call-Smith.html"', "New &lt;QB&gt;", "gm.calls.2026.16"):
            self.assertIn(t, html)
        self.assertIn('data-id="Far"', html.split('id="cc-x"')[1])                    # hidden until added
        one = render_call("Smith", rep, snap, {"games": []})
        self.assertIn("Beyond the projection", one)
        self.assertNotIn("javascript:", one)
        self.assertIn("2 close calls: WR and FLX", lineup_link(rep, snap))
        none = build(self.snap([]), {})
        self.assertEqual(lineup_link(none, snap), "")
        self.assertIn("No close calls right now", render_calls(none, self.snap([])))
