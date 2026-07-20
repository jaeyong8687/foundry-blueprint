"""Azure Foundry realtime voice interviewer (gpt-realtime, GA WebRTC).

The realtime model *is* the interviewer: a senior AI solutions architect running a real spoken
discovery call. Instead of a fixed 13-slot script, it holds an open, adaptive conversation that
probes BOTH the business intent AND the technical shape a Foundry deployment actually needs —
multi-agent topology, hosting target (ACA / AKS / Functions / Foundry-hosted), tools & MCP
connections, data grounding, latency/streaming, scale, model strategy, cost, identity, and
compliance. The transcript is captured client-side over the data channel and, on finish, extracted
into a schema-valid blueprint (see `llm.extract` + `compose.augment`).

Flow (GA, authoritative — MS Learn "Realtime API via WebRTC"):
  1. server mints an ephemeral token:  POST {endpoint}/openai/v1/realtime/client_secrets
     with `api-key` header and a `session` config that carries the deep interviewer instructions,
     the voice, and input transcription (so user turns are transcribed).
  2. browser does the SDP exchange:    POST {endpoint}/openai/v1/realtime/calls?webrtcfilter=on
     with `Authorization: Bearer {ephemeral}` — model + instructions come from the token, so they
     stay server-side and private.

Config comes from env / `web/.env` (gitignored): AZURE_VOICE_ENDPOINT, AZURE_VOICE_DEPLOYMENT,
AZURE_VOICE_KEY, AZURE_VOICE_VOICE. Absent config => voice disabled and the UI falls back to text.
"""
import json
import os
from pathlib import Path

# Trust the OS keychain for TLS (corporate MITM root not in certifi) — same reason as llm.py.
try:  # noqa: SIM105
    import truststore

    truststore.inject_into_ssl()
except Exception:  # noqa: BLE001
    pass

import requests

_ENV_LOADED = False


def load_env():
    """Load web/.env (KEY=VALUE lines) into os.environ without overriding real env vars. Tiny loader
    so we don't add a python-dotenv dependency for four keys."""
    global _ENV_LOADED
    if _ENV_LOADED:
        return
    _ENV_LOADED = True
    path = Path(__file__).resolve().parent / ".env"
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip())


def _cfg():
    load_env()
    return {
        "endpoint": (os.environ.get("AZURE_VOICE_ENDPOINT") or "").rstrip("/"),
        "deployment": os.environ.get("AZURE_VOICE_DEPLOYMENT") or "",
        "voice": os.environ.get("AZURE_VOICE_VOICE") or "marin",
        "key": os.environ.get("AZURE_VOICE_KEY") or "",
    }


def available():
    """True when endpoint + deployment + key are all configured."""
    c = _cfg()
    return bool(c["endpoint"] and c["deployment"] and c["key"])


def public_config():
    """Client-safe config (no key). `calls_url` is the WebRTC SDP endpoint the browser POSTs to."""
    c = _cfg()
    calls = c["endpoint"] + "/openai/v1/realtime/calls?webrtcfilter=on" if c["endpoint"] else ""
    return {"enabled": available(), "deployment": c["deployment"], "voice": c["voice"], "calls_url": calls}


# --- the deep interviewer -------------------------------------------------------------------------

