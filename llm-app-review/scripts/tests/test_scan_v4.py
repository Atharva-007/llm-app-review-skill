"""Tests for the v4 scanner additions: AI-generated-code leads, TypeScript, Java/Spring AI, policy documents,
and the 'every hit is a lead' rule. Run: python -B -m unittest discover -s scripts/tests -v"""
from __future__ import annotations

import json
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

import _tmp  # noqa: F401

SKILL = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SKILL / "scripts"))
import scan_llm_code as scan  # noqa: E402
import detect_project as dp  # noqa: E402

INDEX = scan.load_check_index(SKILL / "references" / "checks-index.md")


def run_scan(files: dict[str, str]):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for rel, text in files.items():
            p = root / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(textwrap.dedent(text), encoding="utf-8")
        sc = scan.Scanner(root, index=INDEX)
        sc.run()
        return sc.findings


def r(findings, rule, part=None):
    return [f for f in findings if f.rule == rule and (part is None or part in f.file.replace("\\", "/"))]


class LeadRuleTests(unittest.TestCase):
    def test_every_finding_is_a_lead(self):
        findings = run_scan({"a.py": "import requests\nrequests.get(u)\n"})
        self.assertTrue(findings)
        self.assertTrue(all(f.status == "lead" for f in findings))

    def test_detector_references_all_exist(self):
        refs = set(dp.ALWAYS_REFERENCES) | set(dp.STACK_REFERENCES.values())
        for v in dp.TYPE_REFERENCES.values():
            refs |= set(v)
        missing = [x for x in refs if not (SKILL / "references" / x).exists()]
        self.assertEqual(missing, [])


class AiGeneratedCodeTests(unittest.TestCase):
    def test_assert_free_python_tests_are_leads_not_blockers(self):
        findings = run_scan({"tests/test_a.py": """
            import pytest
            def test_nothing():
                x = 1 + 1
            def test_real():
                assert 2 == 1 + 1
            def test_raises():
                with pytest.raises(ValueError):
                    int("x")
            class T(__import__("unittest").TestCase):
                def test_self(self):
                    self.assertEqual(1, 1)
        """})
        hits = r(findings, "AIG-04")
        self.assertEqual(len(hits), 1)
        self.assertIn("1 test function", hits[0].message)
        self.assertEqual(hits[0].status, "lead")
        self.assertEqual(hits[0].confidence, "low")

    def test_js_tests_without_expect(self):
        findings = run_scan({"src/a.test.ts": "it('does a thing', () => {\n  const x = 1\n})\nit('checks', () => { expect(1).toBe(1) })\n"})
        self.assertEqual(len(r(findings, "AIG-04")), 1)

    def test_stubs_placeholders_todos_in_product_code_only(self):
        findings = run_scan({
            "app/svc.py": "# TODO: handle auth\nAPI_KEY = 'your-api-key-here'\ndef f():\n    raise NotImplementedError\n",
            "tests/test_x.py": "# TODO: more tests\ndef test_a():\n    assert True\n",
        })
        msgs = " ".join(f.message for f in r(findings, "AIG-03", "app/svc.py"))
        self.assertIn("stub", msgs)
        self.assertIn("Placeholder", msgs)
        self.assertIn("TODO", msgs)
        self.assertFalse(r(findings, "AIG-03", "tests/"))

    def test_legacy_api_is_a_lead_needing_verification(self):
        findings = run_scan({"a.py": "import openai\nr = openai.ChatCompletion.create(model='gpt-4o', messages=[])\n"})
        hit = r(findings, "AIG-02")
        self.assertTrue(hit)
        self.assertIn("verify", hit[0].message.lower())

    def test_unused_dependency_lead_and_alias_awareness(self):
        findings = run_scan({"requirements.txt": "requests==2.0\nPillow==10.0\nleftpad-ai==0.1\n", "a.py": "import requests\nfrom PIL import Image\n"})
        hit = r(findings, "AIG-01")
        self.assertEqual(len(hit), 1)
        self.assertIn("leftpad-ai", hit[0].message)
        self.assertNotIn("Pillow", hit[0].message)

    def test_policy_document_wildcard(self):
        findings = run_scan({"infra/role-policy.json": json.dumps({"Statement": [{"Effect": "Allow", "Action": "*", "Resource": "*"}]})})
        self.assertTrue(r(findings, "IAC-03"))
        ok = run_scan({"infra/role-policy.json": json.dumps({"Statement": [{"Effect": "Allow", "Action": "s3:GetObject", "Resource": "arn:aws:s3:::b/*"}]})})
        self.assertFalse(r(ok, "IAC-03"))


