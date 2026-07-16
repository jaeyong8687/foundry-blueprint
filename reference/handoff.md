# handoff — scaffold the approved design into Foundry, delegate the code

**Precondition:** the `.blueprint.json` has `meta.status == "approved"` (the architect signed off
in [review.md](review.md)). This phase does **not** re-open the design; it turns the approved
blueprint into real Foundry resources and hands the agent business logic to `build-foundry-agents`.

Grounded and verified end-to-end (blueprint -> azure.yaml -> `azd provision`/`azd deploy` -> a live,
responding Foundry agent). The blueprint is **not** ingested by an API; it is the design spec that
(a) emits the azure.yaml resource manifest and (b) drives the agent create/customize step.

## Step 1 — Scaffold the Foundry resources (deterministic)

```bash
python scripts/blueprint_to_scaffold.py <name>.blueprint.json ./out
```

Emits into `./out`:
- **`azure.yaml`** — `services.ai-project.deployments[]` (models, deduped across agents) + one
  `azure.ai.agent` service per agent (tiered `container.resources`, `protocols` responses 2.0.0),
  with each governance gate bound to the entry agent via a `BLUEPRINT_GATES` env var (and, for
  human readability only, `metadata.tags: [gate:<id>]`).
  Includes `infra: provider: microsoft.foundry` so it is provision-ready.
- **`src/<agent>/`** — per-agent skeleton (`main.py` stub + `requirements.txt`).
- **`.env.example`** and **`GOVERNANCE.md`** (topology + gates azure.yaml can't hold).

## Step 2 — Stand up the resources with azd (verified)

```bash
cd out
azd ai agent init -m ./azure.yaml    # adopts the manifest, synthesizes Bicep (no manual infra/)
azd provision                         # creates resource group + AI Services + Foundry project + model deployments
azd deploy <agent>                    # packages, registers a version, starts the hosted agent
azd ai agent invoke <agent> "<msg>"   # smoke-test
```

`azd provision --preview` gives an ARM what-if first if you want to preview the resources. Never
run `azd provision`/`azd deploy` until the blueprint is approved.

## Step 3 — Delegate the agent business logic to build-foundry-agents

This skill produces the **resource skeleton**; it does **not** write the agent logic. Hand the
approved blueprint + `GOVERNANCE.md` to the [`build-foundry-agents`](../../build-foundry-agents/SKILL.md)
skill as the design spec for its create/customize step:

> "Use build-foundry-agents. For each `src/<agent>` scaffolded from this blueprint, implement the
> Agent Framework code per the agent's role, tools, and the topology + HITL gate logic in
> GOVERNANCE.md. Keep the `BLUEPRINT_GATES` env var so the design stays enforceable."

## Step 4 — Close the loop -> enforce

Record the deployed agent names/versions back into `meta.provenance`, then wire the drift-check
into CI so production can never silently diverge from the approved design — see
[enforce.md](enforce.md).
