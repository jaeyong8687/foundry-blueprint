#!/usr/bin/env python3
"""Self-test for the `blueprint` skill — run this after installing it into any agent to confirm the
whole deterministic slice reproduces the designed experience, no LLM key and no Azure required.

It exercises every runnable asset from wherever it lives (all paths resolve relative to this file,
so cwd does not matter): pattern validation, blueprint schema validation of every example,
BLUEPRINT.md rendering, azure.yaml scaffolding, governance drift-check (clean + drifted), and the
review->org-rule capture loop.

Usage:  python scripts/selftest.py        (exit 0 = all good; non-zero = a check failed)
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent
PY = sys.executable
results = []


def check(name, ok, detail=""):
    results.append((name, ok, detail))
    print(f"  {'✅' if ok else '❌'} {name}" + (f" — {detail}" if detail and not ok else ""))


def run(*args):
    """Run a skill script; return (rc, stdout+stderr)."""
    p = subprocess.run([PY, *[str(a) for a in args]], capture_output=True, text=True)
    return p.returncode, (p.stdout + p.stderr)


def main():
    print(f"blueprint skill self-test  (skill root: {SKILL})\n")

    # 0. dependencies
    try:
        import jsonschema  # noqa: F401
        check("dependency: jsonschema", True)
    except ImportError:
        check("dependency: jsonschema", False, "pip install -r requirements.txt")
    try:
        import yaml  # noqa: F401
        check("dependency: pyyaml", True)
    except ImportError:
        check("dependency: pyyaml", False, "pip install -r requirements.txt")

    examples = sorted((SKILL / "blueprint" / "examples").glob("*.blueprint.json"))
    check("examples present", len(examples) >= 1, f"found {len(examples)}")

    # 1. patterns validate
    rc, out = run(SKILL / "patterns" / "validate_patterns.py", "--list")
    check("patterns validate", rc == 0 and "VALID" in out, out.strip().splitlines()[:1])

    # 2. every example validates against the schema
    for ex in examples:
        rc, out = run(SKILL / "blueprint" / "validate.py", ex)
        check(f"validate {ex.name}", rc == 0 and "VALID" in out, out.strip())

    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        ex = examples[0]
        # 3. render BLUEPRINT.md
        md = td / "out.BLUEPRINT.md"
        rc, out = run(SKILL / "scripts" / "render_blueprint.py", ex, md)
        ok = rc == 0 and md.exists() and "```mermaid" in md.read_text()
        check("render BLUEPRINT.md (with mermaid)", ok, out.strip())

        # 4. scaffold azure.yaml
        outdir = td / "scaf"
        rc, out = run(SKILL / "scripts" / "blueprint_to_scaffold.py", ex, outdir)
        ok = rc == 0 and (outdir / "azure.yaml").exists() and (outdir / "GOVERNANCE.md").exists()
        check("scaffold azure.yaml + tree", ok, out.strip())

        # 5. drift-check: clean deployed state built from the example -> PASS
        bp = json.loads(ex.read_text())
        entry = bp["topology"]["entry_agent"]
        gate_ids = [g["id"] for g in bp["governance"]["gates"]]
        mapping = {m["agent_id"]: m["foundry_agent_name"] for m in bp["deployment"]["foundry"]["agent_mapping"]}

        def slug(s):
            import re
            return re.sub(r"[^a-z0-9-]+", "-", s.lower()).strip("-")

        agents = []
        for a in bp["agents"]:
            row = {"name": slug(mapping.get(a["id"], a["name"])), "status": "active",
                   "model": a.get("model", {}).get("deployment", ""), "env": {}}
            if a["id"] == entry:
                row["env"]["BLUEPRINT_GATES"] = ",".join(gate_ids)
            agents.append(row)
        clean = td / "clean.json"
        clean.write_text(json.dumps({"project": "selftest", "agents": agents}))
        rc, out = run(SKILL / "scripts" / "blueprint_drift_check.py", ex, clean)
        check("drift-check clean -> PASS", rc == 0 and "PASS" in out, out.strip().splitlines()[-1:])

        # 6. drift-check: drifted state (gate removed + shadow agent) -> FAIL (exit 1)
        drifted = json.loads(clean.read_text())
        for a in drifted["agents"]:
            a["env"] = {}  # strip gate bindings
        drifted["agents"].append({"name": "shadow-agent", "status": "active", "model": "gpt-4.1", "env": {}})
        dfile = td / "drift.json"
        dfile.write_text(json.dumps(drifted))
        rc, out = run(SKILL / "scripts" / "blueprint_drift_check.py", ex, dfile)
        check("drift-check drifted -> FAIL (exit 1)", rc == 1 and "FAIL" in out, out.strip().splitlines()[-1:])

        # 7. capture_from_review -> writes an org rule (to a temp dir, not the skill's)
        reviews = sorted((SKILL / "reviews").glob("*.json"))
        if reviews:
            orgdir = td / "org"
            rc, out = run(SKILL / "scripts" / "capture_from_review.py", reviews[0], orgdir)
            ok = rc == 0 and any(orgdir.glob("ORG-RULE-*.json"))
            check("capture review -> org rule", ok, out.strip())
        else:
            check("capture review -> org rule", False, "no reviews/ fixtures")

    passed = sum(1 for _, ok, _ in results if ok)
    total = len(results)
    print(f"\n{'✅ ALL PASS' if passed == total else '❌ FAILED'}: {passed}/{total} checks")
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
