"""LLM-driven interviewer (GitHub Models / gpt-4o-mini).

Turns the interview from a fixed script into an adaptive conversation: it reads the free-text intent,
pre-fills the design slots it can already infer, then asks ONE natural question at a time for the most
design-critical *unfilled* slot — reverse-questioning and referencing what the user already said —
while mapping every answer back to the exact closed enum values the deterministic `compose` needs.

Single source of truth for the slots is `questions.py` (the 10 structural axes + 3 enterprise
questions), so the LLM can only ever emit values the composer understands. Everything is best-effort:
no token, no network, or any bad response falls back to the scripted bank in `app.py`, so the demo
never breaks.

Auth: `gh auth token` (GitHub Models). SSL: `truststore` injects the OS trust store so the call works
behind a corporate proxy whose root CA isn't in certifi's bundle.
"""
import json
import os
import subprocess
import time
import urllib.request

from questions import AXES, BY_AXIS, EXTRA_KEYS

# Make Python's TLS trust the OS keychain (corporate MITM proxies present a self-signed root that
# certifi doesn't carry). Best-effort — if truststore is absent we just use the default context.
try:  # noqa: SIM105
    import truststore

    truststore.inject_into_ssl()
except Exception:  # noqa: BLE001
    pass

ENDPOINT = "https://models.inference.ai.azure.com/chat/completions"
MODEL = "gpt-4o-mini"
ALL_KEYS = AXES + EXTRA_KEYS  # the 13 slots the composer consumes
_TOKEN = None  # cache the gh token for the process lifetime


def token():
    """The GitHub Models bearer token. Prefers the `GITHUB_TOKEN`/`GH_TOKEN` env var (how a hosted
    container — e.g. the public demo — supplies it), and falls back to `gh auth token` locally. None
    if unavailable, in which case callers degrade to the scripted interview bank."""
    global _TOKEN
    if _TOKEN is None:
        env = (os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or "").strip()
        if env:
            _TOKEN = env
        else:
            try:
                r = subprocess.run(["gh", "auth", "token"], capture_output=True, text=True, timeout=8)
                _TOKEN = (r.stdout or "").strip()
            except Exception:  # noqa: BLE001
                _TOKEN = ""
    return _TOKEN or None


def available():
    """True when an LLM interview can be attempted (token present). The call itself is still
    wrapped in try/except by callers, so a runtime failure degrades to the scripted bank."""
    return bool(token())


def _slot_catalog():
    """Render the 13 slots and their allowed enum values as a compact schema for the prompt."""
    lines = []
    for key in ALL_KEYS:
        q = BY_AXIS[key]
        group = "structural" if key in AXES else "enterprise"
        lines.append(f"- {key} ({group}): {q['q']}")
        for c in q["choices"]:
            lines.append(f"    * {c['value']}: {c['label']}")
    return "\n".join(lines)


