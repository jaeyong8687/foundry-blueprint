# review — render BLUEPRINT.md, iterate with the architect, and approve

This is the **center of the skill**. Everything before it (interview → design) exists to produce
the `BLUEPRINT.md`; everything after it (scaffold → deploy) happens **only once a human approves
this document**. The `.blueprint.json` is the machine source of truth; `BLUEPRINT.md` is the
readable surface the architect actually reviews, rebukes, and edits.

## Step 1 — Render the reviewable BLUEPRINT.md

```bash
python scripts/render_blueprint.py <name>.blueprint.json <name>.BLUEPRINT.md
```

The renderer first assumes a **valid** blueprint (run `blueprint/validate.py` in generate). It
writes a comprehensive brief: document control + approvals block, executive summary, business
intent, an **architecture diagram** and a **runtime call-flow** (mermaid), the agent table,
decisions with rejected alternatives, governance gates, **security & compliance**, **NFRs +
latency budget**, a **risk register**, recommended Azure services, an **estimated cost**,
evaluation, and a **phased rollout**. Where a section is missing it prints a ⚠️ so gaps are
visible.

Present it to the user. If your environment can open a file canvas/editor, open the `BLUEPRINT.md`
so they can read and mark it up directly.

## Step 2 — Iterate (the augmentation loop)

The architect reviews and does one of three things per node; loop until they are satisfied. Never
present the blueprint as final.

- **Edit a node** → apply the change to the `.blueprint.json`, re-run `blueprint/validate.py`,
  re-render. (You may also take edits marked up in the `BLUEPRINT.md` and apply them back to the
  JSON — the JSON stays the source of truth.)
- **Reject a node** (agent / gate / decision) → return to [generate.md](generate.md), regenerate
  **that node with an alternative** (pull from its `alternatives_considered`, or re-match),
  re-validate, re-render. Feed the rejection into [learn.md](learn.md) so the library remembers the
  org's judgment.
- **Add what's missing** → a real review often surfaces a gap (no caller authentication, no risk
  register, an unmeasurable metric). Fill the corresponding section (`security`, `risks`, `nfr`,
  numeric `success_metrics`, a build-vs-buy `decision`), re-validate, re-render.

Each iteration is cheap and is the whole point: the user co-shapes a design they can trust.

## Step 3 — Confirm & approve (the sign-off gate)

Only when the architect is satisfied, get an **explicit** approval (use `ask_user`; do not assume).
On approval, set `meta.status` to `"approved"` in the `.blueprint.json` and re-render so the
document and its approvals block reflect it.

**Never skip this gate.** An unreviewed or unapproved blueprint must never reach Foundry —
augmentation, not automation. Once approved, proceed to [handoff.md](handoff.md) to scaffold and
stand up the resources.
