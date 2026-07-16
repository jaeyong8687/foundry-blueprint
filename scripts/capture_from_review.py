#!/usr/bin/env python3
"""Capture an architect's review decisions into the org's learned pattern library.

This is the compounding moat a stateless baseline cannot have: every review (a reject or an edit
at the sign-off gate) teaches the library the ORG's private judgment, so future designs inherit
it. Rules learned twice or more are promoted from `provisional` to `established`.

A review record lists decisions; those carrying a `learn` block become or reinforce an org rule
under patterns/org/. Usage:

    python capture_from_review.py <review.json> [org_dir=patterns/org]
"""
import json
import re
import sys
from pathlib import Path


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9-]+", "-", s.lower()).strip("-")


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    review = json.loads(Path(sys.argv[1]).read_text())
    # Default to THIS skill's patterns/org (resolved relative to the script), so capture works no
    # matter what the current working directory is when the skill runs in another agent.
    default_org = Path(__file__).resolve().parent.parent / "patterns" / "org"
    org_dir = Path(sys.argv[2]) if len(sys.argv) > 2 else default_org
    org_dir.mkdir(parents=True, exist_ok=True)

    prov = {"blueprint": review.get("blueprint"), "reviewer": review.get("reviewer"), "date": review.get("date")}
    captured = []
    for d in review.get("decisions", []):
        learn = d.get("learn")
        if not learn:
            continue
        rid = f"ORG-RULE-{slug(learn['target']).upper()}-001"
        path = org_dir / f"{rid}.json"
        reason = d.get("reason", "")
        if path.exists():
            rule = json.loads(path.read_text())
            rule["occurrences"] += 1
            rule["scope"]["domain"] = sorted(set(rule["scope"]["domain"]) | set(learn.get("domain", [])))
            rule["provenance"].append({**prov, "reason": reason})
            if reason and reason not in rule["rationale"]["source_reasons"]:
                rule["rationale"]["source_reasons"].append(reason)
            rule["confidence"] = "established" if rule["occurrences"] >= 2 else "provisional"
            action = "reinforced"
        else:
            rule = {
                "id": rid,
                "kind": "org-rule",
                "learned": True,
                "occurrences": 1,
                "confidence": "provisional",
                "scope": {"domain": learn.get("domain", []), "condition": learn.get("condition", "")},
                "requires": {
                    "kind": learn.get("kind", "gate"),
                    "id": learn["target"],
                    "name": learn.get("name", learn["target"]),
                    "action": learn.get("action", ""),
                },
                "rationale": {
                    "summary": f"Org-specific rule learned from architect review: {learn.get('name', learn['target'])}.",
                    "source_reasons": [reason] if reason else [],
                },
                "provenance": [{**prov, "reason": reason}],
            }
            action = "created"
        path.write_text(json.dumps(rule, indent=2) + "\n")
        captured.append((rid, action, rule["occurrences"], rule["confidence"]))

    if not captured:
        print("No `learn` decisions in this review — nothing captured.")
        return 0
    print(f"Captured from review of '{review.get('blueprint')}' by {review.get('reviewer')}:")
    for rid, action, occ, conf in captured:
        print(f"  {action}: {rid}  (occurrences={occ}, confidence={conf})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
