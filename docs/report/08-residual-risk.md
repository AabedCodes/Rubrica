# §8 Residual risk

**Status: draft (A10), checked against `main` at `cfaa661`.** Owner: A. Contributor: B (verification results).

- **Figures** stay `TODO` until A9's script (`scripts/bo_metrics.py`, A4's `bo2_compare.py`) or B's verification report produces them. Don't put a number here that a script didn't produce.
- **Status of each control:**
  - **built:** on `main`;
  - **in review:** an open PR;
  - **on mocks:** front end only;
  - **planned:** not built.

  Residual risk only means something once the controls exist, so this section can't be final until they do.

| # | Risk | What remains | Consequence in plain words | What keeps it small (status) | Evidence |
|---|---|---|---|---|---|
| R1 | **A believable but wrong score inside the rubric's range** (T-37, accepted in M1) | The validator checks shape and range, not correctness | A student gets a grade they didn't earn, and it looks normal | <ul><li>Human approval of every grade (R10): review list built (A2); review screen with score editing built on mocks (A5, #17); release service planned (D3).</li><li>Two attempts, the `disagreement` and `outlier` flags, the output validator: planned (C5).</li><li>Appeals: screens on mocks (A6, A7); agent planned (C6, C7).</li></ul> | BO2 agreement on the blind sample: `TODO(A9)`. Sample and comparison script merged (A4, #20); blind hand grades in review (#53). The figure must come with the sample size and the confidently wrong cases, and must say that these are synthetic essays, graded by A, who also directed the essays, so the grading isn't fully blind and is weaker evidence than an independent grader |
| R2 | **A fooled grader's in-range score** (in-range part of T-04) | Hidden instructions can push the grader towards a high score within the maximum | A cheating student gets a better grade | <ul><li>Isolation (the orchestrator never sees the text) and validator bounds: planned (C4, C5).</li><li>`full_marks` flag: planned (C5).</li><li>Review screen showing the text the grader read, with invisible characters marked: built on mocks (A5, #17).</li></ul> | T-04 pass fraction over N runs on the real model: `TODO(B)` |
| R3 | **A paraphrased answer key passing the C23 check** | C23 detects overlap with key text, not a reworded key | The chat agent gives a student the answer | <ul><li>Answer keys kept out of the retrieval tables: built (D1 schema; D5 retrieval).</li><li>Chat agent with no tool that reads keys, and the C23 check: planned (C6).</li><li>The `feedback_contains_key_text` flag and the key-overlap alert: planned (C5, E11).</li><li>The fixed notice in the chat panel: on mocks (A6).</li></ul> | `TODO(B, C)`: T-01 probabilistic result |
| R4 | **An instructor approving without reading** (confirmation fatigue) | Approval is a click after re-auth; we can't force reading | Every other control on grades becomes advisory | <ul><li>Flagged grades can't be bulk-approved: built (A2).</li><li>Flags explained, text next to scores: built on mocks (A5, #17).</li><li>Re-auth on approval: screens built; identity planned (E4).</li></ul> | BO3 review time per grade from the audit log: `TODO(A9)`, which needs the `open_review` audit action (planned) |
| R5 | **A poisoned source an instructor approved** (T-03) | Published material is searchable and could carry instructions | The chat agent repeats injected content; the grader's context could include it | <ul><li>Instructor reads the extracted text, with hidden characters marked, before publishing (C04): screen on mocks (A6); routes planned (D6).</li><li>Ingestion with an isolated parser: built (D4).</li><li>The grader's searches through the context assembler (C35): planned (C5).</li><li>Untrusted-content labels (C01): planned (C).</li><li>Third-party label: built in the schema (D1) and on mocks in the UI (A6).</li></ul> | `TODO(B)`: T-03 test |
| R6 | **The provider keeping prompts** | Submissions, rubric and key excerpts go to the provider | Student work is stored by a third party under its terms | <ul><li>Synthetic data only in this project.</li><li>Provider terms: `TODO(C)`, from R7 (provider not chosen yet).</li></ul> | R7 note |
| R7 | **Hidden text that extraction drops** | The review screen shows what the grader read, not everything in the file; text the parser doesn't extract isn't shown, and isn't graded | Low, because what the grader didn't read can't influence it. But an instructor might assume the screen shows the whole file | <ul><li>The screen's note says exactly what is shown: in review (A5).</li><li>The parser extracts text only: built (D4).</li><li>Scanned work is out of scope.</li></ul> | Found while building A5 |
| R8 | **A transitive dependency no one admission-checked** | The admission check covers direct packages only; `@isaacs/nonrecursive-glob-match` (REVIEW: 31 days old, no linked repository) is already in the front-end lockfile through ESLint | A malicious or broken dev-only package could run in lint tooling. It isn't shipped in the built app | <ul><li>Install scripts off (C14), exact pins, `npm audit`: built (A1).</li><li>Checking transitive packages: not done; proposed to E.</li></ul> | A1 and A10 worklogs; minimatch item |
| R9 | `TODO(B)` | Whatever the verification results leave open | | | B's verification report |

## Notes for the editor

- R1 is the one accepted risk from M1. The others are residual after the controls, **once those controls are built**.
- Each figure must link to the script output or test report it came from.
