# X: Sign-in polish

- **Author:** Codex, on behalf of the requester
- **Date finished:** 2026-12-09
- **PR / commits:** Local working tree
- **Threats / controls:** C27
- **Feeds report sections:** §3 verification, §9 contributions
- **AI assistance:** Codex (GPT-6.2) updated and verified the frontend and wrote this entry.

## What was done

- Added a shared Rubrica layout to sign-in and instructor verification.
- Increased control size and contrast, and styled error and submitting states.

## How

`AuthLayout` shares the page structure. Its navy panel uses the dashboard's brand mark and a geometric CSS motif. Small screens keep the compact brand header and place the form first in the remaining space. Sign-in and verification continue to use their existing handlers.

## Decisions

| Decision | Alternatives considered | Why |
|---|---|---|
| Share the layout across both authentication screens | Style sign-in separately | Instructors move directly between the two screens. |
| Omit decorative artwork on narrow screens | Keep the full split page | The input controls stay prominent and fit the viewport. |

## Deviations from the plan or `01-interfaces.md`

None. There are no endpoint, session, or dependency changes.

## Evidence

- `make lint`, `make test`, and the production frontend build passed. The test run had 113 frontend passes and 250 Python passes. 285 Python cases were skipped in the local environment.
- Chromium checks passed at 390 px, 800 px, and 1440 px. Verified keyboard focus, password clearing after a failed sign-in, successful instructor verification, and student sign-in by touch.
- The Impeccable detector returned no findings for the edited targets.

## Open items

Browser checks used the synthetic mock API.
