# Blueprint — the design-time layer above Microsoft Foundry

**`build-foundry-agents` answers "how do I build & run this?" — Blueprint answers "*what* should
exist, *why*, and how do I keep it that way?"**

Blueprint is a portable AI-agent **skill** that sits *above* Microsoft Foundry and the
`build-foundry-agents` skill. It turns a non-expert's free-text business **intent** into a validated,
rationale-bearing, governance-first design through a collaborative flow — then uses that design to
deterministically scaffold the real Foundry resources and enforce the approved design against what is
actually deployed.

```
intent → interview → BLUEPRINT.md → iterate → approve → scaffold to Foundry → (enforce, ongoing)
```

It owns the **upstream** decision every downstream Foundry skill presupposes — *which* agents should
exist and *why* — and hands the agent business logic off to `build-foundry-agents`.

## Why it exists

Building agents is no longer the hard part — the Foundry Agents Platform and skills like
`build-foundry-agents` mean teams largely know *how* to build and run them. The bottleneck has moved
upstream to **what to build, and why**. Deciding what to build from a blank canvas is a universal
problem, but it bites hardest when an organization converts existing systems into agentic automations
and has to answer: *which agents do we actually need?* Today that whole design-time burden lands on the
customer — which agents should exist and why, which model each one runs and at what cost/latency
trade-off, what data and infrastructure to connect, how to structure the system, and which risks and
governance controls to plan for. That reasoning is heavy and easy to get wrong, so proposals arrive as
plausible-but-wrong designs with no defensible rationale or decision trail — the very thing an architect
needs to review, be accountable for, and approve.

Blueprint lifts that burden by making the design:

- **Collaborative** — a mandatory, guess-and-react **interview** (business *and* technical: cost,
  per-agent model choice, data sourcing, identity, risks) the user actually shapes. No blueprint is
  produced from the agent's own inferences.
- **Reviewable** — the center of gravity is a human-facing **`BLUEPRINT.md`**: architecture + call-flow
  diagrams, decisions *with rejected alternatives*, per-agent model selection (cost/efficiency),
  governance gates, security, NFRs, risk register, cost, and a phased rollout — with a sign-off block.
- **Machine-enforceable** — a schema-validated `blueprint.json` drives the render, a deterministic
  `azure.yaml` scaffold, and a CI **drift-check** that fails the build when production diverges from the
  approved design.

## What it produces

| Artifact | Audience | Role |
|----------|----------|------|
| **`<name>.BLUEPRINT.md`** | 👤 architect / governance board | The review surface — reviewable, editable, **rejectable**, with a sign-off block. |
| `<name>.blueprint.json` | 🤖 machine | Source of truth; conforms to `blueprint/blueprint.schema.json`. Drives render, scaffold, and drift enforcement. |
| `azure.yaml` + project tree | ⚙️ azd / Foundry | Deterministically generated from the **approved** blueprint; `azd provision`/`deploy` create the real resources. |

## Quick start (no Azure or LLM key needed for the deterministic slice)

```bash
pip install -r requirements.txt          # jsonschema + pyyaml
python scripts/selftest.py               # end-to-end check — expect ✅ ALL PASS: 12/12
```

Or exercise individual steps:

```bash
python patterns/validate_patterns.py --list
python blueprint/validate.py blueprint/examples/voice-complaints.blueprint.json
python scripts/render_blueprint.py blueprint/examples/voice-complaints.blueprint.json ./voice.BLUEPRINT.md
python scripts/blueprint_to_scaffold.py blueprint/examples/voice-complaints.blueprint.json ./out
```

There is also a small deterministic **web MVP** (Flask, no LLM/Azure) that walks intent → interview →
BLUEPRINT.md in the browser:

```bash
cd web && pip install -r requirements.txt && python app.py    # http://127.0.0.1:5001
```

## Install as a skill (any host agent)

Blueprint is **self-contained and path-independent** — every script resolves its assets relative to its
own file, so it runs from any working directory once the folder is on disk. Drop it in your agent's
skills directory (`~/.agents/skills/`, `~/.copilot/skills/`, a plugin's `skills/`, or `.github/skills/`),
install the deps, restart the agent, and run the self-test. Full steps: [INSTALL.md](INSTALL.md).

## Repository layout

| Path | What it is |
|------|------------|
| `SKILL.md` | Skill front door / orchestration (the 7-phase flow, redlines, portability). |
| `reference/` | Phase playbooks: `interview`, `match`, `generate`, `models`, `review`, `handoff`, `enforce`, `learn`. |
| `patterns/` | The curated pattern library (`lib/`), intent axes (`axes.json`), org-learned rules (`org/`), and validators. |
| `blueprint/` | The contract: `blueprint.schema.json`, `validate.py`, and golden `examples/`. |
| `scripts/` | `render_blueprint.py`, `blueprint_to_scaffold.py`, `blueprint_drift_check.py`, `capture_from_review.py`, `selftest.py`. |
| `web/` | A deterministic Flask MVP of the intent → interview → BLUEPRINT.md flow. |

## Honest limits

- The library is deliberately **small**; if an intent's load-bearing axes aren't covered by a curated
  pattern, the skill **says so** and flags the decision as uncurated rather than inventing a pattern.
- The drift-check proves a governance gate is *declared* on a live agent, not that its logic still
  works — pair it with Foundry's `observe`/eval workflow for behavioral depth.
- Model prices in `scripts/render_blueprint.py` are **indicative** and must be verified against current
  Azure pricing.
