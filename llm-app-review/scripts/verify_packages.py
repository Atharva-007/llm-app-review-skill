#!/usr/bin/env python3
"""
verify_packages.py - OPTIONAL external verification that declared dependencies exist in public registries.

Safety: this is the only tool in the skill that can use the network, and it is OFF by default.
Without --network it only prints the list of package names it WOULD look up and exits (no request is made).
With --network it sends package names only - never source code, paths or project names - to:
  PyPI (https://pypi.org/pypi/<name>/json), npm (https://registry.npmjs.org/<name>),
  Maven Central (https://search.maven.org/solrsearch/select?q=a:<artifactId>).
It never installs, imports or executes anything from the project.

Result meaning: found = the name exists in the registry; not-found = no such name (could be a hallucinated package,
a private package, or a typo - the reviewer decides); error = lookup failed (UNVERIFIED). A name that is found still
needs a human check that it is the intended package (typosquats exist).

Usage: python verify_packages.py <path> [--network] [--max 60] [--format json|md]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

SKIP = {".git", "node_modules", ".venv", "venv", "__pycache__", "dist", "build", "target", ".claude", ".cursor", ".vscode"}


def declared(root: Path) -> dict[str, set[str]]:
    out: dict[str, set[str]] = {"pypi": set(), "npm": set(), "maven": set()}
    base = root if root.is_dir() else root.parent
    files = [root] if root.is_file() else [p for p in root.rglob("*") if p.is_file() and not any(s in SKIP for s in p.relative_to(base).parts[:-1])]
    for p in files:
        try:
            if p.stat().st_size > 1_000_000:
                continue
            text = p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        n = p.name
        if n.startswith("requirements") and n.endswith((".txt", ".in")):
            for line in text.splitlines():
                m = re.match(r"^\s*([A-Za-z0-9][A-Za-z0-9_.\-]*)", line.split("#")[0])
                if m and not line.strip().startswith("-"):
                    out["pypi"].add(m.group(1).lower())
        elif n == "pyproject.toml":
            for blk in re.findall(r"dependencies\s*=\s*\[(.*?)\n\s*\]", text, re.S):
                out["pypi"] |= {d.lower() for d in re.findall(r"[\"']\s*([A-Za-z0-9][A-Za-z0-9_.\-]*)", blk)}
        elif n == "package.json":
            try:
                data = json.loads(text)
            except ValueError:
                continue
            for sect in ("dependencies", "devDependencies", "peerDependencies"):
                out["npm"] |= set((data.get(sect) or {}).keys())
        elif n == "pom.xml":
            out["maven"] |= set(re.findall(r"<artifactId>([^<$]+)</artifactId>", text))
    return out


def http_json(url: str, timeout: float = 10.0):
    req = urllib.request.Request(url, headers={"User-Agent": "llm-app-review-verify/1"})
    with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 - fixed https registry hosts only
        return r.status, json.loads(r.read().decode("utf-8", "ignore"))


def check(eco: str, name: str, fetch=http_json) -> dict:
    urls = {"pypi": f"https://pypi.org/pypi/{urllib.parse.quote(name)}/json",
            "npm": f"https://registry.npmjs.org/{urllib.parse.quote(name, safe='@')}",
            "maven": f"https://search.maven.org/solrsearch/select?q=a:{urllib.parse.quote(name)}&rows=1&wt=json"}
    try:
        status, data = fetch(urls[eco])
    except urllib.error.HTTPError as e:
        return {"ecosystem": eco, "name": name, "result": "not-found" if e.code == 404 else "error", "detail": f"HTTP {e.code}"}
    except Exception as e:  # network down, DNS, timeout, bad JSON
        return {"ecosystem": eco, "name": name, "result": "error", "detail": type(e).__name__}
    if eco == "maven":
        found = bool((data.get("response") or {}).get("numFound"))
        return {"ecosystem": eco, "name": name, "result": "found" if found else "not-found", "detail": ""}
    first = ""
    if eco == "pypi":
        times = [u["upload_time"] for fl in (data.get("releases") or {}).values() for u in fl if u.get("upload_time")]
        first = min(times)[:10] if times else ""
    elif eco == "npm":
        first = ((data.get("time") or {}).get("created") or "")[:10]
    return {"ecosystem": eco, "name": name, "result": "found", "detail": f"first release {first}" if first else ""}


def main(argv=None, fetch=http_json) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("path")
    ap.add_argument("--network", action="store_true", help="actually query public registries (package names only)")
    ap.add_argument("--max", type=int, default=60)
    ap.add_argument("--format", choices=["json", "md"], default="md")
    a = ap.parse_args(argv)
    root = Path(a.path).resolve()
    if not root.exists():
        print(f"path not found: {root}", file=sys.stderr)
        return 2
    names = declared(root)
    todo = [(e, n) for e, ns in names.items() for n in sorted(ns)][: a.max]
    if not a.network:
        msg = {"network": False, "would_query": [{"ecosystem": e, "name": n} for e, n in todo],
               "note": "No request was made. Re-run with --network to verify these names (package names only are sent)."}
        print(json.dumps(msg, indent=2) if a.format == "json" else
              "# Package verification (offline)\nNo request was made. Names that would be looked up (names only):\n"
              + "\n".join(f"- {e}: {n}" for e, n in todo) + "\n\nRe-run with --network to verify.")
        return 0
    results = [check(e, n, fetch) for e, n in todo]
    if a.format == "json":
        print(json.dumps({"network": True, "results": results}, indent=2))
    else:
        print("# Package verification\n| Ecosystem | Name | Result | Detail |\n|---|---|---|---|")
        for r in results:
            print(f"| {r['ecosystem']} | {r['name']} | {r['result']} | {r['detail']} |")
        print("\nfound = exists in the registry (still confirm it is the intended package); not-found = hallucinated, private or mistyped - "
              "decide in context; error = UNVERIFIED.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
