# X: Second §10 proposal (routes and bodies the A5–A7 screens assume)

- **Author:** A (@JoudyElGayar)
- **Date finished:** 2026-11-29
- **PR / commits:** PR not opened yet; commit on branch `A/X-api-contract-proposal-2`, stacked on #18 (the first proposal), because both edit §10
- **Threats / controls:** C04, C23, C25, C28, C30, C33, C36, C37, R9; T-02, T-05, T-37
- **Feeds report sections:** §2, §9
- **AI assistance:** Claude Code (desktop app, Claude Opus 5.5) drafted the `01-interfaces.md` changes and this entry from the front end's `ASSUMED` types (A5–A7), under A's direction.

## What was done

A proposal PR to `01-interfaces.md` §10 only, the protected shared contract; the task is about it.

- **§10 table:** adds
  - the materials list and extracted text;
  - the student appeal route;
  - `GET /grade-change-proposals/{id}` (named in C's plan, missing from §10);
  - the drafts list and reject;
  - explicit blog delete paths;
  - `GET /courses/{id}/controls`;

  and marks publish, pause and resume as re-auth.
- **§10.2 rules and bodies:**
  - **Bulk-approval rule:** a flagged grade can only be approved on its own; the server refuses a mixed request (C36, E's review of #17).
  - **`sent_to_manual_queue`** while agents are paused (C30).
  - **Three new body tables:** appeals, proposals and drafts; manual queue, audit and controls; chat, blog and materials.
- **§10.3, four new open questions:**
  - re-auth on manual-queue resolve (D, E);
  - how students appeal (C);
  - a reporting role for BO metrics (D);
  - audit actions for BO3 (C, E).

## How

Copied from the shapes the front end tests against (`src/types/oversight.ts`, `src/types/student.ts`, A6 and A7 mocks), with field names checked against §3.1 and §8. A small script checked that every §10.2 table row has exactly three cells, with pipes inside cells escaped.

## Decisions

| Decision | Alternatives considered | Why |
|---|---|---|
| Stack on #18 | A separate PR from `main` | Both edit the same §10 tables; stacking avoids a conflict and keeps each proposal reviewable |
| Open questions listed, not decided | Decide them in the proposal | They're the owners' calls (D, E, C) |
| Bulk-approval rule written as a server rule | Leave it to the UI | E's review: a UI-only rule isn't a control |

## Deviations from the plan or `01-interfaces.md`

This PR *is* the change to §10, and needs the section owners' review: C for chat, agents and drafts; D for decisions, the queue, blog and materials; E for audit, controls and conventions. The front-end types keep `ASSUMED` until it merges.

## Evidence

- `git diff`: §10 only, 45 lines added and 6 changed. The file has no invisible characters, and every §10.2 table row has exactly three cells.
- The shapes match the front-end tests on #23 (A7), #24 (A6) and the A5 follow-ups (113 Vitest tests).

## Open items

- **Owner answers:** the eight §10.3 questions.
- **Merge order:** after #18 merges, retarget this PR to `main`.
