# D9: Clean released feedback before it reaches the student, and review of #75

- **Author:** D (@mahashakshuki)
- **Date finished:** 2026-12-08
- **PR / commits:** #78 (into `B/D6-course-routes`, #75)
- **Threats / controls:** C07 (server half), T-09
- **Feeds report sections:** §2 (C07 row), §3
- **AI assistance:** Claude (Claude Opus 5.5, claude.ai agent session) reviewed #75's D parts, wrote the fix, the test and this entry.

## What was done

- In `backend/app/routes/assignments.py`, `_grade` now runs `clean_model_text` on each criterion's feedback before `GET /assignments/{id}/my-submission` returns it.
- Added `tests/unit/test_d9_released_feedback.py`.
- Reviewed #75's D parts (`assignments.py`, `content.py`, `oversight.py`, migration `0018`) as D's owner.

## How

`clean_model_text` (D9, the server half of C07) existed but wasn't called anywhere, so model-written feedback reached the student unchanged and the browser's `SafeMarkdown` was the only layer. A small `_clean` helper applies it to strings and returns `None` for anything else.

## Decisions

| Decision | Alternatives considered | Why |
|---|---|---|
| Clean when returning | Clean when the grader stores feedback | The read path covers rows already stored and every future writer. The stored text stays as the model wrote it, for the audit trail |
| Leave `chat.py` alone | Fix it here too | It's C's code; flagged in the PR for C to check |

## Deviations from the plan or `01-interfaces.md`

None.

## Evidence

The new test feeds feedback containing a `CANARY-T09-d9f1` image and an `<img>` tag. The output has `[image removed]`, no canary and no tag, and non-text feedback becomes `None`. Full suite on this branch: 528 passed, 3 skipped, 1 expected failure (T-22), PostgreSQL 16 locally.

## Open items

- C: check whether chat replies pass `clean_model_text`.
- `save_answer_key` doesn't check `criterion_id` in SQL; the route does. Defence in depth only.
