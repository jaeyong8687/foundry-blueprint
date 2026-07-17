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
    """The GitHub Models bearer token (from `gh auth token`), or None if unavailable."""
    global _TOKEN
    if _TOKEN is None:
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
