"""Tests for render_report.py: validation rules, Markdown and HTML output, example file, CLI."""
from __future__ import annotations

import contextlib
import copy
import io
import json
import re
import sys
import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path

import _tmp  # noqa: F401

SKILL = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SKILL / "scripts"))
import render_report as rr  # noqa: E402

EXAMPLE = json.loads((SKILL / "assets" / "review-example.json").read_text(encoding="utf-8"))


def ex():
    return copy.deepcopy(EXAMPLE)


class Tags(HTMLParser):
    VOID = {"meta", "br", "hr", "img", "input", "link"}

    def __init__(self):
        super().__init__()
        self.stack, self.errors, self.external = [], [], []

    def handle_starttag(self, tag, attrs):
        if tag not in self.VOID:
            self.stack.append(tag)
        for k, v in attrs:
            if k in ("src", "href") and v and v.startswith(("http://", "https://", "//")):
                self.external.append(v)

    def handle_endtag(self, tag):
        if tag in self.VOID:
            return
        if not self.stack or self.stack[-1] != tag:
            self.errors.append(f"unbalanced </{tag}> (stack top {self.stack[-1] if self.stack else None})")
        else:
            self.stack.pop()


class ValidationTests(unittest.TestCase):
    def test_example_is_valid_without_errors(self):
        err, warn = rr.validate(ex())
        self.assertEqual(err, [])
        self.assertEqual(warn, [])

    def test_missing_pieces(self):
        d = ex()
        del d["verdict"]
        self.assertTrue(rr.validate(d)[0])
        d = ex()
        d["findings"][0]["severity"] = "Severe"
        d["findings"][1]["status"] = "Maybe"
        errs = " ".join(rr.validate(d)[0])
        self.assertIn("severity 'Severe'", errs)
        self.assertIn("status 'Maybe'", errs)

    def test_confirmed_needs_evidence_and_file_potential_needs_to_verify(self):
        d = ex()
        d["findings"][0]["evidence"] = []
        self.assertTrue(any("needs evidence" in e for e in rr.validate(d)[0]))
        d = ex()
        d["findings"][4]["to_verify"] = ""
        self.assertTrue(any("to_verify" in e for e in rr.validate(d)[0]))
        d = ex()
        d["findings"][2]["remediation"] = ""
        self.assertTrue(any("need a remediation" in e for e in rr.validate(d)[0]))

    def test_ship_rules(self):
        d = ex()
        d["verdict"]["decision"] = "SHIP"
        self.assertTrue(any("Confirmed Critical" in e for e in rr.validate(d)[0]))
        d["findings"] = [f for f in d["findings"] if f["severity"] not in ("Critical",)]
        d["verdict"]["blockers"] = []
        self.assertTrue(any("Confirmed High" in e and "exception" in e for e in rr.validate(d)[0]))
        d["verdict"]["exceptions"] = [{"finding": "F3", "owner": "lead", "expires": "2027-01-01"}]
        self.assertEqual([e for e in rr.validate(d)[0] if "SHIP" in e], [])

    def test_dont_ship_needs_blockers_and_insufficient_needs_missing_evidence(self):
        d = ex()
        d["verdict"]["blockers"] = []
        self.assertTrue(any("must list its blockers" in e for e in rr.validate(d)[0]))
        d = ex()
        d["verdict"]["blockers"] = ["F99"]
        self.assertTrue(any("unknown finding" in e for e in rr.validate(d)[0]))
        d = ex()
        d["verdict"]["decision"] = "INSUFFICIENT EVIDENCE"
        self.assertTrue(any("missing_evidence" in e for e in rr.validate(d)[0]))
        d["verdict"]["missing_evidence"] = ["the auth gateway configuration"]
        self.assertEqual([e for e in rr.validate(d)[0] if "INSUFFICIENT" in e], [])

    def test_critical_never_accepted_as_debt(self):
        d = ex()
        d["debt"].append({"id": "LLM-002", "title": "x", "finding": "F1"})
        self.assertTrue(any("never accepted" in e for e in rr.validate(d)[0]))

    def test_secret_values_rejected(self):
        d = ex()
        d["findings"][0]["evidence"].append("key sk-ant-api03-" + "A1b2C3d4" * 4)
        self.assertTrue(any("secret-looking" in e for e in rr.validate(d)[0]))

    def test_prototype_ship_with_high_warns_for_basis(self):
        d = ex()
        d["meta"]["stage"] = "prototype"
        d["findings"] = [f for f in d["findings"] if f["severity"] != "Critical"]
        d["verdict"].update(decision="SHIP", blockers=[])
        errs, warns = rr.validate(d)
        self.assertEqual([e for e in errs if "SHIP" in e], [])
        self.assertTrue(any("prototype_basis" in w for w in warns))


