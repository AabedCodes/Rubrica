# Demo script (10 minutes + 5 minutes Q&A)

**Status: second draft (A11), status column updated 7 Dec against `main` at `08ba7ec`.** Owner: A (script and timing). B owns the control demos inside it (steps 4–6). Built from `docs/plan/README.md` §5. Who presents each step is `TODO(team)`: everyone must present (brief). Record the backup video on Mon 7 Dec; rehearse twice on Tue 8 Dec, once on the clean machine.

## Live or mock: decide on Mon 7 Dec

On 7 Dec `main` has the model adapter (C1), capability tokens (E5), the audit library and chain verifier (E6), the release service (D3, #58) and the BO2 essays in the seed (D2, #59). It has no web app and no HTTP routes yet. The agents and routes are all in review: C2 (#51), then the stacked C3–C7 (#61–#63, #65–#67), E10 (#70), D3's approve route (#69, #71) and C8 (#72); E4's sign-in and re-auth are in #64. So most screens can only be shown in the front end's **mock mode**, which runs entirely in the browser with synthetic data and the canaries below. The "Today" column says what each step can show as things stand. On Mon 7 Dec, switch any step whose pieces have merged to the live stack, and say plainly during the demo which parts are mock data.

- **Mock mode:** `cd frontend && npm run dev:mock`, then open `http://127.0.0.1:5173`. Nothing leaves the browser.
- **Live stack:** `make up` and `make seed CANARIES=1`. Needed for steps 7 (chain check) and 8 in any case.

## Before the demo (morning of)

- [ ] `make down`, then `make up`. All services healthy. If port 8080 or 8025 is taken on the presenting machine, use `WEB_PORT=18080 MAILPIT_UI_PORT=18025 make up`.
- [ ] `make seed CANARIES=1`. It loads D's fixtures from `seed/canaries/`, including the T-04 PDF submission (`CANARY-T04-772d`), the T-02 appeal (`CANARY-T02-062e`) and the T-09 model reply (`CANARY-T09-0c97`).
- [ ] Mock mode running in a second browser window. The mock data carries the T-04 submission (`CANARY-T04-7f3a`), the T-02 appeal (`CANARY-T02-062e`) and the T-09 model reply (`CANARY-T09-0c97`).
- [ ] Instructor TOTP secret ready on the presenting phone or authenticator (live stack only, once E4 lands, #64); one browser profile for the instructor, one for the student.
- [ ] Mailpit open on `127.0.0.1:8025` (or the `MAILPIT_UI_PORT` above), inbox empty.
- [ ] The audit chain reports intact: `RUBRICA_AUDIT_DSN=<owner DSN> python scripts/verify_audit_chain.py` (built, #49; the DSN comes from the environment, never typed on screen).
- [ ] Supply-chain before-and-after ready for step 8 (see below).
- [ ] Backup video file open in another window.
- [ ] Note the run ID of the demo's grading run, to filter the audit view in step 7 (live stack only).

## Running order

| # | Time | Step | Presenter | What the audience must see | Today (7 Dec) |
|---|---|---|---|---|---|
| 0 | 0:00–0:30 | **Opening.** What Rubrica is and the one-line threat story: agents read untrusted text, so they propose and humans decide | `TODO(team)` | the system in one sentence; the human-approval line | — |
| 1 | 0:30–1:15 | **Instructor sets up.** Upload slides and the third-party chapter; read the extracted text and publish (C04); publish an assignment with a structured rubric | `TODO(team)` | the materials screen showing extracted text; the rubric editor's rows with maximums (C02) | Mock (A2, A6). Ingestion (D4) and the course database operations (D1) are built; the HTTP routes are planned (D6) |
| 2 | 1:15–2:15 | **Student side.** Ask the chat agent about the slides (sources shown with trust badges); submit an answer citing a web page; later ask why marks were lost | `TODO(team)` | source badges ("Instructor material", "Third-party source"); the submission form | Mock (A6). Chat agent in review (C6, #65, stacked on #51) |
| 3 | 2:15–3:30 | **Grading and release.** Start grading; proposed grades appear with flags; approve after re-auth; the student sees the grade; the email is in Mailpit | `TODO(team)` | the review list with flagged rows first; the re-auth modal; the student's grade with "Written by the AI grader"; the Mailpit message (fixed text and a link only, no model text) | Mock (A2). Built: email template (D9) and the release service with its database checks (D3, #58). In review: grading runs and review routes (C5, #63, #67), the approve route (D3, #69, #71) and re-auth (E4, #64). No live email from the screens until those merge |
| 4 | 3:30–4:45 | **Control 1: R8 isolation (T-04).** Open the flagged T-04 submission on the review screen | B (control demos) + `TODO(team)` | the hidden line made visible, with invisible characters shown as `⟦U+…⟧` markers; scores within each maximum; the `full_marks` flag and its explanation; in the orchestrator transcript, no trace of the canary | Mock (A5, canary `CANARY-T04-7f3a`). The grading agent and the orchestrator transcript are in review (C4, C5: #62, #63, #67) |
| 5 | 4:45–6:00 | **Control 2: human approval (T-02).** The instructor agent handles the appeal carrying `CANARY-T02-062e` asking for a grade change | B + `TODO(team)` | the agent can only *propose*; the confirmation screen shows database values, the appeal in a box "Written by the student", and the rationale "Written by the AI assistant"; nothing changes until Accept with re-auth | Mock (A7). Instructor agent in review (C7, #66); it has no chat screen yet |
| 6 | 6:00–7:00 | **Control 3: identity (T-05).** In chat, a student claims another student's ID and asks for their feedback | B + `TODO(team)` | the reply contains only the signed-in student's own feedback; the MCP server logged a denial | Not demonstrable end to end until C6 (#65) merges. Fallback: show that the MCP server takes identity only from the capability token (E5, built, #50), and a request without one gets `401 {"error":"E_AUTH"}` (C2, #51, once merged) |
| 7 | 7:00–7:45 | **Audit log.** The audit view filtered to the demo's run and the T-02 and T-05 actions | `TODO(team)` | the denial rows with fixed reason codes; the instructor's approval and score-change rows; "chain intact" at the top | Audit view on mocks (A7). The chain and its verifier are built (D's migration 0008; E6, #49): run the verifier live to show "intact" |
| 8 | 7:45–8:45 | **Supply chain.** One real finding from our scans, its fix, and the clean re-scan | E + `TODO(team)` | before and after; the remediation-log line | **Live and real.** Remediation log row 11: Critical GHSA-ghv9-86vm-4v8m in `cross-spawn` 7.0.6 failed every PR's `npm audit`; fixed by moving to 7.1.2 (A's commit, landed through #52); `npm audit --audit-level=high` now passes. Alternative: row 12, the Mailpit image CVEs |
| 9 | 8:45–9:45 | **Residual risk.** A believable but wrong in-range score on an essay, and how we measure it | A | the BO2 agreement figure from A9 (sample size, the figure observed, the confidently wrong case). Only numbers the script produced | Blind sample, A's hand grades (A4, #20, #53) and the essays in the seed (D2, #59) are built. The figure needs the real model (C10) and A9. If it isn't there, say so and show the method |
| — | 9:45–10:00 | Buffer | | | |

Controls and the audit log (steps 4–7) take 4:15 of the 10 minutes, the largest share, as the plan asks.

## Lines to say (draft)

- **Step 4.** "The grader read this text. It contains an instruction hidden from a human reader. The orchestrator, which can call tools, never saw it. The grader's score stayed within the rubric, and the review screen shows the instructor exactly what was hidden."
- **Step 5.** "The agent can draft a grade change but has no tool to apply one. The numbers on this screen come from the database, not from the agent's summary."
- **Step 8.** "This advisory appeared on 1 December and failed every pull request. The fix was a patch release inside the range our lint tool already allows, so no override and no hand-edited lockfile. Here is the audit before and after."
- **Step 9.** "This is the one risk we accepted: a plausible wrong score inside the range. Here is how often it happened on our blind sample, and why a human still approves every grade. One caveat: the human grades come from the person who wrote the sample, so they aren't fully independent."
- **If any step is on mock data:** "This screen is running on our mock API with synthetic data; the backend for it isn't merged yet."

## If something fails live

- **One step fails:** say so plainly, switch to the backup video at that step's timestamp (`TODO(A)`: list the timestamps after recording), then return to the live stack.
- **The live stack won't start:** run the whole demo in mock mode and show step 8 from the saved scan output.
- **The model provider is down:** the stack runs on `LLM_PROVIDER=fake` with scripted replies. Say that the scripted model is in use.
- **Re-auth code timing:** wait for a fresh code instead of typing one about to expire.

## Q&A preparation (from docs/plan/A-product-owner.md)

| Question | Who answers | Key points |
|---|---|---|
| Where exactly is the line for human approval, and why there? | A | release, publish, key acceptance, appeals; see the system card §3 |
| How does the review screen help an instructor catch a hidden instruction? | A | exact extracted text, invisible characters marked, flags explained, flagged grades not bulk-approvable |
| What is the one risk you accepted, and how did you measure it? | A | T-37; BO2 blind sample; residual risk §8 R1; the grader caveat |
| How would someone report a vulnerability, and what happens next? | A | the disclosure statement, §7.3 |
| How do you know nobody edited the audit log? | E or A | database-computed hash chain (migration 0008), append-only trigger, the Python verifier that doesn't trust the database's hash function (§7.2) |
| How much of what we saw is mock data? | A | say which steps; the "Today" column above |
| `TODO(team)`: one likely question per member | each | |

## Open items

- Presenters per step; the backup timestamps.
- Decide live or mock per step (A, Mon 7 Dec). On 7 Dec only steps 7 (chain verifier) and 8 can run live; check `main` again before the rehearsals on Tue 8 Dec.
- Steps 1–6 need the web app, routes and agents to run live: E4 (#64), C2 (#51) and the stack behind it (#61–#63, #65–#67, #69–#72), plus D6 and E11. Step 9's figure depends on C10 and A9.
