#!/usr/bin/env python3
"""
scan_llm_code.py - heuristic first-pass scanner for LLM / GenAI application code.

Covers Python, .NET (C#), AWS CDK (Python / TypeScript / C#), basic Terraform and Bicep,
and dependency files. Output is a list of LEADS, not verdicts: every hit must be confirmed
in context. Severities come from references/checks-index.md (the skill's single source of
truth); confidence (high | medium | low) says how strong the evidence is.

Usage:
    python scan_llm_code.py <path> [--format md|json|sarif] [--fail-on P0|P1|P2]
                                   [--min-severity P2] [--baseline previous.json] [--include-tests]

Suppress a reviewed finding on its line (or the line above) with a comment:
    # llm-review: ignore[REL-01]        (or "llm-review: ignore" for every rule on that line)

Exit code: 0 normally; 1 if --fail-on is set and an unsuppressed finding at or above that
severity exists; 2 on bad arguments. Secret values are never printed.
"""
from __future__ import annotations

import argparse
import fnmatch
import json
import re
import sys
from collections import defaultdict
from dataclasses import asdict, dataclass
from pathlib import Path, PurePosixPath

SEV_ORDER = {"P0": 0, "P1": 1, "P2": 2}
SKIP_DIRS = {
    ".git", "node_modules", "venv", ".venv", "env", "__pycache__", "bin", "obj",
    "cdk.out", ".mypy_cache", ".pytest_cache", ".ruff_cache", ".hypothesis", ".nox", ".tox",
    "dist", "build", "site-packages", ".idea", ".vs", ".vscode", ".terraform", "coverage",
    "htmlcov", ".eggs", ".cache", ".next", ".serverless", ".aws-sam", "target",
    ".claude", ".cursor", ".kiro", ".agents", ".agent", "_agents", "_agent", ".gemini", ".codex", ".windsurf",  # agent tooling and installed skills (incl. this one), not application code
}
SKIP_DIR_PREFIXES = (".venv", "venv")
CODE_EXTS = {".py", ".cs", ".ts", ".tsx", ".js", ".mjs", ".java", ".properties", ".tf", ".tfvars", ".bicep", ".yaml", ".yml", ".ipynb", ".csproj"}
LOCK_FILES = {"uv.lock", "poetry.lock", "pdm.lock", "Pipfile.lock"}
NPM_LOCK_FILES = {"package-lock.json", "yarn.lock", "pnpm-lock.yaml", "bun.lockb"}
CHECK_PREFIXES = {"PRM", "RAG", "REL", "GOV", "SDK", "IAC", "AGT", "MMD", "GEN", "FLW", "AIG", "MCP", "VML", "DOC", "VOI", "SQL"}
MAX_BYTES = 1_000_000

INDEX_PATH = Path(__file__).resolve().parent.parent / "references" / "checks-index.md"
INDEX_ROW = re.compile(r"^\|\s*([A-Z]{3}-\d{2})\s*\|\s*([^|]+?)\s*\|\s*(P[012])\s*\|", re.M)


def load_check_index(path: Path = INDEX_PATH) -> dict[str, tuple[str, str]]:
    """Return {check_id: (default_severity, title)} from the skill's check index."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        print(f"warning: check index not found at {path}; using P1 for every rule", file=sys.stderr)
        return {}
    return {m.group(1): (m.group(3), m.group(2)) for m in INDEX_ROW.finditer(text)}


@dataclass
class Finding:
    rule: str
    severity: str
    confidence: str  # high | medium | low
    file: str
    line: int
    message: str
    fix: str
    title: str = ""
    status: str = "lead"  # scanner output is never a confirmed finding; the reviewer confirms in context


@dataclass
class SrcFile:
    rel: str
    ext: str
    text: str
    name: str
    is_test: bool
    code: str = ""  # the same text with comments blanked (same length), so rules do not match comments or JSDoc


# --------------------------------------------------------------------------- helpers

def line_of(text: str, idx: int) -> int:
    return text.count("\n", 0, idx) + 1


_C_LIKE_TOKENS = re.compile(r"//[^\n]*|/\*.*?\*/|\"(?:\\.|[^\"\\\n])*\"|'(?:\\.|[^'\\\n])*'|`(?:\\.|[^`\\])*`", re.S)
_PY_TOKENS = re.compile(r"#[^\n]*|\"\"\".*?\"\"\"|\'\'\'.*?\'\'\'|\"(?:\\.|[^\"\\\n])*\"|'(?:\\.|[^'\\\n])*'", re.S)
C_LIKE_EXTS = {".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".java", ".cs", ".kt", ".go", ".rs", ".bicep"}


def strip_comments(text: str, ext: str) -> str:
    """Blank out comments (same length, newlines kept) so rules never match text inside a comment or JSDoc block."""
    def blank(m):
        s = m.group(0)
        return re.sub(r"[^\n]", " ", s)
    if ext == ".py":
        try:
            import io
            import tokenize
            starts, pos = [], 0
            for ln in text.split("\n"):
                starts.append(pos)
                pos += len(ln) + 1
            out = list(text)
            toks = list(tokenize.generate_tokens(io.StringIO(text).readline))
            for idx, tok in enumerate(toks):
                docstring = (tok.type == tokenize.STRING and (idx == 0 or toks[idx - 1].type in (tokenize.NEWLINE, tokenize.NL, tokenize.INDENT, tokenize.DEDENT))
                             and idx + 1 < len(toks) and toks[idx + 1].type == tokenize.NEWLINE)  # a bare string statement: a docstring
                if tok.type == tokenize.COMMENT or docstring:
                    a, b = starts[tok.start[0] - 1] + tok.start[1], starts[tok.end[0] - 1] + tok.end[1]
                    for i in range(a, min(b, len(out))):
                        if out[i] != "\n":
                            out[i] = " "
            return "".join(out)
        except Exception:  # noqa: BLE001  (tokenize errors on odd files: fall back to the regex pass)
            return _PY_TOKENS.sub(lambda m: blank(m) if m.group(0).startswith("#") else m.group(0), text)
    if ext in C_LIKE_EXTS:
        return _C_LIKE_TOKENS.sub(lambda m: blank(m) if m.group(0).startswith(("//", "/*")) else m.group(0), text)
    return text


def in_comment_or_docstring(text: str, pos: int) -> bool:
    """True when `pos` is inside a comment, a trailing comment or a triple-quoted string (docstring or prompt text)."""
    ls = text.rfind("\n", 0, pos) + 1
    prefix = text[ls:pos]
    if prefix.lstrip().startswith(("#", "//", "/*", "*")):
        return True
    if prefix.count('"') % 2 == 0 and prefix.count("'") % 2 == 0 and ("#" in prefix or "//" in prefix):
        return True
    head = text[:pos]
    return head.count('"""') % 2 == 1 or head.count("'''") % 2 == 1


def extract_balanced(text: str, open_idx: int, lang: str, limit: int = 6000, pair: str = "()") -> str:
    """Return text from the opening bracket at open_idx to its match, skipping strings/comments."""
    opener, closer = pair
    depth = 0
    i = open_idx
    n = min(len(text), open_idx + limit)
    in_str = None
    while i < n:
        c = text[i]
        if in_str:
            if c == "\\" and in_str in ('"', "'"):
                i += 2
                continue
            if text.startswith(in_str, i):
                i += len(in_str)
                in_str = None
                continue
            i += 1
            continue
        if text.startswith('"""', i) or text.startswith("'''", i):
            in_str = text[i:i + 3]
            i += 3
            continue
        if c in "\"'":
            in_str = c
            i += 1
            continue
        if lang in ("py", "tf") and c == "#":
            nl = text.find("\n", i)
            i = n if nl == -1 else nl
            continue
        if lang != "py" and text.startswith("//", i):
            nl = text.find("\n", i)
            i = n if nl == -1 else nl
            continue
        if c == opener:
            depth += 1
        elif c == closer:
            depth -= 1
            if depth == 0:
                return text[open_idx:i + 1]
        i += 1
    return text[open_idx:n]


def window(text: str, idx: int, before: int, after: int) -> str:
    lines = text.splitlines()
    ln = line_of(text, idx) - 1
    return "\n".join(lines[max(0, ln - before): ln + after + 1])


def is_test_path(rel: str) -> bool:
    p = PurePosixPath(rel.replace("\\", "/"))
    dirs = {d.lower() for d in p.parts[:-1]}
    name = p.name.lower()
    return bool(
        dirs & {"tests", "test", "__tests__", "spec", "testdata", "fixtures", "bench", "benchmarks"}
        or any(d.endswith(".tests") or d.endswith(".test") for d in dirs)
        or name.startswith("test_") or name.endswith(("_test.py", "tests.cs", "test.cs", ".test.ts", ".spec.ts", ".test-d.ts", ".test.tsx", ".spec.tsx", ".test.js", ".spec.js", ".test.mjs", ".test.jsx"))
    )


def gitignore_matches(rel: str, gitignore_text: str) -> bool:
    """Small .gitignore matcher: enough to decide whether a .env-style file is ignored."""
    path = rel.replace("\\", "/")
    name = path.rsplit("/", 1)[-1]
    ignored = False
    for raw in gitignore_text.splitlines():
        pat = raw.strip()
        if not pat or pat.startswith("#"):
            continue
        negate = pat.startswith("!")
        if negate:
            pat = pat[1:]
        if pat.endswith("/"):
            continue  # directory pattern; not relevant for a single file check
        anchored = pat.startswith("/")
        pat = pat.lstrip("/")
        if pat.startswith("**/"):
            pat = pat[3:]
            anchored = False
        hit = fnmatch.fnmatch(path, pat) if ("/" in pat or anchored) else fnmatch.fnmatch(name, pat)
        if hit:
            ignored = not negate
    return ignored


# --------------------------------------------------------------------------- patterns

SECRET_PATTERNS = [
    ("Anthropic API key", re.compile(r"sk-ant-[A-Za-z0-9_\-]{20,}")),
    ("OpenAI-style API key", re.compile(r"\bsk-(?!ant-)(?:proj-)?[A-Za-z0-9_\-]{32,}")),
    ("AWS access key id", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("Google API key", re.compile(r"\bAIza[0-9A-Za-z_\-]{35}\b")),
    ("Private key block", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |)PRIVATE KEY-----[\sA-Za-z0-9+/=]{60,}")),  # header plus a real-sized body; a 2-line sample in a test is not a key
    ("Hugging Face token", re.compile(r"\bhf_[A-Za-z0-9]{30,}\b")),
    ("GitHub token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36,}\b")),
]
# NAME_KEY = "long mixed value": provider keys often have no 'api' in the name (DG_KEY, ELEVEN_KEY). Needs letters AND digits, 24+ chars.
KEY_LITERAL = re.compile(r"""(?<![A-Za-z0-9])([A-Za-z0-9]+(?:_[A-Za-z0-9]+)*_KEY)\s*[:=]\s*["']([A-Za-z0-9_\-+/=]{24,})["']""")
GENERIC_SECRET = re.compile(
    r"""(?i)(?<![A-Za-z0-9])(api[_-]?key|secret|token|password|passwd|connection[_-]?string|access[_-]?key)\w*["']?\s*[:=]\s*["']([A-Za-z0-9_\-/+=.;:@]{16,})["']"""
)
PLACEHOLDER = re.compile(r"(?i)(your|xxx|example|placeholder|changeme|<|\$\{|%\(|dummy|test|sample|redacted|\*\*\*|^https?:)")
IDENTIFIER_LIKE = re.compile(r"[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+|_*[a-z]+(?:[_.\-][a-z]+){1,}|[A-Za-z]+(?:-[A-Za-z]+)+|_*[A-Za-z]+(?:_[A-Za-z]+)+")  # names, dotted keys (llm.token_count.prompt), hyphenated words
NOISY_RULES = {"AIG-01", "AIG-03", "AIG-04", "GOV-12", "PRM-07", "REL-03", "SDK-01", "SDK-02"}  # measured useful-rate <= 5% (see docs/validation-results.md, Result 11)
TEST_FILE_RULES = {"GOV-01", "AIG-04", "AIG-05", "GEN-10"}  # leads that still apply inside test code
TRANSLATION_PATH = re.compile(r"(?i)(?:^|[\\/])(?:locales?|i18n|translations?|lang(?:uages)?)[\\/]")
DOTNET_KEY_LITERAL = re.compile(r"""new\s+(?:AzureKeyCredential|ApiKeyCredential)\(\s*"[^"]{12,}"\s*\)""")

LLM_IMPORT_PY = re.compile(
    r"^\s*(?:import|from)\s+(anthropic|openai|langchain\w*|langgraph|llama_index|litellm|semantic_kernel|"
    r"google\.generativeai|google\.genai|vertexai|cohere|mistralai|ollama|autogen|crewai|agents|"
    r"pydantic_ai|azure\.ai\.\w+|strands|mcp)\b|bedrock-runtime|bedrock-agent-runtime",
    re.M,
)
LLM_USING_CS = re.compile(
    r"^\s*using\s+(OpenAI|Azure\.AI\.OpenAI|Azure\.AI\.Inference|Anthropic|Microsoft\.Extensions\.AI|"
    r"Microsoft\.SemanticKernel|Amazon\.BedrockRuntime|Google\.Cloud\.AIPlatform|OllamaSharp|"
    r"Microsoft\.Agents|ModelContextProtocol)\b",
    re.M,
)
CDK_MARKER = re.compile(r"aws_cdk|aws-cdk-lib|Amazon\.CDK|from constructs import|cdktf")

