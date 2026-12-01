#!/usr/bin/env python3
"""
detect_project.py - evidence-based project-type detection for AI application repositories.

Read-only and static: it never executes, imports or installs anything from the scanned repo and
never makes network calls. Output is a detection SUMMARY the reviewer must confirm from the code;
it is a starting point, not a verdict, and a Low or unknown result never stops a review.

Usage:  python detect_project.py <path> [--format json|md]

Scoring (per manifest root, per type): dependency +1, non-test import/code pattern +2,
config/file marker +2, wired entrypoint +3. Dev/test/example/doc content scores nothing.
Confidence: High = dependency + import + (marker or entrypoint); Medium = dependency + import,
or marker + import; Low = anything else that scored.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path, PurePosixPath

SKIP_DIRS = {
    ".git", "node_modules", "venv", ".venv", "env", "__pycache__", "bin", "obj", "dist", "build", "target",
    ".mypy_cache", ".pytest_cache", ".ruff_cache", ".tox", ".idea", ".vs", ".vscode", ".cursor", ".kiro", ".claude", ".agents", ".agent", "_agents", "_agent", ".gemini", ".codex", ".windsurf",
    "cdk.out", ".terraform", "site-packages", "coverage", "htmlcov", ".next", ".aws-sam", ".serverless", "vendor",
}
NON_PRODUCT_DIRS = {"tests", "test", "__tests__", "spec", "examples", "example", "docs", "doc", "samples", "sample",
                    "sandbox", "third_party", "fixtures", "testdata", "benchmarks"}
SRC_EXTS = {".py": "Python", ".ts": "TypeScript", ".tsx": "TypeScript", ".js": "JavaScript", ".mjs": "JavaScript",
            ".java": "Java", ".kt": "Kotlin", ".cs": "C#", ".go": "Go", ".ipynb": "Python (notebook)"}
MANIFESTS = {"pyproject.toml", "package.json", "pom.xml", "build.gradle", "build.gradle.kts", "Pipfile", "go.mod"}
MAX_FILE_BYTES = 400_000
MAX_FILES_PER_ROOT = 1500


PREFIX_DEPS = {"langchain4j-embedding-store", "spring-ai-starter-mcp-server", "spring-ai-starter-mcp-client"}


def D(*names: str) -> list[str]:
    return [n.lower() for n in names]


# type -> signals. deps are matched against normalized dependency names (lowercase, - and _ equal).
TYPES: dict[str, dict] = {
    "chatbot": {
        "label": "LLM chatbot / assistant",
        "deps": D("openai", "anthropic", "google-genai", "google-generativeai", "ai", "@ai-sdk/openai", "@ai-sdk/anthropic",
                  "@anthropic-ai/sdk", "litellm", "ollama", "boto3", "spring-ai-starter-model-openai", "spring-ai-starter-model-anthropic",
                  "langchain4j-open-ai", "azure.ai.openai", "microsoft.extensions.ai", "microsoft.semantickernel"),
        "code": [r"messages\.create\(", r"chat\.completions\.create\(", r"responses\.create\(", r"\.converse(?:_stream)?\(",
                 r"generateText\(", r"streamText\(", r"\bChatClient\b", r"CompleteChatAsync\(", r"\bIChatClient\b",
                 r"generate_content\("],
        "markers": [],
    },
    "rag": {
        "label": "RAG / retrieval application",
        "deps": D("chromadb", "qdrant-client", "pgvector", "faiss-cpu", "faiss-gpu", "pinecone", "pinecone-client", "weaviate-client",
                  "llama-index", "llama_index", "haystack-ai", "sentence-transformers", "langchain-community", "opensearch-py",
                  "@pinecone-database/pinecone", "llamaindex", "spring-ai-starter-vector-store-pgvector", "langchain4j-embedding-store",
                  "microsoft.extensions.vectordata", "azure.search.documents", "lancedb"),
        "code": [r"similarity_search\(", r"as_retriever\(", r"\bVectorStore\b", r"QuestionAnswerAdvisor", r"RetrievalAugmentationAdvisor",
                 r"embeddings?\.create\(", r"EmbeddingStore", r"RetrievalQA", r"\bretriev(?:er|e_context)\b", r"retrieve_and_generate",
                 r"vector_store", r"\.upsert\(", r"collection\.(?:query|add)\(", r"\bquery_texts\b", r"\bn_results\b",
                 r"get_or_create_collection\(", r"chromadb\.\w*Client\(", r"SentenceTransformer\(", r"\bcol\.(?:query|add|upsert)\("],
        "markers": ["knowledge-base", "vectorstore", "faiss_index", "chroma"],
    },
    "agent": {
        "label": "AI agent / agentic workflow",
        "deps": D("langgraph", "crewai", "pyautogen", "autogen-agentchat", "ag2", "openai-agents", "claude-agent-sdk", "strands-agents",
                  "smolagents", "pydantic-ai", "google-adk", "agno", "atomic-agents", "@langchain/langgraph", "@openai/agents",
                  "@mastra/core", "@anthropic-ai/claude-agent-sdk", "microsoft.agents.ai", "microsoft.semantickernel.agents.core",
                  "langchain", "llama-index-agent-openai"),
        "code": [r"\bStateGraph\b", r"create_react_agent", r"\bCrew\(", r"\bAgent\(", r"stop_reason\s*==\s*[\"']tool_use", r"tool_calls",
                 r"@tool\b", r"ToolLoopAgent", r"\bAiServices\b", r"@Tool\b", r"\bhandoffs?\b", r"AgentExecutor", r"tools\s*=\s*[\[\w]",
                 r"\btool\(\s*\{", r"\btools\s*:\s*[\{\[]", r"stop_reason\s*!=\s*[\"']tool_use", r"\bmaxSteps\b|\bstopWhen\b"],
        "markers": ["langgraph.json", "agents.yaml", "tasks.yaml", "AGENTS.md"],
    },
    "mcp": {
        "label": "MCP server / client",
        "deps": D("mcp", "fastmcp", "@modelcontextprotocol/sdk", "@modelcontextprotocol/server", "modelcontextprotocol",
                  "langchain-mcp-adapters", "spring-ai-starter-mcp-server", "spring-ai-starter-mcp-client"),
        "code": [r"\bFastMCP\b", r"@mcp\.tool", r"registerTool\(", r"\bMcpServer\b", r"\[McpServerTool\]", r"@McpTool", r"ClientSession",
                 r"stdio_client", r"McpClient"],
        "markers": ["mcp.json", ".mcp.json", "server.json"],
    },
    "vision": {
        "label": "Computer vision / image processing",
        "deps": D("opencv-python", "opencv-python-headless", "ultralytics", "onnxruntime", "onnxruntime-gpu", "tensorrt", "mediapipe",
                  "torchvision", "supervision", "timm", "albumentations", "detectron2", "onnxruntime-node", "ai.djl", "opencvsharp",
                  "microsoft.ml.onnxruntime", "scikit-image", "pillow"),
        "code": [r"cv2\.", r"\bYOLO\(", r"InferenceSession\(", r"\.predict\(", r"torchvision", r"\bImage\.open\(", r"image_bytes",
                 r"[\"']image[\"']\s*:\s*\{", r"[\"']type[\"']\s*:\s*[\"'](?:image|input_image|image_url)[\"']", r"\.resize\(",
                 r"(?i)(?:knots?|cracks?|defects?|bounding.?box|detect(?:ion)?s?)\b.{0,40}\b(?:photo|image)"],
        "markers": ["data.yaml", ".onnx", ".pt", ".engine"],
    },
    "document_ai": {
        "label": "Document AI / OCR",
        "deps": D("pytesseract", "easyocr", "paddleocr", "docling", "unstructured", "pymupdf", "pdfplumber", "azure-ai-documentintelligence",
                  "google-cloud-documentai", "tesseract.js", "pdf-parse", "tess4j", "azure.ai.documentintelligence"),
        "code": [r"analyze_document\(", r"DocumentIntelligenceClient", r"image_to_string\(", r"\btextract\b", r"partition_pdf"],
        "markers": [],
    },
    "voice": {
        "label": "Voice / realtime audio",
        "deps": D("livekit-agents", "pipecat-ai", "deepgram-sdk", "elevenlabs", "faster-whisper", "openai-whisper", "@livekit/agents",
                  "@deepgram/sdk", "azure-cognitiveservices-speech", "microsoft.cognitiveservices.speech"),
        "code": [r"gpt-realtime", r"wss://", r"\btranscribe\(", r"audio\.speech", r"AudioStream", r"RTCPeerConnection",
                 r"audio\.transcriptions", r"whisper-\d", r"gpt-4o-(?:mini-)?(?:transcribe|tts)", r"(?i)speech[_-]to[_-]text", r"\.synthesize_speech\(",
                 r"\baudio\w*\s*(?:\+=|=\s*(?:bytearray|bytes)\()", r"WSMsgType\.BINARY", r"\.send_bytes\(", r"\.receive_bytes\("],
        "markers": [],
    },
    "text_to_sql": {
        "label": "Text-to-SQL / analytics agent",
        "deps": D("vanna", "sqlglot", "langchain-experimental"),
        "code": [r"SQLDatabaseToolkit", r"create_sql_agent", r"SQLDatabase\.from_uri", r"NLSQLTableQueryEngine",
                 r"(?i)generate\s+(?:a\s+)?sql", r"(?i)text[-_ ]to[-_ ]sql", r"(?i)(?:translate|convert|write)\b.{0,40}\bsql\b",
                 r"(?i)\.(?:queryForList|executeQuery|execute|query)\(\s*(?:sql|query|generated\w*)\s*[,)]"],
        "markers": [],
    },
    "ml_training": {
        "label": "Classic ML / deep-learning training",
        "deps": D("scikit-learn", "sklearn", "xgboost", "lightgbm", "catboost", "tensorflow", "keras", "jax", "pytorch-lightning",
                  "lightning", "optuna", "mlflow", "wandb", "torch"),
        "code": [r"\.fit\(", r"train_test_split", r"\bTrainer\(", r"loss\.backward\(", r"optimizer\.step\("],
        "markers": ["MLproject", "dvc.yaml", "params.yaml", "mlruns"],
    },
    "fine_tuning": {
        "label": "LLM fine-tuning",
        "deps": D("peft", "trl", "axolotl", "unsloth", "llamafactory", "torchtune", "bitsandbytes", "deepspeed"),
        "code": [r"LoraConfig", r"SFTTrainer", r"DPOTrainer", r"get_peft_model", r"fine_tuning\.jobs\.create", r"CreateModelCustomizationJob"],
        "markers": ["Modelfile"],
    },
    "model_serving": {
        "label": "Model serving / inference service",
        "deps": D("vllm", "bentoml", "ray", "tritonclient", "torchserve", "litserve", "llama-cpp-python", "text-generation-inference"),
        "code": [r"@serve\.deployment", r"bentoml\.Service", r"InferenceService", r"torch\.load\(", r"onnxruntime"],
        "markers": ["serving.properties", "config.pbtxt", "bentofile.yaml", "inference.py", "model_repository"],
    },
    "data_pipeline": {
        "label": "AI data / embedding pipeline",
        "deps": D("apache-airflow", "airflow", "dagster", "prefect", "dbt-core", "pyspark", "dlt", "kafka-python", "confluent-kafka"),
        "code": [r"@dag\b", r"@flow\b", r"DAG\(", r"embeddings?\.create\(", r"batch_embed"],
        "markers": ["dbt_project.yml", "dags"],
    },
    "image_generation": {
        "label": "Image / video generation",
        "deps": D("diffusers", "replicate", "fal-client", "runwayml", "@fal-ai/client", "invokeai", "comfyui"),
        "code": [r"StableDiffusion\w*Pipeline", r"images\.generate\(", r"TEXT_IMAGE", r"taskType", r"nova-canvas", r"inpaint"],
        "markers": ["workflow.json"],
    },
    "ai_frontend": {
        "label": "AI-powered web / mobile front end",
        "deps": D("@ai-sdk/react", "@copilotkit/react-core", "@assistant-ui/react", "react-native", "flutter"),
        "code": [r"\buseChat\(", r"fetch\(\s*[\"'`]/api/(?:chat|agent|ask|completion|generate|assistant|summary)", r"EventSource\(", r"text/event-stream"],
        "markers": ["next.config.js", "next.config.mjs", "next.config.ts", "vite.config.ts"],
    },
    "nlp": {
        "label": "NLP / text analytics",
        "deps": D("spacy", "nltk", "transformers", "gensim", "textblob", "flair"),
        "code": [r"spacy\.load\(", r"pipeline\(\s*[\"'](?:sentiment|ner|text-classification|summarization)", r"AutoTokenizer"],
        "markers": [],
    },
}
IMAGE_PAYLOAD = re.compile(r"""["']image["']\s*:\s*\{|image_url|input_image|["']type["']\s*:\s*["']image|\bImage\.open\(|["']format["']\s*:\s*converse_format|image_bytes""")
PROVIDER_DEPS = {  # AI services (not types by themselves)
    "openai": "OpenAI", "anthropic": "Anthropic", "boto3": "AWS (Bedrock/other via boto3)", "google-genai": "Google Gemini",
    "google-generativeai": "Google Gemini", "azure-ai-inference": "Azure AI", "ollama": "Ollama", "litellm": "LiteLLM",
    "@anthropic-ai/sdk": "Anthropic", "ai": "Vercel AI SDK", "@aws-sdk/client-bedrock-runtime": "AWS Bedrock",
    "mistralai": "Mistral", "cohere": "Cohere", "azure.ai.openai": "Azure OpenAI", "awssdk.bedrockruntime": "AWS Bedrock",
}
DATA_STORE_DEPS = {
    "chromadb": "Chroma", "qdrant-client": "Qdrant", "pgvector": "pgvector", "psycopg": "PostgreSQL", "psycopg2": "PostgreSQL",
    "psycopg2-binary": "PostgreSQL", "asyncpg": "PostgreSQL", "sqlalchemy": "SQL (SQLAlchemy)", "pymongo": "MongoDB", "redis": "Redis",
    "pinecone": "Pinecone", "pinecone-client": "Pinecone", "faiss-cpu": "FAISS", "weaviate-client": "Weaviate", "opensearch-py": "OpenSearch",
    "pg": "PostgreSQL", "mongodb": "MongoDB", "ioredis": "Redis", "mysql-connector-python": "MySQL", "boto3": "AWS (S3/DynamoDB possible)",
}
FRAMEWORK_DEPS = {
    "fastapi": "FastAPI", "flask": "Flask", "django": "Django", "streamlit": "Streamlit", "gradio": "Gradio", "next": "Next.js",
    "react": "React", "express": "Express", "@nestjs/core": "NestJS", "langchain": "LangChain", "langgraph": "LangGraph",
    "llama-index": "LlamaIndex", "crewai": "CrewAI", "openai-agents": "OpenAI Agents SDK", "claude-agent-sdk": "Claude Agent SDK",
    "spring-boot-starter-web": "Spring Boot", "spring-ai-bom": "Spring AI", "langchain4j": "LangChain4j", "torch": "PyTorch",
    "tensorflow": "TensorFlow", "transformers": "Hugging Face Transformers", "pydantic-ai": "Pydantic AI", "ai": "Vercel AI SDK",
    "aws-cdk-lib": "AWS CDK", "strands-agents": "AWS Strands", "google-adk": "Google ADK",
}
INTEGRATION_DEPS = {"stripe": "Stripe", "twilio": "Twilio", "slack-sdk": "Slack", "@slack/web-api": "Slack", "sendgrid": "SendGrid",
                    "stripe-java": "Stripe", "requests": "HTTP APIs", "httpx": "HTTP APIs", "axios": "HTTP APIs", "sentry-sdk": "Sentry"}
