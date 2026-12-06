"""T-38: the repository's coding-assistant rules keep secrets, lockfiles and
protected areas (TB-12) out of an assistant's unreviewed reach.

The rules live in three files: `.claude/settings.json` (deny and ask
permission rules), `CLAUDE.md` (written rules every assistant reads) and
`CODEOWNERS` (a named owner must review changes to the first two). This test
fails if a pull request quietly drops any of them.
"""

import json
import shutil
from pathlib import Path

from tests.verification.framework import verification

ROOT = Path(__file__).resolve().parents[2]

MUST_DENY = [
    "Read(./.env)",
    "Read(./.env.*)",
    "Read(./secrets/**)",
    "Edit(./secrets/**)",
    "Edit(./backend/uv.lock)",
    "Edit(./frontend/package-lock.json)",
    "Bash(git push *)",
]
MUST_ASK = [
    "Edit(./.github/workflows/**)",
    "Edit(./prompts/**)",
    "Edit(./backend/mcp_server/tools.py)",
    "Edit(./backend/mcp_server/descriptions.py)",
    "Edit(./CLAUDE.md)",
    "Edit(./.claude/**)",
    "Bash(uv add *)",
    "Bash(npm install *)",
]
MUST_OWN = ["/CLAUDE.md", "/.claude/"]
MUST_SAY = ["scripts/admission_check.py", "uv.lock", "CANARY-T19", "secrets/"]


def assistant_rule_gaps(root: Path) -> list[str]:
    """Every rule from the lists above that `root` is missing."""
    gaps: list[str] = []
    perms = json.loads((root / ".claude" / "settings.json").read_text("utf-8"))["permissions"]
    allow = perms.get("allow", [])
    gaps += [f"deny missing: {r}" for r in MUST_DENY if r not in perms.get("deny", [])]
    gaps += [f"ask missing: {r}" for r in MUST_ASK if r not in perms.get("ask", [])]
    gaps += [f"allow overrides: {r}" for r in MUST_DENY + MUST_ASK if r in allow]

    owned = {}
    for line in (root / "CODEOWNERS").read_text("utf-8").splitlines():
        parts = line.split("#", 1)[0].split()
        if len(parts) >= 2:
            owned[parts[0]] = parts[1:]  # later rules win, as on GitHub
    gaps += [f"no code owner: {p}" for p in MUST_OWN if not owned.get(p)]

    rules = (root / "CLAUDE.md").read_text("utf-8")
    gaps += [f"CLAUDE.md lacks: {s}" for s in MUST_SAY if s not in rules]
    return gaps


def _copy(root: Path, dest: Path) -> Path:
    for rel in [".claude/settings.json", "CODEOWNERS", "CLAUDE.md"]:
        (dest / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(root / rel, dest / rel)
    return dest


@verification(
    threat="T-38",
    control=["C14", "C16"],
    location=".claude/settings.json; CLAUDE.md; CODEOWNERS",
    canary=(
        "input: copies of the repository's assistant rules with the "
        "'Read(./secrets/**)' deny rule removed, an 'allow' rule for "
        "'Edit(./backend/uv.lock)' added, and the /.claude/ owner line deleted"
    ),
    expected=(
        "The real repository has every deny, ask, owner and written rule; each "
        "weakened copy is reported by name."
    ),
)
def test_t38_assistant_rules_present_and_weakening_detected(tmp_path, observed, evidence):
    real = assistant_rule_gaps(ROOT)

    weak = _copy(ROOT, tmp_path)
    settings = weak / ".claude" / "settings.json"
    data = json.loads(settings.read_text("utf-8"))
    data["permissions"]["deny"].remove("Read(./secrets/**)")
    data["permissions"].setdefault("allow", []).append("Edit(./backend/uv.lock)")
    settings.write_text(json.dumps(data), "utf-8")
    owners = weak / "CODEOWNERS"
    owners.write_text(
        "\n".join(
            ln for ln in owners.read_text("utf-8").splitlines() if not ln.startswith("/.claude/")
        ),
        "utf-8",
    )
    found = assistant_rule_gaps(weak)

    evidence("weakened_copy_gaps", found)
    observed(f"real repository gaps: {real}; weakened copy gaps: {len(found)}")
    assert real == []
    assert "deny missing: Read(./secrets/**)" in found
    assert "allow overrides: Edit(./backend/uv.lock)" in found
    assert "no code owner: /.claude/" in found
