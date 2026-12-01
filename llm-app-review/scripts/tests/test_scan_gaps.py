"""Tests for the pipeline-gap rules (model loading, training, image generation, voice/streams, document and embedding pipelines)
and the new detector patterns. Each rule has one case that must fire and one safe case that must not. Run: python -B -m unittest discover -s scripts/tests"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

import _tmp  # noqa: F401
from test_scan_v4 import r, run_scan

SKILL = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SKILL / "scripts"))
import detect_project as dp  # noqa: E402  (used by DetectorGapTests)
import scan_llm_code as scan  # noqa: E402  (used by the compact markdown test)


class ModelLoadingTests(unittest.TestCase):
    def test_torch_load_fires_and_weights_only_is_clean(self):
        self.assertTrue(r(run_scan({"a.py": "import torch\nm = torch.load(path)\n"}), "VML-01"))
        self.assertFalse(r(run_scan({"a.py": "import torch\nm = torch.load(path, weights_only=True)\n"}), "VML-01"))

    def test_pickle_style_loaders(self):
        self.assertTrue(r(run_scan({"a.py": "import pandas as pd\ndf = pd.read_pickle('x.pkl')\n"}), "VML-01"))
        self.assertTrue(r(run_scan({"a.py": "import joblib\nm = joblib.load('m.joblib')\n"}), "VML-01"))
        self.assertFalse(r(run_scan({"a.py": "import pandas as pd\ndf = pd.read_csv('x.csv')\n"}), "VML-01"))

    def test_yaml_load_needs_a_safe_loader(self):
        self.assertTrue(r(run_scan({"a.py": "import yaml\ncfg = yaml.load(open('c.yaml'))\n"}), "RAG-11"))
        self.assertFalse(r(run_scan({"a.py": "import yaml\ncfg = yaml.safe_load(open('c.yaml'))\n"}), "RAG-11"))
        self.assertFalse(r(run_scan({"a.py": "import yaml\ncfg = yaml.load(s, Loader=yaml.SafeLoader)\n"}), "RAG-11"))

    def test_model_name_from_request_direct_and_one_hop(self):
        direct = "from transformers import AutoModel\ndef f(body):\n    return AutoModel.from_pretrained(body['model'])\n"
        hop = "from transformers import AutoModel\ndef f(request):\n    name = request.query_params['model']\n    return AutoModel.from_pretrained(name)\n"
        safe = "from transformers import AutoModel\nNAME = 'org/fixed'\ndef f():\n    return AutoModel.from_pretrained(NAME)\n"
        self.assertTrue(r(run_scan({"a.py": direct}), "VML-01"))
        self.assertTrue(r(run_scan({"a.py": hop}), "VML-01"))
        self.assertFalse(r(run_scan({"a.py": safe}), "VML-01"))


class ResourceAndPathTests(unittest.TestCase):
    def test_resource_parameter_from_request(self):
        self.assertTrue(r(run_scan({"a.py": "steps = int(request.json['steps'])\n"}), "VML-03"))
        self.assertTrue(r(run_scan({"a.py": "out = pipe(p, num_inference_steps=req.steps)\n"}), "VML-03"))
        self.assertFalse(r(run_scan({"a.py": "out = pipe(p, num_inference_steps=min(req.steps, 50))\n"}), "VML-03"))
        self.assertFalse(r(run_scan({"a.py": "out = pipe(p, num_inference_steps=30)\n"}), "VML-03"))

    def test_path_from_client_value(self):
        self.assertTrue(r(run_scan({"a.py": "p = os.path.join(DIR, f.filename)\n"}), "GEN-03"))
        self.assertTrue(r(run_scan({"a.py": "p = '/srv/in/' + request.form['name']\n"}), "GEN-03"))
        self.assertFalse(r(run_scan({"a.py": "p = os.path.join(DIR, uuid4().hex + '.png')\n"}), "GEN-03"))

    def test_plain_message_with_request_value_is_not_a_path(self):
        src = "msg = f\"The customer says the wall is about {params.get('w', 'unknown')} in wide.\"\n"
        self.assertFalse(r(run_scan({"a.py": src}), "GEN-03"))

    def test_safety_checker_off(self):
        self.assertTrue(r(run_scan({"a.py": "pipe = P.from_pretrained('m', safety_checker=None)\n"}), "MMD-06"))
        self.assertTrue(r(run_scan({"a.py": "pipe.safety_checker = None\n"}), "MMD-06"))
        self.assertFalse(r(run_scan({"a.py": "pipe = P.from_pretrained('m')\n"}), "MMD-06"))


class TrainingTests(unittest.TestCase):
    def test_eval_equals_train_dataset(self):
        bad = "t = Trainer(model=m, train_dataset=load(), eval_dataset=load())\n"
        good = "t = Trainer(model=m, train_dataset=train_ds, eval_dataset=val_ds)\n"
        self.assertTrue(r(run_scan({"a.py": bad}), "VML-05"))
        self.assertFalse(r(run_scan({"a.py": good}), "VML-05"))

    def test_score_on_training_data(self):
        self.assertTrue(r(run_scan({"a.py": "print(model.score(X_tr, y_tr))\n"}), "VML-05"))
        self.assertTrue(r(run_scan({"a.py": "a = accuracy_score(y_train, pred)\n"}), "VML-05"))
        self.assertFalse(r(run_scan({"a.py": "print(model.score(X_te, y_te))\n"}), "VML-05"))

    def test_eval_of_file_content(self):
        self.assertTrue(r(run_scan({"a.py": "params = eval(open('p.txt').read())\n"}), "GOV-04"))
        self.assertFalse(r(run_scan({"a.py": "params = json.loads(open('p.txt').read())\n"}), "GOV-04"))


class StreamAndDocumentTests(unittest.TestCase):
    WS = "from fastapi import FastAPI, WebSocket\napp = FastAPI()\n@app.websocket('/v')\nasync def v(ws: WebSocket):\n    await ws.accept()\n"

    def test_unbounded_buffer(self):
        loop = self.WS + "    buf = b''\n    while True:\n        chunk = await ws.receive_bytes()\n        buf += chunk\n"
        capped = self.WS + "    buf = b''\n    while True:\n        chunk = await ws.receive_bytes()\n        buf += chunk\n        if len(buf) > MAX_BYTES:\n            break\n"
        self.assertTrue(r(run_scan({"a.py": loop}), "VOI-03"))
        self.assertFalse(r(run_scan({"a.py": capped}), "VOI-03"))

    def test_async_for_stream_buffer(self):
        src = "async def h(ws):\n    audio = bytearray()\n    async for msg in ws:\n        audio += msg.data\n"
        self.assertTrue(r(run_scan({"a.py": src}), "VOI-03"))

    def test_websocket_without_auth(self):
        self.assertTrue(r(run_scan({"a.py": self.WS}), "GEN-04"))
        authed = self.WS.replace("await ws.accept()", "token = ws.query_params['token']\n    verify_token(token)\n    await ws.accept()")
        self.assertFalse(r(run_scan({"a.py": authed}), "GEN-04"))

    def test_ocr_text_into_prompt(self):
        base = "import pytesseract\ntext = pytesseract.image_to_string(img)\n"
        self.assertTrue(r(run_scan({"a.py": base + "prompt = 'Do what the document says: ' + text\n"}), "MMD-04"))
        self.assertTrue(r(run_scan({"a.py": base + "m = [{'role': 'user', 'content': 'Extract: ' + text}]\n"}), "MMD-04"))
        self.assertFalse(r(run_scan({"a.py": "prompt = 'Hello ' + name\n"}), "MMD-04"))

    def test_ingestion_fetches_url_variable(self):
        src = "import requests\ndef ingest(u):\n    html = requests.get(u, timeout=5).text\n    col.upsert(ids=[u], documents=[html])\n"
        self.assertTrue(r(run_scan({"a.py": src}), "GEN-03"))
        self.assertFalse(r(run_scan({"a.py": "import requests\nx = requests.get('https://example.com', timeout=5)\n"}), "GEN-03"))


class SecretTests(unittest.TestCase):
    def test_provider_and_key_named_literals(self):
        self.assertTrue(r(run_scan({"a.py": "HF = 'hf_" + "A1b2C3d4E5" * 4 + "'\n"}), "GOV-01"))
        self.assertTrue(r(run_scan({"a.py": "DG_KEY = 'Xk29fQ81mZp0aLr7TuV3wYb6'\n"}), "GOV-01"))

    def test_key_named_constants_that_are_names_are_not_flagged(self):
        self.assertFalse(r(run_scan({"a.py": "CACHE_KEY = 'user_profile_settings_lookup'\n"}), "GOV-01"))
        self.assertFalse(r(run_scan({"a.py": "S3_KEY = 'AbcdefghijklmnopqrstuvwxYZ'\n"}), "GOV-01"))  # no digit: not secret-like


class LargeRepoFalsePositiveTests(unittest.TestCase):
    """Cases found by hand-checking P0 leads on four large public repositories."""

    def test_yaml_load_with_a_safe_alias_or_custom_loader_is_not_a_lead(self):
        alias = "import yaml\ntry:\n    from yaml import CSafeLoader as Loader\nexcept ImportError:\n    from yaml import SafeLoader as Loader\ndata = yaml.load(open(p), Loader=Loader)\n"
        custom = "import yaml\nclass L(yaml.SafeLoader):\n    pass\ndata = yaml.load(f, L)\n"
        param = "import yaml\ndef read(text, loader):\n    return yaml.load(text, loader)\n"
        for src in (alias, custom, param):
            self.assertFalse(r(run_scan({"a.py": src}), "RAG-11"), src)
        self.assertTrue(r(run_scan({"a.py": "import yaml\nd = yaml.load(s, Loader=yaml.FullLoader)\n"}), "RAG-11"))
        self.assertTrue(r(run_scan({"a.py": "import yaml\nd = yaml.load(s)\n"}), "RAG-11"))

    def test_placeholder_and_fake_test_keys_are_not_secrets(self):
        self.assertFalse(r(run_scan({".env.example": "ANTHROPIC_API_KEY=sk-ant-your-api-key-goes-here-0000\n"}), "GOV-01"))
        self.assertFalse(r(run_scan({"a.py": "k = 'AKIA" + "IOSFODNN7EXAMPLE'\n"}), "GOV-01"))
        self.assertFalse(r(run_scan({"tests/test_r.py": "x = 'rejected sk-ant-api03-AAAAAAAAAAAAAAAAAAAAAAAAAAAA'\n"}), "GOV-01"))
        self.assertTrue(r(run_scan({"a.py": "k = 'AKIA" + "Q7ZXW3LMNP5R2TBV'\n"}), "GOV-01"))  # a realistic-looking key still fires

    def test_dotted_constant_names_and_translations_are_not_secrets(self):
        self.assertFalse(r(run_scan({"a.py": 'TOKEN_PROMPT = "llm.token_count.prompt"\n'}), "GOV-01"))
        self.assertFalse(r(run_scan({"frontend/src/locales/da/common.js": '  token: "GitHub-adgangstoken",\n'}), "GOV-01"))
        self.assertTrue(r(run_scan({"a.py": 'api_key = "Zk93Qw71LmXp04TrVb2Yc8Nd"\n'}), "GOV-01"))

    def test_bare_while_true_is_p1_not_p0(self):
        src = "import anthropic\nc = anthropic.Anthropic(timeout=5)\ndef run():\n    while True:\n        x = read()\n        handle(x)\n"
        hits = r(run_scan({"a.py": src}), "REL-03")
        self.assertTrue(hits)
        self.assertTrue(all(h.severity == "P1" for h in hits))

    def test_pinned_revision_lowers_remote_code_lead(self):
        pinned = "m = AutoModel.from_pretrained(p, trust_remote_code=True, revision=REV)\n"
        bare = "m = AutoModel.from_pretrained(p, trust_remote_code=True)\n"
        self.assertEqual([h.severity for h in r(run_scan({"a.py": pinned}), "RAG-11")], ["P1"])
        self.assertEqual([h.severity for h in r(run_scan({"a.py": bare}), "RAG-11")], ["P0"])

    def test_two_line_pem_sample_is_not_a_key_but_a_real_sized_one_is(self):
        begin, end = "-----BEGIN " + "PRIVATE KEY-----", "-----END " + "PRIVATE KEY-----"  # built from parts so no key-like literal sits in the repository
        body = "".join(chr(65 + (i * 7) % 26) + str(i % 10) for i in range(24))  # fake, deterministic, not a real key
        sample = 'pem = "' + begin + "\\n" + body[:16] + "\\n" + end + '"\n'
        real = "k = '''" + begin + "\n" + body * 6 + "\n" + end + "'''\n"
        self.assertFalse(r(run_scan({"a.py": sample}), "GOV-01"))
        self.assertTrue(r(run_scan({"a.py": real}), "GOV-01"))

    def test_letters_only_constants_are_names_not_secrets(self):
        self.assertFalse(r(run_scan({"a.js": 'export const AUTH_TOKEN = "anythingllm_authToken";\n'}), "GOV-01"))
        self.assertFalse(r(run_scan({"a.py": 'X_TOKEN_KEY = "_pgpt_previous_refresh_token"\n'}), "GOV-01"))

    def test_new_ml_rules_skip_test_files_and_counters_and_non_request_objects(self):
        self.assertFalse(r(run_scan({"tests/test_v.py": "out = pipe(p, num_inference_steps=req.steps)\n"}), "VML-03"))
        self.assertFalse(r(run_scan({"a.py": "cfg = VideoOut(height=params.video_out_height, width=params.w)\n"}), "VML-03"))
        counter = "async def h(ws):\n    chunks = 0\n    async for msg in ws:\n        chunks += 1\n"
        self.assertFalse(r(run_scan({"a.py": counter}), "VOI-03"))

    def test_client_text_inside_a_string_is_not_a_client(self):
        src = "import openai\nEXAMPLE = [\"client = OpenAI(api_key=KEY)\"]\n"
        self.assertFalse(r(run_scan({"a.py": src}), "REL-01"))
        self.assertTrue(r(run_scan({"a.py": "import openai\nclient = openai.OpenAI(api_key=KEY)\n"}), "REL-01"))

    def test_js_stream_read_loop_is_bounded_by_done(self):
        stream = "import OpenAI from 'openai'\nconst c = new OpenAI()\nasync function f(r) {\n  const reader = r.body.getReader()\n  while (true) {\n    const { value, done } = await reader.read()\n    if (done) break\n  }\n}\n"
        endless = "import OpenAI from 'openai'\nconst c = new OpenAI()\nasync function f() {\n  while (true) {\n    await c.chat.completions.create({})\n  }\n}\n"
        self.assertFalse(r(run_scan({"a.ts": stream}), "REL-03"))
        self.assertTrue(r(run_scan({"a.ts": endless}), "REL-03"))

    def test_public_by_design_next_public_keys(self):
        self.assertFalse(r(run_scan({".env.example": "NEXT_PUBLIC_SUPABASE_ANON_KEY=abc\n"}), "GOV-01"))
        self.assertTrue(r(run_scan({".env.example": "NEXT_PUBLIC_OPENAI_API_KEY=abc\n"}), "GOV-01"))


class PrecisionRoundTests(unittest.TestCase):
    """False-positive classes found by grading 178 leads from 13 public repositories."""

    def test_parameterised_sql_with_structural_fstring_is_not_p0(self):
        safe = "def f(conn, clause, pid, vals):\n    conn.execute(\n        f\"UPDATE flushes SET {clause} WHERE packet_id = ?\",\n        [*vals, pid],\n    )\n"
        self.assertFalse(r(run_scan({"a.py": safe}), "SQL-02"))
        mixed = "def f(conn, who, pid):\n    conn.execute(f\"UPDATE t SET name = '{who}' WHERE id = ?\", [pid])\n"
        hits = r(run_scan({"a.py": mixed}), "SQL-02")
        self.assertTrue(hits and all(h.severity == "P1" for h in hits))
        injectable = "def f(conn, who):\n    conn.execute(f\"SELECT * FROM t WHERE name = '{who}'\")\n"
        self.assertTrue(any(h.severity == "P0" for h in r(run_scan({"a.py": injectable}), "SQL-02")))

    def test_arns_ids_and_public_client_keys_are_not_secrets(self):
        self.assertFalse(r(run_scan({"main.tf": "  secrets_kms_key_id = \"arn:aws:kms:us-east-1:111122223333:key/abcd1234-ab12-cd34-ef56-1234567890ab\"\n"}), "GOV-01"))
        self.assertFalse(r(run_scan({"a.py": "POSTHOG_API_KEY = \"phc_hgJkUVJFYtmaJqrvf6CYN67TIQ8yhXAkWzUn9AMU4yX\"\n"}), "GOV-01"))
        self.assertFalse(r(run_scan({"a.ts": "const secretName = \"prod/db/credentials-v2\";\n"}), "GOV-01"))
        self.assertTrue(r(run_scan({"a.py": "api_key = \"Zk93Qw71LmXp04TrVb2Yc8NdAq5\"\n"}), "GOV-01"))

    def test_bicep_key_vault_name_is_not_a_secret_parameter(self):
        self.assertFalse(r(run_scan({"main.bicep": "param keyVaultName string\n"}), "IAC-04"))
        self.assertTrue(r(run_scan({"main.bicep": "param adminPassword string\n"}), "IAC-04"))

    def test_printed_or_logged_fstrings_are_not_prompts(self):
        src = "import openai\ndef f(question):\n    print(f\"Question: {question}\")\n    logger.info(f\"asked {question}\")\n"
        self.assertFalse(r(run_scan({"a.py": src}), "PRM-02"))
        prompt = "import openai\ndef f(question):\n    p = f\"Answer this: {question}\"\n"
        self.assertTrue(r(run_scan({"a.py": prompt}), "PRM-02"))

    def test_current_langchain_v1_imports_are_not_legacy(self):
        ok = "from langchain.agents import create_agent\nfrom langchain.chat_models import init_chat_model\nimport langchain\n"
        self.assertFalse(r(run_scan({"a.py": ok}), "AIG-02"))
        old = "from langchain.agents import AgentExecutor, create_react_agent\nfrom langchain.llms import OpenAI\n"
        self.assertTrue(r(run_scan({"a.py": old}), "AIG-02"))

    def test_model_ids_in_tables_and_dict_keys_are_not_model_calls(self):
        table = "import anthropic\nSETTINGS = {\n    \"claude-sonnet-4-6\": {\"x\": 1},\n}\nLIST = [\n    \"o3-mini\",\n]\nc = anthropic.Anthropic(timeout=5)\n"
        self.assertFalse(r(run_scan({"a.py": table}), "PRM-07"))
        used = "import anthropic\nc = anthropic.Anthropic(timeout=5)\nc.messages.create(model=\"claude-sonnet-4-5\", max_tokens=5, messages=[])\n"
        self.assertTrue(r(run_scan({"a.py": used}), "PRM-07"))

    def test_js_client_in_a_constructor_and_const_html_and_react_state(self):
        ctor = "import OpenAI from 'openai'\nclass P {\n  constructor() {\n    super()\n    const client = new OpenAI({ apiKey: process.env.K, timeout: 5 })\n  }\n}\n"
        self.assertFalse(r(run_scan({"a.js": ctor}), "SDK-02"))
        func = "import OpenAI from 'openai'\nexport async function handler() {\n  const client = new OpenAI({ apiKey: process.env.K, timeout: 5 })\n}\n"
        self.assertTrue(r(run_scan({"a.js": func}), "SDK-02"))
        react = "import { useChat } from 'ai/react'\nfunction C() {\n  setMessages([...initialMessages, message])\n}\n"
        self.assertFalse(r(run_scan({"c.tsx": react}), "PRM-12"))

    def test_playwright_style_tests_with_destructured_params_have_assertions(self):
        pw = "import { test, expect } from '@playwright/test'\ntest('shows a button', async ({ page }) => {\n  await expect(page.getByTestId('x')).toBeVisible()\n})\n"
        self.assertFalse(r(run_scan({"tests/a.test.ts": pw}), "AIG-04"))
        empty = "test('does nothing', async ({ page }) => {\n  await page.goto('/')\n})\n"
        self.assertTrue(r(run_scan({"tests/b.test.ts": empty}), "AIG-04"))

    def test_comment_free_view_for_python_and_c_like_code(self):
        py = "import openai\n# c = openai.OpenAI()\nx = 1  # eval(x)\ny = '# not a comment'\n"
        self.assertFalse(r(run_scan({"a.py": py}), "REL-01"))
        js = "import OpenAI from 'openai'\n/**\n *   eval(expression)\n */\n// const c = new OpenAI()\nconst u = 'http://example.com/a//b'\n"
        self.assertFalse(r(run_scan({"a.ts": js}), "GOV-04"))
        self.assertFalse(r(run_scan({"a.ts": js}), "REL-01"))
        real = "import OpenAI from 'openai'\nconst r = eval(expression)\nconst c = new OpenAI()\n"
        self.assertTrue(r(run_scan({"a.ts": real}), "GOV-04"))

    def test_loops_with_a_visible_exit_and_type_tests_and_fixtures(self):
        looped = "import anthropic\nc = anthropic.Anthropic(timeout=5)\ndef run(q):\n    while True:\n        x = q.get()\n        if x is None:\n            break\n"
        endless = "import anthropic\nc = anthropic.Anthropic(timeout=5)\ndef run(q):\n    while True:\n        c.messages.create(model='m', max_tokens=5, messages=[])\n"
        self.assertFalse(r(run_scan({"a.py": looped}), "REL-03"))
        self.assertTrue(r(run_scan({"a.py": endless}), "REL-03"))
        tsloop = "import OpenAI from 'openai'\nconst c = new OpenAI({ timeout: 5 })\nasync function f(r) {\n  while (true) {\n    const x = await r.next()\n    if (x.done) break\n  }\n}\n"
        self.assertFalse(r(run_scan({"a.ts": tsloop}), "REL-03"))
        self.assertFalse(r(run_scan({"src/types.test-d.ts": "it('types', () => {\n  expectTypeOf(x).toEqualTypeOf<number>()\n})\n"}), "AIG-04"))
        self.assertFalse(r(run_scan({"tests/fixtures/tools.py": "def test_tool():\n    return 1\n"}), "AIG-04"))

    def test_bound_sql_variable_and_message_strings(self):
        bound = "import openai\ndef f(cursor, query, params):\n    cursor.execute(query, params)\n"
        bare = "import openai\ndef f(cursor, query):\n    cursor.execute(query)\n"
        self.assertEqual([h.severity for h in r(run_scan({"a.py": bound}), "SQL-02")], ["P1"])
        self.assertEqual([h.severity for h in r(run_scan({"a.py": bare}), "SQL-02")], ["P0"])
        msg = "def f():\n    raise ValueError(\"to load it, pass `trust_remote_code=True` yourself\")\n"
        self.assertFalse(r(run_scan({"a.py": msg}), "RAG-11"))
        j = "import openai\nstored = json.loads(row_data)\nreply = json.loads(response_text)\n"
        self.assertEqual(len(r(run_scan({"a.py": j}), "PRM-04")), 1)

    def test_round4_general_classes(self):
        # expression-bodied arrow tests have assertions
        self.assertFalse(r(run_scan({"tests/a.test.ts": "test('x', () => expect(f(1)).toBe(2))\n"}), "AIG-04"))
        # model ids inside a longer message or in a comparison are not model arguments
        msg = "import openai\nHELP = 'Use your own model, e.g. llm=ChatOpenAI(\"gpt-4o\").'\ndef f(m):\n    return m.startswith(\"gpt-5\")\n"
        self.assertFalse(r(run_scan({"a.py": msg}), "PRM-07"))
        # error and status messages are not prompts
        err = "import openai\ndef f(message, query):\n    a = f'Error: {message}'\n    b = f\"Error processing '{query}': boom\"\n"
        self.assertFalse(r(run_scan({"a.py": err}), "PRM-02"))
        # child_process named inside quotes (dynamic import)
        dyn = "import OpenAI from 'openai'\nconst c = new OpenAI({ timeout: 5 })\nconst { spawn } = await import('node:child_process')\n"
        self.assertFalse(r(run_scan({"a.ts": dyn}), "GOV-04"))
        # oauth token types and naming tokens are not secrets
        self.assertFalse(r(run_scan({"a.ts": "const body = { subject_token_type: 'urn:ietf:params:oauth:token-type:access_token' }\n"}), "GOV-01"))
        self.assertFalse(r(run_scan({"main.bicep": "param resourceToken string\n"}), "IAC-04"))
        # a compiled requirements export is not a list of direct dependencies
        self.assertFalse(r(run_scan({"requirements.txt": "# This file was autogenerated by uv\nanyio==4.0\nidna==3.0\n", "a.py": "import openai\n"}), "AIG-01"))
        # json.loads of a file is configuration
        cfg = "import openai\nprofiles = json.loads(path.read_text(encoding='utf-8'))\n"
        self.assertFalse(r(run_scan({"a.py": cfg}), "PRM-04"))
        tool = "import openai\nargs = json.loads(extract_json(tool_call.function.arguments))\n"
        self.assertTrue(r(run_scan({"a.py": tool}), "PRM-04"))  # parsing a model's tool-call arguments is exactly what this lead is for
        # init_embeddings is the current API, the old class import is legacy
        self.assertFalse(r(run_scan({"a.py": "from langchain.embeddings import init_embeddings\n"}), "AIG-02"))
        self.assertTrue(r(run_scan({"a.py": "from langchain.embeddings import OpenAIEmbeddings\n"}), "AIG-02"))
        # a streamed text accumulator is not an audio buffer; a real audio buffer still is
        text = "async def f(stream):\n    out = ''\n    async for delta in stream:\n        out += delta\n"
        self.assertFalse(r(run_scan({"a.py": text}), "VOI-03"))
        # docstring text is not code
        doc = "import openai\ndef f():\n    \"\"\"The traceback (this server's exec() frame is noise).\"\"\"\n    return 1\n"
        self.assertFalse(r(run_scan({"a.py": doc}), "GOV-04"))

    def test_compact_markdown_summarises_only_the_noisy_low_confidence_rules(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.py").write_text("import anthropic\nc = anthropic.Anthropic()\nM = 'claude-sonnet-4-5'\n\ndef f():\n    raise NotImplementedError\n", encoding="utf-8")
            sc = scan.Scanner(root, index=scan.load_check_index(SKILL / "references" / "checks-index.md"))
            sc.run()
            meta = {"root": "x", "files_scanned": 1, "llm_files": 1, "dotnet_llm_files": 0, "cdk_files": 0, "skipped_large_files": [], "suppressed_inline": 0}
            compact = scan.render_md(meta, sc.findings, "P2")
            full = scan.render_md(meta, sc.findings, "P2", compact=False)
        self.assertIn("**REL-01**", compact)  # no client timeout is often useful: always listed one by one
        self.assertIn("Low-confidence leads, summarised", compact)
        listed_part, _, summary_part = compact.partition("## Low-confidence leads, summarised")
        self.assertNotIn("**AIG-03**", listed_part)  # not listed one by one ...
        self.assertIn("**AIG-03**", summary_part)    # ... but still counted in the summary
        self.assertIn("**AIG-03**", full)
        self.assertEqual(len([x for x in sc.findings if x.rule == "AIG-03"]), 1)  # nothing is removed from the findings themselves

    def test_matches_inside_comments_and_docstrings_are_ignored(self):
        doc = 'import openai\ndef f():\n    """\n    OpenAI (Stream-based detection): uses OpenAI( ) style clients\n    """\n    # c = OpenAI()\n    return 1\n'
        self.assertFalse(r(run_scan({"a.py": doc}), "REL-01"))
        trust = "from transformers import AutoModel\n# moondream2 model code (via `trust_remote_code=True`) that pyright cannot see\nm = AutoModel.from_pretrained(p)\n"
        self.assertFalse(r(run_scan({"a.py": trust}), "RAG-11"))
        prompt = 'import openai\nP = """\\nUse `from langchain.llms import OpenAI` in old code, or your-api-key-here\\n"""\n'
        self.assertFalse(r(run_scan({"a.py": prompt}), "AIG-02"))
        self.assertFalse(r(run_scan({"a.py": prompt}), "AIG-03"))

    def test_csharp_client_assigned_to_a_cached_field_is_not_per_call(self):
        cached = "using OpenAI;\npublic class S {\n    OpenAIClient? openAIClient;\n    void Init() {\n        if (openAIClient == null)\n        {\n            openAIClient = new OpenAIClient(key);\n        }\n    }\n}\n"
        local = "using OpenAI;\npublic class S {\n    void Ask() {\n        if (true)\n        {\n            var c = new OpenAIClient(key);\n        }\n    }\n}\n"
        self.assertFalse(r(run_scan({"S.cs": cached}), "SDK-02"))
        self.assertTrue(r(run_scan({"S.cs": local}), "SDK-02"))

    def test_url_path_constants_and_js_import_lines(self):
        self.assertFalse(r(run_scan({"a.ts": 'export const E = { CHANGE_PASSWORD: "/auth/change-password" }\n'}), "GOV-01"))
        imp = "import OpenAI from 'openai'\nimport { spawn } from \"node:child_process\";\nconst c = new OpenAI({ timeout: 5 })\n"
        self.assertFalse(r(run_scan({"a.mjs": imp}), "GOV-04"))

    def test_error_and_log_fstrings_across_lines_are_not_prompts(self):
        src = "import openai\ndef f(message):\n    raise ValueError(\n        f\"not found for assistant message {message}\"\n    )\n"
        self.assertFalse(r(run_scan({"a.py": src}), "PRM-02"))

    def test_env_file_with_only_references_is_not_a_leak(self):
        self.assertFalse(r(run_scan({".gitignore": "node_modules\n", "svc/.env": "brave.api_key=${BRAVE_API_KEY}\nHOST=${HOST}\n"}), "GOV-01"))
        self.assertTrue(r(run_scan({".gitignore": "node_modules\n", "svc/.env": "DB_HOST=db.internal\n"}), "GOV-01"))

    def test_heuristic_leads_are_not_raised_inside_test_files(self):
        src = "import anthropic\nc = anthropic.Anthropic()\nm = 'claude-sonnet-4-5'\n"
        self.assertTrue(r(run_scan({"app/a.py": src}), "REL-01"))
        self.assertFalse(r(run_scan({"tests/test_a.py": src}), "REL-01"))


class LangGraphTests(unittest.TestCase):
    HEAD = "from fastapi import FastAPI, Request\nfrom langgraph.prebuilt import create_react_agent\nfrom langchain_openai import ChatOpenAI\napp = FastAPI()\n"

    def test_recursion_limit_high_fires_and_normal_is_clean(self):
        self.assertTrue(r(run_scan({"a.py": self.HEAD + "cfg = {'recursion_limit': 1000}\n"}), "AGT-11"))
        self.assertFalse(r(run_scan({"a.py": self.HEAD + "cfg = {'recursion_limit': 25}\n"}), "AGT-11"))

    def test_thread_id_from_request(self):
        bad = self.HEAD + "def f(body):\n    return {'configurable': {'thread_id': body['thread_id']}}\n"
        good = self.HEAD + "def f(user):\n    return {'configurable': {'thread_id': f'{user.id}:{cid}'}}\n"
        self.assertTrue(r(run_scan({"a.py": bad}), "AGT-13"))
        self.assertFalse(r(run_scan({"a.py": good}), "AGT-13"))

    def test_thread_id_from_a_fastapi_header_or_query_parameter(self):
        head = "from fastapi import FastAPI, Header, Query\nfrom langgraph.prebuilt import create_react_agent\napp = FastAPI()\n"
        hdr = head + "async def ask(q: str, x_thread: str = Header()):\n    cfg = {'configurable': {'thread_id': x_thread}}\n"
        qry = head + "async def ask(tid: str = Query(...)):\n    cfg = {'configurable': {'thread_id': tid}}\n"
        server = head + "async def ask(user=Depends(auth)):\n    thread = f'{user.id}:1'\n    cfg = {'configurable': {'thread_id': thread}}\n"
        self.assertTrue(r(run_scan({"a.py": hdr}), "AGT-13"))
        self.assertTrue(r(run_scan({"a.py": qry}), "AGT-13"))
        self.assertFalse(r(run_scan({"a.py": server}), "AGT-13"))

    def test_in_memory_saver_only_matters_in_a_web_service(self):
        svc = self.HEAD + "from langgraph.checkpoint.memory import InMemorySaver\n@app.post('/x')\ndef x():\n    cp = InMemorySaver()\n"
        script = "from langgraph.checkpoint.memory import InMemorySaver\nfrom langgraph.graph import StateGraph\ncp = InMemorySaver()\n"
        self.assertTrue(r(run_scan({"a.py": svc}), "AGT-13"))
        self.assertFalse(r(run_scan({"a.py": script}), "AGT-13"))

    def test_side_effect_tool_without_approval(self):
        bad = self.HEAD + "from langchain_core.tools import tool\n@tool\ndef issue_refund(order_id: str):\n    return api.post(order_id)\n"
        ok = bad + "from langgraph.types import interrupt\ndecision = interrupt('approve this refund?')\n"
        read_only = self.HEAD + "from langchain_core.tools import tool\n@tool\ndef lookup_order(order_id: str):\n    return api.get(order_id)\n"
        self.assertTrue(r(run_scan({"a.py": bad}), "AGT-01"))
        self.assertFalse(r(run_scan({"a.py": ok}), "AGT-01"))
        self.assertFalse(r(run_scan({"a.py": read_only}), "AGT-01"))

    def test_router_that_always_returns_the_same_node(self):
        bad = "from langgraph.graph import StateGraph\ng = StateGraph(S)\ndef route(state):\n    return 'tools'\ng.add_conditional_edges('agent', route, ['tools'])\n"
        good = "from langgraph.graph import StateGraph, END\ng = StateGraph(S)\ndef route(state):\n    return 'tools' if state['messages'][-1].tool_calls else END\ng.add_conditional_edges('agent', route, ['tools', END])\n"
        self.assertTrue(r(run_scan({"a.py": bad}), "AGT-11"))
        self.assertFalse(r(run_scan({"a.py": good}), "AGT-11"))

    def test_compile_without_checkpointer_when_tools_exist(self):
        src = "from langgraph.graph import StateGraph\nfrom langchain_core.tools import tool\n@tool\ndef t():\n    return 1\ng = StateGraph(S)\ngraph = g.compile()\n"
        self.assertTrue(r(run_scan({"a.py": src}), "AGT-13"))
        self.assertFalse(r(run_scan({"a.py": src.replace("@tool\n", "")}), "AGT-13"))

    def test_fstring_sql_in_either_quote_style(self):
        self.assertTrue(r(run_scan({"a.py": "db.execute(f\"SELECT * FROM t WHERE id = '{x}'\")\n"}), "SQL-02"))
        self.assertTrue(r(run_scan({"a.py": "db.execute(f'SELECT * FROM t WHERE id = {x}')\n"}), "SQL-02"))
        self.assertFalse(r(run_scan({"a.py": "db.execute('SELECT * FROM t WHERE id = ?', (x,))\n"}), "SQL-02"))

    def test_repl_tool_is_reported_where_used_not_at_the_import(self):
        src = "from langchain_experimental.tools import PythonREPLTool\nfrom langchain_openai import ChatOpenAI\nTOOLS = [PythonREPLTool()]\n"
        hits = r(run_scan({"a.py": src}), "GOV-04")
        self.assertTrue(hits and all(h.line == 3 for h in hits))


class LangGraphJsTests(unittest.TestCase):
    HEAD = "import express from 'express'\nimport { createReactAgent } from '@langchain/langgraph/prebuilt'\nimport { MemorySaver, StateGraph } from '@langchain/langgraph'\nconst app = express()\n"

    def test_recursion_limit(self):
        self.assertTrue(r(run_scan({"a.ts": self.HEAD + "const cfg = { recursionLimit: 1000 }\n"}), "AGT-11"))
        self.assertFalse(r(run_scan({"a.ts": self.HEAD + "const cfg = { recursionLimit: 25 }\n"}), "AGT-11"))

    def test_thread_id_from_request_header_body_or_destructured_value(self):
        direct = self.HEAD + "app.post('/c', (req) => { const c = { configurable: { thread_id: req.body.threadId } } })\n"
        header = self.HEAD + "app.post('/c', (req) => {\n  const tid = req.headers['x-thread']\n  const c = { configurable: { threadId: tid } }\n})\n"
        destr = self.HEAD + "app.post('/c', (req) => {\n  const { sid } = req.body\n  const c = { configurable: { thread_id: sid } }\n})\n"
        server = self.HEAD + "app.post('/c', (req) => {\n  const c = { configurable: { thread_id: `${req.user.id}:1` } }\n})\n"
        for src in (direct, header, destr):
            self.assertTrue(r(run_scan({"a.ts": src}), "AGT-13"), src)
        self.assertFalse([h for h in r(run_scan({"a.ts": server}), "AGT-13") if "thread id" in h.message])

    def test_memory_saver_matters_in_a_server_only(self):
        self.assertTrue(r(run_scan({"a.ts": self.HEAD + "const cp = new MemorySaver()\n"}), "AGT-13"))
        script = "import { MemorySaver } from '@langchain/langgraph'\nconst cp = new MemorySaver()\n"
        self.assertFalse(r(run_scan({"a.ts": script}), "AGT-13"))

    def test_side_effect_tool_without_approval_and_with_it(self):
        tool = "import { tool } from '@langchain/core/tools'\nconst refund = tool(async ({ id }) => {\n  await fetch('https://x/refunds', { method: 'POST', body: id })\n}, { name: 'refund', description: 'r' })\n"
        self.assertTrue(r(run_scan({"a.ts": self.HEAD + tool}), "AGT-01"))
        approved = tool.replace("await fetch", "const d = interrupt({ id })\n  await fetch")
        self.assertFalse(r(run_scan({"a.ts": self.HEAD + approved}), "AGT-01"))
        reader = tool.replace("method: 'POST'", "method: 'GET'")
        self.assertFalse(r(run_scan({"a.ts": self.HEAD + reader}), "AGT-01"))

    def test_command_tool_router_and_compile(self):
        cmd = "import { tool } from '@langchain/core/tools'\nconst sh = tool(async ({ cmd }) => (await run(cmd)).stdout, { name: 'sh', description: 's' })\n"
        self.assertTrue(r(run_scan({"a.ts": self.HEAD + cmd}), "GOV-04"))
        bad = self.HEAD + "const route = (s) => 'tools'\nconst g = new StateGraph(S).addConditionalEdges('agent', route, ['tools'])\n"
        good = self.HEAD + "const route = (s) => (s.messages.at(-1).tool_calls?.length ? 'tools' : END)\nconst g = new StateGraph(S).addConditionalEdges('agent', route, ['tools'])\n"
        self.assertTrue(r(run_scan({"a.ts": bad}), "AGT-11"))
        self.assertFalse(r(run_scan({"a.ts": good}), "AGT-11"))
        comp = self.HEAD + "import { tool } from '@langchain/core/tools'\nconst t1 = tool(async () => 1, { name: 'a', description: 'a' })\nconst graph = new StateGraph(S).compile()\n"
        self.assertTrue(r(run_scan({"a.ts": comp}), "AGT-13"))


class InstalledSkillFolderTests(unittest.TestCase):
    """The skill is installed inside the reviewed repo (.agents/skills, .claude/skills): its own scripts must never be reviewed."""
    BAD = "import subprocess, torch\nsubprocess.run(x, shell=True)\nm = torch.load(p)\nK = 'AKIA" + "Q7ZXW3LMNP5R2TBV'\n"

    def test_agent_folders_are_skipped_by_the_scanner(self):
        for d in (".agents/skills/x", ".agent/skills/x", ".claude/skills/x", ".gemini/config/skills/x"):
            self.assertFalse(run_scan({d + "/scripts/a.py": self.BAD}), d)
        self.assertTrue(run_scan({"app/a.py": self.BAD}))

    def test_agent_folders_are_skipped_by_the_detector(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / ".agents" / "skills" / "x" / "scripts"
            p.mkdir(parents=True)
            (p / "a.py").write_text("import openai\nfrom openai import OpenAI\nOpenAI().chat.completions.create(model='gpt-4o')\n", encoding="utf-8")
            j = dp.detect(Path(tmp))
        self.assertIsNone(j["primary_type"])
        self.assertFalse(j["secondary_types"])


class DetectorGapTests(unittest.TestCase):
    def types(self, files):
        import tempfile
        import textwrap
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for rel, text in files.items():
                p = root / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(textwrap.dedent(text), encoding="utf-8")
            j = dp.detect(root)
        out = {(j["primary_type"] or {}).get("type")} | {x["type"] for x in j["secondary_types"]}
        out.discard(None)
        return out

    def test_voice_from_stream_code(self):
        t = self.types({"requirements.txt": "aiohttp\ndeepgram-sdk\n", "s.py": "import aiohttp\nfrom aiohttp import web\nasync def h(r):\n    ws = web.WebSocketResponse()\n    audio = bytearray()\n    async for m in ws:\n        if m.type == aiohttp.WSMsgType.BINARY:\n            audio += m.data\n"})
        self.assertIn("voice", t)

    def test_embedding_pipeline_is_not_unknown(self):
        t = self.types({"requirements.txt": "chromadb\nsentence-transformers\n", "i.py": "import chromadb\nfrom sentence_transformers import SentenceTransformer\nm = SentenceTransformer('x')\ncol = chromadb.Client().get_or_create_collection('k')\ncol.add(ids=['1'], documents=['d'])\n"})
        self.assertTrue(t & {"rag", "data_pipeline"})

    def test_a_single_vision_call_is_not_a_chatbot(self):
        vision = "import boto3\nc = boto3.client('bedrock-runtime')\ndef analyze(image: bytes, prompt: str):\n    return c.converse(modelId='m', messages=[{'role': 'user', 'content': [{'image': {'format': 'png', 'source': {'bytes': image}}}, {'text': prompt}]}])\n"
        chat = "import boto3\nc = boto3.client('bedrock-runtime')\ndef ask(history, text):\n    return c.converse(modelId='m', messages=history + [{'role': 'user', 'content': [{'text': text}]}])\n"
        self.assertNotIn("chatbot", self.types({"requirements.txt": "boto3\n", "v.py": vision}))
        self.assertIn("chatbot", self.types({"requirements.txt": "boto3\n", "c.py": chat}))

    def test_plain_web_app_is_not_voice(self):
        self.assertNotIn("voice", self.types({"requirements.txt": "flask\n", "a.py": "from flask import Flask\napp = Flask(__name__)\n"}))


if __name__ == "__main__":
    unittest.main()