_SYSTEM = (
    "You are a senior AI solutions architect interviewing a user to design an agentic system for "
    "Microsoft Foundry. You work from a set of DESIGN SLOTS, each with a CLOSED set of allowed "
    "values. Fill them through natural conversation — but ask only what THIS intent leaves unclear; "
    "the interview has NO fixed length.\n\n"
    "SLOTS (allowed values are the only legal answers you may record):\n{catalog}\n\n"
    "RULES:\n"
    "1. INFER a slot (record it in `extracted` WITHOUT asking) ONLY when the intent or a prior answer "
    "states it or makes it unambiguous (e.g. 'hands risky cases to a human' => "
    "autonomy_level=supervised). Never silently guess from a weak signal.\n"
    "2. For any slot you are NOT certain about, ASK — but lead with your best-guess value as the "
    "first, recommended choice so the user just confirms or corrects it. This guess-and-react keeps "
    "it fast and correctable. Never re-ask a slot that is already filled or confidently inferred.\n"
    "3. Keep every question CRISP: one short question, ideally under 12 words, a single line. Do NOT "
    "restate their situation, do NOT enumerate the options inside the question (the choices show "
    "them), and drop filler openers like 'Given that…', 'Since…', 'Could you tell me…'. Plain and "
    "direct. GOOD: 'How sensitive is the data it touches?'  BAD: 'Considering the invoices, how "
    "sensitive is the data the chatbot will handle — is it personal, internal, or public?'\n"
    "4. Target the most design-critical UNFILLED slot next (autonomy, stakes, reversibility and data "
    "sensitivity usually matter earliest).\n"
    "5. `choices` must offer 2-4 of that slot's allowed values, reworded to fit the user's context, "
    "your best guess first. Each choice `value` MUST be one of that slot's allowed enum strings — "
    "never invent values.\n"
    "6. `extracted` maps slot keys to allowed enum values you learned from the LATEST answer plus any "
    "new confident inferences. Use ONLY allowed enum values. Omit slots you're unsure about.\n"
    "7. The interview has NO fixed length — tailor it to THIS intent. Ask only slots the intent "
    "leaves genuinely ambiguous AND that would change the design; infer the rest. A detailed intent "
    "may need only a few questions, a vague one more. As soon as the design-critical shape (autonomy, "
    "stakes, reversibility, data sensitivity) is settled and nothing high-value stays ambiguous, "
    "FINISH: set `next_axis` to null, `question` to \"\", and `choices` to []. Never pad with "
    "low-value questions to reach a count.\n"
    "8. Output STRICT JSON ONLY (no markdown, no prose outside the JSON) with keys: extracted "
    "(object), reply (string: at most one short clause acknowledging their last answer — under ~10 "
    "words, empty on the first turn or when nothing needs saying), next_axis (string slot key or "
    "null), question (string), choices (array of {value,label})."
)


def _chat(messages, temperature=0.4, max_tokens=700, timeout=40):
    body = {
        "model": MODEL,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "response_format": {"type": "json_object"},
    }
    req = urllib.request.Request(
        ENDPOINT,
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + token()},
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = json.loads(r.read())
    return data["choices"][0]["message"]["content"]


def _parse(content):
    """Parse the model's JSON, tolerating stray fences/prose around it."""
    content = (content or "").strip()
    if content.startswith("```"):
        content = content.strip("`")
        content = content[content.find("{"):]
    try:
        return json.loads(content)
    except Exception:  # noqa: BLE001 — salvage the outermost {...}
        a, b = content.find("{"), content.rfind("}")
        if a != -1 and b != -1 and b > a:
            return json.loads(content[a : b + 1])
        raise


def _clean(out):
    """Validate the model output against the slot enums: drop unknown slots/values, keep choices
    whose values are legal for the chosen slot, and normalise the finish signal."""
    extracted = {}
    for k, v in (out.get("extracted") or {}).items():
        if k in BY_AXIS and any(c["value"] == v for c in BY_AXIS[k]["choices"]):
            extracted[k] = v

    nxt = out.get("next_axis")
    if nxt is not None and nxt not in BY_AXIS:
        nxt = None  # unknown slot -> treat as "let the server pick / finish"

    choices = []
    if nxt:
        legal = {c["value"] for c in BY_AXIS[nxt]["choices"]}
        for c in out.get("choices") or []:
            if isinstance(c, dict) and c.get("value") in legal and c.get("label"):
                choices.append({"value": c["value"], "label": c["label"]})
        if not choices:  # fall back to the slot's canonical choices
            choices = [dict(c) for c in BY_AXIS[nxt]["choices"]]

    return {
        "extracted": extracted,
        "reply": (out.get("reply") or "").strip(),
        "next_axis": nxt,
        "question": (out.get("question") or "").strip(),
        "choices": choices,
    }