MODEL_LITERAL = re.compile(
    r"""["']((?:(?:us|eu|apac|global)\.)?(?:anthropic\.claude[\w.\-:]+|amazon\.(?:nova|titan)[\w.\-:]+|meta\.llama[\w.\-:]+|"""
    r"""gpt-[\w.\-]+|claude-[\w.\-]+|gemini-[\w.\-]+))["']""")
TYPE_REFERENCES = {
    "chatbot": ["prompts-and-parameters.md", "reliability-resiliency.md"],
    "rag": ["rag.md", "prompts-and-parameters.md"],
    "agent": ["agents-and-tools.md", "agent-frameworks.md", "flow-tracing.md"],
    "mcp": ["mcp.md", "agents-and-tools.md"],
    "vision": ["vision-and-ml.md", "multimodal.md"],
    "document_ai": ["document-ai.md", "multimodal.md"],
    "voice": ["voice-realtime.md"],
    "text_to_sql": ["text-to-sql.md"],
    "ml_training": ["vision-and-ml.md"],
    "fine_tuning": ["vision-and-ml.md"],
    "model_serving": ["vision-and-ml.md", "reliability-resiliency.md"],
    "data_pipeline": ["rag.md", "reliability-resiliency.md"],
    "image_generation": ["multimodal.md"],
    "ai_frontend": ["stack-typescript.md", "prompts-and-parameters.md"],
    "nlp": ["vision-and-ml.md", "prompts-and-parameters.md"],
    "unknown": ["general-review.md"],
}
ALWAYS_REFERENCES = ["general-review.md", "ai-generated-code.md", "governance-security.md", "checks-index.md"]
STACK_REFERENCES = {"TypeScript": "stack-typescript.md", "JavaScript": "stack-typescript.md", "Java": "stack-java-spring-ai.md",
                    "Kotlin": "stack-java-spring-ai.md", "Python": "sdk-and-cdk.md", "C#": "sdk-and-cdk.md"}


