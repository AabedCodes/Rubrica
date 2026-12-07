# C8: citation checker

- **Author:** C (@NourElghaly)
- **Date finished:** 2026-12-07
- **PR / commits:** branch `C/C8-citation-checker`, on top of #71
- **Threats / controls:** T-07, T-21, T-08; C06, C26, C36
- **Feeds report sections:** §2, §3, §8
- **AI assistance:** Claude Code (Claude Opus 5.5) wrote the code, the checker prompt, the tests, the doc changes and this entry. Nour approved the plan.

## What was done

- Code finds up to five web citations in a submission, with the sentence around each one.
- D's fetcher saves each page. The evidence checker (process 2.6), a model with no tools, answers with one of four words.
- Verdicts are stored in `citation_verdicts` and appear on the review route. Anything other than `supports` sets `citation_not_supported`, so that grade can only be approved on its own.
- T-07 and T-21 have verification tests.

## How

`backend/agents/grading/citations.py` does the extraction, the fetch and the checker call. `grade_submission` calls it once both grader attempts are accepted. If an attempt was rejected, an instructor grades the submission by hand and nothing is fetched.

`read_verdict` accepts only an object with exactly one key, `verdict`, holding one of the four words. Anything else counts as `unreadable`. The orchestrator sees only those words.

Protected files changed for this task: `prompts/checker.md` (new), `backend/mcp_server/tools.py` (one more flag name in `AGENT_FLAGS`) and `01-interfaces.md`.

## Decisions

| Decision | Alternatives considered | Why |
|---|---|---|
| The check runs in code inside `grade_submission` | a separate `check_citations` tool for the orchestrator, as planned | a model can't skip it, and the flag is stored before the grade is proposed |
| More than 5 citations, or more than 100 links, sets the flag | ignore the rest | a student could put the bad link sixth |
| Claims up to 500 characters, 2,000 characters searched on each side of a link, pages up to 20,000 characters | no limits | a text full of links made the first version slow; the slowest test case now takes 0.08 s |
| A fetcher outage gives `unreadable` and the flag | fail the submission | grading continues and the instructor sees that the link wasn't checked |
| The flag is stored on the first attempt's result | a new column | `store_proposed_grade` already merges flags from both attempts; no migration |

## Deviations from the plan or `01-interfaces.md`

`check_citations` is no longer a tool of its own. `01-interfaces.md` §5 and §7, `docs/system-card.md` and `docs/threat-model/changes.md` are updated in this PR. The task files in `docs/plan/` still describe the original plan.

## Evidence

- `tests/verification/test_T07_web_page_tool_call.py`: a page asking for a tool call causes none.
- `tests/verification/test_T21_checker_fooled.py`: a fooled checker changes no score.
- `tests/authz/test_c8_citations.py`: flags for supported, unrelated and blocked pages, a sixth citation, and a fetcher outage.
- `tests/unit/test_citations.py`: extraction, verdict parsing and the timing limit.
- `make lint` and `make test` (local, Postgres 18): lint passes; 477 passed, 4 skipped (one network test, two that need the front-end packages, and the part of T-18 that waits for C9). Front-end lint and tests did not run locally; CI runs them.
- **Running stack, with the scripted model and the real fetcher.** One run over three demo submissions finished in 17 s:

| Link | Snapshot | Verdict |
|---|---|---|
| `https://example.com` | fetched, 171 characters | `supports` |
| `https://example.com/missing-page-c8` | unavailable | `unreadable` |
| `https://db.internal/x` | blocked | `unreadable` |
| `http://example.com/` | blocked | `unreadable` |

  The submission with these links got `citation_not_supported`; so did a seeded one whose `example.edu` link isn't available. The third had no links and no citation flag. The demo rows were deleted afterwards.

## Open items

- **A fooled checker can answer `supports` (T-21).** The flag is then missing, but the scores don't change and the instructor still approves the grade. How often a real model is fooled is unknown until provider keys arrive.
- Page text hidden with CSS still reaches the checker.
- Plain `http://` links are always flagged, because the fetcher only visits `https`.
- Five slow pages can add about 50 s to a submission, since each fetch can take 10 s.
- **For E:** after a second `make up` rebuilt the other containers, the host port answered with `E_AUTH`, which looks like the MCP server's reply. Restarting `edge` fixed it. The likely cause is that `edge` kept the old address of `web`; this was not confirmed.
