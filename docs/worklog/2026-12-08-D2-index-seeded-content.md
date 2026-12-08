# D2: Index the seeded material and blog in `make seed`

- **Author:** D (@mahashakshuki)
- **Date finished:** 2026-12-08
- **PR / commits:** PR not opened yet; branch `d/D2-seed-material-chunks` (from `main` at `220ed89`)
- **Threats / controls:** C03, C24 (seeded content keeps its labels and course scope), T-03, T-06, T-13, T-20 (canaries indexed when `CANARIES=1`)
- **Feeds report sections:** §3 (demo evidence), demo script steps 1–2
- **AI assistance:** Claude (Claude Opus 5.5, claude.ai agent session) wrote `seed/index.py`, the Makefile line, the tests and this entry.

## What was done

- `seed/index.py` writes search chunks for every seeded material: lecture and chapter in both courses, plus the T-03 chapter when `CANARIES=1`. It does the same for every seeded blog post and comment, plus the T-06, T-13 and T-20 comments when `CANARIES=1`.
- `make seed` runs it after `seed.generate`, in the `ingestion` container.
- Fixes the gap noted in #75: the seeded materials had no chunks, so the chat agent found nothing and the demo had to upload its own material.

## How

`index_seed` calls the worker's own `index_material` and `index_blog`, so the chunks are written exactly as the worker writes them, as `rubrica_ingest` with the pinned model. Each material's text must match the SHA-256 that `seed.generate` stored, so this path can only index the files the seed loaded. Chunk IDs are fixed and inserts skip existing rows, so running `make seed` again adds nothing.

## Decisions

| Decision | Alternatives considered | Why |
|---|---|---|
| Index seeded text directly, without the parser | Copy the files into the uploads volume and queue parse jobs | The seeded text is team-written plain text in `seed/`; the isolated parser exists for untrusted uploads (T-15). The hash check keeps this path from indexing anything else |
| Run in the `ingestion` container (`--no-deps`) | Run in `migrate` | `ingestion` already has the embedding model and the `rubrica_ingest` role; `migrate` has neither |
| Canary content indexed only with `CANARIES=1` | Always | Same rule as `seed.generate` |

## Deviations from the plan or `01-interfaces.md`

None.

## Evidence

`tests/authz/test_seed_index.py` (3 tests, real schema, fake 384-dimensional vector):
- Seeding twice, then indexing twice: the second run adds 0 chunks. All four course materials and the T-03 chapter have chunks; the post is `instructor` and comments are `untrusted`.
- A course 1 student's chat search returns only course 1 material, never course 2's copies (C03), and blog hits keep their labels (C24).
- The grading search returns only material chunks, with no seeded comment or `CANARY-T13` text.

Full suite: 483 passed, 4 skipped (PostgreSQL 16 locally). `ruff check` and `ruff format --check` pass. Not yet run in the full Docker stack.

## Open items

- A (demo script): steps 1–2 no longer need a fresh upload for the chat agent to find course material, though uploading live still shows C04.
