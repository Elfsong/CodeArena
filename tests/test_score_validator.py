import unittest

from codearena_score_validator import score_snapshot, validate


def checkpoint(times, day="2024-07-30"):
    return {
        "date": day, "participants": list(times), "problems": [{"q_id": "Q", "bps": 5}],
        "submissions": [{"q_id": "Q", "u_id": user, "passed": t is not None, "time_usage": t}
                        for user, t in times.items()],
    }


class ScoringTest(unittest.TestCase):
    def test_challenge_uses_all_participants_but_efficiency_only_passes(self):
        result = score_snapshot(checkpoint({"A": 10, "B": 20, "C": None, "D": None}))
        q = result["problems"][0]
        self.assertEqual((q["ac"], q["cs"]), (0.5, 2.5))
        self.assertEqual([r["dp"] for r in result["leaderboard"]], [3.5, 3, 0, 0])
        self.assertEqual([r["rank"] for r in result["leaderboard"]], [1, 2, 3, 3])

    def test_everyone_passes_inclusive_ties_and_no_passes(self):
        result = score_snapshot(checkpoint({"A": 10, "B": 10, "C": 15}))
        self.assertEqual(result["problems"][0]["cs"], 0)
        self.assertEqual([r["dp"] for r in result["leaderboard"]], [1, 1, 1 / 3])
        self.assertEqual([r["rank"] for r in result["leaderboard"]], [1, 1, 3])
        result = score_snapshot(checkpoint({"A": None, "B": None}))
        self.assertEqual([r["dp"] for r in result["leaderboard"]], [0, 0])

    def test_snapshot_curves_and_published_claims_use_the_same_totals(self):
        july = checkpoint({"A": 10, "B": None, "C": None})
        august = checkpoint({"A": 10, "B": 10, "C": 50}, "2024-08-30")
        claims = [{"date": july["date"], "u_id": "A", "dp": 4.33, "rank": 1, "source": "table"},
                  {"date": july["date"], "u_id": "A", "dp": 4.1, "source": "curve"}]
        result = validate({"snapshots": [august, july], "reported": claims})
        self.assertEqual(result["disagreements"][0]["reported"], claims[1])
        self.assertEqual(len(result["disagreements"]), 1)
        for snapshot, point in zip(result["snapshots"], result["curves"]["A"]):
            self.assertEqual(point, {"date": snapshot["date"], **snapshot["leaderboard"][0]})
        self.assertEqual(result["curves"]["A"][1]["dp"], 1)

    def test_multiple_problems_accumulate_without_rounding(self):
        data = checkpoint({"A": None, "B": 100})
        data["problems"].append({"q_id": "Q2", "bps": 1})
        data["submissions"].extend([
            {"q_id": "Q2", "u_id": "A", "passed": True, "time_usage": 10},
            {"q_id": "Q2", "u_id": "B", "passed": True, "time_usage": 30},
        ])
        rows = score_snapshot(data)["leaderboard"]
        self.assertEqual([(r["dp"], r["pass_rate"]) for r in rows], [(4.0, 1.0), (1.0, 0.5)])

    def test_no_missing_or_double_counted_judgments(self):
        data = checkpoint({"A": 1, "B": 2})
        for rows in (data["submissions"] * 2, data["submissions"][:1]):
            with self.assertRaises(ValueError):
                score_snapshot({**data, "submissions": rows})
        with self.assertRaises(ValueError):
            validate({"snapshots": [data, data]})
        for invalid in (None, -1, float("nan"), float("inf")):
            data["submissions"][0]["time_usage"] = invalid
            with self.assertRaises(ValueError):
                score_snapshot(data)
        data["submissions"][0]["passed"] = "false"
        with self.assertRaises(ValueError):
            score_snapshot(data)
