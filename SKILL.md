---
name: blueprint
description: "The design-time layer ABOVE Microsoft Foundry and the build-foundry-agents skill. Turns a non-expert's free-text business INTENT into a validated, rationale-bearing, governance-first design through a collaborative flow: interview -> design -> a reviewable BLUEPRINT.md -> iterate -> approve -> deterministically scaffold real Foundry resources (azure.yaml -> azd provision/deploy) -> enforce the approved design (drift-check). It owns WHAT agents should exist and WHY; it does NOT write the agent business logic (that hands off to build-foundry-agents). USE FOR: what agents should exist, turn an intent/idea into an agentic-system design, agentic architecture blueprint, a reviewable design brief / BLUEPRINT.md for architect sign-off, governance/HITL design, reference-pattern selection, decision rationale/provenance, auto-scaffold Foundry resources from an approved design, governance drift detection, blank-canvas paralysis, insurance-claims/loan-underwriting/expense-approval/voice-agent style multi-agent design. DO NOT USE FOR: writing/deploying/debugging the agent code once the design is decided (use build-foundry-agents), or general Azure infra (use azure-* skills)."
license: MIT
metadata:
  author: Jaeyong Lee
  version: "0.2.0"
---

# Blueprint

**build-foundry-agents = "how do I build & run this?" · this skill = "what should exist, why, and how do I keep it that way?"**

