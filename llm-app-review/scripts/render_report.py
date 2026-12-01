#!/usr/bin/env python3
"""
render_report.py - validate a structured review (review.json) and render it as a consistent Markdown report and a
self-contained local HTML page. Static and offline: no network, nothing executed from the reviewed project.

Why: reports written by hand vary in layout and drift from their machine-readable block. The reviewer writes the facts once
(review.json, schema in references/report-schema.md); this script checks the rules and produces the same structure every time.

Usage:
  python render_report.py review.json --out <dir> [--name <base>] [--format md|html|both] [--strict]
  python render_report.py review.json --validate-only
Exit code: 0 = valid (warnings allowed unless --strict), 1 = validation errors, 2 = bad arguments / unreadable input.
"""
from __future__ import annotations

import argparse
import html as _html
import json
import re
import sys
from pathlib import Path

SEVERITIES = ["Critical", "High", "Medium", "Low", "Informational"]
STATUSES = ["Confirmed", "Potential", "Missing information", "Recommendation", "Accepted risk"]
VERDICTS = ["SHIP", "DON'T SHIP", "INSUFFICIENT EVIDENCE"]
STAGES = ["prototype", "pilot", "production"]
DEPTHS = ["quick", "standard", "deep"]
READINESS_STATUS = ["pass", "warn", "fail", "unknown"]
SECRET_PATTERNS = [re.compile(p) for p in (
    r"sk-ant-[A-Za-z0-9_\-]{20,}", r"\bsk-(?!ant-)(?:proj-)?[A-Za-z0-9_\-]{32,}", r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b",
    r"-----BEGIN (?:RSA |EC |OPENSSH |)PRIVATE KEY-----", r"\bAIza[0-9A-Za-z_\-]{35}\b")]


# ----------------------------------------------------------------------------------------------- helpers

def _write_text(path, text):
    """Write UTF-8 text with LF line endings. (Path.write_text(newline=...) needs Python 3.10; this works on 3.8+.)"""
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def as_list(v) -> list:
    if v is None or v == "":
        return []
    return v if isinstance(v, list) else [v]


def sev_rank(s: str) -> int:
    return SEVERITIES.index(s) if s in SEVERITIES else len(SEVERITIES)


def natural(s) -> list:
    """Sort key so F2 comes before F10 (plain string order puts F10, F11 before F9)."""
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", str(s))]


def order_key(f: dict) -> tuple:
    return (sev_rank(f.get("severity")), natural(f.get("id", "")))


def tidy(s) -> str:
    """Trim trailing punctuation so joined sentences do not end up with '..' or '.;'."""
    return str(s).strip().rstrip(".;, ")


def loc(f: dict) -> str:
    file, line = f.get("file") or "", f.get("line")
    if not file:
        return "-"
    return f"{file}:{line}" if line else file


def checks(f: dict) -> str:
    return ", ".join(str(c) for c in as_list(f.get("check"))) or "-"


def walk_strings(o):
    if isinstance(o, str):
        yield o
    elif isinstance(o, dict):
        for v in o.values():
            yield from walk_strings(v)
    elif isinstance(o, list):
        for v in o:
            yield from walk_strings(v)


def counts(findings: list) -> dict:
    out = {s: {"Confirmed": 0, "Potential": 0, "Other": 0} for s in SEVERITIES}
    for f in findings:
        s = f.get("severity")
        if s in out:
            out[s]["Confirmed" if f.get("status") == "Confirmed" else "Potential" if f.get("status") == "Potential" else "Other"] += 1
    return out


# ----------------------------------------------------------------------------------------------- validation
def known_check_ids() -> set[str]:
    """Check IDs from references/checks-index.md (empty set when the index is not next to the script, e.g. a lone copy)."""
    idx = Path(__file__).resolve().parent.parent / "references" / "checks-index.md"
    try:
        return set(re.findall(r"^\|\s*([A-Z]{3}-\d{2})\s*\|", idx.read_text(encoding="utf-8"), re.M))
    except OSError:
        return set()


