# patterns/ — curated reference pattern library (the moat)

Each pattern is a reusable, **opinionated, rationale-bearing** design fragment the interview
maps intent onto. Real-world diversity is absorbed by **composition + a small set of intent
axes** — *not* by piling parameters onto each pattern. An over-parameterized library is just
the Foundry SDK in YAML; the curated judgment is the defensible asset.

## Files

| File | What it is |
|------|-----------|
| `axes.json` | The intent-axis controlled vocabulary — single source of truth the interview fills and patterns match on. |
| `pattern.schema.json` | Formal JSON Schema (Draft 2020-12) for a pattern. Rationale **with rejected alternatives is required**. |
| `lib/*.json` | The patterns themselves (one file per pattern, named by `id`). |
| `validate_patterns.py` | CI gate: schema-validates every pattern, cross-checks axes against `axes.json`, checks `blueprint_fragment` targets real blueprint sections, and resolves `composes_with` / `conflicts_with`. |

## Pattern shape

```
id · name · category (topology | gate | model-strategy | ingestion | integration | evaluation)
summary
applicability      — all_of / any_of conditions over intent axes (+ illustrative domains, signals)
parameters         — the FEW load-bearing knobs, each with a default + rationale
rationale          — summary + alternatives_considered[] (required) + evidence[]   ← the moat
composes_with / conflicts_with / anti_patterns
blueprint_fragment — partial blueprint sub-tree the generator deep-merges
```

**Matching:** a pattern is applicable when *every* `all_of` condition holds **and** *at least
one* `any_of` condition holds; within a condition the intent's axis value must be `in` the set.

## Library (grounded in the live customer-feedback system)

| Pattern | Category | Matches on |
|---------|----------|-----------|
| `TOPO-SUPERVISOR-SPECIALIST-001` | topology | `topic_breadth = multi` |
| `GATE-HITL-HIGHSTAKES-001` | gate | `decision_stakes=high` OR `action_reversibility=irreversible` OR `regulatory_regime=regulated` |
| `MODEL-COST-TIER-ESCALATION-001` | model-strategy | `volume ∈ {medium,high}` AND (`decision_stakes=high` OR `data_sensitivity ∈ {pii,regulated_special}`) |

These three were **extracted from `../testFoundry`** (PLAN.md §1–3, built & verified live
2026-06-23) — not invented. They are the seed; the M1 work is curating 5–10 high-quality
patterns over 2–3 narrow domains.

## Try it

```bash
pip install jsonschema
python patterns/validate_patterns.py --list
```

## Status

POC milestone **M1** — first slice done (schema + axes + validator + 3 grounded patterns).
Retires part of H2 (a pattern is expressible as a reusable, validated asset). Remaining M1:
breadth — anchor domain(s) and the rest of the 5–10 patterns. See `../INTENT_TO_SYSTEM_POC.md`.
