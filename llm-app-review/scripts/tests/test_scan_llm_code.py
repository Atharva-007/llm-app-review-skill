"""Tests for scan_llm_code.py and for consistency between the check index, the reference files and the scanner.

Run from the skill folder:  python -m unittest discover -s scripts/tests -v
Uses only the standard library. Fake credentials are assembled at run time so no secret-looking
literal is stored in this repository.
"""
from __future__ import annotations

import contextlib
import io
import json
import re
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

import _tmp  # noqa: F401  (chooses where temporary test files go)

SKILL = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SKILL / "scripts"))
import scan_llm_code as scan  # noqa: E402

INDEX = scan.load_check_index(SKILL / "references" / "checks-index.md")


def run_scan(files: dict[str, str], include_tests: bool = False):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for rel, text in files.items():
            p = root / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(textwrap.dedent(text), encoding="utf-8")
        sc = scan.Scanner(root, include_tests=include_tests, index=INDEX)
        meta = sc.run()
        return sc.findings, meta


def rules(findings, rule=None, file_part=None):
    return [f for f in findings if (rule is None or f.rule == rule) and (file_part is None or file_part in f.file.replace("\\", "/"))]


INJECTED_CLIENT = {
    "app/clients.py": """
        import boto3
        from botocore.config import Config
        bedrock = boto3.client("bedrock-runtime", config=Config(read_timeout=120, connect_timeout=5))
    """,
}


class ConsistencyTests(unittest.TestCase):
    def test_index_loaded(self):
        self.assertGreater(len(INDEX), 90)

    def test_reference_headings_match_index(self):
        seen = set()
        for ref in (SKILL / "references").glob("*.md"):
            for m in re.finditer(r"^\*\*([A-Z]{3}-\d{2}) \((P[012])", ref.read_text(encoding="utf-8"), re.M):
                cid, sev = m.group(1), m.group(2)
                seen.add(cid)
                self.assertIn(cid, INDEX, f"{ref.name}: {cid} missing from checks-index.md")
                self.assertEqual(INDEX[cid][0], sev, f"{ref.name}: {cid} default {sev} but index says {INDEX[cid][0]}")
        self.assertEqual(set(INDEX) - seen, set(), "index rows with no explanation in a reference file")

    def test_scanner_rules_exist_in_index(self):
        src = (SKILL / "scripts" / "scan_llm_code.py").read_text(encoding="utf-8")
        used = set(re.findall(r'self\.add\(\s*"([A-Z]{3}-\d{2})"', src))
        self.assertTrue(used)
        self.assertEqual(used - set(INDEX), set())

    def test_no_check_number_gaps(self):
        by_prefix: dict[str, list[int]] = {}
        for cid in INDEX:
            p, n = cid.split("-")
            by_prefix.setdefault(p, []).append(int(n))
        for p, nums in by_prefix.items():
            self.assertEqual(sorted(nums), list(range(1, max(nums) + 1)), f"gap in {p} numbering")

    def test_p0_checks_are_never_emitted_below_p0(self):
        findings, _ = run_scan({
            **INJECTED_CLIENT,
            "app/svc.py": """
                import os, subprocess
                from app.clients import bedrock
                def go(q, body):
                    r = bedrock.converse(modelId="m", messages=[], inferenceConfig={"maxTokens": 10, "temperature": 0})
                    subprocess.run(r, shell=True)
                    exec(r)
                    docs = search(filter=body["filter"])
            """,
        })
        for f in findings:
            if INDEX.get(f.rule, ("P1",))[0] == "P0":
                self.assertEqual(f.severity, "P0", f"{f.rule} emitted as {f.severity}")


