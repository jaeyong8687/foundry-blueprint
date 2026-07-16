#!/usr/bin/env python3
"""Render a validated blueprint.json into a comprehensive, human-reviewable BLUEPRINT.md.

The BLUEPRINT.md is THE artifact the architect / governance board reads, rebukes, and edits —
JSON is the machine source of truth, this is the readable review surface. It carries:
  - executive summary + business intent and logic
  - an architecture DIAGRAM (mermaid, renders in the app)
  - how the system is constructed (topology + agents + data flow)
  - decisions with rationale AND rejected alternatives
  - governance gates + compliance
  - recommended Azure compute services (derived from the blueprint's own content)
  - an estimated monthly cost (Foundry models + compute), with transparent, editable assumptions
  - evaluation contract, deployment mapping, open/flagged items
  - a sign-off gate (approve / reject a node / edit)

Usage: python render_blueprint.py <blueprint.json> [out.md]   (default out: <id>.BLUEPRINT.md)

Editing model: to change the design, edit the .blueprint.json and re-render (JSON stays the source
of truth), OR mark up this BLUEPRINT.md and have the agent apply the changes back to the JSON.
"""
import json
import sys
from pathlib import Path

# ---- Indicative Foundry (Azure OpenAI) model pricing, USD per 1M tokens. -------------------------
# EDIT THESE to match your current Azure pricing — they are indicative and MUST be verified.
MODEL_PRICES = {
    "gpt-4.1":      {"in": 2.00, "out": 8.00},
    "gpt-4.1-mini": {"in": 0.40, "out": 1.60},
    "gpt-4.1-nano": {"in": 0.10, "out": 0.40},
    "gpt-4o":       {"in": 2.50, "out": 10.00},
    "gpt-4o-mini":  {"in": 0.15, "out": 0.60},
    "text-embedding-3-large": {"in": 0.13, "out": 0.0},
    "text-embedding-3-small": {"in": 0.02, "out": 0.0},
}
# Monthly item volume assumed per axis value (stated so the reader can correct it).
VOLUME_ITEMS = {"low": 1_000, "medium": 50_000, "high": 1_000_000}
# Per-call token assumptions by tier (input, output).
TIER_TOKENS = {"bulk": (2_000, 500), "escalation": (4_000, 1_000)}
# Share of total volume a tier handles.
TIER_SHARE = {"bulk": 1.0, "escalation": 0.15}
# Indicative monthly USD ranges for recommended supporting Azure services.
SERVICE_COST = {
    "Azure AI Foundry — Agent Service (hosted agent compute)": (50, 300),
    "Azure Communication Services (telephony / PSTN)": (50, 500),
    "Azure AI Speech (STT / TTS)": (30, 300),
    "Azure AI Search (RAG / knowledge)": (75, 500),
    "Azure AI Document Intelligence (extraction)": (20, 200),
    "Azure Cosmos DB / PostgreSQL (state, audit, queue)": (30, 300),
    "Azure Monitor / Application Insights (observability)": (10, 100),
    "Integration (Logic Apps / API Mgmt to CRM/ERP/ticketing)": (20, 200),
}


def slug(s):
    import re
    return re.sub(r"[^a-z0-9-]+", "-", s.lower()).strip("-")


def _signal_text(bp):
    """Collect ONLY intent-bearing structured fields (not rationale prose, which caused false
    matches like 'documented' -> Document Intelligence). Returns lowercased text to scan."""
    parts = []
    intent = bp.get("intent", {})
    for c in intent.get("constraints", []):
        parts.append(c.get("statement", ""))
        parts.append(c.get("kind", ""))
    for d in bp.get("decisions", []):
        parts.append(d.get("decision", ""))
        parts.append(d.get("choice", ""))
    for a in bp.get("agents", []):
        parts.append(a.get("role", ""))
        for t in a.get("tools", []):
            parts.append(t.get("name", ""))
            parts.append(t.get("purpose", ""))
    data = bp.get("data", {})
    for s in data.get("sources", []):
        parts.append(s.get("name", "")); parts.append(s.get("kind", ""))
    for s in data.get("stores", []):
        parts.append(s.get("name", "")); parts.append(s.get("purpose", ""))
    parts.append((bp.get("deployment", {}).get("foundry", {}) or {}).get("project", ""))
    return " ".join(p for p in parts if p).lower()


