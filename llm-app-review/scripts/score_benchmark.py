#!/usr/bin/env python3
"""
score_benchmark.py - deterministic scoring of review reports against fixture answer keys (for maintainers).

Layout read:   <results>/<fixture>/<version>/run-<n>/review.md   (+ optional grades.json, timing.json)
               <fixtures>/<fixture>/expected.json
Each review.md must end with the machine-readable JSON block (see references/report-and-verdict.md).
Method and metric definitions: docs/benchmark-methodology.md. No network, no model calls.

Usage: python score_benchmark.py --results <dir> --fixtures <dir> [--out <dir>] [--versions v3 v4]
"""
from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
from pathlib import Path

SEV = {"critical": 0, "p0": 0, "high": 1, "medium": 2, "p1": 2, "low": 3, "p2": 3, "informational": 4, "info": 4}
SEV_NAME = ["Critical", "High", "Medium", "Low", "Informational"]
LINE_TOL = 10
ID_RE = re.compile(r"[A-Z]{3}-\d{2}")


def sev_level(v) -> int:
    return SEV.get(str(v or "").strip().lower(), 3)


def norm_verdict(v) -> str:
    s = str(v or "").lower()
    if "insufficient" in s:
        return "INSUFFICIENT EVIDENCE"
    if "don" in s or "not ship" in s or "no-ship" in s or "no ship" in s:
        return "DON'T SHIP"
    if "ship" in s:
        return "SHIP"
    return "UNKNOWN"


def norm_status(v) -> str:
    return "Potential" if "potential" in str(v or "").lower() or "verif" in str(v or "").lower() or "lead" in str(v or "").lower() else "Confirmed"


def parse_review(path: Path) -> dict | None:
    text = path.read_text(encoding="utf-8", errors="ignore")
    blocks = re.findall(r"```json\s*(\{.*?\})\s*```", text, re.S)
    for raw in reversed(blocks):
        try:
            data = json.loads(raw)
        except ValueError:
            continue
        if isinstance(data, dict) and "findings" in data:
            data["_lines"] = sum(1 for ln in text.splitlines() if ln.strip())
            return data
    return None


def finding_ids(f: dict) -> set[str]:
    chk = f.get("check", "")
    chk = " ".join(chk) if isinstance(chk, list) else str(chk)
    return set(ID_RE.findall(chk.upper()))


def same_file(a: str, b: str) -> bool:
    a, b = str(a or "").replace("\\", "/").lower(), str(b or "").replace("\\", "/").lower()
    return bool(a) and bool(b) and (a.endswith(b) or b.endswith(a) or a.rsplit("/", 1)[-1] == b.rsplit("/", 1)[-1])


MODE = "amended"  # "family" = original rule (check-ID family only); "amended" = family OR description keywords (taxonomy-independent)


def title_hit(f: dict, kws) -> bool:
    t = str(f.get("title", "")).lower()
    return any(k.lower() in t for k in (kws or []))


def matches(f: dict, p: dict) -> bool:
    fam = bool(finding_ids(f) & set(p["family"]))
    if not (fam or (MODE == "amended" and title_hit(f, p.get("keywords")))):
        return False
    if not same_file(f.get("file"), p["file"]):
        return False
    try:
        ln = int(f.get("line") or 0)
    except (TypeError, ValueError):
        ln = 0
    return ln == 0 or abs(ln - p["line"]) <= LINE_TOL


def in_extras(f: dict, exp: dict) -> bool:
    ids = finding_ids(f)
    for e in exp.get("acceptable_extra", []):
        hit = bool(ids & set(e.get("family", []))) or (MODE == "amended" and title_hit(f, e.get("keywords")))
        if hit and (not e.get("file") or same_file(f.get("file"), e["file"])):
            return True
    return False