class DetectionTests(unittest.TestCase):
    def test_injected_client_file_is_scanned(self):
        findings, meta = run_scan({
            **INJECTED_CLIENT,
            "app/service.py": """
                from app.clients import bedrock
                def answer(q):
                    r = bedrock.converse(modelId="x", messages=[], inferenceConfig={"maxTokens": 100, "temperature": 0})
                    return eval(r["output"]["message"]["content"][0]["text"])
            """,
        })
        self.assertEqual(meta["llm_files"], 2)
        self.assertTrue(rules(findings, "GOV-04", "service.py"))
        self.assertFalse(rules(findings, "REL-01"), "timeout is configured on the shared client")

    def test_eval_in_non_llm_file_is_ignored(self):
        findings, _ = run_scan({"app/calc.py": "def f(x):\n    return eval(x)\n"})
        self.assertFalse(rules(findings, "GOV-04"))

    def test_unbounded_tool_loop_flagged_and_bounded_loop_not(self):
        unbounded = """
            import anthropic
            client = anthropic.Anthropic(timeout=30)
            def run(msgs):
                resp = client.messages.create(model="m", max_tokens=10, messages=msgs, temperature=0)
                while resp.stop_reason == "tool_use":
                    resp = client.messages.create(model="m", max_tokens=10, messages=msgs, temperature=0)
                return resp
        """
        bounded = unbounded.replace('while resp.stop_reason == "tool_use":', 'for step in range(8):\n                    if resp.stop_reason != "tool_use": break')
        f1, _ = run_scan({"a.py": unbounded})
        f2, _ = run_scan({"a.py": bounded})
        self.assertEqual(len(rules(f1, "REL-03")), 1)
        self.assertEqual(rules(f1, "REL-03")[0].severity, "P0")
        self.assertFalse(rules(f2, "REL-03"))

    def test_worker_while_true_not_flagged(self):
        findings, _ = run_scan({"w.py": """
            import anthropic, time
            client = anthropic.Anthropic(timeout=30)
            def main():
                while True:
                    msg = queue.receive_message()
                    time.sleep(1)
        """})
        self.assertFalse(rules(findings, "REL-03"))

    def test_dotnet_tool_loop(self):
        findings, _ = run_scan({"Agent.cs": """
            using OpenAI;
            class A { async Task Run(ChatClient c, CancellationToken ct) {
                var r = await c.CompleteChatAsync(msgs, opts, ct);
                while (r.Value.FinishReason == ChatFinishReason.ToolCalls) { r = await c.CompleteChatAsync(msgs, opts, ct); }
            } }
        """})
        self.assertTrue(rules(findings, "REL-03"))

    def test_dotnet_client_per_call(self):
        findings, _ = run_scan({"Svc.cs": """
            using Azure.AI.OpenAI;
            public class Svc {
                public string Ask(string q) {
                    var client = new AzureOpenAIClient(new Uri("https://x"), cred);
                    return "";
                }
            }
        """})
        self.assertTrue(rules(findings, "SDK-02"))

    def test_request_filter_flagged(self):
        findings, _ = run_scan({**INJECTED_CLIENT, "s.py": """
            from app.clients import bedrock
            def h(body):
                docs = search(filter=body["filter"])
                bedrock.converse(modelId="m", messages=[], inferenceConfig={"maxTokens": 5, "temperature": 0})
        """})
        self.assertEqual(rules(findings, "RAG-01")[0].severity, "P0")

    def test_temperature_and_top_p(self):
        findings, _ = run_scan({"a.py": """
            import anthropic
            c = anthropic.Anthropic(timeout=10)
            c.messages.create(model="m", max_tokens=5, messages=[], temperature=0.2, top_p=0.9)
        """})
        self.assertTrue([f for f in rules(findings, "PRM-05") if "both" in f.message])

    def test_bedrock_inference_profile_and_undated_alias(self):
        findings, _ = run_scan({
            "a.py": 'import anthropic\nM = "claude-sonnet-4-5"\nc = anthropic.Anthropic(timeout=5)\n',
            "b.py": 'import boto3\nM = "us.anthropic.claude-sonnet-4-5-20250929-v1:0"\nb = boto3.client("bedrock-runtime", config=cfg)\n',
        })
        self.assertTrue([f for f in rules(findings, "PRM-07", "a.py") if "snapshot date" in f.message])
        self.assertTrue(rules(findings, "PRM-07", "b.py"), "region-prefixed Bedrock id should be recognised")
        self.assertFalse([f for f in rules(findings, "PRM-07", "b.py") if "snapshot date" in f.message])

    def test_history_growth(self):
        grow = """
            from openai import OpenAI
            client = OpenAI(timeout=20)
            HISTORY = []
            def chat(t):
                HISTORY.append({"role": "user", "content": t})
                return client.chat.completions.create(model="m", max_tokens=5, temperature=0, messages=HISTORY)
        """
        f1, _ = run_scan({"c.py": grow})
        f2, _ = run_scan({"c.py": grow.replace("messages=HISTORY", "messages=HISTORY[-10:]")})
        self.assertTrue(rules(f1, "PRM-12"))
        self.assertFalse(rules(f2, "PRM-12"))

    def test_local_agent_message_list_not_flagged_as_history(self):
        findings, _ = run_scan({"a.py": """
            import anthropic
            client = anthropic.Anthropic(timeout=30)
            def run(t):
                msgs = [{"role": "user", "content": t}]
                for step in range(5):
                    r = client.messages.create(model="m", max_tokens=5, messages=msgs, temperature=0)
                    msgs.append({"role": "assistant", "content": r.content})
        """})
        self.assertFalse(rules(findings, "PRM-12"))

    def test_cache_busting_system_prompt(self):
        findings, _ = run_scan({"c.py": """
            import datetime
            from openai import OpenAI
            client = OpenAI(timeout=20)
            system = f"Today is {datetime.datetime.now()}. You are a helpful bot."
        """})
        self.assertTrue(rules(findings, "PRM-08"))

    def test_image_generation_invoke_model_needs_no_max_tokens(self):
        findings, _ = run_scan({**INJECTED_CLIENT, "img.py": """
            import json
            from app.clients import bedrock
            def gen(p):
                body = {"taskType": "TEXT_IMAGE", "textToImageParams": {"text": p}}
                r = bedrock.invoke_model(modelId="amazon.nova-canvas-v1:0", body=json.dumps(body))
                return json.loads(r["body"].read())
        """})
        self.assertFalse(rules(findings, "PRM-06", "img.py"))
        self.assertFalse(rules(findings, "PRM-04", "img.py"), "parsing the HTTP envelope is not parsing model text")

    def test_media_without_size_control(self):
        base = """
            import base64
            from app.clients import bedrock
            def look(image):
                content = [{"image": {"format": "png", "source": {"bytes": image}}}]
                return bedrock.converse(modelId="m", messages=[{"role": "user", "content": content}], inferenceConfig={"maxTokens": 5, "temperature": 0})
        """
        f1, _ = run_scan({**INJECTED_CLIENT, "v.py": base})
        f2, _ = run_scan({**INJECTED_CLIENT, "v.py": base.replace("def look(image):", "def look(image):\n                image = prepare_image(image)")})
        self.assertTrue(rules(f1, "MMD-01"))
        self.assertFalse(rules(f2, "MMD-01"))