def recommend_services(bp):
    """Derive recommended Azure services from the blueprint's STRUCTURED signals (not a substring
    scan of the whole JSON — that falsely recommended RAG/Document Intelligence for a code agent).
    Under-recommend rather than hallucinate: only fire on a specific, intent-bearing signal."""
    import re
    txt = _signal_text(bp)

    def has_word(*words):
        return any(re.search(r"(?<![a-z])" + re.escape(w) + r"(?![a-z])", txt) for w in words)

    def has(*subs):
        return any(s in txt for s in subs)

    recs = [("Azure AI Foundry — Agent Service (hosted agent compute)",
             f"Hosts the {len(bp['agents'])} hosted agent(s) (managed container compute) + the model deployments.")]
    if has("telephony", "pstn", "call center", "call-center", "barge-in", "barge in") or has_word("voice", "call", "calls"):
        recs.append(("Azure Communication Services (telephony / PSTN)", "Inbound call ingress and media for the voice channel."))
        recs.append(("Azure AI Speech (STT / TTS)", "Realtime speech-to-text and text-to-speech for the voice turns."))
    if has("retriev", "knowledge base", "knowledge-base", "semantic search", "vector", "embedding") or has_word("rag"):
        recs.append(("Azure AI Search (RAG / knowledge)", "Grounded retrieval over the knowledge base."))
    if has("receipt", "invoice", "extract structured", "document intelligence") or has_word("ocr", "pdf") or has("scanned document", "document image"):
        recs.append(("Azure AI Document Intelligence (extraction)", "Structured field extraction from documents/images."))
    if any(g.get("audit_required") for g in bp.get("governance", {}).get("gates", [])) or has("observability", "app insights", "appinsights", "tracing"):
        recs.append(("Azure Monitor / Application Insights (observability)", "Tracing, audit logging, and latency/cost monitoring."))
    if has_word("crm", "erp") or has("ticketing", "servicenow", "salesforce", "system of record", "system-of-record"):
        recs.append(("Integration (Logic Apps / API Mgmt to CRM/ERP/ticketing)", "Connect to the system of record for reads/writes."))
    if has("postgres", "cosmos", "database", "audit trail", "approval queue", "hitl queue") or bp.get("data", {}).get("stores"):
        recs.append(("Azure Cosmos DB / PostgreSQL (state, audit, queue)", "Durable state, audit trail, and any human-approval queue."))
    seen, out = set(), []
    for n, w in recs:
        if n not in seen:
            seen.add(n); out.append((n, w))
    return out


def _volume_from_provenance(bp):
    """Read the interview's monthly item volume from meta.provenance.interview_summary.
    Prefers a CONCRETE number the interview captured (e.g. '~3,000 tickets/month', '40,000 calls/mo',
    '5k/month') over the coarse volume axis, so the cost cross-check matches the blueprint's own cost
    section instead of a hardcoded axis default. Returns (label, items) or (None, None) — never fabricates."""
    import re
    summ = (bp.get("meta", {}).get("provenance", {}) or {}).get("interview_summary", "").lower()
    # 1) concrete monthly number: "3,000 tickets/month", "~3000 per month", "40,000 calls/mo", "5k/month"
    m = re.search(r"([\d][\d,\.]*)\s*(k|m)?\s*[a-z /-]{0,24}?(?:per month|/\s*mo(?:nth)?\b|a month|monthly)", summ)
    if m:
        num = float(m.group(1).replace(",", ""))
        mult = {"k": 1_000, "m": 1_000_000}.get(m.group(2), 1)
        items = int(num * mult)
        if items > 0:
            return "from the interview's stated monthly volume", items
    # 2) fall back to the coarse volume axis (honestly flagged as a default to replace)
    m = re.search(r"volume\s*[=:]\s*(low|medium|high)", summ) or re.search(r"(low|medium|high)[ -]volume", summ)
    if m:
        return f"coarse `volume={m.group(1)}` default — set a real monthly number", VOLUME_ITEMS[m.group(1)]
    return None, None


