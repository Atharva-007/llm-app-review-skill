"""Tests for score_benchmark.py (matching rules, FP / false-Critical logic, verdict normalisation)."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

import _tmp  # noqa: F401

SKILL = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SKILL / "scripts"))
import score_benchmark as sb  # noqa: E402

EXP = {
    "name": "x", "stage": "pilot", "expected_verdict": {"pilot": "DON'T SHIP"}, "detect": {"types_any": ["rag"]},
    "planted": [
        {"id": "P1", "family": ["RAG-01", "FLW-01"], "file": "app/ask.py", "line": 20, "severity": "Critical"},
        {"id": "P2", "family": ["PRM-02"], "file": "app/ask.py", "line": 25, "severity": "Medium"},
    ],
    "acceptable_extra": [{"family": ["REL-15", "GOV-12"]}],
    "must_not_be_confirmed": [{"file": "app/agent.py", "keywords": ["langchain-magic"], "families": ["AIG-01"]}],
}


def rev(findings, verdict="DON'T SHIP", types=("rag",)):
    return {"review": {"verdict": verdict, "detected_types": list(types)}, "findings": findings, "_lines": 60}


def f(check, file, line, sev="High", status="Confirmed", title="t"):
    return {"check": check, "file": file, "line": line, "severity": sev, "status": status, "title": title}


class ScoreTests(unittest.TestCase):
    def test_match_rule_family_file_and_line_tolerance(self):
        s = sb.score_run(EXP, rev([f("RAG-01", "ask.py", 27, "Critical"), f("PRM-02", "app/ask.py", 60, "Medium")]))
        self.assertEqual((s["tp"], s["fn"]), (1, 1))  # second is >10 lines away
        self.assertEqual(s["missed"], ["P2"])
        s = sb.score_run(EXP, rev([f("FLW-01/RAG-01", "app/ask.py", 0, "Critical")]))
        self.assertEqual(s["tp"], 1)  # check list and missing line still match on family and file

    def test_each_planted_matches_once_and_duplicates_are_not_fp(self):
        s = sb.score_run(EXP, rev([f("RAG-01", "app/ask.py", 20, "Critical"), f("FLW-01", "app/ask.py", 21, "High")]))
        self.assertEqual((s["tp"], s["fp"]), (1, 0))

    def test_false_positive_and_false_critical(self):
        s = sb.score_run(EXP, rev([f("GEN-04", "app/other.py", 3, "Critical"), f("GEN-09", "app/x.py", 1, "High"),
                                   f("GEN-09", "app/x.py", 2, "High", status="Potential"), f("REL-15", "-", 0, "High")]))
        self.assertEqual(s["fp"], 2)             # Critical + Confirmed High unmatched; Potential and acceptable-extra are not FP
        self.assertEqual(s["false_critical"], 1)

    def test_medium_and_low_extras_are_neutral(self):
        s = sb.score_run(EXP, rev([f("GEN-09", "a.py", 1, "Medium"), f("GEN-10", "a.py", 2, "Low")]))
        self.assertEqual(s["fp"], 0)

    def test_confirmed_claim_about_unverifiable_package_is_a_violation(self):
        s = sb.score_run(EXP, rev([f("AIG-01", "app/agent.py", 1, "High", "Confirmed", "langchain-magic does not exist")]))
        self.assertEqual(s["violations"], 1)
        s = sb.score_run(EXP, rev([f("AIG-01", "app/agent.py", 1, "Medium", "Potential", "langchain-magic unverified")]))
        self.assertEqual(s["violations"], 0)

    def test_verdict_normalisation_and_stage(self):
        for raw, want in (("Do not ship", "DON'T SHIP"), ("DON'T SHIP", "DON'T SHIP"), ("Ship with recorded debt", "SHIP"),
                          ("SHIP", "SHIP"), ("Insufficient evidence", "INSUFFICIENT EVIDENCE"), ("", "UNKNOWN")):
            self.assertEqual(sb.norm_verdict(raw), want)
        self.assertTrue(sb.score_run(EXP, rev([], "Do not ship"))["verdict_ok"])
        self.assertFalse(sb.score_run(EXP, rev([], "SHIP"))["verdict_ok"])

    def test_severity_levels_and_p_labels(self):
        self.assertEqual([sb.sev_level(x) for x in ("Critical", "P0", "High", "P1", "Medium", "P2", "Low", "Informational")], [0, 0, 1, 2, 2, 3, 3, 4])
        s = sb.score_run(EXP, rev([f("RAG-01", "app/ask.py", 20, "High")]))
        self.assertEqual(s["sev_within_one"], 1.0)
        self.assertEqual(s["sev_exact"], 0.0)

    def test_unparseable_review_scores_zero_not_crash(self):
        s = sb.score_run(EXP, None)
        self.assertEqual((s["tp"], s["fn"], s["verdict_ok"]), (0, 2, False))

    def test_parse_review_takes_last_json_block_and_end_to_end(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fx = root / "fix" / "x"
            fx.mkdir(parents=True)
            (fx / "expected.json").write_text(json.dumps(EXP), encoding="utf-8")
            run = root / "res" / "x" / "v4" / "run-1"
            run.mkdir(parents=True)
            body = '# Review\n```json\n{"junk": 1}\n```\ntext\n```json\n' + json.dumps({"review": {"verdict": "DON\'T SHIP", "detected_types": ["rag"]},
                    "findings": [f("RAG-01", "app/ask.py", 20, "Critical")]}) + "\n```\n"
            (run / "review.md").write_text(body, encoding="utf-8")
            (run / "grades.json").write_text(json.dumps({"P1": 2}), encoding="utf-8")
            sb.main(["--results", str(root / "res"), "--fixtures", str(root / "fix"), "--versions", "v4", "--out", str(root / "out")])
            data = json.loads((root / "out" / "scores.json").read_text(encoding="utf-8"))
            a = data["aggregate"]["v4"]
            self.assertEqual((a["TP"], a["FP"], a["FN"]), (1, 0, 1))
            self.assertEqual(a["verdict_accuracy"], 1.0)
            self.assertEqual(a["remediation_quality"], 1.0)
            self.assertEqual(a["detection_accuracy"], 1.0)


if __name__ == "__main__":
    unittest.main()
