# B7: Threat-model revision for M2

- **Author:** B (@omaaryouussef)
- **Date finished:** 2026-12-06
- **PR / commits:** PR not opened yet; branch `B/B7-threat-model-revision`
- **Threats / controls:** new T-38 to T-48; re-rated T-01 to T-37; C14, C16 (new tests)
- **Feeds report sections:** §1 (threat model changes, revised DFDs), §3 (T-38, T-41 evidence), §8 (new residual risks)
- **AI assistance:** Claude Code (Claude Opus 5.5) wrote all of this PR under B's direction: the new threats and ratings, the `m2_*` columns, the `changes.md` update, `scripts/draw_dfd.py` and the four SVGs, the T-38 and T-41 tests, and this entry. B chose the scope, approved the plan and the SVG-from-a-script approach, and supplied the lecture slides.

## What was done

- `threats.csv` has eleven new threats, T-38 to T-48, each with a lecture source and rated on the M1 scale. T-38 is High; the other ten are Medium.
- Every M1 threat was re-rated in new columns `m2_likelihood`, `m2_impact`, `m2_risk`, `m2_level` and `m2_evidence`, with the reason and the test or code behind it. The M1 columns are untouched. Levels went from 7 Critical / 22 High / 8 Medium (M1, T-01 to T-37) to 4 / 10 / 28 / 6 Low across all 48.
- `changes.md` now has a status column for the design changes, this week's changes (2–6 Dec), the new threat table with owners, the candidates examined and not added, the lecture coverage, and a table of the new diagram IDs.
- Revised DFDs (`docs/threat-model/dfd-l0.svg`, `dfd-l1.svg`, `dfd-l2.svg`) and the build-pipeline diagram for TB-12 (`dfd-pipeline.svg`) that M1 promised, all drawn by `scripts/draw_dfd.py`.
- Two verification tests: `test_T38_coding_assistant_rules.py` and `test_T41_ci_permissions.py`.

## How

- **Sources.** I read W7L1, W7L2, W8L2, W9L1, W10L2, W11L1, W11L2 and W13L1, then checked each candidate against the build before adding it. The lecture source goes in the row's `m2_evidence` and in `changes.md`.
- **Re-rating.** A rating changed only where a passing test or a piece of code shows the control. Almost every change is to likelihood. T-15 is the exception: its impact dropped because the parser container has nothing to steal. Evidence that exists only on an unmerged branch says so ("branch …, not merged").
- **Diagrams.** `draw_dfd.py` uses only the standard library and every coordinate is written out by hand, so a diff shows what moved. I rendered each SVG in the browser pane and fixed overlapping labels and crossings before committing. Run `python scripts/draw_dfd.py` again after editing the script.
- **T-38 test.** It checks that `.claude/settings.json` still has the deny rules (`.env`, `secrets/`, lockfiles, `git push`) and the ask rules (workflows, `prompts/`, `tools.py`, `descriptions.py`, `CLAUDE.md`, `.claude/`, `uv add`, `npm install`), with no `allow` that overrides them. It also checks that `CODEOWNERS` names an owner for `/CLAUDE.md` and `/.claude/`, and that `CLAUDE.md` still states the admission-check, lockfile, `CANARY-T19` and `secrets/` rules. A weakened copy of the files must be reported by name.
- **T-41 test.** It parses every workflow with PyYAML (already a dependency) and fails on three things: a `pull_request_target` or `workflow_run` trigger, a missing top-level `permissions` block, or any `write` grant except role-claims' `issues: write`.

## Decisions

