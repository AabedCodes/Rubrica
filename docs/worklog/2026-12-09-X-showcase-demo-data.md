# X: Showcase demo data and five-minute walkthrough

- **Author:** A (@NourElghaly)
- **Date finished:** 2026-12-09
- **PR / commits:** branch `A/course-workspace-demo`
- **Threats / controls:** demonstrates T-02, T-04, T-05, T-27; C04, C07, C11, C23, C25, C28, C30, C36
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
- `scripts/upload_materials.py` and `make upload-slides`: upload a folder of PDF slides through
  the real upload, parser and publish path (an OS210 course was added to hold OS slides). The
  slides stay in the local database; nothing from them is committed.
- AI drafting on the AI drafts page: an "Ask the AI assistant" panel calls the existing
  instructor-agent route (C7). FakeLLM's `instructor_assistant` now handles "draft …": it
  searches published material and calls `draft_assignment` with the topic and the source
  titles only, never the retrieved text (C01). The mock API does the same.
- `DEMO_SKIP_2FA=1` (web service, local demos only): instructors sign in and approve without a
  TOTP code. Off by default; each skip is an audit row with reason `demo_2fa_skipped`.
- Materials as PDFs: migration 0019 adds `course_library()` and `viewable_material(uuid)`
  (SECURITY DEFINER; members only, students see published material only). New routes
  `GET /courses/{course_id}/library` and `GET /materials/{material_id}/file`. Students get a
  Materials page; instructors and students open an uploaded PDF in an in-page viewer.
- The instructor's material page shows the PDF only, not the extracted text. When the text
  holds invisible characters, a collapsed warning under the viewer shows them (C04).
  Materials without a PDF still show their text.
- Blog replies are a social-media-style thread: the latest two show, older ones fold behind
  "View N earlier replies" (`aria-expanded`). Each reply keeps its author label (TB-5).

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
| Drafts cite source titles, not slide text | Quote retrieved chunks in the instructions | Retrieved text is untrusted (C01); a draft built from it would carry any injected text into an assignment |
| Uploads alternate between the demo instructor and TA | Raise UPLOADS_PER_HOUR | The limit is a control (E9, T-26); 22 slide decks exceed one user's 20 per hour |
| Serve the stored upload only if it still starts with `%PDF-` and matches the recorded sha256; 404 otherwise | Serve whatever is on disk | A swapped or truncated file never reaches a browser; one answer (404) for missing, unpublished and foreign material, so nothing leaks (T-27) |
| Relax CSP to `frame-ancestors 'self'` on the file route only, 200 responses only | Turn off framing protection site-wide; open PDFs only in a new tab | Canvas-like in-page viewing without letting other sites frame any page |
| Drop the extracted text from the material page, but keep a collapsed warning when it hides characters | Remove it outright; keep it always visible | Asked for a cleaner page; hidden text doesn't show in a PDF viewer, so without the warning C04 would silently lose its purpose |
| Download filename built from the title with only `A-Z a-z 0-9 space . _ -`, whitespace collapsed | Raw title | No header injection through a material title |
| 2FA skip as an opt-in env switch, checked in `require_reauth` and login | Delete TOTP; accept any code; a seeded fixed secret | Keeps C27/C28 and T-28/T-31 intact by default; one switch, two call sites; marking the session re-authenticated keeps the release service's own check (0010) consistent |

## Deviations from the plan or `01-interfaces.md`

C27/C28 can be switched off locally with `DEMO_SKIP_2FA=1` for demos; the default and every test run keep them on. `01-interfaces.md` **was changed** (protected file; the task is about it): the two material routes in the §10 summary and route table, and the two new functions in the `rubrica_web` grants row.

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
- `test_demo_switch_skips_codes_only_when_set_and_audits_each_skip`: with the switch unset an
  instructor still gets `totp_required`; with it set, login is `ok`, a re-auth route passes,
  `release_session_is_fresh` agrees, and exactly two `demo_2fa_skipped` rows are written.
- `test_fake_instructor_draft.py`: "draft" searches, then drafts from labels only (a marker in
  the retrieved text never reaches the draft); other requests still list appeals. Frontend:
  asking from the drafts page adds a pending *Assignment · Indirect prompt injection* row.
- Live: 8 AI-security and 14 OS slide PDFs uploaded, parsed and published (one left pending);
  chat cites W4L1 and Ch 4 for matching questions; drafting in OS210 produced *Assignment ·
  Threads and concurrency* citing two Ch 4 decks.
- `test_t27_students_open_only_published_material_as_the_uploaded_pdf`: a student gets the
  published PDF byte for byte with `inline; filename="Slides week 1.pdf"` and
  `frame-ancestors 'self'`; pending material, another course's material and a tampered file
  are 404; the library lists only published rows for students. `test_b3` lists both routes.
- Live: a slide PDF served from `/api/materials/<id>/file` is identical to the original;
  the student gets 404 and the instructor 200 for the pending W6L1.
- Full suite against the disposable database: 537 passed, 1 skipped (network), 1 xfailed
  (FINDING-C11-01, existing). `make lint` passes.

## Open items

- The approve, publish and decide steps weren't clicked through in the browser. Rehearse them
  once, including the Mailpit message.
- With `DEMO_SKIP_2FA=1` the demo can't show the 2FA prompt itself; say so if asked about C28.
- Pre-seeded audit rows all carry the seeding time, not the dates of the story.
- The in-page PDF viewer relies on the browser's built-in PDF viewer; it wasn't checked visually
  in every browser. Seeded text-only materials show as text, with no PDF.
- No instructor-agent chat screen exists, so the agent's proposals appear only as seeded rows.