class TypeScriptRuleTests(unittest.TestCase):
    TS_AGENT = """
        import { generateText } from 'ai'
        import OpenAI from 'openai'
        export async function POST(req: Request) {
          const client = new OpenAI({ dangerouslyAllowBrowser: true })
          const r = await generateText({ model: x, prompt: 'hi', temperature: 0.2, topP: 0.9 })
          eval(r.text)
          let res = await client.chat.completions.create({ model: 'gpt-4o', messages: [] })
          while (res.choices[0].finish_reason === 'tool_calls') { res = await client.chat.completions.create({ model: 'gpt-4o', messages: [] }) }
        }
    """

    def test_flags_each_ts_risk(self):
        f = run_scan({"app/api/chat/route.ts": self.TS_AGENT, ".env": "NEXT_PUBLIC_OPENAI_API_KEY=abc\n", ".gitignore": ".env\n"})
        for rule in ("GOV-01", "GOV-04", "REL-03", "REL-01", "PRM-05", "PRM-06", "SDK-02"):
            self.assertTrue(r(f, rule, "route.ts") or r(f, rule, ".env"), rule)
        self.assertTrue(any("NEXT_PUBLIC" in x.message for x in r(f, "GOV-01")))
        self.assertTrue(any(x.severity == "P0" for x in r(f, "GOV-01") if "dangerouslyAllowBrowser" in x.message))

    def test_legacy_maxsteps_is_flagged_as_lead(self):
        f = run_scan({"a.ts": "import { generateText } from 'ai'\nexport const r = () => generateText({ model: m, prompt: 'x', maxSteps: 5, maxOutputTokens: 10 })\n"})
        self.assertTrue(r(f, "AGT-11", "a.ts"))

    def test_bounded_ts_loop_and_clean_call_not_flagged(self):
        f = run_scan({"src/a.ts": """
            import { generateText, isStepCount } from 'ai'
            export async function run() {
              return generateText({ model: m, prompt: 'x', maxOutputTokens: 400, temperature: 0, stopWhen: isStepCount(5), abortSignal: AbortSignal.timeout(30000) })
            }
        """})
        for rule in ("REL-03", "AGT-11", "PRM-05", "PRM-06", "GOV-04"):
            self.assertFalse(r(f, rule, "a.ts"), rule)

    def test_non_llm_ts_file_is_ignored(self):
        f = run_scan({"src/util.ts": "export function f(x: string) { return eval(x) }\nwhile (true) { break }\n"})
        self.assertFalse(r(f, "GOV-04"))
        self.assertFalse(r(f, "REL-03"))

    def test_bedrock_js_client_without_handler(self):
        f = run_scan({"a.ts": "import { BedrockRuntimeClient } from '@aws-sdk/client-bedrock-runtime'\nconst c = new BedrockRuntimeClient({ region: 'us-east-1' })\n"})
        self.assertTrue(r(f, "REL-01"))
        ok = run_scan({"a.ts": "import { BedrockRuntimeClient } from '@aws-sdk/client-bedrock-runtime'\nconst c = new BedrockRuntimeClient({ requestHandler: new NodeHttpHandler({ requestTimeout: 60000 }) })\n"})
        self.assertFalse(r(ok, "REL-01"))


