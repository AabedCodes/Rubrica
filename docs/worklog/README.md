# Worklog: mini reports

Every time a task, or a meaningful piece of one, is finished, its author writes a short **mini report** here, **in the same PR as the work**. At the end we build the Final Security Report from these files instead of reconstructing three weeks from memory and git history. They also serve as evidence of individual contribution (report §9 contribution log).

CI enforces this: the `worklog` check fails on a PR that adds or changes no file in `docs/worklog/`. For PRs that genuinely need no entry (a typo fix, a dependency bump with nothing to decide), add the label `no-worklog`.

## Rules

- **One file per finished task or piece**, named `YYYY-MM-DD-<task-id>-<short-slug>.md`. Examples: `2026-11-22-E2-compose-stack.md`, `2026-11-25-D1-schema-and-rls.md`, `2026-11-26-C3-mcp-server-skeleton.md`. Use `X` as the task ID for work outside the plan, for example `2026-11-22-X-role-claims.md`.
- **Copy [`_template.md`](_template.md)** and fill in every section. Write "none" rather than deleting a section.
- **Record the small decisions.** Thresholds, versions chosen, things tried that failed, and deviations from `01-interfaces.md` or your plan file. These are what the report and the Q&A ask about, and they're the first thing forgotten.
- **Link evidence**: PR, commits, CI run, test names, command output.
- **Say which report sections it feeds** (§1 to §9), so the section editor can collect them.
- **If an AI assistant wrote part of it**, say which assistant and which parts, the same as in the PR template.
- Fix an entry by editing it in a later PR. Don't delete history.

## How the final report uses them

Each section owner (see `docs/plan/README.md`, "Milestone 2 deliverables and owners") filters this folder by the "Feeds report sections" line and turns the entries into prose. B, as editor, checks that every Critical and High threat in the matrix links to at least one entry.

## Index

There is no hand-maintained index: **the folder listing is the index.** File names start with the date and task ID, so they already sort by date and can be filtered by task. A shared table made every PR edit the same lines, which caused a merge conflict in every open PR on 29 Nov. To get a table, run:

```sh
python scripts/worklog_index.py          # prints a Markdown table, newest first
```