def norm(name: str) -> str:
    return name.strip().lower().replace("_", "-")


def is_non_product(rel: PurePosixPath) -> bool:
    return any(p.lower() in NON_PRODUCT_DIRS for p in rel.parts[:-1]) or rel.name.startswith("test_") \
        or rel.name.endswith(("_test.py", ".test.ts", ".spec.ts", "Test.java", "Tests.cs", ".test.js"))


def parse_deps(path: Path) -> set[str]:
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return set()
    name, deps = path.name, set()
    if name == "package.json":
        try:
            data = json.loads(text)
        except ValueError:
            return deps
        for sect in ("dependencies", "peerDependencies", "optionalDependencies"):  # devDependencies score nothing
            deps |= {norm(k) for k in (data.get(sect) or {})}
    elif name.startswith("requirements") and name.endswith((".txt", ".in")):
        if any(w in name for w in ("dev", "test", "lint", "docs")):
            return deps
        for line in text.splitlines():
            m = re.match(r"^\s*([A-Za-z0-9_.\-]+)", line.split("#")[0])
            if m and not line.strip().startswith("-"):
                deps.add(norm(m.group(1)))
    elif name == "pyproject.toml":
        for m in re.finditer(r"^\s*dependencies\s*=\s*\[", text, re.M):
            depth, i, in_str = 0, m.end() - 1, None
            while i < len(text):  # bracket matching that ignores brackets inside strings like "uvicorn[standard]"
                c = text[i]
                if in_str:
                    in_str = None if c == in_str else in_str
                elif c in "\"'":
                    in_str = c
                elif c == "[":
                    depth += 1
                elif c == "]":
                    depth -= 1
                    if depth == 0:
                        break
                i += 1
            block = text[m.end():i]
            deps |= {norm(d) for d in re.findall(r"[\"']\s*([A-Za-z0-9_.\-]+)", block)}
        sec = re.search(r"^\[tool\.poetry\.dependencies\]\s*$(.*?)(?=^\[|\Z)", text, re.M | re.S)
        if sec:
            deps |= {norm(d) for d in re.findall(r"^([A-Za-z0-9_.\-]+)\s*=", sec.group(1), re.M)}
    elif name == "pom.xml":
        deps |= {norm(a) for a in re.findall(r"<artifactId>([^<]+)</artifactId>", text)}
    elif name.startswith("build.gradle"):
        deps |= {norm(a) for a in re.findall(r"[\"'][\w.\-]+:([\w.\-]+)(?::[^\"']*)?[\"']", text)}
    elif name.endswith(".csproj"):
        deps |= {norm(a) for a in re.findall(r'PackageReference\s+Include="([^"]+)"', text)}
    return deps