def validate(d: dict) -> tuple[list[str], list[str]]:
    err, warn = [], []
    if not isinstance(d, dict):
        return ["top level must be a JSON object"], []
    for k in ("meta", "verdict", "findings"):
        if k not in d:
            err.append(f"missing top-level key '{k}'")
    if err:
        return err, warn
    meta, ver, findings = d["meta"], d["verdict"], d["findings"]
    for k in ("title", "date", "scope", "stage", "depth"):
        if not meta.get(k):
            err.append(f"meta.{k} is required")
    if meta.get("stage") and str(meta["stage"]).lower() not in STAGES:
        err.append(f"meta.stage must be one of {STAGES}")
    if meta.get("depth") and str(meta["depth"]).lower() not in DEPTHS:
        err.append(f"meta.depth must be one of {DEPTHS}")
    if not as_list(meta.get("stage_evidence")):
        warn.append("meta.stage_evidence is empty: say which evidence (exposure, data, credentials, intended use) set the stage")
    if ver.get("decision") not in VERDICTS:
        err.append(f"verdict.decision must be one of {VERDICTS}")
    if not str(ver.get("summary", "")).strip():
        err.append("verdict.summary is required")
    elif len(str(ver["summary"]).split()) > 120:
        warn.append("verdict.summary is over 120 words; keep the executive summary short")
    if not isinstance(findings, list):
        return err + ["findings must be a list"], warn
    ids = set()
    for i, f in enumerate(findings):
        tag = f"findings[{i}] ({f.get('id', '?')})"
        for k in ("id", "title", "severity", "status"):
            if not f.get(k):
                err.append(f"{tag}: '{k}' is required")
        fid = f.get("id")
        if fid in ids:
            err.append(f"{tag}: duplicate id")
        ids.add(fid)
        if f.get("severity") and f["severity"] not in SEVERITIES:
            err.append(f"{tag}: severity '{f['severity']}' must be one of {SEVERITIES}")
        if f.get("status") and f["status"] not in STATUSES:
            err.append(f"{tag}: status '{f['status']}' must be one of {STATUSES}")
        if f.get("line") not in (None, "") and not isinstance(f.get("line"), int):
            err.append(f"{tag}: line must be an integer")
        if f.get("status") == "Confirmed":
            if not f.get("file") or f.get("file") == "(repo)" and f.get("severity") in ("Critical", "High"):
                err.append(f"{tag}: a Confirmed {f.get('severity')} finding needs a file (and line)")
            if not as_list(f.get("evidence")):
                err.append(f"{tag}: a Confirmed finding needs evidence (what the code does)")
        if f.get("status") == "Potential" and not str(f.get("to_verify", "")).strip():
            err.append(f"{tag}: a Potential finding needs 'to_verify' (what would prove or refute it)")
        if f.get("severity") in ("Critical", "High") and not str(f.get("remediation", "")).strip():
            err.append(f"{tag}: Critical/High findings need a remediation")
        elif f.get("severity") == "Medium" and not str(f.get("remediation", "")).strip():
            warn.append(f"{tag}: Medium finding without a remediation")
        for fld in ("file",):
            if re.match(r"^[A-Za-z]:[\\/]|^/", str(f.get(fld) or "")):
                warn.append(f"{tag}: use a repository-relative path, not an absolute one")
    conf = [f for f in findings if f.get("status") == "Confirmed"]
    conf_crit = [f for f in conf if f.get("severity") == "Critical"]
    conf_high = [f for f in conf if f.get("severity") == "High"]
    stage = str(meta.get("stage", "")).lower()
    dec = ver.get("decision")
    if dec == "SHIP":
        if conf_crit:
            err.append(f"verdict SHIP is not allowed with a Confirmed Critical finding ({', '.join(f['id'] for f in conf_crit)}); a Critical can never be waived")
        if conf_high and stage in ("pilot", "production") and not as_list(ver.get("exceptions")):
            err.append("verdict SHIP with a Confirmed High finding at pilot/production needs a recorded exception (verdict.exceptions: finding, owner, expires)")
        if conf_high and stage == "prototype" and not str(ver.get("prototype_basis", "")).strip():
            warn.append("SHIP with a Confirmed High at prototype: explain in verdict.prototype_basis why exposure, data, credentials and intended use allow it")
    if dec == "DON'T SHIP":
        blockers = as_list(ver.get("blockers"))
        if not blockers:
            err.append("verdict DON'T SHIP must list its blockers (verdict.blockers: finding ids)")
        for b in blockers:
            if b not in ids:
                err.append(f"verdict.blockers references unknown finding '{b}'")
        if not conf_crit and not conf_high and not blockers:
            warn.append("DON'T SHIP without any Confirmed Critical/High finding")
    if dec == "INSUFFICIENT EVIDENCE" and not as_list(ver.get("missing_evidence")):
        err.append("verdict INSUFFICIENT EVIDENCE must list verdict.missing_evidence")
    if dec == "SHIP" and conf_crit == [] and any(f.get("severity") == "Critical" and f.get("status") == "Potential" for f in findings):
        warn.append("SHIP while a Potential Critical is unresolved: state why verification is not required before release")
    known = known_check_ids()
    for f in findings:
        for cid in as_list(f.get("check")):
            if known and re.fullmatch(r"[A-Z]{3}-\d{2}", str(cid)) and cid not in known:
                warn.append(f"{f.get('id', '?')}: check ID '{cid}' is not in references/checks-index.md (typo?)")
        if f.get("severity") in ("Critical", "High") and re.search(r"\.(md|rst|txt|adoc)$", str(f.get("file") or ""), re.I):
            warn.append(f"{f.get('id', '?')}: a {f['severity']} finding is anchored to a documentation file ({f.get('file')}); "
                        "point 'file' at the code that makes it exploitable and cite the document in evidence")
    for u in as_list((d.get("detection") or {}).get("unknown")):
        if re.match(r"(?i)\s*(whether|if|is|are|does|do)\b", str(u)) or str(u).strip().endswith("?"):
            warn.append(f"detection.unknown entry '{str(u)[:60]}' reads like an open question; unknown means an unclassified component. Put open questions in detection.not_verified")
    for f in findings:  # verbosity nudges: a report people read is short
        if len(as_list(f.get("evidence"))) > 5:
            warn.append(f"{f.get('id', '?')}: more than 5 evidence items; keep the 2-4 that prove the point")
    if len(as_list(meta.get("stage_evidence"))) > 4:
        warn.append("meta.stage_evidence has more than 4 items; keep the deciding ones (exposure, data, credentials, intended use)")
    for a in as_list(d.get("ai_review")):
        if isinstance(a, dict) and sum(len(as_list(a.get(k))) for k in ("solid", "risks", "notes")) > 6:
            warn.append(f"ai_review '{a.get('area', '?')}' has more than 6 bullets; summarise")
    for k in ("reviewed", "not_reviewed", "assumptions"):
        if len(as_list(meta.get(k))) > 8:
            warn.append(f"meta.{k} has more than 8 items; group them")
    sc = d.get("scanner")
    if isinstance(sc, dict) and all(isinstance(sc.get(k), int) for k in ("reported", "confirmed", "dismissed")) and sc["reported"] != sc["confirmed"] + sc["dismissed"]:
        warn.append(f"scanner counts do not add up: reported {sc['reported']} != confirmed {sc['confirmed']} + dismissed {sc['dismissed']}")
    crit_ids = {f["id"] for f in findings if f.get("severity") == "Critical" and f.get("status") == "Confirmed" and f.get("id")}
    for debt in as_list(d.get("debt")):
        if isinstance(debt, dict) and debt.get("finding") in crit_ids:
            err.append(f"debt entry '{debt.get('id', '?')}' records Confirmed Critical {debt.get('finding')} as accepted debt; Critical findings are never accepted")
    for s in walk_strings(d):
        for rx in SECRET_PATTERNS:
            if rx.search(s):
                err.append("a secret-looking value appears in the report text; remove it (describe type and location only)")
                return err, warn
    return err, warn


