#!/usr/bin/env python3
"""Deterministically scaffold a Foundry azd project from a validated blueprint.json.

Tests the H3 bridge: does a design artifact (plan) auto-scaffold Foundry resources?

Emits, into <out>/:
  - azure.yaml            : services.ai-project.deployments[] (models, provisioned by
                            `azd provision`) + one services.<agent> block per hosted agent
                            (registered by `azd deploy`). This is the real azd scaffold spine.
  - src/<agent>/main.py   : agent-as-server stub per agent (code-gen fills the logic)
  - src/<agent>/requirements.txt
  - .env.example
  - GOVERNANCE.md         : topology + gates the blueprint carries but azure.yaml CANNOT hold
                            (the honest boundary — must be wired in agent code)

Usage: python blueprint_to_scaffold.py <blueprint.json> <out_dir>
"""
import json
import re
import sys
from pathlib import Path

import yaml

# Known model API versions; anything unlisted is flagged for architect confirmation.
MODEL_VERSIONS = {
    "gpt-4.1": "2025-04-14",
    "gpt-4.1-mini": "2025-04-14",
    "gpt-4o": "2024-11-20",
    "gpt-4o-mini": "2024-07-18",
}
TIER_RESOURCES = {
    "escalation": {"cpu": "1", "memory": "2Gi"},
    "bulk": {"cpu": "0.5", "memory": "1Gi"},
}


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9-]+", "-", s.lower()).strip("-")