def find_roots(base: Path) -> list[Path]:
    roots = {base}
    for p in base.rglob("*"):
        if not p.is_file():
            continue
        rel = p.relative_to(base)
        if any(part in SKIP_DIRS for part in rel.parts[:-1]):
            continue
        if is_non_product(PurePosixPath(rel.as_posix())):
            continue
        if p.name in MANIFESTS or p.name.startswith("requirements") and p.suffix in (".txt", ".in") or p.suffix == ".csproj":
            roots.add(p.parent)
    return sorted(roots)


def nearest_root(rel_dir: Path, roots_rel: list[Path]) -> Path:
    best = Path(".")
    for r in roots_rel:
        if r == Path(".") or rel_dir == r or r in rel_dir.parents:
            if len(r.parts) >= len(best.parts):
                best = r
    return best


def scan_repo(base: Path) -> dict:
    roots = find_roots(base)
    roots_rel = [r.relative_to(base) if r != base else Path(".") for r in roots]
    info: dict[Path, dict] = {r: {"deps": set(), "files": [], "markers": set(), "deployed": [], "langs": Counter(), "iac": False}
                              for r in roots_rel}
    skipped_non_product = 0
    all_files = []
    for p in base.rglob("*"):
        if not p.is_file():
            continue
        rel = p.relative_to(base)
        if any(part in SKIP_DIRS for part in rel.parts[:-1]):
            continue
        all_files.append(rel)
    for rel in all_files:
        root = nearest_root(rel.parent, roots_rel)
        st = info[root]
        non_product = is_non_product(PurePosixPath(rel.as_posix()))
        name = rel.name
        if non_product:
            skipped_non_product += 1
            continue
        if name in MANIFESTS or name.startswith("requirements") or rel.suffix == ".csproj":
            st["deps"] |= parse_deps(base / rel)
        if name in ("Dockerfile", "docker-compose.yml", "docker-compose.yaml", "compose.yaml", "Procfile", "serverless.yml", "template.yaml",
                    "cdk.json", "buildspec.yml", "buildspec.yaml") or name.startswith("Dockerfile") or rel.suffix in (".tf", ".bicep"):
            st["deployed"].append(rel.as_posix())
            if rel.suffix in (".tf", ".bicep") or name in ("cdk.json", "template.yaml"):
                st["iac"] = True
        st["markers"].add(name)
        for part in rel.parts[:-1]:
            st["markers"].add(part)
        if rel.suffix.lower() in (".onnx", ".pt", ".engine", ".safetensors", ".gguf"):
            st["markers"].add(rel.suffix.lower())
        lang = SRC_EXTS.get(rel.suffix.lower())
        if lang:
            st["langs"][lang] += 1
            if len(st["files"]) < MAX_FILES_PER_ROOT:
                st["files"].append(rel)
    return {"roots": info, "skipped_non_product": skipped_non_product}