| Decision | Alternatives considered | Why |
|---|---|---|
| Keep the M1 columns and add `m2_*` columns | overwrite likelihood and impact | the brief says to keep the M1 rating next to the new one; `check_coverage.py` keeps gating on the M1 `level`, so lowering a rating can't take a threat out of the gate |
| Count evidence that is only on an unmerged branch, marked "not merged" | wait for the merges | B7 is due now and the branches are written; the label tells the reader, and the rating goes back to M1 if a branch is dropped |
| T-38 rated 3×4 = 12 (High) | Medium | it already happened once (remediation log row 3: an assistant session started outside the repo skipped the deny rules), and an assistant can reach `CLAUDE.md`, the workflows and the lockfiles |
| Number the proxies and pipeline stages as processes 9–15, with 5.1 for the parser | draw them as unnumbered infrastructure | every element in the report needs an ID; 5.1 follows the L2 sub-process style |
| Draw 8 LLM API outside the system, behind TB-9 | keep the M1 copies inside each privileged context | the provider isn't ours; M1 drew three copies of it, which hid that every call now goes through one proxy |
| Close the gaps in the new IDs (F41–F64, F2.14–F2.16) | leave gaps from drafts | nothing referred to the draft IDs yet |
| Not added: memory poisoning, MCP rug pull, chained tools | add all three | each one is either not possible in our design or already covered by another row; the reasons are in `changes.md` |
| SVG from a script | edit the M1 PNGs; draw.io | B's choice: easy to review as a diff, no new dependency |

## Deviations from the plan or `01-interfaces.md`

- **Process numbering.** `CLAUDE.md` lists processes 1–8. This PR adds 9–15 and 5.1, plus D12–D15, E7–E11, F41–F64 and F2.14–F2.16. They're defined in `changes.md`. `01-interfaces.md` doesn't number processes, so it is unchanged. The `CLAUDE.md` conventions line should say "processes 1–15" after this merges. That change needs E's and B's review (CODEOWNERS), so it isn't in this PR.
- **Coverage test count.** `tests/unit/test_check_coverage.py` pinned the register at 37 threats and 29 Critical/High. It now expects 48 and 30.
- **Owners for the new tests.** I added the two new test files to B's plan file layout list so `check_coverage.py` shows B as their owner.

## Evidence

- `make lint`: all checks passed.
- `make test`: 247 passed, 3 skipped. The skips are the network admission test and the 2 browser-layer tests, which need `npm ci`.
- Verification suite with `--verification-results`: 19 passed, 2 skipped. `scripts/check_coverage.py --results`: T-38 and T-41 are covered. The 15 Critical/High gaps it lists were all open on `main` before this PR. Several of them (T-12, T-22, T-27) have tests on branches that aren't merged yet.
- Both new tests fail their weakened fixture and pass on the real repository. They run in CI as part of the existing `test` job; no workflow change was needed.
- I looked at all four SVGs in the browser pane before committing.

## Open items

New threats without a test yet:

| Threat | Owner | What's needed |
|---|---|---|
| T-39 | B | extend the T-38 test to fail on a new `.mcp.json`, `.devcontainer/` or `.vscode/tasks.json` |
| T-40 | E | residual: assistant tooling installed on personal machines is outside the repo's controls |
| T-42 | E | log-masking test beyond the E5 token checks |
| T-43 | E | `egress_smoke.sh` already runs in CI; wrap it as a `@verification` test |
| T-44 | D | per-course queue limits, then a starvation test |
| T-45 | C | budget-cap test once E9 exists; the loop-limit tests are on `C/C3` and `C/C4` |
| T-46 | C | waits for the chat agent (C6) |
| T-47 | A | BO2 agreement measurement |
| T-48 | C | the C2 401 and allowed-host tests in PR #51 cover it; tag them T-48 once merged |

Other open items:

- **Slides not read.** The W12, W14 and W15 slides weren't available, so the brief's Week 14 isolation patterns haven't been checked. Add any threats from them once the slides are in.
- **`scripts/export_threats.py` overwrites this file.** It regenerates `threats.csv` from the M1 report, which would drop T-38 onward and the `m2_*` columns. Don't rerun it. E should either retire it or teach it to keep the extra rows.
- **Ratings that depend on unmerged branches.** These include T-04, T-05, T-12, T-18, T-22, T-27, T-32 and T-45. If one of those branches isn't merged, put that threat's M1 rating back.
- **Owner label bug.** `check_coverage.py` labels role B as "Aabed (B)" in its owner column. This is a `ROLE_NAMES` bug that was already there; E owns the script.
- **FINDING-C11-01.** It's in `changes.md`, but it still needs a GitHub issue once the T-22 branch merges.
