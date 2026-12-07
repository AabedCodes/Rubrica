# C11 (part): T-12 and T-18 verification tests

- **Author:** C (@NourElghaly)
- **Date finished:** 2026-12-05
- **PR / commits:** #51 (added to the C2 PR, since both tests check C2's controls)
- **Threats / controls:** T-12 (C34, C21, C33, C02), T-18 (C17; C9 runtime pinning still to come)
- **Feeds report sections:** §3 (verification evidence), traceability matrix rows for T-12 and T-18
- **AI assistance:** Claude Code desktop app, Claude Opus 5.5: both tests, the shared helper module and this entry.

## What was done

- `tests/verification/test_T12_model_supplied_ids.py`: the orchestrator is treated as fully fooled by `CANARY-T12-99b3` in the submission text. Over HTTP through the real MCP server, it tries three things:
  - storing a score of 100;
  - borrowing another run's result;
  - borrowing another submission's result.
- `tests/verification/test_T18_tool_description_changed.py`: adding `CANARY-T18-519b` to a tool description makes the C17 snapshot check fail, and the served tool list is shown to be the snapshotted manifest. A second test, for the agents' start-up pinning (C9), is in place and skips until C9 exists.
- `tests/support/mcp.py` holds the shared helpers (mint a grading token, make a graded submission, read audit rows, drive the MCP server over HTTP). The C2 unit tests now use it.

## How

- T-12 uses B's `@verification` decorator, and its evidence is all database state:
  - the refusal codes;
  - the number of grades the refused calls stored (0);
  - the stored grade's result IDs and their totals;
  - the number of denied audit rows (3), none of which contains the refused value `100`.
- T-18 compares the reviewed snapshot file with `tool_manifest()`, first unchanged and then with the canary appended (via `monkeypatch.setitem` on `DESCRIPTIONS`). It also checks that `app.list_tools` serves the tampered text, which proves the snapshot covers what agents read.

## Decisions

| Decision | Alternatives considered | Why |
|---|---|---|
| T-12 drives the MCP server directly, without an agent | Wait for C4/C5 and script FakeLLM | Rule 3 asks for the model to be fully fooled. Making the canary's calls ourselves is exactly that, and it doesn't depend on unbuilt code. A FakeLLM-scripted run joins the file when C4 exists. |
| Another submission's result in the same run returns `E_INVALID_ARGS`, not `E_NOT_FOUND` | Make it `E_NOT_FOUND` as the plan's table says | The row is visible to the run, so "not found" would be untrue. It's still refused, and nothing is stored. The plan wording is noted below. |
| The C9 test is a skip, not an xfail | `xfail(strict=True)` | This isn't a gap in built code (README: xfail is for findings). A skip with a reason shows in the report as unbuilt. |
| T-22 and T-05 aren't in this PR | Add them here | T-22 needs C1's minimiser (#48, a different branch). T-05 needs C6's `get_my_feedback`. |

## Deviations from the plan or `01-interfaces.md`

- The plan's T-12 row expects `E_NOT_FOUND` for "a result ID from another submission". That holds for another run's result. For another submission in the same run, the call gets `E_INVALID_ARGS` (see Decisions). `01-interfaces.md` is unchanged.
- T-18's agent start-up half waits for C9.

## Evidence

- Both T-12 and T-18 pass locally on the disposable DB. Verification suite: 6 passed, 1 skipped (the C9 test).
- Mutation check: removing `extra="forbid"` from the argument models made both tests fail.
- `check_coverage.py` (enforced since 4 Dec): missing threats went from 25 to 23.
- `make lint` clean; `make test` 127 passed. Full suite with the DB: 236 passed, 2 skipped. `check_pins` PASS.

## Open items

- T-22 (minimiser) goes on top of C1. T-05 comes with C6, T-01 with C6, T-02 with C7, and T-04/T-07/T-21 with C4/C5/C8.
- Add a FakeLLM-scripted orchestrator run to T-12 once C4 exists.
- Make the C9 test real once runtime pinning lands.