def entrypointish(rel: Path, text: str) -> bool:
    return bool(rel.stem.lower() in {"main", "app", "server", "index", "application", "handler", "lambda_function", "route", "cli", "api"}
                or re.search(r"__name__\s*==\s*[\"']__main__|@(?:app|router)\.(?:get|post|put)|@(?:Rest)?Controller|app\.listen\(|export\s+async\s+function\s+POST|public static void main", text))


def classify_root(base: Path, rel_root: Path, st: dict) -> dict:
    scores = {t: {"dep": [], "code": [], "marker": [], "entry": []} for t in TYPES}
    deps = st["deps"]
    for t, sig in TYPES.items():
        for d in sig["deps"]:
            if d in deps or (d in PREFIX_DEPS and any(x.startswith(d) for x in deps)):
                scores[t]["dep"].append(d)
        for mk in sig["markers"]:
            if mk in st["markers"]:
                scores[t]["marker"].append(mk)
    model_literals, provider_seen = Counter(), set()
    code_hits: dict[str, set] = defaultdict(set)
    notes = set()
    texts_seen = 0
    for rel in st["files"]:
        try:
            p = base / rel
            if p.stat().st_size > MAX_FILE_BYTES:
                notes.add(f"skipped large file {rel.as_posix()}")
                continue
            text = p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        texts_seen += 1
        is_entry = entrypointish(rel, text)
        for m in MODEL_LITERAL.finditer(text):
            model_literals[m.group(1)] += 1
        has_image_payload = bool(IMAGE_PAYLOAD.search(text))
        for t, sig in TYPES.items():
            if t == "chatbot" and has_image_payload:
                continue  # a model call that carries an image is a vision call; one analyze(image, prompt) is not a chatbot
            for pat in sig["code"]:
                if re.search(pat, text):
                    if pat not in code_hits[t]:
                        scores[t]["code"].append(f"{pat} @ {rel.as_posix()}")
                        code_hits[t].add(pat)
                    if is_entry and rel.as_posix() not in [e.split(" @ ")[-1] for e in scores[t]["entry"]]:
                        scores[t]["entry"].append(f"{pat} @ {rel.as_posix()}")
    out = {}
    for t, s in scores.items():
        dep_pts = len(set(s["dep"]))
        code_pts = 2 * min(len(s["code"]), 3)
        mk_pts = 2 * min(len(s["marker"]), 2)
        entry_pts = 3 if s["entry"] else 0
        total = min(dep_pts, 4) + code_pts + mk_pts + entry_pts
        if total == 0:
            continue
        has_dep, has_code, has_marker, has_entry = bool(s["dep"]), bool(s["code"]), bool(s["marker"]), bool(s["entry"])
        if has_dep and has_code and (has_marker or has_entry):
            conf = "High"
        elif (has_dep and has_code) or (has_marker and has_code) or (len(s["code"]) >= 2 and has_entry):
            conf = "Medium"  # code-only evidence counts when several distinct patterns sit in an entrypoint
        else:
            conf = "Low"
        out[t] = {"score": total, "confidence": conf,
                  "evidence": {"dependencies": sorted(set(s["dep"]))[:6], "code": s["code"][:4], "markers": s["marker"][:4],
                               "entrypoints": s["entry"][:3]}}
    return {"types": out, "models": model_literals, "notes": sorted(notes), "files_read": texts_seen}


