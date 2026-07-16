# interview — free-text intent → structured intent

**Goal:** turn a non-expert's free-text business intent into a structured `intent` object plus a
value for each of the **10 intent axes** in `patterns/axes.json`. The axes are what `match` runs
on, so this step's real job is to *fill the axes without asking the user about technology*.

## ⛔ STOP — this phase is a conversation, not a form you fill in silently

**The entire value of this skill is collaborative planning. If you infer all ten axes yourself and
jump straight to a blueprint, you have destroyed the product** — you become a "plausible-but-wrong
picture generator," the exact failure this skill exists to beat. A blueprint the user did not help
shape is worthless, because they will not trust it and cannot sign off on it.

**Hard rule (non-negotiable):**
1. **Interview like a real architect designing a service — not a form-filler.** Your goal is not to
   "collect 10 axes and stop"; it is to understand the service well enough to design something you'd
   stake your name on. That means covering **both business and technical** ground, and asking as many
   questions as the problem needs — typically **6–10+, never fewer than 6** — one at a time via
   `ask_user`, never as prose. The 10 axes are a *floor you must clear*, not the ceiling.
2. **Go deep with follow-ups.** After each answer, decide whether it opens a risk or ambiguity that
   needs a follow-up before you move on. A high-autonomy answer → ask what it may execute and what
   the failure/rollback path is. "Realtime voice" → ask about the telephony/voice stack, barge-in,
   and latency budget. Adaptive follow-ups are what separate this from a checklist.
3. **Guess-and-react, multiple-choice first.** Do NOT ask broad open-ended questions that force the
   user to write a long essay (e.g. "walk me through your whole process start to finish"). Make your
   best guess and offer it back as concrete choices they can pick in one tap, recommended/most-likely
   first, plainly worded. **Always** leave `ask_user`'s built-in freeform as the escape hatch — do
   NOT add an explicit "Other" choice (the tool adds freeform automatically).
4. You may **pre-fill axes/answers you can infer**, but inference is a *draft to confirm*, never a
   reason to skip a question. Every inferred design-critical value must be **confirmed** at the
   augmentation gate (also via `ask_user`, as choices).
5. **Always end with an open catch-all before you close the interview**, via `ask_user` freeform:
   "Anything else I should factor in that I didn't ask about?" The architect must never assume the
   menu was complete.
6. If the user says "just design it / skip the questions," still ask **one** consolidating
   multiple-choice question, reflect the design-critical values back, and get one explicit
   confirmation. Never zero questions.

