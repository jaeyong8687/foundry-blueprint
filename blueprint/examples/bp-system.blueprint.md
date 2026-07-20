# Agentic System
> **Blueprint `bp-system` v1.0.0 — status: `draft`**  ·  the reviewable design brief
> Machine source of truth: the paired `.blueprint.json`. Edit that and re-render, or mark up
> this file and have the agent apply changes back. **Approve / reject / edit at the sign-off gate below.**

## Document control

| | |
|---|---|
| Blueprint id | `bp-system` |
| Version | 1.0.0 |
| Status | **draft** |
| Authors | web-mvp@blueprint |
| Updated | 2026-07-15T00:00:00Z |
| Reference patterns | GATE-HITL-HIGHSTAKES-001, MODEL-COST-TIER-ESCALATION-001, TOPO-SUPERVISOR-SPECIALIST-001 |

**Approvals (sign to advance):**

| Role | Name | Decision | Date |
|---|---|---|---|
| Reviewer |  | ☐ approve ☐ reject |  |

## Executive summary

Design an agentic system for the stated intent.

- **4 agents** in a `supervisor_specialists` topology
- **1 governance gate(s)**; **3 locked decision(s)**

## Business intent & logic

**Success metrics (the ROI bar):**
- Primary quality metric: **team-set** — define with the team
- Human-handoff appropriateness: **team-set** — handoffs a human agrees needed one

**Constraints:**
- *budget* — Balance cost and accuracy: cheap models for routine/volume work, a premium model only for the hard-reasoning minority.
- *data_residency* — Data-residency limits constrain usable regions/models — verify each recommended model is available in-region before approval.
- *integration* — Must connect to CRM system.
- *latency* — real-time, under 2-3 seconds
- *security* — Authentication / identity: phone number and product ID tracking.
- *other* — Scale: a couple of hundreds sessions per day.

## Architecture

```mermaid
flowchart TD
    caller([Input / caller]):::ext --> supervisor
    supervisor["⭐Supervisor<br/><small>gpt-4.1-nano · bulk</small>"]
    primaryspecialist["PrimarySpecialist<br/><small>gpt-4.1-mini · bulk</small>"]
    secondaryspecialist["SecondarySpecialist<br/><small>gpt-4.1-mini · bulk</small>"]
    seniorspecialist["SeniorSpecialist<br/><small>gpt-4.1 · escalation</small>"]
    supervisor -->|delegates_to| primaryspecialist
    supervisor -->|delegates_to| secondaryspecialist
    supervisor -->|escalates_to: sensitive OR confidence < 0.7| seniorspecialist
    hitl_high_stakes{{🛡 Human approval for high-stakes items}}:::gate
    supervisor -.enforces.-> hitl_high_stakes
    classDef ext fill:#eef,stroke:#88a;
    classDef gate fill:#fee,stroke:#c88;
```

**Topology rationale.** A supervisor routing to focused specialists fits multi-topic input and enables confidence-based escalation.

### Runtime call flow

```mermaid
sequenceDiagram
    actor U as User / caller
    participant P0 as Supervisor
    participant P1 as PrimarySpecialist
    participant P2 as SecondarySpecialist
    participant P3 as SeniorSpecialist
    U->>P0: request
    P0->>P1: delegates_to
    P1-->>P0: result
    P0->>P2: delegates_to
    P2-->>P0: result
    P0->>P3: escalates_to [sensitive OR confidence < 0.7]
    P3-->>P0: result
    Note over P0: 🛡 Human approval for high-stakes items → human when triggered
    P0-->>U: response / outcome
```

### How it's constructed

| Agent | Model (tier) | Autonomy | Responsibility | Why it exists |
|---|---|---|---|---|
| **Supervisor** | gpt-4.1-nano (bulk) | gated | Entry point; classifies each item and routes it to a specialist, and enforces guardrails. | A supervisor isolates orchestration/guardrails from specialist logic and routes multi-topic input. |
| **PrimarySpecialist** | gpt-4.1-mini (bulk) | full_auto | Handles the most common request type end-to-end. | Isolating the primary path makes it independently measurable and tunable. |
| **SecondarySpecialist** | gpt-4.1-mini (bulk) | full_auto | Handles a second distinct request type. | A separate specialist for a distinct topic avoids one agent mixing unrelated jobs. |
| **SeniorSpecialist** | gpt-4.1 (escalation) | gated | Handles hard, sensitive, or low-confidence items on the stronger model. | Quality where it matters; only the hard minority pays the premium cost. |

### Model selection (per agent — cost / efficiency)

Recommended per agent by workload (cheapest model that clears the bar); veto any assignment. See `reference/models.md`.

| Agent | Recommended model | Tier | Why this model |
|---|---|---|---|
| **Supervisor** | gpt-4.1-nano | bulk | Routing/classification runs on every request; the cheapest model that classifies reliably (models.md: router -> nano). |
| **PrimarySpecialist** | gpt-4.1-mini | bulk | High-volume, routine handling on the cheap tier. |
| **SecondarySpecialist** | gpt-4.1-mini | bulk | Distinct concern; separate agent keeps it evaluable. |
| **SeniorSpecialist** | gpt-4.1 | escalation | Hard/sensitive minority justifies a stronger model. |

