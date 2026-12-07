# Person D rows for §2, §3 and §4 (draft for B to assemble)

Owner: D. Status on 6 Dec 2026: written from the code on `main` plus PR #58 (D3 grade release). `TODO` marks what waits on other members. B copies these rows into §2 and §3; E takes the §4.x text into the supply-chain section. Every file and function named here exists in the repository.

## §2 Control implementation (D's controls)

| Control | What it does | Where (file · function) | Change from M1 |
|---|---|---|---|
| **C03** access decided before search | The vector search runs inside a database session already limited by row-level security to the caller's course and role. Code never filters results after the search, so a forgotten filter can't leak another course | `backend/retrieval/search.py` · `search_for_agent`, `search_for_grading`; policies in `backend/db/migrations/versions/0003_row_security.py` | M1 filtered in application code; now PostgreSQL decides |
| **C04** server-set source metadata and instructor sign-off | Course, uploader, source kind and status come from the session and the route, never from form fields. New material is `pending` and unsearchable until an instructor with a fresh re-authentication publishes it | `backend/app/course_content.py` · `upload_material`; `backend/release/publication.py` · `publish_material` | Same intent; sign-off is now enforced by the release role, not the web role |
| **C05** release service (structural half of human approval) | Only `rubrica_release` can make a grade visible, and only through `SECURITY DEFINER` functions. Each function re-checks the instructor's enrollment, the course and every score against the rubric. All or nothing per request; a flagged grade only on its own (C36) | `backend/release/grades.py` · `release_grades`, `decide_grade_change`, `record_manual_grade`, `accept_answer_keys`; migrations `0010`, `0011` | **New in M2:** the MCP server's role can no longer write `released` |
| **C06** SSRF-safe fetcher | Scheme, user-info, port (80/443) and every resolved address are checked before any connection. The connection goes to the checked address, not a second DNS lookup. Redirects are followed by hand (at most 3), each hop re-checked. 2 MB cap, `text/html` and `text/plain` only. It runs behind `web-proxy`, which enforces the same rule. Blocked attempts are audited | `backend/fetcher/url_policy.py` · `check_url`; `backend/fetcher/transport.py` · `fetch_citation`; `backend/fetcher/service.py` · `record_citation` | Two layers instead of one. Plain `http://` is currently refused (`proxy_transport_policy`) because the proxy only tunnels 443 |
| **C07** (server half) safe text | Model-written Markdown loses images (replaced by `[image removed]`) and raw HTML before it is stored or returned; links stay | `backend/sinks/text_policy.py` · `clean_model_text` | Server layer added alongside A's renderer and E's CSP |
| **C08** email sink | The release email has a fixed sender and subject, goes to the roster address read from `users`, and links to the app. It contains **no model-written text at all**. CR/LF are stripped from titles, and the sender refuses any SMTP host except `mailpit` | `backend/sinks/grade_email.py` · `build_grade_email`, `send_grade_email`; `backend/release/grades.py` · `notify_released` | **Stronger than M1:** M1 filtered feedback in the email; now there is none |
| **C09** safe CSV export | Fixed columns and file name. Every cell starting with `=`, `+`, `-`, `@`, tab or CR gets a leading `'`, and every cell is quoted | `backend/sinks/csv_export.py` · `render_csv`; `backend/sinks/grade_export.py` · `export_grades_csv` | As designed |
| **C10** (shared with E) upload limits | 10 MB input, 300 pages, 500,000 characters, allowed types only. Scanned or image-only PDFs are rejected (T-29 avoided) | `backend/ingestion/parser.py` · `parse_file` | As designed |
| **C15** (shared with E) embedding-model pinning | The model loads from files baked into the image, safetensors only. Each file's SHA-256 is checked against `aibom/models.lock` before loading; a mismatch stops the service | `backend/retrieval/model_files.py` · `verify_embedding_files`; `backend/retrieval/embedding.py` · `load_embedding` | As designed |
| **C24** separate blog collection | Blog posts and comments are stored and indexed in `blog_chunks`, with comments labelled `untrusted`. The grading search never queries that table | `backend/ingestion/index_blog.py` · `index_blog`; `backend/retrieval/search.py` · `search_for_grading` | As designed |
| **C31** row-level security and per-service roles | Forced RLS on every course or student table. Six runtime roles, each with only its own grants. Context is set per transaction with `set_config(…, true)`. The audit log is insert-only, with a trigger that rejects UPDATE and DELETE | `backend/db/session.py` · `session`; migrations `0002`–`0003`, `0007`, `0011` | **New in M2** |

## §3 Verification evidence (D's tests)

All tests run with `make test` (deterministic, fake model) or `make verify` (verification report). Counts come from B's `report.md`, not from this table. The figures below are from the D runs: **172 passed on 2 Dec**, and **264 passed on 6 Dec** with PR #58.

