# X: Persons B and C role claim: CODEOWNERS and SC-51 rows

- **Author:** B (@omaaryouussef), also for C (@NourElghaly)
- **Date finished:** 2026-12-05
- **PR / commits:** PR not opened yet; branch `B/X-role-claim` (from `main` at `17e5928`)
- **Threats / controls:** C16 (CODEOWNERS review gate), C17 (tool snapshot needs C and B), SC-51 (coding assistants in the supply-chain inventory); T-16, T-19 (assistant risks in §3 of the policy)
- **Feeds report sections:** §5 (development pipeline and AI-assisted development), §9 (who owned what)
- **AI assistance:** Claude Code (desktop app, Claude Opus 5.5) made the edits, ran the setup checks and wrote this entry, under B's direction. B supplied the GitHub handles, the editor and the choice to skip the `.env` test.

## What was done

- **`CODEOWNERS`:**
  - known handles now include B = `@omaaryouussef` and C = `@NourElghaly`;
  - `01-interfaces.md` is owned by B, C and E (D's handle still missing, so a commented D line stays);
  - B owns `/tests/verification/`, `/tests/authz/` and `/docs/threat-model/`;
  - C owns `/backend/llm/`, `/backend/agents/`, `/backend/mcp_server/` and `/prompts/`; the tool snapshot `tests/unit/snapshots/mcp_tools.json` needs C and B (C17);
  - `CLAUDE.md` and `.claude/` need E and B.
- **B's and C's rows in the SC-51 tool table** (`docs/ai-assisted-development.md` §4). B and C share one Windows machine and one assistant session, so C's row points to B's.
- **Local setup checked** on that machine (see Evidence).

## How

The rows were filled from what the session observed on the machine: the shell (Git Bash and PowerShell on native Windows, so no sandbox), the tools it ran, the installs it made with B's OK, and the credentials it could reach (Git Credential Manager; `gh` not logged in). The editor (Cursor) came from B.

## Decisions

| Decision | Alternatives considered | Why |
|---|---|---|
| One PR for both B and C | Two PRs, one per role | Same machine, same assistant, same facts; B chose one PR |
| Replace the invalid placeholder `# /CLAUDE.md  /.claude/  @AabedCodes @<B>` with two lines | Uncomment it as written | CODEOWNERS takes one pattern per line; the placeholder line would have matched nothing |
| Add B and C owner lines for their plan areas (`tests/verification`, `tests/authz`, `docs/threat-model`, `backend/llm`, `backend/agents`) | Only uncomment the existing placeholders | Those are the "main files" in `docs/plan/README.md` §3; A did the same in their claim |
| Leave `/backend/identity/` with E | Add B, since E4–E6 moved to Omar on 30 Nov | E owns `CODEOWNERS`; changing E's paths is E's call (open item below) |
| Record the deny test as "partly" | Mark it passed | `curl` was refused; the `.env` read was not tried because B skipped it |
| Python 3.13 through `uv python install` | winget `Python.Python.3.13` | No system-wide install or PATH change; `requires-python = ">=3.13,<3.14"` makes uv pick it |

## Deviations from the plan or `01-interfaces.md`

None.

## Evidence

- `curl --version` → refused by the `Bash(curl *)` deny rule (5 Dec).
- `make lint` → `All checks passed!`, `97 files already formatted` (front-end lint skipped: no `npm ci`).
- `make test` → `98 passed, 61 skipped` (skips need the disposable test database or `npm ci`).
- `make secrets` → created the secret files (names only printed; never read).
- `make up` / `make down` → see below.

## Open items

- **B and C:** comment `/claim` on issues #3 (B) and #4 (C); PR #7, which runs the claims workflow, is merged.
- **B:** run the `.env` half of the deny test and update the rows.
- **C:** set C's own git identity before C's first commit on this shared machine (the default identity is B's).
- **For E:**
  - decide whether `/backend/identity/` should add B now that E4–E6 are B's;
  - the auto-mode classifier blocked one setup command that read the user PATH from the registry: no deny rule fired, but it shows the classifier acting as an extra guard rail;
  - setup lesson: during the make install the assistant passed `--accept-source-agreements` to winget without asking B first. That accepted the winget source terms on B's behalf, and it is recorded here as an assistant mistake (policy §6).
- D's handle is still missing from `CODEOWNERS`.
