"""Regression tests: validator slips seen in real reviews, and rendering of a real review (kept outside the packaged skill,
because it describes a private project). The real-data test is skipped when the fixture is absent."""
from __future__ import annotations

import copy
import json
import re
import sys
import unittest
from html.parser import HTMLParser
from pathlib import Path

import _tmp  # noqa: F401

SKILL = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SKILL / "scripts"))
import render_report as rr  # noqa: E402

EXAMPLE = json.loads((SKILL / "assets" / "review-example.json").read_text(encoding="utf-8"))
REAL = SKILL.parent / "llm-app-review-workspace" / "regression" / "hk-review.json"


class ValidatorSlipTests(unittest.TestCase):
    def test_unknown_check_id_warns(self):
        d = copy.deepcopy(EXAMPLE)
        d["findings"][0]["check"] = ["GEN-04", "ZZZ-99"]
        warns = rr.validate(d)[1]
        self.assertTrue(any("ZZZ-99" in w and "checks-index" in w for w in warns))
        self.assertFalse(any("GEN-04" in w for w in warns))

    def test_high_finding_anchored_to_a_doc_warns(self):
        d = copy.deepcopy(EXAMPLE)
        d["findings"][2]["file"] = "README.md"
        self.assertTrue(any("documentation file" in w for w in rr.validate(d)[1]))
        d["findings"][2]["file"] = "api/main.py"
        self.assertFalse(any("documentation file" in w for w in rr.validate(d)[1]))

    def test_open_question_in_unknown_components_warns(self):
        d = copy.deepcopy(EXAMPLE)
        d["detection"]["unknown"] = ["Whether Function URLs exist in AWS"]
        self.assertTrue(any("open question" in w for w in rr.validate(d)[1]))
        d["detection"]["unknown"] = ["legacy/ (unclassified scripts)"]
        self.assertFalse(any("open question" in w for w in rr.validate(d)[1]))

    def test_effort_cells_do_not_wrap(self):
        html = rr.render_html(copy.deepcopy(EXAMPLE))
        self.assertIn("<span class='nw'>0.5 day</span>", html)


class Tags(HTMLParser):
    VOID = {"meta", "br", "hr", "img", "input", "link"}

    def __init__(self):
        super().__init__()
        self.stack, self.errors, self.external = [], [], []

    def handle_starttag(self, tag, attrs):
        if tag not in self.VOID:
            self.stack.append(tag)
        self.external += [v for k, v in attrs if k in ("src", "href") and v and v.startswith(("http", "//"))]

    def handle_endtag(self, tag):
        if tag in self.VOID:
            return
        if not self.stack or self.stack[-1] != tag:
            self.errors.append(tag)
        else:
            self.stack.pop()


@unittest.skipUnless(REAL.exists(), "real-review regression fixture not present")
class RealReviewRegression(unittest.TestCase):
    def setUp(self):
        self.d = json.loads(REAL.read_text(encoding="utf-8"))

    def test_real_review_validates_without_errors(self):
        self.assertEqual(rr.validate(self.d)[0], [])

    def test_ids_appear_in_numeric_order_everywhere(self):
        md = rr.render_md(self.d)
        summary = rr.render_summary_md(self.d, "x")
        ids = sorted((f["id"] for f in self.d["findings"] if f["severity"] == "Low"), key=rr.natural)
        for text in (md, summary):
            pos = [text.index(f"| {i} |") for i in ids]
            self.assertEqual(pos, sorted(pos))
        block = json.loads(re.findall(r"```json\s*(\{.*?\})\s*```", md, re.S)[-1])
        low = [f["id"] for f in block["findings"] if f["severity"] == "Low"]
        self.assertEqual(low, ids)

    def test_no_punctuation_glitches_and_html_is_sound(self):
        md = rr.render_md(self.d)
        self.assertNotIn(".;", md)
        self.assertEqual([m for m in re.findall(r"[a-z]\.\. ", md)], [])
        t = Tags()
        t.feed(rr.render_html(self.d))
        self.assertEqual((t.errors, t.stack, t.external), ([], [], []))


if __name__ == "__main__":
    unittest.main()
