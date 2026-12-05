# E6: Audit library and chain verifier

- **Author:** B (@omaaryouussef); E6 was reassigned from E to Omar on 30 Nov
- **Date finished:** 2026-12-05
- **PR / commits:** PR not opened yet; branch `B/E6-audit-library` (from `main` at `17e5928`)
- **Threats / controls:** C11 (audit evidence), T-32 (verifier tests), C31 (runtime roles stay insert-only); D6 audit log
- **Feeds report sections:** §2 (C11 row), §3 (T-32 evidence), §6 (audit chain checks), §7 (audit-trail design, with A and C)
- **AI assistance:** Claude Code (desktop app, Claude Opus 5.5) wrote the library, the script, the tests, the `01-interfaces.md` §8 text and this entry, from a plan B approved. Every line still needs a human review (policy §5).

## What was done

- `backend/common/audit.py`:
  - `redact()`: every string longer than 64 characters becomes `{"len", "sha256"}`, recursively;
  - `check_summary()`: `result_summary` may hold only IDs, codes and counts (§8), otherwise `ValueError`;
  - `append(db, …)`: inserts one row in the caller's own transaction and returns its ID;
  - `verify_chain(conn)`: recomputes the whole chain and returns `ChainStatus` (`status`, `rows_checked`, `first_broken_row`, `problem`), the shape `GET /courses/{id}/audit` needs.
- `scripts/verify_audit_chain.py`: a CLI that reads the connection string from `RUBRICA_AUDIT_DSN`; exits 0 when intact, 1 when broken, 2 on a configuration error.
- `01-interfaces.md` §8: documents how the hash is really computed, and the `append` / `verify_chain` API.

## How

D's migration 0008 already chains the log: a `BEFORE INSERT` trigger locks `audit_head`, sets `ts` (strictly increasing), `prev_hash` and `hash = sha256(prev_hash ‖ (to_jsonb(row) − prev_hash − hash)::text)` with timestamps rendered in UTC. So `append()` only redacts and inserts; whatever placeholders it passes for the hashes are overwritten by the trigger.

`verify_chain()` reads every row in `(ts, id)` order, with the row text produced by PostgreSQL's `to_jsonb`, and recomputes each SHA-256 in Python. For each row it checks:
- `prev_hash` matches the previous row's hash;
- `hash` matches the recomputed value.

Finally it checks that the last hash equals `audit_head`, which catches rows deleted from the end. It never calls the database's `audit_event_hash()`, so replacing that function can't hide a tampered row.

## Decisions

| Decision | Alternatives considered | Why |
|---|---|---|
| `append()` doesn't hash; D's trigger does | Hash in Python as plan §E6 step 2 describes | The trigger already exists, is serialised by the `audit_head` lock, and can't be bypassed by a caller. Two hashing paths would disagree |
| `append()` takes the caller's session, not its own | Open a separate transaction per row | The audit row then commits or rolls back with the action it records (tested) |
| Generate the row ID in Python; return only the ID | `INSERT … RETURNING id, hash` | **Found while testing:** runtime roles have `INSERT` but no `SELECT` on `audit_log` (C31), so `RETURNING` is refused. Least privilege stays as D built it |
| Verify in Python from the `to_jsonb` text, without D's SQL function | `SELECT audit_event_hash(prev_hash, a)` | A tampered function could vouch for a tampered row (tested by replacing the function) |
| `SET LOCAL timezone = 'UTC'` before reading | Trust the session's time zone | The trigger hashes UTC timestamps; any other session time zone makes every row look broken (tested with `Asia/Kolkata`) |
| Compare the last hash with `audit_head` | Check row links only | Without it, deleting the newest rows leaves a chain that still looks intact |
| `result_summary` strings must match `[A-Za-z0-9_.:-]{1,64}` | Redact them like `args` | §8 says the summary holds IDs and counts only; failing loudly finds a wrong caller in tests |
| Redact over 64 characters | Redact every string | Plan §E6's value; keeps IDs, codes and short enums readable in the audit view |
| DSN from an environment variable | A `--dsn` argument | Keeps a connection string out of shell history and CI logs |

## Deviations from the plan or `01-interfaces.md`

- Plan §E6 step 2 (Python computes the hash under `FOR UPDATE`) is done by D's trigger instead; see Decisions.
- `01-interfaces.md` §8 said "canonical JSON of the row". It now states the real formula (PostgreSQL `to_jsonb` text, UTC) and the `append()` / `verify_chain()` API. Changed in this PR.

## Evidence

`tests/unit/test_audit_library.py`, 16 tests:
- **Without a database:**
  - the redaction boundary (64 kept, 65 redacted), recursion, ID conversion;
  - the `result_summary` guard;
  - bad `actor_kind` and `decision` values rejected.
- **On the disposable test database:**
  - appended rows are linked by the trigger and the head matches;
  - free text is stored only as length and hash;
  - an append rolls back with its transaction;
  - the session time zone doesn't matter;
  - **T-32:** a tampered row is named (`hash_mismatch`); a deleted middle row is caught at the next row (`prev_hash_mismatch`); a deleted tail is reported (`head_mismatch`); a replaced database hash function doesn't hide a tampered row;
  - the CLI exits 0 on an intact chain and 2 without a DSN.
- **Mutation check:** removing the UTC setting or the head check made exactly the matching tests fail; restored afterwards.
- With the test database (`RUBRICA_D1_TEST_PORT=55432`), the whole suite: **174 passed, 1 skipped** (network). `make test` without it: 106 passed, 69 skipped. `make lint`: clean. `check_pins`: PASS.

## Open items

- **D (Maha):**
  - `backend/fetcher/service.py` and `backend/release/publication.py` still insert audit rows directly. Switching them to `append()` would give them redaction and the summary guard; this is D's code, so it's proposed, not changed here.
- **C1 (Nour):** replace the adapter's stand-in `LogAudit` with a sink that calls `append()` (`action = model_call`, `actor_kind = agent`) once C1 is merged.
- **E (Aabed) / CI:** run `verify_audit_chain.py` in the nightly job; it needs a role that can read every audit row and `audit_head` (today only the owner).
- **B6 T-32:** the full appeal-flow test reuses this verifier and the tamper pattern above.
- **E4:** `GET /courses/{id}/audit` returns `verify_chain(...).as_dict()` as `chain`; it needs a read path that can see the whole chain, not only the instructor's course rows.
