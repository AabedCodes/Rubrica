# §1 Threat-model revision

Owner: B. Draft written by Claude Code (Claude Opus 5.5) from `docs/threat-model/` on 8 Dec 2026; B confirms the ratings. Full log: [`changes.md`](../threat-model/changes.md). Ratings and reasons: [`threats.csv`](../threat-model/threats.csv).

## 1.1 Ratings

We re-rated a threat only when a test or the code gave a reason. The results below come from a scripted model, not a real one.

| Level | M1 (37 threats) | M2 (48 threats) |
|---|---|---|
| Critical | 7 | 1 |
| High | 22 | 7 |
| Medium | 8 | 32 |
| Low | 0 | 8 |

Threats that are still Critical or High:

| Threat | M2 risk | Why it stays there |
|---|---|---|
| T-04 hidden instruction in a submission | 20, Critical | A fooled grader can still give a high score inside the rubric's range. We haven't measured how often on a real model |
| T-02 injected appeal | 15, High | An instructor can accept a bad proposal |
| T-03 poisoned course source | 15, High | An instructor can publish a poisoned source |
| T-05 claimed identity | 12, High | Students will keep trying, and a leak is serious |
| T-06 blog comment leaks feedback | 12, High | Comments still reach the chat agent |
| T-07 cited page triggers a tool call | 12, High | Pages still reach the evidence checker |
| T-22 provider gets too much data | 12, High | The roster check isn't active in the running services (FINDING-C11-01) |
| T-38 steered coding assistant | 12, High | On Windows the assistant's deny rules are not a sandbox |

The coverage gate still uses the M1 level, so a lower rating can't remove a threat's test.

## 1.2 What the build changed

- **PostgreSQL decides who sees which rows (C31).** In M1 the MCP server's role could read every course.
- **The orchestrator never sees course excerpts (C35) and can't send a score (C34).** It passes the IDs of checked results.
- **The release email has no model-written text.** This removes the T-11 and T-33 paths instead of filtering them.
- **Code picks the cited URLs and runs the citation check.** No model decides what the fetcher visits.
- **The parser has no network and no credentials (T-15).**
- **The React front end adds an npm supply chain (T-16)** and moves part of C07 into the browser.

Our tests also found gaps. The most serious was FINDING-B4-01: a token naming the wrong course could read that course. Migration 0007 fixed it.

## 1.3 New threats

T-38 to T-48 come from the lectures of Weeks 8 to 11:

- **Coding agents and CI:** T-38 to T-41.
- **Deployment and runtime:** T-42 to T-45 and T-48.
- **Agent context and human approval:** T-46 and T-47.

T-38 is High and T-41 is Medium; both have tests. T-39, T-40, T-44, T-46 and T-47 have none.

`TODO(B)`: the brief also asks for the Week 14 isolation patterns. The slides for Weeks 12, 14 and 15 weren't available when the model was revised.

## 1.4 Revised diagrams

`dfd-l0.svg`, `dfd-l1.svg`, `dfd-l2.svg` and `dfd-pipeline.svg` in `docs/threat-model/`. They keep every M1 ID; the new IDs are listed in `changes.md`.
