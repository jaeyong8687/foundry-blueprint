"""Validate the reference-pattern library against pattern.schema.json and the intent-axis
vocabulary (axes.json).

A pattern is the curated, opinionated unit of the library — the moat. This gate keeps every
pattern (1) schema-valid, (2) keyed only to known intent axes/values, (3) emitting
blueprint_fragments that target real blueprint sections, and (4) referencing only patterns
that exist. Run it in CI before the generator or interview consume the library.

Usage:
    python patterns/validate_patterns.py            # validate the whole library
    python patterns/validate_patterns.py --list     # also list patterns + what they match on
"""

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCHEMA_PATH = HERE / "pattern.schema.json"
AXES_PATH = HERE / "axes.json"
LIB_DIR = HERE / "lib"
BLUEPRINT_SCHEMA_PATH = HERE.parent / "blueprint" / "blueprint.schema.json"


def _blueprint_sections() -> set:
    schema = json.loads(BLUEPRINT_SCHEMA_PATH.read_text())
    return set(schema.get("properties", {}).keys())


def _axis_values() -> dict:
    return {a["axis"]: set(a["values"]) for a in json.loads(AXES_PATH.read_text())["axes"]}


def validate_library() -> tuple[list[str], list[tuple[Path, dict]]]:
    errors: list[str] = []
    schema = json.loads(SCHEMA_PATH.read_text())
    axis_values = _axis_values()
    sections = _blueprint_sections()

    # Drift guard: the axis enum in the schema must match the axes.json vocabulary.
    try:
        schema_axes = set(schema["$defs"]["axisCondition"]["properties"]["axis"]["enum"])
        if schema_axes != set(axis_values):
            errors.append(f"axis vocab drift: schema {sorted(schema_axes)} != axes.json {sorted(axis_values)}")
    except KeyError:
        errors.append("could not read axis enum from pattern.schema.json")

    try:
        from jsonschema import Draft202012Validator
        validator = Draft202012Validator(schema)
    except ImportError:
        validator = None
        errors.append("[warn] jsonschema not installed; structural schema check skipped (pip install jsonschema)")

    patterns: list[tuple[Path, dict]] = []
    for f in sorted(LIB_DIR.glob("*.json")):
        patterns.append((f, json.loads(f.read_text())))

    ids: dict[str, str] = {}
    for f, p in patterns:
        pid = p.get("id", f.stem)
        if validator:
            for e in validator.iter_errors(p):
                loc = "/".join(map(str, e.path)) or "<root>"
                errors.append(f"{f.name}: {loc}: {e.message}")
        if p.get("id") != f.stem:
            errors.append(f"{f.name}: id '{p.get('id')}' does not match filename '{f.stem}'")
        if pid in ids:
            errors.append(f"{f.name}: duplicate id '{pid}' (also in {ids[pid]})")
        ids[pid] = f.name

        appl = p.get("applicability", {})
        for bucket in ("all_of", "any_of"):
            for cond in appl.get(bucket, []):
                ax = cond.get("axis")
                if ax not in axis_values:
                    errors.append(f"{f.name}: unknown intent axis '{ax}'")
                    continue
                for v in cond.get("in", []):
                    if v not in axis_values[ax]:
                        errors.append(f"{f.name}: axis '{ax}' value '{v}' not in {sorted(axis_values[ax])}")

        for k in p.get("blueprint_fragment", {}):
            if k not in sections:
                errors.append(f"{f.name}: blueprint_fragment key '{k}' is not a blueprint section {sorted(sections)}")

    for f, p in patterns:
        for ref_key in ("composes_with", "conflicts_with"):
            for ref in p.get(ref_key, []):
                if ref not in ids:
                    errors.append(f"{f.name}: {ref_key} references unknown pattern '{ref}'")

    return errors, patterns


def main() -> int:
    errors, patterns = validate_library()
    for w in [e for e in errors if e.startswith("[warn]")]:
        print(w)
    hard = [e for e in errors if not e.startswith("[warn]")]
    if hard:
        print(f"❌ INVALID — {len(hard)} error(s) across {len(patterns)} pattern(s):")
        for e in hard:
            print(f"  - {e}")
        return 1

    print(f"✅ VALID — {len(patterns)} pattern(s) conform to pattern.schema.json")
    by_cat: dict[str, list[str]] = {}
    for _, p in patterns:
        by_cat.setdefault(p["category"], []).append(p["id"])
    for cat, pids in sorted(by_cat.items()):
        print(f"   {cat}: {', '.join(pids)}")

    if "--list" in sys.argv:
        print()
        for _, p in patterns:
            appl = p["applicability"]
            conds = []
            for bucket, label in (("all_of", "ALL"), ("any_of", "ANY")):
                for c in appl.get(bucket, []):
                    conds.append(f"{label}:{c['axis']}\u2208{{{','.join(c['in'])}}}")
            print(f"\u2022 {p['id']} [{p['category']}]")
            print(f"    matches: {' '.join(conds)}")
            print(f"    {p['summary']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
