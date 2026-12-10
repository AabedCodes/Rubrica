# A6: "New chat" button in the student chat

- **Author:** A (NourElghaly)
- **Date finished:** 2026-12-10
- **PR / commits:** Commit on branch `A/course-workspace-demo`, no PR yet
- **Threats / controls:** C6 (student chat), C07 (unchanged: replies still render only through SafeMarkdown)
- **Feeds report sections:** §2
- **AI assistance:** Claude Code (VS Code extension, Claude Opus 5.5) wrote the button, its styles, the test and this entry, at A's request.

## What was done

- The chat panel (full page and assistant window) has a **New chat** button once there is a conversation or an attached file.
- Pressing it clears the thread, the typed message, attached files and errors. It also forgets the `conversation_id`, so the next question starts a new server conversation.

## How

`ChatPanel` in `frontend/src/pages/student/ChatPage.tsx` resets its local state and sets `conversation` to `null`. The backend (`backend/app/routes/chat.py`) already creates a new conversation id when the request carries `conversation_id: null`, so no backend or interface change was needed. The button is disabled while a reply or a file upload is still pending, so a late response can't land in the new thread.

## Decisions

| Decision | Alternatives considered | Why |
|---|---|---|
| Clear on the client only | A server endpoint that deletes the old conversation | The server already starts fresh on a null id; adding an endpoint would change `01-interfaces.md` |
| No confirm dialog | "Are you sure?" prompt | The old conversation holds nothing the student can't ask again; one click keeps it quick |
| Hide the button on an empty chat | Always show it, disabled | Nothing to clear, and the starter questions already fill that space |

## Deviations from the plan or `01-interfaces.md`

None.

## Evidence

- New test `'New chat' clears the thread and starts a new conversation (C6)` in `frontend/src/pages/student/student.test.tsx`.
- `tsc --noEmit` and ESLint pass on the changed files; `vitest run` passes 119/119.

## Open items

- Markdown tables in chat replies still show as raw `|` text. `prompts/chat.md` lets the model use tables, but `SafeMarkdown` has no GFM support. The fix is `remark-gfm` (admission check: PASS, 4.0.1) plus table elements in `ALLOWED_ELEMENTS`. It isn't installed yet because neither local Node version (22.17, 24.22) meets the `engines` range, and `.npmrc` sets `engine-strict`.
