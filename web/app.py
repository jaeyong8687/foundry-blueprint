"""Blueprint web MVP — Flask backend.

Serves the collaborative flow: intent -> guess-and-react interview (one question at a time) ->
deterministic match + compose + validate + render -> a reviewable BLUEPRINT.md -> Approve ->
one-click deploy that actually runs `azd up` on this machine and streams progress to the browser.
Reuses the skill's proven assets (pattern matcher, schema validator, renderer, scaffolder).

Run:  python app.py   (then open http://127.0.0.1:5001)
"""
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

from flask import Flask, jsonify, request

SKILL = Path(__file__).resolve().parent.parent
TEMPLATES = SKILL / "web" / "templates"
sys.path.insert(0, str(SKILL / "web"))
sys.path.insert(0, str(SKILL / "blueprint"))
sys.path.insert(0, str(SKILL / "scripts"))

import validate as V  # noqa: E402
import render_blueprint as RB  # noqa: E402
from compose import match, compose, augment  # noqa: E402
from questions import QUESTIONS, AXES, EXTRA_KEYS, BY_AXIS  # noqa: E402
import llm  # noqa: E402  — adaptive LLM interviewer (GitHub Models), with a scripted fallback
import voice  # noqa: E402  — Azure Foundry realtime voice interviewer (gpt-realtime), optional

ALL_KEYS = AXES + EXTRA_KEYS  # the 13 design slots compose consumes (10 structural + 3 enterprise)
# The design-critical shape floor. The interview length is adaptive, but it never finishes until
# these are pinned down (asked or inferred), so every blueprint has real shape no matter how few
# questions the model chose to ask. Everything beyond these the model may infer from intent or skip.
CORE_AXES = ["autonomy_level", "decision_stakes", "action_reversibility", "data_sensitivity"]

app = Flask(__name__)
# sid -> {intent, answers{axis:value}, slots{key:value|None}, history[{axis,q,a}], mode, blueprint}
SESSIONS = {}
DEPLOYS = {}   # sid -> {"lines": [...], "phase": str, "done": bool, "ok": bool, "url": str|None, "error": str|None}
_DLOCK = threading.Lock()
OUT = SKILL / "out" / "web"  # per-session approved blueprint + scaffold (gitignored under /out/)
SCAFFOLD = SKILL / "scripts" / "blueprint_to_scaffold.py"
GOV_MCP = SKILL / "scripts" / "governance_mcp.py"


@app.get("/")
def index():
    # The frontend is a self-contained ESM/React SPA (vsc-ui-react). Serve it verbatim rather than
    # through Jinja, whose {{ }} / ${{ }} delimiters collide with the htm template syntax.
    html = (TEMPLATES / "index.html").read_text(encoding="utf-8")
    return html, 200, {"Content-Type": "text/html; charset=utf-8"}


@app.get("/api/questions")
def all_questions():
    return jsonify({"total": len(QUESTIONS)})


def _is_enum(axis, value):
    return axis in BY_AXIS and any(c["value"] == value for c in BY_AXIS[axis]["choices"])


def _finish(s):
    """All slots gathered -> deterministic design. Runs on the enum-clean `slots` map, so it works
    identically whether the answers came from the LLM interviewer or the scripted fallback."""
    slots = s["slots"]
    axes = {k: v for k, v in slots.items() if k in AXES and v}
    extras = {k: v for k, v in slots.items() if k in EXTRA_KEYS and v}
    matched, why = match(axes)
    bp, flagged = compose(s["intent"], axes, matched, extras)
    if s.get("_deep"):  # voice interview: layer the deep findings (hosting, tools/MCP, …) on top
        bp = augment(bp, s["_deep"], flagged)
    errors = V.validate(bp)
    markdown = RB.R(bp)
    s["blueprint"] = bp  # keep server-side so approve/deploy operate on the same artifact
    return {
        "done": True, "mode": s["mode"], "blueprint": bp, "markdown": markdown,
        "valid": not errors, "errors": errors,
        "patterns": [{"id": p["id"], "name": p["name"], "why": why.get(p["id"], [])} for p in matched],
        "flagged": flagged, "axes": axes,
    }


