# X: Course workspace redesign

- **Author:** Codex, on behalf of the requester
- **Date finished:** 2026-12-09
- **PR / commits:** Local working tree
- **Threats / controls:** C07, C29, C30, C36
- **Feeds report sections:** §3 verification, §9 contributions and demo walkthrough
- **AI assistance:** Codex (GPT-6.2) implemented the frontend, ran verification, and wrote this entry.

## What was done

- Added a signed-in dashboard with a course work filter, a course directory, and instructor review links.
- Added global and course navigation and a course overview with role-appropriate actions.
- Reworked the student gradebook and released rubric feedback to keep scores and status readable on phones.

## How

`Layout` loads the enrollment list once and shares it with the course switcher and routed pages. The dashboard and overview fetch assignment summaries through the existing course endpoint. The gradebook uses the existing per-assignment submission responses. It renders released feedback through `SafeMarkdown` and keeps the existing chat and appeal actions. `styles.css` provides the responsive shell, active navigation, and focus and status states without inline styles or remote assets.

## Decisions

| Decision | Alternatives considered | Why |
|---|---|---|
| Keep student and instructor dashboard workflows at equal priority | Lead with one role | The requester confirmed equal priority. |
| Use a shared dashboard and a directory view linked by URL | Duplicate enrollment fetches and add a separate data layer | Both views use the same enrollment data, and the directory can be linked using `/?view=courses`. |
| Show a three-column gradebook with dates grouped beneath their related fields | Keep dates and status in separate columns behind horizontal scrolling | The first browser pass clipped scores on phones. The final pass showed all scores at 390 px. |
| Use screenshots for layout cues and Rubrica's own typography, colors, course records, and navigation | Duplicate the reference branding and destinations | The existing product's course data and actions are the source of truth. |

## Deviations from the plan or `01-interfaces.md`

None. The change uses the existing endpoints, authorization checks, and release rules. No dependencies were added.

## Evidence

- `make lint` and `npm run build` passed. Frontend checks used local Node 24 with the existing lockfile; CI targets Node 22.
- `make test` passed with 113 frontend tests and 250 Python tests. 285 Python cases were skipped in the local environment. `make e2e` passed all three Chromium tests.
- Chrome smoke and visual checks passed at 1440 px and 390 px with synthetic mock data. Checked course filtering and empty state, course directory and overview, released feedback links, and the instructor's dashboard-to-review flow.

## Open items

The redesign was exercised in mock mode. A live deployment and the PostgreSQL-backed verification suite were outside this local check.