# ----------------------------------------------------------------------------------------------- markdown
def md_cell(s) -> str:
    return str(s if s not in (None, "") else "-").replace("|", "\\|").replace("\n", " ")


def finding_md(f: dict) -> str:
    L = [f"### {f['id']} - {f['severity']} - {f['status']}: {f['title']}", ""]
    bits = [f"`{loc(f)}`", f"Check {checks(f)}"] + ([f"Component {f['component']}"] if f.get("component") else []) + ([f"Effort {f['effort']}"] if f.get("effort") else [])
    L.append(" | ".join(bits))
    L.append("")
    ev = as_list(f.get("evidence"))
    if ev:
        L.append("- **Evidence:**")
        L += [f"  - {e}" for e in ev]
    for key, label in (("path", "Path traced"), ("impact", "Impact"), ("remediation", "Fix"), ("proper_fix", "Proper fix"),
                       ("to_verify", "To verify"), ("assumptions", "Assumptions")):
        v = f.get(key)
        if v:
            L.append(f"- **{label}:** " + (v if isinstance(v, str) else "; ".join(map(str, v))))
    return "\n".join(L).rstrip() + "\n"


def finding_compact_md(f: dict) -> str:
    """Low and Informational findings as one bullet so the report stays scannable; the HTML page keeps the full detail."""
    ev = "; ".join(tidy(x) for x in as_list(f.get("evidence")))
    fix = tidy(f.get("remediation") or "")
    verify = tidy(f.get("to_verify") or "")
    parts = [f"- **{f['id']}** ({f['severity']}, {f['status']}) {tidy(f['title'])} (`{loc(f)}`, {checks(f)})."]
    if ev:
        parts.append(f"Evidence: {ev}.")
    if fix:
        parts.append(f"Fix: {fix}.")
    if verify:
        parts.append(f"To verify: {verify}.")
    return " ".join(parts)


