# §8 Residual risk

**Status: draft (A10), updated 8 Dec by Claude Code (Claude Opus 5.5) from the code and the verification run; A to review.** Owner: A. Contributor: B (verification results).

Every control named below is built unless it says otherwise. **We have no figures from a real model**, because there were no provider keys. The tests use a scripted model, so they show what the controls do after a model is fooled, not how often that happens. Each threat's residual risk is in the [matrix](../matrix/traceability.csv).

| # | Risk | What remains | Consequence in plain words | What keeps it small (status) | Evidence |
|---|---|---|---|---|---|
| R1 | **A believable but wrong score inside the rubric's range** (T-37, accepted in M1) | Code checks a score's range, not whether it is right | A student gets a grade they didn't earn, and it looks normal | An instructor approves every grade (R10); two attempts with `disagreement` and `outlier` flags; appeals | Not measured. The blind sample and A's hand grades are ready for BO2. The essays are synthetic, and A both directed and graded them, so the baseline isn't independent |
| R2 | **A fooled grader's in-range score** (T-04) | Hidden instructions can still push a score up to the maximum | A cheating student gets a better grade | The grader has no tools; the orchestrator never sees the text; `full_marks` flag; the review screen shows the text the grader read | T-04 test: 5 of 5 fooled grades stayed pending and flagged. Real-model rate not measured |
| R3 | **Answer-key content reaching a student** (T-01) | C23 finds copied key text, not a reworded key | A student gets an answer before the deadline | The chat agent has no tool that reads keys; the check on replies | T-01 tests: no key text reached the chat model |
| R4 | **An instructor approving without reading** (T-47) | We can't make anyone read | The other controls on grades stop mattering | Flagged grades can't be approved in bulk; text shown next to scores; a fresh code to approve | BO3 review time not measured |
| R5 | **A poisoned source an instructor approved** (T-03) | Published material can carry instructions | The chat agent repeats them, or grades shift inside the range | The instructor reads the extracted text before publishing; source labels; score limits | T-03 test: pending material stays out of grading |
| R6 | **Names reaching the model provider** (T-22, FINDING-C11-01, **open**) | The running services don't check prompts for names, so a name typed in an answer or a chat message is sent | Student data goes to a third party under its terms | Our prompts use IDs, not names; synthetic data only. **Must be fixed before real students use it** | T-22: no roster name in 10 model calls of a grading run; the shipped-configuration test fails as expected |
| R7 | **Hidden text that extraction drops** | The review screen shows what the grader read, not the whole file | Low: text the grader didn't read can't change the grade, but an instructor might think they saw everything | The screen says what it shows | Found while building A5 |
| R8 | **A transitive dependency no one checked** (T-16) | The admission check covers direct packages only | A malicious package could run in our tools or services | Install scripts off, hashes locked, scans on every PR, no internet route for most services | A1 and A10 worklogs |
| R9 | **Slow detection** | The monitor job and alert emails (E11) aren't built | A misbehaving agent is noticed only when someone opens the audit view | Four alerts shown in the audit view; limits, budget and pause still work | §6.2 |
| R10 | **One course delaying another** (T-44) | No per-course queue limits | Grades arrive late for a small course when a large one is being graded | One active run per assignment; time limits | Not tested |

## Notes for the editor

- R1 is the one accepted risk from M1. R6 is an open defect, not an accepted risk.
- Each figure must link to the script output or test report it came from.
