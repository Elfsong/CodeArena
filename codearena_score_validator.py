"""Recompute CodeArena Dynamic Points from complete judged checkpoint exports, offline."""

import argparse
import json
import math
from bisect import bisect_left
from datetime import date
from fractions import Fraction
from pathlib import Path


def number(value, name):
    if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
        raise ValueError(f"{name} must be a finite nonnegative number")
    return Fraction(str(value))


def unique_ids(values, name):
    if not values or any(not isinstance(v, str) or not v.strip() for v in values):
        raise ValueError(f"Expected nonempty {name} IDs")
    if len(set(values)) != len(values):
        raise ValueError(f"Duplicate {name} ID")
    return sorted(values)


def score_snapshot(snapshot):
    """One judged outcome per participant/problem. Never infer a pass from a submission."""
    day = date.fromisoformat(snapshot["date"]).isoformat()
    users = unique_ids(snapshot["participants"], "participant")
    questions = unique_ids([q["q_id"] for q in snapshot["problems"]], "question")
    basic = {q["q_id"]: number(q["bps"], "bps") for q in snapshot["problems"]}
    outcomes = {q: {} for q in questions}
    totals = dict.fromkeys(users, Fraction(0))
    solved = dict.fromkeys(users, 0)
    for row in snapshot["submissions"]:
        q, user = row["q_id"], row["u_id"]
        if q not in outcomes or user not in totals:
            raise ValueError(f"Unknown participant or question: {user}/{q}")
        if user in outcomes[q]:
            raise ValueError(f"Duplicate judged outcome: {user}/{q}")
        if type(row.get("passed")) is not bool:
            raise ValueError(f"Missing boolean verdict: {user}/{q}")
        outcomes[q][user] = number(row.get("time_usage"), "time_usage") if row["passed"] else None

    problems = []
    for q in questions:
        if len(outcomes[q]) != len(users):
            raise ValueError(f"Incomplete participant coverage: {q}")
        runtimes = sorted(t for t in outcomes[q].values() if t is not None)
        ac = Fraction(len(runtimes), len(users))
        cs = basic[q] * (1 - ac)
        contributions = {}
        for user in users:
            runtime = outcomes[q][user]
            if runtime is None:
                contributions[user] = {"es": 0.0, "points": 0.0}
                continue
            # The reference set includes this solved submission and all ties.
            es = Fraction(len(runtimes) - bisect_left(runtimes, runtime), len(runtimes))
            totals[user] += cs + es
            solved[user] += 1
            contributions[user] = {"es": float(es), "points": float(cs + es)}
        problems.append({"q_id": q, "solved": len(runtimes), "ac": float(ac),
                         "cs": float(cs), "contributions": contributions})

    leaderboard = []
    last = None
    for index, user in enumerate(sorted(users, key=lambda u: (-totals[u], u)), start=1):
        if totals[user] != last:
            rank = index
            last = totals[user]
        leaderboard.append({"u_id": user, "rank": rank, "dp": float(totals[user]),
                            "solved": solved[user], "pass_rate": solved[user] / len(questions)})
    return {"date": day, "leaderboard": leaderboard, "problems": problems}


def validate(export):
    snapshots = sorted((score_snapshot(s) for s in export["snapshots"]), key=lambda s: s["date"])
    unique_ids([s["date"] for s in snapshots], "checkpoint")
    curves, by_date = {}, {}
    for snapshot in snapshots:
        for row in snapshot["leaderboard"]:
            point = {"date": snapshot["date"], **row}
            curves.setdefault(row["u_id"], []).append(point)
            by_date[point["date"], row["u_id"]] = point

    disagreements = []
    for claim in export.get("reported", []):
        point = by_date.get((claim["date"], claim["u_id"]))
        if point is None:
            raise ValueError("Reported row has no corresponding checkpoint and participant")
        # Published tables normally display two decimals. Do not round intermediate awards.
        dp_error = abs(number(claim["dp"], "reported dp") - number(point["dp"], "computed dp"))
        if dp_error > Fraction(1, 200) or ("rank" in claim and claim["rank"] != point["rank"]):
            disagreements.append({"reported": claim, "computed": point})
    return {"snapshots": snapshots, "curves": curves, "disagreements": disagreements}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("export", type=Path, help="JSON object with snapshots and optional reported values")
    parser.add_argument("--output", type=Path, help="New JSON file; defaults to stdout")
    args = parser.parse_args()
    try:
        result = validate(json.loads(args.export.read_text(encoding="utf-8")))
        text = json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2)
        if args.output:
            with args.output.open("x", encoding="utf-8") as stream:
                print(text, file=stream)
        else:
            print(text)
    except (KeyError, TypeError, ValueError, OSError) as exc:
        parser.error(str(exc))
    return int(bool(result["disagreements"]))


if __name__ == "__main__":
    raise SystemExit(main())
