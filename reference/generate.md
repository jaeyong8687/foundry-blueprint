# generate — intent + patterns → validated blueprint

> **Precondition (do not skip):** only run `generate` after the **interview** produced a
> user-confirmed `intent` with all 10 axes, and `match` reported its patterns and coverage gaps.
> If you have not actually interviewed the user and confirmed the design-critical axes, STOP and go
> back to [interview.md](interview.md) — generating from your own unconfirmed inferences is the
> primary failure mode this skill exists to prevent.

**Goal:** compose the matched patterns (from [match.md](match.md)) against the structured intent
(from [interview.md](interview.md)) into a **draft `<name>.blueprint.json`** that conforms to
`blueprint/blueprint.schema.json` — with a rationale, including rejected alternatives, on every
load-bearing node.

## How composition works

Each matched pattern carries a `blueprint_fragment` whose top-level keys are **blueprint
sections** (`topology`, `governance`, `agents`, `decisions`, …). Build the blueprint by
**deep-merging** those fragments, then filling the rest from the intent:

- `topology` ← from the `TOPO-*` pattern fragment.
- `governance.gates[]` ← from the `GATE-*` pattern fragment(s).
- model tiering ← from the `MODEL-*` pattern fragment.
- Arrays (gates, agents, decisions) are **concatenated**; objects are merged key-by-key. A
  pattern parameter's `default` applies unless the intent implies an override — and if you
  override a default, record why.

## Required sections (schema: `blueprint/blueprint.schema.json`)

`meta`, `intent`, `decisions`, `agents`, `topology`, `governance`, `evaluation` are **required**.
`data`, `cost`, `nfr`, `security`, `risks`, `delivery`, `deployment` are optional in the schema but
**expected for an architect-approvable design** — a brief that omits risks, NFRs, and security gets
sent back at review. Fill them:

- **`meta`** — id, title, version `1.0.0`, status `draft`; `provenance.reference_patterns` = the
  matched pattern ids; `provenance.interview_summary` = one line from the interview.
- **`intent`** — carry over `business_objective`, `actors`, `success_metrics`, `constraints`, `stakeholders`.
- **`intent.constraints`** — capture the enterprise-environment answers here so they visibly shape the
  design: budget ceiling (`kind: budget`), available/approved models & regions (`kind: model_availability`),
  data residency (`kind: data_residency`), and existing systems to integrate (`kind: integration`). A
  captured constraint that does not change any downstream choice (model, region, data connection) is a smell.
- **`intent.success_metrics`** — use **concrete numbers with a baseline and target** (e.g. baseline
  40%, target 65%). Do NOT ship "team-set" placeholders; if the user gave no number, put your
  proposed target and mark it for confirmation. Unmeasurable metrics fail the sign-off.
- **`decisions[]`** — every load-bearing choice, each with `rationale.summary` **and**
  `rationale.alternatives_considered[]`. **Include a system-level build-vs-buy decision** (why build
  on Foundry vs an off-the-shelf product) — a review board asks this first — **and a model-strategy
  decision** recording the confirmed tiering / model-per-role choice.
- **`agents[]`** — the agents that should exist. Each needs a `rationale` justifying **why it
  exists / why it is separated**, plus `model.{deployment,tier}` and `autonomy`. **Recommend the
  cost/efficiency-optimal model *per agent* using [models.md](models.md)** — classify each agent's
  workload (router/classifier, deterministic action, grounded QA, guided drafting, hard-reasoning
  escalation, embedding) and assign the cheapest model that clears its bar, not one blanket model for
  all. Put a one-line cost/efficiency justification in `model.rationale.summary`. Constrain the menu to
  the interview's model-availability answer — the model must be one the customer can actually deploy,
  never a silent default, and mark it for confirmation if inferred. **If every agent lands on the same
  model, you have not optimized — re-check each agent's workload.**
- **`data`** — reflect the interview's data-sourcing answers: each `sources[]` with **where the data
  lives**, and `stores[]` with **how it connects** (search index/RAG, database, live API); set
  `security.data_residency` from the residency answer. Do not invent a data source the customer did
  not confirm.
- **`topology`** — pattern + `entry_agent` + `edges[]` (with routing `condition`s) + rationale.
- **`governance.gates[]`** — from the GATE pattern; set `owner_role`, `audit_required`, trigger `conditions`.
- **`security`** — whenever the system touches PII or takes actions: `authentication` (how the
  caller/user is verified **before** any account read or action — a common missing control),
  `authorization`, `consent`, `data_retention`, `data_residency`, `pii_handling`, `encryption`.
- **`nfr`** — `availability_slo`, `concurrency` (peak concurrent sessions — the real compute
  driver), and for realtime/voice a **`latency_budget[]`** broken down by stage (STT + LLM first
  token + TTS + network) that sums under the turn target; plus `slos[]` to alert on.
- **`risks[]`** — the top failure modes with `severity`, `likelihood`, and a concrete `mitigation`
  and `owner_role`. Cover technical, security, compliance, and operational categories.
- **`delivery.phases[]`** — a phased rollout (pilot → shadow → limited prod → full) with
  `exit_criteria` per phase; plus `team` and a rough `estimate`.
- **`cost`** — **always populate it; cost is a first-class output.** Use the **concrete monthly volume
  the interview captured** — state the actual number in `cost.assumptions` **and** in
  `meta.provenance.interview_summary` (e.g. `~3,000 tickets/month`) so the renderer's cross-check uses
  the real figure, not a coarse axis default. Reflect the domain's **real cost driver** (for voice,
  per-minute + concurrency, not just tokens), state unit economics (cost per resolved item), and if the
  interview gave a **budget ceiling**, state the estimate against it.
- **`evaluation`** — a concrete, numeric `release_gate` string and a `gold_set`.
- **`deployment.foundry.agent_mapping[]`** — map each agent `id` → a `foundry_agent_name`. This
  drives the scaffold in handoff.

## The rationale rule (the product's whole value)

**Every load-bearing node carries `rationale.summary` AND `rationale.alternatives_considered[]`.**
Reuse the `alternatives_considered` already curated in the matched pattern, and the pattern's
`anti_patterns` as rejected options. If you cannot state a rejected alternative for a node, that
is a **governance smell** — flag it in the node and to the user; do **not** invent one.

## Machine gate (loop until clean)

```bash
python blueprint/validate.py <name>.blueprint.json
```

Must print `✅ VALID` with **zero** errors before you proceed to [review.md](review.md) to render
and iterate on the BLUEPRINT.md. Fix
the reported paths and re-run. Add `--render` to preview the governance-board brief.

> Tip: diff your structure against `blueprint/examples/customer-feedback.blueprint.json` or
> `blueprint/examples/expense-approval.blueprint.json` — both are known-good, same-shape blueprints.
