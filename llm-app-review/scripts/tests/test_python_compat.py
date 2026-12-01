"""Guards the claim 'works on Python 3.8 or newer, standard library only'. A static check, so it also fails when run on a newer Python.
Run: python -B -m unittest discover -s scripts/tests"""
from __future__ import annotations

import ast
import sys
import unittest
from pathlib import Path

import _tmp  # noqa: F401

SCRIPTS = Path(__file__).resolve().parents[1]
STDLIB_NEW = {"tomllib", "zoneinfo"}  # tomllib is 3.11+; zoneinfo 3.9 is fine but needs tzdata on Windows


class CompatTests(unittest.TestCase):
    def files(self):
        return [p for p in SCRIPTS.glob("*.py")] + [p for p in (SCRIPTS / "tests").glob("*.py")]

    def test_no_calls_that_need_python_3_10_or_newer(self):
        problems = []
        for p in self.files():
            tree = ast.parse(p.read_text(encoding="utf-8"))
            for n in ast.walk(tree):
                if isinstance(n, ast.Call):
                    name = getattr(n.func, "attr", getattr(n.func, "id", ""))
                    kws = {k.arg for k in n.keywords}
                    if name in ("write_text", "read_text") and "newline" in kws:
                        problems.append(f"{p.name}:{n.lineno} Path.{name}(newline=) needs 3.10")
                    if name == "zip" and "strict" in kws:
                        problems.append(f"{p.name}:{n.lineno} zip(strict=) needs 3.10")
                    if name in ("removeprefix", "removesuffix", "lcm"):
                        problems.append(f"{p.name}:{n.lineno} {name}() needs 3.9")
                    if name == "cache" and getattr(getattr(n.func, "value", None), "id", "") == "functools":
                        problems.append(f"{p.name}:{n.lineno} functools.cache needs 3.9")
                    if name in ("aiter", "anext"):
                        problems.append(f"{p.name}:{n.lineno} {name}() needs 3.10")
                    if name == "bit_count":
                        problems.append(f"{p.name}:{n.lineno} int.bit_count() needs 3.10")
                if hasattr(ast, "Match") and isinstance(n, ast.Match):
                    problems.append(f"{p.name}:{n.lineno} match statement needs 3.10")
                if isinstance(n, ast.Import) and any(a.name.split(".")[0] in STDLIB_NEW for a in n.names):
                    problems.append(f"{p.name}:{n.lineno} imports a module newer than 3.9")
                if isinstance(n, ast.ImportFrom) and (n.module or "").split(".")[0] in STDLIB_NEW:
                    problems.append(f"{p.name}:{n.lineno} imports a module newer than 3.9")
        self.assertFalse(problems, problems)

    def test_scripts_use_only_the_standard_library(self):
        std = set(getattr(sys, "stdlib_module_names", set()))
        if not std:
            self.skipTest("needs Python 3.10+ to list the standard library")
        local = {p.stem for p in SCRIPTS.glob("*.py")} | {"_tmp"}
        bad = []
        for p in SCRIPTS.glob("*.py"):
            for n in ast.walk(ast.parse(p.read_text(encoding="utf-8"))):
                mods = [a.name for a in n.names] if isinstance(n, ast.Import) else [n.module or ""] if isinstance(n, ast.ImportFrom) and not n.level else []
                for m in mods:
                    top = m.split(".")[0]
                    if top and top not in std and top not in local and top != "__future__":
                        bad.append(f"{p.name}:{n.lineno} {top}")
        self.assertFalse(bad, bad)


if __name__ == "__main__":
    unittest.main()