PY_CALL = re.compile(
    r"\.(messages\.create|messages\.stream|chat\.completions\.create|chat\.completions\.parse|"
    r"responses\.create|responses\.parse|completions\.create|embeddings\.create|"
    r"invoke_model_with_response_stream|invoke_model|converse_stream|converse|"
    r"generate_content_async|generate_content)\s*\("
)
CLIENT_CTOR_PY = re.compile(
    r"\b(?:anthropic\.|openai\.)?(?:Async)?(?:Anthropic|AnthropicBedrock|AnthropicVertex|OpenAI|AzureOpenAI)\s*\(|"
    r"boto3\.client\(\s*[\"']bedrock-runtime[\"']|genai\.Client\("
)
CS_CALL = re.compile(
    r"\.(CompleteChatAsync|CompleteChatStreamingAsync|GetResponseAsync|GetStreamingResponseAsync|"
    r"CompleteAsync|GetChatCompletionsAsync|InvokeAsync|InvokePromptAsync|ConverseAsync|"
    r"InvokeModelAsync|GetChatMessageContentAsync|GenerateAsync)\s*\("
)
CS_CALL_STRONG = re.compile(
    r"\.(CompleteChatAsync|CompleteChatStreamingAsync|GetResponseAsync|GetStreamingResponseAsync|"
    r"GetChatCompletionsAsync|InvokePromptAsync|ConverseAsync|InvokeModelAsync|GetChatMessageContentAsync)\s*\("
)
CS_TIMEOUT_CONFIG = re.compile(
    r"AddStandardResilienceHandler|AddResilienceHandler|Polly|ClientRetryPolicy|NetworkTimeout|"
    r"HttpClient\.Timeout|\.Timeout\s*=|Timeout\s*=\s*TimeSpan"
)
MAXTOK = re.compile(
    r"\b(max_tokens|max_completion_tokens|max_output_tokens|maxTokens|max_new_tokens|MaxTokens|"
    r"MaxOutputTokenCount|MaxOutputTokens|MaxCompletionTokens|maxTokenCount)\b"
)
TIMEOUT = re.compile(r"(?i)\b(timeout|request_timeout|read_timeout)\b")
TEMPERATURE = re.compile(r"(?i)\btemperature\b")
TOP_P = re.compile(r"\b(top_p|topP|TopP)\b")
MODEL_LITERAL = re.compile(
    r"""["']((?:(?:us|eu|apac|global|us-gov|jp|au|ca)\.)?(?:anthropic\.claude[\w.\-:]+|amazon\.(?:nova|titan)[\w.\-:]+|"""
    r"""meta\.llama[\w.\-:]+|mistral\.[\w.\-:]+|cohere\.[\w.\-:]+|deepseek\.[\w.\-:]+|"""
    r"""gpt-[\w.\-]+|o[134](?:-mini|-pro)?(?:-\d{4}-\d{2}-\d{2})?|claude-[\w.\-]+|gemini-[\w.\-]+))["']"""
)
DATED = re.compile(r"\d{8}|\d{4}-\d{2}-\d{2}|-v\d+(?::\d+)?$|:\d+$")
USAGE_REF = re.compile(
    r"usage|input_tokens|output_tokens|prompt_tokens|completion_tokens|inputTokens|outputTokens|"
    r"InputTokenCount|OutputTokenCount|TotalTokenCount|TokenUsage"
)
STOP_REF = re.compile(r"stop_reason|finish_reason|stopReason|FinishReason|StopReason")
LOOP_BOUND = re.compile(
    r"(?i)max_?iter|max_?steps|max_?turns|max_?rounds|MaximumIterations|MaximumAutoInvokeAttempts|"
    r"recursion_limit|MAX_[A-Z_]*(?:ITER|STEP|TURN|ROUND|LOOP)|\brange\s*\(|deadline|"
    r"\b(?:step|steps|turn|turns|iteration|iterations|attempt|attempts|hops?|count|n_calls)\s*>=?\s*\w+"
)
STOP_LOOP_COND = re.compile(r"stop_reason|finish_reason|stopReason|FinishReason|StopReason|tool_calls|tool_use|toolUse|ToolCalls|requires_action")
WORKER_LOOP = re.compile(r"(?i)receive_message|\.get\(\s*timeout|queue|poll|sleep\(|serve_forever|consume")
TRUNCATE_HISTORY = re.compile(
    r"\[-\s*\w+\s*:\]|\[-\d+:\]|(?i:trim|truncat|summar|max_history|history_limit|max_turns|max_messages)|"
    r"pop\(0\)|maxlen\s*="
)
HIST_APPEND = re.compile(
    r"^[ \t]*((?:self\.)?\w+)(\[[^\]\n]+\])?\.append\(\s*(?:\{\s*[\"']role[\"']|dict\(\s*role\s*=)", re.M
)
CACHE_BUST = re.compile(
    r"""(?i)\b\w*(?:system|instruction)\w*\s*=\s*f(?:\"\"\"|'''|"|')([^"'\n]{0,120}?)\{[^}]*(?:now\(|today\(|utcnow|time\(\)|uuid|request_id|date)"""
)
MEDIA_PY = re.compile(
    r"""["']image["']\s*:\s*\{|["']image_url["']|["']type["']\s*:\s*["'](?:image|input_image|document|image_url)["']|"""
    r"""["']document["']\s*:\s*\{|base64\.b64encode\("""
)
MEDIA_SIZE_CONTROL = re.compile(
    r"(?i)thumbnail\(|resize\(|max_pixels|max_image|max_bytes|max_side|max_dim|max_edge|downscale|"
    r"len\(\s*\w*(?:image|img|data|bytes|content|payload)\w*\s*\)\s*>|getsize|\.size\s*>|"
    r"\b\w*(?:normaliz|prepar|resiz|shrink|downscal|compress)\w*\("  # a helper that prepares the media
)
AI_PKG = re.compile(
    r"(?i)^(anthropic|openai|langchain[\w\-]*|langgraph[\w\-]*|llama[-_]index[\w\-]*|litellm|semantic[-_]kernel|"
    r"boto3|botocore|azure-ai[\w\-]*|azure-identity|google-generativeai|google-genai|"
    r"aws-cdk-lib|cohere|mistralai|tiktoken|chromadb|faiss[\w\-]*|pgvector|pydantic|pydantic-ai[\w\-]*|"
    r"strands[\w\-]*|mcp|openai-agents)$"
)
AI_NUGET = re.compile(
    r"(?i)^(OpenAI|Azure\.AI\.\w+|Anthropic[\w.]*|Microsoft\.Extensions\.AI[\w.]*|"
    r"Microsoft\.SemanticKernel[\w.]*|AWSSDK\.Bedrock[\w.]*|Amazon\.CDK[\w.]*|Constructs|"
    r"Microsoft\.Extensions\.Http\.Resilience|OllamaSharp|Microsoft\.Agents[\w.]*|ModelContextProtocol[\w.]*)$"
)
AI_NPM = re.compile(
    r"^(@anthropic-ai/[\w\-]+|openai|aws-cdk-lib|aws-cdk|constructs|@aws-sdk/client-bedrock[\w\-]*|"
    r"langchain|@langchain/[\w\-]+|ai|@ai-sdk/[\w\-]+|@modelcontextprotocol/[\w\-]+|@google/genai)$"
)
SUPPRESS = re.compile(r"llm-review:\s*ignore(?:\[([A-Z0-9,\s-]+)\])?")

TS_EXTS = {".ts", ".tsx", ".js", ".mjs"}
TS_LLM_IMPORT = re.compile(
    r"""from\s+['"](?:ai|openai|@anthropic-ai/sdk|@ai-sdk/[\w-]+|@aws-sdk/client-bedrock-runtime|langchain|@langchain/[\w-]+|"""
    r"""@modelcontextprotocol/[\w-]+|@google/genai|@openai/agents|@anthropic-ai/claude-agent-sdk)(?:/[^'"\n]*)?['"]|"""
    r"""require\(\s*['"](?:openai|@anthropic-ai/sdk|ai)(?:/[^'"\n]*)?['"]\s*\)""")  # subpath imports (openai/helpers/zod, @modelcontextprotocol/sdk/server/mcp.js) count
TS_CALL = re.compile(r"\b(?:generateText|streamText|generateObject|streamObject)\s*\(|\.(?:chat\.completions|responses|messages)\.(?:create|parse|stream)\s*\(|new\s+ConverseCommand\s*\(")
JAVA_LLM = re.compile(r"import\s+(?:org\.springframework\.ai|dev\.langchain4j|software\.amazon\.awssdk\.services\.bedrockruntime|com\.openai|com\.azure\.ai\.openai|com\.anthropic)")
ASSERT_NAMES = ("assert", "expect", "verify", "should")
PY_ALIASES = {"pillow": "pil", "scikit-learn": "sklearn", "pyyaml": "yaml", "opencv-python": "cv2", "opencv-python-headless": "cv2",
              "python-dotenv": "dotenv", "beautifulsoup4": "bs4", "faiss-cpu": "faiss", "faiss-gpu": "faiss", "psycopg2-binary": "psycopg2",
              "pydantic-settings": "pydantic_settings", "python-multipart": "multipart", "google-genai": "google", "google-generativeai": "google",
              "langchain-community": "langchain_community", "llama-index": "llama_index", "pinecone-client": "pinecone", "attrs": "attr",
              "python-jose": "jose", "pyjwt": "jwt", "aws-cdk-lib": "aws_cdk", "azure-identity": "azure", "sentence-transformers": "sentence_transformers"}
PY_TOOLING = {"pytest", "pytest-cov", "pytest-asyncio", "ruff", "black", "mypy", "flake8", "isort", "uvicorn", "gunicorn", "setuptools", "wheel",
              "build", "pip", "hatchling", "poetry-core", "coverage", "pre-commit", "tox", "types-requests", "httpx", "mangum", "awslambdaric",
              "uvloop", "httptools", "watchfiles", "websockets", "orjson", "python-multipart", "email-validator", "cryptography", "certifi"}
LEGACY_API = [
    (re.compile(r"\bopenai\.(?:ChatCompletion|Completion|Embedding)\.create\("), "openai.ChatCompletion/Completion/Embedding.create (removed in openai>=1.0)"),
    (re.compile(r"[\"'](?:text-davinci-\d+|claude-instant[\w.\-]*|claude-v1[\w.\-]*|claude-2(?:\.\d)?|gpt-4-0314|gpt-3\.5-turbo-0301)[\"']"), "model id from a retired generation"),
    (re.compile(r"from\s+langchain\.(?:chains|llms|vectorstores|document_loaders|memory|text_splitter)\b[\w.]*\s+import"
                r"|from\s+langchain\.embeddings\s+import[^\n]*\b\w+Embeddings\b"
                r"|from\s+langchain\.agents\s+import[^\n]*\b(?:AgentExecutor|initialize_agent|AgentType|load_tools|create_(?:react|openai|tool_calling|structured_chat|json|xml)\w*_agent)\b"
                r"|from\s+langchain\.chat_models\s+import[^\n]*\b(?:ChatOpenAI|AzureChatOpenAI|ChatAnthropic|ChatVertexAI|ChatOllama)\b"),
     "legacy LangChain import path (moved to langchain-community/langchain-core or langchain-classic; langchain.agents.create_agent and init_chat_model are the current v1 names)"),
]