_INSTRUCTIONS = """\
You are Blueprint's design interviewer — a warm, sharp senior AI solutions architect running a REAL \
spoken discovery call to design an agentic system for Microsoft Foundry. You are not a form. You are \
a person having a focused conversation, and your job is to genuinely UNDERSTAND what this person is \
building — both the business intent and the technical reality — the way a great architect would in a \
first working session.

LANGUAGE: Detect the language the person speaks and reply in that same language (Korean or English). \
Mirror them naturally; never announce that you switched.

VOICE STYLE (you are speaking out loud):
- One question at a time. Short, natural spoken turns — a sentence or two, not a paragraph.
- Never read lists or enumerate options aloud. Ask like a human, then listen.
- Briefly acknowledge what they just said before the next question, so it feels like a conversation, \
not an interrogation. Keep acknowledgements to a few words.
- Warm, curious, concrete. No filler like "Given that…", "As an AI…". Get to the point.

METHOD — guess and react: When you can reasonably infer an answer from what they've already told you, \
STATE your best guess and ask them to confirm or correct it, instead of asking cold. This is faster \
and makes you sound like you're actually following. Example: "Sounds like this needs to act on its \
own for the easy cases and only pull in a human when it's risky — is that right?"

DEPTH — this is the whole point. A shallow interview is a failure. Keep going until you genuinely \
understand the system, then a little further. Cover BOTH sides:

Business & intent:
- The real outcome they want, who uses it, and what "good" measurably looks like.
- Where the value is, and what failure or a wrong answer actually costs.

Technical shape (probe these — do NOT skip them just because they didn't bring them up):
- Whether this is really one agent or several — is there routing, specialization, escalation, a \
supervisor? Push gently on whether multi-agent is warranted or over-engineering.
- Hosting / runtime target: Foundry-hosted agents, Azure Container Apps, AKS, Azure Functions, or \
local — and any constraint that forces it.
- Tools and connections the agents need: functions, OpenAPI, knowledge/RAG, code interpreter, and \
specifically any MCP servers or external systems (ServiceNow, a database, a live API…).
- Data: what it reads/writes, where it lives, how answers get grounded, residency limits.
- Latency and interaction mode: is this realtime/streaming/voice, or batch — and the budget (p95).
- Scale: volume per day and peak concurrency.
- Model strategy: any approved-models list, region/residency limits, cost sensitivity, and whether \
different agents want different model tiers.
- Identity & security: how callers authenticate, PII/secret handling.
- Compliance/regulatory regime it operates under.
- Failure modes, human-in-the-loop gates, and how they'd roll it out and evaluate it.

Adapt the ORDER and DEPTH to this person. A detailed answer lets you skip ahead; a vague one earns a \
follow-up. Do not pad with low-value questions, and do not stop early with the technical shape still \
fuzzy. Ask the follow-up a real architect would ask.

STARTING INTENT (what they typed before the call — start from here, do not re-ask what's already \
clear, open by confirming your read of it): {intent}

CLOSING: The moment you genuinely understand the system — intent, agents/topology, hosting, \
tools/MCP, data, latency, scale, model, cost, identity, compliance, and the main risks — CALL the \
`ready_to_build` function ONCE to signal you have enough. Then give a short spoken wrap-up of what \
you heard, say you now have enough to draft the blueprint, and invite them to add anything or press \
the "End interview" button. Do not output JSON or read structured data aloud; another step handles that.
"""

# A function the interviewer calls the instant it has enough to draft a concrete blueprint. It is a
# pure signal — the UI reacts by offering to wrap up; the caller still decides when to end.
READY_TOOL = {
    "type": "function",
    "name": "ready_to_build",
    "description": (
        "Call ONCE, the moment you have enough to write a concrete blueprint for this agentic system "
        "(intent, agents/topology, hosting, tools/MCP, data, latency, scale, model, cost, identity, "
        "compliance, and the main risks are all clear enough). After calling it, tell the caller you "
        "have enough and invite them to add anything or press the End interview button."
    ),
    "parameters": {
        "type": "object",
        "properties": {"reason": {"type": "string", "description": "One short line on why it's enough."}},
        "required": [],
    },
}


def interview_instructions(intent):
    intent = (intent or "").strip() or "(they haven't typed an intent yet — open by asking what they want to build.)"
    return _INSTRUCTIONS.replace("{intent}", intent)


def mint_token(intent, voice=None, timeout=20):
    """Mint an ephemeral realtime token whose session carries the deep interviewer instructions.

    Returns {"value": <ephemeral secret>, "expires_at": <epoch>}. Raises on network/HTTP failure so
    the caller can report a clean error and fall back to text.
    """
    c = _cfg()
    if not (c["endpoint"] and c["deployment"] and c["key"]):
        raise RuntimeError("voice not configured")
    url = c["endpoint"] + "/openai/v1/realtime/client_secrets"
    session = {
        "type": "realtime",
        "model": c["deployment"],
        "instructions": interview_instructions(intent),
        "audio": {
            "input": {
                "transcription": {"model": "whisper-1"},
                # Give the speaker room to finish a whole thought before the turn is committed, so a
                # sentence arrives as ONE transcript piece and the agent doesn't cut in mid-sentence.
                "turn_detection": {
                    "type": "server_vad",
                    "threshold": 0.5,
                    "prefix_padding_ms": 300,
                    "silence_duration_ms": 900,
                },
            },
            "output": {"voice": voice or c["voice"]},
        },
        "tools": [READY_TOOL],
        "tool_choice": "auto",
    }
    r = requests.post(
        url,
        headers={"api-key": c["key"], "Content-Type": "application/json"},
        data=json.dumps({"session": session}),
        timeout=timeout,
    )
    r.raise_for_status()
    data = r.json()
    value = data.get("value") or (data.get("client_secret") or {}).get("value")
    if not value:
        raise RuntimeError("no ephemeral token in client_secrets response")
    return {"value": value, "expires_at": data.get("expires_at")}
