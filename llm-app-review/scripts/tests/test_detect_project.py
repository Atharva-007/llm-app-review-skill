"""Tests for detect_project.py. Run: python -B -m unittest discover -s scripts/tests -v"""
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
import detect_project as dp  # noqa: E402


def detect(files: dict[str, str]) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for rel, text in files.items():
            p = root / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(textwrap.dedent(text), encoding="utf-8")
        return dp.detect(root)


def types_of(d: dict) -> dict[str, str]:
    out = {}
    if d["primary_type"]:
        out[d["primary_type"]["type"]] = d["primary_type"]["confidence"]
    for s in d["secondary_types"]:
        out[s["type"]] = s["confidence"]
    return out


RAG = {
    "pyproject.toml": '[project]\nname="x"\ndependencies=["anthropic==0.40.0","chromadb==0.5.0","fastapi[standard]==0.115.0"]\n',
    "app/main.py": """
        from fastapi import FastAPI
        import anthropic, chromadb
        app = FastAPI()
        store = chromadb.Client().get_collection("docs")
        @app.post("/ask")
        def ask(q: str):
            hits = store.similarity_search(q)
            return anthropic.Anthropic().messages.create(model="claude-sonnet-4-5-20250929", max_tokens=300, messages=[])
    """,
    "Dockerfile": "FROM python:3.12\n",
}


