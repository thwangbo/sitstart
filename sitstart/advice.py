"""What each approach would have started, tracked through the week for the report card.

A single Sunday snapshot can't grade a week with Thursday, Friday or Saturday games: those starters are
already locked, so every approach looks the same. Instead, each refresh moves a virtual lineup per approach
the way someone following it would: apply what it recommends now, keep whoever has already kicked off.

    app       follows the app's changes (Score)
    sleeper   follows Sleeper's projections
    stats     follows the stats view

Saved in data/advice_{season}_wk{NN}.json; after the last kickoff it is the lineup to grade.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

from .optimizer import best_lineup, suggested_changes

KEYS = {"app": "score", "sleeper": "proj_pts", "stats": "score_with_stats"}


def path(out_dir: str | Path, season, week) -> Path:
    return Path(out_dir) / f"advice_{season}_wk{int(week):02d}.json"


def _valued(card: dict, key: str) -> dict:
    c = copy.copy(card)
    v = c.get(key)
    if not isinstance(v, (int, float)):
        v = c.get("score") if isinstance(c.get("score"), (int, float)) else c.get("proj_pts")
    c["score"] = float(v) if isinstance(v, (int, float)) else 0.0
    return c


def step(state: dict | None, snap: dict, best=best_lineup, changes=suggested_changes) -> dict | None:
    """The state after this refresh. No kickoff times means locks are unknown: leave it as it was."""
    if not (snap.get("data_status") or {}).get("schedule_loaded") or not snap.get("suggestion"):
        return state
    cards = {c["player_id"]: c for c in [r["player"] for r in snap["lineup"] if r["player"]] + snap["bench"]}
    now_ids = [r["player"]["player_id"] if r["player"] else None for r in snap["lineup"]]
    out = {"season": snap["season"], "week": snap["week"], "updated": snap["generated_at"],
           "since": (state or {}).get("since") or snap["generated_at"]}
    for name, key in KEYS.items():
        ids = list((state or {}).get(name) or now_ids)
        # a player who left the roster after he played still counts; before that, his slot opens up
        rows, gone = [], {}
        for i, (r, pid) in enumerate(zip(snap["lineup"], ids)):
            c = cards.get(pid)
            if pid and not c and pid in ((state or {}).get("locked") or []):
                gone[i] = pid
            rows.append({"slot": r["slot"], "player": _valued(c, key) if c else None, "locked": bool(c and c.get("locked"))})
        used = {r["player"]["player_id"] for r in rows if r["player"]}
        live = [r for i, r in enumerate(rows) if i not in gone]
        new = best(live, [_valued(c, key) for p, c in cards.items() if p not in used])
        if changes(live, new)["actionable"]:
            live = new
        it = iter(live)
        out[name] = [gone[i] if i in gone else (lambda p: p["player_id"] if p else None)(next(it)["player"])
                     for i in range(len(rows))]
    out["locked"] = sorted(set((state or {}).get("locked") or []) | {p for p, c in cards.items() if c.get("locked")})
    return out


def load(out_dir: str | Path, season, week) -> dict | None:
    try:
        return json.loads(path(out_dir, season, week).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def track(out_dir: str | Path, snap: dict) -> dict | None:
    state = step(load(out_dir, snap["season"], snap["week"]), snap)
    if state:
        path(out_dir, snap["season"], snap["week"]).write_text(json.dumps(state, indent=1), encoding="utf-8")
    return state
