# Friction Log — Blueprint

**Project:** *Blueprint* — a design-time layer over Microsoft Foundry. A deep **voice interview**
turns a plain-language intent into a reviewable **`BLUEPRINT.md`**, then one-click **`azd up`**
deploys the agents into the user's real Foundry portal.

**Platform surfaces exercised**

- Azure AI **Foundry** — Agent Service / Foundry-hosted agents, the Playground as post-deploy home
- Foundry **Realtime voice** — `gpt-realtime` over WebRTC, ephemeral token minting
- **GitHub Models** — `gpt-4o-mini` for the adaptive interview + structured extraction
- **azd** — `azd up`, `azd ai agent`, the `azure.ai.agents` extension
- Azure Container Apps — as an alternate (non-Foundry) deploy target

**Author:** @jaeyong8687 · **Date:** 2026-07-20

> Each entry carries a severity — 🟢 delight · 🟡 minor · 🟠 major · 🔴 blocker — plus what we
> expected, what actually happened, our workaround, and a concrete suggestion for the Foundry team.
> Written in the spirit of the event's goal: *build real agents on our own platform and report back.*

## At a glance

| # | Area | Severity | One-liner |
|---|---|---|---|
| 1 | Realtime voice | 🟢 | `gpt-realtime` recognition + WebRTC token flow worked out of the box |
| 2 | azd deploy | 🟢 | `azd up` → agents in the Playground was a genuine one-click handoff |
| 3 | GitHub Models | 🟢 | Fast, cheap brain for a dynamic (non-fixed-length) interview |
| 4 | GitHub Models | 🟠 | Python TLS `CERTIFICATE_VERIFY_FAILED` while `curl` succeeded — ~1h lost |
| 5 | GitHub Models | 🟡 | HTTP 413 on a large prompt, no documented size limit |
| 6 | Realtime voice | 🟡 | Default VAD chopped one sentence into several turns; no "user is done" signal |
| 7 | azd deploy | 🟡 | Prereqs (`az login`, subscription, az extension) fail late, not up front |
| 8 | Structured output | 🟡 | Small model nested top-level JSON sections; needed a manual repair |
| 9 | Portal | 🔴 | Portal is closed — no way to build a design-time experience *inside* it |
| 10 | azd / schema | 🟠 | "Schema-valid" ≠ "deploy-ready"; no lint for the agent-scaffold contract |
| 11 | Model × region | 🟡 | No preflight for "is this model available in this region" |

---

## ✅ What worked well

**1. Foundry Realtime voice (`gpt-realtime`) — 🟢**
The spoken interview felt natural and recognition accuracy was high in our own testing. Minting an
ephemeral WebRTC token and standing up a realtime session worked first try. This is the feature that
made the whole "talk to an architect" experience believable.

**2. `azd up` → agents in the Playground — 🟢**
Once a spec was scaffolded, provision → deploy was a real one-click, and the Playground as the place
your deployed agents show up is a clean handoff. The dry-run console (`azd env new` → `azd up` →
"View your agents") reads exactly like the real thing.

**3. GitHub Models as the interview brain — 🟢**
`gpt-4o-mini` was fast and cheap enough to drive an *adaptive* interview (the number of questions
flexes with the intent) and to extract a structured brief from a free-form transcript.

---

## 😕 What was confusing

**4. HTTP 413 with no documented request-size limit — 🟡**
*Expected:* a documented max prompt size, or a graceful truncation error.
*Actual:* passing our ~23KB JSON schema inline returned **HTTP 413 (payload too large)** with no
stated ceiling, so we discovered the limit by trial and error.
*Workaround:* stopped sending the full schema; send a compact enum guide + the current JSON as a
structural template instead.
*Suggestion:* document the request-size limit and return an error body that names it.

