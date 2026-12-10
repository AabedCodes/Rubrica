# X: Demo UI integration

- **Author:** Codex, on behalf of the requester
- **Date finished:** 2026-12-09
- **PR / commits:** #80, incorporating #73 and #79
- **Threats / controls:** C07, C29, C36 for the UI. The incorporated PRs have their own worklogs.
- **Feeds report sections:** §3 verification and §9 demo walkthrough
- **AI assistance:** Codex (GPT-6.2) implemented the UI work, resolved the demo-script conflict, and assembled the branch. The other PRs retain their original commits and authors.

## What was done

- Added a short reveal to the module headers. Grading and oversight headers use an abstract rubric-bar motif.
- Added an accessible waiting state for chat and a highlight for eligible grading rows selected for review.
- Combined the frontend changes and the two reviewed branches for one GitHub review.

## How

The motion is CSS-only and gated on the user's reduced-motion preference. Chat displays the waiting state only during an active request and keeps the label visible after its dots settle. The grading row highlight follows the existing bulk approval selection and eligibility rules.

## Decisions

| Decision | Alternatives considered | Why |
|---|---|---|
| Keep the strongest motion in the module artwork | Animate the controls or delay page contents | The demo gets a distinct entrance while headings and inputs remain immediately available. |
| Preserve the merged PRs' commits | Recreate the changes in the frontend commit | Commit ancestry keeps the contributors and review context visible. |

## Deviations from the plan or `01-interfaces.md`

The UI work uses existing routes and adds no dependencies. #79 contains its separately documented lockfile update.

## Evidence

- `make lint`, `make test`, and `make e2e` passed on the combined branch: 113 frontend tests, 250 Python passes with 285 skips, and three Chromium checks.
- Browser smoke checks verified the module reveal, a deliberately delayed chat response, grading selection, and reduced-motion behavior on a phone viewport.
- The Impeccable detector returned no findings for the edited motion targets.
- The combined PR carries #79's full Torch admission output. The initial CI admission check required the output in the new PR body even though the original PR's worklog recorded it.

## Open items

GitHub review and repository-required CI checks apply to the combined PR.
