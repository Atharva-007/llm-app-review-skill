"""Verify this release bundle in about a minute. Standard library only, Python 3.8 or newer. Nothing is installed, uploaded or changed outside a temp folder.

    python verify/verify_release.py

Checks: (1) the package matches SHA256SUMS.txt, (2) the unpacked skill-source/ folder is identical to the package, (3) the Agent Skills format
rules (name, description length, line count, cited files, no personal data or key-like strings), (4) the skill's own unit tests, (5) a smoke run of
every script on the bundled sample project, (6) the report validator refuses an unsafe SHIP. Exit code 0 = all passed."""
import ast
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

BUNDLE = Path(__file__).resolve().parents[1]
PKG = BUNDLE / "package" / "llm-app-review-v3.0.0.skill"
SUMS = BUNDLE / "package" / "SHA256SUMS.txt"
SRC = BUNDLE / "skill-source" / "llm-app-review"
REPO_MODE = not PKG.exists()  # in a Git repository there is no packaged file: the skill folder itself is checked
if REPO_MODE:
    SRC = BUNDLE / "llm-app-review"
SAMPLE = BUNDLE / "acceptance-test" / "project"
ENV = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
results = []


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))
    print(("PASS  " if ok else "FAIL  ") + name + (f"  [{detail}]" if detail else ""))


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def run(args, cwd=None):
    return subprocess.run([sys.executable, "-B", *map(str, args)], cwd=cwd, capture_output=True, text=True, encoding="utf-8", env=ENV)


print(f"Python {sys.version.split()[0]} | bundle {BUNDLE}\n")

# 1. checksum (release bundle only)
if not REPO_MODE:
    want = dict(line.split("  ", 1)[::-1] for line in SUMS.read_text(encoding="utf-8").splitlines() if line.strip())
    check("package matches SHA256SUMS.txt", want.get(PKG.name) == sha(PKG), sha(PKG)[:16])

