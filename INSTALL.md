# Installing the `blueprint` skill in any agent

`blueprint` is a self-contained, path-independent skill: every script resolves its assets relative
to its own location, so it runs from any working directory once the folder is on disk. Installing it
is just placing the folder where your agent discovers skills, installing two Python deps, and
running the self-test.

## 1. Place the skill folder

Copy (or symlink) this whole `blueprint/` folder into your agent's skills directory:

| Agent | Skills directory | Example |
|-------|------------------|---------|
| **Copilot CLI / agent-studio** | `~/.agents/skills/` | `ln -s /path/to/blueprint ~/.agents/skills/blueprint` |
| **Copilot CLI (native)** | `~/.copilot/skills/` | `cp -R /path/to/blueprint ~/.copilot/skills/blueprint` |
| **Claude / plugin marketplace** | a plugin's `skills/` dir | keep it under `plugins/skills/blueprint/` and register the plugin |
| **Project-local** | `.github/skills/` in your repo | `cp -R /path/to/blueprint .github/skills/blueprint` |

> A **symlink** is convenient during development (edits are picked up); a **copy** is best for a
> stable install. Agents snapshot their skill list at startup, so **restart the agent** after
> installing so it discovers the new skill.

## 2. Install dependencies

```bash
pip install -r blueprint/requirements.txt   # jsonschema + pyyaml (core)
# optional, only for the browser MVP:
pip install flask
```

## 3. Verify the install (the important step)

```bash
python blueprint/scripts/selftest.py
```

Expect `✅ ALL PASS: 12/12 checks`. This runs the entire deterministic slice — pattern validation,
schema validation of every example, BLUEPRINT.md rendering, azure.yaml scaffolding, the governance
drift-check (clean + drifted), and the review→org-rule capture — from wherever the skill lives. No
LLM key and no Azure are needed for the self-test.

## 4. Use it

Once discovered, the agent triggers the skill from intent like *"design an agentic system for …",
"what agents should exist for …", "turn this idea into a blueprint"*. The skill then runs the
designed flow: **interview → design → BLUEPRINT.md → iterate → approve → scaffold**. Read
[SKILL.md](SKILL.md) for the orchestration; each phase's protocol is in `reference/`.

### Optional: the browser MVP

For a no-agent, click-through demo of the interview → BLUEPRINT.md experience:

```bash
cd blueprint/web && pip install -r requirements.txt && python app.py   # http://127.0.0.1:5001
```

## Notes on portability

- **No hard dependency on a sibling skill.** The downstream `build-foundry-agents` skill is
  referenced by name for the code-generation hand-off but is **installed separately**; the blueprint
  skill's own flow (through scaffold + `azd`) does not require it to be present.
- **Deterministic core vs. LLM layer.** The scripts (validate/render/scaffold/drift/capture) are the
  reproducible, testable core and run anywhere. The interview and richer generation are driven by the
  host agent's LLM via `reference/*.md`; the browser MVP shows the deterministic slice standalone.
- **Azure only for the back half.** `azd provision`/`deploy` need Azure auth + the `azd ai` extension,
  but everything up to and including the approved BLUEPRINT.md needs neither.