class FalsePositiveTests(unittest.TestCase):
    def test_env_ignored_by_root_gitignore_even_with_nested_gitignore(self):
        findings, _ = run_scan({
            ".gitignore": ".env\n.env.*\n!.env.example\n",
            ".ruff_cache/.gitignore": "*\n",
            "zz/.gitignore": "*.log\n",
            ".env": "X=1\n",
            ".env.example": "X=\n",
        })
        self.assertFalse(rules(findings, "GOV-01"))

    def test_env_wildcard_pattern(self):
        findings, _ = run_scan({".gitignore": ".env*\n", ".env": "X=1\n", ".env.local": "X=1\n"})
        self.assertFalse(rules(findings, "GOV-01"))

    def test_env_not_ignored_is_flagged(self):
        findings, _ = run_scan({".gitignore": "*.log\n", ".env": "X=1\n"})
        self.assertTrue(rules(findings, "GOV-01"))

    def test_generic_secret_in_tests_skipped_but_provider_key_still_found(self):
        fake_conn = "Server=db;User=" + "u" * 8 + ";Password=" + "q" * 12
        fake_key = "sk-" + "ant-" + "A1b2C3d4" * 4
        files = {
            "tests/test_db.py": f's = settings(connection_string="{fake_conn}")\n',
            "tests/test_client.py": f'KEY = "{fake_key}"\n',
        }
        findings, _ = run_scan(files)
        self.assertFalse(rules(findings, "GOV-01", "test_db.py"))
        self.assertTrue(rules(findings, "GOV-01", "test_client.py"))
        findings, _ = run_scan(files, include_tests=True)
        self.assertTrue(rules(findings, "GOV-01", "test_db.py"))

    def test_requirements_in_and_lockfile(self):
        findings, _ = run_scan({"requirements.in": "anthropic\nopenai\n"})
        self.assertFalse(rules(findings, "SDK-01"))
        pyproject = '[project]\nname = "x"\nclassifiers = ["a"]\ndependencies = ["anthropic>=0.30", "requests>=2"]\n'
        findings, _ = run_scan({"pyproject.toml": pyproject})
        self.assertEqual([f.message.split("'")[1] for f in rules(findings, "SDK-01")], ["anthropic"])
        findings, _ = run_scan({"pyproject.toml": pyproject, "uv.lock": "version = 1\n"})
        self.assertFalse(rules(findings, "SDK-01"))

    def test_client_factory_is_not_per_call_construction(self):
        findings, _ = run_scan({"c.py": """
            import boto3
            def runtime_client(settings):
                return boto3.client("bedrock-runtime", config=settings.cfg)
        """})
        self.assertFalse(rules(findings, "SDK-02"))


