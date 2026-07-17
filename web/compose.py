"""Deterministic generate: intent + axes + matched curated patterns + enterprise answers -> a VALID
blueprint.json.

No LLM. This is the honest MVP skeleton: it composes the matched patterns' fragments (topology,
gates, model tiering) with sensible seeded agents, threads the first-class enterprise answers
(cost sensitivity -> per-agent model tiers + a budget constraint; model availability -> a constraint;
data sourcing -> a data block), and stays truthful about coverage gaps. A real deployment layers LLM
judgment on top (richer agents, filled security/risks/nfr). The renderer's ⚠️ warnings then show the
architect exactly what still needs filling.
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


# Per-agent model defaults by cost sensitivity (models.md: the cheapest model that clears each
# workload's bar). `route` = router/classifier, `bulk` = routine/grounded specialists, `esc` =
# hard-reasoning escalation. The router is kept cheaper than the specialists so the fleet is
# actually differentiated (models.md rule #1) rather than one blanket model everywhere.
COST_TIERS = {
    "cheap":    {"route": "gpt-4.1-nano", "bulk": "gpt-4.1-nano", "esc": "gpt-4.1-mini"},
    "balanced": {"route": "gpt-4.1-nano", "bulk": "gpt-4.1-mini", "esc": "gpt-4.1"},
    "accuracy": {"route": "gpt-4.1-mini", "bulk": "gpt-4.1-mini", "esc": "gpt-4.1"},
    "ceiling":  {"route": "gpt-4.1-nano", "bulk": "gpt-4.1-mini", "esc": "gpt-4.1"},
}

# Budget posture (-> an intent.constraints `budget` entry) per cost-sensitivity answer.
_BUDGET = {
    "cheap": "Cost-first: keep spend as low as possible, accepting some accuracy loss — routine work on the cheapest models, no premium tier.",
    "balanced": "Balance cost and accuracy: cheap models for routine/volume work, a premium model only for the hard-reasoning minority.",
    "accuracy": "Accuracy first, cost secondary: stronger models are allowed where they measurably improve outcomes.",
    "ceiling": "Hard monthly cost ceiling — the design must fit a fixed budget envelope; confirm the number with finance and reflect it against the estimate.",
}
# Model-availability answer -> an intent.constraints entry (residency maps to data_residency).
_MODEL_AVAIL = {
    "standard": ("model_availability", "Standard Azure OpenAI (gpt-4.1 family) is available; the per-agent recommendations use it."),
    "default": ("model_availability", "No stated model restriction — the per-agent models are recommended defaults to confirm at sign-off."),
    "approved_only": ("model_availability", "Only specific approved models may be used — re-map each per-agent recommendation onto the allowed set before approval."),
    "residency": ("data_residency", "Data-residency limits constrain usable regions/models — verify each recommended model is available in-region before approval."),
}
# Data-sourcing answer -> a `data` block (sources / stores / pipeline / lineage).
_DATA = {
    "kb": {
        "sources": [{"name": "Existing docs / knowledge base", "kind": "document", "phase": "phase 1"}],
        "stores": [{"name": "Azure AI Search index", "purpose": "RAG retrieval over existing docs/KB to ground answers."}],
        "pipeline_stages": ["ingest input", "understand", "retrieve (RAG)", "act or answer", "log outcome"],
        "lineage": "Input -> understand -> retrieve from the KB (RAG) -> answer/act -> log.",
    },
    "db": {
        "sources": [{"name": "Application database / data lake", "kind": "structured", "phase": "phase 1"}],
        "stores": [{"name": "Application DB / data lake", "purpose": "System-of-record data the agent reads and writes."}],
        "pipeline_stages": ["ingest input", "understand", "query DB / data lake", "act or answer", "log outcome"],
        "lineage": "Input -> understand -> query the database / data lake -> answer/act -> log.",
    },
    "api": {
        "sources": [{"name": "External system (live API)", "kind": "api", "phase": "phase 1"}],
        "pipeline_stages": ["ingest input", "understand", "call external API", "act or answer", "log outcome"],
        "lineage": "Input -> understand -> call the external system's live API -> answer/act -> log.",
    },
    "none": {
        "sources": [{"name": "Knowledge source (to be built)", "kind": "none", "phase": "phase 1"}],
        "pipeline_stages": ["ingest input", "understand", "act or answer", "log outcome"],
        "lineage": "Input -> understand -> answer/act -> log. (No grounding source yet — to be built.)",
    },
}


def _constraints(cost_mode, model_avail):
    """intent.constraints from the first-class budget + model-availability answers."""
    out = []
    if cost_mode in _BUDGET:
        out.append({"kind": "budget", "statement": _BUDGET[cost_mode]})
    if model_avail in _MODEL_AVAIL:
        kind, statement = _MODEL_AVAIL[model_avail]
        out.append({"kind": kind, "statement": statement})
    return out


def compose(intent_text, axes, matched, extras=None):
    """Build a schema-valid blueprint.json from the intent, axes, matched patterns, and the
    first-class enterprise answers (cost sensitivity / model availability / data sourcing)."""
    extras = extras or {}
    ids = [p["id"] for p in matched]
    multi = axes.get("topic_breadth") == "multi"
    tiered = _has(matched, "MODEL-COST-TIER")
    hitl = _has(matched, "GATE-HITL")
    cost_mode = extras.get("cost_sensitivity", "balanced")
    tiers = COST_TIERS.get(cost_mode, COST_TIERS["balanced"])
    route, bulk, esc = tiers["route"], tiers["bulk"], tiers["esc"]
    route_why = ("Routing/classification runs on every request; the cheapest model that classifies "
                 "reliably (models.md: router -> nano)." if route.endswith("nano")
                 else "Routing is subtle here (accuracy-first profile); mini keeps classification reliable.")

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
             "model": {"deployment": route, "tier": "bulk", "rationale": R(route_why)},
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

    # --- first-class enterprise inputs: budget / model availability / data sourcing ---
    constraints = _constraints(cost_mode, extras.get("model_availability"))
    _ds = _DATA.get(extras.get("data_sourcing"))
    data_section = dict(_ds) if _ds else None
    if extras.get("model_availability") in ("approved_only", "residency"):
        flagged.append("model availability is restricted — re-map each recommended model onto the allowed set before approval")
    if extras.get("data_sourcing") == "none":
        flagged.append("no knowledge source exists yet — it must be built before the agent can ground answers")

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
    if constraints:
        bp["intent"]["constraints"] = constraints
    if data_section:
        bp["data"] = data_section
    return bp, flagged
