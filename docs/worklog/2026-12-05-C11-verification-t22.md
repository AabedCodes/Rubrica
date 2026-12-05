# C11 (part): T-22 data-minimisation verification test

- **Author:** C (@NourElghaly)
- **Date finished:** 2026-12-05
- **PR / commits:** not opened yet; branch `C/C11-T22-minimisation`, stacked on C1 (#48)
- **Threats / controls:** T-22 (C12); process 4/5 → model provider (TB-10); D1 `users`
- **Feeds report sections:** §3 (verification evidence for T-22), traceability matrix row for T-22, §1 (FINDING-C11-01 in `docs/threat-model/changes.md`), §8 (open item: roster loader)
- **AI assistance:** Claude Code desktop app, Claude Opus 5.5: the test file, the finding row and this entry, from a plan C approved.

## What was done

`tests/verification/test_T22_data_minimisation.py` has three tests:

1. **The check works (passes).**
   - **Setup:** C1's `GuardedClient` around FakeLLM, with the minimiser's roster loaded from D1 (every user's email, display name and ID).
   - **What it shows:** four dirty prompts carrying `CANARY-T22-4c1e` are each refused with `PersonalDataInPrompt` before the model is called. They have:
     - an email in a message;
     - a display name in a message;
     - a user UUID in the system prompt;
     - a name in tool-call arguments.
   - **What the evidence holds:**
     - the recorder has 0 calls;
     - there are 4 `personal_data` audit records;
     - the error text doesn't repeat the identifier;
     - a clean prompt that names only the submission ID is sent, and no roster identifier appears in anything the model saw.
2. **The shipped client: FINDING-C11-01 (`xfail(strict=True)`).**
   - `get_client()` builds the minimiser with `empty_roster`, so a roster email reaches the model.
   - The marker is strict: once a real loader is wired in, the test passes, the strict marker turns that pass into a failure, and the marker has to be removed.
3. **A full grading run's prompts (skip).** This needs C3/C4.

`docs/threat-model/changes.md` gets a row for FINDING-C11-01.

## How

- The roster is read by the test as the DB owner. That's what a real loader would provide, but it isn't the loader itself (see the finding).
- Seeded users have lowercase display names (`alice`). The minimiser matches case-insensitively, so "Alice" in prose is caught.

## Decisions

| Decision | Alternatives considered | Why |
|---|---|---|
| Record the empty default roster as a strict-xfail finding | Make the test pass by injecting a roster into `get_client()` | Injecting one would test something we don't ship. The README says gaps in built code are strict xfail. |
| Don't build the roster loader in this PR | Write the DB function and the loader now | The agent roles (`rubrica_grading`, `rubrica_chat`) have no SELECT on `users` (0003). A fix needs a D1 migration, which is D's area. C agreed to propose it rather than build it. |
| Proposed fix: a narrow read-only `SECURITY DEFINER` function returning the roster strings for the caller's RLS course, granted to the agent roles | A view on `users`; give the agent roles SELECT on `users`; a roster file pushed by `web` | The agents get only the strings the check needs, for their own course, with no other columns. A broad SELECT would widen T-05/T-23. A pushed file goes stale. |
| A user UUID in the system prompt is one of the dirty cases | Only emails and names | The plan's expectation names user UUIDs. Prompts must use submission IDs only. |

## Deviations from the plan or `01-interfaces.md`

- The plan's main check (sweep the recorder over the main workflow) waits for C4. Until then, the check is shown on direct client calls.
- No change to `01-interfaces.md`. The proposed DB function would need a §2/§4 note when D adds it.

## Evidence

- `pytest tests/verification/test_T22_data_minimisation.py`: 1 passed, 1 xfailed (FINDING-C11-01), 1 skipped.
- Mutation checks:
  - removing `assert_clean` from `GuardedClient.complete` makes test 1 fail;
  - not checking tool-call arguments in `outgoing_texts` makes test 1 fail;
  - giving `get_client()` a roster (a simulated fix) makes test 2 XPASS, which strict mode reports as a failure.
- `make lint` clean. `make test`: 127 passed. Full suite with the DB: 188 passed, 2 skipped, 1 xfailed. `check_pins`: PASS. `check_coverage.py` no longer lists T-22.
- Minimum length: roster strings shorter than 4 characters (seeded `bob`) aren't checked, by C1's design (`MIN_IDENTIFIER_LENGTH`), so they don't match ordinary words. This is a residual risk for very short names.

## Open items

- FINDING-C11-01:
  - D adds the roster function in a D1 migration;
  - C wires a DB-backed loader into `get_client()`;
  - then remove the xfail marker.
  - The GitHub issue for it isn't opened yet; it needs the human's OK.
- Turn the workflow sweep into a real test when C4 lands, and do the live check on the `llm-proxy` request log.
- Short-name residual risk (above): note it in §8.
