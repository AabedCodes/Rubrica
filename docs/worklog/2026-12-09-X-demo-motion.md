# X: Demo motion

- **Author:** Codex, on behalf of the requester
- **Date finished:** 2026-12-09
- **PR / commits:** Local working tree
- **Threats / controls:** None
- **Feeds report sections:** §3 verification, §9 contributions and demo walkthrough
- **AI assistance:** Codex (GPT-6.2) implemented, verified, and deployed the frontend polish and wrote this entry.

## What was done

- Animated the sign-in rubric illustration with a one-time paper fan and staggered checkmarks.
- Added course-cover hover and focus responses, navigation indicators, and a short reveal for course work.
- Highlighted the feedback card reached from a gradebook score. Reduced-motion mode keeps the target border and active navigation indicators.

## How

All effects use the existing stylesheet. The sign-in composition takes at most 620 ms and leaves the form visible. Course work moves a few pixels without fading the text. The instructor verification screen shares the composition in its settled state.

## Decisions

| Decision | Alternatives considered | Why |
|---|---|---|
| Play the rubric animation once on sign-in | Animate the artwork continuously or replay it during verification | The demo gets an opening moment and the form remains immediately usable. |
| Use CSS for local state transitions | Introduce an animation dependency or router-wide transitions | The effects need only the current DOM and CSS. |

## Deviations from the plan or `01-interfaces.md`

None. The changes are limited to frontend presentation and focus. No dependencies were added.

## Evidence

- `make lint`, `make test`, and the Docker production build passed. The local test run had 113 frontend passes, 250 Python passes, and 285 skips.
- Chromium verified sign-in motion, hover, course navigation, grade targeting, reduced-motion behavior, and the instructor flow at 390 px. The Impeccable detector returned no findings for the edited targets.
- Rebuilt and restarted the Rubrica web service on port 8090. A seeded student signed in and out through the deployed bundle.

## Open items

Visual checks were performed in Chromium. Other browser engines were outside this pass.