def main() -> int:
    if len(sys.argv) < 3:
        print(__doc__)
        return 2
    bp = json.loads(Path(sys.argv[1]).read_text())
    out = Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)

    agents = bp["agents"]
    mapping = {m["agent_id"]: m["foundry_agent_name"] for m in bp["deployment"]["foundry"]["agent_mapping"]}

    # 1. Dedup model deployments across agents -> ai-project.deployments[]
    models = {}
    for a in agents:
        dep = a.get("model", {}).get("deployment")
        if dep:
            models[dep] = a["model"].get("tier", "bulk")

    to_confirm = []
    deployments = []
    for name, _tier in sorted(models.items()):
        ver = MODEL_VERSIONS.get(name)
        if ver is None:
            ver = "CONFIRM-VERSION"
            to_confirm.append(name)
        deployments.append({
            "name": name,
            "model": {"format": "OpenAI", "name": name, "version": ver},
            "sku": {"name": "GlobalStandard", "capacity": 50},
        })

    services = {"ai-project": {"host": "azure.ai.project", "deployments": deployments}}

    # Gates are enforced by the entry/supervisor agent. Bind them via an ENVIRONMENT VARIABLE
    # (BLUEPRINT_GATES) because that is what survives into the deployed Foundry agent definition —
    # metadata.tags on the azure.yaml service block is NOT persisted (Foundry owns top-level
    # metadata). Verified end-to-end: the deployed agent keeps environment_variables, drops tags.
    # We still write metadata.tags for human readability in azure.yaml, but the enforceable signal
    # that blueprint_drift_check.py reads is the env var.
    entry_slug = slug(mapping.get(bp["topology"]["entry_agent"], bp["topology"]["entry_agent"]))
    gate_ids = [g["id"] for g in bp["governance"]["gates"]]
    gate_tags = [f"gate:{g}" for g in gate_ids]

    # 2. One hosted-agent service block per agent
    for a in agents:
        aid = a["id"]
        svc = slug(mapping.get(aid, a["name"]))
        dep = a.get("model", {}).get("deployment", "")
        tier = a.get("model", {}).get("tier", "bulk")
        env_vars = [
            {"name": "AZURE_AI_MODEL_DEPLOYMENT_NAME", "value": "${AZURE_AI_MODEL_DEPLOYMENT_NAME_" + svc.replace('-', '_').upper() + "}"},
        ]
        if svc == entry_slug and gate_ids:
            env_vars.append({"name": "BLUEPRINT_GATES", "value": ",".join(gate_ids)})
        block = {
            "project": f"src/{svc}",
            "host": "azure.ai.agent",
            "language": "python",
            "uses": ["ai-project"],
            "kind": "hosted",
            "name": svc,
            "description": a.get("role", a["name"]),
            "codeConfiguration": {
                "runtime": "python_3_13",
                "entryPoint": "main.py",
                "dependencyResolution": "remote_build",
            },
            "container": {"resources": dict(TIER_RESOURCES.get(tier, TIER_RESOURCES["bulk"]))},
            "environmentVariables": env_vars,
            "protocols": [{"protocol": "responses", "version": "2.0.0"}],
        }
        if svc == entry_slug and gate_tags:
            block["metadata"] = {"tags": gate_tags}
        services[svc] = block

    azure_yaml = {
        "requiredVersions": {"extensions": {"azure.ai.agents": ">=1.0.0-beta.4"}},
        "name": slug(bp["meta"]["id"]),
        "metadata": {"template": "blueprint@0.1.0"},
        "services": services,
        "infra": {"provider": "microsoft.foundry"},
    }
    text = yaml.safe_dump(azure_yaml, sort_keys=False, default_flow_style=False, width=100)
    (out / "azure.yaml").write_text(text)
    # round-trip parse to prove validity
    yaml.safe_load(text)

    # 3. Per-agent project skeleton
    for a in agents:
        svc = slug(mapping.get(a["id"], a["name"]))
        d = out / "src" / svc
        d.mkdir(parents=True, exist_ok=True)
        role = a.get("role", a["name"]).replace('"', "'")
        (d / "main.py").write_text(
            "import os\n"
            "from dotenv import load_dotenv\n"
            "load_dotenv(override=True)\n\n"
            f'# Agent: {a["name"]} (tier: {a.get("model",{}).get("tier","")})\n'
            f'INSTRUCTIONS = """{role}"""\n\n'
            "MODEL = os.environ['AZURE_AI_MODEL_DEPLOYMENT_NAME']\n\n"
            "# TODO(code-gen): build the ChatAgent/Workflow with Microsoft Agent Framework,\n"
            "# wire tools, then host via `from_agent_framework(agent).run()` (agent-as-server).\n"
            "# Topology + HITL gate: see ../../GOVERNANCE.md — NOT expressible in azure.yaml.\n"
        )
        (d / "requirements.txt").write_text(
            "agent-framework-azure-ai==1.0.0b260107\n"
            "agent-framework-core==1.0.0b260107\n"
            "azure-ai-agentserver-agentframework==1.0.0b10\n"
            "azure-ai-agentserver-core==1.0.0b10\n"
            "python-dotenv\n"
        )

    # 4. .env.example (one model-deployment var per agent service)
    env_lines = ["AZURE_AI_PROJECT_ENDPOINT=<project-endpoint>"]
    for a in agents:
        svc = slug(mapping.get(a["id"], a["name"]))
        var = "AZURE_AI_MODEL_DEPLOYMENT_NAME_" + svc.replace('-', '_').upper()
        env_lines.append(f"{var}={a.get('model',{}).get('deployment','')}")
    (out / ".env.example").write_text("\n".join(env_lines) + "\n")

    # 5. GOVERNANCE.md — what the blueprint carries that azure.yaml CANNOT (the boundary)
    g = ["# Governance & topology (must be wired in agent code — not expressible in azure.yaml)\n"]
    t = bp["topology"]
    g.append(f"## Topology: `{t['pattern']}` (entry: {t['entry_agent']})")
    for e in t.get("edges", []):
        cond = f" — when: {e['condition']}" if e.get("condition") else ""
        g.append(f"- {e['from']} --{e['kind']}--> {e['to']}{cond}")
    g.append("\n## Governance gates (enforce in code)")
    for gate in bp["governance"]["gates"]:
        conds = "; ".join(gate["trigger"].get("conditions", []))
        g.append(f"- **{gate['name']}** → `{gate['action']}` (owner: {gate.get('owner_role','-')}, audit: {gate.get('audit_required')})")
        g.append(f"    fires when: {conds}")
    (out / "GOVERNANCE.md").write_text("\n".join(g) + "\n")

    # Summary
    print(f"✅ Scaffolded azd project into {out}/")
    print(f"   azure.yaml: 1 ai-project ({len(deployments)} model deployment(s)) + {len(agents)} hosted-agent service(s)")
    print(f"   model deployments: {', '.join(sorted(models))}")
    print(f"   src/: {len(agents)} agent skeleton(s)")
    if to_confirm:
        print(f"   ⚠️  model version to CONFIRM with architect: {', '.join(to_confirm)}")
    print(f"   ℹ️  topology + {len(bp['governance']['gates'])} gate(s) -> GOVERNANCE.md (azure.yaml can't hold them)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