def refine(types: dict, deps: set, markers: set) -> dict:
    """Co-occurrence rules that remove well-known false positives."""
    t = dict(types)
    # a thin gateway to a hosted LLM is not a model-serving system
    if "model_serving" in t and not (set(TYPES["model_serving"]["deps"]) & deps or set(TYPES["model_serving"]["markers"]) & markers):
        t.pop("model_serving")
    # generic 'boto3' / 'pillow' / 'torch' alone do not make a type
    for key, weak in (("chatbot", {"boto3"}), ("vision", {"pillow"}), ("ml_training", {"torch", "mlflow", "wandb"})):
        if key in t:
            ev = t[key]["evidence"]
            if set(ev["dependencies"]) <= weak and not ev["code"] and not ev["markers"]:
                t.pop(key)
    # agent via generic 'langchain' dependency only is not an agent
    if "agent" in t:
        ev = t["agent"]["evidence"]
        if set(ev["dependencies"]) <= {"langchain"} and not ev["code"]:
            t.pop("agent")
    # a chatbot is implied by every agent/rag; keep both but do not let a bare SDK hide the richer type
    if "ai_frontend" in t and not ({"@ai-sdk/react", "@copilotkit/react-core"} & deps) and not t["ai_frontend"]["evidence"]["code"]:
        t.pop("ai_frontend")
    return t


