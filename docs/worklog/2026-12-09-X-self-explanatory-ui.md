# X: Self-explanatory UI copy

- **Author:** Codex, on behalf of the requester
- **Date finished:** 2026-12-09
- **PR / commits:** #80
- **Threats / controls:** C28, C36 retained in their respective workflows
- **Feeds report sections:** §9 contributions and demo walkthrough
- **AI assistance:** Codex (GPT-6.2) edited and verified the frontend and wrote this entry.

## What was done

- Removed generic subtitles and helper text from sign-in, dashboard, and course-module headers.
- Removed the mock API banner. The browser tab identifies the mock preview as `Rubrica · Demo`.
- Kept factual header metadata such as assignment due dates, material provenance, and queue reasons. Replaced the waiting-for-grade explanation with a short status badge.
- Recorded the self-explanatory UI copy principle in `PRODUCT.md`.

## How

`ModuleHeader` accepts metadata for real record details. `AuthLayout` shows the title and form. Numeric inputs retain their format constraints, and action consequences, authored coursework, errors, and meaningful statuses remain visible where needed.

## Decisions

| Decision | Alternatives considered | Why |
|---|---|---|
| Remove the header subtitle API for generic prose | Rewrite the introductions more briefly | Clear headings and actions already identify each screen's purpose. |
| Keep decision consequences and state text | Strip all secondary text | Warnings and statuses convey facts the controls alone cannot express. |

## Deviations from the plan or `01-interfaces.md`

None. No routes, authorization behavior, or dependencies changed.

## Evidence

- `make lint`, `make test`, `make e2e`, and the Docker production build passed. The local test run had 113 frontend passes, 250 Python passes, 285 Python skips, and three Chromium tests.
- Desktop and phone Chromium checks covered module headers, assignment deadlines and release status, and the AI-pause warning. The Impeccable detector returned no findings.
- Verified mock instructor sign-in and navigation at phone width with the banner removed. The live stack still shows `Rubrica` in the tab.

## Open items

Cross-browser visual checks were outside this copy pass.