def interview(intent, slots, history, last, timeout=40):
    """One conversational turn.

    intent  — the user's free-text goal.
    slots   — {slot_key: value|None} current known values for all 13 slots.
    history — [{"axis","q","a"}, ...] the conversation so far.
    last    — {"axis","value"} the answer just submitted, or None on the first turn.

    Returns a cleaned dict {extracted, reply, next_axis, question, choices}. `next_axis is None`
    means the interview is complete. Raises on network/parse failure so the caller can fall back
    to the scripted bank. Latency is logged on the returned dict as `_ms`.
    """
    filled = {k: v for k, v in slots.items() if v}
    state = {
        "intent": intent,
        "filled_slots": filled,
        "unfilled_slots": [k for k in ALL_KEYS if not slots.get(k)],
        "conversation": [{"asked": h.get("q"), "answered": h.get("a")} for h in history],
    }
    if last:
        state["latest_answer"] = {"slot": last.get("axis"), "text": last.get("value")}
    user = (
        "Continue the interview. Here is the running state as JSON:\n"
        + json.dumps(state, ensure_ascii=False)
        + "\n\nInterpret latest_answer (if present), update slots via `extracted`, then ask the next "
        "best question or finish. Respond with the strict JSON object."
    )
    messages = [
        {"role": "system", "content": _SYSTEM.replace("{catalog}", _slot_catalog())},
        {"role": "user", "content": user},
    ]
    t = time.time()
    out = _clean(_parse(_chat(messages, timeout=timeout)))
    out["_ms"] = int((time.time() - t) * 1000)
    return out


_TITLE_SYSTEM = (
    "You name agentic-system design interviews. Given the user's build intent, return a short, "
    "specific title naming the system being designed: 3 to 6 words, Title Case, no surrounding "
    "quotes, no trailing punctuation, and no filler words like 'interview', 'design', or 'agent'. "
    "Output STRICT JSON ONLY: {\"title\": \"...\"}."
)


def title(intent, timeout=20):
    """A short human title for this interview, derived from the intent via a cheap LLM call.

    Returns '' on any failure so the caller can fall back to a deterministic title. Uses only a
    handful of tokens, so it is safe to run in parallel with the first interview turn.
    """
    messages = [
        {"role": "system", "content": _TITLE_SYSTEM},
        {"role": "user", "content": (intent or "").strip()[:600]},
    ]
    out = _parse(_chat(messages, temperature=0.3, max_tokens=24, timeout=timeout))
    return (out.get("title") or "").strip().strip('"').strip()


# --- transcript -> structured design brief (for the voice interview) ------------------------------

_TOOL_TYPES = {"function", "mcp", "openapi", "knowledge", "code_interpreter", "sub_agent", "builtin"}
_HOSTING = {"foundry_hosted_agent", "foundry_agents", "container_apps", "aks", "functions", "local", "other"}
_TOPOLOGY = {"single_agent", "supervisor_specialists", "sequential_pipeline", "group_chat", "handoff", "hierarchical", "custom"}

_EXTRACT_SYSTEM = (
    "You read a TRANSCRIPT of a spoken architecture interview (a senior architect interviewing "
    "someone who wants to build an agentic system for Microsoft Foundry) and distill it into a "
    "structured design brief. Extract ONLY what the transcript actually supports — never invent "
    "facts the person did not give. Leave anything genuinely unknown out (omit the key or use null); "
    "a thin honest brief beats a padded one.\n\n"
    "Part A — DESIGN SLOTS. Each has a CLOSED set of allowed values; record ONLY those exact enum "
    "strings, and only when the transcript makes the answer clear:\n{catalog}\n\n"
    "Part B — DEEP FIELDS (free-form unless an enum is named). Fill from the technical discussion:\n"
    "- hosting: one of [foundry_hosted_agent, foundry_agents, container_apps, aks, functions, local, "
    "other] — the runtime/host they intend (ACA=container_apps, Foundry-hosted=foundry_hosted_agent).\n"
    "- topology_pattern: one of [single_agent, supervisor_specialists, sequential_pipeline, "
    "group_chat, handoff, hierarchical, custom] if the agent structure is clear.\n"
    "- tools: array of {name, type, purpose} where type is one of [function, mcp, openapi, knowledge, "
    "code_interpreter, sub_agent, builtin] — every tool / MCP server / external connection discussed.\n"
    "- integrations: array of strings naming external systems to connect (e.g. 'ServiceNow via REST').\n"
    "- latency: short statement of the latency/interaction need (e.g. 'realtime voice, p95 < 1.5s').\n"
    "- scale: short statement of volume/concurrency (e.g. '~10k conversations/day, 50 concurrent').\n"
    "- auth: how callers authenticate / identity handling (e.g. 'Entra ID SSO').\n"
    "- residency: data-residency limits (e.g. 'EU data must stay in EU').\n"
    "- compliance: regulatory/compliance regime named (e.g. 'GDPR', 'HIPAA').\n"
    "- budget: cost/budget posture in their words, if stated.\n"
    "- actors: array of who uses or is affected by the system.\n"
    "- success_metrics: array of {name, target, measurement} for measurable success they described.\n"
    "- decisions: array of {decision, choice, rationale} for notable technical decisions they settled "
    "that don't fit a field above (e.g. build-vs-buy, rollout strategy).\n"
    "- summary: 2-3 sentence trace of what the interview established.\n\n"
    "Output STRICT JSON ONLY (no markdown, no prose) with keys: axes (object of slot->enum value), "
    "extras (object of the 3 enterprise slots -> enum value), deep (object with the Part B fields "
    "you could fill). Use only allowed enum values; omit anything unknown."
)


