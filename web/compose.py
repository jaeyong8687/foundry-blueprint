"""Deterministic generate: intent + axes + matched curated patterns -> a VALID blueprint.json.

No LLM. This is the honest MVP skeleton: it composes the matched patterns' fragments (topology,
gates, model tiering) with sensible seeded agents, and stays truthful about coverage gaps. A real
deployment layers LLM judgment on top (richer agents, filled security/risks/nfr). The renderer's
⚠️ warnings then show the architect exactly what still needs filling.
"""
import json
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent
LIB = SKILL / "patterns" / "lib"


def load_patterns():
    return [json.loads(p.read_text()) for p in sorted(LIB.glob("*.json"))]


def match(axes):
    """Return (matched_patterns, why) evaluating each curated pattern's applicability."""
    def cond_ok(c):
        return axes.get(c["axis"]) in c["in"]

    matched, why = [], {}
    for p in load_patterns():
        ap = p["applicability"]
        all_ok = all(cond_ok(c) for c in ap.get("all_of", [])) if ap.get("all_of") else True
        any_ok = any(cond_ok(c) for c in ap.get("any_of", [])) if ap.get("any_of") else True
        if all_ok and any_ok:
            matched.append(p)
            hits = [f"{c['axis']}={axes.get(c['axis'])}" for c in ap.get("all_of", []) + ap.get("any_of", []) if cond_ok(c)]
            why[p["id"]] = hits
    return matched, why


def _has(matched, prefix):
    return any(p["id"].startswith(prefix) for p in matched)


