"""Checks detect_project.py against each benchmark fixture's expected detection (fixtures live in the workspace).
Skipped when the fixtures folder is absent (for example in a packaged copy of the skill)."""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

import _tmp  # noqa: F401

SKILL = Path(__file__).resolve().parents[2]
FIX = SKILL.parent / "llm-app-review-workspace" / "fixtures-v4"
sys.path.insert(0, str(SKILL / "scripts"))
import detect_project as dp  # noqa: E402


@unittest.skipUnless(FIX.exists(), "benchmark fixtures not present")
class FixtureDetectionTests(unittest.TestCase):
    def test_every_fixture_is_detected_as_expected(self):
        for d in sorted(FIX.iterdir()):
            exp = json.loads((d / "expected.json").read_text(encoding="utf-8"))["detect"]
            res = dp.detect(d / "files")
            found = ({res["primary_type"]["type"]} if res["primary_type"] else set()) | {s["type"] for s in res["secondary_types"]}
            with self.subTest(fixture=d.name):
                if exp.get("types_any"):
                    self.assertTrue(found & set(exp["types_any"]), (d.name, found))
                elif not exp.get("allow_unknown"):
                    self.assertTrue(found, d.name)
                self.assertGreaterEqual(len(res["components"]), exp.get("min_components", 1), d.name)
                if exp.get("min_types"):
                    self.assertGreaterEqual(len(found), exp["min_types"], (d.name, found))
                self.assertIn("general-review.md", res["review_references"], d.name)
                if exp.get("allow_unknown"):
                    self.assertTrue(res["unknown_components"] or found, d.name)
                    self.assertTrue(res["confidence_note"] or found, d.name)


if __name__ == "__main__":
    unittest.main()