class McpAndUnknownFrameworkTests(unittest.TestCase):
    MCP = """
        import pathlib
        from mcp.server.fastmcp import FastMCP
        mcp = FastMCP("x")
        BASE = pathlib.Path("/srv")

        @mcp.tool()
        def read_file(path: str) -> str:
            \"\"\"Read a file.\"\"\"
            return (BASE / path).read_text()

        @mcp.tool()
        def lookup(customer_id: str, bearer_token: str) -> dict:
            return {}

        if __name__ == "__main__":
            mcp.run(transport="streamable-http", host="0.0.0.0")
    """

    def test_mcp_rules_fire(self):
        f = run_scan({"server.py": self.MCP})
        self.assertTrue(r(f, "MCP-04", "server.py"))
        self.assertTrue(r(f, "MCP-01", "server.py"))
        self.assertTrue(r(f, "MCP-03", "server.py"))
        self.assertTrue(all(x.status == "lead" for x in f))

    def test_safe_mcp_tool_not_flagged(self):
        f = run_scan({"server.py": """
            from mcp.server.fastmcp import FastMCP
            mcp = FastMCP("x")
            ALLOWED = {"a": 1}

            @mcp.tool()
            def get_setting(name: str) -> str:
                if name not in ALLOWED:
                    raise ValueError("no")
                return str(ALLOWED[name])

            if __name__ == "__main__":
                mcp.run()
        """})
        for rule in ("MCP-01", "MCP-03", "MCP-04"):
            self.assertFalse(r(f, rule), rule)

    def test_exec_of_variable_in_handler_of_unrecognised_framework(self):
        f = run_scan({"app.py": "import novaflow as nf\nfrom fastapi import FastAPI\napp = FastAPI()\n@app.post('/run')\ndef run(req):\n    code = nf.go(req)\n    exec(code)\n"})
        self.assertTrue(r(f, "GOV-04", "app.py"))
        ok = run_scan({"util.py": "def f(code):\n    exec(code)\n"})
        self.assertFalse(r(ok, "GOV-04"))  # no web handler: not flagged

    def test_java_model_sql_executed_and_owner_datasource(self):
        f = run_scan({
            "src/main/java/A.java": "import org.springframework.ai.chat.client.ChatClient;\nclass A { Object f(String q){ String sql = chat.call(q); return jdbc.queryForList(sql); } }\n",
            "src/main/resources/application.properties": "spring.datasource.username=app_owner\nspring.ai.openai.api-key=${KEY}\n",
        })
        self.assertTrue(r(f, "SQL-02", "A.java"))
        self.assertTrue(r(f, "SQL-01", "application.properties"))
        ok = run_scan({"src/main/resources/application.properties": "spring.datasource.username=readonly_reports\nspring.ai.openai.api-key=${KEY}\n"})
        self.assertFalse(r(ok, "SQL-01"))


class SecretNameNoiseTests(unittest.TestCase):
    def test_names_and_constants_are_not_secrets_but_real_looking_values_are(self):
        noisy = run_scan({"a.py": 'TOKEN = "HAPPYKITCHEN_CATALOG_TOKEN_SECRET_ID"\nPDF_PASSWORD_PROTECTED = "password_protected_pdf"\nsecret = "my-long-kebab-case-name"\n'})
        self.assertFalse(r(noisy, "GOV-01"))
        real = run_scan({"a.py": 'api_token = "Zk3Qx9Lm2PaV7wTn8RbYc4Hd"\npassword = "S3cureP4ssw0rdValue99"\n'})
        self.assertEqual(len(r(real, "GOV-01")), 2)