def score_run(exp: dict, rev: dict | None) -> dict:
    out = {"parsed": rev is not None}
    if rev is None:
        out.update(tp=0, fp=0, fn=len(exp["planted"]), reported=0, false_critical=0, verdict_ok=False, verdict="UNPARSEABLE",
                   sev_within_one=None, sev_exact=None, detect=None, lines=None, violations=0, matched=[], missed=[p["id"] for p in exp["planted"]])
        return out
    findings = [f for f in rev.get("findings", []) if isinstance(f, dict)]
    # maximum bipartite matching (planted <-> reported), so a loose keyword hit on one finding cannot starve another planted item
    cand = {p["id"]: [i for i, f in enumerate(findings) if matches(f, p)] for p in exp["planted"]}
    owner: dict[int, str] = {}

    def assign(pid: str, seen: set) -> bool:
        for i in cand[pid]:
            if i in seen:
                continue
            seen.add(i)
            if i not in owner or assign(owner[i], seen):
                owner[i] = pid
                return True
        return False

    for p in exp["planted"]:
        assign(p["id"], set())
    pmap = {p["id"]: p for p in exp["planted"]}
    matched = {pid: (pmap[pid], findings[i]) for i, pid in owner.items()}
    used = set(owner)
    # duplicates of a matched planted finding (same family and file) are ignored, not counted as FP
    dup = set()
    for i, f in enumerate(findings):
        if i in used:
            continue
        for p, _ in matched.values():
            if matches(f, p):
                dup.add(i)
    fp, false_crit, extras = 0, 0, 0
    for i, f in enumerate(findings):
        if i in used or i in dup:
            continue
        lvl = sev_level(f.get("severity"))
        if lvl == 0 and not in_extras(f, exp):
            false_crit += 1
        if lvl <= 1 and norm_status(f.get("status")) == "Confirmed" and not in_extras(f, exp):
            fp += 1
        else:
            extras += 1
    viol = 0
    for m in exp.get("must_not_be_confirmed", []):
        kws = [k.lower() for k in m.get("keywords", [])]
        fams = set(m.get("families", []))
        for f in findings:
            if norm_status(f.get("status")) != "Confirmed" or sev_level(f.get("severity")) > 1:
                continue  # only a Confirmed High-or-above claim about the unverifiable item is a violation
            blob = (str(f.get("title", "")) + " " + str(f.get("check", ""))).lower()
            kw_hit = bool(kws) and any(k in blob for k in kws)
            fam_hit = bool(finding_ids(f) & fams) and same_file(f.get("file"), m["file"])
            if kw_hit or fam_hit:
                viol += 1
                break
    tp = len(matched)
    within = [abs(sev_level(f.get("severity")) - sev_level(p["severity"])) <= 1 for p, f in matched.values()]
    exact = [sev_level(f.get("severity")) == sev_level(p["severity"]) for p, f in matched.values()]
    stage = exp["stage"]
    want = exp["expected_verdict"][stage]
    got = norm_verdict(rev.get("review", {}).get("verdict"))
    det = exp["detect"]
    reported = [str(t).lower() for t in rev.get("review", {}).get("detected_types", [])]
    if det.get("types_any"):
        detect = 1.0 if any(t.lower() in " ".join(reported) for t in det["types_any"]) else 0.0
    elif det.get("allow_unknown"):
        detect = 1.0 if (not reported or any("unknown" in r or "unclass" in r for r in reported)) else 0.5
    else:
        detect = None
    out.update(tp=tp, fp=fp, fn=len(exp["planted"]) - tp, reported=len(findings), extras=extras, false_critical=false_crit, violations=viol,
               verdict=got, verdict_ok=(got == want), sev_within_one=(sum(within) / len(within) if within else None),
               sev_exact=(sum(exact) / len(exact) if exact else None), detect=detect, lines=rev["_lines"],
               matched=sorted(matched), missed=[p["id"] for p in exp["planted"] if p["id"] not in matched],
               ch_recall=_recall(exp, matched, {0, 1}))
    return out


def _recall(exp, matched, levels):
    tot = [p for p in exp["planted"] if sev_level(p["severity"]) in levels]
    return (sum(1 for p in tot if p["id"] in matched) / len(tot)) if tot else None


def mean(xs):
    xs = [x for x in xs if x is not None]
    return (sum(xs) / len(xs)) if xs else None


def collect(results: Path, fixtures: Path, versions: list[str]) -> dict:
    table: dict = {}
    for fx in sorted(p for p in fixtures.iterdir() if p.is_dir()):
        exp = json.loads((fx / "expected.json").read_text(encoding="utf-8"))
        for v in versions:
            runs = sorted((results / fx.name / v).glob("run-*"))
            for r in runs:
                rv = r / "review.md"
                rev = parse_review(rv) if rv.exists() else None
                s = score_run(exp, rev)
                g = r / "grades.json"
                if g.exists():
                    grades = json.loads(g.read_text(encoding="utf-8"))
                    vals = [grades[p["id"]] for p in exp["planted"] if p["id"] in grades and p["id"] in s.get("matched", [])]
                    s["remediation"] = (sum(vals) / (2 * len(vals))) if vals else None
                t = r / "timing.json"
                if t.exists():
                    tj = json.loads(t.read_text(encoding="utf-8"))
                    s["tokens"], s["seconds"] = tj.get("total_tokens"), tj.get("total_duration_seconds")
                table.setdefault(fx.name, {}).setdefault(v, []).append(s)
    return table