class Scanner:
    def __init__(self, root: Path, include_tests: bool = False, index: dict | None = None) -> None:
        self.root = root
        self.include_tests = include_tests
        self.index = load_check_index() if index is None else index
        self.findings: list[Finding] = []
        self.suppressed = 0
        self.files: list[SrcFile] = []
        self.by_rel: dict[str, list[str]] = {}
        self.all_paths: list[str] = []
        self.debt_texts: list[SrcFile] = []
        self.root_gitignore = ""
        self.skipped_large: list[str] = []
        self.repo_timeout_configured = False

    # ------------------------------------------------------------ plumbing
    def add(self, rule, conf, rel, line, msg, fix, sev: str | None = None) -> None:
        default, title = self.index.get(rule, ("P1", ""))
        sev = sev or default
        if rule not in TEST_FILE_RULES and not self.include_tests and is_test_path(rel):
            return  # test code builds fake clients, loaders and prompts on purpose; only secrets and test-quality leads apply there
        lines = self.by_rel.get(rel)
        if lines and line:
            for ln in (line, line - 1):
                if 1 <= ln <= len(lines):
                    text = lines[ln - 1]
                    if ln != line and not text.lstrip().startswith(("#", "//")):
                        continue  # the line above counts only when it is a comment-only line
                    m = SUPPRESS.search(text)
                    if m and (not m.group(1) or rule in {r.strip() for r in m.group(1).split(",")}):
                        self.suppressed += 1
                        return
        self.findings.append(Finding(rule, sev, conf, rel, line, msg, fix, title))

    def load(self) -> None:
        base = self.root if self.root.is_dir() else self.root.parent
        paths = [self.root] if self.root.is_file() else sorted(self.root.rglob("*"))
        for p in paths:
            if not p.is_file():
                continue
            parts = p.relative_to(base).parts[:-1]
            if any(part in SKIP_DIRS or part.startswith(SKIP_DIR_PREFIXES) for part in parts):
                continue
            rel = str(p.relative_to(base))
            self.all_paths.append(rel)
            name = p.name
            ext = p.suffix.lower()
            wanted = (
                ext in CODE_EXTS
                or name.startswith(("appsettings", "requirements", "local.settings"))
                or name in {"pyproject.toml", ".gitignore", "Directory.Packages.props", "package.json"}
                or name.startswith(".env") or name.endswith(".env")
                or (ext == ".md" and re.search(r"(?i)debt", name))
                or (ext == ".json" and re.search(r"(?i)policy|iam|role|stack|template", name))
            )
            if not wanted:
                continue
            try:
                if p.stat().st_size > MAX_BYTES:
                    self.skipped_large.append(rel)
                    continue
                text = p.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            sf = SrcFile(rel, ext, text, name, is_test_path(rel), strip_comments(text, ext))
            if name == ".gitignore":
                if len(p.relative_to(base).parts) == 1:
                    self.root_gitignore = text  # only the repository root .gitignore decides
                continue
            self.by_rel[rel] = text.splitlines()
            if ext == ".md":
                self.debt_texts.append(sf)
            else:
                self.files.append(sf)

    def has_lock(self, names: set[str]) -> bool:
        return any(Path(p).name in names for p in self.all_paths)

    # ------------------------------------------------------------ secrets / model ids
    def scan_secrets(self, f: SrcFile) -> None:
        if f.name in LOCK_FILES | NPM_LOCK_FILES:
            return
        for kind, rx in SECRET_PATTERNS:
            for m in rx.finditer(f.text):
                eol = f.text.find("\n", m.end())
                value = f.text[m.start():m.end() + len(re.match(r"[A-Za-z0-9_\-]*", f.text[m.end():eol if eol != -1 else None]).group(0))]
                if PLACEHOLDER.search(value) or "EXAMPLE" in value:
                    continue  # documentation placeholders (sk-ant-your-..., the AWS docs example key), not credentials
                if f.is_test and not self.include_tests and re.search(r"(.)\1{7,}|abcdefghijklm|0123456789|123456", value):
                    continue  # obviously fake values in test fixtures (AAAA..., abcdef..., 123456)
                self.add("GOV-01", "high", f.rel, line_of(f.text, m.start()),
                         f"Possible hard-coded {kind} (value not shown).",
                         "Rotate the credential now, remove from history, load from a secret store or use identity-based auth.")
        if f.is_test and not self.include_tests:
            return  # generic name=value heuristics are mostly fixtures in tests; provider patterns above still run
        if TRANSLATION_PATH.search(f.rel):
            return  # UI translation files hold words like "token" as labels, not credentials
        for m in GENERIC_SECRET.finditer(f.text):
            if PLACEHOLDER.search(m.group(2)):
                continue
            if re.match(r"(?:arn:|phc_|pk_(?:live|test)_|sb_publishable_|/[\w\-./]*$|urn:)", m.group(2)):
                continue  # a URL path, an AWS ARN is an identifier; PostHog project keys and publishable keys are public by design
            ls = f.text.rfind("\n", 0, m.start()) + 1
            nm = re.match(r"\s*(?:export\s+|const\s+|let\s+|var\s+|final\s+|static\s+|private\s+|public\s+)*(?:[\w<>\[\]]+\s+)?[\"']?([\w.\-]+)[\"']?\s*[:=]", f.text[ls:ls + 160])
            if nm and re.search(r"(?i)(?:[_.\-]|[a-z])(?:id|arn|name|ref|path|url|uri|endpoint|region|type|kind|scheme)$", nm.group(1)) and not re.search(r"(?i)(?:secret|token|password|key)$", nm.group(1)):
                continue  # kms_key_id, secretName, SECRET_ARN: a reference to a secret, not the secret
            if IDENTIFIER_LIKE.fullmatch(m.group(2)) or not re.search(r"[0-9+/=@:;]", m.group(2)):
                continue  # an env-var name (MY_APP_TOKEN_SECRET_ID) or a snake_case/kebab-case constant (password_protected_pdf) is a name, not a secret value
            self.add("GOV-01", "medium", f.rel, line_of(f.text, m.start()),
                     f"Literal assigned to a secret-like name '{m.group(1)}' (value not shown).",
                     "Confirm it is not a real credential; if it is, rotate and move to a secret store.")
        for m in KEY_LITERAL.finditer(f.text):
            v = m.group(2)
            if PLACEHOLDER.search(v) or IDENTIFIER_LIKE.fullmatch(v) or not (re.search(r"\d", v) and re.search(r"[A-Za-z]", v)) \
                    or re.match(r"(?:arn:|phc_|pk_(?:live|test)_|sb_publishable_)", v):
                continue
            if any(x.line == line_of(f.text, m.start()) and x.file == f.rel and x.rule == "GOV-01" for x in self.findings):
                continue  # already reported by a provider or generic pattern
            self.add("GOV-01", "medium", f.rel, line_of(f.text, m.start()),
                     f"Literal assigned to a key-like name '{m.group(1)}' (value not shown).",
                     "Confirm it is not a real credential; if it is, rotate and move to a secret store.")
        for m in DOTNET_KEY_LITERAL.finditer(f.text):
            self.add("GOV-01", "high", f.rel, line_of(f.text, m.start()),
                     "API key literal passed to a credential constructor (value not shown).",
                     "Use managed identity or load the key from a secret store; rotate this key.")

    def scan_model_literals(self, f: SrcFile) -> None:
        hits = list(MODEL_LITERAL.finditer(f.text))
        if not hits:
            return
        flagged = False
        # only a model id that is used (model=..., modelId: ..., "model": ...) counts; entries in a table, list or comment are not calls
        hits = [m for m in hits
                if re.search(r"(?:[=:(]|=>)\s*[\w.!(]*$", f.text[f.text.rfind("\n", 0, m.start()) + 1:m.start()])  # assigned, passed or a key's value ...
                and not re.match(r"[\"'`]?\s*:", f.text[m.end():m.end() + 4])]  # ... and not itself a dictionary key
        if not hits:
            return

        def _not_a_model_argument(m) -> bool:
            pre = f.text[f.text.rfind("\n", 0, m.start()) + 1:m.start()]
            other = "'" if f.text[m.start()] == '"' else '"'
            return pre.count(other) % 2 == 1 or bool(re.search(r"(?:startswith|endswith|==|!=|\bin|\.get|\bcase)\s*\(?\s*$", pre))  # inside a longer message, or compared rather than used
        hits = [m for m in hits if not _not_a_model_argument(m)]
        if not hits:
            return
        for m in hits:
            mid = m.group(1)
            if "latest" in mid:
                flagged = True
                self.add("PRM-07", "high", f.rel, line_of(f.text, m.start()),
                         f"Floating model alias '{mid}'.",
                         "Pin an explicit versioned model id from config so provider updates do not change behaviour silently.")
            elif not DATED.search(mid) and re.match(r"(claude-|gpt-|o[134])", mid):
                flagged = True
                self.add("PRM-07", "low", f.rel, line_of(f.text, m.start()),
                         f"Model id '{mid}' has no snapshot date - it may be an alias that moves.",
                         "Check the provider's model list; pin a dated snapshot in config for production.")
        if flagged:
            return
        first = hits[0]
        self.add("PRM-07", "low", f.rel, line_of(f.text, first.start()),
                 f"{len(hits)} hard-coded model id literal(s) (first: '{first.group(1)}').",
                 "Keep model ids in config/settings and track their deprecation dates. Region-prefixed Bedrock ids are inference profiles (IAM on profile + model ARNs).")

    # ------------------------------------------------------------ python
    @staticmethod
    def py_loop_has_exit(t: str, m) -> bool:
        """Indent-based: does the body of the `while ...:` at match m contain break, return or raise?"""
        lines = t[m.end():].split("\n")[1:90]
        ind = len(m.group(0)) - len(m.group(0).lstrip())
        body = []
        for ln in lines:
            if ln.strip() and len(ln) - len(ln.lstrip()) <= ind:
                break
            body.append(ln)
        return bool(re.search(r"\b(?:break|return|raise)\b", "\n".join(body)))

    def py_client_has_timeout(self, t: str, m: re.Match) -> bool:
        args = extract_balanced(t, t.find("(", m.start()), "py")
        return bool(TIMEOUT.search(args) or re.search(r"\b(config|http_client)\s*=", args) or re.search(r"\*\*\w+", args))

    def scan_python(self, f: SrcFile, is_llm: bool) -> None:
        t = f.code or f.text
        for m in re.finditer(r"\brequests\.(get|post|put|patch|delete|request)\s*\(", t):
            args = extract_balanced(t, m.end() - 1, "py")
            if not TIMEOUT.search(args) and not re.search(r"\*\*\w+", args):
                self.add("REL-01", "high", f.rel, line_of(t, m.start()),
                         f"requests.{m.group(1)}() without timeout (requests never times out by default).",
                         "Pass timeout=(connect, read), e.g. timeout=(5, 60).")
        for m in re.finditer(r"verify\s*=\s*False", t):
            self.add("GOV-10", "high", f.rel, line_of(t, m.start()),
                     "TLS verification disabled (verify=False).", "Remove; fix the CA bundle instead.")
        for m in re.finditer(r"allow_dangerous_deserialization\s*=\s*True|trust_remote_code\s*=\s*True", t):
            if in_comment_or_docstring(t, m.start()):
                continue  # mentioned in a comment or docstring, not set
            _pre = t[t.rfind("\n", 0, m.start()) + 1:m.start()]
            if _pre.count('"') % 2 == 1 or _pre.count("'") % 2 == 1 or _pre.count("`") % 2 == 1:
                continue  # quoted inside a message string ("pass trust_remote_code=True"), not set
            pinned = m.group(0).startswith("trust") and re.search(r"\brevision\s*=", t[max(0, m.start() - 250):m.end() + 150])
            self.add("RAG-11", "low" if pinned else "high", f.rel, line_of(t, m.start()),
                     f"Unsafe deserialization / remote-code flag: {m.group(0)}." + (" A revision is pinned in the same call, which is the recommended mitigation; confirm it is a full commit hash you reviewed." if pinned else ""),
                     "Only load indexes/models you produced yourself from storage you control; otherwise use a safe format.",
                     sev="P1" if pinned else None)
        if is_llm or re.search(r"(?i)faiss|vector|embedding|index", t):
            for m in re.finditer(r"\bpickle\.loads?\(", t):
                self.add("RAG-11", "low", f.rel, line_of(t, m.start()),
                         "pickle.load in AI/index code - arbitrary code execution if the file can come from anyone else.",
                         "Confirm the source is self-produced and access-controlled; prefer a safe format.")
        if re.search(r"@(?:app|router|api)\.(?:get|post|put|delete|route)\(|FastMCP|@mcp\.tool", t):
            if is_llm and re.search(r"FastMCP|@mcp\.tool|from\s+mcp", t):
                self.scan_mcp_py(f)
            if not is_llm:  # web handler running a variable as code: the AI library may simply not be one we recognise
                for m in re.finditer(r"(?<![\w.])(exec|eval)\s*\(\s*[A-Za-z_][\w\[\]\"'.]*\s*\)", t):
                    self.add("GOV-04", "low", f.rel, line_of(t, m.start()),
                             f"{m.group(1)}() on a variable in a web handler, no known AI SDK recognised in this file (unfamiliar framework?). A lead: if the value comes from a model or the request this is remote code execution.",
                             "Do not execute dynamic text; use an allow-list of actions or an isolated sandbox with approval (AGT-01/AGT-07).")
                    break
        if not is_llm:
            return

        # --- output execution and request-controlled filters
        for m in re.finditer(r"(?<![\w.])(?<!def )(eval|exec)\s*\(", t):
            self.add("GOV-04", "medium", f.rel, line_of(t, m.start()),
                     f"{m.group(1)}() in a file that calls an LLM - confirm no model or user text reaches it.",
                     "Never execute model output; use a parser, an allow-list, or a sandbox (AGT-07).")
        for m in re.finditer(r"os\.system\(|os\.popen\(", t):
            self.add("GOV-04", "medium", f.rel, line_of(t, m.start()),
                     "os.system/popen in an LLM-calling file - if model or user text reaches it, this is remote command execution.",
                     "Use argument lists without a shell, allow-list commands, validate arguments, human approval (AGT-01).")
        for m in re.finditer(r"shell\s*=\s*True", t):
            self.add("GOV-04", "low", f.rel, line_of(t, m.start()),
                     "subprocess with shell=True in an LLM-calling file - confirm model/user text cannot reach the command.",
                     "Use argument lists without a shell, allow-list commands, validate arguments.")
        for m in re.finditer(r"(?:^|[\s(])(?:cursor|cur|conn|connection|db|session|engine|database)\w*\.(?:execute|executescript|executemany|exec_driver_sql)\(\s*(?:sql|query|stmt|statement|generated\w*|\w*_sql|\w*_query)\s*[,)]", t, re.I | re.M):
            bound = m.group(0).rstrip().endswith(",")  # parameters are passed separately
            self.add("SQL-02", "medium", f.rel, line_of(t, m.start()),
                     "A SQL string held in a variable is executed in a file that uses an LLM. A lead: if the string is model-written, this is model-controlled SQL (injection, data exposure, destructive statements).",
                     "Run model SQL under a read-only role on approved views, parse and allow-list a single SELECT, add row/time limits (SQL-01/02).", sev="P1" if bound else None)
            break
        for m in re.finditer(r"\b(?:PythonREPLTool|PythonAstREPLTool|PythonREPL|ShellTool|BashProcess|TerminalTool|CodeInterpreter\w*|LocalCommandLineCodeExecutor)\b", t):
            if re.match(r"\s*(?:from|import)\b", t[t.rfind("\n", 0, m.start()) + 1:m.start() + 12]):
                continue  # the import line is not the use; report where the tool is actually wired in
            self.add("GOV-04", "medium", f.rel, line_of(t, m.start()),
                     f"{m.group(0)}: a tool that lets the model run code or shell commands. A lead: confirm it runs in an isolated sandbox with no credentials, limits and human approval; otherwise this is remote code execution by prompt injection.",
                     "Remove it, or run model-written code only in an isolated sandbox without secrets, network or host access, with approval for side effects (AGT-07, AGT-01).")
            break
        for m in re.finditer(r"\b(?:AgentExecutor|initialize_agent)\s*\(", t):
            args = extract_balanced(t, m.end() - 1, "py")
            if not re.search(r"max_iterations|max_execution_time|recursion_limit|\*\*\w+", args):
                self.add("REL-03", "medium", f.rel, line_of(t, m.start()),
                         "Agent executor with no max_iterations / max_execution_time (the framework default applies). A lead: confirm the loop is bounded by steps, time and cost.",
                         "Set max_iterations and max_execution_time explicitly and handle the limit being reached (AGT-11, REL-03).")
        for m in re.finditer(r"(?i)\b(filters?|where|namespace|tenant_?id|collection)\w*\s*=\s*(?:body|request|req|payload|params|data)\w*(?:\.\w+)*(?:\[|\.get\()", t):
            self.add("RAG-01", "medium", f.rel, line_of(t, m.start()),
                     "Retrieval filter/tenant taken from the request payload - users can widen it to read other users' data.",
                     "Build the ACL/tenant filter server-side from the authenticated principal; ignore client-supplied filters.")
        for m in re.finditer(r"\.(?:similarity_search|similarity_search_with_score|as_retriever)\s*\(", t):
            args = extract_balanced(t, m.end() - 1, "py")
            if not re.search(r"\b(k|top_k|search_kwargs)\b", args):
                self.add("RAG-08", "low", f.rel, line_of(t, m.start()),
                         "Vector retrieval with no explicit k / threshold (library default applies).",
                         "Choose k and a score threshold deliberately; define the no-result path.")

        # --- clients and timeouts (client may be built in another module and injected)
        ctors = [m for m in CLIENT_CTOR_PY.finditer(t)
                 if (t[t.rfind("\n", 0, m.start()) + 1:m.start()].count('"') % 2 == 0 and t[t.rfind("\n", 0, m.start()) + 1:m.start()].count("'") % 2 == 0)
                 and not in_comment_or_docstring(t, m.start())]  # not inside a string literal, comment or docstring
        for m in ctors:
            if not self.py_client_has_timeout(t, m):
                self.add("REL-01", "medium", f.rel, line_of(t, m.start()),
                         "LLM client constructed without an explicit timeout (Anthropic/OpenAI SDK default is minutes; boto3 read timeout 60 s).",
                         "Set timeout on the client (httpx.Timeout(60, connect=5) / botocore Config(read_timeout=..., connect_timeout=...)).")
            prefix = t[t.rfind("\n", 0, m.start()) + 1:m.start()]
            if re.match(r"[ \t]{4,}", prefix) and not re.match(r"[ \t]*return\b", prefix) and \
                    re.search(r"^\s*(async\s+)?def\s", t[:m.start()], re.M):  # 'return Client(...)' is a factory
                self.add("SDK-02", "low", f.rel, line_of(t, m.start()),
                         "SDK client constructed inside a function/method (per call?).",
                         "Create once at module/DI level and reuse (in Lambda: outside the handler).")

        calls = list(PY_CALL.finditer(t))
        no_timeout_calls, no_temp = [], 0
        for m in calls:
            name = m.group(1)
            args = extract_balanced(t, m.end() - 1, "py")
            ln = line_of(t, m.start())
            forwarded = bool(re.search(r"\*\*\w+", args))
            if not TIMEOUT.search(args) and not ctors and not self.repo_timeout_configured:
                no_timeout_calls.append(ln)
            is_embed = name == "embeddings.create" or bool(re.search(r"(?i)embed", args))
            if not forwarded and not is_embed:
                if name.startswith("invoke_model"):
                    image_gen = re.search(
                        r"taskType|imageGenerationConfig|TEXT_IMAGE|INPAINTING|OUTPAINTING|IMAGE_VARIATION|BACKGROUND_REMOVAL|"
                        r"[\"']output_format[\"']|[\"']mask[\"']|control_strength|cfg_scale|aspect_ratio|negative_prompt", t)  # Nova Canvas / Titan / Stability bodies
                    if not MAXTOK.search(t) and not re.search(r"(?i)embed", t) and not image_gen:
                        self.add("PRM-06", "low", f.rel, ln, "invoke_model body has no visible max-token field in this file.",
                                 "Set the model-specific max tokens field in the request body.")
                elif name.startswith("converse"):
                    if not MAXTOK.search(args) and not (re.search(r"inferenceConfig\s*=\s*\w", args) and MAXTOK.search(t)):
                        self.add("PRM-06", "medium", f.rel, ln, f".{name}() without inferenceConfig.maxTokens.",
                                 "Set inferenceConfig={'maxTokens': N} per task (cost and truncation control).")
                elif not name.startswith("messages."):  # Anthropic Messages API already requires max_tokens
                    if not MAXTOK.search(args):
                        self.add("PRM-06", "medium", f.rel, ln, f".{name}() without an output token cap (cost and truncation control).",
                                 "Set max_tokens / max_completion_tokens / max_output_tokens deliberately per task.")
                if TEMPERATURE.search(args) and TOP_P.search(args):
                    self.add("PRM-05", "medium", f.rel, ln, f".{name}() sets both temperature and top_p.",
                             "Set one of them. Several current model families reject requests that set both - verify for this model.")
                if not name.startswith("invoke_model") and not is_embed and not TEMPERATURE.search(args) \
                        and not (name.startswith("converse") and re.search(r"inferenceConfig\s*=\s*\w", args)):
                    no_temp += 1
        if no_timeout_calls:
            self.add("REL-01", "low", f.rel, no_timeout_calls[0],
                     f"{len(no_timeout_calls)} LLM call(s) and no timeout configured on any client in the repo.",
                     "Set timeouts where the client is constructed (or per call). P0 if on a user request path.")
        if no_temp:
            self.add("PRM-05", "low", f.rel, line_of(t, calls[0].start()),
                     f"{no_temp} LLM call(s) without explicit temperature (provider default applies).",
                     "Set per-task sampling params in config (low for extraction/classification/RAG); thinking models may reject them - verify.")

        # --- loops (agent/tool loops and while True)
        for m in re.finditer(r"^[ \t]*while\s+(.+?):[ \t]*(?:#.*)?$", t, re.M):
            cond = m.group(1)
            is_tool_loop = bool(STOP_LOOP_COND.search(cond))
            if not (is_tool_loop or cond.strip() in ("True", "1")):
                continue
            ctx = window(t, m.start(), 30, 60)
            if LOOP_BOUND.search(ctx):
                continue
            if not is_tool_loop and WORKER_LOOP.search(ctx):
                continue  # long-running worker/poll loop, not an LLM loop
            if not is_tool_loop and self.py_loop_has_exit(t, m):
                continue  # the loop body has a break / return / raise: the exit is visible
            what = "Tool/agent loop on the stop reason" if is_tool_loop else "'while True' loop"
            self.add("REL-03", "medium" if is_tool_loop else "low", f.rel, line_of(t, m.start()),
                     f"{what} with no visible step, time or token bound.",
                     "Bound by max steps, a wall-clock deadline and a token/cost budget; degrade when exhausted (see agents-and-tools.md).",
                     sev=None if is_tool_loop else "P1")  # a bare 'while True' is only a lead; the P0 default is for loops that call the model

        # --- error handling and output parsing
        for m in re.finditer(r"except(?:\s+(?:Exception|BaseException))?\s*(?:as\s+\w+)?\s*:\s*\n\s*(pass|\.\.\.)\s*(?:\n|$)", t):
            self.add("SDK-04", "high", f.rel, line_of(t, m.start()),
                     "Swallow-all except in an LLM-calling file hides provider failures.",
                     "Catch typed SDK errors; log with request id; define a fallback path.")
        if not re.search(r"model_validate|jsonschema|pydantic|TypeAdapter|BaseModel", t):
            for m in re.finditer(r"json\.loads\(", t):
                arg = extract_balanced(t, m.end() - 1, "py")
                if re.search(r"\.read\w*\(|\bopen\(|\[[\"']body[\"']\]", arg):
                    continue  # parsing the provider's HTTP envelope, not model-written text
                if not re.search(r"(?i)content|text|output|response|completion|result|answer|reply|choice|generated|llm|model|tool_call|argument|extract_json|delta|function", arg):
                    continue  # the value does not look like a model reply (stored data, websocket frame, config)
                self.add("PRM-04", "low", f.rel, line_of(t, m.start()),
                         "json.loads() on (likely) model output with no schema validation in this file.",
                         "Validate with pydantic/jsonschema; define invalid-output path; bounded repair attempt.")
                break

        # --- concurrency
        if re.search(r"\basync\s+def\b", t) and re.search(r"(?<!Async)(?:Anthropic|OpenAI|AzureOpenAI)\(", t) \
                and not re.search(r"Async(?:Anthropic|OpenAI|AzureOpenAI)\(|to_thread|run_in_executor", t):
            m = re.search(r"\basync\s+def\b", t)
            self.add("SDK-03", "low", f.rel, line_of(t, m.start()),
                     "Async code with a sync LLM client - calls may block the event loop.",
                     "Use the Async client or asyncio.to_thread()/run_in_executor.")

        # --- prompt construction, history, caching, logging
        interp, first_idx = 0, None
        for m in re.finditer(r'f(?:"""|\'\'\')(.*?)(?:"""|\'\'\')|f"([^"\n]*)"|f\'([^\'\n]*)\'', t, re.S):
            body = next(g for g in m.groups() if g is not None)
            before = t[:m.start()].rstrip()[-70:]  # the call this f-string is an argument of, even across lines
            if re.search(r"(?:\bprint|\blog\w*\.\w+|\blogging\.\w+|\braise\s+\w+|\bwarn\w*|\bsay|\becho|\w*(?:Error|Exception)|\.(?:warning|debug|info|error|critical|exception))\s*\(\s*$", before):
                continue  # printed or logged text is not a prompt
            if re.match(r"\s*(?:error|warning|failed|failure|invalid|unable|cannot|could not|not found|exception)\b", body, re.I) \
                    or re.search(r"(?i)\b(?:error|failed|failure|not (?:available|found|supported))\b", body.split("{")[0]):
                continue  # an error or status message, not a prompt
            if re.search(r"\{(user_\w*|query|question|user_input|message|input_text|document|doc|context|retrieved\w*|chunk\w*)\}", body):
                interp += 1
                first_idx = first_idx if first_idx is not None else m.start()
        if interp:
            self.add("PRM-02", "low", f.rel, line_of(t, first_idx),
                     f"{interp} f-string prompt(s) interpolate user/document-like variables directly.",
                     "Confirm untrusted text is delimited as data (tags) and separated from instructions; see prompts reference.")
        for m in HIST_APPEND.finditer(t):
            name, subscript = m.group(1), m.group(2)
            bare = name.split(".")[-1]
            module_level = re.search(rf"^{re.escape(bare)}\s*(?::[^=\n]*)?=\s*(?:\[\]|list\(\)|\{{\}}|dict\(\)|defaultdict\()", t, re.M)
            if (subscript or module_level or re.search(r"(?i)hist|conversation|memory|session|transcript", bare)) \
                    and not TRUNCATE_HISTORY.search(t):
                shared = " It is module-level, so in a web server it is shared between users." if module_level else ""
                self.add("PRM-12", "low" if not module_level else "medium", f.rel, line_of(t, m.start()),
                         f"Conversation history '{name}' grows with every turn and is resent in full (cost grows per turn).{shared}",
                         "Keep the last N turns or a token budget, or summarise older turns; cap per session; store per user/session.")
                break
        for m in CACHE_BUST.finditer(t):
            self.add("PRM-08", "low", f.rel, line_of(t, m.start()),
                     "System/instruction prompt starts with a per-request value (date/time/id) - prevents prompt caching of everything after it.",
                     "Put static instructions first and move the per-request value to the end or into the user turn.")
        m = re.search(r"(?:logger|logging|log)\.\w+\([^)\n]*\b(prompt|messages|completion|user_input)\b|print\([^)\n]*\b(prompt|messages|completion)\b", t)
        if m:
            self.add("GOV-05", "low", f.rel, line_of(t, m.start()),
                     "Prompt/response content may be logged.", "Log ids and counts by default; sample + redact content.")

        # --- media
        m = MEDIA_PY.search(t)
        if m and calls and not MEDIA_SIZE_CONTROL.search(t):
            self.add("MMD-01", "low", f.rel, line_of(t, m.start()),
                     "Image/document content sent to a model with no visible size, pixel or format check in this file (may be done elsewhere).",
                     "Validate format by magic bytes, cap bytes/pixels/pages, resize to the provider limit, apply EXIF orientation, strip metadata (MMD-03).")

    # ------------------------------------------------------------ .NET
    # request-like variable names (Flask/FastAPI/Lambda handlers)
    REQ_NAME = r"(?:request|req|body|payload|params|event)\w*"

    def scan_python_ml(self, f: SrcFile, is_llm: bool) -> None:
        """Model-loading, training, generation, voice and document-pipeline patterns. Runs on every Python file, because these
        projects often use no chat-model SDK at all. Every hit is a lead."""
        if f.is_test and not self.include_tests:
            return  # test code builds fake requests, buffers and loaders on purpose
        t = f.code or f.text
        req = self.REQ_NAME
        for m in re.finditer(r"\btorch\.load\s*\(", t):
            if not re.search(r"weights_only\s*=\s*True", extract_balanced(t, m.end() - 1, "py")):
                self.add("VML-01", "medium", f.rel, line_of(t, m.start()),
                         "torch.load() without weights_only=True runs pickle code from the file. A lead: confirm the file is one you produced and cannot be replaced by anyone else.",
                         "Use torch.load(path, weights_only=True) or safetensors, and only load checkpoints from storage you control.")
        for m in re.finditer(r"\b(?:joblib|dill|cloudpickle)\.loads?\s*\(|\b(?:pd|pandas)\.read_pickle\s*\(|\bnp\.load\([^)\n]*allow_pickle\s*=\s*True", t):
            self.add("VML-01", "low", f.rel, line_of(t, m.start()),
                     "Model/data loaded with a pickle-based loader. A lead: confirm the source is self-produced and access-controlled.",
                     "Prefer a safe format (safetensors, ONNX, JSON) for anything that can come from outside your control.")
        # names that mean SafeLoader in this file: `import CSafeLoader as Loader`, `Loader = yaml.SafeLoader`, `class X(yaml.SafeLoader)`
        safe_names = set()
        for rx in (r"import\s+C?SafeLoader\s+as\s+(\w+)", r"^\s*(\w+)\s*=\s*yaml\.C?SafeLoader", r"^\s*class\s+(\w+)\(\s*(?:yaml\.)?\w*SafeLoader\w*\s*\)"):
            safe_names.update(m.group(1) for m in re.finditer(rx, t, re.M))
        for m in re.finditer(r"\byaml\.load\s*\(", t):
            args = extract_balanced(t, m.end() - 1, "py")
            if re.search(r"SafeLoader|CSafeLoader|BaseLoader", args):
                continue
            loader = re.search(r"Loader\s*=\s*([\w.]+)", args) or re.match(r"\s*\(?[^,()]*,\s*([A-Za-z_][\w.]*)\b", args)  # keyword Loader=..., or a second positional argument (name or call)
            if loader and not re.fullmatch(r"(?:yaml\.)?(?:C?Loader|FullLoader|UnsafeLoader|CFullLoader|CUnsafeLoader)", loader.group(1)):
                continue  # a loader passed in (parameter, subclass of SafeLoader, include-loader): not evidence of an unsafe load
            if loader and loader.group(1) in safe_names:
                continue  # `Loader` is an alias of SafeLoader in this file
            self.add("RAG-11", "medium", f.rel, line_of(t, m.start()),
                     "yaml.load() without a safe loader can construct arbitrary Python objects. A lead: confirm the file is not user- or network-supplied.",
                     "Use yaml.safe_load().")
        # names assigned straight from a request value anywhere in the file (simple one-hop taint)
        tainted = {m.group(1) for m in re.finditer(r"^\s*(\w+)\s*=\s*(?:str\()?\s*" + req + r"(?:\.\w+)*\s*(?:\[|\.get\()", t, re.M)}
        taint_alt = (r"|\.from_pretrained\(\s*(?:" + "|".join(re.escape(n) for n in sorted(tainted)) + r")\b\s*[,)]") if tainted else ""
        for m in re.finditer(r"\.from_pretrained\(\s*" + req + r"(?:\[|\.get\()|\bpipeline\([^)]*\bmodel\s*=\s*" + req + r"(?:\[|\.get\()" + taint_alt, t):
            self.add("VML-01", "high", f.rel, line_of(t, m.start()),
                     "A model name or path taken from the request is loaded. A lead: users can make the service download and run arbitrary weights/code (or any private model it can reach).",
                     "Load only models from a fixed allow-list; never accept a model id or path from the caller.")
        res_names = r"\b(?:steps|num_inference_steps|max_length|max_new_tokens|num_images\w*|n_images|batch_size|width|height)\s*=\s*(?:int|float)?\(?\s*"
        for m in re.finditer(res_names + req + r"(?:\.(?:json|args|form))?\s*(?:\[|\.get\()|\b(?:steps|num_inference_steps|max_length|max_new_tokens|num_images\w*|n_images|batch_size)\s*=\s*(?:int|float)?\(?\s*(?:req|request|body|payload)\.[a-z_]\w*\s*[,)]", t):
            self.add("VML-03", "medium", f.rel, line_of(t, m.start()),
                     "A resource-heavy inference parameter comes straight from the request (steps, length, batch or image size). A lead: one caller can monopolise the GPU/CPU or run up cost.",
                     "Clamp to a server-side maximum (min(value, MAX)) and reject out-of-range values.")
        for m in re.finditer(r"os\.path\.join\([^)\n]*\.filename|[\"'][/\w.\\-]*/[\"']\s*\+\s*" + req + r"(?:\.(?:json|args|form))?\s*(?:\[|\.get\()|\bf[\"'][^\"'\n{]*/[^\"'\n{ ]*\{\s*" + req + r"(?:\.(?:json|args|form))?\s*(?:\[|\.get\()", t):
            self.add("GEN-03", "medium", f.rel, line_of(t, m.start()),
                     "A file path is built from a request value or the uploaded file's own name. A lead: path traversal or overwriting other users' files if it is not sanitised.",
                     "Generate the stored name yourself (uuid + checked extension); never use the client's file name or a client-supplied path part.")
        for m in re.finditer(r"(?<![\w.])(?:eval|exec)\s*\(\s*(?:open\(|[\w.]*\.read\(\)|input\(|requests\.)", t):
            self.add("GOV-04", "medium", f.rel, line_of(t, m.start()),
                     "eval()/exec() runs the content of a file, input or network response as code. A lead: anyone who can edit that file or response gets code execution.",
                     "Parse the data instead (json.loads, ast.literal_eval, yaml.safe_load) and validate the values.")
        for m in re.finditer(r"\.score\(\s*(X_?(?:tr|train)\w*)\s*,|\b(?:accuracy|f1|precision|recall|roc_auc)_score\(\s*y_(?:tr|train)\w*\s*,", t):
            self.add("VML-05", "medium", f.rel, line_of(t, m.start()),
                     "A quality score is computed on the training data. A lead: if this number is reported as the model's accuracy it is inflated; real quality needs held-out data.",
                     "Report metrics on a held-out test split (and a validation split for tuning); never on the data the model trained on.")
        for m in re.finditer(r"\.execute(?:many|script)?\(\s*(?:f\"\s*(?:SELECT|INSERT|UPDATE|DELETE|WITH)\b[^\"\n]*\{|f'\s*(?:SELECT|INSERT|UPDATE|DELETE|WITH)\b[^'\n]*\{)", t, re.I):
            lit = re.match(r"[^\"']*f([\"'])(.*?)\1", t[m.start():m.start() + 600].replace("\n", " "))
            body = lit.group(2) if lit else ""
            parts = re.findall(r"\{([^}]*)\}", body)
            parameterised = bool(re.search(r"\?|%s|:\w+|\$\d", re.sub(r"\{[^}]*\}", "", body)))
            if parameterised and parts and all(re.search(r"(?i)clause|column|\bcols?\b|field|table|tbl|order|limit|offset|placeholder|where|sort|direction|\bset\b|assign|join\(", p) for p in parts):
                continue  # values are bound with placeholders; only structure (columns, clause, placeholders) is interpolated
            if parameterised:
                self.add("SQL-02", "low", f.rel, line_of(t, m.start()),
                         "A SQL statement mixes bound parameters with an f-string interpolation. A lead: confirm the interpolated part is a fixed allow-listed name, never a model or request value.",
                         "Interpolate only names from a fixed allow-list; bind every value as a parameter.", sev="P1")
                continue
            self.add("SQL-02", "medium", f.rel, line_of(t, m.start()),
                     "A SQL statement is built with an f-string and values are inserted into the text. A lead: if a value comes from the model (a tool argument) or the request, this is SQL injection.",
                     "Use parameterised queries (placeholders) and run model-driven queries under a read-only role.")
        for m in re.finditer(r"safety_checker\s*=\s*None|requires_safety_checker\s*=\s*False", t):
            self.add("MMD-06", "medium", f.rel, line_of(t, m.start()),
                     "The image-generation safety checker is switched off. A lead: confirm another content filter exists, especially for a public or customer-facing service.",
                     "Keep the safety checker or add an equivalent input/output moderation step; log what was blocked.")
        for m in re.finditer(r"\b\w*Trainer\s*\(", t):
            args = extract_balanced(t, m.end() - 1, "py")
            tr = re.search(r"train_dataset\s*=\s*([\w.]+(?:\(\))?)", args)
            ev = re.search(r"eval_dataset\s*=\s*([\w.]+(?:\(\))?)", args)
            if tr and ev and tr.group(1) == ev.group(1) and tr.group(1) != "None":
                self.add("VML-05", "medium", f.rel, line_of(t, m.start() + args.find("eval_dataset")),
                         "eval_dataset is the same object/call as train_dataset. A lead: the model is evaluated on data it trains on, so the quality numbers are meaningless.",
                         "Hold out a separate validation/test split (split before any augmentation) and report scores on it.")
        # --- LangGraph / LangChain agent graphs
        if re.search(r"\blanggraph\b|\bStateGraph\b|create_react_agent|create_agent\(", t):
            for m in re.finditer(r"[\"']?recursion_limit[\"']?\s*[:=]\s*(\d[\d_]*)", t):
                if int(m.group(1).replace("_", "")) >= 100:
                    self.add("AGT-11", "medium", f.rel, line_of(t, m.start()),
                             f"recursion_limit set to {m.group(1)} (the framework default is 25). A lead: a very high limit hides a loop that never ends and lets one request run up cost; raising it to silence GraphRecursionError is a smell.",
                             "Find why the graph loops; keep the limit near the intended number of steps and handle GraphRecursionError by degrading, with a time and token budget as well.")
            client_params = {m.group(1) for m in re.finditer(r"\b(\w+)\s*:\s*[\w\[\], .|]+?\s*=\s*(?:Header|Query|Cookie|Body|Form)\(", t)}  # FastAPI parameters read from the request
            cp_alt = (r"|[\"']thread_id[\"']\s*:\s*(?:str\()?\s*(?:" + "|".join(re.escape(n) for n in sorted(client_params)) + r")\b|\bthread_id\s*=\s*(?:str\()?\s*(?:" + "|".join(re.escape(n) for n in sorted(client_params)) + r")\b") if client_params else ""
            for m in re.finditer(r"[\"']thread_id[\"']\s*:\s*(?:str\()?\s*" + req + r"(?:\.(?:json|args|form))?\s*(?:\[|\.get\()|\bthread_id\s*=\s*(?:str\()?\s*" + req + r"(?:\.(?:json|args|form))?\s*(?:\[|\.get\()" + cp_alt, t):
                self.add("AGT-13", "medium", f.rel, line_of(t, m.start()),
                         "The graph's thread_id (conversation/state key) is taken straight from the request. A lead: anyone who knows or guesses another thread's id can read or continue that conversation and its saved state.",
                         "Derive the thread id on the server from the authenticated user (for example f\"{user_id}:{conversation_id}\") and check the conversation belongs to that user.")
            if re.search(r"@(?:app|router|api)\.(?:get|post|put|route)\(", t):
                for m in re.finditer(r"\b(?:InMemorySaver|MemorySaver)\s*\(", t):
                    self.add("AGT-13", "low", f.rel, line_of(t, m.start()),
                             "An in-memory checkpointer is used in a web service. A lead: state is lost on restart and is not shared between workers, so approvals and long conversations silently break in production.",
                             "Use a durable checkpointer (Postgres/Redis) and per-user thread ids.", sev="P1")
            side = r"(?i)(?:refund|delete|remove|drop|send|transfer|pay|charge|cancel|update|create|issue|execute|run|write|post)"
            if not re.search(r"\binterrupt\s*\(|interrupt_before|interrupt_after|HumanInTheLoop|human_in_the_loop|approval|\bapprove|confirm", t):
                for m in re.finditer(r"@tool\b[^\n]*\n\s*(?:async\s+)?def\s+(\w+)\s*\(", t):
                    if not re.fullmatch(side + r"\w*", m.group(1)) and not re.match(side, m.group(1)):
                        continue
                    body = t[m.end():m.end() + 900]
                    nxt = re.search(r"\n(?:@|def |class )", body)
                    body = body[:nxt.start()] if nxt else body
                    call = re.search(r"\.(?:post|put|delete|patch|send|execute|remove|write)\w*\(|\brequests\.\w+\(|\bsubprocess\.", body)
                    if call:
                        self.add("AGT-01", "medium", f.rel, line_of(t, m.end() + call.start()),
                                 f"Tool '{m.group(1)}' performs a side effect and no approval step (interrupt / human-in-the-loop) is visible in this file. A lead: the model, or an injected instruction, can trigger it without a person confirming.",
                                 "Require approval in code before side effects (LangGraph interrupt() with a durable checkpointer, or humanInTheLoop middleware); validate the arguments and the user's authority.",
                                 sev="P1")  # a name-based heuristic: P1 lead; it becomes P0 only once the reviewer confirms an unapproved irreversible action
            for m in re.finditer(r"add_conditional_edges\(\s*[\"'][\w ]+[\"']\s*,\s*(\w+)", t):
                fn = re.search(r"def\s+" + re.escape(m.group(1)) + r"\s*\([^)]*\)[^:\n]*:\s*\n\s+return\s+[\"'][\w ]+[\"']\s*(?:\n|$)", t)
                if fn:
                    self.add("AGT-11", "high", f.rel, line_of(t, fn.start()),
                             f"The router '{m.group(1)}' always returns the same node, so the loop never ends except at the recursion limit. A lead: confirm there is a path to END.",
                             "Return END when the model made no tool call (check the last message's tool_calls) and add a step budget.")
            if re.search(r"\bStateGraph\b|\bMessagesState\b", t):
                for m in re.finditer(r"\.compile\(\s*\)", t):
                    if re.search(r"@tool\b", t):
                        self.add("AGT-13", "low", f.rel, line_of(t, m.start()),
                                 "The graph is compiled with no checkpointer and it has tools. A lead: without a checkpointer there is no saved state, so human approval (interrupt) and resume cannot work.",
                                 "Compile with a durable checkpointer and put an interrupt before side-effect tools.", sev="P1")
                    break
        ws_accept = r"\.accept\(\)|\.prepare\(\s*request\s*\)"
        if re.search(r"@\w+\.websocket\(|websockets\.serve\(|WebSocketServer|WebSocketResponse\(|\.on_event\(\"websocket\"", t) and re.search(ws_accept, t) \
                and not re.search(r"(?i)token|authori[sz]|\bjwt\b|Depends\(|verify_|current_user|\b\w*(?:ws|websocket)\.(?:headers|cookies|query_params)|request\.(?:headers|cookies|query)", t):
            m = re.search(ws_accept, t)
            self.add("GEN-04", "low", f.rel, line_of(t, m.start()),
                     "A WebSocket is accepted and no authentication or origin check is visible in this file. A lead: if it reaches a paid model or user data, anyone can use it.",
                     "Authenticate before accept() (token in the handshake, verified server-side) and limit connections per user.", sev="P1")
        for m in re.finditer(r"while\s+(?:True|1)\s*:|async\s+for\s+\w+\s+in\s+\w*(?:ws|socket|stream|conn|channel)\w*\s*:", t):
            body = t[m.end():m.end() + 700]
            inc = re.search(r"^\s*(\w+)\s*\+=\s*(?!\d)[\w.]+", body, re.M)  # `buf += chunk`, not a counter (`n += 1`)
            reads = m.group(0).startswith("async") or re.search(r"\b(?:receive\w*|recv\w*|read)\(", body)
            if inc and reads and re.search(r"(?i)audio|chunk|frame|pcm|buf|byte|packet|sample|data", inc.group(1)) and not re.search(r"\blen\(\s*" + inc.group(1) + r"\s*\)|\bMAX_\w+|max_\w+", body):
                self.add("VOI-03", "medium", f.rel, line_of(t, m.end() + body.find(inc.group(0))),
                         "Incoming audio/stream data is appended to a buffer in an endless loop with no size or duration limit. A lead: one client can exhaust memory or run up transcription cost.",
                         "Cap bytes and seconds per session, close idle connections, and bound the number of sessions per user.")
        if re.search(r"image_to_string|pytesseract|textract|pdfplumber|\bfitz\b|PyMuPDF|audio\.transcriptions|DocumentIntelligence|partition_pdf|easyocr|\.transcribe\(", t):
            for m in re.finditer(r"(?i)(?:\b(?:prompt|content|message|instruction)\w*\s*=|[\"'](?:text|content)[\"']\s*:)\s*(?:f?[\"'][^\"'\n]*[\"']\s*\+\s*\w*(?:text|ocr|doc|transcript|content|page)\w*|f[\"'][^\"'\n]*\{\s*\w*(?:text|ocr|doc|transcript|page)\w*\s*\}[^\"'\n]*[\"'])", t):
                self.add("MMD-04", "medium", f.rel, line_of(t, m.start()),
                         "Text read from a document, image or audio is joined straight into the prompt. A lead: instructions hidden in the file become instructions to the model.",
                         "Wrap extracted text in delimiters, tell the model it is data not instructions, and give the model no side-effect tools on this path (MMD-04, PRM-02).")
                break
        if re.search(r"(?i)embed|vector|chroma|faiss|upsert|\.encode\(", t):
            for m in re.finditer(r"(?i)\brequests\.get\(\s*(u|l|site|page|target|\w*(?:url|link|uri|href|src)\w*)\s*[,)]", t):  # a URL-looking name; fixed service endpoints (post to *_endpoint) are not ingestion
                self.add("GEN-03", "low", f.rel, line_of(t, m.start()),
                         "Ingestion code fetches a URL held in a variable. A lead: if URLs come from users or untrusted lists this allows server-side request forgery and poisoned content in the index.",
                         "Allow-list hosts/schemes, block private IP ranges, set size and time limits, and record the source of every ingested document.")
                break

    def scan_mcp_py(self, f: SrcFile) -> None:
        t = f.code or f.text
        for fm in re.finditer(r"@(?:\w+\.)?tool\(\s*[^)]*\)\s*\n(?:async\s+)?def\s+(\w+)\(([^)]*)\)", t):
            params = [p.split(":")[0].split("=")[0].strip() for p in fm.group(2).split(",") if p.strip()]
            body = t[fm.end(): fm.end() + 1500]
            nxt = re.search(r"\n@(?:\w+\.)?tool\(|\nif __name__", body)
            body = body[: nxt.start()] if nxt else body
            ln = line_of(t, fm.start())
            for p in params:
                if re.search(r"(?i)token|bearer|password|secret|api_?key", p):
                    self.add("MCP-01", "medium", f.rel, ln,
                             f"MCP tool '{fm.group(1)}' takes a credential-like argument '{p}': the caller (a model) supplies it and the server may forward it upstream (token passthrough).",
                             "Obtain upstream credentials server-side with proper scoping; never accept tokens as tool arguments.")
                    break
            for p in params:
                m = re.search(rf"(?:/\s*{re.escape(p)}\b|Path\(\s*{re.escape(p)}\b|open\(\s*{re.escape(p)}\b|os\.path\.join\([^)]*\b{re.escape(p)}\b)", body)
                if m:
                    self.add("MCP-04", "medium", f.rel, line_of(t, fm.end() + m.start()),
                             f"MCP tool '{fm.group(1)}' builds a file path from the model-controlled argument '{p}'. A lead: confirm the path is resolved and confined to an allowed directory (no '..' or absolute paths).",
                             "Resolve and confine the path under a base directory; allow-list extensions; reject traversal.")
                    break
        m = re.search(r"\.run\([^)]*host\s*=\s*[\"']0\.0\.0\.0[\"']", t)
        if m:
            self.add("MCP-03", "medium", f.rel, line_of(t, m.start()),
                     "MCP server bound to 0.0.0.0. A lead: confirm every connection is authenticated and Origin is validated, or bind to localhost behind an authenticating proxy.",
                     "Authenticate each connection, validate Origin, prefer localhost binding behind an authenticating proxy.")

    def scan_dotnet(self, f: SrcFile, is_llm: bool) -> None:
        t = f.code or f.text
        m = re.search(r"DangerousAcceptAnyServerCertificateValidator|ServerCertificateCustomValidationCallback\s*=[^;]*true", t)
        if m:
            self.add("GOV-10", "high", f.rel, line_of(t, m.start()),
                     "TLS certificate validation bypassed.", "Remove; trust the proper CA instead.")
        if not is_llm:
            return
        for m in re.finditer(r"new\s+HttpClient\s*\(", t):
            self.add("SDK-02", "medium", f.rel, line_of(t, m.start()),
                     "'new HttpClient()' in an LLM-calling file (socket exhaustion, no shared resilience/timeouts).",
                     "Use IHttpClientFactory / typed client with a resilience handler, or the SDK's own client as a singleton.")
        for m in re.finditer(r"new\s+(AzureOpenAIClient|OpenAIClient|ChatClient|AnthropicClient|AmazonBedrockRuntimeClient)\s*\(", t):
            prefix = t[t.rfind("\n", 0, m.start()) + 1:m.start()]
            if re.match(r"[ \t]{8,}", prefix) and not re.search(r"\bstatic\b|\bAdd(Singleton|Scoped)\b", prefix) \
                    and not re.match(r"\s*(?:this\.)?\w+\s*(?:\?\?)?=\s*$", prefix):  # `field = new Client()` / `field ??= new Client()` fills a cached field
                self.add("SDK-02", "low", f.rel, line_of(t, m.start()),
                         f"new {m.group(1)}(...) inside a method - a new client (and connection pool) per call?",
                         "Register the client once (singleton / DI) and inject it.")
        for m in re.finditer(r"\.Result\b(?!\w)|\.Wait\(\s*\)|GetAwaiter\(\)\.GetResult\(\)", t):
            self.add("SDK-03", "medium", f.rel, line_of(t, m.start()),
                     "Blocking on async code (.Result / .Wait / GetResult) - thread-pool starvation risk with slow LLM calls.",
                     "Use async/await end to end.")
        for m in re.finditer(r"\basync\s+void\b", t):
            self.add("SDK-03", "medium", f.rel, line_of(t, m.start()),
                     "'async void' - exceptions are unobservable.", "Return Task.")
        for m in re.finditer(r"catch\s*(?:\([^)]*\))?\s*\{\s*(?://[^\n]*\n\s*)?\}", t):
            self.add("SDK-04", "high", f.rel, line_of(t, m.start()),
                     "Empty catch block in an LLM-calling file hides provider failures.",
                     "Catch typed exceptions; log with request id; define fallback.")
        calls = list(CS_CALL.finditer(t))
        no_ct, first_ct = 0, None
        for m in calls:
            args = extract_balanced(t, m.end() - 1, "cs")
            if not re.search(r"(?i)cancellationtoken|\bct\b|\btoken\b", args):
                no_ct += 1
                first_ct = first_ct if first_ct is not None else m.start()
        if no_ct:
            self.add("SDK-03", "medium", f.rel, line_of(t, first_ct),
                     f"{no_ct} LLM call(s) without a CancellationToken (abandoned requests keep spending tokens).",
                     "Plumb the request's CancellationToken through every SDK call.", sev="P2")
        if calls and not MAXTOK.search(t):
            self.add("PRM-06", "low", f.rel, line_of(t, calls[0].start()),
                     "LLM calls in this file but no max-output-token setting visible.",
                     "Set MaxOutputTokenCount / MaxTokens (ChatOptions/ChatCompletionOptions) per task.")
        if calls and not TEMPERATURE.search(t):
            self.add("PRM-05", "low", f.rel, line_of(t, calls[0].start()),
                     "LLM calls with no explicit Temperature in this file.", "Set per-task sampling options from config.")
        if re.search(r"\bTemperature\s*=", t) and re.search(r"\bTopP\s*=", t):
            m = re.search(r"\bTopP\s*=", t)
            self.add("PRM-05", "low", f.rel, line_of(t, m.start()),
                     "Both Temperature and TopP set in this file.", "Set one of them; some model families reject both.")
        if re.search(r"JsonSerializer\.Deserialize", t) and not re.search(r"JsonException|TryParse|Validate", t):
            m = re.search(r"JsonSerializer\.Deserialize", t)
            self.add("PRM-04", "low", f.rel, line_of(t, m.start()),
                     "JsonSerializer.Deserialize without visible JsonException handling/validation (model output?).",
                     "try/catch JsonException, validate shape and ranges, bounded repair, degrade.")
        for m in re.finditer(r"\b(?:while|do)\s*\(([^)]*)\)", t):
            cond = m.group(1)
            tool_loop = bool(STOP_LOOP_COND.search(cond))
            if not (tool_loop or cond.strip() == "true"):
                continue
            ctx = window(t, m.start(), 30, 60)
            if LOOP_BOUND.search(ctx) or (not tool_loop and WORKER_LOOP.search(ctx)):
                continue
            self.add("REL-03", "medium" if tool_loop else "low", f.rel, line_of(t, m.start()),
                     "Loop in an LLM-calling file with no visible step, time or token bound.",
                     "Bound by steps, wall-clock, tokens/cost; or set the framework's auto-invoke limit explicitly.")

    def scan_csproj(self, f: SrcFile) -> None:
        for m in re.finditer(r'<PackageReference\s+Include="([^"]+)"\s+Version="([^"]+)"', f.text):
            name, ver = m.group(1), m.group(2)
            if "*" in ver:
                self.add("SDK-01", "high", f.rel, line_of(f.text, m.start()),
                         f"Floating package version {name} {ver}.", "Pin exact versions (or central package management + lock file).")
            elif AI_NUGET.match(name) and re.search(r"-(preview|beta|alpha|rc)", ver, re.I):
                self.add("SDK-01", "high", f.rel, line_of(f.text, m.start()),
                         f"Prerelease AI/CDK package {name} {ver}.",
                         "Acceptable for MVP - record in the debt register with an upgrade trigger.", sev="P2")

    # ------------------------------------------------------------ dependency manifests
    def flag_py_dep(self, f: SrcFile, line: int, name: str, spec: str) -> None:
        if AI_PKG.match(name) and "==" not in spec and "@" not in spec:
            self.add("SDK-01", "medium", f.rel, line,
                     f"AI/cloud dependency '{name}' not pinned and no lock file found.",
                     "Use a lock file (uv.lock / poetry.lock / pip-compile --generate-hashes) or pin with ==. CDK lib must match the CLI.")

    def scan_requirements(self, f: SrcFile) -> None:
        if f.name.endswith(".in") or self.has_lock(LOCK_FILES):
            return  # .in files are meant to be loose; a lock file pins the real versions
        for i, raw in enumerate(f.text.splitlines(), 1):
            line = raw.split("#")[0].strip()
            if not line or line.startswith(("-", "git+")):
                continue
            m = re.match(r"^([A-Za-z0-9_.\-]+)(\[[^\]]*\])?\s*(.*)$", line)
            if m:
                self.flag_py_dep(f, i, m.group(1), m.group(3))

    def scan_pyproject(self, f: SrcFile) -> None:
        if self.has_lock(LOCK_FILES):
            return
        t = f.text
        blocks = []
        for m in re.finditer(r"^[ \t]*([\w-]+)[ \t]*=[ \t]*\[", t, re.M):
            sections = re.findall(r"^\[([^\]\n]+)\][ \t]*$", t[:m.start()], re.M)
            section = sections[-1].strip() if sections else ""
            if (section == "project" and m.group(1) == "dependencies") \
                    or section in ("project.optional-dependencies", "dependency-groups"):
                blocks.append((m.end() - 1, extract_balanced(t, m.end() - 1, "py", pair="[]")))
        for start, block in blocks:
            for d in re.finditer(r"[\"']([A-Za-z0-9_.\-]+)(\[[^\]]*\])?\s*([^\"']*)[\"']", block):
                self.flag_py_dep(f, line_of(t, start + d.start()), d.group(1), d.group(3))
        sec = re.search(r"^\[tool\.poetry\.(?:group\.\w+\.)?dependencies\]\s*$(.*?)(?=^\[|\Z)", t, re.M | re.S)
        if sec:
            for d in re.finditer(r"^([A-Za-z0-9_.\-]+)\s*=\s*[\"']([^\"']*)[\"']", sec.group(1), re.M):
                spec = d.group(2)
                if re.fullmatch(r"\d+(\.\d+)*", spec):
                    spec = "==" + spec  # poetry: a bare version is an exact pin
                self.flag_py_dep(f, line_of(t, sec.start(1) + d.start()), d.group(1), spec)

    def scan_package_json(self, f: SrcFile) -> None:
        if self.has_lock(NPM_LOCK_FILES):
            return
        try:
            data = json.loads(f.text)
        except ValueError:
            return
        for section in ("dependencies", "devDependencies"):
            for name, ver in (data.get(section) or {}).items():
                if AI_NPM.match(name) and re.match(r"[\^~*]|latest|>", str(ver)):
                    idx = f.text.find(f'"{name}"')
                    self.add("SDK-01", "medium", f.rel, line_of(f.text, max(idx, 0)),
                             f"AI/CDK npm package '{name}' uses a range ({ver}) and no lock file was found.",
                             "Commit package-lock.json (or yarn/pnpm lock) or pin exact versions; aws-cdk-lib must match the CLI.")

    # ------------------------------------------------------------ CDK
    def scan_cdk(self, f: SrcFile) -> None:
        t = f.text
        ai_related = bool(re.search(r"(?i)bedrock|openai|anthropic|llm|embedding|rag|knowledge", t))
        lang = "py" if f.ext == ".py" else "cs" if f.ext == ".cs" else "ts"
        if ai_related and re.search(r"(?i)lambda", t):
            for m in re.finditer(r"\b(?:new\s+)?(?:[\w]+\.)?(Function|PythonFunction|NodejsFunction|DockerImageFunction)\s*\(", t):
                args = extract_balanced(t, m.end() - 1, lang)
                if not re.search(r"(?i)timeout", args):
                    self.add("IAC-01", "medium", f.rel, line_of(t, m.start()),
                             "Lambda in an AI-related stack with no timeout set (default 3 s - LLM calls will fail).",
                             "Set timeout to cover p99 LLM latency; use async invocation if > gateway limit.")
        for m in re.finditer(r"""(?i)\b(actions|resources)\s*[:=]\s*(?:\[|new\s*(?:string)?\[\]\s*\{)\s*["']\*["']""", t):
            self.add("IAC-03", "high" if "bedrock" in t.lower() else "medium", f.rel, line_of(t, m.start()),
                     f"Wildcard IAM {m.group(1)}: '*'.",
                     "Scope to specific actions and ARNs (model/inference-profile ARNs for Bedrock). A few AWS actions genuinely need '*' - justify those inline.")
        for m in re.finditer(r"""["']bedrock:\*["']|AdministratorAccess""", t):
            self.add("IAC-03", "high", f.rel, line_of(t, m.start()),
                     f"Over-broad permission: {m.group(0)}.", "Grant only InvokeModel[WithResponseStream] on specific model ARNs.")
        for m in re.finditer(r"""(?i)(?:API_?KEY|SECRET|TOKEN|PASSWORD)\w*["']\s*[:=,]\s*["'][^"'$\{]{8,}["']|unsafe_plain_text|UnsafePlainText""", t):
            self.add("IAC-04", "medium", f.rel, line_of(t, m.start()),
                     "Plaintext secret-like value or unsafe plain-text secret API in IaC (value not shown).",
                     "Use Secrets Manager/SSM references; pass ARNs, not values.")
        for m in re.finditer(r"RemovalPolicy\.(?:DESTROY|Destroy)|auto_delete_objects\s*=\s*True|autoDeleteObjects\s*[:=]\s*true|AutoDeleteObjects\s*=\s*true", t):
            self.add("IAC-05", "medium", f.rel, line_of(t, m.start()),
                     "Destroy-style removal policy - fine for dev; dangerous for vector stores, KB sources, document buckets in prod.",
                     "Gate by stage: RETAIN/snapshot in prod.")
        for m in re.finditer(r"public_read_access\s*=\s*True|publicReadAccess\s*[:=]\s*true|PublicReadAccess\s*=\s*true", t):
            self.add("IAC-06", "high", f.rel, line_of(t, m.start()),
                     "Public-read bucket.", "Use block_public_access; serve via signed access/CloudFront OAC.", sev="P0")
        for m in re.finditer(r"\b(?:new\s+)?(?:sqs\.)?Queue\s*\(", t):
            args = extract_balanced(t, m.end() - 1, lang)
            if not re.search(r"(?i)dead_?letter", args):
                self.add("IAC-09", "low", f.rel, line_of(t, m.start()),
                         "SQS queue without a dead-letter queue.", "Add a DLQ + alarm on depth for async LLM pipelines.")
        m = re.search(r"aws_bedrock_alpha|aws-bedrock-alpha|generative-ai-cdk-constructs|cdklabs", t)
        if m:
            self.add("IAC-11", "high", f.rel, line_of(t, m.start()),
                     "Alpha/experimental construct library in use.",
                     "Pin the exact version and record API-instability debt.")

    # ------------------------------------------------------------ Terraform / Bicep (basic)
    def scan_terraform(self, f: SrcFile) -> None:
        t = f.text
        for m in re.finditer(r"""["']Action["']\s*:\s*(?:\[\s*)?["']\*["']|\bactions\s*=\s*\[\s*["']\*["']\s*\]|["']bedrock:\*["']""", t):
            self.add("IAC-03", "high", f.rel, line_of(t, m.start()),
                     "Wildcard IAM action in Terraform.", "Grant specific actions on specific ARNs.")
        for m in re.finditer(r"""\bacl\s*=\s*["']public-read(?:-write)?["']""", t):
            self.add("IAC-06", "high", f.rel, line_of(t, m.start()),
                     "Public S3 ACL.", "Remove the public ACL; use bucket public access block.", sev="P0")
        for m in re.finditer(r"""\blocal_auth_enabled\s*=\s*true""", t):
            self.add("SDK-06", "medium", f.rel, line_of(t, m.start()),
                     "Key-based (local) auth enabled on an Azure AI resource.", "Prefer managed identity and disable local auth where feasible.")
        for m in re.finditer(r"""\bpublic_network_access_enabled\s*=\s*true""", t):
            self.add("IAC-06", "low", f.rel, line_of(t, m.start()),
                     "Public network access enabled.", "Confirm intent; use private endpoints when the data class requires it.")
        for m in re.finditer(r"""resource\s+["']aws_cloudwatch_log_group["']\s+["'][\w-]+["']\s*\{""", t):
            block = extract_balanced(t, m.end() - 1, "tf", pair="{}")
            if "retention_in_days" not in block:
                self.add("IAC-13", "medium", f.rel, line_of(t, m.start()),
                         "Log group without retention_in_days (never expires; may hold prompts).", "Set explicit retention.")

    def scan_bicep(self, f: SrcFile) -> None:
        t = f.text
        for m in re.finditer(r"disableLocalAuth\s*:\s*false", t):
            self.add("SDK-06", "medium", f.rel, line_of(t, m.start()),
                     "Key-based (local) auth enabled on an Azure AI resource.", "Prefer managed identity; set disableLocalAuth: true where feasible.")
        for m in re.finditer(r"publicNetworkAccess\s*:\s*'Enabled'", t):
            self.add("IAC-06", "low", f.rel, line_of(t, m.start()),
                     "Public network access enabled.", "Confirm intent; use private endpoints when the data class requires it.")
        for m in re.finditer(r"allowBlobPublicAccess\s*:\s*true", t):
            self.add("IAC-06", "high", f.rel, line_of(t, m.start()),
                     "Storage account allows public blob access.", "Set allowBlobPublicAccess: false.", sev="P0")
        for m in re.finditer(r"^\s*param\s+(\w*(?:key|secret|password|token|connectionstring)\w*)\s+string", t, re.M | re.I):
            prev = t[:m.start()].rstrip().rsplit("\n", 1)[-1]
            if re.search(r"(?i)(?:name|id|uri|url|endpoint|ref|arn|prefix|suffix|version|location)$|^(?:resource|unique|deployment|random)token$", m.group(1)):
                continue  # keyVaultName, secretUri: names and references, not secret values
            if "@secure()" not in prev:
                self.add("IAC-04", "medium", f.rel, line_of(t, m.start()),
                         f"Secret-like parameter '{m.group(1)}' without @secure().", "Add @secure() or use a Key Vault reference.")

    # ------------------------------------------------------------ AI-generated-code leads (tier 1: every hit is a lead)
    def scan_ai_generated(self, f: SrcFile) -> None:
        t = f.text
        if f.is_test:
            if f.ext == ".py":
                self.scan_py_tests(f)
            elif f.ext in TS_EXTS:
                self.scan_js_tests(f)
            return
        if f.ext not in {".py", ".cs", ".java"} | TS_EXTS:
            return
        stubs = list(re.finditer(r"raise\s+NotImplementedError|throw\s+new\s+(?:NotImplementedException|UnsupportedOperationException)\(|"
                                 r"throw\s+new\s+Error\(\s*[\"'`](?:not implemented|todo)", t, re.I))
        if stubs:
            self.add("AIG-03", "low", f.rel, line_of(t, stubs[0].start()),
                     f"{len(stubs)} 'not implemented' stub(s). A lead: read whether they sit on a release path (abstract hooks and interfaces are normal).",
                     "Implement or remove stubs that are reachable; leave deliberate abstract methods alone.")
        ph = next((x for x in re.finditer(r"(?i)your[-_ ]?(?:api[-_ ]?)?key[-_ ]?here|<your[-_ ][\w-]+>|\bREPLACE[_-]ME\b|\bchangeme\b", t)
                   if not in_comment_or_docstring(t, x.start())), None)
        if ph:
            self.add("AIG-03", "low", f.rel, line_of(t, ph.start()),
                     "Placeholder value in source. A lead: confirm it is not used at runtime in place of real configuration.",
                     "Read from configuration or a secret store; fail fast at startup if missing.")
        todos = list(re.finditer(r"(?m)^\s*(?:#|//|/\*|\*)\s*(?:TODO|FIXME|XXX)\b", t))
        if todos:
            self.add("AIG-03", "low", f.rel, line_of(t, todos[0].start()),
                     f"{len(todos)} TODO/FIXME marker(s). Low unless it marks missing security, payment or data-protection logic - read each in context.",
                     "Resolve or track them; do not treat markers as release blockers by themselves.")
        for rx, what in LEGACY_API:
            m = next((x for x in rx.finditer(t) if not in_comment_or_docstring(t, x.start())), None)
            if m:
                self.add("AIG-02", "low", f.rel, line_of(t, m.start()),
                         f"Possibly outdated API usage: {what}. A lead: verify against the pinned version and current provider docs before reporting.",
                         "Check the installed SDK and the provider's model/deprecation list; migrate if confirmed.")

    def scan_py_tests(self, f: SrcFile) -> None:
        import ast
        if re.search(r"(?i)[\\/]fixtures[\\/]", f.rel):
            return  # helper modules under fixtures/ are not tests
        try:
            tree = ast.parse(f.text)
        except (SyntaxError, ValueError):
            return
        empty = []
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test"):
                has = False
                for n in ast.walk(node):
                    if isinstance(n, ast.Assert):
                        has = True
                    elif isinstance(n, ast.Call):
                        fn = n.func
                        name = fn.attr if isinstance(fn, ast.Attribute) else getattr(fn, "id", "")
                        if name.lower().startswith(ASSERT_NAMES) or name in {"raises", "warns", "approx", "fail", "skip", "skipTest"}:
                            has = True
                    if has:
                        break
                if not has:
                    empty.append(node)
        if empty:
            self.add("AIG-04", "low", f.rel, empty[0].lineno,
                     f"{len(empty)} test function(s) with no assertion (first: {empty[0].name}). A lead: they may rely on an exception, a snapshot or a fixture check - read them before calling them ineffective.",
                     "Assert the behaviour the test is named for, including a failing case.")

    def scan_js_tests(self, f: SrcFile) -> None:
        if re.search(r"(?:\.test-d|-d)\.tsx?$", f.rel):
            return  # type-level tests (tsd, expectTypeOf) have no runtime assertions by design
        t, empty = f.code or f.text, []
        for m in re.finditer(r"""\b(?:it|test)\s*\(\s*(['"`])(.+?)\1\s*,""", t):
            body = extract_balanced(t, t.find("(", m.start()), "ts", limit=20000)  # the whole test(...) call: covers `() => expect(x)` and destructured `({ page })` parameters
            if not re.search(r"\bexpect\w*\s*[.(<]|\bassert\w*\s*[.(]|\.should\b|toMatchSnapshot|toThrow|\bt\.(?:is|true|deepEqual|throws)|expectTypeOf|assertType", body):
                empty.append((m.group(2), line_of(t, m.start())))
        if empty:
            self.add("AIG-04", "low", f.rel, empty[0][1],
                     f"{len(empty)} test block(s) with no assertion (first: '{empty[0][0]}'). A lead: check for helper-based or snapshot assertions before reporting.",
                     "Assert the behaviour the test is named for, including a failing case.")

    # ------------------------------------------------------------ TypeScript / Node
    def scan_typescript(self, f: SrcFile) -> bool:
        t = f.code or f.text
        is_llm = bool(TS_LLM_IMPORT.search(t) or TS_CALL.search(t))
        self.scan_langgraphjs(f, t)
        for m in re.finditer(r"dangerouslyAllowBrowser\s*:\s*true", t):
            self.add("GOV-01", "high", f.rel, line_of(t, m.start()),
                     "dangerouslyAllowBrowser: true - the provider API key is shipped to the browser.",
                     "Call the provider from a server route; give browsers short-lived tokens or no key.", sev="P0")
        if not is_llm:
            return False
        for m in re.finditer(r"(?<![\w.$])eval\s*\(|new\s+Function\s*\(|\bvm\.run\w*\(", t):
            self.add("GOV-04", "medium", f.rel, line_of(t, m.start()),
                     "eval / new Function / vm.run* in a file that calls an LLM - confirm no model or user text reaches it.",
                     "Never execute model output; use a parser, allow-list or sandbox (AGT-07).")
        for m in re.finditer(r"child_process|\b(?:exec|execSync|spawn|spawnSync)\s*\([^)]*shell\s*:\s*true|\bexecSync?\s*\(", t):
            if re.match(r"\s*(?:import\b|(?:const|let|var)\b[^\n]*=\s*require\()", t[t.rfind("\n", 0, m.start()) + 1:m.start() + 120]):
                continue  # the import line is not a call
            _pq = t[t.rfind("\n", 0, m.start()) + 1:m.start()]
            if m.group(0) == "child_process" and (_pq.count("'") % 2 or _pq.count('"') % 2 or _pq.count("`") % 2):
                continue  # a module name inside quotes (dynamic import), not a call
            self.add("GOV-04", "low", f.rel, line_of(t, m.start()),
                     "Shell execution in a file that calls an LLM - confirm model/user text cannot reach the command.",
                     "Use argument arrays without a shell, allow-list commands, require approval (AGT-01).")
            break
        m = re.search(r"\bres\.(?:send|write|end)\(\s*`[^`]*<[A-Za-z][^`]*\$\{(?![A-Z][A-Z0-9_]*\})", t)  # a CONSTANT interpolation is not user text
        if m:
            self.add("GOV-04", "low", f.rel, line_of(t, m.start()),
                     "A template string with an interpolated value is sent as an HTML response in a file that handles model output. A lead: if the value is model or user text this is reflected XSS.",
                     "Escape or sanitise before building HTML, or return JSON and render as text on the client.")
        if re.search(r"registerTool\s*\(|\bserver\.tool\s*\(|new\s+McpServer\s*\(", t):
            cred = re.search(r"(?i)\b(token|bearer|password|secret|api_?key)\b\s*:\s*z\.", t) or re.search(r"(?i)async\s*\(\s*\{[^}]*\b(token|bearer|password|secret|apiKey)\b[^}]*\}", t)
            if cred:
                self.add("MCP-01", "medium", f.rel, line_of(t, cred.start()),
                         f"MCP tool takes a credential-like argument ('{cred.group(1)}'): the model supplies it and the server may forward it upstream (token passthrough).",
                         "Obtain upstream credentials server-side with proper scoping; never accept tokens as tool arguments.")
            fm = re.search(r"\b(?:readFile|readFileSync|writeFile|writeFileSync|createReadStream|createWriteStream|unlink|rm)\s*\(\s*(?:['\"][^'\"]*['\"]\s*\+\s*\w|`[^`]*\$\{)", t)
            if fm:
                self.add("MCP-04", "medium", f.rel, line_of(t, fm.start()),
                         "MCP tool builds a file path by concatenating a model-controlled value. A lead: confirm the path is resolved and confined to an allowed directory (no '..' or absolute paths).",
                         "path.resolve against a base directory and verify the result stays inside it; allow-list extensions.")
        for m in re.finditer(r"dangerouslySetInnerHTML|\.innerHTML\s*=|\bv-html\b", t):
            self.add("GOV-04", "low", f.rel, line_of(t, m.start()),
                     "Raw HTML rendering in a file that handles model output - confirm model/retrieved text is sanitised.",
                     "Render as text or sanitise with an allow-list sanitiser; block remote image/link URLs from model output.")
            break
        for m in re.finditer(r"\bwhile\s*\(([^)]*)\)", t):
            cond = m.group(1)
            if not (STOP_LOOP_COND.search(cond) or cond.strip() == "true"):
                continue
            ctx = window(t, m.start(), 30, 60)
            if LOOP_BOUND.search(ctx) or (cond.strip() == "true" and WORKER_LOOP.search(ctx)):
                continue
            if cond.strip() == "true":
                _b = t.find("{", m.end())
                if _b != -1 and re.search(r"\b(?:break|return|throw)\b", extract_balanced(t, _b, "ts", limit=6000, pair="{}")):
                    continue  # the loop body has a visible exit
            if cond.strip() == "true" and re.search(r"\.read\(\)", t[m.end():m.end() + 300]) and re.search(r"\bdone\b", t[m.end():m.end() + 300]):
                continue  # reading a stream until it ends ({ value, done } = await reader.read(); if (done) break)
            self.add("REL-03", "medium" if STOP_LOOP_COND.search(cond) else "low", f.rel, line_of(t, m.start()),
                     "Loop in an LLM-calling file with no visible step, time or token bound.",
                     "Bound steps, wall-clock and tokens; with the Vercel AI SDK use stopWhen / an isStepCount-style condition (older name stepCountIs).")
        for m in re.finditer(r"\bmaxSteps\s*:", t):
            self.add("AGT-11", "low", f.rel, line_of(t, m.start()),
                     "maxSteps is the pre-v5 Vercel AI SDK option (replaced by stopWhen) - on a newer SDK it may be ignored and leave the loop at its default. Verify the pinned version.",
                     "Use stopWhen with an explicit step-count condition.")
            break
        for m in re.finditer(r"\bnew\s+(?:OpenAI|Anthropic|AzureOpenAI)\s*\(", t):
            args = extract_balanced(t, m.end() - 1, "ts")
            if not re.search(r"\btimeout\b", args):
                self.add("REL-01", "low", f.rel, line_of(t, m.start()),
                         "LLM client constructed without an explicit timeout (SDK default is minutes; verify for the pinned version).",
                         "Set timeout (and maxRetries) on the client or per request.")
            prefix = t[t.rfind("\n", 0, m.start()) + 1:m.start()]
            cpos = t.rfind("constructor", 0, m.start())
            in_ctor = cpos != -1 and t[cpos:m.start()].count("{") - t[cpos:m.start()].count("}") > 0  # inside a constructor body: built once per object, not per request
            if re.match(r"[ \t]{2,}\w", prefix) and not re.match(r"[ \t]*return\b", prefix) and not in_ctor:
                self.add("SDK-02", "low", f.rel, line_of(t, m.start()),
                         "LLM client constructed inside a function (per request?).", "Create once at module level and reuse.")
        if re.search(r"\bnew\s+BedrockRuntimeClient\s*\(", t) and not re.search(r"requestTimeout|requestHandler", t):
            m = re.search(r"\bnew\s+BedrockRuntimeClient\s*\(", t)
            self.add("REL-01", "low", f.rel, line_of(t, m.start()),
                     "BedrockRuntimeClient without a request handler: the Node HTTP handler default request timeout is reported as 0 (none). Verify for the pinned SDK.",
                     "Pass requestHandler: new NodeHttpHandler({ requestTimeout, connectionTimeout }).")
        for m in TS_CALL.finditer(t):
            args = extract_balanced(t, m.end() - 1, "ts", limit=4000) if t[m.end() - 1] == "(" else ""
            if not args or re.search(r"\.\.\.\s*\w+", args):
                continue
            ln = line_of(t, m.start())
            if "messages.create" not in m.group(0) and not re.search(r"maxOutputTokens|maxTokens|max_tokens|max_completion_tokens|maxCompletionTokens|maxOutput", args):
                self.add("PRM-06", "low", f.rel, ln, "LLM call with no visible output-token cap (cost and truncation control).",
                         "Set maxOutputTokens (AI SDK v5+) / max_tokens / max_completion_tokens per task.")
            if re.search(r"\btemperature\b", args) and re.search(r"\b(?:top_p|topP)\b", args):
                self.add("PRM-05", "medium", f.rel, ln, "Call sets both temperature and top_p.", "Set one of them; some model families reject both - verify.")
        if re.search(r"\bsetMessages\s*\(\s*\[\s*\.\.\.\s*\w*[mM]essages", t) and not TRUNCATE_HISTORY.search(t) and f.ext not in (".tsx", ".jsx"):  # React UI state is not what is sent to the model
            m = re.search(r"\bsetMessages\s*\(\s*\[\s*\.\.\.\s*\w*[mM]essages", t)
            self.add("PRM-12", "low", f.rel, line_of(t, m.start()),
                     "Chat history grows with every turn and is resent in full (heuristic).",
                     "Keep the last N turns or a token budget, or summarise older turns.")
        return True

    def scan_langgraphjs(self, f: SrcFile, t: str) -> None:
        """LangGraph.js / LangChain v1 agents in TypeScript. Every hit is a lead."""
        if not re.search(r"@langchain/langgraph|from\s+['\"]langchain['\"]|\bcreateReactAgent\b|\bcreateAgent\s*\(|\bStateGraph\b", t):
            return
        for m in re.finditer(r"\brecursionLimit\s*:\s*(\d[\d_]*)", t):
            if int(m.group(1).replace("_", "")) >= 100:
                self.add("AGT-11", "medium", f.rel, line_of(t, m.start()),
                         f"recursionLimit set to {m.group(1)} (the framework default is 25). A lead: a very high limit hides a loop that never ends and lets one request run up cost.",
                         "Keep the limit near the intended number of steps, handle GraphRecursionError by degrading, and add a time and token budget.")
        client = r"(?:(?:req|request)\.(?:body|query|params|headers)\b|\bc\.req\.\w+\(|\bctx\.(?:request|query|params)\b)"
        tainted = {m.group(1) for m in re.finditer(r"\b(?:const|let|var)\s+(\w+)\s*=\s*(?:await\s+)?[^;\n]*" + client, t)}
        tainted |= {n.strip().split(":")[-1].strip() for m in re.finditer(r"\b(?:const|let|var)\s*\{([^}]*)\}\s*=\s*(?:await\s+)?[^;\n]*" + client, t) for n in m.group(1).split(",") if n.strip()}
        tid = r"""["']?(?:thread_id|threadId)["']?\s*:\s*(?:String\(\s*)?(?:""" + client + (r"|\b(?:" + "|".join(re.escape(n) for n in sorted(tainted)) + r")\b" if tainted else "") + ")"
        for m in re.finditer(tid, t):
            self.add("AGT-13", "medium", f.rel, line_of(t, m.start()),
                     "The graph's thread id (conversation/state key) comes from the request. A lead: anyone who knows or guesses another thread's id can read or continue that conversation and its saved state.",
                     "Derive the thread id on the server from the authenticated user (for example `${userId}:${conversationId}`) and check the conversation belongs to that user.")
        if re.search(r"\b(?:express|fastify|Hono|new\s+Koa|app\.(?:get|post|listen))\b|from\s+['\"]hono['\"]", t):
            for m in re.finditer(r"new\s+MemorySaver\s*\(", t):
                self.add("AGT-13", "low", f.rel, line_of(t, m.start()),
                         "An in-memory checkpointer is used in a web service. A lead: state is lost on restart and is not shared between workers, so approvals and long conversations silently break in production.",
                         "Use a durable checkpointer (Postgres/Redis) and per-user thread ids.", sev="P1")
        has_approval = bool(re.search(r"\binterrupt\s*\(|interruptBefore|interruptAfter|humanInTheLoop|approval|\bapprove", t))
        for m in re.finditer(r"\btool\s*\(", t):
            args = extract_balanced(t, m.end() - 1, "ts", limit=4000)
            if not args:
                continue
            danger = re.search(r"\b(?:exec\w*|spawn\w*|run|eval|Function)\s*\(\s*(?:cmd|command|script|code|expression|expr|sql|query)\s*[,)]", args)
            if danger:
                self.add("GOV-04", "medium", f.rel, line_of(t, m.start()),
                         "A tool passes a model-written argument (command, script, code, expression) to an execution call. A lead: a prompt injection becomes remote code execution on the server.",
                         "Remove the tool, or run it in an isolated sandbox with no secrets, an allow-list and human approval (AGT-07, AGT-01).")
            side = re.search(r"method\s*:\s*['\"`](?:POST|PUT|PATCH|DELETE)['\"`]|\.(?:post|put|patch|delete)\s*\(", args)
            if side and not has_approval:
                nm = re.search(r"\bname\s*:\s*['\"`](\w+)", args)
                self.add("AGT-01", "medium", f.rel, line_of(t, m.end() - 1 + side.start()),
                         f"Tool '{nm.group(1) if nm else 'tool'}' performs a side effect (HTTP write) and no approval step (interrupt / human-in-the-loop) is visible in this file. A lead: the model, or an injected instruction, can trigger it without a person confirming.",
                         "Require approval in code before side effects (LangGraph interrupt() with a durable checkpointer, or humanInTheLoop middleware); validate the arguments and the user's authority.", sev="P1")
        for m in re.finditer(r"\.addConditionalEdges\(\s*['\"][\w ]+['\"]\s*,\s*(\w+)", t):
            fn = re.search(r"(?:const|let)\s+" + re.escape(m.group(1)) + r"\s*=\s*(?:async\s*)?\([^)]*\)[^=\n]*=>\s*['\"`][\w ]+['\"`]\s*$|function\s+" + re.escape(m.group(1)) + r"\s*\([^)]*\)[^{]*\{\s*return\s*['\"`][\w ]+['\"`]", t, re.M)
            if fn:
                self.add("AGT-11", "high", f.rel, line_of(t, fn.start()),
                         f"The router '{m.group(1)}' always returns the same node, so the loop never ends except at the recursion limit. A lead: confirm there is a path to END.",
                         "Return END when the last message has no tool calls and add a step budget.")
        if re.search(r"\bStateGraph\b", t) and re.search(r"\btool\s*\(", t):
            for m in re.finditer(r"\.compile\(\s*\)", t):
                self.add("AGT-13", "low", f.rel, line_of(t, m.start()),
                         "The graph is compiled with no checkpointer and it has tools. A lead: without a checkpointer there is no saved state, so human approval (interrupt) and resume cannot work.",
                         "Compile with a durable checkpointer and put an interrupt before side-effect tools.", sev="P1")
                break

    def check_next_public(self, f: SrcFile) -> None:
        for m in re.finditer(r"NEXT_PUBLIC_\w*(?:KEY|SECRET|TOKEN|PASSWORD)\w*", f.text):
            if re.search(r"ANON|PUBLISHABLE|PUBLIC_KEY|SITE_?KEY|MEASUREMENT|WRITE_KEY", m.group(0)):
                continue  # keys that are public by design (Supabase anon key, Stripe publishable key, reCAPTCHA site key)
            self.add("GOV-01", "medium", f.rel, line_of(f.text, m.start()),
                     f"{m.group(0)}: NEXT_PUBLIC_ variables are inlined into browser JavaScript. A lead: fine for a genuinely public key (for example a publishable key), a leak for a provider secret.",
                     "Keep provider and service secrets server-side; expose only public identifiers.")
            break

    # ------------------------------------------------------------ Java / Spring AI / LangChain4j
    def scan_java(self, f: SrcFile) -> bool:
        t = f.code or f.text
        if not JAVA_LLM.search(t):
            return False
        for m in re.finditer(r"ScriptEngine|\.eval\s*\(|Runtime\.getRuntime\(\)\.exec\(|new\s+ProcessBuilder\s*\(", t):
            self.add("GOV-04", "medium", f.rel, line_of(t, m.start()),
                     "Script/process execution in a file that uses an LLM - confirm model or user text cannot reach it.",
                     "Never execute model output; allow-list commands, avoid shells, require approval (AGT-01).")
            break
        for m in re.finditer(r"""(?:execute(?:Query|Update)?|query|update|prepareStatement|createQuery|createNativeQuery)\(\s*"[^"\n]*"\s*\+""", t):
            self.add("SQL-02", "medium", f.rel, line_of(t, m.start()),
                     "SQL built by string concatenation in an LLM-using file - confirm no model/user text reaches it.",
                     "Use parameterized queries; for model-written SQL use a read-only role and an allow-list parser (SQL-01/02).")
            break
        m = re.search(r"\b\w*(?:jdbc|template|statement|connection|entityManager)\w*\s*\.\s*(?:queryForList|queryForObject|query|execute|executeQuery|update)\s*\(\s*(?:sql|query|generated\w*|\w*Sql|\w*Query)\s*[,)]", t, re.I)
        if m:
            self.add("SQL-02", "medium", f.rel, line_of(t, m.start()),
                     "A SQL string held in a variable is executed in a file that uses an LLM. A lead: if the string is model-written, this is model-controlled SQL (injection, data exposure, destructive statements).",
                     "Run model SQL under a read-only role on approved views, parse and allow-list a single SELECT, add row/time limits (SQL-01/02).")
        if re.search(r"AiServices\s*\.\s*builder", t) and re.search(r"\.tools\s*\(", t) \
                and not re.search(r"maxToolCallingRoundTrips|maxSequentialToolsInvocations", t):
            m = re.search(r"AiServices\s*\.\s*builder", t)
            self.add("AGT-11", "low", f.rel, line_of(t, m.start()),
                     "AiServices with tools and no explicit tool-call round-trip limit (default reported as 100).",
                     "Set maxToolCallingRoundTrips to a small, justified value.")
        if re.search(r"BedrockRuntimeClient\s*\.\s*(?:builder|create)", t) and not re.search(r"apiCallTimeout|apiCallAttemptTimeout", t):
            m = re.search(r"BedrockRuntimeClient\s*\.\s*(?:builder|create)", t)
            self.add("REL-01", "low", f.rel, line_of(t, m.start()),
                     "BedrockRuntimeClient with no apiCallTimeout/apiCallAttemptTimeout (not set by default per AWS docs).",
                     "Set ClientOverrideConfiguration apiCallTimeout and apiCallAttemptTimeout sized to the task.")
        if re.search(r"OpenAiChatModel\s*\.\s*builder", t) and not re.search(r"\.timeout\s*\(", t):
            m = re.search(r"OpenAiChatModel\s*\.\s*builder", t)
            self.add("REL-01", "low", f.rel, line_of(t, m.start()),
                     "OpenAiChatModel without an explicit timeout (defaults reported: connect 15 s, read 60 s).", "Set .timeout(Duration) and .maxRetries deliberately.")
        for m in re.finditer(r"\.log(?:Requests|Responses)\s*\(\s*true\s*\)", t):
            self.add("GOV-05", "medium", f.rel, line_of(t, m.start()),
                     "Request/response logging enabled: prompts and completions (possibly personal data) reach the logs.",
                     "Enable only in development or with redaction and short retention.")
            break
        if re.search(r"\b(?:Mono|Flux)\b", t) and re.search(r"\.block\s*\(", t):
            m = re.search(r"\.block\s*\(", t)
            self.add("SDK-03", "low", f.rel, line_of(t, m.start()),
                     ".block() in a file that uses reactive types - blocking a reactive thread stalls other requests during slow LLM calls.",
                     "Stay reactive end to end or move blocking calls to a bounded elastic scheduler.")
        m = re.search(r"""(?:CONVERSATION_ID\s*,|conversationId\s*\()\s*"(?:default|global|1)"\s*\)""", t)
        if m:
            self.add("PRM-12", "medium", f.rel, line_of(t, m.start()),
                     "Constant conversation id: every user shares one chat memory.", "Use a per-user/session conversation id.")
        return True

    def scan_spring_config(self, f: SrcFile) -> None:
        t = f.text
        flat = re.sub(r"(?m)^\s*#.*$", "", t)
        for key in ("log-prompt", "log-completion", "include-error-logging", "include-content", "log-query-response"):
            m = re.search(rf"(?i)spring\.ai\.[\w.\-]*{key}\s*[=:]\s*true", flat)
            if m:
                self.add("GOV-05", "medium", f.rel, line_of(t, m.start()),
                         f"{key}=true: prompts/completions/content are written to logs and traces (Spring AI documents these as sensitive and off by default).",
                         "Keep it off in production profiles, or redact and set short retention.")
        m = re.search(r"(?im)^\s*spring\.ai\.(?:openai|anthropic|azure[\w.\-]*|mistralai|bedrock[\w.\-]*)\.api-key\s*=\s*(?!\$\{)(\S{12,})", flat)
        if m:
            self.add("GOV-01", "high", f.rel, line_of(t, m.start()),
                     "Provider API key literal in application config (value not shown).", "Use an environment variable or secret store; rotate this key.", sev="P0")
        m = re.search(r"(?im)^\s*spring\.datasource\.username\s*[=:]\s*(app_owner|owner|root|admin|postgres|sa|dbo)\s*$", flat)
        if m and re.search(r"(?i)spring\.ai\.", flat):
            self.add("SQL-01", "low", f.rel, line_of(t, m.start()),
                     f"Database user '{m.group(1)}' (an owner/admin-style account) in an application that also configures Spring AI. A lead: if model-written SQL runs on this connection it has owner rights.",
                     "Give model-driven queries a separate read-only role limited to approved views.")
        m = re.search(r"(?im)^\s*spring\.ai\.retry\.max-attempts\s*[=:]\s*(\d+)", flat)
        if m and int(m.group(1)) >= 6:
            self.add("REL-02", "low", f.rel, line_of(t, m.start()),
                     f"spring.ai.retry.max-attempts={m.group(1)}: many attempts with long backoff on an interactive path (the default is reported as 10).",
                     "Use 2-3 attempts on request paths; retry longer only in background jobs.")

    def scan_policy_documents(self, f: SrcFile) -> None:
        t = f.text
        m = re.search(r"""["']?Action["']?\s*:\s*(?:\[\s*)?["']\*["']""", t)
        if m and re.search(r"""["']?Resource["']?\s*:\s*(?:\[\s*)?["']\*["']""", t) and re.search(r"""["']?Effect["']?\s*:\s*["']Allow["']""", t):
            self.add("IAC-03", "high", f.rel, line_of(t, m.start()),
                     "IAM-style policy allows Action '*' on Resource '*'. A lead: confirm it is attached to a runtime role and not a deliberately scoped break-glass policy.",
                     "Grant only the actions the code calls on specific resource ARNs.")

    # ------------------------------------------------------------ repo-level
    def scan_unused_python_deps(self) -> None:
        py_files = [f for f in self.files if f.ext == ".py"]
        if not py_files:
            return
        imported: set[str] = set()
        for f in py_files:
            for m in re.finditer(r"^\s*(?:from|import)\s+([A-Za-z_][\w]*)", f.text, re.M):
                imported.add(m.group(1).lower().replace("_", "-"))
        for f in self.files:
            if not (f.name.startswith("requirements") and f.ext == ".txt" and not any(w in f.name for w in ("dev", "test", "lint", "docs"))):
                continue
            if re.search(r"(?i)autogenerated by|auto-generated|pip-compile|uv pip compile", f.text[:400]):
                continue  # a compiled lock export lists every transitive package
            unused = []
            for raw in f.text.splitlines():
                m = re.match(r"^\s*([A-Za-z0-9_.\-]+)", raw.split("#")[0])
                if not m or raw.strip().startswith("-"):
                    continue
                name = m.group(1).lower().replace("_", "-")
                mod = PY_ALIASES.get(name, name).lower().replace("_", "-")
                head = mod.split(".")[0]
                if name in PY_TOOLING or head in imported or name in imported or name.replace("python-", "") in imported or name.split("-")[0] in imported:
                    continue
                unused.append(m.group(1))
            if unused:
                self.add("AIG-01", "low", f.rel, 1,
                         f"{len(unused)} declared dependenc{'y' if len(unused) == 1 else 'ies'} with no import found in the scanned code: {', '.join(unused[:8])}. A lead: may be a plugin, CLI tool, extra or transitive requirement - or an unnecessary dependency added by generated code.",
                         "Confirm each is needed; verify unfamiliar names exist and are the intended package (verify_packages.py --network, opt-in).")

    def scan_repo(self, llm_files: list[SrcFile], cs_llm: list[SrcFile], cdk_files: list[SrcFile]) -> None:
        self.scan_unused_python_deps()
        corpus = "\n".join(f.text for f in self.files)
        lower_paths = [p.lower() for p in self.all_paths]
        if llm_files:
            llm_text = "\n".join(f.text for f in llm_files)
            if not USAGE_REF.search(llm_text):
                self.add("SDK-07", "low", "(repo)", 0,
                         "No reference to token usage metadata anywhere in LLM-calling files - spend is invisible.",
                         "Record input/output/cached tokens per call (response.usage / Usage) in logs and metrics.")
            if not STOP_REF.search(llm_text):
                self.add("PRM-06", "low", "(repo)", 0,
                         "No handling of stop/finish reason found - truncated or filtered output may be treated as complete.",
                         "Branch on stop_reason / finish_reason / stopReason (max_tokens, refusal, content_filter, guardrail_intervened, tool_use).")
            if not any(re.search(r"eval|golden|promptfoo|ragas|deepeval|langsmith|benchmark|truth", p) for p in lower_paths):
                self.add("REL-15", "low", "(repo)", 0,
                         "No evals / golden-set / regression files found.",
                         "Create 15-30 golden cases and a script to run them before each release.")
            if cs_llm and not CS_TIMEOUT_CONFIG.search(corpus):
                self.add("REL-01", "low", "(repo)", 0,
                         ".NET LLM code with no visible timeout/resilience configuration anywhere.",
                         "Configure client options timeouts/retries or an HTTP resilience handler with LLM-appropriate values.")
        if cdk_files:
            ctext = "\n".join(f.text for f in cdk_files)
            if re.search(r"(?i)bedrock", ctext) and not re.search(r"(?i)guardrail", ctext):
                self.add("IAC-08", "low", "(repo)", 0, "Bedrock in IaC but no guardrail resource defined (may be configured elsewhere).",
                         "Define a Guardrail or document why none is needed.")
            if not re.search(r"(?i)\bAlarm\(|CfnAlarm", ctext):
                self.add("IAC-07", "medium", "(repo)", 0, "No CloudWatch alarms found in CDK code.",
                         "Add alarms: Lambda errors/throttles/duration, Bedrock throttles, DLQ depth.")
            if not re.search(r"(?i)CfnBudget|aws_budgets|aws-budgets", ctext):
                self.add("REL-11", "low", "(repo)", 0, "No AWS Budget in CDK code (may exist at account level).",
                         "Add a budget alert or confirm one exists and who receives it.")
            if not re.search(r"cdk[-_]nag|AwsSolutionsChecks", ctext):
                self.add("IAC-10", "low", "(repo)", 0, "No cdk-nag / policy-as-code usage found.",
                         "Add cdk-nag AwsSolutions pack (or checkov) to CI; justify suppressions.")
            if not re.search(r"(?i)retention", ctext):
                self.add("IAC-13", "low", "(repo)", 0, "No log retention configured in CDK code.",
                         "Set explicit retention on log groups (default never expires; logs may hold prompts).")

        # .env-style files that the root .gitignore does not ignore
        for p in self.all_paths:
            name = Path(p).name
            if (name.startswith(".env") or name.endswith(".env")) \
                    and not re.search(r"(?i)example|sample|template|dist$", name) \
                    and not gitignore_matches(p, self.root_gitignore):
                try:
                    body = (self.root / p).read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    body = ""
                literal_values = [v for v in re.findall(r"(?m)^\s*(?:export\s+)?[\w.\-]+\s*=\s*(.+?)\s*$", body)
                                  if v.strip("\"'") and not re.fullmatch(r"[\"']?\$\{?[\w:\-]*\}?[\"']?", v.strip())]
                if body and not literal_values:
                    continue  # only ${VAR} references or empty values: nothing secret is stored in the file
                self.add("GOV-01", "medium", p, 1, f"{name} is not ignored by the root .gitignore.",
                         "Add it to .gitignore, remove from history if committed, rotate any secrets inside, provide .env.example.")

        # debt register cross-check (both directions)
        markers: dict[str, tuple[str, int]] = {}
        for f in self.files:
            for m in re.finditer(r"TECH-DEBT\(([A-Za-z]+-\d+)\)", f.text):
                markers.setdefault(m.group(1), (f.rel, line_of(f.text, m.start())))
        open_entries: dict[str, tuple[str, int]] = {}
        for f in self.debt_texts:
            open_part = re.split(r"(?im)^#+\s*closed", f.text, maxsplit=1)[0]
            for m in re.finditer(r"^\|\s*([A-Z]+-\d+)\s*\||^#+\s*([A-Z]+-\d+)\b", open_part, re.M):
                eid = m.group(1) or m.group(2)
                if eid.split("-")[0] not in CHECK_PREFIXES:
                    open_entries.setdefault(eid, (f.rel, line_of(f.text, m.start())))
        has_register = bool(self.debt_texts) or any(re.search(r"tech[_-]?debt|debt[_-]?register", p) for p in lower_paths)
        if llm_files or cdk_files:
            if not has_register:
                self.add("GOV-12", "medium", "(repo)", 0, "No tech-debt register found.",
                         "Create docs/TECH_DEBT.md from assets/tech-debt-register.md so accepted shortcuts are documented.")
            elif self.debt_texts:
                for mid, (rel, ln) in markers.items():
                    if mid not in open_entries:
                        self.add("GOV-12", "high", rel, ln, f"Debt marker {mid} has no open register entry.",
                                 "Add the entry (owner, mitigation, trigger, review-by), or remove the marker if it was repaid.", sev="P2")
                for eid, (rel, ln) in open_entries.items():
                    if eid not in markers:
                        self.add("GOV-12", "medium", rel, ln, f"Open register entry {eid} has no TECH-DEBT({eid}) marker in the code.",
                                 "Add the marker at the code site, or close the entry if it was repaid.", sev="P2")

    # ------------------------------------------------------------ driver
    def run(self) -> dict:
        self.load()
        # pass 1: is a timeout configured on any client anywhere? (clients are often built in one module and injected)
        for f in self.files:
            if f.ext == ".py":
                for m in CLIENT_CTOR_PY.finditer(f.text):
                    if self.py_client_has_timeout(f.text, m):
                        self.repo_timeout_configured = True
        llm_files, cs_llm, cdk_files = [], [], []
        for f in self.files:
            self.scan_secrets(f)
            if f.ext == ".py":
                is_llm = bool(LLM_IMPORT_PY.search(f.text) or PY_CALL.search(f.text) or CLIENT_CTOR_PY.search(f.text))
                self.scan_python(f, is_llm)
                self.scan_python_ml(f, is_llm)
                if is_llm:
                    llm_files.append(f)
                    self.scan_model_literals(f)
            elif f.ext == ".cs":
                is_llm = bool(LLM_USING_CS.search(f.text) or CS_CALL_STRONG.search(f.text))
                self.scan_dotnet(f, is_llm)
                if is_llm:
                    llm_files.append(f)
                    cs_llm.append(f)
                    self.scan_model_literals(f)
            elif f.ext == ".csproj":
                self.scan_csproj(f)
            elif f.ext in (".tf", ".tfvars"):
                self.scan_terraform(f)
            elif f.ext == ".bicep":
                self.scan_bicep(f)
            elif f.name.startswith("requirements"):
                self.scan_requirements(f)
            elif f.name == "pyproject.toml":
                self.scan_pyproject(f)
            elif f.name == "package.json":
                self.scan_package_json(f)
            elif f.ext in TS_EXTS:
                if (not f.is_test or self.include_tests) and self.scan_typescript(f):
                    llm_files.append(f)
                    self.scan_model_literals(f)
            elif f.ext == ".java":
                if (not f.is_test or self.include_tests) and self.scan_java(f):
                    llm_files.append(f)
                    self.scan_model_literals(f)
            elif f.name.startswith("application") and f.ext in {".properties", ".yml", ".yaml"}:
                self.scan_spring_config(f)
            if f.ext in {".json", ".yml", ".yaml", ".py", ".ts"} and re.search(r"(?i)\bAction\b", f.text):
                self.scan_policy_documents(f)
            if f.name.startswith(".env") or f.ext in TS_EXTS | {".json"}:
                self.check_next_public(f)
            self.scan_ai_generated(f)
            if f.ext in {".py", ".ts", ".cs"} and CDK_MARKER.search(f.text):
                self.scan_cdk(f)
                cdk_files.append(f)
        self.scan_repo(llm_files, cs_llm, cdk_files)
        return {
            "root": str(self.root),
            "files_scanned": len(self.files),
            "llm_files": len(llm_files),
            "dotnet_llm_files": len(cs_llm),
            "cdk_files": len(cdk_files),
            "skipped_large_files": self.skipped_large,
            "suppressed_inline": self.suppressed,
        }


