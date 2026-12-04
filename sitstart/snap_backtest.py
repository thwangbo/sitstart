"""Does snap share add anything to the stats view's usage number?

For every QB/RB/WR/TE game from Week 5 on (3+ earlier games, usage of 6+ points), predict the
player's actual points from games before that week:

    usage        recency-weighted xFP over his last 4 games (what the stats view uses)
    usage+trend  usage x (last game's snap % / his 4-game average) ^ k
    per-snap     (xFP per snap over his last 4 games) x his last game's snap %

k is fitted on 2024-2025 and tested on 2026. Scored: average miss (points) and, for pairs of
same-position players whose usage numbers are within 3 points (the close start/sit calls),
how often each method picks the one who scored more.

    python -m sitstart.snap_backtest  (reads ep_*.csv, snaps_*.csv, ids.csv from --dir)
"""

from __future__ import annotations

import argparse
import csv
import json
from itertools import combinations
from pathlib import Path

from .stats import EXP_TO_SCORING, POSITIONS, RECENCY_WEIGHTS, _f

HALF_PPR = {"pass_yd": 0.04, "pass_td": 4, "pass_int": -1, "pass_2pt": 2, "rush_yd": 0.1, "rush_td": 6,
            "rush_2pt": 2, "rec": 0.5, "rec_yd": 0.1, "rec_td": 6, "rec_2pt": 2, "fum_lost": -2}


def load(dir_: Path, season: int, gsis_to_pfr: dict[str, str]):
    """{gsis: {week: (pos, xfp, pts, snap%)}}"""
    from .stats import actual_points, expected_points
    snaps = {}
    for r in csv.DictReader(open(dir_ / f"snaps_{season}.csv", encoding="utf-8")):
        if r.get("game_type") == "REG" and _f(r.get("offense_pct")):
            snaps[(r["pfr_player_id"], int(r["week"]))] = 100 * float(r["offense_pct"])
    out: dict[str, dict[int, tuple]] = {}
    for r in csv.DictReader(open(dir_ / f"ep_{season}.csv", encoding="utf-8")):
        if r.get("position") not in POSITIONS or r.get("season_type", "REG") != "REG":
            continue
        wk = int(r["week"])
        s = snaps.get((gsis_to_pfr.get(r["player_id"], ""), wk))
        if s is None:
            continue
        out.setdefault(r["player_id"], {})[wk] = (r["position"], expected_points(r, HALF_PPR),
                                                   actual_points(r, HALF_PPR), s)
    return out


def rows(data: dict, first_week: int = 5):
    """(season, week, pos, usage, snap_ratio, per_snap_pred, actual)"""
    out = []
    for season, players in data.items():
        for pid, games in players.items():
            weeks = sorted(games)
            for w in weeks:
                if w < first_week:
                    continue
                prior = [games[x] for x in weeks if x < w][-len(RECENCY_WEIGHTS):][::-1]   # newest first
                if len(prior) < 3:
                    continue
                wts = RECENCY_WEIGHTS[:len(prior)]
                usage = sum(g[1] * wt for g, wt in zip(prior, wts)) / sum(wts)
                if usage < 6:
                    continue
                avg_snap = sum(g[3] for g in prior) / len(prior)
                per_snap = sum(g[1] for g in prior) / sum(g[3] for g in prior)
                out.append((season, w, games[w][0], usage, prior[0][3] / avg_snap, per_snap * prior[0][3],
                            games[w][2]))
    return out


def mae(pred, act):
    return sum(abs(p - a) for p, a in zip(pred, act)) / len(act)


def pair_acc(rs, preds):
    """Close calls: same season/week/position, usage within 3 points; share where pred order = actual order."""
    by = {}
    for r, p in zip(rs, preds):
        by.setdefault((r[0], r[1], r[2]), []).append((r[3], p, r[6]))
    hit = n = 0
    for grp in by.values():
        for a, b in combinations(grp, 2):
            if abs(a[0] - b[0]) > 3 or a[2] == b[2] or a[1] == b[1]:
                continue
            n += 1
            hit += (a[1] > b[1]) == (a[2] > b[2])
    return hit / n if n else None, n


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default=".")
    ap.add_argument("--out", default="backtest")
    args = ap.parse_args(argv)
    d = Path(args.dir)
    gsis_to_pfr = {}
    for r in csv.DictReader(open(d / "ids.csv", encoding="utf-8")):
        if r.get("gsis_id") not in ("", "NA", None) and r.get("pfr_id") not in ("", "NA", None):
            gsis_to_pfr[r["gsis_id"]] = r["pfr_id"]
    data = {s: load(d, s, gsis_to_pfr) for s in (2024, 2025, 2026)}
    rs = rows(data)
    train = [r for r in rs if r[0] < 2026]
    test = [r for r in rs if r[0] == 2026]

    def trend_pred(r, k):
        return r[3] * r[4] ** k

    ks = [x / 20 for x in range(0, 21)]
    best_k = min(ks, key=lambda k: mae([trend_pred(r, k) for r in train], [r[6] for r in train]))
    report = {"best_k": best_k, "train_n": len(train), "test_n": len(test)}
    lines = ["# Snap share backtest", "",
             f"Fitted on 2024-2025 ({len(train):,} player-games), tested on 2026 Weeks 5-13 ({len(test):,}).",
             f"Best snap-trend exponent k = {best_k:.2f} (0 = ignore snap trend).", "",
             "| Method | 2026 avg miss (pts) | Close calls right | Pairs |", "|---|---|---|---|"]
    for name, f in (("Usage (stats view today)", lambda r: r[3]),
                    (f"Usage x snap trend (k={best_k:.2f})", lambda r: trend_pred(r, best_k)),
                    ("Usage per snap x last snap %", lambda r: r[5])):
        for label, part in (("test", test), ("train", train)):
            preds = [f(r) for r in part]
            acc, n = pair_acc(part, preds)
            report[f"{name}|{label}"] = {"mae": round(mae(preds, [r[6] for r in part]), 3),
                                         "pair_acc": round(acc, 4) if acc else None, "pairs": n}
        t = report[f"{name}|test"]
        lines.append(f"| {name} | {t['mae']:.2f} | {100 * t['pair_acc']:.1f}% | {t['pairs']:,} |")
    lines += ["", "Train-season results are in snaps.json."]
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "SNAPS.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (out / "snaps.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
