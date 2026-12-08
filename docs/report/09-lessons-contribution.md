# §9 Lessons learned and contribution log

**Status: draft (A10), as of 2026-12-05.** Owner: A. Each member adds their own five lines and one lesson. The contribution log is regenerated from `git log`, PRs reviewed and report sections written before submission, never filled from memory.

## 9.1 What each member built (five lines) and one lesson

### A: Product owner (@JoudyElGayar)

Built:
1. **React shell and npm supply-chain hardening:** install scripts off, exact pins, admission check on every package (A1, merged #14).
2. **Browser layer of C07:** `SafeMarkdown` and a lint rule that fails CI on any HTML sink (A3, merged #15).
3. **Screens:**
   - walking skeleton (A2, merged #16);
   - review screen with invisible characters marked and audited score changes (A5, merged #17; follow-ups #30);
   - confirmation screens, audit view and pause (A7, merged #23), and chat, appeals, blog and materials (A6, merged #24), both on mocks until the routes exist.
4. **Measurement:**
   - the BO2 blind sample and comparison script (A4, merged #20) and the blind hand grades (in review #53);
   - the BO1–BO5 script (A9, merged #21);
   - Playwright and the T-09 and T-10 browser tests (A8, merged #25; verification tests in review #44).
5. **Contracts and governance:** the §10 API contract proposals (#18, #31); the system card and disclosure statement (A10, #19); these §7–§9 drafts (#32).

Lesson: `TODO(A)`, in your own words. Candidates from the worklogs:
- **Invisible characters (A5):** an AI coding assistant silently wrote invisible characters into source code (its editing tool turned `\u` escapes into the real characters). A lint rule caught it, and the reviewer checklist now says to look.
- **Transitive dependencies (A1, A10):** the fix for a moderate advisory pulled in a 31-day-old transitive package that our admission check had never seen, because the check only covers direct dependencies.

### B: Security architect
`TODO(B)`

### C: Agent and LLM engineer
`TODO(C)`

### D: Data and retrieval engineer (@mahashakshuki)

Built:
1. **Database and access control:** schema, six per-service roles and forced row-level security on every course and student table, with an insert-only audit log (D1, C31).
2. **Retrieval:** chunking, the pinned BGE embedding model with checksum verification, and separate chat and grading searches so blog comments never reach the grader (D4, D5, D7; C03, C15, C24).
3. **Ingestion and fetcher:** upload limits, scanned-PDF rejection, the isolated parser hand-off, and an SSRF-safe citation fetcher that checks every address and redirect before connecting (D4, D8; C06, C10).
4. **Release service and sinks:** grade release with audited score changes, appeal decisions, manual grades, answer-key acceptance, the fixed-template email and the formula-safe CSV export (D3, D9; C05, C08, C09; #58, #69).
5. **Data and evidence:** the synthetic seed with canaries, the 12 BO2 essays as submissions, search indexing of the seeded content, 13 deterministic verification tests and the §2–§4 rows (D2, D10, D11; #46, #59, #77).

Lesson: Pinning and checksumming the embedding model turned a supply-chain risk into a startup check (C15, T-36). At first the embedding model felt like "just a file we download", but it decides which course material the grader and the chat agent see. A swapped or tampered model could change retrieval without any code change, and nothing would look wrong. We pin it to one exact revision, bake the files into the image, allow only `safetensors` (no pickle files that can run code), and check every file's SHA-256 against `aibom/models.lock` before loading. Now a changed model is not a silent risk but a service that refuses to start: T-36 changes one byte and the loader stops. The same check paid off when we upgraded Transformers to version 5. The model hashes didn't change, and the six test vectors were identical (cosine 1.0), so we could prove the upgrade didn't change retrieval. Next time I would add the hash check on day one for every model and data file, not only the embedding model.

### E: Platform and DevSecOps engineer (@AabedCodes)

Built:
1. **Local deployment:** one command starts every service in its own locked-down container, with controlled internet access (E2, E3; C16).
2. **CI and branch protection:** 12 required checks and one approval before anything reaches `main` (E1, E8).
3. **Supply-chain checks:** the package admission check, vulnerability and secret scans, and the software and AI inventory (E7, E8; C14).
4. **Fixing findings:** mistune, the container images and torch, all in the remediation log (E12).
5. **AI-assistant rules and incident response:** the assistant policy, the incident runbook and its timed run (E14).

Lesson: You can't rely on AI for everything. You must check things yourself, especially when it comes to security. One example is the torch vulnerability: after we upgraded, the scanners stopped reporting it, but checking torch's code showed that the risky part was still there. We were safe only because we never load that type of file.

## 9.2 Team lessons

`TODO(team)`: three to five lessons we agree on. Candidates from the worklogs so far:

- **Agree contracts before building on both sides.** Screens built against `ASSUMED` shapes let the front end move in parallel, but §10 never defined bodies. Proposal #18 and the follow-up lists in the A5, A6 and A7 worklogs exist because of that.
- **Supply-chain rules cost small decisions that add up.** The 14-day rule; end-of-life ESLint 9; an npm bug forcing an upgrade; a transitive package getting REVIEW. Each had to be decided and recorded.
- **Tests catch what review misses.** A mock returning 403 instead of 404 would have confirmed that other students' records exist (A5); the browser's own validation hid our error messages (A2).
- **Permissions that only exist on paper.** No runtime database role can read what the BO metrics need (§3.2), so measuring the system needs its own role or export (A9).

## 9.3 Contribution log

Generated from GitHub on 5 Dec (`gh pr list --state all`, 44 PRs), never from memory. Regenerate before submission: `TODO(A)`. "Reviewed" counts PRs by someone else on which the member left an approval, a change request or a review comment.

| Member | PRs authored | PRs reviewed | Worklog entries | Report sections drafted |
|---|---|---|---|---|
| A | merged: #14–#21, #23–#25, #30–#32, #39; open: #44, #53; closed: #45 (landed through #52) | 9: #22, #28, #43, #47–#52 | A1–A10 (12 entries), X: §10 proposals, role claim, cross-spawn | §7, §8, §9 drafts |
| B | open: #47, #49, #50, plus C's #48 and #51 (opened from B's account on the shared B/C machine) | none recorded on GitHub yet | B1, B4, B8 | `TODO(B)` |
| C | C1 (#48) and C2 (#51), opened from B's account; commits are C's | none recorded on GitHub yet | none on `main` yet (C1 in #48, C2 in #51) | `TODO(C)` |
| D | merged: #10–#13, #40–#42, #46, #58, #59, #69 (landed through #72); open: #77 | 8 before 5 Dec (#7–#9, #27, #33–#35, #38), plus #68 (approved), #64 and #75 (comments) | D1–D8, D10, D11 (16 entries; one in #77) | §2 and §3 rows for C03–C10, C15, C24, C31; §4 model and dataset text; Q&A answers |
| E | merged: #1, #7–#9, #22, #27, #28, #33–#35, #38, #43, #52 | 22, including every A PR | E1, E2, E3, E7, E8, E12, E14; X: role claims, worklog convention, handover, CI unblock | §4, §5, §6 drafts |

AI assistance is disclosed per PR (template) and per worklog entry. In short, AI assistants (Claude, and Codex for some of D's early work) helped with all 84 worklog entries and wrote most of the code and documents; §5.3 has the details.
