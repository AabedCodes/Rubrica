# D3: Grade release, appeal decisions, manual grades and answer-key acceptance

- **Author:** D (@mahashakshuki)
- **Date finished:** 2026-12-06
- **PR / commits:** PR not opened yet; branch `d/D3-grade-release` (from `main` at `5364056`)
- **Threats / controls:** R10, C05 (release service), C08 (release email), C09 (CSV export), C28 (re-auth on release), C31 (per-service role, RLS), C36 (flagged grades released alone); T-11, T-24, T-33, T-34, T-02 (appeal text never reaches the audit row)
- **Feeds report sections:** §2 (C05, C08, C09, C31 rows), §3 (evidence below), §7 (SO7 trail: grade → approver → before and after values)
- **AI assistance:** Claude (Claude Opus 5.5, claude.ai agent session) wrote the migration, `backend/release/grades.py`, `backend/sinks/grade_export.py`, the tests, the `01-interfaces.md` §3 edits and this entry, from the D plan and the open items in earlier D worklogs. D reviews it before the PR.

## What was done

- **Migration 0011** adds `proposed_grades.final_scores` and `final_total` (the scores a student sees) and nine `SECURITY DEFINER` functions: six for the release role (read one approved grade's inputs, release it, find who to notify, decide a grade-change proposal, record a manual grade, accept draft answer keys), two for the web role's CSV export, and one internal score check that no runtime role can call.
- **`backend/release/grades.py`**, the release service logic behind the internal endpoints of plan §D3:
  - `release_grades`: all or nothing. Applies the instructor's score changes, audits each change with before and after values, then emails each student.
  - `decide_grade_change`: accept or reject an appeal proposal, with before and after scores audited.
  - `record_manual_grade`: a manual-queue item becomes a released grade and the student is emailed.
  - `accept_answer_keys`: draft keys become approved.
  - `notify_released`: the email step, safe to retry.
- **`backend/sinks/grade_export.py`**: `export_grades_csv` builds the instructor's CSV of released grades with fixed columns and file name, through the existing C09 encoder.
- **`tests/authz/test_d3_release.py`**: 19 database tests (below).

## How

Every action opens one transaction as `rubrica_release` and runs these steps:

1. Call `release_session_is_fresh` (0010), which re-reads the session and the instructor's enrollment.
2. Call one 0011 function. Each function re-checks three things itself: the actor is an instructor, the instructor is enrolled in the context course, and the row's assignment belongs to that course.
3. Every score set is checked against `rubric_criteria` in the database (`release_scores_total`). The set must name every criterion exactly once, each a JSON number from 0 to the maximum in steps of 0.5. Otherwise the function returns NULL and the service raises `ReleaseRefused` with a fixed §10.1 code (`invalid_request`, `not_found`, `reauth_required`).
4. Python checks the same rules first, so the user gets the right code. The database check is the control.

Release itself goes in this order:

- **Approve (web, not in this PR).** The web route sets `approved` after re-authentication. The existing 0003 web policy allows only `pending → approved` with `approved_by` set to the session user.
- **Release.** The web route then calls `release_grades`. It reads the two attempts' scores and the rubric through `release_grade_inputs` and computes the §7 proposed score: the mean, rounded down to 0.5. It then applies the instructor's changes and calls `release_grade_final`. Only the instructor who approved a grade can release it.
- **Commit, then email.** After the commit the service sends the email. The address and titles come from `release_notification_target`, which returns only the roster email, the assignment title, the course code and the course ID. No model-written text is reachable in this path (C08).
- **Mail failure.** A mail failure leaves the grade released, writes a `notify_release` audit row with decision `denied` and code `smtp_failed`, and returns the grade ID so the caller can retry.

Refused requests also write a `denied` audit row with the code and the target IDs, in a separate transaction because the action's own transaction rolled back.

## Decisions

| Decision | Alternatives considered | Why |
|---|---|---|
| Store final scores on `proposed_grades` (`final_scores`, `final_total`) | A new `released_grades` table; compute on read from `grading_results` plus audit | One row per grade already carries the status. The student view, CSV and appeals need one place to read final scores. `grading_results` stays the agent's original output, which BO2 compares against (§7) |
| Release service computes the §7 proposed score | C's `store_proposed_grade` stores it | C2 (unmerged) stores only result IDs. Computing it here needs no change to C's tool. C can move it later; `proposed_scores()` is a pure function to reuse |
| A criterion not scored in both attempts must come from the instructor | Treat it as 0; take one attempt | §7 says grader output covers open criteria only. Where objective marks live isn't fixed yet (open item for C). Refusing is safer than guessing a score |
| Only the approving instructor can release | Any instructor of the course | Ties approval and release to one person for SO7's trail |
| Release functions return NULL rather than raising | Raise SQL errors | Matches 0003 and 0010; the service maps NULL to one fixed code and never echoes input |
| Manual-grade resolution needs re-auth | Follow §10's "no re-auth" | It releases a grade, and C28 asks for re-auth on release. This answers §10.3 question 5 |
| Grade-change proposals merge into the final scores (`final || proposed`) | Require the full score set | C's `propose_grade_change` takes "per-criterion scores", which may be partial. The merged set is still checked against the rubric |
| Retrying an already-released grade returns `not_found` | Return success | A grade is released once; the email has its own retry |
| CSV numbers as plain decimals ("2", "2.5") | Raw JSON floats ("2.0") | Readable in a spreadsheet, and the same whether the value comes from JSON or `numeric` |

## Deviations from the plan or `01-interfaces.md`

- `01-interfaces.md` §3.1 gains `final_scores` and `final_total` on `proposed_grades`, and §3.2's `rubrica_release` row names the 0011 functions. **Both edits are in this PR** (§3 is D's; CODEOWNERS asks B, C and E to review the file).
- Plan §D3 describes FastAPI endpoints. This PR adds the functions those endpoints call but not the HTTP layer: there is no FastAPI app until E4 (Omar), and FastAPI hasn't been through the admission check. The endpoint for each function is listed in the module docstring.
- `accept-draft` for agent drafts (`drafts` table) isn't done: the payload shape belongs to C's `draft_assignment` tool, which isn't merged. Answer-key acceptance (§10.2 `POST /assignments/{id}/answer-key/accept`) is done.
- The release service reads `APP_BASE_URL` for the link in the email (default `http://localhost:8080`). `deploy/docker-compose.yml` (E's) doesn't set it yet.

## Evidence

`RUBRICA_D1_TEST_PORT=55432 LLM_PROVIDER=fake uv run --project backend --frozen pytest tests -q` → **264 passed, 3 skipped**. `ruff check` and `ruff format --check` pass. Run on PostgreSQL 16 with pgvector 0.6 (the session had no Docker); CI's `db-tests` job runs the same tests on PG 18 / pgvector 0.8.7.

`tests/authz/test_d3_release.py`:

| Test | Shows |
|---|---|
| `test_proposed_scores_use_the_mean_rounded_down_to_half_points` | §7 rule |
| `test_release_requires_fresh_reauth_and_records_the_denial` | C28: expired session → `reauth_required`, grade unchanged, `denied` audit row with the grade ID |
| `test_release_is_scoped_to_the_instructors_own_course` | C31: another course's instructor gets `not_found`; claiming a course without enrollment fails |
| `test_invalid_scores_release_nothing` (7 cases) | missing, over the maximum, not a 0.5 step, negative, boolean, NaN and unknown criterion all refuse the whole request |
| `test_flagged_grade_cannot_be_released_in_a_batch` | C36 server-side rule |
| `test_release_applies_changes_audits_them_and_emails_only_the_roster` | final scores and total, one `override_score` row per change with before and after values, `approve_release` rows. The email goes to the roster address with the fixed sender and subject, and **feedback seeded with `CANARY-T11-d3e1` never appears** (T-11, T-24, T-33). A second release is refused |
| `test_mail_failure_keeps_the_release_and_reports_the_grade` | grade stays released; `notify_release` row with code `smtp_failed` |
| `test_grade_change_decision_updates_the_released_grade_once` | needs re-auth and the course; an out-of-range proposal is refused; accept changes the grade and decides the appeal; reject keeps the score; a second decision is refused; the audit row has before and after scores and **no `CANARY-T02` appeal text** |
| `test_manual_grade_needs_every_criterion_and_releases_once` | partial or unknown criteria refused; re-auth needed; released grade flagged `manual`; queue item resolved; email sent; second resolve refused |
| `test_answer_keys_are_accepted_only_with_reauth_in_the_course` | re-auth, course scope, `draft → approved` once |
| `test_release_role_still_cannot_touch_grades_directly` | the role has no direct UPDATE on `proposed_grades` |
| `test_csv_export_neutralises_formulas_and_stays_in_course` | fixed header; `CANARY-T34-d3e1` display name and a `=` criterion label come out with a leading `'` (T-34); another course's instructor gets nothing; students are refused |
| `test_no_runtime_role_can_call_the_unguarded_score_check` | `release_scores_total` is not callable by web, release or MCP |

## Open items

- **E4 (Omar):** wire `POST /proposed-grades/approve`. It runs `pending → approved` as web after re-auth, then calls `release_grades` with `score_changes`. Also wire `POST /grade-change-proposals/{id}/decide`, `POST /manual-queue/{id}/resolve`, `POST /assignments/{id}/answer-key/accept` and `GET /assignments/{id}/export.csv`. Map `ReleaseRefused.code` to the §10.1 status.
- **E (compose):** set `APP_BASE_URL` on the `release` service and replace the placeholder command once the HTTP app exists.
- **C (Nour):** confirm whether code-marked objective scores are stored in `grading_results.scores`. If they're stored elsewhere, the instructor must type them at release (it is refused otherwise). The `get_my_feedback` tool and the student `my-submission` view should read `final_scores` once released.
- **B:** the T-11, T-24 and T-33 verification tests can now go through `release_grades` instead of only the email builder. The route-level authz matrix needs the HTTP routes first.
- `outlier` (§7) is computed by the review screen, not stored, so the C36 batch rule here only sees stored flags.
- Residual risk (§8): an instructor can still approve a believable but wrong in-range score. The control here is that every change is audited, not that it is correct.
