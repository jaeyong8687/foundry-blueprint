# Blueprint — web MVP

A minimal, browser-based proof of concept of the `blueprint` skill's core value:

```
free-text intent → guided guess-and-react interview → a reviewable architecture BLUEPRINT.md
```

It reuses the skill's **proven deterministic assets** — the curated pattern matcher, the JSON-Schema
validator, and `render_blueprint.py` — so the whole flow runs **with no LLM key and no Azure**.

## What it demonstrates

1. **Interview** — one guess-and-react multiple-choice question at a time, with a recommended default
   and a freeform escape hatch: the 10 structural axes (from `patterns/axes.json`) that decide the
   shape, then the 3 first-class **enterprise** questions the doctrine won't skip — cost sensitivity,
   model availability, and data sourcing. This is the collaborative-planning UX.
2. **Match** — the deterministic curated-pattern matcher runs on the collected axes and shows, honestly,
   which patterns applied (and, when none do, says so instead of pretending).
3. **Design** — a schema-**valid** `blueprint.json` is composed from the matched patterns + answers
   (single-agent vs supervisor-specialists chosen by the axes; a cost/efficiency-optimal model per
   agent — router → `nano`, specialists → `mini`, hard-reasoning escalation → `gpt-4.1`; governance
   gate; budget/model constraints; and a data block from the data-sourcing answer).
4. **Review** — the full `BLUEPRINT.md` renders in the browser with **live architecture + call-flow
   diagrams** (mermaid), decisions with rejected alternatives, governance, and ⚠️ markers on the
   sections a human still has to fill (security, risks, NFRs, …).
5. **Approve / download** — flip the design to `approved`, or download the `blueprint.json`.

> Honest scope: this MVP is the **deterministic slice**. The `generate` step here composes a skeleton
> from the 3 curated patterns; a full deployment layers LLM reverse-questioning and richer design on
> top. The ⚠️ markers are a feature — they show exactly what the skeleton leaves to the architect.

## Run

```bash
pip install -r requirements.txt
python app.py
# open http://127.0.0.1:5001
```

## Files

| File | Role |
|------|------|
| `app.py` | Flask backend: interview state machine + match/compose/validate/render endpoints |
| `questions.py` | The guess-and-react question bank (axis → question + human-readable choices) |
| `compose.py` | Deterministic generate: intent + axes + matched patterns → valid `blueprint.json` |
| `templates/index.html` | Single-page UI: intent → interview → rendered BLUEPRINT.md (mermaid) |

Reused from the parent skill: `../patterns/`, `../blueprint/validate.py`, `../scripts/render_blueprint.py`.
