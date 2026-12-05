# C1: Model adapter, GuardedClient and FakeLLM

- **Author:** C (@NourElghaly), committed from the shared B/C machine
- **Date finished:** 2026-12-05
- **PR / commits:** PR not opened yet; branch `C/C1-model-adapter` (from `main` at `17e5928`)
- **Threats / controls:** C18, C26 (no tools for grader and checker), C30 (pause hook), C10 (budget hook), C12 / T-22 (minimiser), §8 audit record per model call; FakeLLM supports the T-04 tests
- **Feeds report sections:** §2 (control rows C18, C26, C12, C10 hook), §3 (unit-test evidence), §6 (pause and budget hooks, with E)
- **AI assistance:** Claude Code (desktop app, Claude Opus 5.5) wrote all the code, the tests, the scripts, the `01-interfaces.md` §6 text and this entry, from the C1 plan, with C's approval of the plan. Every line still needs a human review (policy §5).

## What was done

- `backend/llm/types.py`: `Role`, `ToolSpec`, `ToolCall`, `Completion` and `LLMClient`, as in `01-interfaces.md` §6.
- `backend/llm/client.py`:
  - `GuardedClient`, the one wrapper every model call goes through, plus `CallContext` and `sha256_of`;
  - `get_client()`, which always returns a `GuardedClient` (`LLM_PROVIDER=fake` today; any other provider raises `UnknownProvider` until C10).
- `backend/llm/guards.py`:
  - protocols for the pause switch, budget and audit;
  - stand-ins for each: `InMemoryControls`, `TokenBudget`, `InMemoryAudit` and `LogAudit`.
- `backend/llm/minimiser.py`: `Minimiser.assert_clean()` raises `PersonalDataInPrompt` when a roster email, name or ID appears in a prompt (C12).
- `backend/llm/fake.py`: `FakeLLM` (YAML scripts, placeholders, `once` rules, tool calls) with a recorder of every call, plus `install_for_test()` / `reset_for_test()` for the `fake_llm` fixture.
- Scripts in `tests/fixtures/llm_scripts/`: `default`, `default_grader`, `t04_fooled_grader`.

## How

`GuardedClient.complete()` checks, in order:
1. the role is known, and the grader and checker get no tools (C18, C26);
2. the course is not paused (C30);
3. the minimiser check (C12);
4. the budget reservation (C10).

It then calls the inner client and settles the budget to the tokens actually used. Every call, allowed or refused, produces one `ModelCallRecord` holding only IDs, hashes and counts. Refusals raise an `LLMError` subclass whose `reason_code` goes into the audit record.

FakeLLM matches the first rule for the role (and `when_input_contains`). It expands `$ALL_OPEN_CRITERIA` and `$MAX`/`$HALF`/`$MAX+n` from the grader's `response_schema`, and records a deep copy of each call. The verification fixture `fake_llm(script)` now also resets the fake after each test.

## Decisions

| Decision | Alternatives considered | Why |
|---|---|---|
| Minimiser check before budget reservation | The plan's order (reserve, then minimiser) | A refused prompt should not hold budget; otherwise every refusal needs a release |
| Audit refused calls too, with `decision=denied` and a reason code | Audit only calls that reached the model | A refused call is evidence the control worked (C18, C30 tests read it) |
| `ctx` only on `GuardedClient`, not on `LLMClient` | Add `ctx` to the §6 protocol | Providers don't need it; keeps the provider adapter (C10) simple. Documented in §6 |
| Stand-ins behind protocols for pause, budget and audit | Wait for E6, E9, E10 | Those aren't started; protocols let C3–C5 build now and swap in the real ones later |
| Stand-in budget counts tokens, not USD | Implement `LLM_BUDGET_USD_DAILY` now | Prices are unknown until the provider is chosen; E9 owns the USD cap |
| Minimiser ignores roster strings shorter than 4 characters and matches whole words, case-insensitive | Plain substring match | Short names would match ordinary words; whole words avoid "Ann" inside "Anne" |
| Error messages never include the matched identifier or prompt text | Include it for debugging | Errors can reach logs (T-22) |
| `$HALF` = half the maximum rounded down to 0.5 | Exact half | Valid scores are in steps of 0.5 (§7 rule 3), so the default grade passes the validator |
| FakeLLM fails with `ScriptError` when no rule matches | Return an empty completion | A silent default could make a test pass for the wrong reason (B2 rule 3) |
| Script names limited to `[a-z0-9_]` | Any file name | Prevents a script name from reading files outside the scripts folder |
| PyYAML 6.0.4 added as a direct dependency | JSON scripts | §6 names `.yaml` scripts; 6.0.4 was already in `uv.lock` indirectly. Admission check: **PASS** (output below) |

## Deviations from the plan or `01-interfaces.md`

- `01-interfaces.md` §6 updated in this PR: callers pass `ctx: CallContext` to `GuardedClient.complete`; the FakeLLM placeholders need per-criterion `maximum` in the grader's `response_schema` (a requirement on C5's assembler).
- The plan names the C18 error `ProgrammingError(f"{role} must never receive tools")`; kept as is.
- The minimiser runs before the budget reservation (see Decisions).

## Evidence

- `tests/unit/test_llm_adapter.py`: 29 tests, covering:
  - grader and checker refuse tools (C18, C26);
  - pause and kill switch (C30);
  - roster identifiers in messages and tool arguments (C12), roster refresh;
  - budget refusal and settlement (C10); provider error releases the reservation;
  - the audit record holds no prompt text (§8);
  - the recorder; the T-04 script and its fallback; `$MAX+n`, `once` and tool calls;
  - bad scripts rejected; `get_client()` defaults; the `fake_llm` fixture installs and resets.
- **Mutation check:** with the tool check and the pause check disabled in `client.py`, 4 of these tests failed (both C18/C26 cases, both C30 cases); restored afterwards.
- `make lint`: `All checks passed!`, 104 files formatted. `make test`: `127 passed, 61 skipped` (skips need the disposable test DB or `npm ci`). `scripts/check_pins.py .`: PASS.
- Admission check:

  ```
  admission_check pypi pyyaml 6.0.4
  RESULT: PASS
    - exists, not a lookalike, credible release history, source linked
    source repo:     https://github.com/yaml/pyyaml
    first release:   2011-07-01
    latest release:  6.0.4 on 2026-11-20
    releases:        32
    checked at:      2026-12-05T15:52:48+00:00
  ```

## Open items

- **E6 (Omar):** replace `LogAudit` with the hash-chained `audit_log` writer; `ModelCallRecord` maps to the §8 columns (`action = model_call`, `actor_kind = agent`).
- **E9 (Nour):** replace `TokenBudget` with the USD daily cap from `LLM_BUDGET_USD_DAILY`.
- **E10 (Nour):** replace `InMemoryControls` with a reader of `course_controls`. **Until then nothing is ever paused through the adapter.**
- **Minimiser roster:** `get_client()` uses an empty roster until a database loader exists (needs a role that may read `users`; ask D). Until then C12 is enforced only where a caller passes a real roster.
- **C3** is next: the agent loop harness on top of `GuardedClient` and FakeLLM's `once` rules.
- **C5:** put per-criterion `maximum` in the grader's `response_schema`.
