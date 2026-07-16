# learn — architect reviews teach the library the org's judgment

The curated library ships deliberately small and generic. Its real value compounds only if it
**learns the organization's private judgment** over time. Every architect review at the sign-off
gate ([review.md](review.md) Step 2) is a teaching signal: a **reject** or an **edit** encodes a
decision the generic library did not have. Capturing those makes the next relevant design inherit
the org's judgment automatically — something a stateless, one-shot baseline can never do.

## The loop

```
blueprint (draft) → architect review (approve / reject / edit per node)
   → capture_from_review.py → patterns/org/ORG-RULE-*.json  (occurrences++, confidence promoted)
   → future match also loads patterns/org/* → the org rule fires on the next matching intent
```

A rule seen **once** is `provisional`; seen **twice or more** across reviews it is promoted to
`established` — the org has repeatedly made this call, so it is now judgment, not a one-off.

## Review record format

```json
{
  "blueprint": "bp-expense-approval",
  "reviewer": "finance-architect",
  "date": "2026-07-05",
  "decisions": [
    { "node": "agent:a-approval", "action": "reject",
      "reason": "Vendor payments over $200 need a second-agent fraud check; we were burned by vendor fraud.",
      "learn": { "kind": "gate", "target": "vendor-fraud-check",
                 "name": "Vendor fraud second-agent check",
                 "domain": ["expense"], "condition": "payee_type == vendor AND amount > 200",
                 "action": "require_second_agent_review" } }
  ]
}
```

Only decisions carrying a `learn` block become rules; a plain `approve` is just a confidence
signal on the already-matched patterns.

## Capture

```bash
python scripts/capture_from_review.py <review.json>      # writes/updates patterns/org/ORG-RULE-*.json
```

## Use in match

When running [match.md](match.md), also load `patterns/org/*.json`. An org rule is applicable when
the intent's `domain` is in the rule's `scope.domain` **and** the rule's `scope.condition` holds
against the intent context. Applicable org rules inject their `requires` (e.g., an extra gate or
agent) into the design — so the org's learned decision is applied without anyone re-explaining it.

## Honest limits

- **Garbage in, garbage rule.** A sloppy `learn` block yields a bad rule. Capture is assistive;
  a human still curates `patterns/org/` — treat `provisional` rules as candidates, not law.
- **Do not fabricate.** Only capture what a reviewer actually decided. An invented org rule is the
  same "fabricated moat" failure the [match honesty gate](match.md) exists to prevent.
