"""Blueprint web MVP — Flask backend.

Serves the collaborative flow: intent -> guess-and-react interview (one question at a time) ->
deterministic match + compose + validate + render -> a reviewable BLUEPRINT.md in the browser.
Reuses the skill's proven assets (pattern matcher, schema validator, renderer). No LLM, no Azure.

Run:  python app.py   (then open http://127.0.0.1:5001)
"""
import json
import shutil
import subprocess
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
SESSIONS = {}  # sid -> {"intent": str, "answers": {axis: value}, "blueprint": dict}
OUT = SKILL / "out" / "web"  # per-session approved blueprint + scaffold (gitignored under /out/)
SCAFFOLD = SKILL / "scripts" / "blueprint_to_scaffold.py"
GOV_MCP = SKILL / "scripts" / "governance_mcp.py"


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
    s["blueprint"] = bp  # keep server-side so approve/deploy operate on the same artifact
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


@app.post("/api/approve")
def approve():
    """Mark the design approved and persist it. This is the gate the deploy step checks —
    scaffolding/deploy is refused until a blueprint reaches meta.status == 'approved'."""
    sid = (request.json or {}).get("sid")
    s = SESSIONS.get(sid)
    if not s or "blueprint" not in s:
        return jsonify({"error": "Session expired — start over."}), 400
    bp = s["blueprint"]
    errors = V.validate(bp)
    if errors:
        return jsonify({"error": "Blueprint has validation errors — resolve them before approving.",
                        "errors": errors}), 400
    bp["meta"]["status"] = "approved"
    outdir = OUT / sid
    outdir.mkdir(parents=True, exist_ok=True)
    bp_path = outdir / f"{bp['meta']['id']}.blueprint.json"
    bp_path.write_text(json.dumps(bp, indent=2))
    return jsonify({"ok": True, "status": "approved",
                    "saved": str(bp_path.relative_to(SKILL))})


@app.post("/api/deploy")
def deploy():
    """Turn the *approved* blueprint into a deployable azd project (real scaffold, runs here),
    then hand back the exact commands to push it into the user's own Foundry portal. We never
    run `azd up` ourselves: it provisions billable Azure resources under the user's subscription
    and needs their interactive login — that stays a deliberate, user-initiated step."""
    sid = (request.json or {}).get("sid")
    s = SESSIONS.get(sid)
    if not s or "blueprint" not in s:
        return jsonify({"error": "Session expired — start over."}), 400
    bp = s["blueprint"]
    if bp.get("meta", {}).get("status") != "approved":
        return jsonify({"error": "Approve the blueprint first — deploy is gated on approval."}), 409

    outdir = OUT / sid
    outdir.mkdir(parents=True, exist_ok=True)
    bp_path = outdir / f"{bp['meta']['id']}.blueprint.json"
    if not bp_path.exists():
        bp_path.write_text(json.dumps(bp, indent=2))
    scaffold = outdir / "scaffold"
    if scaffold.exists():
        shutil.rmtree(scaffold)
    r = subprocess.run([sys.executable, str(SCAFFOLD), str(bp_path), str(scaffold)],
                       capture_output=True, text=True)
    if r.returncode != 0:
        return jsonify({"error": "Scaffold generation failed.", "detail": (r.stderr or "")[-800:]}), 500
    tree = sorted(str(p.relative_to(scaffold)) for p in scaffold.rglob("*")
                  if p.is_file() and "__pycache__" not in p.parts)

    # Non-mutating readiness probe so the handoff is concrete, not a wall of static text.
    azd = shutil.which("azd")
    azd_ver = ""
    if azd:
        v = subprocess.run([azd, "version"], capture_output=True, text=True)
        if v.returncode == 0 and v.stdout:
            azd_ver = v.stdout.splitlines()[0]
    agents = [m["foundry_agent_name"] for m in bp["deployment"]["foundry"]["agent_mapping"]]
    return jsonify({
        "ok": True,
        "scaffold_dir": str(scaffold),
        "tree": tree,
        "agents": agents,
        "azd": {"present": bool(azd), "version": azd_ver},
        "commands": {
            "governance": [f"python3 {GOV_MCP} {bp_path} --host 127.0.0.1 --port 8099"],
            "deploy": [
                f"cd {scaffold}",
                "azd extension install azure.ai.agents",
                "azd auth login",
                "azd env new blueprint-demo",
                "BLUEPRINT_MCP_URL=http://127.0.0.1:8099/mcp azd up",
            ],
        },
    })


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5001, debug=False)