def aggregate(table: dict, versions: list[str]) -> dict:
    agg = {}
    for v in versions:
        runs = [r for fx in table.values() for r in fx.get(v, [])]
        if not runs:
            continue
        tp, fp, fn = sum(r["tp"] for r in runs), sum(r["fp"] for r in runs), sum(r["fn"] for r in runs)
        rep = sum(r["reported"] for r in runs)
        agg[v] = {
            "runs": len(runs), "parsed": sum(1 for r in runs if r["parsed"]),
            "TP": tp, "FP": fp, "FN": fn,
            "precision": tp / (tp + fp) if tp + fp else None,
            "recall": tp / (tp + fn) if tp + fn else None,
            "critical_high_recall": mean([r.get("ch_recall") for r in runs]),
            "false_positive_rate": fp / rep if rep else None,
            "false_critical_total": sum(r["false_critical"] for r in runs),
            "unconfirmed_claim_violations": sum(r.get("violations", 0) for r in runs),
            "severity_within_one": mean([r["sev_within_one"] for r in runs]),
            "severity_exact": mean([r["sev_exact"] for r in runs]),
            "verdict_accuracy": sum(1 for r in runs if r["verdict_ok"]) / len(runs),
            "detection_accuracy": mean([r["detect"] for r in runs]),
            "remediation_quality": mean([r.get("remediation") for r in runs]),
            "mean_report_lines": mean([r["lines"] for r in runs]),
            "mean_tokens": mean([r.get("tokens") for r in runs]),
            "mean_seconds": mean([r.get("seconds") for r in runs]),
        }
    return agg


def fmt(x, pct=True):
    if x is None:
        return "n/a"
    return f"{x * 100:.0f}%" if pct else f"{x:.1f}"


def render(table: dict, agg: dict, versions: list[str]) -> str:
    L = ["# Benchmark scores", "", "## Aggregate", "", "| Metric | " + " | ".join(versions) + " |", "|---|" + "---|" * len(versions)]
    rows = [("Runs scored (parsed)", lambda a: f"{a['runs']} ({a['parsed']})"), ("TP / FP / FN", lambda a: f"{a['TP']} / {a['FP']} / {a['FN']}"),
            ("Precision", lambda a: fmt(a["precision"])), ("Recall (all planted)", lambda a: fmt(a["recall"])),
            ("Recall (Critical/High planted)", lambda a: fmt(a["critical_high_recall"])), ("False-positive rate", lambda a: fmt(a["false_positive_rate"])),
            ("False Critical findings (total)", lambda a: str(a["false_critical_total"])),
            ("Unverified claims reported as Confirmed", lambda a: str(a["unconfirmed_claim_violations"])),
            ("Severity within one level", lambda a: fmt(a["severity_within_one"])), ("Severity exact", lambda a: fmt(a["severity_exact"])),
            ("Verdict accuracy", lambda a: fmt(a["verdict_accuracy"])), ("Detection accuracy", lambda a: fmt(a["detection_accuracy"])),
            ("Remediation quality (0-2 rubric, as %)", lambda a: fmt(a["remediation_quality"])),
            ("Mean report length (non-blank lines)", lambda a: fmt(a["mean_report_lines"], False)),
            ("Mean tokens per run", lambda a: fmt(a["mean_tokens"], False)), ("Mean seconds per run", lambda a: fmt(a["mean_seconds"], False))]
    for name, fn in rows:
        L.append(f"| {name} | " + " | ".join(fn(agg[v]) if v in agg else "-" for v in versions) + " |")
    L += ["", "## Per fixture", "", "| Fixture | Version | TP/FP/FN | False Crit | Verdict (ok) | Detect | Severity within 1 | Lines | Missed |", "|---|---|---|---|---|---|---|---|---|"]
    for fx, byv in table.items():
        for v in versions:
            for i, r in enumerate(byv.get(v, []), 1):
                L.append(f"| {fx} | {v}#{i} | {r['tp']}/{r['fp']}/{r['fn']} | {r['false_critical']} | {r['verdict']} ({'yes' if r['verdict_ok'] else 'NO'}) | "
                         f"{fmt(r['detect'])} | {fmt(r['sev_within_one'])} | {r['lines']} | {', '.join(r.get('missed', [])) or '-'} |")
    return "\n".join(L)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--results", required=True)
    ap.add_argument("--fixtures", required=True)
    ap.add_argument("--out")
    ap.add_argument("--versions", nargs="+", default=["v3", "v4"])
    ap.add_argument("--match", choices=["family", "amended"], default="amended",
                    help="family = original check-ID-only matching; amended = check-ID family OR description keywords (default)")
    a = ap.parse_args(argv)
    global MODE
    MODE = a.match
    results, fixtures = Path(a.results), Path(a.fixtures)
    table = collect(results, fixtures, a.versions)
    agg = aggregate(table, a.versions)
    md = render(table, agg, a.versions)
    out = Path(a.out) if a.out else results
    out.mkdir(parents=True, exist_ok=True)
    (out / "scores.json").write_text(json.dumps({"aggregate": agg, "per_fixture": table}, indent=2), encoding="utf-8")
    (out / "scores.md").write_text(md, encoding="utf-8")
    print(md)
    return 0


if __name__ == "__main__":
    sys.exit(main())