class RenderTests(unittest.TestCase):
    def test_markdown_structure(self):
        md = rr.render_md(ex())
        for h in ("## 1. Executive summary", "## 2. Project detection", "## 3. Review scope and limits", "## 4. Critical and High findings",
                  "## 5. Other findings", "## 6. AI-specific review", "## 7. Testing and validation", "## 8. Production readiness",
                  "## 9. Remediation priorities", "## 10. Final verdict", "**Findings at a glance**"):
            self.assertIn(h, md)
        self.assertIn("> **Verdict: DON'T SHIP**", md)
        self.assertLess(md.index("### F1 "), md.index("### F6 "))          # severity order
        self.assertLess(md.index("### F4 "), md.index("### F5 "))
        self.assertIn("| Critical | 2 | 0 | 0 |", md)

    def test_machine_block_matches_body_and_scorer_format(self):
        md = rr.render_md(ex())
        block = json.loads(re.findall(r"```json\s*(\{.*?\})\s*```", md, re.S)[-1])
        self.assertEqual(block["review"]["verdict"], "DON'T SHIP")
        self.assertEqual(len(block["findings"]), len(EXAMPLE["findings"]))
        self.assertTrue(all({"id", "check", "severity", "status", "file", "line", "title"} <= set(f) for f in block["findings"]))
        sys.path.insert(0, str(SKILL / "scripts"))
        import score_benchmark as sb
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "review.md"
            p.write_text(md, encoding="utf-8")
            parsed = sb.parse_review(p)
        self.assertIsNotNone(parsed)
        self.assertEqual(sb.norm_verdict(parsed["review"]["verdict"]), "DON'T SHIP")

    def test_omits_sections_without_data(self):
        d = ex()
        for k in ("ai_review", "testing", "readiness", "remediation_plan", "debt", "scanner", "solid", "detection"):
            d.pop(k, None)
        md = rr.render_md(d)
        for h in ("## 6.", "## 7.", "## 8.", "## 9.", "## 2.", "## What is solid", "## Scanner leads"):
            self.assertNotIn(h, md)
        self.assertIn("## 10. Final verdict", md)

    def test_html_is_self_contained_balanced_and_escaped(self):
        d = ex()
        d["findings"][0]["title"] = "XSS <script>alert(1)</script> & more"
        html = rr.render_html(d)
        p = Tags()
        p.feed(html)
        self.assertEqual(p.errors, [])
        self.assertEqual(p.stack, [])
        self.assertEqual(p.external, [], "the page must not load anything from the network")
        self.assertNotIn("<script>alert(1)</script>", html)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt; &amp; more", html)
        for needle in ("class='banner no'", "DON&#x27;T SHIP", "prefers-color-scheme", "Expand all", "data-fsev='Critical'", "@media print"):
            self.assertIn(needle, html)
        self.assertEqual(html.count("<details class='f'"), len(EXAMPLE["findings"]))

    def test_markdown_stays_compact(self):
        md = rr.render_md(ex())
        self.assertLess(len(md.splitlines()), 260, "report grew too long; keep findings compact")
        block = md[md.index("```json"):]
        self.assertLess(len(block.splitlines()), len(EXAMPLE["findings"]) + 8, "machine block must be one line per finding")
        self.assertIn("**Low and informational**", md)
        self.assertNotIn("### F13 ", md)  # informational finding is a one-line bullet in Markdown (full detail stays in the HTML)

    def test_findings_sort_naturally_f2_before_f10(self):
        d = ex()
        base = copy.deepcopy(d["findings"][6])  # a Medium finding
        d["findings"] = [f for f in d["findings"] if f["severity"] != "Medium"]
        for n in (10, 9, 2, 11):
            g = copy.deepcopy(base)
            g["id"] = f"F{n}"
            d["findings"].append(g)
        for text in (rr.render_md(d), rr.render_summary_md(d, "x")):
            order = [text.index(f"| F{n} |") if f"| F{n} |" in text else text.index(f"### F{n} ") for n in (2, 9, 10, 11)]
            self.assertEqual(order, sorted(order), "F2, F9, F10, F11 must appear in numeric order")
        machine = json.loads(re.findall(r"```json\s*(\{.*?\})\s*```", rr.render_md(d), re.S)[-1])
        mids = [f["id"] for f in machine["findings"] if f["severity"] == "Medium"]
        self.assertEqual(mids, ["F2", "F9", "F10", "F11"])

    def test_no_double_periods_or_stray_semicolons(self):
        d = ex()
        d["meta"]["stage_evidence"] = ["first fact.", "second fact."]
        d["findings"][-1].update(evidence=["Tests exist but mock the model.", "No golden set."], remediation="Add 15 cases.", title="Missing evals.")
        md = rr.render_md(d)
        self.assertNotIn("..", md.replace("...", ""))
        self.assertNotIn(".;", md)
        self.assertIn("**Stage set by:** first fact; second fact", md)

    def test_one_page_summary(self):
        s = rr.render_summary_md(ex(), "2026-11-26-x")
        self.assertIn("> **Verdict: DON'T SHIP**", s)
        self.assertIn("**Release blockers**", s)
        self.assertIn("| Critical | High | Medium | Low | Informational |", s)
        self.assertIn("| 2 | 3 | 2 | 0 | 1 |", s)
        self.assertIn("**Fix in this order**", s)
        self.assertLess(len(s.splitlines()), 55)
        self.assertNotIn("Evidence", s)

    def test_scanner_counts_must_add_up(self):
        d = ex()
        d["scanner"] = {"reported": 6, "confirmed": 3, "dismissed": 2}
        self.assertTrue(any("do not add up" in w for w in rr.validate(d)[1]))
        d["scanner"]["dismissed"] = 3
        self.assertFalse(any("do not add up" in w for w in rr.validate(d)[1]))

    def test_html_verdict_classes(self):
        d = ex()
        d["verdict"].update(decision="INSUFFICIENT EVIDENCE", missing_evidence=["x"])
        self.assertIn("banner ins", rr.render_html(d))


class CliTests(unittest.TestCase):
    def test_cli_writes_both_and_validate_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "review.json"
            src.write_text(json.dumps(EXAMPLE), encoding="utf-8")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = rr.main([str(src), "--out", str(Path(tmp) / "o"), "--name", "2026-11-26-test"])
            self.assertEqual(rc, 0)
            self.assertTrue((Path(tmp) / "o" / "2026-11-26-test.md").exists())
            self.assertTrue((Path(tmp) / "o" / "2026-11-26-test.html").exists())
            self.assertTrue((Path(tmp) / "o" / "2026-11-26-test-summary.md").exists())
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(rr.main([str(src), "--validate-only"]), 0)
            bad = json.loads(json.dumps(EXAMPLE))
            bad["verdict"]["decision"] = "SHIP"
            src.write_text(json.dumps(bad), encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()) as buf:
                self.assertEqual(rr.main([str(src), "--validate-only"]), 1)
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(rr.main([str(Path(tmp) / "missing.json")]), 2)
                src.write_text("{not json", encoding="utf-8")
                self.assertEqual(rr.main([str(src)]), 2)


if __name__ == "__main__":
    unittest.main()