def estimate_model_cost(bp):
    """Return (rows, low_total, high_total, assumptions[]). Does NOT fabricate volume: if the
    blueprint carries no volume signal, cost is quoted per 1,000 items and flagged as needing a
    real volume — a wrong monthly total is worse than an honest per-unit rate."""
    vol_label, items = _volume_from_provenance(bp)
    known = items is not None
    basis = items if known else 1000  # cost basis: real monthly volume, or per-1k when unknown
    rows, low, high = [], 0.0, 0.0
    per_model = {}
    for a in bp["agents"]:
        m = a.get("model", {})
        dep, tier = m.get("deployment", "?"), m.get("tier", "bulk")
        per_model.setdefault(dep, {"tier": tier, "agents": []})
        per_model[dep]["agents"].append(a["name"])
    if known:
        vol_line = f"Monthly volume: **{items:,} items/mo** ({vol_label}; edit if wrong)."
    else:
        vol_line = "Monthly volume: **not specified** — figures below are **per 1,000 items**; multiply by your real monthly volume."
    assumptions = [
        vol_line,
        f"Per-call tokens — bulk: {TIER_TOKENS['bulk'][0]:,} in / {TIER_TOKENS['bulk'][1]:,} out; "
        f"escalation: {TIER_TOKENS['escalation'][0]:,} in / {TIER_TOKENS['escalation'][1]:,} out.",
        f"Volume share — bulk agents ~{int(TIER_SHARE['bulk']*100)}%, escalation agents ~{int(TIER_SHARE['escalation']*100)}%.",
        "Prices are INDICATIVE (see MODEL_PRICES in render_blueprint.py) — verify against current Azure pricing.",
    ]
    unit = "$/mo" if known else "$ / 1k items"
    for dep, info in per_model.items():
        tier = info["tier"]
        price = MODEL_PRICES.get(dep)
        tin, tout = TIER_TOKENS.get(tier, TIER_TOKENS["bulk"])
        share = TIER_SHARE.get(tier, 1.0)
        calls = basis * share
        if price:
            cost = (calls * tin / 1e6) * price["in"] + (calls * tout / 1e6) * price["out"]
            rows.append((dep, tier, ", ".join(info["agents"]), f"${cost:,.0f}"))
            low += cost * 0.6
            high += cost * 1.5
        else:
            rows.append((dep, tier, ", ".join(info["agents"]), "verify price"))
    return rows, low, high, assumptions, known, unit


def mermaid(bp):
    """Build a topology flowchart from the blueprint."""
    id2name = {a["id"]: a["name"] for a in bp["agents"]}
    top = bp["topology"]
    lines = ["```mermaid", "flowchart TD"]
    entry = top.get("entry_agent")
    lines.append("    caller([Input / caller]):::ext --> " + slug(id2name.get(entry, entry)).replace("-", "_"))
    for a in bp["agents"]:
        nid = slug(a["name"]).replace("-", "_")
        tier = a.get("model", {}).get("tier", "")
        star = "⭐" if a["id"] == entry else ""
        lines.append(f'    {nid}["{star}{a["name"]}<br/><small>{a.get("model",{}).get("deployment","")} · {tier}</small>"]')
    for e in top.get("edges", []):
        f = slug(id2name.get(e["from"], e["from"])).replace("-", "_")
        t = slug(id2name.get(e["to"], e["to"])).replace("-", "_")
        cond = e.get("condition", "")
        label = (e.get("kind", "") + (f": {cond}" if cond else "")).replace('"', "'")
        label = (label[:60] + "…") if len(label) > 60 else label
        lines.append(f'    {f} -->|{label}| {t}')
    # gates as notes on the entry agent
    for g in bp["governance"]["gates"]:
        gid = slug(g["id"]).replace("-", "_")
        lines.append(f'    {gid}{{{{🛡 {g["name"]}}}}}:::gate')
        lines.append(f'    {slug(id2name.get(entry, entry)).replace("-","_")} -.enforces.-> {gid}')
    lines.append("    classDef ext fill:#eef,stroke:#88a;")
    lines.append("    classDef gate fill:#fee,stroke:#c88;")
    lines.append("```")
    return "\n".join(lines)