# 2. skill-source equals the package (release bundle); in a repository the folder is copied the way the packager does (no evals, no caches)
with tempfile.TemporaryDirectory() as tmp:
    if not REPO_MODE:
        with zipfile.ZipFile(PKG) as z:
            bad = z.testzip()
            z.extractall(tmp)
        inst = Path(tmp) / "llm-app-review"
        check("zip is intact", bad is None)

        def tree(base):
            return {p.relative_to(base).as_posix(): sha(p) for p in sorted(base.rglob("*")) if p.is_file() and "__pycache__" not in p.parts}

        a, b = tree(inst), tree(SRC)
        check("skill-source/ is identical to the package", a == b, f"{len(a)} files" if a == b else f"differs: {sorted(set(a) ^ set(b) or [k for k in a if a[k] != b.get(k)])[:3]}")
    else:
        import shutil
        inst = Path(tmp) / "llm-app-review"
        shutil.copytree(SRC, inst, ignore=shutil.ignore_patterns("evals", "__pycache__", "*.pyc"))

    # 3. format rules
    t = (inst / "SKILL.md").read_text(encoding="utf-8")
    fm = t.split("---")[1]
    name = re.search(r'name:\s*"?([^"\n]+)', fm).group(1)
    desc = re.search(r"description:\s*(.+)", fm).group(1)
    ver = re.search(r'version:\s*"([^"]+)"', fm)
    check("name is a-z0-9 and hyphens, 64 characters or fewer, equals the folder name", re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", name) and len(name) <= 64 and name == inst.name, name)
    check("description is 1-1024 characters", 0 < len(desc) <= 1024, str(len(desc)))
    check("version is declared" + ("" if REPO_MODE else " and matches the package name"), bool(ver) and (REPO_MODE or ver.group(1) in PKG.name), ver.group(1) if ver else "none")
    check("SKILL.md is under 500 lines", len(t.splitlines()) < 500, str(len(t.splitlines())))
    refs = set(re.findall(r"`((?:references|scripts|assets)/[\w./-]+)`", t))
    missing = [r for r in refs if "<" not in r and not (inst / r).exists()]
    check("every file SKILL.md cites exists", not missing, f"{len(refs)} cited")
    parse_bad = []
    for p in inst.rglob("*.py"):
        try:
            ast.parse(p.read_text(encoding="utf-8"))
        except Exception:
            parse_bad.append(p.name)
    check("all Python files parse", not parse_bad)
    # the safety claims, checked on the syntax tree (not by text search): no code execution, network only in verify_packages.py
    danger, net = [], []
    for p in sorted((inst / "scripts").glob("*.py")):
        for n in ast.walk(ast.parse(p.read_text(encoding="utf-8"))):
            if isinstance(n, ast.Call):
                fn = n.func
                nm = fn.id if isinstance(fn, ast.Name) else fn.attr if isinstance(fn, ast.Attribute) else ""
                owner = fn.value.id if isinstance(fn, ast.Attribute) and isinstance(fn.value, ast.Name) else ""
                bare_builtin = isinstance(fn, ast.Name) and nm in ("eval", "exec", "compile", "__import__")  # re.compile() is an attribute call and is fine
                process_call = isinstance(fn, ast.Attribute) and (nm in ("system", "popen", "Popen", "check_output", "check_call") or owner == "subprocess")
                if bare_builtin or process_call:
                    danger.append(f"{p.name}:{n.lineno} {nm}()")
            if isinstance(n, (ast.Import, ast.ImportFrom)):
                mods = [a.name for a in n.names] if isinstance(n, ast.Import) else [n.module or ""]
                if any(m.split(".")[0] in ("subprocess", "socket", "ssl", "urllib", "http", "requests", "ftplib", "smtplib") for m in mods):
                    net.append(p.name)
    check("scripts never call eval, exec, subprocess or os.system (reviewed code is never executed)", not danger, str(danger[:3]) if danger else "none")
    check("only verify_packages.py can reach the network (opt-in)", sorted(set(net)) == ["verify_packages.py"], ", ".join(sorted(set(net))) or "none")
    pat = re.compile(r"sk-[A-Za-z0-9]{20,}|hf_[A-Za-z0-9]{30,}|AKIA[0-9A-Z]{16}|C:.Users.", re.I)
    hits = [p.name for p in inst.rglob("*") if p.is_file() and p.suffix in (".md", ".py", ".json", ".txt", ".yml") and pat.search(p.read_text(encoding="utf-8", errors="ignore"))]
    check("no key-like strings or personal paths in the package", not hits, str(hits[:3]) if hits else "clean")

    # 4. the skill's own unit tests
    r = run(["-m", "unittest", "discover", "-s", "."], cwd=inst / "scripts" / "tests")
    tail = " ".join(l for l in (r.stderr + r.stdout).splitlines() if re.match(r"^(Ran|OK|FAILED)", l))
    check("the skill's unit tests pass", r.returncode == 0, tail)

    # 5. smoke run on the bundled sample project
    s = inst / "scripts"
    d = run([s / "detect_project.py", SAMPLE, "--format", "json"])
    det = json.loads(d.stdout) if d.returncode == 0 else {}
    types = {(det.get("primary_type") or {}).get("type")} | {x["type"] for x in det.get("secondary_types", [])}
    check("detector recognises the sample project as document AI", "document_ai" in types, ", ".join(sorted(x for x in types if x)))
    sc = run([s / "scan_llm_code.py", SAMPLE, "--format", "json"])
    leads = json.loads(sc.stdout)["findings"] if sc.returncode == 0 else []
    check("scanner raises leads on the sample project and none from the skill folder itself", bool(leads) and not any(".agents" in f["file"] for f in leads), f"{len(leads)} leads")
    gate = run([s / "scan_llm_code.py", SAMPLE, "--fail-on", "P0"])
    check("--fail-on P0 gate returns a non-zero exit when a P0 lead exists", gate.returncode == 1, f"exit {gate.returncode}")
    ex = json.loads((inst / "assets" / "review-example.json").read_text(encoding="utf-8"))
    out = Path(tmp) / "report"
    rr = run([s / "render_report.py", inst / "assets" / "review-example.json", "--out", out, "--name", "v"])
    check("report renderer writes .md, -summary.md and .html", rr.returncode == 0 and len(list(out.iterdir())) == 3)
    ex["verdict"]["decision"] = "SHIP"
    unsafe = Path(tmp) / "unsafe.json"
    unsafe.write_text(json.dumps(ex), encoding="utf-8")
    ru = run([s / "render_report.py", unsafe, "--out", out, "--name", "u"])
    check("validator refuses SHIP together with a Confirmed Critical finding", ru.returncode == 1 and "Critical" in (ru.stdout + ru.stderr))

failed = [n for n, ok, _ in results if not ok]
print(f"\n{len(results) - len(failed)} passed, {len(failed)} failed")
sys.exit(1 if failed else 0)