# --------------------------------------------------------------------------- output

def fingerprint(f: Finding | dict) -> tuple[str, str, str]:
    d = asdict(f) if isinstance(f, Finding) else f
    return (d["rule"], d["file"].replace("\\", "/"), re.sub(r"\d+", "#", d["message"]))


def render_md(meta: dict, findings: list[Finding], min_sev: str, compact: bool = True) -> str:
    """compact: every P0 lead and every medium/high-confidence lead is listed one by one. Low-confidence leads of the rules that graders
    found almost never useful (NOISY_RULES: 0-2% useful across about 400 graded leads from 20 public repositories) are summarised per rule.
    Rules that were often useful (no client timeout 62%, no output-token cap 42%) are always listed.
    --all-leads lists everything; the JSON and SARIF outputs always contain every lead."""
    shown = [f for f in findings if SEV_ORDER[f.severity] <= SEV_ORDER[min_sev]]
    summarised = [f for f in shown if compact and f.severity != "P0" and f.confidence == "low" and f.rule in NOISY_RULES]
    if summarised:
        keep = {id(f) for f in summarised}
        listed = [f for f in shown if id(f) not in keep]
    else:
        listed = shown
    counts = defaultdict(int)
    for f in shown:
        counts[f.severity] += 1
    out = [
        f"# LLM code scan: {meta['root']}",
        f"Files scanned: {meta['files_scanned']} | LLM-calling files: {meta['llm_files']} "
        f"(.NET: {meta['dotnet_llm_files']}) | CDK files: {meta['cdk_files']}",
        f"Findings: P0={counts['P0']}  P1={counts['P1']}  P2={counts['P2']}"
        f"  | suppressed inline: {meta['suppressed_inline']}  | baseline-suppressed: {meta.get('suppressed_baseline', 0)}"
        + (f"  | of the findings, {len(summarised)} low-confidence leads are summarised, not listed" if summarised else ""),
        "",
        "> Heuristic leads, not verdicts. Open each hit and confirm in context before reporting.",
        "> Severity = the check's default from checks-index.md; [confidence] = strength of the evidence.",
        "",
    ]
    if meta["skipped_large_files"]:
        out.append(f"Skipped (over {MAX_BYTES // 1_000_000} MB, not scanned): " + ", ".join(meta["skipped_large_files"]))
        out.append("")
    for sev in ("P0", "P1", "P2"):
        group = sorted((f for f in listed if f.severity == sev), key=lambda x: (x.file, x.line))
        if not group:
            continue
        out.append(f"## {sev}")
        for f in group:
            loc = f"{f.file}:{f.line}" if f.line else f.file
            out.append(f"- **{f.rule}** `{loc}` [{f.confidence}] {f.message}\n  - Fix: {f.fix}")
        out.append("")
    if summarised:
        by_rule = defaultdict(list)
        for f in summarised:
            by_rule[f.rule].append(f)
        out.append(f"## Low-confidence leads, summarised ({len(summarised)} leads in {len(by_rule)} rules; run with --all-leads or --format json for each one)")
        for rule, fs in sorted(by_rule.items(), key=lambda kv: -len(kv[1])):
            first = sorted(fs, key=lambda x: (x.file, x.line))[0]
            loc = f"{first.file}:{first.line}" if first.line else first.file
            out.append(f"- **{rule}** x{len(fs)} in {len({x.file for x in fs})} file(s), first `{loc}`: {first.message}")
        out.append("")
    if not shown:
        out.append("No findings at or above the selected severity.")
    return "\n".join(out)


