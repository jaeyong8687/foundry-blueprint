# handoff — scaffold the approved design into Foundry, delegate the code

**Precondition:** the `.blueprint.json` has `meta.status == "approved"` (the architect signed off
in [review.md](review.md)). This phase does **not** re-open the design; it turns the approved
blueprint into real Foundry resources and hands the agent business logic to `build-foundry-agents`.

The blueprint is **not** ingested by an API; it is the design spec that (a) emits the `azure.yaml`
resource manifest + runnable agent skeletons and (b) drives the agent create/customize step. The
manifest shape is verified (2026-07) against the current Foundry samples
(`microsoft-foundry/foundry-samples`, extension `azure.ai.agents >=1.0.0-beta.4`). The `azd up`
step provisions into **your** Azure subscription and publishes the agents into the **real Microsoft
Foundry portal** (`ai.azure.com`) Agent Playground — there is nothing to fork; deployed agents show
up in the portal natively.

## Step 1 — Scaffold the Foundry resources (deterministic)

```bash
python scripts/blueprint_to_scaffold.py <name>.blueprint.json ./out
```

Emits into `./out`:
- **`azure.yaml`** — `services.ai-project.deployments[]` (models, deduped across agents) + one
  `azure.ai.agent` service per agent (tiered `container.resources`, `codeConfiguration`, `protocols`
  responses 2.0.0), with each governance gate bound to the entry agent via a `BLUEPRINT_GATES` env
  var (and, for human readability only, `metadata.tags: [gate:<id>]`). Includes
  `infra: provider: microsoft.foundry` so it is provision-ready.
- **`src/<agent>/`** — a **runnable** Agent Framework agent-as-server per agent
  (`main.py` = `FoundryChatClient` + `Agent` + `ResponsesHostServer`, plus a `Dockerfile`,
  `requirements.txt`, `.dockerignore`). `main.py` carries an optional MCP custom-tool hook gated on
  `BLUEPRINT_MCP_URL` — see Step 2.
- **`.env.example`** and **`GOVERNANCE.md`** (topology + gates azure.yaml can't hold).

## Step 2 — (optional) Serve the governance backend the agents call

The entry agent's `main.py` registers a custom MCP tool when `BLUEPRINT_MCP_URL` is set. Stand up the
governance backend so the deployed agent can check gates from inside the portal Playground — the same
blueprint that *designed* the system now *governs* it at runtime:

```bash
python scripts/governance_mcp.py <name>.blueprint.json --host 0.0.0.0 --port 8080
# exposes tools list_gates() + check_gate(gate_id, context) at http://<host>:8080/mcp
```

Set `BLUEPRINT_MCP_URL` (in `.azure/<env>/.env`) to that endpoint's public URL. Leave it empty to
deploy the agents without the custom tool (they still run).

## Step 3 — Stand up the resources with azd

```bash
cd out
azd extension install azure.ai.agents   # once; the AI agent extension
azd auth login
azd env new <env-name>
azd up                                   # provision (RG + AI Services + Foundry project + models) +
                                         # build/push containers + publish the hosted agents
azd ai agent invoke <agent> "<msg>"      # smoke-test from the terminal
```

`azd up` finishes with a direct link to the agent Playground in the Microsoft Foundry portal. Never
run `azd up`/`azd provision` until the blueprint is **approved** (`meta.status == "approved"`); it
provisions billable resources in your subscription.

## Step 4 — Enrich the agent business logic with build-foundry-agents

The scaffold emits a **runnable baseline** agent (it hosts and responds, and calls the governance
backend), but not your domain logic. Hand the approved blueprint + `GOVERNANCE.md` to the
[`build-foundry-agents`](../../build-foundry-agents/SKILL.md) skill to fill in tools, retrieval, and
the full topology on top of that baseline:

> "Use build-foundry-agents. For each `src/<agent>` scaffolded from this blueprint, extend the
> generated `main.py` with the Agent Framework code for the agent's role, tools, and the topology +
> HITL gate logic in GOVERNANCE.md. Keep the `BLUEPRINT_GATES` / `BLUEPRINT_MCP_URL` wiring so the
> design stays enforceable."

## Step 5 — Close the loop -> enforce

Record the deployed agent names/versions back into `meta.provenance`, then wire the drift-check
into CI so production can never silently diverge from the approved design — see
[enforce.md](enforce.md).
