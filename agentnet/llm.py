"""Optional: let a real language model write the teacher-facing paragraph.

Off by default so every run is repeatable and needs no key. Set
ANTHROPIC_API_KEY (and optionally AGENTNET_MODEL) to turn it on. The model
only writes words; the facts it may use come from the checked analysis, and
the network's report check still requires every at-risk student and the exact
class average to appear, so a model that drops or invents facts fails the task.
"""
from __future__ import annotations

import json
import os


def narrate(analysis: dict) -> str | None:
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        return None
    try:
        import anthropic  # optional dependency
    except ImportError:
        return None
    facts = {k: analysis[k] for k in ("class_average", "subject_average")}
    facts["students_needing_help"] = [
        {"name": s["name"], "average": s["average"], "low_subjects": s["low_subjects"]}
        for s in analysis["students"] if s["at_risk"]]
    prompt = ("You help a school teacher. Using ONLY these facts, write 3 short plain sentences: "
              "where the class stands, which subject to review first, and how to approach the "
              "students who need help before parent meetings. Do not invent numbers.\n"
              + json.dumps(facts))
    try:
        msg = anthropic.Anthropic(api_key=key).messages.create(
            model=os.environ.get("AGENTNET_MODEL", "claude-haiku-5-5"),
            max_tokens=300, messages=[{"role": "user", "content": prompt}])
        return "".join(b.text for b in msg.content if getattr(b, "type", "") == "text").strip()
    except Exception:
        return None  # never let the model break the pipeline
