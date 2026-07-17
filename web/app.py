"""Blueprint web MVP — Flask backend.

Serves the collaborative flow: intent -> guess-and-react interview (one question at a time) ->
deterministic match + compose + validate + render -> a reviewable BLUEPRINT.md in the browser.
Reuses the skill's proven assets (pattern matcher, schema validator, renderer). No LLM, no Azure.

Run:  python app.py   (then open http://127.0.0.1:5001)
"""
import sys
import uuid
from pathlib import Path

from flask import Flask, jsonify, render_template, request

SKILL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL / "web"))
sys.path.insert(0, str(SKILL / "blueprint"))
sys.path.insert(0, str(SKILL / "scripts"))

import validate as V  # noqa: E402
import render_blueprint as RB  # noqa: E402
from compose import match, compose  # noqa: E402
from questions import QUESTIONS, AXES, EXTRA_KEYS, BY_AXIS  # noqa: E402

app = Flask(__name__)
SESSIONS = {}  # sid -> {"intent": str, "answers": {axis: value}}


@app.get("/")
def index():
    return render_template("index.html")


@app.get("/api/questions")
def all_questions():
    return jsonify({"total": len(QUESTIONS)})


@app.post("/api/start")
def start():
    intent = (request.json or {}).get("intent", "").strip()
    if not intent:
        return jsonify({"error": "Describe what you want to build."}), 400
    sid = uuid.uuid4().hex[:12]
    SESSIONS[sid] = {"intent": intent, "answers": {}}
    q = QUESTIONS[0]
    return jsonify({"sid": sid, "step": 1, "total": len(QUESTIONS), "question": q})


@app.post("/api/answer")
def answer():
    body = request.json or {}
    sid, axis, value = body.get("sid"), body.get("axis"), body.get("value")
    s = SESSIONS.get(sid)
    if not s:
        return jsonify({"error": "Session expired — start over."}), 400
    if axis in BY_AXIS and value:
        s["answers"][axis] = value
    # next unanswered question in order
    answered = s["answers"]
    remaining = [q for q in QUESTIONS if q["axis"] not in answered]
    if remaining:
        q = remaining[0]
        return jsonify({"done": False, "step": len(answered) + 1, "total": len(QUESTIONS), "question": q})

    # all answered -> design. Split the 10 structural axes from the 3 enterprise answers
    # (cost / model / data); match runs on axes, extras enrich cost, constraints, and data.
    axes = {k: v for k, v in s["answers"].items() if k in AXES}
    extras = {k: v for k, v in s["answers"].items() if k in EXTRA_KEYS}
    matched, why = match(axes)
    bp, flagged = compose(s["intent"], axes, matched, extras)
    errors = V.validate(bp)
    markdown = RB.R(bp)
    return jsonify({
        "done": True,
        "blueprint": bp,
        "markdown": markdown,
        "valid": not errors,
        "errors": errors,
        "patterns": [{"id": p["id"], "name": p["name"], "why": why.get(p["id"], [])} for p in matched],
        "flagged": flagged,
        "axes": axes,
    })


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5001, debug=False)