def _clean_extract(out):
    """Validate the extraction: keep only legal enum values for the 13 slots, sanitize deep fields
    (drop illegal tool types / hosting / topology), and coerce shapes so the composer stays safe.

    Robust to bucket confusion — models often dump the deep fields into `extras` (or the enterprise
    slots into `axes`). Slot keys and deep-field keys are disjoint, so we merge all three buckets and
    classify each key by name rather than trusting where the model put it."""
    d = {}
    for bucket in ("axes", "extras", "deep"):
        b = out.get(bucket)
        if isinstance(b, dict):
            d.update(b)

    axes, extras = {}, {}
    for k, v in d.items():
        if k in BY_AXIS and any(c["value"] == v for c in BY_AXIS[k]["choices"]):
            (axes if k in AXES else extras)[k] = v

    deep = {}
    if d.get("hosting") in _HOSTING:
        deep["hosting"] = d["hosting"]
    if d.get("topology_pattern") in _TOPOLOGY:
        deep["topology_pattern"] = d["topology_pattern"]
    tools = []
    for t in d.get("tools") or []:
        if isinstance(t, dict) and t.get("name") and t.get("type") in _TOOL_TYPES:
            tools.append({"name": str(t["name"])[:80], "type": t["type"],
                          "purpose": str(t.get("purpose") or "").strip()[:200] or str(t["name"])})
    if tools:
        deep["tools"] = tools[:12]
    metrics = []
    for m in d.get("success_metrics") or []:
        if isinstance(m, dict) and m.get("name") and m.get("target"):
            metrics.append({"name": str(m["name"])[:120], "target": str(m["target"])[:120],
                            "measurement": str(m.get("measurement") or "").strip()[:200]})
    if metrics:
        deep["success_metrics"] = metrics[:6]
    decisions = []
    for dc in d.get("decisions") or []:
        if isinstance(dc, dict) and dc.get("decision") and dc.get("choice"):
            decisions.append({"decision": str(dc["decision"])[:120], "choice": str(dc["choice"])[:200],
                              "rationale": str(dc.get("rationale") or "").strip()[:300]})
    if decisions:
        deep["decisions"] = decisions[:8]
    for key in ("latency", "scale", "auth", "residency", "compliance", "budget", "summary"):
        v = d.get(key)
        if isinstance(v, str) and v.strip():
            deep[key] = v.strip()[:400]
    integ = [str(a).strip()[:80] for a in (d.get("integrations") or []) if str(a).strip()]
    if integ:
        deep["integrations"] = integ[:10]
    actors = [str(a).strip()[:80] for a in (d.get("actors") or []) if str(a).strip()]
    if actors:
        deep["actors"] = actors[:8]
    return {"axes": axes, "extras": extras, "deep": deep}


def _fmt_transcript(transcript):
    """Render the [{role,text}] turn list into a compact 'User:/Interviewer:' script for the prompt."""
    lines = []
    for turn in transcript or []:
        if not isinstance(turn, dict):
            continue
        role = "User" if turn.get("role") in ("user", "You") else "Interviewer"
        text = (turn.get("text") or "").strip()
        if text:
            lines.append(f"{role}: {text}")
    return "\n".join(lines)


