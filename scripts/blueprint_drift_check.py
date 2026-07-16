#!/usr/bin/env python3
"""Governance drift check: approved blueprint (the contract) vs deployed fleet state.

This is the enforcement layer that a one-shot design baseline structurally CANNOT provide:
the approved blueprint is the persistent source of truth, and this check fails CI whenever the
running fleet drifts from it — a removed human-approval gate, a swapped model, a shadow agent
deployed without sign-off, or an approved agent missing.

Enforcement mechanism (grounded, not hand-waved): governance gates are bound to the agent that
enforces them via that agent's `metadata.tags` in azure.yaml (tag = `gate:<gate-id>`). The tag
survives into the deployed agent, so `azd ai agent show` reveals whether the gate is still live.

Usage: python blueprint_drift_check.py <blueprint.json> <deployed-state.json>
Exit code: 0 if compliant, 1 if any CRITICAL/HIGH drift (blocks CI).
"""
import json
import re
import sys
from pathlib import Path


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9-]+", "-", s.lower()).strip("-")


def main() -> int:
    if len(sys.argv) < 3:
        print(__doc__)
        return 2
    bp = json.loads(Path(sys.argv[1]).read_text())
    dep = json.loads(Path(sys.argv[2]).read_text())

    mapping = {m["agent_id"]: m["foundry_agent_name"] for m in bp["deployment"]["foundry"]["agent_mapping"]}
    approved = {}  # slug -> approved model deployment
    for a in bp["agents"]:
        name = slug(mapping.get(a["id"], a["name"]))
        approved[name] = a.get("model", {}).get("deployment", "")
    approved_gates = [g["id"] for g in bp["governance"]["gates"]]

    live = {a["name"]: a for a in dep["agents"] if a.get("status") == "active"}
    # Collect the gate ids each live agent enforces. The durable signal is the BLUEPRINT_GATES
    # environment variable on the deployed agent (metadata.tags do NOT survive to Foundry). Accept,
    # in priority order: explicit `gates` list, `env.BLUEPRINT_GATES` (comma-separated), or legacy
    # `tags` of the form `gate:<id>`.
    live_gates = set()
    for a in live.values():
        if isinstance(a.get("gates"), list):
            live_gates.update(a["gates"])
        env = a.get("env") or a.get("environment_variables") or {}
        if env.get("BLUEPRINT_GATES"):
            live_gates.update(g.strip() for g in env["BLUEPRINT_GATES"].split(",") if g.strip())
        for t in a.get("tags", []):
            if t.startswith("gate:"):
                live_gates.add(t[len("gate:"):])

    critical, high, ok = [], [], []

    # 1. Governance gates must be enforced by a live agent (via BLUEPRINT_GATES env var)
    for gid in approved_gates:
        if gid in live_gates:
            ok.append(f"Gate '{gid}' enforced (a live agent declares it via BLUEPRINT_GATES)")
        else:
            critical.append(f"Gate '{gid}' NOT enforced — no live agent declares gate '{gid}'")

    # 2. Shadow agents: deployed but not in the approved blueprint
    for name in live:
        if name not in approved:
            m = live[name].get("model", "?")
            critical.append(f"Shadow agent '{name}' (model {m}) is live but NOT in the approved blueprint")

    # 3. Model drift + 4. missing approved agents
    for name, model in approved.items():
        if name not in live:
            high.append(f"Approved agent '{name}' is not deployed (approved model {model})")
        elif live[name].get("model") != model:
            high.append(f"Model drift on '{name}': live={live[name].get('model')} approved={model}")
        else:
            ok.append(f"Agent '{name}' matches ({model})")

    # Report
    m = bp["meta"]
    print(f"Governance drift report — blueprint {m['id']} v{m['version']} vs deployed project '{dep.get('project','?')}'\n")
    if critical:
        print(f"CRITICAL ({len(critical)}):")
        for c in critical:
            print(f"  \u2717 {c}")
    if high:
        print(f"HIGH ({len(high)}):")
        for h in high:
            print(f"  \u2717 {h}")
    if ok:
        print(f"OK ({len(ok)}):")
        for o in ok:
            print(f"  \u2713 {o}")

    print()
    if critical or high:
        print(f"RESULT: \u274c FAIL — {len(critical)} critical, {len(high)} high. CI gate blocks the deploy.")
        return 1
    print("RESULT: \u2705 PASS — deployed fleet matches the approved blueprint.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
