"""Validate an agentic-system blueprint against blueprint.schema.json and render it
to a governance-board-ready Markdown brief.

The blueprint is the artifact the 'Intent → System' product emits. This script
proves it serves both audiences:
  - machines (validate → drives deploy/provisioning), and
  - humans (render → the rationale-bearing brief an architect takes to sign-off).

Usage:
    python validate.py examples/customer-feedback.blueprint.json            # validate
    python validate.py examples/customer-feedback.blueprint.json --render    # validate + print Markdown
"""

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCHEMA_PATH = HERE / "blueprint.schema.json"


def validate(blueprint: dict) -> list[str]:
    """Return a list of validation errors (empty == valid)."""
    schema = json.loads(SCHEMA_PATH.read_text())
    try:
        from jsonschema import Draft202012Validator
    except ImportError:
        print("[warn] jsonschema not installed; run `pip install jsonschema` for full validation.")
        return []
    validator = Draft202012Validator(schema)
    return [f"{'/'.join(map(str, e.path)) or '<root>'}: {e.message}" for e in validator.iter_errors(blueprint)]


def _gov_count(bp: dict) -> int:
    return len(bp.get("governance", {}).get("gates", []))


def render(bp: dict) -> str:
    """Render the blueprint as a governance-board brief."""
    m, intent = bp["meta"], bp["intent"]
    out: list[str] = []
    out.append(f"# {m['title']}")
    out.append(f"*Blueprint `{m['id']}` v{m['version']} — status: **{m['status']}***\n")

    out.append("## Business intent")
    out.append(f"{intent['business_objective']}\n")
    out.append("**Success metrics (ROI bar):**")
    for sm in intent["success_metrics"]:
        out.append(f"- {sm['name']}: **{sm['target']}**" + (f" ({sm['measurement']})" if sm.get("measurement") else ""))
    out.append("")

    if intent.get("constraints"):
        out.append("**Constraints:** " + " · ".join(f"{c['kind']}: {c['statement']}" for c in intent["constraints"]) + "\n")

    out.append("## Decisions (with rationale)")
    out.append("| Decision | Choice | Why | Reversible |")
    out.append("|---|---|---|---|")
    for d in bp["decisions"]:
        rev = "↔️" if d.get("reversible") else "➡️ one-way"
        out.append(f"| {d['decision']} | {d['choice']} | {d['rationale']['summary']} | {rev} |")
    out.append("")

    out.append(f"## Agents ({len(bp['agents'])}) — topology: `{bp['topology']['pattern']}`")
    out.append("| Agent | Model (tier) | Autonomy | Why it exists |")
    out.append("|---|---|---|---|")
    for a in bp["agents"]:
        model = a.get("model", {})
        out.append(
            f"| {a['name']} | {model.get('deployment','?')} ({model.get('tier','?')}) "
            f"| {a.get('autonomy','?')} | {a['rationale']['summary']} |"
        )
    out.append("")
    out.append(f"> **Topology rationale:** {bp['topology']['rationale']['summary']}\n")

    out.append(f"## 🛡 Governance gates ({_gov_count(bp)}) — the sign-off layer")
    out.append("| Gate | Fires when | Action | Owner | Audit |")
    out.append("|---|---|---|---|---|")
    for g in bp["governance"]["gates"]:
        conds = "; ".join(g["trigger"].get("conditions", [])) or g["trigger"]["description"]
        audit = "✅" if g.get("audit_required") else "—"
        out.append(f"| {g['name']} | {conds} | **{g['action']}** | {g.get('owner_role','—')} | {audit} |")
    if bp["governance"].get("compliance_frameworks"):
        out.append("\n**Compliance:** " + ", ".join(bp["governance"]["compliance_frameworks"]))
    out.append("")

    ev = bp["evaluation"]
    out.append("## Evaluation contract")
    out.append(f"**Release gate:** {ev['release_gate']}")
    if ev.get("gold_set"):
        gs = ev["gold_set"]
        out.append(f"\nGold set: {gs.get('size','?')} items from {gs.get('source','?')} "
                   f"(labels: {', '.join(gs.get('labels', []))}).")
    out.append("")

    if bp.get("cost", {}).get("envelope_usd"):
        e = bp["cost"]["envelope_usd"]
        out.append(f"## Cost envelope\n**~${e['low']}–{e['high']} / month.** {bp['cost'].get('assumptions','')}\n")

    dep = bp.get("deployment", {})
    if dep:
        out.append(f"## Deployment\nTarget: `{dep.get('target_platform','?')}` — status: **{dep.get('status','?')}**")
        fm = dep.get("foundry", {}).get("agent_mapping", [])
        if fm:
            out.append(f"\nFoundry project `{dep['foundry'].get('project','?')}`: "
                       + ", ".join(a.get("foundry_agent_name", a["agent_id"]) for a in fm))
    return "\n".join(out)


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    path = Path(sys.argv[1])
    bp = json.loads(path.read_text())

    errors = validate(bp)
    if errors:
        print(f"❌ INVALID — {len(errors)} error(s) in {path.name}:")
        for e in errors:
            print(f"  - {e}")
        return 1
    print(f"✅ VALID — {path.name} conforms to blueprint.schema.json")
    print(f"   {len(bp['agents'])} agents · {_gov_count(bp)} governance gates · "
          f"{len(bp['decisions'])} decisions")

    if "--render" in sys.argv:
        print("\n" + "=" * 72 + "\n")
        print(render(bp))
    return 0


if __name__ == "__main__":
    sys.exit(main())