**Good vs bad question:**
- ❌ Bad (broad, open, essay): "How does your team handle complaints today, from start to finish?"
- ✅ Good (guess + react, choices): "How far should the agent act on its own?" → ["Answer simple
  questions and resolve them itself", "Handle routine cases but escalate refunds/cancellations to a
  human", "Only gather info and hand every case to a human"] (freeform stays available for anything else)

## Cover both business and technical ground (an architect must)

A blueprint that only captures business intent misses the constraints that decide the architecture;
one that only captures tech misses why the system exists. Draw questions from **both** columns,
following up where an answer raises a risk. Adapt to the domain — a voice agent needs telephony and
latency questions a batch document pipeline does not.

| Business / product | Technical / architecture |
|--------------------|--------------------------|
| Who is the user, and what does a good outcome feel like for them? | What must the agent integrate with (CRM, ticketing, telephony, payments, ERP)? |
| What's the cost of a wrong action? What's the worst case? | Realtime vs async? Latency budget? (for voice: barge-in, turn-taking, STT/TTS stack) |
| What does it replace or augment today? Who is accountable? | What are the inputs (voice, docs, images, structured)? Multilingual? |
| Volume / scale, and any budget ceiling? | Where does the result have to land, and is that write reversible? |
| What's explicitly OUT of scope for v1? | Auth, data residency/PII handling, audit/observability needs? |
| Which decisions must a human keep? | Existing stack / SDK / hosting constraints to respect? Fallback when the agent is unsure? |

These map onto the 10 axes below, but the conversation is richer than the axes — capture extra
constraints (integration, budget, latency, out-of-scope) into `intent.constraints`.

## Architect-grade coverage — the dimensions a review board will demand

A design that only fills the 10 axes still gets rejected at review. Before you finish, make sure
you have asked enough to populate these — they are what turns a sketch into an approvable
architecture. Ask about the ones that apply (a batch pipeline skips the voice-latency questions);
follow up where an answer is vague.

| Dimension | What to pin down (ask, don't assume) | Lands in |
|-----------|--------------------------------------|----------|
| **Measurable success** | Real numbers, not "team-set": today's baseline and the target (e.g. "self-resolution 40% → 65%"). If the user doesn't have a number, offer a plausible target to react to. | `intent.success_metrics`, `evaluation` |
| **Identity & authentication** | If the agent reads accounts or takes actions: how is the caller/user verified first (PIN, OTP, KBA)? What can it do once authenticated? | `security.authentication`, `security.authorization` |
| **Latency budget (realtime)** | For voice/realtime: the per-stage budget (STT + LLM first token + TTS + network) and whether it sums to a natural turn (<~1.5s). | `nfr.latency_budget`, `nfr.latency` |
| **Concurrency & scale** | Peak concurrent sessions/calls (drives compute sizing far more than monthly volume) and availability SLO. | `nfr.concurrency`, `nfr.availability_slo` |
| **Compliance for the channel** | Recording consent (two-party consent varies by region), retention window, data residency, PII redaction before model/logs. | `security.consent/data_retention/data_residency/pii_handling` |
| **Risks & failure modes** | The top ways it goes wrong (hallucination on a live turn, dependency outage, wrong autonomous action, prompt injection) and the mitigation for each. | `risks[]` |
| **Build vs buy** | Why build this rather than an off-the-shelf option (CCaaS/IVR, a managed product)? Capture the reasoning. | a `decision` (build-vs-buy) |
| **Rollout** | Phasing (pilot → shadow → limited prod → full) and the exit criteria per phase. | `delivery.phases` |
| **Cost & budget** | The real cost driver for this domain (for voice: per-minute + concurrency, not just tokens), the **monthly budget envelope / ceiling**, and the unit economics (cost per resolved item). Cost is a design input that drives model tiering — not an afterthought. | `cost`, `intent.constraints` (budget) |
| **Model strategy (sensitive)** | Which models are **available/approved** in the customer's Azure environment (region, quota, data-residency limits), any that are **off-limits**, and comfort with cost-tiering. Assign a model to each agent **with the customer** — never silently default. | `agents[].model`, `intent.constraints` (model_availability), a `decision` |
| **Data sourcing & connection** | What grounds the agent, **where that data lives** (SharePoint, DB, data lake, external API, or nothing yet), **how it connects** (search index/RAG, direct API, ETL), freshness, and residency. | `data.sources/stores`, `security.data_residency` |
| **Environment / platform constraints** | Existing stack the design must respect (identity provider, ticketing/CRM/ERP, hosting) and any platform limits. | `intent.constraints` (integration), `deployment` |

You do not need a separate `ask_user` for every row — bundle related ones where they truly relate —
but **do not leave measurable success, identity/auth, risks, cost & budget, model strategy, data
sourcing, and (for realtime) the latency budget unasked.** A blueprint that does not ground cost,
the per-agent model choice, and where the data comes from is a sketch, not an enterprise design —
those are among the most common reasons a real architect sends a design back.

## Cost, models, and data are first-class (an enterprise design turns on them)

An agentic system's cost, its per-agent model choice, and where its data comes from are not details
to infer later — they are **decisions the customer must shape**, and they are tightly coupled: the
model you put on each agent *is* the cost driver, and the data you can connect bounds what the system
can do. Ask about all three, guess-and-react as always:

- **Budget / cost sensitivity** (→ `cost`, a `budget` constraint):
  "How cost-sensitive is this?" → ["Keep it as cheap as possible (accept some accuracy loss)",
  "Balance cost and accuracy", "Accuracy first, cost is secondary", "There's a hard monthly ceiling
  (roughly how much?)"]. Capture any number as a `budget` constraint and reflect it against the estimate.
- **Model availability & residency** (→ `intent.constraints` kind `model_availability` / `data_residency`):
  "Which models can you actually use?" → ["Standard Azure OpenAI (gpt-4.1 family) is fine", "Only
  specific approved models (which?)", "Data residency limits us to certain regions/models", "Not sure —
  recommend a default and flag it for approval"]. Never assume a model is deployable; a design pinned to
  a model the customer cannot provision is worthless.
- **Model-to-agent assignment** (→ each `agents[].model`, a tiering `decision`):
  Don't ask the customer to pick models cold — **recommend the cost/efficiency-optimal model for each
  agent as the default** (per [models.md](models.md), tailored to each agent's workload: cheap/fast for
  routing and deterministic actions, mini for grounded work, premium only for hard-reasoning
  escalation), then confirm: "Most traffic on a cheap fast model, escalate hard cases to a stronger one
  — good?" → ["Yes, use your per-agent recommendation", "Single model everywhere (simpler)", "I have
  specific model-per-role preferences"]. State which model each agent gets **and why**, so the customer
  can veto a sensitive assignment.
- **Data sourcing & connection** (→ `data.sources`/`data.stores`, `security.data_residency`):
  "What does the agent ground its answers/actions in, and where does that live?" → ["Existing docs/KB
  (SharePoint, web, wiki) → a search index", "A database / data lake", "External systems via live API",
  "Nothing yet — we'd build the knowledge source"]. Follow up on freshness and residency where it raises
  a risk.

Do not treat these as optional. If the customer genuinely defers ("you pick the model"), still **state
your choice and the cost it implies** and confirm it at the augmentation gate — an inferred model or
data source must be visible and vetoable, never silent.

## The 10 axes are the floor (source of truth: `patterns/axes.json`)

Draft each from the conversation, but **confirm the design-critical ones with the user** —
especially `decision_stakes`, `action_reversibility`, `regulatory_regime`, `data_sensitivity`,
`volume`. Never let an *inferred* value for these silently drive the design. Phrase each as a
**guess-and-react multiple-choice** question, one at a time via `ask_user`. Clearing all 10 is the
minimum bar to leave the interview — not a signal that you've asked enough.

| Axis | Values | Elicit by asking about… |
|------|--------|-------------------------|
| `regulatory_regime` | none · internal_policy · regulated | "Is this subject to outside regulators or just internal policy?" |
| `data_sensitivity` | public · internal · pii · regulated_special | "Whose data does it touch — public, internal, personal, or health/financial?" |
| `action_reversibility` | reversible · irreversible | "If it acts wrongly, can you cheaply undo it?" |
| `decision_stakes` | low · high | "What's the cost of a wrong call here?" |
| `autonomy_level` | assistive · supervised · autonomous | "Should it act on its own, or propose and wait?" |
| `volume` | low · medium · high | "How many of these happen a day/month?" |
| `latency_sla` | batch · interactive · realtime | "Does someone wait on the answer, or is overnight fine?" |
| `input_shape` | structured · text · document · multimodal | "What comes in — a form, free text, a document, images?" |
| `topic_breadth` | single · multi | "Is one item about one thing, or several at once?" |
| `system_of_record` | none · ticketing · crm · erp · custom | "Where does the result land — a ticket system, CRM, ERP?" |

## Output contract

Write a working file `<name>.intent.json`:

```json
{
  "business_objective": "<one sentence, in the user's terms>",
  "actors": ["<who is involved>"],
  "success_metrics": [{ "name": "...", "target": "...", "measurement": "..." }],
  "constraints": [{ "kind": "regulatory|integration|budget|language|...", "statement": "..." }],
  "stakeholders": [{ "role": "...", "accountable_for": "..." }],
  "axes": {
    "regulatory_regime": "...", "data_sensitivity": "...", "action_reversibility": "...",
    "decision_stakes": "...", "autonomy_level": "...", "volume": "...",
    "latency_sla": "...", "input_shape": "...", "topic_breadth": "...", "system_of_record": "..."
  }
}
```

Every `axes` value **must** be one of the allowed values in `patterns/axes.json`. If you are
guessing an axis, mark it and confirm.

## Augmentation gate (required before match)

Reflect the filled axes back in plain language and get an explicit confirm/correct **via the
`ask_user` tool** (offer "Looks right" plus correction choices) — not as a plain-text question:

> "Here's what I heard: high-stakes, internal-policy, irreversible actions, ~3K items/month,
> document input landing in an ERP. Correct anything before I match this to design patterns."

Only proceed to [match.md](match.md) once the user confirms. The user correcting an axis here is
the cheapest possible design fix.