**Data flow:** ingest input → understand → query DB / data lake → act or answer → log outcome

**Stores:** Application DB / data lake (System-of-record data the agent reads and writes.)

## Design decisions (with rejected alternatives)

### Model routing strategy — *reversible ↔️*
**Choice:** Cost-tiered: gpt-4.1-mini for routine items, gpt-4.1 for hard/sensitive items.

**Why:** Most items are routine and cheap; a minority are hard and worth a stronger model.

**Rejected alternatives:**
- *single strong model* — Premium cost on the easy majority.
- *single cheap model* — Fails the hard/sensitive minority.

### Agent decomposition — *reversible ↔️*
**Choice:** supervisor specialists topology.

**Why:** A supervisor routing to focused specialists fits multi-topic input and enables confidence-based escalation.

**Rejected alternatives:**
- *single_agent* — Multi-topic input; one agent mixes concerns.

### Hosting / runtime target — *one-way ➡️*
**Choice:** Foundry-hosted agents

**Why:** Runtime/host target: Foundry-hosted agents.

> ⚠️ No rejected alternative recorded — a governance smell; confirm this was a real choice.

## Governance & compliance

| Gate | Fires when | Action | Owner | Audit |
|---|---|---|---|---|
| **Human approval for high-stakes items** | decision_stakes == high; confidence < 0.7; irreversible action | `require_human_approval` | Reviewer | ✅ |

## Security & compliance

> ⚠️ **No `security` section.** For any system that touches PII or takes account actions, a reviewer will require authentication, consent, retention, residency, and PII handling before sign-off.

## Non-functional requirements

> ⚠️ **No `nfr` section.** For realtime/voice, an availability SLO, peak concurrency, and a per-stage latency budget are load-bearing — a design without them is not feasibility-checked.

## Risk register

> ⚠️ **No `risks` section.** A review board will not approve a build without a risk register (failure modes + mitigations). Add technical, security, compliance, and operational risks.

## Recommended Azure compute & services

Derived from this design; sized/priced indicatively — confirm against your workload.

| Service | Why it's recommended | Indicative $/mo |
|---|---|---|
| Azure AI Foundry — Agent Service (hosted agent compute) | Hosts the 4 hosted agent(s) (managed container compute) + the model deployments. | $50–300 |
| Azure Monitor / Application Insights (observability) | Tracing, audit logging, and latency/cost monitoring. | $10–100 |
| Integration (Logic Apps / API Mgmt to CRM/ERP/ticketing) | Connect to the system of record for reads/writes. | $20–200 |
| Azure Cosmos DB / PostgreSQL (state, audit, queue) | Durable state, audit trail, and any human-approval queue. | $30–300 |

## Estimated cost (indicative)

**Foundry model spend (computed cross-check):**

| Model | Tier | Agents | Est. $/mo |
|---|---|---|---|
| gpt-4.1-nano | bulk | Supervisor | $20 |
| gpt-4.1-mini | bulk | PrimarySpecialist, SecondarySpecialist | $80 |
| gpt-4.1 | escalation | SeniorSpecialist | $120 |

*Cross-check assumptions (edit these):*
- Monthly volume: **50,000 items/mo** (coarse `volume=medium` default — set a real monthly number; edit if wrong).
- Per-call tokens — bulk: 2,000 in / 500 out; escalation: 4,000 in / 1,000 out.
- Volume share — bulk agents ~100%, escalation agents ~15%.
- Prices are INDICATIVE (see MODEL_PRICES in render_blueprint.py) — verify against current Azure pricing.

> **Rough total (models + recommended services): ~$242–1,230 / month.** Indicative only — verify volume, token sizes, and current Azure pricing.

## Evaluation contract

**Release gate:** Quality >= team-set on the gold set AND human-handoff recall high

- Quality: **team-set** — vs gold set

Gold set: 40 items from labeled historical items (labels: outcome).

## Delivery & rollout

> ⚠️ **No `delivery` plan.** Boards expect a phased rollout (pilot → shadow → limited prod → full) with exit criteria per phase before approving a build.

## Deployment

Target: `foundry_hosted_agent` — status: **not_deployed**

Scaffold + stand up with: `python scripts/blueprint_to_scaffold.py <blueprint.json> ./out` then `azd ai agent init -m ./out/azure.yaml && azd provision && azd deploy`.

## ✍️ Sign-off

Current status: **`draft`**. As the architect you may:

- **Approve** — set `meta.status` to `approved` in the `.blueprint.json`; proceed to scaffold + deploy.
- **Reject a node** — name the agent/gate/decision and why; the agent regenerates it with an alternative.
- **Edit** — change any value; the agent applies it to the `.blueprint.json`, re-validates, and re-renders.

> No blueprint reaches Foundry until a human approves this document. Augmentation, not automation.
