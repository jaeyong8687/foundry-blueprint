# models — recommend the cost/efficiency-optimal model per agent

**Goal:** don't put one blanket model on every agent. Each agent has a different *workload*, and the
cheapest model that clears that workload's reasoning bar is the right default. The skill **recommends
a per-agent model** (cost + efficiency), states *why*, and lets the customer veto it against what their
environment actually allows (the interview's model-availability answer).

> This is a **default recommendation**, not a fixed choice. If the customer restricted the available
> models (residency, approval), pick the best fit *within that set* and say so.

## Candidate models (indicative Azure OpenAI pricing, USD / 1M tokens)

Source of truth for prices: `MODEL_PRICES` in `scripts/render_blueprint.py` (verify against current
Azure pricing before quoting).

| Model | $ in / out (1M) | Relative cost | Best-fit workload |
|-------|-----------------|---------------|-------------------|
| `gpt-4.1-nano` | 0.10 / 0.40 | 💚 cheapest | Classification, routing, deterministic tool-calls, short simple extraction — high volume, latency-sensitive, low open-reasoning. |
| `gpt-4.1-mini` | 0.40 / 1.60 | 💚 low | The efficient default for **grounded** QA/RAG, guided multi-step help, request drafting — moderate reasoning where retrieval or rules carry the load. |
| `gpt-4.1` | 2.00 / 8.00 | 🟠 premium | Hard, ambiguous, cross-topic, or high-stakes reasoning — the **escalation** minority only. |
| `gpt-4o` | 2.50 / 10.00 | 🔴 premium+ | When you need strong **multimodal** (image/audio) reasoning, not just text. |
| `gpt-4o-mini` | 0.15 / 0.60 | 💚 low | Cheap light multimodal / vision-lite tasks. |
| `text-embedding-3-small` | 0.02 / — | 💚 cheapest | Retrieval indexing at scale (the RAG index) when top-tier recall isn't required. |
| `text-embedding-3-large` | 0.13 / — | 💚 low | Retrieval indexing where recall quality matters. |

## Workload → model heuristic (the default recommendation)

Classify each agent by what it actually does, then assign the cheapest model that clears its bar:

| Agent workload (signals) | Recommend | Tier | Why (cost/efficiency) |
|--------------------------|-----------|------|-----------------------|
| **Router / classifier / orchestrator** (entry agent, "route/classify/dispatch", light reasoning, every request) | `gpt-4.1-nano` (or `-mini` if routing is subtle) | `bulk` | Runs on every request; keep it cheapest that still classifies reliably. |
| **Deterministic action / tool-caller** ("reset", "unlock", "look up", fixed-parameter tool calls, `full_auto`) | `gpt-4.1-nano` | `bulk` | Near-deterministic; no open reasoning to pay a bigger model for. |
| **Grounded QA / RAG answerer** ("answer from KB", retrieval-backed) | `gpt-4.1-mini` | `bulk` | Retrieval does the heavy lifting; mini synthesizes grounded answers — a bigger model adds cost, not grounding. |
| **Guided multi-step / drafting** ("troubleshoot", "assemble request", `suggest_only`/`gated`) | `gpt-4.1-mini` | `bulk` | Enough reasoning for multi-step care; the gate/human catches misses, so premium isn't warranted. |
| **Hard reasoning / escalation** ("senior", "complex", "low-confidence", high-stakes) | `gpt-4.1` | `escalation` | Only the hard minority; stronger reasoning where a wrong action/answer is expensive. |
| **Multimodal** (image/voice/vision input is core) | `gpt-4o` / `gpt-4o-mini` | `bulk`/`escalation` | Pay for multimodal only where the input actually needs it. |
| **Retrieval index** (the RAG store itself) | `text-embedding-3-small`/`-large` | `embedding` | Embeddings, not a chat model, ground the retrieval. |

## Rules

1. **Differentiate.** If every agent ends up on the same model, you have not optimized — re-check each
   agent's workload. A deterministic action agent should not run the same model as a hard-reasoning one.
2. **Cheapest-that-clears-the-bar.** Default to the lowest-cost model that meets the agent's reasoning
   need; escalate only the minority that truly needs it.
3. **Justify per agent.** Put the reason in `agents[].model.rationale.summary` — one line tying the
   model to the agent's workload and the cost/efficiency trade-off. This renders in the BLUEPRINT.md
   model-selection table for the architect to veto.
4. **Respect availability.** Constrain the menu to the interview's model-availability answer; if a
   preferred model isn't allowed, pick the best fit within the allowed set and note the constraint.
5. **Don't fabricate a model.** Only recommend models you can name and price (see the table); if the
   ideal model is unknown/unavailable, say so and pick the closest allowed option.