def render_md(d: dict) -> str:
    meta, ver, findings = d["meta"], d["verdict"], d["findings"]
    fs = sorted(findings, key=order_key)
    by_id = {f["id"]: f for f in findings}
    c = counts(findings)
    L = [f"# {meta['title']}", ""]
    L.append(f"| Date | Scope | Stage | Depth | Reviewer |\n|---|---|---|---|---|\n| {md_cell(meta['date'])} | {md_cell(meta['scope'])} | {md_cell(meta['stage'])} | {md_cell(meta['depth'])} | {md_cell(meta.get('reviewer', 'Claude'))} |")
    L += ["", "## 1. Executive summary", "", f"> **Verdict: {ver['decision']}**", ">", f"> {str(ver['summary']).strip()}", ""]
    ev = as_list(meta.get("stage_evidence"))
    if ev:
        L.append("**Stage set by:** " + "; ".join(tidy(x) for x in ev))
        L.append("")
    blockers = [by_id[b] for b in as_list(ver.get("blockers")) if b in by_id]
    if blockers:
        L += ["**Release blockers**", ""]
        L += [f"1. **{f['id']}** ({f['severity']}, {f['status']}): {f['title']} (`{loc(f)}`)" if i == 0 else f"{i + 1}. **{f['id']}** ({f['severity']}, {f['status']}): {f['title']} (`{loc(f)}`)" for i, f in enumerate(blockers)]
        L.append("")
    for key, label in (("missing_evidence", "Missing evidence"), ("what_would_change", "What would change this verdict"), ("residual_risks", "Residual risks"), ("exceptions", "Recorded exceptions")):
        items = as_list(ver.get(key))
        if items:
            L += [f"**{label}**", ""] + [f"- {(json.dumps(i) if isinstance(i, dict) else i)}" for i in items] + [""]
    L += ["**Findings by severity**", "", "| Severity | Confirmed | Potential | Other |", "|---|---|---|---|"]
    L += [f"| {s} | {c[s]['Confirmed']} | {c[s]['Potential']} | {c[s]['Other']} |" for s in SEVERITIES]
    L += ["", "**Findings at a glance**", "", "| ID | Severity | Status | Finding | Location | Check | Effort |", "|---|---|---|---|---|---|---|"]
    L += [f"| {f['id']} | {f['severity']} | {f['status']} | {md_cell(f['title'])} | `{loc(f)}` | {md_cell(checks(f))} | {md_cell(f.get('effort'))} |" for f in fs]
    det = d.get("detection") or {}
    if det:
        L += ["", "## 2. Project detection", ""]
        if det.get("summary"):
            L += [str(det["summary"]), ""]
        comps = as_list(det.get("components"))
        if comps:
            L += ["| Component | Type | Stack | Evidence |", "|---|---|---|---|"]
            L += [f"| {md_cell(x.get('root'))} | {md_cell(x.get('type'))} | {md_cell(x.get('stack'))} | {md_cell(x.get('evidence'))} |" for x in comps if isinstance(x, dict)]
            L.append("")
        for key, label in (("models", "Models and AI services"), ("data", "Data sources and storage"), ("integrations", "External integrations"), ("deployment", "Deployment"),
                           ("references", "Review references applied"), ("unknown", "Unknown or unclassified components"), ("not_verified", "Could not verify")):
            items = as_list(det.get(key))
            if items:
                L.append(f"- **{label}:** " + "; ".join(map(str, items)))
        L.append("")
    L += ["## 3. Review scope and limits", ""]
    for key, label in (("reviewed", "Reviewed"), ("not_reviewed", "Not reviewed or not accessible"), ("assumptions", "Assumptions")):
        items = as_list(meta.get(key))
        if items:
            L += [f"**{label}**", ""] + [f"- {i}" for i in items] + [""]
    top = [f for f in fs if f["severity"] in ("Critical", "High")]
    mid = [f for f in fs if f["severity"] == "Medium"]
    minor = [f for f in fs if f["severity"] in ("Low", "Informational")]
    if top:
        L += ["## 4. Critical and High findings", ""] + [finding_md(f) for f in top]
    if mid or minor:
        L += ["## 5. Other findings", ""] + [finding_md(f) for f in mid]
        if minor:
            L += ["**Low and informational**", ""] + [finding_compact_md(f) for f in minor] + [""]
    ai = as_list(d.get("ai_review"))
    if ai:
        L += ["## 6. AI-specific review", ""]
        for a in ai:
            L.append(f"**{a.get('area', '')}**")
            for key, label in (("solid", "Solid"), ("risks", "Risks"), ("notes", "Notes")):
                for it in as_list(a.get(key)):
                    L.append(f"- {label}: {it}")
            L.append("")
    t = d.get("testing") or {}
    if t:
        L += ["## 7. Testing and validation", ""]
        for key, label in (("existing", "Existing tests"), ("run", "Run in this review"), ("not_tested", "Not tested"), ("recommended", "Recommended runtime tests")):
            v = t.get(key)
            if v:
                L.append(f"- **{label}:** " + (v if isinstance(v, str) else "; ".join(map(str, v))))
        L.append("")
    r = d.get("readiness") or {}
    if r:
        L += ["## 8. Production readiness", "", "| Area | Status | Note |", "|---|---|---|"]
        L += [f"| {k.capitalize()} | {str(v.get('status', 'unknown')).upper() if isinstance(v, dict) else str(v).upper()} | {md_cell(v.get('note') if isinstance(v, dict) else '')} |" for k, v in r.items()]
        L.append("")
    plan = as_list(d.get("remediation_plan"))
    if plan:
        L += ["## 9. Remediation priorities", "", "| # | Fixes | Action | Effort |", "|---|---|---|---|"]
        for i, p in enumerate(plan, 1):
            L.append(f"| {p.get('order', i)} | {md_cell(', '.join(map(str, as_list(p.get('findings')))))} | {md_cell(p.get('action'))} | {md_cell(p.get('effort'))} |")
        L.append("")
    L += ["## 10. Final verdict", "", f"**{ver['decision']}** (stage: {meta['stage']}). {str(ver['summary']).strip()}", ""]
    sc = d.get("scanner")
    if sc:
        L += ["## Scanner leads", "", f"Reported {sc.get('reported', '?')}, confirmed {sc.get('confirmed', '?')}, dismissed {sc.get('dismissed', '?')}." + (f" {sc['notes']}" if sc.get("notes") else ""), ""]
    solid = as_list(d.get("solid"))
    if solid:
        L += ["## What is solid", ""] + [f"- {s}" for s in solid] + [""]
    debt = as_list(d.get("debt"))
    if debt:
        L += ["## Debt register entries (accepted items only; never Critical)", "", "| ID | Title | Check | Risk if it bites | Interim mitigation | Repay when | Owner | Review by |", "|---|---|---|---|---|---|---|---|"]
        L += [f"| {md_cell(x.get('id'))} | {md_cell(x.get('title'))} | {md_cell(x.get('check'))} | {md_cell(x.get('risk'))} | {md_cell(x.get('mitigation'))} | {md_cell(x.get('repay_when'))} | {md_cell(x.get('owner'))} | {md_cell(x.get('review_by'))} |" for x in debt]
        L.append("")
    machine = {"review": {"verdict": ver["decision"], "stage": str(meta["stage"]).lower(), "detected_types": as_list(d.get("detected_types")) or [str(x.get("type")) for x in as_list((d.get("detection") or {}).get("components")) if isinstance(x, dict) and x.get("type")]},
               "findings": [{"id": f["id"], "check": checks(f) if checks(f) != "-" else "", "severity": f["severity"], "status": "Confirmed" if f["status"] == "Confirmed" else "Potential" if f["status"] == "Potential" else f["status"],
                             "file": f.get("file", ""), "line": f.get("line") or 0, "title": f["title"]} for f in fs]}
    body_json = '{"review": ' + json.dumps(machine["review"], ensure_ascii=False) + ', "findings": [\n' + ",\n".join(json.dumps(x, ensure_ascii=False) for x in machine["findings"]) + "\n]}"
    L += ["## Findings (machine-readable, generated from the same data)", "", "```json", body_json, "```", ""]
    return "\n".join(L)