def detect(path: Path) -> dict:
    base = path if path.is_dir() else path.parent
    repo = scan_repo(base)
    components, lang_total, all_models = [], Counter(), Counter()
    all_deps: set[str] = set()
    for rel_root, st in repo["roots"].items():
        if not st["files"] and not st["deps"]:
            continue
        cls = classify_root(base, rel_root, st)
        types = refine(cls["types"], st["deps"], st["markers"])
        all_deps |= st["deps"]
        lang_total.update(st["langs"])
        all_models.update(cls["models"])
        providers = sorted({PROVIDER_DEPS[d] for d in st["deps"] if d in PROVIDER_DEPS})
        provider_only = bool(providers) and not any(v["confidence"] in ("High", "Medium") for v in types.values())
        components.append({
            "root": rel_root.as_posix() or ".",
            "languages": dict(st["langs"].most_common()),
            "frameworks": sorted({FRAMEWORK_DEPS[d] for d in st["deps"] if d in FRAMEWORK_DEPS}),
            "ai_services": providers,
            "data_stores": sorted({DATA_STORE_DEPS[d] for d in st["deps"] if d in DATA_STORE_DEPS}),
            "integrations": sorted({INTEGRATION_DEPS[d] for d in st["deps"] if d in INTEGRATION_DEPS}),
            "deployment_files": st["deployed"][:6],
            "deployed": bool(st["deployed"]),
            "iac": st["iac"],
            "types": types,
            "provider_sdk_only": provider_only,
            "notes": cls["notes"],
        })
    for c in components:
        c["best"] = max((v["score"] for v in c["types"].values()), default=0)
    # primary = highest-scoring type across deployed roots (all roots if none are deployed)
    pool = [c for c in components if c["deployed"]] or components
    solid = lambda c: {t: v for t, v in c["types"].items() if v["confidence"] in ("High", "Medium")}  # noqa: E731
    pool = [c for c in pool if solid(c)] or [c for c in components if solid(c)]
    primary = None
    if pool:  # a Low-confidence guess is never promoted to "primary type"; it stays in the component's own types and unknown_components
        c0 = max(pool, key=lambda c: max(v["score"] for v in solid(c).values()))
        t0 = max(solid(c0).items(), key=lambda kv: kv[1]["score"])
        primary = {"type": t0[0], "label": TYPES[t0[0]]["label"], "confidence": t0[1]["confidence"], "root": c0["root"]}
    secondary: dict[str, dict] = {}
    for c in components:
        for t, v in c["types"].items():
            if v["confidence"] in ("High", "Medium") and not (primary and t == primary["type"]):
                cur = secondary.get(t)
                if not cur or v["score"] > cur["score"]:
                    secondary[t] = {"type": t, "label": TYPES[t]["label"], "confidence": v["confidence"], "score": v["score"], "root": c["root"]}
    unknown = []
    for c in components:
        if not c["types"] or all(v["confidence"] == "Low" for v in c["types"].values()):
            if c["ai_services"] or c["types"]:
                unknown.append({"root": c["root"], "why": "AI service/SDK or weak signals present but no recognizable architecture shape "
                                + ("(provider SDK only)" if c["provider_sdk_only"] else "(low-confidence signals only)")})
    primary_conf = primary["confidence"] if primary else None
    review_types = ([primary["type"]] if primary else []) + list(secondary)
    refs: list[str] = []
    for t in review_types or ["unknown"]:
        refs += TYPE_REFERENCES.get(t, [])
    if unknown or not review_types:
        refs += TYPE_REFERENCES["unknown"]
    for lang in lang_total:
        if lang in STACK_REFERENCES:
            refs.append(STACK_REFERENCES[lang])
    refs += ALWAYS_REFERENCES
    references = list(dict.fromkeys(refs))
    not_verified = [
        "Runtime behaviour, deployed configuration and production data were not inspected (static detection only).",
        "Detection is evidence from files; the reviewer must confirm the architecture by reading the code before relying on it.",
    ]
    if not any(c["iac"] for c in components):
        not_verified.append("No infrastructure-as-code found in this tree; cloud permissions and network boundaries are not reviewed.")
    for n in sorted({n for c in components for n in c.get("notes", [])})[:10]:
        not_verified.append(f"Not read: {n}.")  # e.g. a source file over the size limit
    if repo["skipped_non_product"]:
        not_verified.append(f"{repo['skipped_non_product']} file(s) under tests/examples/docs were excluded from scoring.")
    if not (primary or secondary):
        not_verified.append("No AI architecture recognized: apply the general review methodology and list unknown components.")
    return {
        "scanned_path": str(base),
        "primary_type": primary,
        "secondary_types": sorted(secondary.values(), key=lambda s: -s["score"]),
        "hybrid": bool(secondary) and bool(primary),
        "components": [{k: v for k, v in c.items() if k != "best"} for c in components if c["types"] or c["ai_services"] or c["deployed"]],
        "languages": dict(lang_total.most_common()),
        "ai_models_referenced": [m for m, _ in all_models.most_common(8)],
        "review_references": references,
        "unknown_components": unknown,
        "confidence_note": "Low confidence or unknown type never stops the review: general-review.md applies." if (not primary or primary_conf == "Low" or unknown) else "",
        "not_verified": not_verified,
    }


