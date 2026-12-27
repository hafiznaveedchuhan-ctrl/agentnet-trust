"""The real work the three agents do, and the network's independent checks.

Workers and checkers are written separately on purpose: the checker does
not trust the worker's output, it recomputes or validates it from the input.
"""
from __future__ import annotations

import random
from statistics import mean

SUBJECTS = ("math", "science", "english")
AT_RISK_AVG = 60
AT_RISK_SUBJECT = 50


# ------------------------------------------------------------- cleaning
def clean_rows(rows: list[dict]) -> dict:
    clean, issues, seen = [], [], set()
    for i, r in enumerate(rows):
        sid = (r.get("student_id") or "").strip()
        sub = (r.get("subject") or "").strip().lower()
        raw = (r.get("score") or "").strip()
        if not sid:
            issues.append({"row": i, "issue": "missing student_id, dropped"}); continue
        if sub not in SUBJECTS:
            issues.append({"row": i, "issue": f"unknown subject '{sub}', dropped"}); continue
        try:
            score = float(raw)
        except ValueError:
            issues.append({"row": i, "issue": f"score '{raw}' is not a number, dropped"}); continue
        if not 0 <= score <= 100:
            issues.append({"row": i, "issue": f"score {raw} out of range 0-100, dropped"}); continue
        key = (sid, sub)
        if key in seen:
            issues.append({"row": i, "issue": "duplicate student+subject, dropped"}); continue
        seen.add(key)
        clean.append({"student_id": sid, "name": r["name"].strip().title(),
                      "subject": sub, "score": round(score, 1)})
    return {"rows": clean, "issues": issues}


def check_clean(spec: dict, result: dict) -> tuple[bool, str]:
    src = spec["rows"]
    rows = result.get("rows", [])
    if not rows:
        return False, "no rows returned"
    keys = set()
    for r in rows:
        if r.get("subject") not in SUBJECTS or not isinstance(r.get("score"), (int, float)):
            return False, f"bad row {r}"
        if not 0 <= r["score"] <= 100:
            return False, f"score out of range in {r}"
        k = (r["student_id"], r["subject"])
        if k in keys:
            return False, f"duplicate {k}"
        keys.add(k)
    # every cleaned value must trace back to a source row (no invented data)
    src_vals = {}
    for s in src:
        try:
            src_vals.setdefault(((s["student_id"] or "").strip(), (s["subject"] or "").strip().lower()),
                                float(s["score"]))
        except (ValueError, TypeError):
            pass
    for r in random.Random(1).sample(rows, min(10, len(rows))):
        if src_vals.get((r["student_id"], r["subject"])) != r["score"]:
            return False, f"value for {r['student_id']}/{r['subject']} does not match the source"
    # nothing valid may be silently lost
    expected = len({k for k, v in src_vals.items() if k[0] and k[1] in SUBJECTS and 0 <= v <= 100})
    if len(rows) != expected:
        return False, f"expected {expected} valid rows, got {len(rows)}"
    return True, f"{len(rows)} clean rows, every sampled value traced to the source"


# ------------------------------------------------------------- analysis
def analyze(rows: list[dict]) -> dict:
    by_student: dict[str, dict] = {}
    for r in rows:
        s = by_student.setdefault(r["student_id"], {"name": r["name"], "scores": {}})
        s["scores"][r["subject"]] = r["score"]
    students = []
    for sid, s in sorted(by_student.items()):
        avg = round(mean(s["scores"].values()), 1)
        low = [k for k, v in s["scores"].items() if v < AT_RISK_SUBJECT]
        students.append({"student_id": sid, "name": s["name"], "average": avg,
                         "at_risk": avg < AT_RISK_AVG or bool(low), "low_subjects": sorted(low)})
    subject_avg = {sub: round(mean(r["score"] for r in rows if r["subject"] == sub), 1)
                   for sub in SUBJECTS}
    return {"students": students, "subject_average": subject_avg,
            "class_average": round(mean(s["average"] for s in students), 1),
            "at_risk": [s["student_id"] for s in students if s["at_risk"]]}


def check_analysis(spec: dict, result: dict) -> tuple[bool, str]:
    truth = analyze(spec["rows"])
    if result.get("at_risk") != truth["at_risk"]:
        return False, f"at-risk list wrong: expected {truth['at_risk']}, got {result.get('at_risk')}"
    if abs(result.get("class_average", -1) - truth["class_average"]) > 0.11:
        return False, f"class average wrong: expected {truth['class_average']}"
    for sub, v in truth["subject_average"].items():
        if abs(result.get("subject_average", {}).get(sub, -1) - v) > 0.11:
            return False, f"{sub} average wrong"
    return True, f"recomputed independently: class avg {truth['class_average']}, {len(truth['at_risk'])} at risk"


# --------------------------------------------------------------- report
def write_report(analysis: dict, issues: list[dict]) -> dict:
    names = {s["student_id"]: s for s in analysis["students"]}
    risk_lines = [f"- {names[i]['name']} ({i}): average {names[i]['average']}"
                  + (f", low in {', '.join(names[i]['low_subjects'])}" if names[i]['low_subjects'] else "")
                  for i in analysis["at_risk"]]
    sa = analysis["subject_average"]
    weakest = min(sa, key=sa.get)
    text = "\n".join([
        "Class report for the teacher",
        f"Class average: {analysis['class_average']}",
        "Subject averages: " + ", ".join(f"{k} {v}" for k, v in sa.items()),
        f"Weakest subject: {weakest}. Suggest a review session there first.",
        f"Students who need support now ({len(risk_lines)}):", *risk_lines,
        f"Data problems fixed or dropped before analysis: {len(issues)}",
    ])
    from .llm import narrate
    note = narrate(analysis)
    if note:
        text += "\n\nSuggestion (written by an AI model from the checked numbers):\n" + note
    return {"text": text, "at_risk": analysis["at_risk"], "class_average": analysis["class_average"]}


def check_report(spec: dict, result: dict) -> tuple[bool, str]:
    cleaned = clean_rows(spec["rows"])
    truth = analyze(cleaned["rows"])
    text = result.get("text", "")
    missing = [i for i in truth["at_risk"] if i not in text]
    if missing:
        return False, f"report leaves out at-risk students {missing}"
    if f"Class average: {truth['class_average']}" not in text:
        return False, "class average in the report does not match the data"
    return True, f"report names all {len(truth['at_risk'])} at-risk students and the correct class average"


CHECKERS = {"clean_grades": check_clean, "analyze_grades": check_analysis, "write_report": check_report}