def sequence(bp):
    """Build a runtime call-flow sequence diagram from the topology."""
    id2name = {a["id"]: a["name"] for a in bp["agents"]}
    top = bp["topology"]
    entry = top.get("entry_agent")
    ent = id2name.get(entry, entry)
    lines = ["```mermaid", "sequenceDiagram", "    actor U as User / caller"]
    # participants: entry first, then the rest
    ordered = [entry] + [a["id"] for a in bp["agents"] if a["id"] != entry]
    alias = {}
    for aid in ordered:
        a = "P" + str(len(alias))
        alias[aid] = a
        lines.append(f"    participant {a} as {id2name.get(aid, aid)}")
    lines.append(f"    U->>{alias[entry]}: request")
    for e in top.get("edges", []):
        if e["from"] in alias and e["to"] in alias:
            cond = e.get("condition", "")
            lbl = (e.get("kind", "route") + (f" [{cond}]" if cond else "")).replace('"', "'")
            lbl = (lbl[:48] + "…") if len(lbl) > 48 else lbl
            lines.append(f"    {alias[e['from']]}->>{alias[e['to']]}: {lbl}")
            lines.append(f"    {alias[e['to']]}-->>{alias[e['from']]}: result")
    # a gate note if any human-approval/handoff gate exists
    for g in bp["governance"]["gates"]:
        if g["action"] in ("require_human_approval", "route_to_role"):
            lines.append(f"    Note over {alias[entry]}: 🛡 {g['name']} → human when triggered")
            break
    lines.append(f"    {alias[entry]}-->>U: response / outcome")
    lines.append("```")
    return "\n".join(lines)


def doc_control(bp):
    m = bp["meta"]
    out = ["## Document control\n", "| | |", "|---|---|"]
    out.append(f"| Blueprint id | `{m['id']}` |")
    out.append(f"| Version | {m['version']} |")
    out.append(f"| Status | **{m['status']}** |")
    out.append(f"| Authors | {', '.join(m.get('authors', ['—']))} |")
    out.append(f"| Updated | {m.get('updated_at', m.get('created_at', '—'))} |")
    prov = m.get("provenance", {})
    if prov.get("reference_patterns"):
        out.append(f"| Reference patterns | {', '.join(prov['reference_patterns'])} |")
    out.append("\n**Approvals (sign to advance):**\n")
    out.append("| Role | Name | Decision | Date |")
    out.append("|---|---|---|---|")
    # derive approver roles from stakeholders + gate owners
    roles = [s["role"] for s in bp["intent"].get("stakeholders", [])]
    for g in bp["governance"]["gates"]:
        if g.get("owner_role"):
            roles.append(g["owner_role"])
    for r in list(dict.fromkeys(roles))[:5] or ["Architect / review board"]:
        out.append(f"| {r} |  | ☐ approve ☐ reject |  |")
    return "\n".join(out) + "\n"


