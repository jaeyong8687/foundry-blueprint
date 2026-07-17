#!/usr/bin/env python3
"""Blueprint governance MCP backend — serve the approved blueprint's gates as live tools.

The same BLUEPRINT.md that *designed* the system also *governs* it at runtime. The hosted Foundry
agents scaffolded by ``blueprint_to_scaffold.py`` reach this MCP server through their
``BLUEPRINT_MCP_URL`` env var (wired in the generated ``main.py`` via ``client.get_mcp_tool``) and
call it before taking a sensitive action — so governance is enforced by the design, from inside the
Foundry portal Playground, not re-invented in prose.

Tools exposed:
  - ``list_gates()``                 -> the governance gates this system must honor
  - ``check_gate(gate_id, context)`` -> a normalized decision the agent must obey + rationale

Run locally:
    python scripts/governance_mcp.py blueprint/examples/voice-complaints.blueprint.json --port 8080

The MCP endpoint is then ``http://127.0.0.1:8080/mcp`` — set that as ``BLUEPRINT_MCP_URL`` for the
entry agent (see reference/handoff.md). For a real deployment, host this behind a public URL.

Requires the MCP SDK: ``pip install mcp`` (kept out of the core skill deps — demo/runtime only).
"""
import argparse
import json
from pathlib import Path

from mcp.server.fastmcp import FastMCP

# Map each blueprint gate action (blueprint.schema.json $defs/gate/action) to a normalized
# runtime decision the agent must honor. The action stays verbatim in the response too.
_DECISION = {
    "require_human_approval": "require_human",
    "route_to_role": "require_human",
    "block": "block",
    "escalate_model": "escalate_model",
    "redact": "proceed_redacted",
    "log_only": "allow",
}


def _load(bp_path: str):
    bp = json.loads(Path(bp_path).read_text())
    gates = {g["id"]: g for g in bp.get("governance", {}).get("gates", [])}
    return bp, gates


def build_server(bp_path: str, host: str, port: int) -> FastMCP:
    bp, gates = _load(bp_path)
    system_id = bp.get("meta", {}).get("id", "system")
    mcp = FastMCP(
        "BlueprintGovernance",
        instructions=(
            f"Governance gates for '{system_id}', served from its approved blueprint. "
            "Call check_gate before any sensitive or irreversible action and honor the decision."
        ),
        host=host,
        port=port,
    )

    def _view(g: dict) -> dict:
        return {
            "id": g["id"],
            "name": g.get("name", g["id"]),
            "action": g.get("action"),
            "owner_role": g.get("owner_role"),
            "audit_required": bool(g.get("audit_required")),
            "fires_when": g.get("trigger", {}).get("conditions", []),
        }

    @mcp.tool()
    def list_gates() -> list[dict]:
        """List the governance gates the approved blueprint requires for this system."""
        return [_view(g) for g in gates.values()]

    @mcp.tool()
    def check_gate(gate_id: str, context: str = "") -> dict:
        """Check a governance gate before acting. Returns a decision the agent MUST honor.

        Args:
            gate_id: id of the gate to evaluate (see list_gates).
            context: short description of the action the agent is about to take.
        """
        g = gates.get(gate_id)
        if not g:
            return {
                "decision": "unknown_gate",
                "gate_id": gate_id,
                "known_gates": list(gates),
            }
        action = g.get("action", "require_human_approval")
        out = _view(g)
        out.update(
            {
                "decision": _DECISION.get(action, "require_human"),
                "context_seen": context,
                "must_honor": True,
            }
        )
        return out

    return mcp


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("blueprint", help="path to a validated/approved <name>.blueprint.json")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8080)
    args = ap.parse_args()

    mcp = build_server(args.blueprint, args.host, args.port)
    print(f"▶ Blueprint governance MCP on http://{args.host}:{args.port}/mcp  "
          f"(set BLUEPRINT_MCP_URL to this)")
    mcp.run(transport="streamable-http")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