def _progress(s):
    """A soft 0..1 completeness signal for the progress bar, weighted toward the design-critical
    core (which gates finishing). It tracks 'how close to a usable design', not a question count —
    the interview has no fixed length — and stays below 1 until the interview actually finishes."""
    core = sum(1 for k in CORE_AXES if s["slots"].get(k))
    filled = sum(1 for k in ALL_KEYS if s["slots"].get(k))
    return round(min(0.92, 0.6 * (core / len(CORE_AXES)) + 0.4 * (filled / len(ALL_KEYS))), 3)


def _fallback_title(intent):
    """A deterministic interview title for when the LLM can't name it: the intent's first clause."""
    t = re.sub(r"\s+", " ", re.split(r"[.\n!?]", intent.strip())[0]).strip()
    if len(t) > 52:
        t = t[:52].rstrip(" ,;:-") + "…"
    return t or "Agent design"


def _scripted_turn(s):
    """The deterministic fallback: walk the fixed question bank in order over unanswered slots."""
    remaining = [q for q in QUESTIONS if q["axis"] not in s["answers"]]
    if not remaining:
        return _finish(s)
    src = remaining[0]
    q = {"axis": src["axis"], "q": src["q"], "choices": src["choices"]}
    s["_pending"] = q  # record the asked question so the answer logs into history (review + travel-back)
    return {"done": False, "mode": "scripted", "reply": "", "title": s.get("title", ""),
            "question": q, "step": len(s["answers"]) + 1, "total": len(ALL_KEYS),
            "progress": _progress(s)}


def _llm_turn(s, last):
    """One adaptive turn. Applies the model's inferred slot values, then returns the next natural
    question or finishes. The interview length is dynamic: the model asks only what THIS intent
    leaves ambiguous and finishes when confident — but never before the design-critical core
    (CORE_AXES) is settled, and never past a hard ceiling. Any failure raises so the caller can
    degrade to the scripted bank."""
    out = llm.interview(s["intent"], s["slots"], s["history"], last)
    for k, v in out["extracted"].items():  # already enum-validated inside llm._clean
        s["slots"][k] = v
        s["answers"][k] = v
    filled = sum(1 for k in ALL_KEYS if s["slots"].get(k))
    unfilled_core = [k for k in CORE_AXES if not s["slots"].get(k)]
    hard_cap = len(s["history"]) >= len(ALL_KEYS) + 2  # absolute ceiling — never runs away

    nxt = out["next_axis"]
    if nxt and s["slots"].get(nxt):     # model chose a slot that is already known
        nxt = None
    if not nxt:
        # the model wants to finish: honor it once the critical core is in, else steer to the core
        # so even a short interview yields a well-shaped design.
        if unfilled_core and not hard_cap:
            nxt = unfilled_core[0]
        else:
            return _finish(s)
    elif hard_cap or filled >= len(ALL_KEYS):
        return _finish(s)

    # if we steered to a different slot than the model's pick, its question/choices no longer fit —
    # fall back to that slot's canonical wording so text, axis and choices stay coherent.
    same = out["next_axis"] == nxt
    q_text = out["question"] if (same and out["question"]) else BY_AXIS[nxt]["q"]
    choices = out["choices"] if (same and out["choices"]) else [dict(c) for c in BY_AXIS[nxt]["choices"]]
    q = {"axis": nxt, "q": q_text, "choices": choices}
    s["_pending"] = q  # remember what we asked so the next answer can be logged into history
    return {"done": False, "mode": "llm", "reply": out["reply"], "question": q,
            "title": s.get("title", ""), "step": len(s["history"]) + 1,
            "progress": _progress(s), "total": None, "llm_ms": out.get("_ms")}


def _next_question(s, last):
    if s["mode"] == "llm":
        try:
            return _llm_turn(s, last)
        except Exception:  # noqa: BLE001 — LLM/network/parse failure -> finish the interview scripted
            s["mode"] = "scripted"
    return _scripted_turn(s)


@app.post("/api/start")
def start():
    intent = (request.json or {}).get("intent", "").strip()
    if not intent:
        return jsonify({"error": "Describe what you want to build."}), 400
    sid = uuid.uuid4().hex[:12]
    s = {"intent": intent, "answers": {}, "slots": {k: None for k in ALL_KEYS},
         "history": [], "mode": "llm" if llm.available() else "scripted"}
    SESSIONS[sid] = s

    # Name the interview from the intent, in parallel with composing the first question so it adds
    # no latency. LLM-generated when a token is present; deterministic fallback otherwise.
    box = {}

    def _make_title():
        try:
            box["t"] = llm.title(intent) if s["mode"] == "llm" else ""
        except Exception:  # noqa: BLE001 — any failure just falls back to the deterministic title
            box["t"] = ""

    th = threading.Thread(target=_make_title, daemon=True)
    th.start()
    payload = _next_question(s, last=None)
    th.join(timeout=6)
    s["title"] = (box.get("t") or "").strip() or _fallback_title(intent)
    payload["title"] = s["title"]
    payload["sid"] = sid
    return jsonify(payload)


