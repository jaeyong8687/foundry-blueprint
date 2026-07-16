# Org-learned rules (`patterns/org/`)

These are **not** hand-authored. They are captured from architect reviews by
`scripts/capture_from_review.py` (see [../../reference/learn.md](../../reference/learn.md)).

Each rule records where it was learned (`provenance`), how many times the org has made the same
call (`occurrences`), and a `confidence` that is promoted from `provisional` to `established` once
seen twice or more. `match` loads these alongside the curated `patterns/lib/*.json`, so the
organization's private judgment is applied to future designs automatically.

This directory is the compounding moat: the more the org reviews, the more it encodes judgment a
generic base model does not have.