class RegisterAndOutputTests(unittest.TestCase):
    def test_debt_orphans_both_directions(self):
        findings, _ = run_scan({
            "a.py": "import anthropic\nc = anthropic.Anthropic(timeout=5)\n# TECH-DEBT(LLM-001): x\n# TECH-DEBT(LLM-003): y\n",
            "docs/TECH_DEBT.md": "| ID | T |\n|---|---|\n| LLM-001 | ok |\n| LLM-002 | stale |\n\n## Closed items\n| LLM-007 | done |\n",
        })
        msgs = " ".join(f.message for f in rules(findings, "GOV-12"))
        self.assertIn("LLM-003", msgs)   # marker without entry
        self.assertIn("LLM-002", msgs)   # entry without marker
        self.assertNotIn("LLM-007", msgs)  # closed entries need no marker
        self.assertNotIn("LLM-001", msgs)

    def test_inline_suppression(self):
        findings, meta = run_scan({"r.py": "import requests\nrequests.get(u)  # llm-review: ignore[REL-01]\nrequests.get(u)\n"
                                           "# llm-review: ignore\nrequests.get(u)\nrequests.get(u)  # llm-review: ignore[PRM-05]\n"})
        self.assertEqual([f.line for f in rules(findings, "REL-01")], [3, 6])
        self.assertEqual(meta["suppressed_inline"], 2)

    def test_iac_basic_rules(self):
        findings, _ = run_scan({
            "main.tf": 'resource "aws_iam_policy" "p" {\n  policy = jsonencode({ "Action": "*" })\n}\n'
                       'resource "aws_cloudwatch_log_group" "g" {\n  name = "x"\n}\n',
            "main.bicep": "param apiKey string\nresource s 'x' = { properties: { allowBlobPublicAccess: true } }\n",
        })
        self.assertEqual(rules(findings, "IAC-03")[0].severity, "P0")
        self.assertTrue(rules(findings, "IAC-13"))
        self.assertEqual(rules(findings, "IAC-06")[0].severity, "P0")
        self.assertTrue(rules(findings, "IAC-04"))

    def test_large_file_reported(self):
        findings, meta = run_scan({"big.py": "x = 1\n" * 200_000})
        self.assertIn("big.py", meta["skipped_large_files"])

    def test_cli_json_baseline_and_sarif(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            root.mkdir()
            (root / "r.py").write_text("import requests\nrequests.get(u)\n", encoding="utf-8")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = scan.main([str(root), "--format", "json", "--fail-on", "P1"])
            self.assertEqual(code, 1)
            baseline = Path(tmp) / "baseline.json"
            baseline.write_text(out.getvalue(), encoding="utf-8")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = scan.main([str(root), "--format", "json", "--fail-on", "P1", "--baseline", str(baseline)])
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(out.getvalue())["findings"], [])
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                scan.main([str(root), "--format", "sarif"])
            sarif = json.loads(out.getvalue())
            self.assertEqual(sarif["version"], "2.1.0")
            self.assertEqual(sarif["runs"][0]["results"][0]["ruleId"], "REL-01")


if __name__ == "__main__":
    unittest.main()
