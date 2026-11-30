# §9 Lessons learned and contribution log

**Status: draft (A10), as of 2026-11-28.** Owner: A. Each member adds their own five lines and one lesson. The contribution log is regenerated from `git log`, PRs reviewed and report sections written before submission, never filled from memory.

## 9.1 What each member built (five lines) and one lesson

### A: Product owner (@JoudyElGayar)

Built:
1. **React shell and npm supply-chain hardening:** install scripts off, exact pins, admission check on every package (A1, merged #14).
2. **Browser layer of C07:** `SafeMarkdown` and a lint rule that fails CI on any HTML sink (A3, merged #15).
3. **Screens:**
   - walking skeleton (A2, merged #16);
   - review screen with invisible characters marked and audited score changes (A5, in review #17);
   - confirmation screens, audit view and pause (A7), and chat, appeals, blog and materials (A6), both on mocks, committed.
4. **Measurement:**
   - the BO2 blind sample and comparison script (A4, in review #20);
   - the BO1–BO5 script (A9, committed);
   - the Playwright set-up for the T-09 and T-10 browser tests (A8 prep, committed; not yet run).
5. **Contracts and governance:** the §10 API contract proposal (#18); the system card and disclosure statement (A10, #19); these §7–§9 drafts.

Lesson: `TODO(A)`, in your own words. Candidates from the worklogs:
- **Invisible characters (A5):** an AI coding assistant silently wrote invisible characters into source code (its editing tool turned `\u` escapes into the real characters). A lint rule caught it, and the reviewer checklist now says to look.
- **Transitive dependencies (A1, A10):** the fix for a moderate advisory pulled in a 31-day-old transitive package that our admission check had never seen, because the check only covers direct dependencies.

### B: Security architect
`TODO(B)`

### C: Agent and LLM engineer
`TODO(C)`

### D: Data and retrieval engineer
`TODO(D)`

### E: Platform and DevSecOps engineer
`TODO(E)`

## 9.2 Team lessons

`TODO(team)`: three to five lessons we agree on. Candidates from the worklogs so far:

- **Agree contracts before building on both sides.** Screens built against `ASSUMED` shapes let the front end move in parallel, but §10 never defined bodies. Proposal #18 and the follow-up lists in the A5, A6 and A7 worklogs exist because of that.
- **Supply-chain rules cost small decisions that add up.** The 14-day rule; end-of-life ESLint 9; an npm bug forcing an upgrade; a transitive package getting REVIEW. Each had to be decided and recorded.
- **Tests catch what review misses.** A mock returning 403 instead of 404 would have confirmed that other students' records exist (A5); the browser's own validation hid our error messages (A2).
- **Permissions that only exist on paper.** No runtime database role can read what the BO metrics need (§3.2), so measuring the system needs its own role or export (A9).

## 9.3 Contribution log

Regenerate from `git log`, PRs and the worklog index at the end: `TODO(A)`.

| Member | PRs authored (so far) | PRs reviewed | Worklog entries | Report sections drafted |
|---|---|---|---|---|
| A | #14, #15, #16 (merged); #17, #18, #19, #20 (open); A6, A7, A8, A9 and this branch (local) | `TODO` | A1, A2, A3, A4, A5, A6, A7, A8, A9, A10, A11, X (§10) | §7, §8, §9 drafts |
| B | `TODO` | `TODO` | `TODO` | |
| C | `TODO` | `TODO` | `TODO` | |
| D | #11, #12, #13 (merged), … `TODO` | `TODO` | D4, D5, D7, D8 | `TODO` |
| E | #1, #9 (merged); #7, #8 (open); merged #14–#16 | `TODO` | E1, E2, E3, E7, E14, X | §4, §5, §6 drafts (#8) |

AI assistance is disclosed per PR (template) and per worklog entry. `TODO(E)`: summarise it from the SC-51 tool table in `docs/ai-assisted-development.md` (#8).