def render_summary_md(d: dict, full_name: str) -> str:
    """One-page summary: verdict, blockers, counts, at-a-glance table, fix order. The full report holds the detail."""
    meta, ver, findings = d["meta"], d["verdict"], d["findings"]
    fs = sorted(findings, key=order_key)
    by_id = {f["id"]: f for f in findings}
    c = counts(findings)
    L = [f"# {meta['title']} - summary", "", f"{meta['date']} | scope: {meta['scope']} | stage: {meta['stage']} | depth: {meta['depth']}", "",
         f"> **Verdict: {ver['decision']}**", ">", f"> {str(ver['summary']).strip()}", ""]
    blockers = [by_id[b] for b in as_list(ver.get("blockers")) if b in by_id]
    if blockers:
        L += ["**Release blockers**", ""] + [f"{i}. **{f['id']}** ({f['severity']}): {f['title']} (`{loc(f)}`)" for i, f in enumerate(blockers, 1)] + [""]
    L += ["| " + " | ".join(SEVERITIES) + " |", "|" + "---|" * len(SEVERITIES), "| " + " | ".join(str(sum(c[s].values())) for s in SEVERITIES) + " |", ""]
    L += ["| ID | Severity | Status | Finding | Location |", "|---|---|---|---|---|"]
    L += [f"| {f['id']} | {f['severity']} | {f['status']} | {md_cell(f['title'])} | `{loc(f)}` |" for f in fs]
    plan = as_list(d.get("remediation_plan"))
    if plan:
        L += ["", "**Fix in this order**", ""] + [f"{p.get('order', i)}. {p.get('action')} ({', '.join(map(str, as_list(p.get('findings'))))}; {p.get('effort') or 'effort not estimated'})" for i, p in enumerate(plan, 1)]
    L += ["", f"Full report with evidence and fixes: `{full_name}.md` (open `{full_name}.html` for the filterable view).", ""]
    return "\n".join(L)


