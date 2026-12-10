# A1: One sidebar for all navigation, and a clearer "New chat" control

- **Author:** A (NourElghaly)
- **Date finished:** 2026-12-10
- **PR / commits:** Commit on branch `A/course-workspace-demo`, no PR yet
- **Threats / controls:** C29 (navigation still comes from `screensFor(role)`; hiding a link is not a control, the API checks every request), C30 (pause banner unchanged on every course page), C6 (chat)
- **Feeds report sections:** §2
- **AI assistance:** Claude Code (VS Code extension, Claude Opus 5.5) reviewed the navigation, then wrote the new shell, styles, test updates and this entry, at A's request.

## What was done

- The app shell has **one dark sidebar** in place of four overlapping controls: a dark rail (Dashboard / Courses), a "Course" dropdown in a top bar, a separate white course menu, and a "Courses / title" trail. The sidebar lists Home, every course (code, title, colour swatch), and the current course's screens nested under it, with Oversight grouped for instructors. The user card and sign-out sit at the bottom.
- Each course page has a **breadcrumb** (Home › SEC-101 › Assignments). The last item is the current page; earlier items are links.
- On screens up to 760px wide the sidebar becomes a **drawer** behind a Menu button: a scrim, Esc closes it and returns focus to the button, following a link closes it, and the "Ask AI" button hides while it is open.
- The Home page lost its "Overview / Course directory" tabs and its "Browse" link. Both repeated the sidebar's course list. `/?view=courses` still renders the course cards for old links.
- The chat's "New chat" control is now a header strip: a question count ("2 questions in this conversation") and a pill button with a compose icon in the assistant's teal. It looks the same on the chat page and in the assistant window.

- The material **PDF viewer** has a toolbar (title, Open in a new tab, Download, Full screen). Full screen uses the browser Fullscreen API on the whole viewer, toolbar included, so "Exit full screen" stays visible; Esc also exits. The button is hidden where the browser doesn't support full screen. Tested in `pdfViewer.test.tsx`. The mock API has no PDF bytes, so the styling was checked by injecting the viewer markup into a mock page.

## How

`frontend/src/components/Layout.tsx` renders the sidebar (`<aside>`) with a `Workspace` nav. The current course's `Course` nav is nested inside that course's list item, so the menu sits right under the course it belongs to. The drawer stores the path it was opened on, so a route change closes it without an effect. `CourseSwitcher.tsx` was removed because nothing else used it. Styles live in `frontend/src/styles.css` under "App shell". They reuse the existing navy palette and the course-card tones for the swatches.

## Decisions

| Decision | Alternatives considered | Why |
|---|---|---|
| One sidebar listing courses directly | Keep the rail and course switcher, restyle them | Course switching is the main move in the app; a visible list is one click and shows where you are. A `<select>` hides the options |
| Course screens nested under the active course | A second column for course screens | A second column cost ~12rem of width and read as two separate menus |
| Breadcrumb in the content area, no top bar | Keep a top bar for user and course | User and sign-out fit in the sidebar footer, and a top bar with no task wastes vertical space |
| Drawer at ≤760px | Horizontal wrapped link rows (previous) | The old mobile layout stacked three navigation bars above the content |
| "New chat" as a header strip with a count | Plain text button (previous) | The count tells the student what pressing it will clear; the icon and pill match the Attach button's teal |

## Deviations from the plan or `01-interfaces.md`

None. Routes, role gating (`screensFor`) and API calls are unchanged.

## Evidence

- Updated tests: `App.test.tsx` checks the sidebar course list, the nested course nav, `aria-current` on the course and the breadcrumb. The oversight and walking-skeleton tests click sidebar links instead of the removed dropdown, and wait for the course nav, which now appears once the course list loads.
- `tsc --noEmit` and `eslint --max-warnings=0 .` pass, and `vitest run` passes 119/119 on three consecutive runs.
- Screenshots of desktop (student and instructor), mobile, the mobile drawer and the assistant window were checked against the mock API.

## Open items

- The course nav appears only after the course list loads. If `/courses` fails, a course page shows no course menu until the user retries; the sidebar shows a "Try again" link.
- Chat tables still need `remark-gfm` (see `2026-12-10-A6-chat-new-conversation.md`).