Every downstream Foundry skill starts at *"scaffold an agent, then customize per intent."* They
presuppose the design is already decided. This skill owns the **upstream** decision — *which*
agents should exist and *why* — produces a **machine-consumable blueprint**, uses that blueprint
to **deterministically scaffold the real Foundry resources**, and then **enforces** the approved
design against what is actually deployed. It delegates the agent business logic to the
**`build-foundry-agents`** skill (installed separately — referenced by name, not required to be
present for this skill's own flow).

## What this skill produces

The **`BLUEPRINT.md` is the center of gravity** — the readable artifact the architect reviews,
rebukes, edits, and finally approves. Everything before it produces it; nothing after it happens
until it is approved.

| Artifact | Audience | Role |
|----------|----------|------|
| **`<name>.BLUEPRINT.md`** | 👤 architect / governance board | **The review surface.** Comprehensive brief: architecture + call-flow diagrams, decisions with rejected alternatives, governance gates, security, NFRs + latency budget, risk register, cost, phased rollout. Reviewable / editable / **rejectable**, with a sign-off block. |
| `<name>.blueprint.json` | 🤖 machine | Source of truth; conforms to `blueprint/blueprint.schema.json`. Drives the render, the scaffold, and drift enforcement. |
| `azure.yaml` + project tree | ⚙️ azd / Foundry | Deterministically generated from the **approved** blueprint; `azd provision`/`azd deploy` create the real resources. |

## The flow

```
intent → interview → BLUEPRINT.md → iterate → approve → scaffold to Foundry → (enforce, ongoing)
```

> **▶ Orchestration rule (read before doing anything): run the phases IN ORDER, treat the
> interview as a mandatory un-skippable gate, and never scaffold before a human approves the
> BLUEPRINT.md.** This skill is *collaborative planning*, not a one-shot generator. Interview the
> user like a real architect designing a service: cover **both business and technical** ground —
> including **cost/budget, the per-agent model choice, and where the data comes from** — ask
> **6–10+ questions one at a time via `ask_user`** (guess-and-react multiple choice, follow up
> where an answer raises a risk), and **close with an open "anything else?"** before designing.
> **Producing a blueprint from your own inferences, or scaffolding without sign-off, is using the
> skill wrong.** See [reference/interview.md](reference/interview.md).

| # | Phase | What happens | Reference |
|---|-------|--------------|-----------|
| 1 | **Interview** (mandatory, interactive) | free-text intent → structured `intent` + 10 axes, **confirmed with the user** | [interview.md](reference/interview.md) |
| 2 | **Design** (match + generate) | intent + curated patterns → **validated `blueprint.json`** (rationale on every node), with a cost/efficiency-optimal model recommended per agent | [match.md](reference/match.md), [generate.md](reference/generate.md), [models.md](reference/models.md) |
| 3 | **Blueprint** | render the reviewable **`BLUEPRINT.md`** (diagrams, decisions, security, NFRs, risks, cost, rollout) | [review.md](reference/review.md) |
| 4 | **Iterate** | architect edits / rejects nodes / fills gaps → re-generate + re-validate → re-render, until it's right | [review.md](reference/review.md) |
| 5 | **Approve** | explicit human sign-off → `meta.status = approved` | [review.md](reference/review.md) |
| 6 | **Scaffold to Foundry** | approved blueprint → `azure.yaml` → `azd provision`/`deploy`; delegate agent code to `build-foundry-agents` | [handoff.md](reference/handoff.md) |
| 7 | **Enforce** (ongoing) | approved blueprint ↔ deployed fleet → CI drift-check | [enforce.md](reference/enforce.md) |

Optionally, architect rejections/edits feed back into the curated library so it **learns the org's
judgment** over time — see [reference/learn.md](reference/learn.md).

## Portability & install

This skill is **self-contained and path-independent** — every script resolves its assets relative
to its own file, so it runs from any working directory in any host agent once the folder is on disk.
To install it elsewhere: drop the folder in the agent's skills dir (`~/.agents/skills/`,
`~/.copilot/skills/`, a plugin's `skills/`, or `.github/skills/`), `pip install -r requirements.txt`
(jsonschema + pyyaml), restart the agent, and run **`python scripts/selftest.py`** — expect
`✅ ALL PASS`. Full steps: [INSTALL.md](INSTALL.md). No LLM key or Azure is needed for the
deterministic slice; Azure is only for the `azd provision`/`deploy` back half.

## Pre-execution: locate assets

Invoke scripts by their path relative to this skill's root (paths below). They resolve their own
assets, so the current working directory does not matter. Do not reimplement them:

| Asset | Path | Used by |
|-------|------|---------|
| Intent-axis vocabulary (source of truth) | `patterns/axes.json` | interview, match |
| Curated pattern library (the moat) | `patterns/lib/*.json` | match, generate |
| Org-learned rules (compounding) | `patterns/org/*.json` | match, learn |
| Pattern CI gate | `patterns/validate_patterns.py` | match |
| Blueprint contract + machine gate | `blueprint/blueprint.schema.json`, `blueprint/validate.py` | generate |
| **Reviewable BLUEPRINT.md renderer** | `scripts/render_blueprint.py` | review |
| Blueprint → Foundry scaffold (azure.yaml + tree) | `scripts/blueprint_to_scaffold.py` | handoff |
| Governance drift check (deployed vs approved) | `scripts/blueprint_drift_check.py` | enforce |
| Review → org-pattern capture | `scripts/capture_from_review.py` | learn |
| Self-test (run after install) | `scripts/selftest.py` | verify install |
| Golden fixtures | `blueprint/examples/*.blueprint.json` | testing |

If `patterns/` or `blueprint/` is missing, stop and tell the user this skill must run from its own root.

## Lifecycle routing

| User intent | Phases (in order) |
|-------------|-------------------|
| "I have an idea/problem, what agents should exist?" / blank-canvas | interview → design → blueprint → iterate → approve → scaffold |
| "I already wrote an intent, design the system" | design → blueprint → iterate → approve → scaffold |
| "Review / change this blueprint" | edit `.blueprint.json` → `blueprint/validate.py` → blueprint (re-render) → iterate |
| "The architect rejected agent/gate X" | generate (regenerate that node with an alternative) → blueprint (re-render) → iterate |
| "It's approved, stand it up" | handoff (scaffold + provision/deploy, delegating code to build-foundry-agents) |
| "Did production drift from what we approved?" | enforce |

## Blueprint: render → iterate → approve (the center)

Once `design` has produced a **valid** `blueprint.json`, render the human review surface and drive
the augmentation loop. This is where the user actually shapes the design — do not shortcut it.

```bash
python scripts/render_blueprint.py <name>.blueprint.json <name>.BLUEPRINT.md
```

Present the `BLUEPRINT.md` (open it in a file canvas/editor if you can). Then **iterate**: the
architect edits a node, rejects a node (regenerate it with an alternative), or fills a gap the
review surfaced (missing auth, risks, an unmeasurable metric) → apply to the `.blueprint.json` →
re-validate → re-render. Loop until they are satisfied, then get an **explicit approval** and set
`meta.status = approved`. Only an approved blueprint proceeds to scaffold. See
[reference/review.md](reference/review.md).

## Handoff: scaffold the approved design, delegate the code

After the human sets the blueprint status to **approved**:

1. **Scaffold the Foundry resources deterministically** from the blueprint:
   ```bash
   python scripts/blueprint_to_scaffold.py <name>.blueprint.json ./out
   ```
   This emits `azure.yaml` (`services.ai-project.deployments[]` + one `azure.ai.agent` service
   per agent, with each governance gate bound to its enforcing agent via a `BLUEPRINT_GATES`
   environment variable), a
   per-agent `src/` tree, `.env.example`, and `GOVERNANCE.md` (topology + gates that azure.yaml
   cannot express and must be wired in code).

2. **Stand up the resources** with azd (verified end-to-end):
   ```bash
   cd out && azd ai agent init -m ./azure.yaml   # adopts the manifest, synthesizes Bicep
   azd provision                                  # creates project + model deployments
   azd deploy <agent>                             # registers + starts each hosted agent
   ```

3. **Delegate the agent business logic to `build-foundry-agents`.** This skill scaffolds the
   resource skeleton; the actual Agent Framework code (tools, topology wiring, the HITL gate
   logic listed in `GOVERNANCE.md`) is `build-foundry-agents`' job. Hand it the blueprint as the
   design spec for its create/customize step.

Never auto-provision or deploy before a human has approved the `BLUEPRINT.md`.

## Enforce: keep production matching the approved design

The blueprint is not a one-time artifact — it is a **contract**. Run the drift-check in CI to
fail the build when the deployed fleet diverges from the approved design:

```bash
python scripts/blueprint_drift_check.py <name>.blueprint.json <deployed-state.json>
# deployed-state.json = `azd ai agent show --output json` aggregated across the project's agents
```

It flags (and returns a non-zero exit) when a governance gate is no longer enforced (its
`BLUEPRINT_GATES` env var no longer lists it on any live agent), a **shadow agent** was deployed without
sign-off, a model **drifted** off the approved tier, or an approved agent is missing. This is the
enforcement a one-shot design step structurally cannot provide.

> **Honest limit:** the gate tag proves a gate is *declared* on the live agent, not that its
> logic still works. Catching a gutted-but-tagged gate needs behavioral evaluation — pair with
> the Foundry `observe`/eval workflow for depth.

## Redlines (non-negotiable)

- **Interview first, always.** Never produce a blueprint without an interactive interview that the
  user shaped (≥6 questions across business and technical ground — **cost/budget, per-agent model
  choice, and data sourcing included**, not just intent — one at a time, confirmed back). A design
  the user did not help build is a failure of the skill, not a fast path.
- **Augmentation, not automation.** Every output is reviewable, editable, and **rejectable**.
  Never present a blueprint as final; always route it through the sign-off gate.
- **Never auto-provision.** Do not run `azd provision`/`azd deploy` until a human approved the `BLUEPRINT.md`.
- **No fabricated moat.** If the pattern library does not cover the intent's axes, say so
  (see [match.md](reference/match.md)) — do not invent a pattern or a rationale to fill the gap.

## Try it (deterministic slice — no Azure needed)

```bash
pip install -r requirements.txt          # jsonschema + pyyaml
python scripts/selftest.py               # end-to-end check — expect ✅ ALL PASS: 12/12
# or exercise individual steps:
python patterns/validate_patterns.py --list
python blueprint/validate.py blueprint/examples/voice-complaints.blueprint.json
python scripts/render_blueprint.py blueprint/examples/voice-complaints.blueprint.json ./voice.BLUEPRINT.md
python scripts/blueprint_to_scaffold.py blueprint/examples/voice-complaints.blueprint.json ./out
python scripts/blueprint_drift_check.py blueprint/examples/voice-complaints.blueprint.json <deployed-state.json>
```