@app.post("/api/answer")
def answer():
    body = request.json or {}
    sid, axis, value = body.get("sid"), body.get("axis"), body.get("value")
    s = SESSIONS.get(sid)
    if not s:
        return jsonify({"error": "Session expired — start over."}), 400
    if axis and value:
        enum = _is_enum(axis, value)
        if enum:
            s["slots"][axis] = value
        if enum or s["mode"] == "scripted":  # scripted must advance even on a freeform answer
            s["answers"][axis] = value
        pend = s.pop("_pending", None)  # log the asked-question/answer pair for LLM context
        if pend:
            s["history"].append({"axis": pend["axis"], "q": pend["q"], "a": value})
    last = {"axis": axis, "value": value} if (axis and value) else None
    return jsonify(_next_question(s, last=last))


@app.post("/api/back")
def back():
    """Travel back to a previously answered question. Rewinds the interview to just before that
    question: the answers given after it are cleared and their slots reopened, then the question is
    re-presented so the user can answer differently. `index` is the 0-based position in the answered
    history (`s["history"]`), which the client mirrors in order."""
    body = request.json or {}
    sid, index = body.get("sid"), body.get("index")
    s = SESSIONS.get(sid)
    if not s:
        return jsonify({"error": "Session expired — start over."}), 400
    hist = s["history"]
    if not isinstance(index, int) or index < 0 or index >= len(hist):
        return jsonify({"error": "Nothing to go back to."}), 400
    reopened = hist[index:]            # every answer from the target onward is being undone
    s["history"] = hist[:index]
    for h in reopened:                 # reopen the slots those answers had filled
        ax = h.get("axis")
        s["slots"][ax] = None
        s["answers"].pop(ax, None)
    target = reopened[0]
    axis = target["axis"]
    choices = [dict(c) for c in BY_AXIS[axis]["choices"]] if axis in BY_AXIS else []
    q = {"axis": axis, "q": target["q"], "choices": choices}
    s["_pending"] = q
    return jsonify({
        "done": False, "mode": s["mode"], "reply": "", "question": q,
        "title": s.get("title", ""), "step": len(s["history"]) + 1,
        "progress": _progress(s), "total": None,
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


@app.post("/api/blueprint/sync")
def blueprint_sync():
    """MD is the source of truth: re-derive the structured blueprint JSON from the edited Markdown,
    re-validate, and hand back the swapped-in design. The edited Markdown stays the canonical doc,
    and editing reopens review — the design must be re-approved before it can deploy."""
    body = request.json or {}
    sid = body.get("sid")
    md = (body.get("markdown") or "").strip()
    s = SESSIONS.get(sid)
    if not s or "blueprint" not in s:
        return jsonify({"error": "Session expired — start over."}), 400
    if not md:
        return jsonify({"error": "empty", "detail": "The blueprint document is empty."}), 400
    if not llm.available():
        return jsonify({"error": "no_llm",
                        "detail": "The LLM isn't configured — can't sync edits into the design."}), 503
    try:
        bp = llm.sync_from_markdown(md, s["blueprint"])
    except Exception as e:  # noqa: BLE001 — keep the old JSON as truth; report the failure cleanly
        return jsonify({"error": "sync_failed", "detail": str(e)[:200]}), 502
    bp.setdefault("meta", {})["status"] = "draft"  # edits reopen review — must re-approve to deploy
    errors = V.validate(bp)
    if errors:
        return jsonify({"error": "invalid", "errors": errors,
                        "detail": "Your edits produced an invalid design — adjust the doc and sync again."}), 422
    s["blueprint"] = bp
    return jsonify({"ok": True, "blueprint": bp, "markdown": md, "valid": True, "errors": []})


_URL_RE = re.compile(r"https://[^\s\"'<>)]+")


def _dlog(sid, line):
    with _DLOCK:
        d = DEPLOYS.get(sid)
        if d is not None:
            d["lines"].append(line)
            for m in _URL_RE.findall(line):
                if "ai.azure.com" in m or "portal.azure.com" in m:
                    d["url"] = m.rstrip(".,)")


def _dset(sid, **kw):
    with _DLOCK:
        d = DEPLOYS.get(sid)
        if d is not None:
            d.update(kw)


def _stream(sid, cmd, cwd=None, env=None):
    """Run a command, streaming each stdout line into the deploy log. Returns the exit code."""
    _dlog(sid, "$ " + " ".join(cmd))
    try:
        p = subprocess.Popen(cmd, cwd=cwd, env=env, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, text=True, bufsize=1)
    except FileNotFoundError:
        _dlog(sid, f"✗ command not found: {cmd[0]}")
        return 127
    for line in p.stdout:
        _dlog(sid, line.rstrip("\n"))
    p.wait()
    return p.returncode


def _run_deploy(sid, scaffold, bp_path, subscription, location, wire_mcp):
    """Background orchestration: extension -> auth check -> env -> (optional governance) -> azd up.
    Runs on the user's own machine with their azd login, so `azd up` provisions into THEIR
    subscription. Streams every line so the browser shows a live console."""
    env = os.environ.copy()
    try:
        # Safety/test switch: BLUEPRINT_DEPLOY_DRYRUN simulates the azd interaction end-to-end
        # (no Azure calls, no cost) so the flow can be exercised without provisioning. Off by
        # default — a normal click runs the real `azd up`.
        if os.environ.get("BLUEPRINT_DEPLOY_DRYRUN"):
            for phase, msgs in [
                ("Checking azd extension", ["● azure.ai.agents extension already installed"]),
                ("Checking Azure login", ["● Logged in to Azure as you@example.com"]),
                ("Preparing environment", [f"$ azd env new blueprint-{sid[:6]} --subscription … --location {location} --no-prompt"]),
                ("Provisioning + deploying (azd up)", ["$ azd up --no-prompt", "Packaging services (agents)…",
                 "Provisioning Azure resources…", "Deploying services (agent)…",
                 "SUCCESS: Your up workflow to provision and deploy to Azure completed."]),
            ]:
                _dset(sid, phase=phase)
                for m in msgs:
                    time.sleep(0.25)
                    _dlog(sid, m)
            _dlog(sid, "View your agents: https://ai.azure.com/build/playground")
            _dset(sid, phase="Done", done=True, ok=True)
            _dlog(sid, "✓ [dry-run] Deploy simulated — set BLUEPRINT_DEPLOY_DRYRUN=0 for a real deploy.")
            return

        # 1. Ensure the Foundry agents extension is present (idempotent, non-billable).
        _dset(sid, phase="Checking azd extension")
        lst = subprocess.run(["azd", "extension", "list"], capture_output=True, text=True)
        if "azure.ai.agents" not in (lst.stdout or "") or "Not installed" in \
           "\n".join(l for l in (lst.stdout or "").splitlines() if "azure.ai.agents" in l):
            _stream(sid, ["azd", "extension", "install", "azure.ai.agents"])
        else:
            _dlog(sid, "● azure.ai.agents extension already installed")

        # 2. Confirm azd login (no interactive prompt if already authenticated).
        _dset(sid, phase="Checking Azure login")
        chk = subprocess.run(["azd", "auth", "login", "--check-status"], capture_output=True, text=True)
        if chk.returncode != 0:
            _dlog(sid, "● Not logged in — opening browser for `azd auth login` …")
            rc = _stream(sid, ["azd", "auth", "login"])
            if rc != 0:
                _dset(sid, done=True, ok=False, error="Azure login failed or was cancelled.")
                return
        else:
            _dlog(sid, "● " + (chk.stdout or "Logged in to Azure").splitlines()[0])

        # 3. Named environment carrying subscription + location so `azd up` never prompts.
        _dset(sid, phase="Preparing environment")
        envname = "blueprint-" + sid[:6]
        rc = _stream(sid, ["azd", "env", "new", envname, "--subscription", subscription,
                           "--location", location, "--no-prompt"], cwd=str(scaffold))
        if rc != 0:  # already exists on a re-run -> select it and make sure values are set
            _stream(sid, ["azd", "env", "select", envname], cwd=str(scaffold))
            _stream(sid, ["azd", "env", "set", "AZURE_SUBSCRIPTION_ID", subscription], cwd=str(scaffold))
            _stream(sid, ["azd", "env", "set", "AZURE_LOCATION", location], cwd=str(scaffold))

        # 3b. Optional: start the local governance MCP and wire it in. Off by default because a
        #     cloud-hosted agent cannot reach 127.0.0.1 — only useful for a local agent run.
        if wire_mcp:
            _dset(sid, phase="Starting governance backend")
            gov = subprocess.Popen(["python3", str(GOV_MCP), str(bp_path), "--host", "127.0.0.1",
                                    "--port", "8099"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            DEPLOYS[sid]["gov_pid"] = gov.pid
            _stream(sid, ["azd", "env", "set", "BLUEPRINT_MCP_URL", "http://127.0.0.1:8099/mcp"],
                    cwd=str(scaffold))
            _dlog(sid, "⚠ governance MCP is on localhost — reachable only from a local agent run, "
                       "not from the cloud-hosted portal agent.")

        # 4. The real provision + deploy. Minutes; streamed line by line.
        _dset(sid, phase="Provisioning + deploying (azd up)")
        _dlog(sid, "● Running `azd up` — this provisions billable resources in your subscription …")
        rc = _stream(sid, ["azd", "up", "--no-prompt"], cwd=str(scaffold), env=env)
        if rc != 0:
            _dset(sid, done=True, ok=False, error="`azd up` failed — see the log above.")
            return
        _dset(sid, phase="Done", done=True, ok=True)
        _dlog(sid, "✓ Deploy complete. Your agents are live in the Foundry portal Playground.")
    except Exception as e:  # noqa: BLE001 — surface any orchestration error to the UI
        _dset(sid, done=True, ok=False, error=f"{type(e).__name__}: {e}")


@app.post("/api/deploy")
def deploy():
    """One-click deploy: scaffold the approved blueprint, then actually run `azd up` on this
    machine (streamed) so the agents land in the user's real Foundry portal. Gated on approval."""
    body = request.json or {}
    sid = body.get("sid")
    location = (body.get("location") or "eastus2").strip()
    wire_mcp = bool(body.get("wire_mcp"))
    s = SESSIONS.get(sid)
    if not s or "blueprint" not in s:
        return jsonify({"error": "Session expired — start over."}), 400
    bp = s["blueprint"]
    if bp.get("meta", {}).get("status") != "approved":
        return jsonify({"error": "Approve the blueprint first — deploy is gated on approval."}), 409
    with _DLOCK:
        if sid in DEPLOYS and not DEPLOYS[sid]["done"]:
            return jsonify({"ok": True, "started": True, "already": True})

    # Scaffold (fast, synchronous) so we can show the package immediately.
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
    _fmap = (bp.get("deployment", {}).get("foundry", {}) or {}).get("agent_mapping")
    agents = ([m["foundry_agent_name"] for m in _fmap] if _fmap
              else [a["name"] for a in bp["agents"]])

    # Auto-detect the target subscription so the user doesn't have to supply one. In dry-run mode
    # (the hosted public demo has no az/azd CLI) skip detection and use a placeholder id so the
    # simulated deploy console still streams end to end instead of 409-ing here.
    if os.environ.get("BLUEPRINT_DEPLOY_DRYRUN"):
        subscription = "00000000-0000-0000-0000-000000000000"
    else:
        sub = subprocess.run(["az", "account", "show", "--query", "id", "-o", "tsv"],
                             capture_output=True, text=True)
        subscription = (sub.stdout or "").strip()
        if not subscription:
            return jsonify({"error": "Could not detect an Azure subscription. Run `az login` (or "
                                     "`azd auth login`) in a terminal first."}), 409

    with _DLOCK:
        DEPLOYS[sid] = {"lines": [], "phase": "Starting", "done": False, "ok": False,
                        "url": None, "error": None}
    _dlog(sid, f"● Deployment package generated — {len(agents)} agent(s): {', '.join(agents)}")
    _dlog(sid, f"● Target subscription {subscription} · location {location}")
    threading.Thread(target=_run_deploy,
                     args=(sid, scaffold, bp_path, subscription, location, wire_mcp),
                     daemon=True).start()
    return jsonify({"ok": True, "started": True, "scaffold_dir": str(scaffold), "tree": tree,
                    "agents": agents, "subscription": subscription, "location": location,
                    "dryrun": bool(os.environ.get("BLUEPRINT_DEPLOY_DRYRUN"))})


# --- voice interview (Azure Foundry realtime, gpt-realtime) --------------------------------------

@app.get("/api/voice/config")
def voice_config():
    return jsonify(voice.public_config())


@app.post("/api/voice/token")
def voice_token():
    """Start a voice interview: create a session, mint an ephemeral realtime token whose session
    carries the deep interviewer instructions, and (in parallel) name the interview."""
    intent = (request.json or {}).get("intent", "").strip()
    if not voice.available():
        return jsonify({"error": "voice_unconfigured"}), 503
    sid = uuid.uuid4().hex[:12]
    s = {"intent": intent, "answers": {}, "slots": {k: None for k in ALL_KEYS},
         "history": [], "mode": "voice"}
    SESSIONS[sid] = s

    box = {}

    def _make_title():
        try:
            box["t"] = llm.title(intent) if llm.available() else ""
        except Exception:  # noqa: BLE001 — any failure just falls back to the deterministic title
            box["t"] = ""

    # Only name the interview up front when there's a typed seed; a cold voice start
    # gets its title from the transcript at finish instead.
    th = None
    if intent:
        th = threading.Thread(target=_make_title, daemon=True)
        th.start()
    try:
        tok = voice.mint_token(intent)
    except Exception as e:  # noqa: BLE001 — surface a clean error; the client falls back to text
        return jsonify({"error": "voice_token_failed", "detail": str(e)[:200]}), 502
    if th:
        th.join(timeout=6)
    s["title"] = ((box.get("t") or "").strip() or _fallback_title(intent)) if intent else ""
    cfg = voice.public_config()
    return jsonify({"sid": sid, "token": tok["value"], "expires_at": tok.get("expires_at"),
                    "calls_url": cfg["calls_url"], "deployment": cfg["deployment"],
                    "voice": cfg["voice"], "title": s["title"]})


@app.post("/api/voice/finish")
def voice_finish():
    """End of the spoken interview: extract the transcript into design slots + deep findings, then
    run the same deterministic compose+validate+render path the text interview finishes through."""
    body = request.json or {}
    sid = body.get("sid")
    transcript = body.get("transcript") or []
    s = SESSIONS.get(sid)
    if not s:
        return jsonify({"error": "Session expired — start over."}), 400
    try:
        ex = llm.extract(s["intent"], transcript)
    except Exception:  # noqa: BLE001 — extraction failed; still compose a thin, honest blueprint
        ex = {"axes": {}, "extras": {}, "deep": {}}
    for k, v in {**ex.get("axes", {}), **ex.get("extras", {})}.items():
        if k in s["slots"]:
            s["slots"][k] = v
    s["_deep"] = ex.get("deep") or {}
    if not (s.get("title") or "").strip():
        seed = (s["_deep"].get("summary") or "").strip() or " ".join(
            t.get("text", "") for t in transcript
            if isinstance(t, dict) and t.get("role") == "user")[:600]
        try:
            t = llm.title(seed) if (seed and llm.available()) else ""
        except Exception:  # noqa: BLE001 — title is best-effort; fall back to a deterministic one
            t = ""
        s["title"] = (t or "").strip() or _fallback_title(seed)
    payload = _finish(s)
    payload["title"] = s.get("title", "")
    payload["extracted"] = {"axes": ex.get("axes", {}), "extras": ex.get("extras", {}),
                            "deep_keys": sorted((ex.get("deep") or {}).keys())}
    return jsonify(payload)


@app.get("/api/config")
def config():
    return jsonify({"dryrun": bool(os.environ.get("BLUEPRINT_DEPLOY_DRYRUN")),
                    "voice": voice.public_config()})


@app.get("/api/deploy/status")
def deploy_status():
    sid = request.args.get("sid")
    since = int(request.args.get("since", 0))
    with _DLOCK:
        d = DEPLOYS.get(sid)
        if not d:
            return jsonify({"error": "no deploy for this session"}), 404
        lines = d["lines"][since:]
        return jsonify({"phase": d["phase"], "lines": lines, "next": len(d["lines"]),
                        "done": d["done"], "ok": d["ok"], "url": d["url"], "error": d["error"]})


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5001, debug=False)