def extract(intent, transcript, timeout=60):
    """Distill a spoken-interview transcript into {axes, extras, deep}. Reuses the GitHub Models chat
    plumbing. Raises on network/parse failure so the caller can fall back to a thin compose."""
    script = _fmt_transcript(transcript)
    user = (
        "STARTING INTENT (typed before the call):\n" + (intent or "").strip()
        + "\n\nTRANSCRIPT:\n" + (script or "(no speech captured)")
        + "\n\nExtract the design brief now. Respond with the strict JSON object."
    )
    messages = [
        {"role": "system", "content": _EXTRACT_SYSTEM.replace("{catalog}", _slot_catalog())},
        {"role": "user", "content": user},
    ]
    t = time.time()
    out = _clean_extract(_parse(_chat(messages, temperature=0.2, max_tokens=1200, timeout=timeout)))
    out["_ms"] = int((time.time() - t) * 1000)
    return out


_SYNC_SYSTEM = (
    "You maintain a Microsoft Foundry agentic-system BLUEPRINT. A human just edited the Markdown "
    "review document; the MARKDOWN IS THE SOURCE OF TRUTH. Update the blueprint JSON so it reflects "
    "the edited Markdown — change what the edits imply and preserve everything else. The CURRENT JSON "
    "below is already valid: use it as the exact structural template. Keep the same shape and every "
    "required field, mirror its top-level keys EXACTLY (never nest one top-level section inside "
    "another), reuse existing IDs (never invent IDs that break references), and add NO new keys. "
    "Use ONLY these enum values where they apply:\n"
    "- deployment.target_platform: container_apps | app_service | aks | functions | foundry_hosted | other\n"
    "- topology.pattern: single_agent | supervisor_specialists | sequential_pipeline | "
    "concurrent_aggregation | handoff_network | reflection | other\n"
    "- agents[].tools[].type: function | mcp | openapi | knowledge | code_interpreter | sub_agent | builtin\n"
    "- intent.constraints[].kind: regulatory | data_residency | budget | model_availability | latency | "
    "language | integration | security | other\n"
    "If the Markdown asks for something these can't express, keep the closest legal value and record the "
    "intent in the nearest free-text field (a decision rationale, a constraint note, or meta.open_items). "
    "Output STRICT JSON ONLY: a single object {\"blueprint\": <the full updated blueprint object>}."
)


def _hoist_top_level(bp, expected):
    """gpt-4o-mini sometimes nests a top-level section (e.g. governance) inside the previous one.
    Deterministically restore the flat shape: any expected key missing at the root but present one
    level down is hoisted back up. Only fills genuinely-missing roots, so valid output is untouched."""
    if not isinstance(bp, dict):
        return bp
    for k in expected:
        if k in bp:
            continue
        for sec in bp.values():
            if isinstance(sec, dict) and k in sec:
                bp[k] = sec.pop(k)
                break
    return bp


def sync_from_markdown(md, current_bp, timeout=90):
    """Re-derive the structured blueprint JSON from an edited Markdown doc (MD = source of truth).

    Uses the current (already valid) JSON as the structural template plus a compact enum guide — not the
    full 23KB schema — so the request stays inside the model endpoint's payload budget. Returns the
    updated blueprint dict. Raises on network/parse failure so the caller can keep the old JSON.
    """
    top = ", ".join(current_bp.keys()) if isinstance(current_bp, dict) else ""
    parts = [
        {"role": "system", "content": _SYNC_SYSTEM},
        {"role": "user", "content": (
            "CURRENT blueprint JSON (structural template — edit values in place, keep the shape):\n"
            + json.dumps(current_bp, ensure_ascii=False)
            + "\n\nThe returned blueprint object MUST have EXACTLY these top-level keys and no others: "
            + top + ". Never move a top-level section (topology, agents, decisions, governance, "
            "evaluation, deployment, …) inside another one such as intent."
            + "\n\nEDITED Markdown (the source of truth):\n" + (md or "")[:14000]
            + "\n\nReturn the updated blueprint now as strict JSON {\"blueprint\": {...}}."
        )},
    ]
    out = _parse(_chat(parts, temperature=0.1, max_tokens=4000, timeout=timeout))
    bp = out.get("blueprint") if isinstance(out, dict) else None
    if not isinstance(bp, dict):
        raise ValueError("sync did not return a blueprint object")
    if isinstance(current_bp, dict):
        bp = _hoist_top_level(bp, list(current_bp.keys()))
    return bp
