# §5 Development pipeline security (draft)

Owner: E; every member contributes their tool row. The brief asks for: the CI security gates, and the AI-assisted development policy, covering tools used, their read/write/execute scope, the rules and configuration files and how they were reviewed, and the review gate for AI-authored changes. The policy itself is [`docs/ai-assisted-development.md`](../ai-assisted-development.md); this section summarises it with evidence.

## 5.1 Source control

- `main` is protected, for admins too: changes arrive by pull request only, with one approval and all 12 CI checks green. A new commit cancels earlier approvals. (Checked 9 Dec. On 22 Nov none of this was enforced: PR #7 could be merged with no reviews.)
- `CODEOWNERS` names the suggested reviewer per area, which GitHub doesn't enforce: any member's approval counts (deploy, CI, identity, scripts, the AI-BOM, the assistant rules: E; MCP and prompts: C; database: D). D's handle was never added.
- The PR template asks for threat and control IDs, AI assistance (which tool, which parts), admission-check output for new dependencies, and has a reviewer checkbox "I read every AI-written line".
- gitleaks runs as a pre-commit hook locally; CI is the real gate (E8).

## 5.2 CI gates

| Job | Fails the build when | Status |
|---|---|---|
| `lint` | ruff finds an error or unformatted code; `uv.lock` is stale | done |
| `test` | any unit, authz or deterministic verification test fails (`LLM_PROVIDER=fake`) | done |
| `pins` | an action isn't pinned to a 40-hex SHA; an image or `FROM` has no digest; a lockfile is missing | done |
| `compose-smoke` | `make up` doesn't reach all-healthy; any egress or isolation check fails | done |
| `deps` | Trivy or OSV-Scanner report a High or Critical finding not in `security/accepted-findings.toml` | done |
| `secrets` | gitleaks finds anything in the full history | done |
| `models` | a pickle-based model file, or a model lock without a fixed revision and hashes | done |
| `admission` | a direct dependency is added or bumped without its admission output in the PR | done |
| `images-sbom` | Trivy finds a High or Critical issue with a fix available | done |
| `images-sbom` | the CycloneDX generation or merge fails | done |
| `frontend` | front-end lint, types, tests, build or `npm audit` fail | done |
| `db-tests` | a database, authorization or verification test fails, or a Critical or High threat has no passing test | done |

Workflow hardening (C16): the top-level token has `permissions: contents: read`; checkout uses `persist-credentials: false`; `pull_request_target` is never used. The role-claim workflow has `issues: write` only and reads the comment text inside JavaScript, never in a shell.

## 5.3 AI-assisted development

**How much AI we used.** A lot: all 84 worklog entries disclose AI help. 72 name Claude (Claude Opus 5.5) and 12 name Codex, which D used for early data work. The assistants wrote most of the code, tests and documents. Members chose the work, approved plans and reviewed the pull requests. The blind BO2 grades are A's own, by hand.

**Rules.** `CLAUDE.md` tells every assistant: never touch secrets, never add a package without the admission check, never edit lockfiles by hand, use synthetic data only, and disclose AI authorship in every PR.

**What enforces them.** The deny rules in `.claude/settings.json` block common mistakes, but they are not a sandbox: on native Windows, commands run with the member's full access. The real controls don't depend on the assistant: branch protection, CI and human review.

**Review gate.** The PR says which assistant wrote which parts, and another member reviews it.

| Member | Assistant | Reach | Deny-rule test |
|---|---|---|---|
| A | Claude Code | files, shell, and GitHub as A | partly: a command touching `.env` was blocked; `curl` not tried |
| B and C | Claude Code, on a shared machine | files and shell, unsandboxed | partly: `curl` refused; `.env` not tried |
| D | Claude and Codex (from the worklogs) | not recorded | not recorded |
| E | Claude Code | files and shell, unsandboxed, and GitHub as the repo admin | passed on 7 Dec in a separate session, but the rules weren't enforced in E's main session |

**A mistake that review caught.** In PR #51, the AI-written tool that stores proposed grades counted the existing grades and then added one, without a lock. Two calls at once could have stored an extra grade. A (Joudy) found it in review, and `backend/mcp_server/tools.py` now takes a lock first.

**Finding from 22 Nov:** the assistant session that built the foundations was started outside the repo, so the project's deny rules weren't loaded. It pushed and used the GitHub API with E's credential, at E's request. Since then, the rule is to start assistants from the repo root.
