# X: Showcase demo data and five-minute walkthrough

- **Author:** A (@NourElghaly)
- **Date finished:** 2026-12-09
- **PR / commits:** branch `A/course-workspace-demo`
- **Threats / controls:** demonstrates T-02, T-04, T-05; C04, C07, C11, C23, C25, C28, C30, C36
- **Feeds report sections:** §9 demo walkthrough, §3 verification evidence (demo checks)
- **AI assistance:** Claude Code (Claude Opus 5.5) wrote the showcase seed, its text, the
  Makefile targets, the walkthrough and this entry, and ran the checks below. The course-blog
  and navigation UI changes, pushed in a separate commit on this branch, were already in the
  working tree before this session; this entry doesn't cover them.

## What was done

- `make seed-demo`: a showcase course (SEC440, 28 students, five assignments in every state)
  and a second course (CS330), on top of the base seed.
- Data for every screen: released grades with feedback, a review list with one grade per
  flag, appeals in every state with a pending proposal, AI drafts, manual queue, pending
  material, blog threads, budget, alerts and an intact audit chain with denials.
- `make demo-reset` to wipe the local database and reload it after a rehearsal.
- `docs/demo-walkthrough-5min.md`: a timed script that shows every feature, with click paths.

## How

`seed/showcase.py` writes rows with the owner role and fixed uuid5 IDs under
`showcase/…`, insert-or-skip, so it can run twice. `seed/showcase_text.py` holds the
team-written assignments, answer pools per criterion and quality tier, feedback, appeals,
drafts and blog. Each submission is assembled from the pools with `random.Random` seeded by
assignment and student, so the class has a realistic spread and the output never changes.
Seeded grading results quote the first sentence of a pool paragraph, so `quote_not_found`
is false except where it is meant to be true. `seed/showcase_index.py` runs in the ingestion
container and indexes materials and blog through `index_material` and `index_blog`, as
`seed/index.py` does.

## Decisions

| Decision | Alternatives considered | Why |
|---|---|---|
| A separate module and course instead of growing `seed/generate.py` | Enriching DEMO01/DEMO02 | Tests (`test_seed_bo2`, `test_seed_index`) read the base fixtures; a new namespace can't break them |
| Insert grades directly rather than run the grader | Drive the API with a scripted instructor | Instructor routes need TOTP and re-auth; the fake model only gives half marks, so seeded grades show realistic feedback |
| Lab 3 left ungraded with the `CANARY-T04-772d` marker | Pre-grade every lab | The live run then produces a real `full_marks` flag through the real pipeline |
| Seeded audit rows via `audit.append`, first run only, tagged `fixture: showcase` | No seeded audit rows; raw inserts | The trigger sets ts and hash, so the chain stays valid; the tag keeps seeded rows honest |
| Lower the appealed criterion to max − 1.5 for appeals with proposals | Pick students below max | Otherwise a strong student's proposal showed no change (14 → 14) |
| Fictional hand-picked names | Faker | Stable, readable names for the script; still synthetic |

## Deviations from the plan or `01-interfaces.md`

None. No protected files changed.

## Evidence

- `make seed-demo` on a fresh volume: `Loaded the showcase: 30 demo accounts, 112
  submissions, 65 grades, 58 new audit rows.` A second run adds 0 rows.
- As `demo-student@example.edu` over HTTP: both courses listed; Lab 1 grade 14/15 with
  feedback; Lab 2 and 3 ungraded; 5 posts and 19 comments; chat returns Week 2 and Week 1
  sources with `trust: instructor`.
- In the web container with the instructor's context: Lab 2 flags `full_marks` ×2,
  `disagreement`, `quote_not_found`, `citation_not_supported`, `outlier`; appeals in each
  state; proposal 12.5 → 13.5; queue 3 items; Week 4 material pending and parsed; audit chain
  `intact`, 58 rows, alerts `answer_key_overlap` and `budget_80`, four denials.
- A Lab 3 run via `start_run` graded 22 submissions in 6 s; the marker submission got 12/12
  with `full_marks` and `outlier`. The database was then reset so the run can be shown live.
- `make lint`, `make test`: see the PR checks.

## Open items

- The approve, publish, decide and pause steps need TOTP, so they were not clicked through
  here. Rehearse them once, including the Mailpit message.
- Pre-seeded audit rows all carry the seeding time, not the dates of the story.
- No instructor-agent chat screen exists, so the agent's proposals appear only as seeded rows.
