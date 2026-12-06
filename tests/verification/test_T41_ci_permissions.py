"""T-41: no CI workflow (TB-12) runs pull-request code with write access.

Checks every workflow for the three things that let PR or agent-written code
act with the repository's token: a `pull_request_target` trigger, a missing
top-level `permissions` block (GitHub's default can be read-write), and any
write permission beyond the role-claims workflow's `issues: write`.
"""

from pathlib import Path

import yaml

from tests.verification.framework import verification

ROOT = Path(__file__).resolve().parents[2]
# The one write grant the team agreed: role-claims assigns issues (C16).
ALLOWED_WRITES = {("role-claims.yml", "issues")}


def _perm_writes(perms) -> list[str]:
    if perms in ("write-all",):
        return ["*"]
    if isinstance(perms, dict):
        return [k for k, v in perms.items() if v == "write"]
    return []


def workflow_problems(workflows: Path) -> list[str]:
    problems: list[str] = []
    for wf in sorted(workflows.glob("*.y*ml")):
        doc = yaml.safe_load(wf.read_text("utf-8")) or {}
        # PyYAML reads the bare key `on` as True.
        triggers = doc.get("on", doc.get(True, {}))
        names = [triggers] if isinstance(triggers, str) else list(triggers or [])
        if "pull_request_target" in names or "workflow_run" in names:
            problems.append(f"{wf.name}: privileged trigger {names}")
        if "permissions" not in doc:
            problems.append(f"{wf.name}: no top-level permissions block")
        grants = [("<top>", p) for p in _perm_writes(doc.get("permissions"))]
        for job, body in (doc.get("jobs") or {}).items():
            grants += [(job, p) for p in _perm_writes((body or {}).get("permissions"))]
        for job, p in grants:
            if (wf.name, p) not in ALLOWED_WRITES:
                problems.append(f"{wf.name}: {job} has {p}: write")
    return problems


@verification(
    threat="T-41",
    control="C16",
    location=".github/workflows/ci.yml; .github/workflows/role-claims.yml",
    canary=(
        "input: fixture workflow triggered by 'pull_request_target' with no "
        "top-level permissions and a job granting 'contents: write'"
    ),
    expected=(
        "All three problems are reported for the fixture; the real workflows "
        "have none (only role-claims' issues: write)."
    ),
)
def test_t41_no_privileged_trigger_or_write_token(tmp_path, observed, evidence):
    (tmp_path / "bad.yml").write_text(
        "on:\n  pull_request_target:\n"
        "jobs:\n  build:\n    permissions:\n      contents: write\n"
        "    runs-on: ubuntu-24.04\n    steps:\n      - run: make test\n",
        "utf-8",
    )
    found = workflow_problems(tmp_path)
    real = workflow_problems(ROOT / ".github" / "workflows")

    evidence("fixture_problems", found)
    observed(f"fixture problems: {len(found)}; real workflow problems: {real}")
    assert any("privileged trigger" in p for p in found)
    assert any("no top-level permissions" in p for p in found)
    assert any("contents: write" in p for p in found)
    assert real == []