# ----------------------------------------------------------------------------------------------- html
CSS = """
:root{--bg:#fafaf9;--fg:#1c1917;--muted:#57534e;--card:#fff;--line:#e7e5e4;--crit:#b91c1c;--high:#c2410c;--med:#a16207;--low:#1d4ed8;--info:#57534e;
--ok:#15803d;--warn:#a16207;--bad:#b91c1c;--accent:#0f766e;--chip:#f5f5f4}
@media (prefers-color-scheme:dark){:root:not([data-theme=light]){--bg:#171412;--fg:#f5f5f4;--muted:#a8a29e;--card:#201c19;--line:#3a3430;--crit:#f87171;--high:#fb923c;--med:#facc15;--low:#60a5fa;--info:#a8a29e;--ok:#4ade80;--warn:#facc15;--bad:#f87171;--accent:#2dd4bf;--chip:#2a2522}}
:root[data-theme=dark]{--bg:#171412;--fg:#f5f5f4;--muted:#a8a29e;--card:#201c19;--line:#3a3430;--crit:#f87171;--high:#fb923c;--med:#facc15;--low:#60a5fa;--info:#a8a29e;--ok:#4ade80;--warn:#facc15;--bad:#f87171;--accent:#2dd4bf;--chip:#2a2522}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.55 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
main{max-width:1000px;margin:0 auto;padding:24px 16px 64px}h1{font-size:1.6rem;margin:.2rem 0 .6rem}h2{font-size:1.2rem;margin:2rem 0 .6rem;padding-top:.4rem;border-top:1px solid var(--line)}
.meta{display:flex;flex-wrap:wrap;gap:.4rem 1.2rem;color:var(--muted);font-size:.9rem}.meta b{color:var(--fg);font-weight:600}
.banner{border-radius:10px;padding:16px 18px;margin:1rem 0;border:2px solid var(--line);background:var(--card)}
.banner .v{font-size:1.5rem;font-weight:800;letter-spacing:.02em}.banner.ship{border-color:var(--ok)}.banner.ship .v{color:var(--ok)}.banner.no{border-color:var(--bad)}.banner.no .v{color:var(--bad)}.banner.ins{border-color:var(--warn)}.banner.ins .v{color:var(--warn)}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:10px;margin:1rem 0}.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:10px 12px}
.card .n{font-size:1.6rem;font-weight:800}.card .l{color:var(--muted);font-size:.85rem}.card small{color:var(--muted)}
.sev{display:inline-block;border-radius:999px;padding:1px 9px;font-size:.78rem;font-weight:700;border:1px solid currentColor}.s-Critical{color:var(--crit)}.s-High{color:var(--high)}.s-Medium{color:var(--med)}.s-Low{color:var(--low)}.s-Informational{color:var(--info)}
.st{display:inline-block;border-radius:6px;padding:1px 7px;font-size:.78rem;background:var(--chip);color:var(--muted)}
table{border-collapse:collapse;width:100%;font-size:.9rem;background:var(--card)}th,td{border:1px solid var(--line);padding:6px 8px;text-align:left;vertical-align:top}th{background:var(--chip)}
.wrap{overflow-x:auto}code{font-family:ui-monospace,Consolas,monospace;font-size:.85em;background:var(--chip);padding:0 4px;border-radius:4px}
.bar{display:flex;flex-wrap:wrap;gap:6px;margin:.6rem 0}.bar button{font:inherit;font-size:.85rem;border:1px solid var(--line);background:var(--card);color:var(--fg);border-radius:999px;padding:3px 12px;cursor:pointer}.bar button[aria-pressed=true]{background:var(--accent);color:#fff;border-color:var(--accent)}
details.f{background:var(--card);border:1px solid var(--line);border-left:5px solid var(--line);border-radius:8px;margin:10px 0;padding:0}details.f[data-sev=Critical]{border-left-color:var(--crit)}details.f[data-sev=High]{border-left-color:var(--high)}details.f[data-sev=Medium]{border-left-color:var(--med)}details.f[data-sev=Low]{border-left-color:var(--low)}
details.f>summary{cursor:pointer;padding:10px 12px;list-style:none;display:flex;flex-wrap:wrap;gap:8px;align-items:center}details.f>summary::-webkit-details-marker{display:none}.fid{font-weight:800}.ft{font-weight:600;flex:1 1 300px}
.fb{padding:0 14px 12px}.fb h4{margin:.8rem 0 .2rem;font-size:.85rem;color:var(--muted);text-transform:uppercase;letter-spacing:.04em}.fb ul{margin:.2rem 0 .2rem 1.1rem;padding:0}.fb p{margin:.2rem 0}
.pill{padding:1px 8px;border-radius:6px;font-size:.78rem;font-weight:700}.p-pass{color:var(--ok)}.p-warn{color:var(--warn)}.p-fail{color:var(--bad)}.p-unknown{color:var(--muted)}
.nw{white-space:nowrap}.muted{color:var(--muted)}@media print{.bar{display:none}details.f{break-inside:avoid}details.f:not([open])>.fb{display:block}}
"""

JS = """
(function(){var sev='all',st='all';var items=[].slice.call(document.querySelectorAll('details.f'));
function apply(){items.forEach(function(d){var ok=(sev==='all'||d.dataset.sev===sev)&&(st==='all'||d.dataset.st===st);d.style.display=ok?'':'none';});}
document.querySelectorAll('[data-fsev]').forEach(function(b){b.addEventListener('click',function(){sev=b.dataset.fsev;document.querySelectorAll('[data-fsev]').forEach(function(x){x.setAttribute('aria-pressed',x===b)});apply();});});
document.querySelectorAll('[data-fst]').forEach(function(b){b.addEventListener('click',function(){st=b.dataset.fst;document.querySelectorAll('[data-fst]').forEach(function(x){x.setAttribute('aria-pressed',x===b)});apply();});});
var ex=document.getElementById('expand');if(ex){ex.addEventListener('click',function(){var open=ex.dataset.open!=='1';items.forEach(function(d){d.open=open});ex.dataset.open=open?'1':'0';ex.textContent=open?'Collapse all':'Expand all';});}})();
"""


def e(x) -> str:
    return _html.escape(str(x if x is not None else ""), quote=True)


def ul(items) -> str:
    items = as_list(items)
    return "<ul>" + "".join(f"<li>{e(i)}</li>" for i in items) + "</ul>" if items else ""