def compose(intent_text, axes, matched):
    """Build a schema-valid blueprint.json from the intent, axes, and matched patterns."""
    ids = [p["id"] for p in matched]
    multi = axes.get("topic_breadth") == "multi"
    tiered = _has(matched, "MODEL-COST-TIER")
    hitl = _has(matched, "GATE-HITL")
    bulk, esc = "gpt-4.1-mini", "gpt-4.1"

    def R(summary, alts=None):
        r = {"summary": summary}
        if alts:
            r["alternatives_considered"] = alts
        return r

    # --- agents + topology (single_agent vs supervisor_specialists) ---
    if multi:
        pattern = "supervisor_specialists"
        agents = [
            {"id": "a-supervisor", "name": "Supervisor",
             "role": "Entry point; classifies each item and routes it to a specialist, and enforces guardrails.",
             "model": {"deployment": bulk, "tier": "bulk", "rationale": R("Routing is light reasoning; the fast tier fits.")},
             "autonomy": "gated",
             "rationale": R("A supervisor isolates orchestration/guardrails from specialist logic and routes multi-topic input.",
                            [{"option": "Single agent with all tools", "rejected_because": "Mixes concerns; hard to evaluate or cost-tier."}])},
            {"id": "a-primary", "name": "PrimarySpecialist",
             "role": "Handles the most common request type end-to-end.",
             "model": {"deployment": bulk, "tier": "bulk", "rationale": R("High-volume, routine handling on the cheap tier.")},
             "autonomy": "full_auto",
             "rationale": R("Isolating the primary path makes it independently measurable and tunable.")},
            {"id": "a-secondary", "name": "SecondarySpecialist",
             "role": "Handles a second distinct request type.",
             "model": {"deployment": bulk, "tier": "bulk", "rationale": R("Distinct concern; separate agent keeps it evaluable.")},
             "autonomy": "full_auto",
             "rationale": R("A separate specialist for a distinct topic avoids one agent mixing unrelated jobs.")},
        ]
        edges = [
            {"from": "a-supervisor", "to": "a-primary", "kind": "delegates_to"},
            {"from": "a-supervisor", "to": "a-secondary", "kind": "delegates_to"},
        ]
        entry = "a-supervisor"
        if tiered:
            agents.append({
                "id": "a-senior", "name": "SeniorSpecialist",
                "role": "Handles hard, sensitive, or low-confidence items on the stronger model.",
                "model": {"deployment": esc, "tier": "escalation", "rationale": R("Hard/sensitive minority justifies a stronger model.")},
                "autonomy": "gated",
                "rationale": R("Quality where it matters; only the hard minority pays the premium cost.")})
            edges.append({"from": "a-supervisor", "to": "a-senior", "kind": "escalates_to", "condition": "sensitive OR confidence < 0.7"})
        topo_summary = "A supervisor routing to focused specialists fits multi-topic input and enables confidence-based escalation."
        topo_alts = [{"option": "single_agent", "rejected_because": "Multi-topic input; one agent mixes concerns."}]
    else:
        pattern = "single_agent"
        agents = [{
            "id": "a-agent", "name": "Agent",
            "role": "Handles the task end-to-end with its tools; single-topic, so no specialist split is warranted.",
            "model": {"deployment": esc if axes.get("decision_stakes") == "high" else bulk,
                      "tier": "escalation" if axes.get("decision_stakes") == "high" else "bulk",
                      "rationale": R("Single-topic task; model tier follows the stakes.")},
            "autonomy": "gated" if hitl else "full_auto",
            "rationale": R("One accountable agent fits a single-topic task; splitting into specialists would add orchestration overhead for no gain.",
                           [{"option": "supervisor_specialists", "rejected_because": "Single-topic; routing adds cost/nondeterminism the curated pattern warns against."}])}]
        edges = []
        entry = "a-agent"
        topo_summary = "A single agent with tools fits a single-topic task better than any multi-agent topology."
        topo_alts = [{"option": "supervisor_specialists", "rejected_because": "Single-topic; no independent sub-task to isolate."}]

    # --- decisions (model tiering if MODEL matched) ---
    decisions = []
    if tiered:
        decisions.append({
            "id": "model-cost-tiering", "decision": "Model routing strategy",
            "choice": f"Cost-tiered: {bulk} for routine items, {esc} for hard/sensitive items.",
            "reversible": True,
            "rationale": R("Most items are routine and cheap; a minority are hard and worth a stronger model.",
                           [{"option": "single strong model", "rejected_because": "Premium cost on the easy majority."},
                            {"option": "single cheap model", "rejected_because": "Fails the hard/sensitive minority."}])})
    decisions.append({
        "id": "d-decomposition", "decision": "Agent decomposition",
        "choice": f"{pattern.replace('_', ' ')} topology.",
        "reversible": True,
        "rationale": R(topo_summary, topo_alts)})

    # --- governance gates (HITL if GATE matched; else a light review note) ---
    gates = []
    if hitl:
        gates.append({
            "id": "hitl-high-stakes", "name": "Human approval for high-stakes items",
            "trigger": {"description": "High-stakes, irreversible, or low-confidence items require human approval before any outbound action.",
                        "conditions": ["decision_stakes == high", "confidence < 0.7", "irreversible action"]},
            "action": "require_human_approval", "owner_role": "Reviewer", "audit_required": True,
            "rationale": R("Irreversible/regulated actions must pause for human sign-off; post-hoc audit can't undo harm.")})
    else:
        gates.append({
            "id": "g-review", "name": "Lightweight human review",
            "trigger": {"description": "Low-stakes, reversible outputs get spot review rather than a hard gate.", "conditions": ["always"]},
            "action": "log_only", "owner_role": "Operations", "audit_required": False,
            "rationale": R("Stakes are low and actions reversible; a heavy approval gate would add friction for little risk.")})

    # --- honest coverage note for uncovered load-bearing axes ---
    flagged = []
    if axes.get("input_shape") in ("document", "multimodal"):
        flagged.append("document/multimodal extraction")
    if axes.get("latency_sla") == "realtime":
        flagged.append("realtime voice/streaming stack")
    if not matched:
        flagged.append("no curated pattern matched — the whole design is uncurated and rests on human judgment")

    bp = {
        "meta": {
            "id": "bp-" + "-".join((intent_text.lower().split() + ["system"])[:3]).strip("-").replace("/", "-") or "bp-system",
            "title": (intent_text[:70] + "…") if len(intent_text) > 70 else (intent_text or "Agentic System"),
            "version": "1.0.0", "status": "draft",
            "created_at": "2026-07-15T00:00:00Z", "updated_at": "2026-07-15T00:00:00Z",
            "authors": ["web-mvp@blueprint"],
            "provenance": {
                "generated_by": "blueprint web MVP (deterministic compose, no LLM)",
                "reference_patterns": ids,
                "interview_summary": "Axes: " + ", ".join(f"{k}={v}" for k, v in axes.items())
                + (". FLAGGED (uncurated): " + "; ".join(flagged) if flagged else "."),
            },
        },
        "intent": {
            "business_objective": intent_text or "Design an agentic system for the stated intent.",
            "success_metrics": [
                {"name": "Primary quality metric", "target": "team-set", "measurement": "define with the team"},
                {"name": "Human-handoff appropriateness", "target": "team-set", "measurement": "handoffs a human agrees needed one"},
            ],
        },
        "decisions": decisions,
        "agents": agents,
        "topology": {"pattern": pattern, "entry_agent": entry, "edges": edges, "rationale": R(topo_summary, topo_alts)},
        "governance": {"gates": gates, "compliance_frameworks": (["applicable regulation"] if axes.get("regulatory_regime") == "regulated" else [])},
        "evaluation": {
            "gold_set": {"size": 40, "source": "labeled historical items", "labels": ["outcome"]},
            "metrics": [{"name": "Quality", "target": "team-set", "measurement": "vs gold set"}],
            "release_gate": "Quality >= team-set on the gold set AND human-handoff recall high",
            "continuous": True,
        },
        "deployment": {
            "target_platform": "foundry_agents",
            "foundry": {"project": "jy-blueprint",
                        "agent_mapping": [{"agent_id": a["id"], "foundry_agent_name": a["name"]} for a in agents]},
            "status": "not_deployed",
        },
    }
    return bp, flagged