**5. Realtime turn boundaries / "end of interview" — 🟡**
*Expected:* utterance-level turns, and some way to know the user is finished.
*Actual:* the default server VAD split a single spoken sentence into several "turns," and there was
no built-in signal for "the conversation goal is met."
*Workaround:* `turn_detection=server_vad` with ~900ms silence, client-side turn coalescing, and a
custom `ready_to_build` tool-call the model emits when it has enough.
*Suggestion:* an opt-in "utterance mode" and a first-class "goal reached" affordance for realtime agents.

**6. Where a deployed agent actually "lives" — 🟡**
*Expected:* an obvious mapping from what I deploy to what I see.
*Actual:* reasoning about *azd service → AI project → Playground agent* took a beat.
*Suggestion:* one diagram in the `azd ai agent` docs showing that mapping end-to-end.

---

## 🐢 What slowed us down

**7. TLS cert verification fails from Python (but not curl) — 🟠 (~1h lost)**
*Expected:* the same call that works in `curl` to work from the Python SDK.
*Actual:* `https://models.inference.ai.azure.com` raised
`SSL: CERTIFICATE_VERIFY_FAILED — self-signed certificate in certificate chain` from urllib /
openai-python on a corp-managed machine, while `curl` to the identical endpoint returned HTTP 200.
*Workaround:* `import truststore; truststore.inject_into_ssl()` so Python uses the OS trust store.
*Suggestion:* have the SDK default to (or the docs prominently call out) the OS trust store; this is
a common first-run wall on corp-proxied laptops.

**8. Small-model structured-output reliability — 🟡**
*Expected:* schema-valid JSON back when re-deriving the blueprint from edited markdown.
*Actual:* `gpt-4o-mini` repeatedly nested top-level sections inside the previous one (invalid).
*Workaround:* a deterministic "hoist top-level keys back up" repair after each call.
*Suggestion:* surface a first-class JSON-schema / structured-output mode for GitHub Models so small
models don't need hand-written repairs.

**9. azd agent cold-start prerequisites fail late — 🟡**
*Expected:* an upfront preflight listing anything missing.
*Actual:* the deploy path needs `az login` / `azd auth login`, a resolvable subscription, and the
`azure.ai.agents` extension — and a missing one surfaces only mid-run.
*Suggestion:* an `azd ai agent doctor` (or a preflight in `azd up`) that checks auth, subscription,
region, and extensions before doing any work.

---

## 🧩 Missing capabilities

**10. Portal extensibility / an embeddable surface — 🔴 (biggest re-scope)**
*Expected:* to build our "intent → blueprint" design step *inside* the Foundry portal.
*Actual:* ai.azure.com is closed — no plugin, extension, or page-injection model. You can add
**tools/agents to the Playground**, but you cannot add a custom design-time page. We had to ship a
separate companion web app, which was the single biggest change of plan in the project.
*Suggestion:* an extension point or embeddable panel SDK (even an iframe/portal contribution model)
so partners can add first-class surfaces to the portal.

**11. A "deployable", not just "valid", check for agent specs — 🟠**
*Expected:* if a spec validates, it deploys.
*Actual:* a spec can be schema-valid yet be missing the Foundry agent mapping the scaffolder
requires — the azd-agent *deployability* contract isn't captured by the schema alone. (We hit this
as a real deploy-time failure and had to add our own normalization + defensive fallback.)
*Suggestion:* an `azd ai agent validate` / lint that checks a spec is actually deployable
(required mappings, model deployments, region), separate from structural validation.

**12. Model × region availability preflight — 🟡**
*Expected:* to know a chosen model is available in the target region before provisioning.
*Actual:* it's guesswork until `azd provision` either succeeds or fails.
*Suggestion:* a queryable model-availability matrix the tooling can check ahead of deploy.

---

## Net take

The **agent-building** path — voice interview on `gpt-realtime`, a cheap model for the interview
logic, and `azd up` landing agents in the Playground — is genuinely good and was the fun part. The
friction clustered at the **edges**: first-run environment (TLS, auth/preflight), a few undocumented
limits (413), small-model structured-output reliability, and — most consequentially — the portal
being closed to custom design-time surfaces. Every blocker had a workaround; none required leaving
the platform, which is the real endorsement.