def render_md(d: dict) -> str:
    L = ["# Project detection (static, evidence-based; confirm from code)", ""]
    p = d["primary_type"]
    L.append(f"**Primary type:** {p['label']} ({p['confidence']}, root `{p['root']}`)" if p else "**Primary type:** none recognised - use the general review")
    if d["secondary_types"]:
        L.append("**Other components:** " + "; ".join(f"{s['label']} ({s['confidence']}, `{s['root']}`)" for s in d["secondary_types"]))
    L.append(f"**Hybrid:** {'yes' if d['hybrid'] else 'no'}")
    L.append("**Languages:** " + (", ".join(f"{k} ({v})" for k, v in d["languages"].items()) or "n/a"))
    L.append("**AI models referenced:** " + (", ".join(d["ai_models_referenced"]) or "none found"))
    L.append("")
    for c in d["components"]:
        L.append(f"- `{c['root']}`: frameworks {c['frameworks'] or '-'}; AI services {c['ai_services'] or '-'}; data {c['data_stores'] or '-'}; "
                 f"deployed {'yes' if c['deployed'] else 'not evident'}; types " + (", ".join(f"{t}({v['confidence']})" for t, v in c["types"].items()) or "none"))
    L += ["", "**Review references to load:** " + ", ".join(d["review_references"])]
    if d["unknown_components"]:
        L += ["", "**Unknown components:**"] + [f"- `{u['root']}`: {u['why']}" for u in d["unknown_components"]]
    if d["confidence_note"]:
        L += ["", d["confidence_note"]]
    L += ["", "**Not verified:**"] + [f"- {n}" for n in d["not_verified"]]
    return "\n".join(L)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("path")
    ap.add_argument("--format", choices=["json", "md"], default="json")
    a = ap.parse_args(argv)
    p = Path(a.path).resolve()
    if not p.exists():
        print(f"path not found: {p}", file=sys.stderr)
        return 2
    d = detect(p)
    print(json.dumps(d, indent=2) if a.format == "json" else render_md(d))
    return 0


if __name__ == "__main__":
    sys.exit(main())