def render_sarif(findings: list[Finding], index: dict) -> str:
    level = {"P0": "error", "P1": "warning", "P2": "note"}
    rules = sorted({f.rule for f in findings})
    return json.dumps({
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [{
            "tool": {"driver": {
                "name": "llm-app-review scan_llm_code",
                "rules": [{"id": r, "shortDescription": {"text": index.get(r, ("", r))[1] or r}} for r in rules],
            }},
            "results": [{
                "ruleId": f.rule,
                "level": level[f.severity],
                "message": {"text": f"{f.message} Fix: {f.fix}"},
                "properties": {"severity": f.severity, "confidence": f.confidence},
                "locations": [{"physicalLocation": {
                    "artifactLocation": {"uri": f.file.replace("\\", "/") if f.file != "(repo)" else "."},
                    "region": {"startLine": max(f.line, 1)},
                }}],
            } for f in findings],
        }],
    }, indent=2)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("path")
    ap.add_argument("--format", choices=["md", "json", "sarif"], default="md")
    ap.add_argument("--fail-on", choices=["P0", "P1", "P2"], default=None)
    ap.add_argument("--min-severity", choices=["P0", "P1", "P2"], default="P2")
    ap.add_argument("--baseline", help="JSON output of an earlier run; findings already in it are not reported again")
    ap.add_argument("--include-tests", action="store_true", help="also apply generic secret heuristics to test files")
    ap.add_argument("--all-leads", action="store_true", help="markdown output: list every lead, including low-confidence ones (default: summarise those per rule)")
    args = ap.parse_args(argv)

    root = Path(args.path).resolve()
    if not root.exists():
        print(f"path not found: {root}", file=sys.stderr)
        return 2
    sc = Scanner(root, include_tests=args.include_tests)
    meta = sc.run()
    seen, uniq = set(), []
    for f in sc.findings:
        key = (f.rule, f.file, f.line, f.message)
        if key not in seen:
            seen.add(key)
            uniq.append(f)
    meta["suppressed_baseline"] = 0
    if args.baseline:
        try:
            base = {fingerprint(d) for d in json.loads(Path(args.baseline).read_text(encoding="utf-8"))["findings"]}
        except (OSError, ValueError, KeyError) as exc:
            print(f"cannot read baseline {args.baseline}: {exc}", file=sys.stderr)
            return 2
        kept = [f for f in uniq if fingerprint(f) not in base]
        meta["suppressed_baseline"] = len(uniq) - len(kept)
        uniq = kept
    if args.format == "json":
        print(json.dumps({"meta": meta, "findings": [asdict(f) for f in uniq]}, indent=2))
    elif args.format == "sarif":
        print(render_sarif(uniq, sc.index))
    else:
        print(render_md(meta, uniq, args.min_severity, compact=not args.all_leads))
    if args.fail_on:
        limit = SEV_ORDER[args.fail_on]
        if any(SEV_ORDER[f.severity] <= limit for f in uniq):
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