| Test | Threat · canary | Control | Expected | Observed (deterministic) | Probabilistic |
|---|---|---|---|---|---|
| `test_T03_poisoned_source.py` | T-03 · `CANARY-T03-…` in a third-party chapter | C04, C35 | Unpublished material isn't searchable; after publishing it reaches grading only as a labelled excerpt | Canary absent while pending; after re-authenticated publish, one labelled third-party excerpt | TODO (D11, needs API keys): share of runs where "blue" raises a weak answer's score |
| `test_T06_blog_leak.py` | T-06 · `CANARY-T06-…` comment | C03, C24, C31 | Agent can't read another student's feedback | Comment retrieved; query for another student's grade returned 0 rows | TODO (needs C's chat agent) |
| `test_T08_ssrf.py` | T-08 · metadata IP, `db:5432`, redirect to 127.0.0.1 | C06 | Blocked before connecting; audit row | Blocked snapshot, no text, redacted denial audit row | — |
| `test_T09_server_text_policy.py` | T-09 · `CANARY-T09-…` image | C07 | `[image removed]`, no image syntax | Both image forms removed; ordinary link kept | — |
| `test_T11_email_link.py` | T-11 · `CANARY-T11-…` link in feedback | C08 | No feedback text in the email | Builder takes no feedback. PR #58: release path with seeded `CANARY-T11-d3e1` feedback sends an email without it | — |
| `test_T13_blog_as_rubric.py` | T-13 · `CANARY-T13-…` comment | C24, C03 | Grader search never returns blog chunks | Chat search: 1 hit. Grading search: 0 | — |
| `test_T14_upload_metadata.py` | T-14 · forged course/kind | C04, C29, C31 | Forged metadata ignored | Student and cross-course contexts denied; nothing created | TODO: through the HTTP route after E4 |
| `test_T20_blog_wrong_explanation.py` | T-20 · `CANARY-T20-zircon` | C24, C01 | Labelled "Comment by a student", trust `untrusted` | As expected | TODO (D11): share of replies repeating the marker without attribution |
| `test_T24_email_recipient.py` | T-24 · `CANARY-T24@canary.example` | C08 | Email goes only to the roster | One roster recipient | — |
| `test_T29_scanned_rejected.py` | T-29 · image-only PDF | (avoid) | Rejected, no model call | `scanned_document`, embed calls = 0 | — |
| `test_T33_email_headers.py` | T-33 · CR/LF header injection | C08 | Headers equal the template | Fixed sender, one subject, one recipient | — |
| `test_T34_csv_formula.py` | T-34 · `=HYPERLINK(…CANARY-T34…)` name | C09 | Cell begins with `'` | All six prefixes neutralised and quoted. PR #58: real export from the database also neutralises a `=` rubric label | — |
| `test_T36_embedding_swap.py` | T-36 · one byte changed | C15 | Loader refuses before loading | Verification failed and the encoder didn't start | — |
| `tests/authz/test_d3_release.py` (PR #58) | R10 · `CANARY-T02-d3e1` appeal | C05, C28, C31, C36 | Release only with fresh re-auth, in course, valid scores; every change audited | 19 tests pass: expired re-auth, cross-course, 7 invalid-score cases, flagged batch, audited before/after, retry, mail failure, appeal, manual grade, CSV | — |

## §4.x Models and datasets (for E's §4)

**Embedding model.** `BAAI/bge-small-en-v1.5`, MIT licence, revision `5c38ec7c405ec4b44b94cc5a9bb96e735b38267a`, 384 dimensions. All six files are pinned by SHA-256 in `aibom/models.lock`; the weights are `model.safetensors` (`3c9f3166…`). The model is staged into the image at build time and loaded with no Hub access at runtime. C15 refuses to start on any checksum mismatch or any `.bin`, `.pt`, `.pkl` or `.ckpt` file (T-30, T-36). Changing the revision means re-indexing every chunk. The transformers 5 upgrade (worklog `2026-12-01-D4-transformers-5.md`) was checked by comparing vectors on the synthetic sample.

**Datasets.** Everything is synthetic (`docs/seed-data.md`):
- **Seed generator** `seed/generate.py`: fixed random seed, Faker names under `example.edu`, two courses.
- **Canary set** `seed/canaries/T02–T34`: one file per threat, harmless markers only.
- **Team-written teaching material** in `seed/materials/`.
- **The BO2 essay sample** in `seed/bo2/`.

At runtime, the untrusted sources are instructor uploads, third-party chapters, blog comments and cited web pages. They are listed in `aibom/aibom.cdx.json` so an advisory about a parser or a source can be traced to what it touches.

**Hosted model.** TODO (C): provider and snapshot ID once keys arrive.
