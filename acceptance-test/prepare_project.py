"""Copy the skill into the sample project so it can be opened in Antigravity or Claude Code. Standard library only.
Run from anywhere:  python acceptance-test/prepare_project.py"""
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
dest = ROOT / "acceptance-test" / "project" / ".agents" / "skills" / "llm-app-review"
if dest.exists():
    shutil.rmtree(dest)
shutil.copytree(ROOT / "llm-app-review", dest, ignore=shutil.ignore_patterns("evals", "__pycache__", "*.pyc"))
print(f"Installed the skill into {dest}")
print("Now open the folder acceptance-test/project in Antigravity and follow acceptance-test/ACCEPTANCE-TEST.md")
