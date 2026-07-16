# enforce — keep production matching the approved design (drift-check)

The approved blueprint is a **contract**, not a one-time artifact. This phase makes the design
continuously enforceable — the thing a one-shot design step structurally cannot do, because it
keeps no persistent source of truth to check against.

## The mechanism (grounded, verified end-to-end)

Governance gates are bound to the enforcing (entry/supervisor) agent via a **`BLUEPRINT_GATES`
environment variable** (comma-separated gate ids), written by `scripts/blueprint_to_scaffold.py`.
Environment variables **survive into the deployed Foundry agent definition** and are readable back —
verified end-to-end against a live deployment. (Do **not** rely on `metadata.tags`: Foundry owns
top-level agent metadata and drops the azure.yaml service-block tags, so a tag-based check gives
false failures. The scaffold still writes `metadata.tags` for human readability in azure.yaml, but
the enforceable signal is the env var.)

## Build the deployed-state snapshot

Read each agent's deployed definition from the Foundry project (the `environment_variables` come
back verbatim). `azd ai agent show --output json` can be flaky; the REST version definition is
reliable:

```bash
TOKEN=$(az account get-access-token --resource https://ai.azure.com --query accessToken -o tsv)
curl -s -H "Authorization: Bearer $TOKEN" \
  "$FOUNDRY_PROJECT_ENDPOINT/agents/<agent>/versions/<v>?api-version=2025-05-15-preview"
# -> .definition.environment_variables holds AZURE_AI_MODEL_DEPLOYMENT_NAME and BLUEPRINT_GATES
```

Aggregate across the project into one file. Shape (`deployed-state.json`):

```json
{
  "project": "<foundry-project>",
  "agents": [
    { "name": "voicecomplaintsupervisor", "version": 2, "status": "active",
      "model": "gpt-4.1-mini",
      "env": { "AZURE_AI_MODEL_DEPLOYMENT_NAME": "gpt-4.1-mini",
               "BLUEPRINT_GATES": "hitl-low-confidence,g-pii-call" } }
  ]
}
```

The drift-check reads gate ids from `env.BLUEPRINT_GATES` (a `gates:[...]` list or legacy
`tags:["gate:<id>"]` are also accepted).

## Run the drift-check (CI gate)

```bash
python scripts/blueprint_drift_check.py <name>.blueprint.json deployed-state.json
```

It fails (non-zero exit) on:

| Severity | Drift |
|----------|-------|
| CRITICAL | A governance gate is no longer enforced — no live agent lists it in `BLUEPRINT_GATES` |
| CRITICAL | A **shadow agent** is live but not in the approved blueprint |
| HIGH | An agent's live **model drifted** off the approved tier |
| HIGH | An approved agent is not deployed |

Wire it into CI (e.g., a required check on the agent repo) so a removed HITL gate, an
unauthorized auto-approver, or a silent model swap **blocks the deploy**.

## Honest limit

The tag proves a gate is **declared** on the live agent, not that its logic still works. Catching
a gutted-but-tagged gate requires **behavioral evaluation** — pair this structural check with the
Foundry `observe`/eval workflow (generate an eval suite from the blueprint's `evaluation.release_gate`
and governance conditions) for defense in depth.