class HeldOutRuleTests(unittest.TestCase):
    """Rules added after the held-out measurement; each has a firing and a non-firing case."""

    def test_request_chain_into_retrieval_filter(self):
        f = run_scan({"a.py": 'from openai import OpenAI\nclient = OpenAI(timeout=5)\ndef q():\n    where = request.json["where"]\n    return col.query(where=where)\n'})
        self.assertTrue(r(f, "RAG-01"))
        ok = run_scan({"a.py": 'from openai import OpenAI\nclient = OpenAI(timeout=5)\ndef q(user):\n    where = {"tenant": user.tenant}\n    return col.query(where=where)\n'})
        self.assertFalse(r(ok, "RAG-01"))

    def test_model_sql_in_variable_executed_by_cursor_or_db(self):
        f = run_scan({"a.py": "from anthropic import Anthropic\nclient = Anthropic(timeout=5)\ndef ask(q):\n    query = client.messages.create(model='m', max_tokens=5, messages=[]).content[0].text\n    return db.execute(query).fetchall()\n"})
        self.assertTrue(r(f, "SQL-02"))
        ok = run_scan({"a.py": "from anthropic import Anthropic\nclient = Anthropic(timeout=5)\ndef n():\n    return db.execute('SELECT 1').fetchall()\n"})
        self.assertFalse(r(ok, "SQL-02"))

    def test_langchain_code_tools_and_unbounded_executor(self):
        f = run_scan({"a.py": "from langchain.agents import AgentExecutor\nfrom langchain_experimental.tools import PythonREPLTool\ntools = [PythonREPLTool()]\nex = AgentExecutor(agent=a, tools=tools)\n"})
        self.assertTrue(r(f, "GOV-04"))
        self.assertTrue(r(f, "REL-03"))
        ok = run_scan({"a.py": "from langchain.agents import AgentExecutor\nex = AgentExecutor(agent=a, tools=[], max_iterations=4, max_execution_time=30)\n"})
        self.assertFalse(r(ok, "REL-03"))

    def test_express_html_response_with_interpolation(self):
        f = run_scan({"s.ts": "import OpenAI from 'openai'\nconst c = new OpenAI()\napp.post('/a', async (req, res) => {\n  const r = await c.chat.completions.create({model:'m'})\n  res.send(`<div>${r.choices[0].message.content}</div>`)\n})\n"})
        self.assertTrue([x for x in r(f, "GOV-04") if "HTML response" in x.message])
        ok = run_scan({"s.ts": "import OpenAI from 'openai'\nconst c = new OpenAI()\napp.post('/a', async (req, res) => {\n  res.json({ text: 'x' })\n})\n"})
        self.assertFalse([x for x in r(ok, "GOV-04") if "HTML response" in x.message])

    def test_ts_ai_imports_with_subpaths_are_recognised(self):
        for imp in ("from 'openai/helpers/zod'", "from '@langchain/core/messages'", "from '@modelcontextprotocol/sdk/server/mcp.js'",
                    "from '@anthropic-ai/sdk/resources'", "from 'ai/rsc'"):
            self.assertTrue(scan.TS_LLM_IMPORT.search(f"import x {imp}"), imp)
        for imp in ("from 'airbnb-utils'", "from 'openai-fake-lookalike'", "from 'react'"):
            self.assertFalse(scan.TS_LLM_IMPORT.search(f"import x {imp}"), imp)

    def test_typescript_mcp_token_and_path_rules(self):
        src = ("import { McpServer } from '@modelcontextprotocol/sdk/server/mcp.js'\nimport { readFile } from 'node:fs/promises'\nconst server = new McpServer({})\n"
               "server.registerTool('a', { inputSchema: { path: z.string() } }, async ({ path }) => { await readFile('/srv/' + path, 'utf8') })\n"
               "server.registerTool('b', { inputSchema: { token: z.string() } }, async ({ token }) => { return 1 })\n")
        f = run_scan({"server.ts": src})
        self.assertTrue(r(f, "MCP-04", "server.ts"))
        self.assertTrue(r(f, "MCP-01", "server.ts"))
        safe = ("import { McpServer } from '@modelcontextprotocol/sdk/server/mcp.js'\nconst server = new McpServer({})\n"
                "server.registerTool('a', { inputSchema: { name: z.string() } }, async ({ name }) => { return ALLOWED[name] })\n")
        ok = run_scan({"server.ts": safe})
        self.assertFalse(r(ok, "MCP-04"))
        self.assertFalse(r(ok, "MCP-01"))


class JavaRuleTests(unittest.TestCase):
    JAVA = """
        import org.springframework.ai.chat.client.ChatClient;
        import dev.langchain4j.service.AiServices;
        class Svc {
          Object build(Model m, Tools t) {
            var s = AiServices.builder(Assistant.class).chatModel(m).tools(t).build();
            var model = OpenAiChatModel.builder().apiKey(k).logRequests(true).build();
            engine.eval(answer);
            jdbc.query("select * from t where n = '" + userText + "'", mapper);
            mono.block();
            return s;
          }
        }
    """

    def test_flags_each_java_risk(self):
        f = run_scan({"src/main/java/Svc.java": self.JAVA + "\nimport reactor.core.publisher.Mono;\n",
                      "src/main/resources/application.properties": "spring.ai.openai.api-key=sk-" "abcdefghijklmnopqrstuvwxyz123456\nspring.ai.chat.observations.log-prompt=true\nspring.ai.retry.max-attempts=10\n"})
        for rule, part in (("GOV-04", "Svc.java"), ("SQL-02", "Svc.java"), ("AGT-11", "Svc.java"), ("GOV-05", "Svc.java"), ("REL-01", "Svc.java"),
                           ("GOV-01", "application.properties"), ("GOV-05", "application.properties"), ("REL-02", "application.properties")):
            self.assertTrue(r(f, rule, part), (rule, part))

    def test_clean_java_and_config(self):
        f = run_scan({
            "src/main/java/Ok.java": """
                import org.springframework.ai.chat.client.ChatClient;
                class Ok { String ask(ChatClient c, String q) { return c.prompt().user(q).call().content(); } }
            """,
            "src/main/resources/application.yml": "spring:\n  ai:\n    retry:\n      max-attempts: 2\n",
        })
        for rule in ("GOV-04", "SQL-02", "AGT-11", "GOV-05", "REL-02", "GOV-01"):
            self.assertFalse(r(f, rule), rule)

    def test_non_ai_java_ignored(self):
        f = run_scan({"A.java": "class A { void f(){ Runtime.getRuntime().exec(\"ls\"); } }\n"})
        self.assertFalse(r(f, "GOV-04"))


if __name__ == "__main__":
    unittest.main()
