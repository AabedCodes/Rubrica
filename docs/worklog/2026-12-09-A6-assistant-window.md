# A6: Student assistant pop-up and full-screen view

- **Author:** A (@NourElghaly)
- **Date finished:** 2026-12-09
- **PR / commits:** #80, branch `A/course-workspace-demo`
- **Threats / controls:** T-03, C01, C07, C23, C29
- **Feeds report sections:** §3 verification evidence, §9 demo
- **AI assistance:** Codex (GPT-6) implemented and tested the UI changes and wrote this entry.

## What was done

- Replaced the chat link in course navigation with the floating **Ask AI** entry point. It opens a chat window over the current course page.
- Added a full-screen toggle that preserves the current conversation, draft, and attachments.
- Labeled the file picker **Attach PDF or text** and verified PDF selection and submission from the window.

## How

The launcher uses a native popover and keeps one `ChatPanel` mounted after the first opening. Switching sizes changes the layout of that panel, so no chat state is transferred. The direct chat route still serves prefilled grade links. PDF uploads use the student chat attachment endpoint and the existing isolated parser.

## Decisions

| Decision | Alternatives considered | Why |
|---|---|---|
| Open a nonmodal pop-up and resize it in place | Open a separate page or use browser-level fullscreen | Students keep their course context and their live conversation. |
| Disable the sidebar link while retaining the direct route | Remove the route | Released grades still link to their prefilled questions. |
| Restore launcher focus when native focus has fallen back to the document | Rely on native focus restoration alone | The submit button becomes disabled while the assistant is working, and a keyboard dismissal can then occur with focus outside the pop-up. |

## Deviations from the plan or `01-interfaces.md`

None.

## Evidence

- `make lint` passed. `RUBRICA_D1_TEST_PORT=55432 make test` reported 118 frontend tests and 547 Python tests passed, with one network skip and one existing expected failure.
- `make e2e` reported five Chromium tests passed. The mobile test uses the visible file chooser, submits the PDF, toggles full screen, and reopens the window with the same conversation.
- Visually checked the launcher, pop-up, and full-screen view at widths of 390 and 1440 pixels. The layout scan reported no findings.
- On the rebuilt demo at port 8090, the attachment endpoint returned 201 and extracted 62 characters from the synthetic PDF. The chat request included the attachment, returned 200, and kept the reply visible after switching back to the pop-up.

## Open items

None.
