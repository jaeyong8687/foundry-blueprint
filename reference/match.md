# match — axis values → applicable patterns

**Goal:** given the confirmed `axes` from [interview.md](interview.md), select the applicable
curated patterns from `patterns/lib/*.json` and expose what they cover — and, honestly, what
they don't.

## The matching rule (from `patterns/pattern.schema.json`)

A pattern is **applicable** when:

- **every** condition in `applicability.all_of` holds, **and**
- **at least one** condition in `applicability.any_of` holds.

Within a condition, the intent's value for `axis` must be **in** the condition's `in` set. A
pattern with only `any_of` needs one hit; a pattern with only `all_of` needs all of them.

## Steps

1. **List the library** (ground truth, do not hardcode):

   ```bash
   python patterns/validate_patterns.py --list
   ```

   Then read each `patterns/lib/*.json` you consider.

2. **Evaluate applicability** for every pattern against the confirmed axes. Record, per matched
   pattern: its `id`, and **which axis condition caused the match** (needed for the blueprint's
   provenance and the brief's rationale).

3. **Resolve relationships:**
   - `composes_with` — patterns designed to be merged (expected; keep them).
   - `conflicts_with` — never emit both; if both match, surface the conflict and pick one with a reason.
   - `anti_patterns` — note them; they become "alternatives_considered / rejected" in generate.

4. **Report coverage** back before generating:

   | Matched patterns | Triggering axis | Composes with |
   |------------------|-----------------|----------------|
   | `TOPO-…` | `topic_breadth=multi` | GATE-…, MODEL-… |

## Honesty gate (do not skip — this is the moat's integrity)

The library is deliberately **small**. If the intent's load-bearing axes are **not** covered by
any pattern:

- **Say so explicitly.** e.g. "No curated pattern covers `input_shape=document` extraction yet."
- Offer two honest paths: (a) proceed with an **uncurated, clearly-flagged** decision the
  architect must scrutinize, or (b) stop and curate a pattern first.
- **Never invent a pattern or a rationale to fill the gap.** A fabricated moat is exactly the
  "plausible-but-wrong generator" failure this product exists to beat.

Output: the confirmed matched-pattern set (+ flagged gaps) → hand to [generate.md](generate.md).
