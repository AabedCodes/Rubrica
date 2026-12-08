# E9, C9: limits, token budget and tool-list pinning, with T-15, T-18 and T-25

- **Author:** C (@NourElghaly), covering E9 and E's T-15 and T-25 tests (issue #37)
- **Date finished:** 2026-12-08
- **PR / commits:** branch `C/E9-limits-and-tests`
- **Threats / controls:** T-15, T-18, T-22, T-25, T-27, T-32; C10, C11, C12, C14, C17, C30, C31, C32
- **Feeds report sections:** §2, §3, §6, §8
- **AI assistance:** Claude Code (Claude Opus 5.5) wrote the code, tests, docs and this entry. The user asked it to carry out its recommended plan without stopping for approval, so a person needs to review this PR with care.

## What was done

- Each user can send 10 messages a minute and 200 a day to each agent.
- Each course has a daily budget of 1,000,000 model tokens, stored in the database.
- Request bodies over 1 MB (10.5 MB for uploads) are refused before they are read.
- The database writes an alert at 80% and 100% of the budget, when a chat reply copies answer-key text, and when the tool list changes.
- Agents stop if the MCP server's tool list isn't the reviewed one (C9).
- New tests for T-15 and T-25, and the second half of T-18. This branch also carries three commits that had no PR: B5's token suite, B6's T-27 and T-32 tests, and C11's T-22 test. Their placeholders for a whole grading run are now real checks.

## How

Migration 0017 adds `course_budgets`. Services reserve tokens before a model call and settle afterwards through two database functions, so a fooled agent can't raise the limit. The grading agent does this per model call. The chat and instructor agents have no database access, so the web app holds 40,000 tokens for a turn and the agent enforces that number itself.

## Decisions

| Decision | Alternatives considered | Why |
|---|---|---|
| Budget in tokens, not USD | `LLM_BUDGET_USD_DAILY` from the plan | no provider or price is known yet |
| Budget in the database, message counts in memory | everything in memory | a restart must not reset the cost limit |
| A failed agent call keeps its 40,000-token hold | give it back | we can't know what was used |
| Only the first refused message in a window is audited | audit each one | a flood would fill the audit log |
| Tool list checked at every turn and run | once at start-up, as planned | agents have no token at start-up |
| Alerts written by a database trigger | E11's `monitor` job | covers the two most important rules without a new service |

## Deviations from the plan or `01-interfaces.md`

The three in the table above (tokens instead of USD, the tool-list check at each turn, alerts by trigger). `01-interfaces.md` §3.1, §5, §6 and §10.1 are updated. T-15's test reads the Compose file; the plan's version, from inside the container, is the parser part of `scripts/egress_smoke.sh`, which CI runs in `compose-smoke`.

## Evidence

- `make lint` and `make test` (local, Postgres 18): lint passes; 511 passed, 4 skipped, 1 expected failure (FINDING-C11-01). Front-end checks run in CI only.
- T-25: 10 messages answered, the next 3 refused without a model call. With the budget used up, neither chat nor grading called the model, and the submission went to the manual queue.

## Open items

- **FINDING-C11-01 is still open (T-22).** The running services don't check prompts for student names, because the agents can't read the roster. If a student writes their name in a submission, it reaches the provider. The strict expected-failure test keeps this visible.
- E11's other alert rules, its `monitor` job and the alert email are not built.
- T-26 needs the upload routes and comes with them.
- A reply in progress at midnight UTC settles against the new day, so the count can be slightly off.
- A hard spending cap on the provider account is still needed when keys arrive.
