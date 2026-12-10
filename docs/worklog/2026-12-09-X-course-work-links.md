# X: Course work links

- **Author:** Codex, on behalf of the requester
- **Date finished:** 2026-12-09
- **PR / commits:** Local working tree
- **Threats / controls:** None
- **Feeds report sections:** §3 verification and §9 demo walkthrough
- **AI assistance:** Codex (GPT-6.2) implemented, tested, and deployed the frontend change and wrote this entry.

## What was done

- Made the Course work heading open the full assignment list from the dashboard and course overview.
- Made each assignment row a single link for its title, icon, due date, and surrounding space. Instructor Review remains a separate link.

## How

`CoursePages.tsx` uses native links and shared heading markup. The stylesheet defines separate hover and focus treatments for the row and the Review link.

## Decisions

| Decision | Alternatives considered | Why |
|---|---|---|
| Make the assignment row a native link beside the Review link | Attach a click handler to the whole list item | Separate native links preserve keyboard navigation and independent click targets. |

## Deviations from the plan or `01-interfaces.md`

None. All destinations and backend behavior are existing routes.

## Evidence

- `make lint`, `make test`, and the Docker production build passed. The test run had 113 frontend passes, 250 Python passes, and 285 skips.
- Chromium verified that clicking row whitespace opens the assignment, the heading opens the assignment list, and tapping Review independently opens the instructor grading screen.

## Open items

No known follow-up for the link behavior.
