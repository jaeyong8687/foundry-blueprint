# Agentic System Blueprint — schema

This is the **core artifact of the "Intent → System" product**: a domain-agnostic,
rationale-bearing, governance-first design spec that turns a *business intent* into a
*Foundry-deployable agentic-system design*.

> **Toolkit** answers "how do I build this?" · **Foundry** answers "how do I run this?" ·
> **the blueprint** answers **"what should exist, and why?"**

The customer-feedback system was a *manual dry-run* of this product. PLAN.md was one
hand-written instance. This schema is the **generative contract** that makes every such
output consistent, validatable, and defensible to a governance board.

## Files
| File | What it is |
|------|-----------|
| `blueprint.schema.json` | The formal JSON Schema (Draft 2020-12). The product's data model. |
| `examples/customer-feedback.blueprint.json` | PLAN.md re-expressed as a validated instance — proof the schema round-trips a real design. |
| `validate.py` | Validates a blueprint and renders it to a governance-board Markdown brief. |

## Try it
```bash
pip install jsonschema
python blueprint/validate.py blueprint/examples/customer-feedback.blueprint.json --render
```

## Design principles (why the schema looks like this)

1. **Rationale is mandatory, not optional.** A reusable `rationale` object
   (`summary` + `alternatives_considered` + `evidence`) hangs off every load-bearing
   primitive: decisions, agents, model choices, topology, gates. *Absence of rejected
   alternatives is a governance smell.* This is the moat — anyone can draw boxes; the
   defensible asset is the recorded "why" that survives an audit.

2. **Governance gates are first-class.** `governance.gates[]` is a required, top-level
   section — not buried in prose. Each gate names its **trigger**, **action**
   (`require_human_approval` · `block` · `escalate_model` · `redact` · `log_only` ·
   `route_to_role`), **owner role**, and whether **audit** is required. This is the
   "last mile" that lets a regulated architect secure sign-off.

3. **Intent → value before architecture.** `intent.success_metrics[]` is required, so
   every design is anchored to a measurable ROI bar up front — directly attacking the
   "95% of GenAI pilots show no measurable ROI" failure mode.

4. **Evaluation turns demo into POC.** `evaluation.release_gate` is required: an
   explicit, signable bar ("triage accuracy ≥ 85% AND HITL recall = 100% on
   billing/legal") that distinguishes a validated POC from a cool demo.

5. **Deployment is the closing flourish, not the value.** `deployment` maps blueprint
   agents → Foundry agents and follows *after* `status: approved`. The blueprint's worth
   is the governable design a board approves *before* anything runs.

6. **Provenance is captured.** `meta.provenance` records the interview summary and the
   curated reference patterns the design derived from — the "interview → patterns →
   blueprint" lineage that is the product's generative loop.

## How this maps to the product

```
business intent ──▶ [interview]  ──▶  [map to curated reference patterns]
                                         │
                                         ▼
                              blueprint.json  ◀── this schema validates it
                                         │
                   ┌─────────────────────┼─────────────────────┐
                   ▼                     ▼                     ▼
            render() → board     validate() → CI/CD     deploy → Foundry
            sign-off brief       gate                   (provision_agents.py)
```

- **`render()`** already produces the human sign-off brief.
- **`validate()`** is the machine gate (can run in CI; blocks deploy on invalid design).
- **deploy** is the existing `provision_agents.py`, driven by `deployment.foundry.agent_mapping`.

## Status / next
The schema covers the **structural** layer end-to-end and round-trips the
customer-feedback design. Natural extensions:
- A generator that emits a draft blueprint from a free-text intent + pattern library.
- A `provision_from_blueprint.py` that reads `deployment.foundry.agent_mapping` and
  registers agents directly (replacing hand-written provisioning).
- A pattern library (`patterns/*.json`) the interview maps intent onto.
