"""C17: the tool names, descriptions and input schemas agents see are pinned.

Any change to backend/mcp_server/descriptions.py or a tool's argument model fails this test
until tests/unit/snapshots/mcp_tools.json is updated in the same PR, which CODEOWNERS routes
to C and B for review (a changed description is a changed prompt; T-04, T-12).

To update after a reviewed change:
    python -m tests.unit.test_mcp_tool_snapshot
then update MCP_TOOLS_SHA256, which the agents check at run time (C9).
"""

import json
from pathlib import Path

from backend.agents.common.mcp_tools import MCP_TOOLS_SHA256, tools_sha256
from backend.mcp_server.tools import tool_manifest

SNAPSHOT = Path(__file__).parent / "snapshots" / "mcp_tools.json"


def _render() -> str:
    return json.dumps(tool_manifest(), indent=2, sort_keys=True) + "\n"


def test_c17_tool_manifest_matches_the_reviewed_snapshot():
    assert SNAPSHOT.read_text(encoding="utf-8") == _render(), (
        "MCP tool names, descriptions or schemas changed: review, then regenerate the snapshot"
    )


def test_c17_agents_pin_the_reviewed_tool_list():
    actual = tools_sha256(json.loads(SNAPSHOT.read_text(encoding="utf-8")))
    assert actual == MCP_TOOLS_SHA256, (
        f"after review, set MCP_TOOLS_SHA256 in backend/agents/common/mcp_tools.py to {actual}"
    )


if __name__ == "__main__":
    SNAPSHOT.write_text(_render(), encoding="utf-8", newline="\n")
