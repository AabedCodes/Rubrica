# X: Remove the hand-edited worklog index

- **Author:** E (@AabedCodes)
- **Date finished:** 2026-11-30
- **PR / commits:** this PR
- **Threats / controls:** none
- **Feeds report sections:** §9 (process)
- **AI assistance:** Claude Code (Claude Opus 5.5) wrote all files, under E's direction

## What was done

- Removed the index table from `docs/worklog/README.md`. The folder listing is the index now, since file names start with date and task ID.
- `scripts/worklog_index.py` prints the table on demand. `--task E` and `--section 3` filter it, which helps the report editor.
- `CLAUDE.md` and the onboarding prompt no longer say to add an index row.

## Decisions

| Decision | Alternatives considered | Why |
|---|---|---|
| No shared index file | `merge=union` in `.gitattributes` | every PR inserted a row at the same line, so all 5 of Joudy's open PRs conflicted after #22 and #8 merged (29 Nov). Each fix also dismissed an approval. GitHub's server-side merge doesn't use custom merge drivers, so `union` wouldn't help on PRs |
| Generate the table with a script | keep it and resolve conflicts by hand | resolving by hand costs a re-approval on every PR |

## Evidence

On 30 Nov, the conflict in #17 to #21 was in `docs/worklog/README.md` only. All five were resolved by keeping both rows.

## Open items

PRs still open from before this change also edit the index, so each may conflict once more on merge. After that, the problem doesn't come back.