def finding_html(f: dict, open_: bool) -> str:
    body = [f"<p class='muted'>Location <code>{e(loc(f))}</code> &middot; Check {e(checks(f))}"
            + (f" &middot; Component {e(f['component'])}" if f.get("component") else "") + (f" &middot; Effort {e(f['effort'])}" if f.get("effort") else "") + "</p>"]
    if as_list(f.get("evidence")):
        body.append("<h4>Evidence</h4>" + ul(f["evidence"]))
    for key, label in (("path", "Path traced"), ("impact", "Why it matters"), ("remediation", "Fix"), ("proper_fix", "Proper fix"), ("to_verify", "What would prove or refute it"), ("assumptions", "Assumptions")):
        v = f.get(key)
        if v:
            body.append(f"<h4>{label}</h4>" + (ul(v) if isinstance(v, list) else f"<p>{e(v)}</p>"))
    return (f"<details class='f' data-sev='{e(f['severity'])}' data-st='{'Confirmed' if f['status'] == 'Confirmed' else 'Potential' if f['status'] == 'Potential' else 'Other'}'{' open' if open_ else ''}>"
            f"<summary><span class='fid'>{e(f['id'])}</span><span class='sev s-{e(f['severity'])}'>{e(f['severity'])}</span><span class='st'>{e(f['status'])}</span>"
            f"<span class='ft'>{e(f['title'])}</span></summary><div class='fb'>{''.join(body)}</div></details>")


def table_html(head: list[str], rows: list[list]) -> str:
    return ("<div class='wrap'><table><thead><tr>" + "".join(f"<th>{e(h)}</th>" for h in head) + "</tr></thead><tbody>"
            + "".join("<tr>" + "".join(f"<td>{c if isinstance(c, _Raw) else e(c)}</td>" for c in r) + "</tr>" for r in rows) + "</tbody></table></div>")


class _Raw(str):
    pass


def render_html(d: dict) -> str:
    meta, ver, findings = d["meta"], d["verdict"], d["findings"]
    fs = sorted(findings, key=order_key)
    by_id = {f["id"]: f for f in findings}
    c = counts(findings)
    cls = {"SHIP": "ship", "DON'T SHIP": "no"}.get(ver["decision"], "ins")
    H = [f"<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>{e(meta['title'])}</title><style>{CSS}</style></head><body><main>",
         f"<h1>{e(meta['title'])}</h1><div class='meta'><span><b>Date</b> {e(meta['date'])}</span><span><b>Scope</b> {e(meta['scope'])}</span><span><b>Stage</b> {e(meta['stage'])}</span>"
         f"<span><b>Depth</b> {e(meta['depth'])}</span><span><b>Reviewer</b> {e(meta.get('reviewer', 'Claude'))}</span></div>",
         f"<div class='banner {cls}'><div class='v'>{e(ver['decision'])}</div><p>{e(str(ver['summary']).strip())}</p>"
         + (f"<p class='muted'><b>Stage set by:</b> {e('; '.join(tidy(x) for x in as_list(meta.get('stage_evidence'))))}</p>" if as_list(meta.get("stage_evidence")) else "") + "</div>"]
    blockers = [by_id[b] for b in as_list(ver.get("blockers")) if b in by_id]
    if blockers:
        H.append("<h2>Release blockers</h2><ol>" + "".join(f"<li><b>{e(f['id'])}</b> <span class='sev s-{e(f['severity'])}'>{e(f['severity'])}</span> {e(f['title'])} <code>{e(loc(f))}</code></li>" for f in blockers) + "</ol>")
    for key, label in (("missing_evidence", "Missing evidence"), ("what_would_change", "What would change this verdict"), ("residual_risks", "Residual risks")):
        if as_list(ver.get(key)):
            H.append(f"<h2>{label}</h2>{ul(ver[key])}")
    H.append("<div class='cards'>" + "".join(f"<div class='card'><div class='n s-{s}'>{sum(c[s].values())}</div><div class='l'>{s}</div><small>{c[s]['Confirmed']} confirmed &middot; {c[s]['Potential']} potential</small></div>" for s in SEVERITIES) + "</div>")
    H.append("<h2>Findings at a glance</h2>")
    H.append(table_html(["ID", "Severity", "Status", "Finding", "Location", "Check", "Effort"],
                        [[f["id"], _Raw(f"<span class='sev s-{e(f['severity'])}'>{e(f['severity'])}</span>"), f["status"], f["title"], _Raw(f"<code>{e(loc(f))}</code>"), checks(f), _Raw(f"<span class='nw'>{e(f.get('effort') or '-')}</span>")] for f in fs]))
    H.append("<h2>Findings</h2><div class='bar' role='group' aria-label='Filter by severity'><button data-fsev='all' aria-pressed='true'>All</button>"
             + "".join(f"<button data-fsev='{s}' aria-pressed='false'>{s}</button>" for s in SEVERITIES)
             + "<span class='muted'>|</span><button data-fst='all' aria-pressed='true'>Any status</button><button data-fst='Confirmed' aria-pressed='false'>Confirmed</button><button data-fst='Potential' aria-pressed='false'>Potential</button>"
             + "<button id='expand' data-open='0'>Expand all</button></div>")
    H += [finding_html(f, f["severity"] in ("Critical", "High")) for f in fs]
    det = d.get("detection") or {}
    if det:
        H.append("<h2>Project detection</h2>")
        if det.get("summary"):
            H.append(f"<p>{e(det['summary'])}</p>")
        comps = [x for x in as_list(det.get("components")) if isinstance(x, dict)]
        if comps:
            H.append(table_html(["Component", "Type", "Stack", "Evidence"], [[x.get("root"), x.get("type"), x.get("stack"), x.get("evidence")] for x in comps]))
        for key, label in (("models", "Models and AI services"), ("data", "Data sources and storage"), ("integrations", "External integrations"), ("deployment", "Deployment"),
                           ("references", "Review references applied"), ("unknown", "Unknown components"), ("not_verified", "Could not verify")):
            if as_list(det.get(key)):
                H.append(f"<p><b>{label}:</b> {e('; '.join(map(str, as_list(det[key]))))}</p>")
    H.append("<h2>Scope and limits</h2>")
    for key, label in (("reviewed", "Reviewed"), ("not_reviewed", "Not reviewed or not accessible"), ("assumptions", "Assumptions")):
        if as_list(meta.get(key)):
            H.append(f"<h3>{label}</h3>{ul(meta[key])}")
    ai = as_list(d.get("ai_review"))
    if ai:
        H.append("<h2>AI-specific review</h2>")
        for a in ai:
            H.append(f"<h3>{e(a.get('area', ''))}</h3>" + "".join(f"<p><b>{lab}:</b></p>{ul(a.get(k))}" for k, lab in (("solid", "Solid"), ("risks", "Risks"), ("notes", "Notes")) if as_list(a.get(k))))
    t = d.get("testing") or {}
    if t:
        H.append("<h2>Testing and validation</h2>" + "".join(f"<p><b>{lab}:</b> {e(t[k] if isinstance(t[k], str) else '; '.join(map(str, t[k])))}</p>" for k, lab in (("existing", "Existing tests"), ("run", "Run in this review"), ("not_tested", "Not tested"), ("recommended", "Recommended runtime tests")) if t.get(k)))
    r = d.get("readiness") or {}
    if r:
        rows = []
        for k, v in r.items():
            stv = str(v.get("status", "unknown") if isinstance(v, dict) else v).lower()
            rows.append([k.capitalize(), _Raw(f"<span class='pill p-{e(stv if stv in READINESS_STATUS else 'unknown')}'>{e(stv.upper())}</span>"), v.get("note", "") if isinstance(v, dict) else ""])
        H.append("<h2>Production readiness</h2>" + table_html(["Area", "Status", "Note"], rows))
    plan = as_list(d.get("remediation_plan"))
    if plan:
        H.append("<h2>Remediation priorities</h2>" + table_html(["#", "Fixes", "Action", "Effort"], [[p.get("order", i), ", ".join(map(str, as_list(p.get("findings")))), p.get("action"), _Raw(f"<span class='nw'>{e(p.get('effort') or '-')}</span>")] for i, p in enumerate(plan, 1)]))
    sc = d.get("scanner")
    if sc:
        H.append(f"<h2>Scanner leads</h2><p>Reported {e(sc.get('reported', '?'))}, confirmed {e(sc.get('confirmed', '?'))}, dismissed {e(sc.get('dismissed', '?'))}. {e(sc.get('notes', ''))}</p>")
    if as_list(d.get("solid")):
        H.append("<h2>What is solid</h2>" + ul(d["solid"]))
    debt = as_list(d.get("debt"))
    if debt:
        H.append("<h2>Debt register entries</h2>" + table_html(["ID", "Title", "Check", "Risk", "Mitigation", "Repay when", "Owner", "Review by"],
                 [[x.get(k) for k in ("id", "title", "check", "risk", "mitigation", "repay_when", "owner", "review_by")] for x in debt if isinstance(x, dict)]))
    H.append(f"<p class='muted' style='margin-top:2rem'>Generated by llm-app-review render_report.py from review.json. Static review; nothing was executed.</p></main><script>{JS}</script></body></html>")
    return "".join(H)