def R(bp):
    m, intent, out = bp["meta"], bp["intent"], []
    A = out.append
    A(f"# {m['title']}")
    A(f"> **Blueprint `{m['id']}` v{m['version']} — status: `{m['status']}`**  ·  the reviewable design brief")
    A("> Machine source of truth: the paired `.blueprint.json`. Edit that and re-render, or mark up")
    A("> this file and have the agent apply changes back. **Approve / reject / edit at the sign-off gate below.**\n")

    A(doc_control(bp))

    # Executive summary
    A("## Executive summary\n")
    A(intent["business_objective"] + "\n")
    flagged = [d for d in bp["decisions"] if "UNCURATED" in d.get("decision", "") or "GOVERNANCE SMELL" in d.get("rationale", {}).get("summary", "")]
    A(f"- **{len(bp['agents'])} agents** in a `{bp['topology']['pattern']}` topology")
    A(f"- **{len(bp['governance']['gates'])} governance gate(s)**; **{len(bp['decisions'])} locked decision(s)**")
    if flagged:
        A(f"- ⚠️ **{len(flagged)} flagged item(s)** need architect scrutiny (uncurated — see Open items)")
    A("")

    # Business intent
    A("## Business intent & logic\n")
    A("**Success metrics (the ROI bar):**")
    for s in intent["success_metrics"]:
        A(f"- {s['name']}: **{s['target']}**" + (f" — {s['measurement']}" if s.get("measurement") else ""))
    if intent.get("constraints"):
        A("\n**Constraints:**")
        for c in intent["constraints"]:
            A(f"- *{c['kind']}* — {c['statement']}")
    if intent.get("stakeholders"):
        A("\n**Stakeholders / accountability:**")
        for s in intent["stakeholders"]:
            A(f"- {s['role']} — {s.get('accountable_for','')}")
    A("")

    # Architecture diagram
    A("## Architecture\n")
    A(mermaid(bp))
    A("")
    A(f"**Topology rationale.** {bp['topology']['rationale']['summary']}\n")

    A("### Runtime call flow\n")
    A(sequence(bp))
    A("")

    # How it's constructed
    A("### How it's constructed\n")
    A("| Agent | Model (tier) | Autonomy | Responsibility | Why it exists |")
    A("|---|---|---|---|---|")
    for a in bp["agents"]:
        md = a.get("model", {})
        A(f"| **{a['name']}** | {md.get('deployment','?')} ({md.get('tier','?')}) | {a.get('autonomy','?')} "
          f"| {a.get('role','')} | {a['rationale']['summary']} |")
    A("")
    # Model selection (per-agent cost/efficiency recommendation)
    A("### Model selection (per agent — cost / efficiency)\n")
    A("Recommended per agent by workload (cheapest model that clears the bar); veto any assignment. See `reference/models.md`.\n")
    A("| Agent | Recommended model | Tier | Why this model |")
    A("|---|---|---|---|")
    for a in bp["agents"]:
        md = a.get("model", {})
        why = (md.get("rationale", {}) or {}).get("summary", "—")
        A(f"| **{a['name']}** | {md.get('deployment','?')} | {md.get('tier','?')} | {why} |")
    A("")
    models_used = {a.get("model", {}).get("deployment", "?") for a in bp["agents"]}
    if len(models_used) == 1 and len(bp["agents"]) > 1:
        A("> ⚠️ Every agent uses the same model — the per-agent model choice was not optimized for "
          "cost/efficiency. Re-check each agent's workload (see `reference/models.md`).\n")
    if bp.get("data"):
        d = bp["data"]
        if d.get("pipeline_stages"):
            A("**Data flow:** " + " → ".join(d["pipeline_stages"]) + "\n")
        if d.get("stores"):
            A("**Stores:** " + " · ".join(f"{s['name']} ({s['purpose']})" for s in d["stores"]) + "\n")

    # Business logic: decisions
    A("## Design decisions (with rejected alternatives)\n")
    for d in bp["decisions"]:
        rev = "reversible ↔️" if d.get("reversible") else "one-way ➡️"
        A(f"### {d['decision']} — *{rev}*")
        A(f"**Choice:** {d['choice']}\n")
        A(f"**Why:** {d['rationale']['summary']}")
        alts = d["rationale"].get("alternatives_considered", [])
        if alts:
            A("\n**Rejected alternatives:**")
            for alt in alts:
                A(f"- *{alt.get('option','?')}* — {alt.get('rejected_because','')}")
        else:
            A("\n> ⚠️ No rejected alternative recorded — a governance smell; confirm this was a real choice.")
        A("")

    # Governance
    A("## Governance & compliance\n")
    A("| Gate | Fires when | Action | Owner | Audit |")
    A("|---|---|---|---|---|")
    for g in bp["governance"]["gates"]:
        conds = "; ".join(g["trigger"].get("conditions", [])) or g["trigger"].get("description", "")
        A(f"| **{g['name']}** | {conds} | `{g['action']}` | {g.get('owner_role','—')} | {'✅' if g.get('audit_required') else '—'} |")
    if bp["governance"].get("compliance_frameworks"):
        A("\n**Compliance frameworks:** " + ", ".join(bp["governance"]["compliance_frameworks"]))
    A("")

    # Security & compliance
    sec = bp.get("security")
    A("## Security & compliance\n")
    if sec:
        labels = [
            ("authentication", "Caller / user authentication"),
            ("authorization", "Authorization scope"),
            ("consent", "Consent (recording/processing)"),
            ("data_retention", "Data retention"),
            ("data_residency", "Data residency"),
            ("pii_handling", "PII handling"),
            ("encryption", "Encryption"),
        ]
        A("| Control | Design |")
        A("|---|---|")
        for k, lab in labels:
            if sec.get(k):
                A(f"| {lab} | {sec[k]} |")
    else:
        A("> ⚠️ **No `security` section.** For any system that touches PII or takes account actions, a"
          " reviewer will require authentication, consent, retention, residency, and PII handling before sign-off.")
    A("")

    # NFR + latency budget
    nfr = bp.get("nfr")
    A("## Non-functional requirements\n")
    if nfr:
        for k, lab in [("availability_slo", "Availability SLO"), ("concurrency", "Peak concurrency"),
                       ("throughput", "Throughput"), ("reliability", "Reliability"),
                       ("latency", "Latency target"), ("observability", "Observability"),
                       ("security", "Security"), ("guardrails", "Guardrails")]:
            if nfr.get(k):
                A(f"- **{lab}:** {nfr[k]}")
        if nfr.get("latency_budget"):
            A("\n**Latency budget (must sum under the turn target):**\n")
            A("| Stage | Budget (ms) | Note |")
            A("|---|---|---|")
            tot = 0
            for b in nfr["latency_budget"]:
                tot += b.get("budget_ms", 0) or 0
                A(f"| {b['stage']} | {b.get('budget_ms','?')} | {b.get('note','')} |")
            A(f"| **End-to-end** | **{tot:.0f}** | sum of stages |")
        if nfr.get("slos"):
            A("\n**Operational SLOs to alert on:** " + "; ".join(nfr["slos"]))
    else:
        A("> ⚠️ **No `nfr` section.** For realtime/voice, an availability SLO, peak concurrency, and a"
          " per-stage latency budget are load-bearing — a design without them is not feasibility-checked.")
    A("")

    # Risk register
    risks = bp.get("risks")
    A("## Risk register\n")
    if risks:
        A("| Risk | Category | Sev | Likelihood | Mitigation | Owner |")
        A("|---|---|---|---|---|---|")
        for r in risks:
            A(f"| {r['risk']} | {r.get('category','—')} | {r.get('severity','—')} | "
              f"{r.get('likelihood','—')} | {r['mitigation']} | {r.get('owner_role','—')} |")
    else:
        A("> ⚠️ **No `risks` section.** A review board will not approve a build without a risk register"
          " (failure modes + mitigations). Add technical, security, compliance, and operational risks.")
    A("")

    # Recommended Azure services
    A("## Recommended Azure compute & services\n")
    A("Derived from this design; sized/priced indicatively — confirm against your workload.\n")
    A("| Service | Why it's recommended | Indicative $/mo |")
    A("|---|---|---|")
    svc_low = svc_high = 0
    for name, why in recommend_services(bp):
        lo, hi = SERVICE_COST.get(name, (0, 0))
        svc_low += lo
        svc_high += hi
        A(f"| {name} | {why} | ${lo}–{hi} |")
    A("")

    # Cost
    A("## Estimated cost (indicative)\n")
    if bp.get("cost"):
        c = bp["cost"]
        if c.get("assumptions"):
            A(f"*Assumptions (from blueprint):* {c['assumptions']}\n")
        if c.get("components"):
            A("| Component | $/mo (low) | $/mo (high) |")
            A("|---|---|---|")
            for comp in c["components"]:
                A(f"| {comp['name']} | ${comp.get('monthly_low_usd','?')} | ${comp.get('monthly_high_usd','?')} |")
        if c.get("envelope_usd"):
            A(f"\n**Envelope: ~${c['envelope_usd']['low']}–{c['envelope_usd']['high']} / month.**\n")
    rows, low, high, assumptions, known, unit = estimate_model_cost(bp)
    A("**Foundry model spend (computed cross-check):**\n")
    A(f"| Model | Tier | Agents | Est. {unit} |")
    A("|---|---|---|---|")
    for dep, tier, agents, cost in rows:
        A(f"| {dep} | {tier} | {agents} | {cost} |")
    A("")
    A("*Cross-check assumptions (edit these):*")
    for a_ in assumptions:
        A(f"- {a_}")
    if bp.get("cost"):
        A("\n> The blueprint's own cost section above is the primary estimate (domain-accurate); this"
          " computed model-token figure is only a sanity cross-check on model spend.\n")
    elif known:
        total_low = low + svc_low
        total_high = high + svc_high
        A(f"\n> **Rough total (models + recommended services): ~${total_low:,.0f}–{total_high:,.0f} / month.** "
          f"Indicative only — verify volume, token sizes, and current Azure pricing.\n")
    else:
        A("\n> Volume is unspecified, so no monthly total is given — set the real monthly volume, then "
          "multiply the per-1k-item model figures and add the service estimates above.\n")

    # Evaluation
    ev = bp["evaluation"]
    A("## Evaluation contract\n")
    A(f"**Release gate:** {ev['release_gate']}\n")
    if ev.get("metrics"):
        for mt in ev["metrics"]:
            A(f"- {mt['name']}: **{mt['target']}** — {mt.get('measurement','')}")
    if ev.get("gold_set"):
        gs = ev["gold_set"]
        A(f"\nGold set: {gs.get('size','?')} items from {gs.get('source','?')} (labels: {', '.join(gs.get('labels', []))}).")
    A("")

    # Delivery / rollout
    dv = bp.get("delivery")
    A("## Delivery & rollout\n")
    if dv and dv.get("phases"):
        A("| Phase | Goal | Exit criteria |")
        A("|---|---|---|")
        for p in dv["phases"]:
            A(f"| **{p['name']}** | {p.get('goal','')} | {p.get('exit_criteria','')} |")
        if dv.get("team"):
            A(f"\n**Team / skills:** {dv['team']}")
        if dv.get("estimate"):
            A(f"\n**Effort estimate:** {dv['estimate']}")
    else:
        A("> ⚠️ **No `delivery` plan.** Boards expect a phased rollout (pilot → shadow → limited prod →"
          " full) with exit criteria per phase before approving a build.")
    A("")

    # Deployment
    dep = bp.get("deployment", {})
    if dep:
        A("## Deployment\n")
        A(f"Target: `{dep.get('target_platform','?')}` — status: **{dep.get('status','?')}**")
        fm = dep.get("foundry", {}).get("agent_mapping", [])
        if fm:
            A(f"\nFoundry project `{dep['foundry'].get('project','?')}` — agents: "
              + ", ".join(a.get("foundry_agent_name", a["agent_id"]) for a in fm))
        A("\nScaffold + stand up with: `python scripts/blueprint_to_scaffold.py <blueprint.json> ./out` "
          "then `azd ai agent init -m ./out/azure.yaml && azd provision && azd deploy`.\n")

    # Open items
    if flagged:
        A("## ⚠️ Open items — need architect decision\n")
        A("These were flagged UNCURATED (no curated pattern covers them). Scrutinize before sign-off:\n")
        for d in flagged:
            A(f"- **{d['decision']}** — {d['choice']}")
        A("")

    # Sign-off
    A("## ✍️ Sign-off\n")
    A(f"Current status: **`{m['status']}`**. As the architect you may:\n")
    A("- **Approve** — set `meta.status` to `approved` in the `.blueprint.json`; proceed to scaffold + deploy.")
    A("- **Reject a node** — name the agent/gate/decision and why; the agent regenerates it with an alternative.")
    A("- **Edit** — change any value; the agent applies it to the `.blueprint.json`, re-validates, and re-renders.")
    A("\n> No blueprint reaches Foundry until a human approves this document. Augmentation, not automation.")
    return "\n".join(out) + "\n"


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    bp = json.loads(Path(sys.argv[1]).read_text())
    out_path = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(f"{bp['meta']['id']}.BLUEPRINT.md")
    out_path.write_text(R(bp))
    print(f"✅ Wrote {out_path}  ({len(bp['agents'])} agents, {len(bp['governance']['gates'])} gates)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