class DetectionTests(unittest.TestCase):
    def test_rag_app_with_bracketed_dependency(self):
        d = detect(RAG)
        t = types_of(d)
        self.assertIn("rag", t)
        self.assertIn(t["rag"], ("High", "Medium"))
        self.assertIn("Anthropic", d["components"][0]["ai_services"])
        self.assertIn("rag.md", d["review_references"])
        self.assertIn("ai-generated-code.md", d["review_references"])

    def test_langgraph_agent(self):
        d = detect({
            "requirements.txt": "langgraph==0.2.0\nlangchain-core==0.3.0\n",
            "langgraph.json": "{}",
            "agent.py": "from langgraph.graph import StateGraph\ng = StateGraph(dict)\ndef main():\n    pass\nif __name__ == '__main__':\n    main()\n",
        })
        self.assertEqual(d["primary_type"]["type"], "agent")
        self.assertEqual(d["primary_type"]["confidence"], "High")

    def test_mcp_server_vs_ide_tooling(self):
        server = detect({
            "pyproject.toml": '[project]\ndependencies=["mcp==1.2.0"]\n',
            "server.py": "from mcp.server.fastmcp import FastMCP\nmcp = FastMCP('x')\n@mcp.tool()\ndef f(): pass\nif __name__ == '__main__':\n    mcp.run()\n",
        })
        self.assertEqual(server["primary_type"]["type"], "mcp")
        tooling = detect({".cursor/mcp.json": '{"mcpServers": {}}', ".vscode/mcp.json": "{}", "app.py": "print('hi')\n"})
        self.assertNotIn("mcp", types_of(tooling))

    def test_thin_gateway_is_not_model_serving(self):
        d = detect({
            "requirements.txt": "fastapi==0.115.0\nopenai==1.50.0\ntorch==2.4.0\n",
            "main.py": "from fastapi import FastAPI\nimport openai\napp = FastAPI()\n@app.post('/chat')\ndef c():\n    return openai.OpenAI().chat.completions.create(model='gpt-4o', messages=[])\n",
        })
        self.assertNotIn("model_serving", types_of(d))
        self.assertNotIn("ml_training", types_of(d), "bare torch dependency must not create an ML-training component")

    def test_vision_service_with_onnx_marker(self):
        d = detect({
            "requirements.txt": "onnxruntime==1.18.0\nopencv-python-headless==4.10.0\nfastapi==0.115.0\n",
            "model/detector.onnx": "x",
            "service.py": "import cv2, onnxruntime\nsess = onnxruntime.InferenceSession('model/detector.onnx')\n@app.post('/detect')\ndef d():\n    return sess.run(None, {})\n",
        })
        self.assertEqual(d["primary_type"]["type"], "vision")

    def test_hybrid_monorepo_is_decomposed(self):
        d = detect({
            "api/pyproject.toml": '[project]\ndependencies=["langgraph==0.2.0","anthropic==0.40.0"]\n',
            "api/main.py": "from langgraph.graph import StateGraph\nimport anthropic\nif __name__ == '__main__':\n    StateGraph(dict)\n",
            "api/Dockerfile": "FROM python\n",
            "ingest/requirements.txt": "chromadb==0.5.0\nopenai==1.50.0\n",
            "ingest/run.py": "import chromadb, openai\nc = chromadb.Client()\nopenai.OpenAI().embeddings.create(model='text-embedding-3-small', input='x')\nc.upsert()\nif __name__ == '__main__':\n    pass\n",
            "web/package.json": json.dumps({"dependencies": {"next": "14.0.0", "@ai-sdk/react": "1.0.0"}}),
            "web/app/page.tsx": "import { useChat } from '@ai-sdk/react'\nexport default function P(){ const c = useChat(); return null }\n",
            "mcp/pyproject.toml": '[project]\ndependencies=["mcp==1.2.0"]\n',
            "mcp/server.py": "from mcp.server.fastmcp import FastMCP\nm=FastMCP('s')\n@m.tool()\ndef t(): pass\n",
        })
        found = set(types_of(d))
        self.assertTrue({"agent", "rag", "mcp", "ai_frontend"} <= found, found)
        self.assertTrue(d["hybrid"])
        roots = {c["root"] for c in d["components"]}
        self.assertTrue({"api", "ingest", "web", "mcp"} <= roots)

    def test_tests_and_examples_do_not_score(self):
        d = detect({
            "app.py": "print('plain app')\n",
            "examples/rag_demo.py": "import chromadb\nc = chromadb.Client()\nc.similarity_search('x')\n",
            "tests/test_agent.py": "from langgraph.graph import StateGraph\nStateGraph(dict)\n",
            "dev-requirements.txt": "langgraph\n",
        })
        self.assertEqual(types_of(d), {})

    def test_unknown_framework_never_blocks(self):
        d = detect({
            "requirements.txt": "openai==1.50.0\nbrand-new-agent-kit==0.1.0\n",
            "run.py": "import openai\nimport brand_new_agent_kit as k\nk.go(openai.OpenAI())\n",
        })
        self.assertIn("general-review.md", d["review_references"])
        self.assertIn("ai-generated-code.md", d["review_references"])
        self.assertTrue(d["unknown_components"] or d["primary_type"])

    def test_empty_repo_still_returns_general_review(self):
        d = detect({"README.md": "hello"})
        self.assertIsNone(d["primary_type"])
        self.assertIn("general-review.md", d["review_references"])
        self.assertTrue(d["not_verified"])

    def test_java_spring_ai_and_typescript_stacks(self):
        j = detect({
            "pom.xml": "<project><dependencies><dependency><artifactId>spring-ai-starter-model-openai</artifactId></dependency>"
                       "<dependency><artifactId>spring-boot-starter-web</artifactId></dependency></dependencies></project>",
            "src/main/java/App.java": "class App { void f(ChatClient c){ c.prompt().user(\"x\").call().content(); } public static void main(String[] a){} }\n",
        })
        self.assertEqual(j["primary_type"]["type"], "chatbot")
        self.assertIn("stack-java-spring-ai.md", j["review_references"])
        self.assertIn("Spring Boot", j["components"][0]["frameworks"])
        ts = detect({
            "package.json": json.dumps({"dependencies": {"ai": "5.0.0", "@ai-sdk/openai": "2.0.0"}}),
            "src/agent.ts": "import { generateText } from 'ai'\nexport async function POST(){ return generateText({}) }\n",
        })
        self.assertIn("stack-typescript.md", ts["review_references"])
        self.assertIn("chatbot", types_of(ts))

    def test_cli_outputs_json_and_markdown(self):
        import contextlib, io
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "a.py").write_text("print(1)\n", encoding="utf-8")
            for fmt in ("json", "md"):
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    self.assertEqual(dp.main([tmp, "--format", fmt]), 0)
                self.assertTrue(out.getvalue().strip())
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(dp.main([str(Path(tmp) / "missing")]), 2)


if __name__ == "__main__":
    unittest.main()