# ----------------------------------------------------------------------------------------------- cli
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("input")
    ap.add_argument("--out")
    ap.add_argument("--name")
    ap.add_argument("--format", choices=["md", "html", "both"], default="both")
    ap.add_argument("--strict", action="store_true", help="treat warnings as errors")
    ap.add_argument("--validate-only", action="store_true")
    a = ap.parse_args(argv)
    p = Path(a.input)
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError) as ex:
        print(f"cannot read {p}: {ex}", file=sys.stderr)
        return 2
    errors, warnings = validate(data)
    for w in warnings:
        print(f"warning: {w}")
    for x in errors:
        print(f"ERROR: {x}")
    if errors or (a.strict and warnings):
        print(f"validation failed: {len(errors)} error(s), {len(warnings)} warning(s)")
        return 1
    if a.validate_only:
        print(f"valid: {len(data['findings'])} finding(s), {len(warnings)} warning(s)")
        return 0
    out = Path(a.out) if a.out else p.parent
    out.mkdir(parents=True, exist_ok=True)
    base = a.name or p.stem
    written = []
    if a.format in ("md", "both"):
        _write_text(out / f"{base}.md", render_md(data))
        written.append(out / f"{base}.md")
        _write_text(out / f"{base}-summary.md", render_summary_md(data, base))
        written.append(out / f"{base}-summary.md")
    if a.format in ("html", "both"):
        _write_text(out / f"{base}.html", render_html(data))
        written.append(out / f"{base}.html")
    print("wrote: " + ", ".join(str(w) for w in written))
    return 0


if __name__ == "__main__":
    sys.exit(main())
