"""Grade sealed sheets against the box score. Misses count exactly like hits."""

import numpy as np
import pandas as pd

from nextman.compare import surprise
from nextman.features import RISE
from nextman.model import random_three


def grade_sheet(sheet: dict, box: pd.DataFrame) -> dict | None:
    """None until the box score is in. Box: one row per man of his team in that game."""
    if box.empty:
        return None
    minutes = dict(zip(box.player, box["min"], strict=True))
    star = float(minutes.get(sheet["star_id"], 0))
    names = [{"id": p["id"], "actual": float(minutes.get(p["id"], 0))} for p in sheet["players"]]
    if star > 0:
        return {"id": sheet["id"], "sat": False, "star_minutes": star}
    actual = {n["id"]: n["actual"] for n in names}
    known = [p for p in sheet["players"] if p["c"] is not None]
    hits = {p["id"]: actual[p["id"]] - p["exact"] >= RISE for p in known}
    order = sorted(known, key=lambda p: -p["c"])
    ball = next((p["id"] for p in known if p["ball"]), None)
    return {
        "id": sheet["id"],
        "sat": True,
        "names": names,
        "hits": [p["id"] for p in known if hits[p["id"]]],
        "biggest": hits[order[0]["id"]],
        "three": any(hits[p["id"]] for p in order[:3]),
        "random_one": round(sum(hits.values()) / len(known), 4),
        "random_three": round(random_three(len(known), sum(hits.values())), 4),
        "said": round(sum(p["c"] for p in known), 4),
        "happened": sum(hits.values()),
        "ball": None if not minutes.get(ball) else _load(box, ball) >= float(box.load.max()),
    }


def _load(box: pd.DataFrame, man: int) -> float:
    row = box[box.player == man]
    return float(row.load.iloc[0]) if len(row) else 0.0


def scorecard(entries: list[dict], logs: pd.DataFrame) -> dict:
    """Logs hold complete box scores only. A game played on another day is void: its news had changed."""
    grades, waiting, moved = {}, 0, 0
    boxes = {key: box for key, box in logs.groupby(["game", "team_code"])}
    empty = logs.iloc[:0]
    for entry in entries:
        for sheet in entry["forecast"]["sheets"]:
            box = boxes.get((sheet["game"], sheet["ab"]), empty)
            if len(box) and box.day.iloc[0] != entry["day"]:
                moved += 1
                continue
            grade = grade_sheet(sheet, box)
            if grade is None:
                waiting += 1
            else:
                night = f"{sheet['game']}-{sheet['ab']}"
                grades[f"{entry['day']}/{sheet['id']}"] = {**grade, "day": entry["day"], "night": night}
    sat = [g for g in grades.values() if g["sat"]]
    balls = [g["ball"] for g in sat if g["ball"] is not None]
    mean = lambda key: round(float(np.mean([g[key] for g in sat])), 3) if sat else None  # noqa: E731
    return {
        "days": len(entries),
        "sheets": sum(len(e["forecast"]["sheets"]) for e in entries),
        "waiting": waiting,
        "moved": moved,
        "he_played": sum(not g["sat"] for g in grades.values()),
        "graded": len(sat),
        "team_nights": len({g["night"] for g in sat}),
        "three": mean("three"),
        "random_three": mean("random_three"),
        "biggest": mean("biggest"),
        "random_one": mean("random_one"),
        "said": round(sum(g["said"] for g in sat), 1),
        "happened": int(sum(g["happened"] for g in sat)),
        "ball_named": len(balls),
        "ball_right": int(sum(balls)),
        "grades": grades,
    }


def _off_the_list(sheet: dict, logs: pd.DataFrame) -> dict | None:
    """The biggest jump on his team that night, if it came from a man the sheet never named."""
    team = logs[logs.team_code == sheet["ab"]]
    grid = team.pivot_table(index=["day", "game"], columns="player", values="min", aggfunc="sum").fillna(0.0)
    i = list(grid.index.get_level_values("game")).index(sheet["game"])
    found = surprise(grid.to_numpy(), i, grid.columns.isin([p["id"] for p in sheet["players"]]))
    if found is None:
        return None
    man = grid.columns[found[0]]
    return {"n": team["name"][team.player == man].iloc[-1], "x": found[1]}


def finished(entries: list[dict], card: dict, logs: pd.DataFrame) -> list[dict]:
    """Graded sheets with their results, newest first, in the shape the site replays."""
    done = []
    for entry in reversed(entries):
        for sheet in entry["forecast"]["sheets"]:
            grade = card["grades"].get(f"{entry['day']}/{sheet['id']}")
            if not grade or not grade["sat"]:
                continue
            actual = {n["id"]: n["actual"] for n in grade["names"]}
            players = [
                {**p, "a": round(actual[p["id"]]), "up": p["id"] in grade["hits"]} for p in sheet["players"]
            ]
            done.append(
                {
                    **sheet,
                    "date": entry["day"],
                    "wait": None,
                    "players": players,
                    "ballok": bool(grade["ball"]),
                    "off": _off_the_list(sheet, logs),
                }
            )
    return done
