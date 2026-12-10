# X: Progressive course assistant replies

- **Author:** A (@NourElghaly)
- **Date finished:** 2026-12-09
- **PR / commits:** #80, branch `A/course-workspace-demo`
- **Threats / controls:** T-09, T-10, T-23, C07, C23
- **Feeds report sections:** §3 verification evidence, §9 demo
- **AI assistance:** Codex (GPT-6) implemented and tested the UI changes and wrote this entry.

## What was done

- Approved replies appear line by line on the chat page and in the course assistant drawer.
- The drawer's composer stays clear on mobile, and the launcher regains focus when the drawer closes.

## How

`ReplyReveal` measures the rendered SafeMarkdown lines and reveals their heights in order. The existing Markdown, source badges, and reply notices retain their rendering paths. The reveal ends early if the viewport changes or a link inside the reply receives focus. Reduced motion displays the full reply immediately.

## Decisions

| Decision | Alternatives considered | Why |
|---|---|---|
| Reveal the checked response in the browser | Stream raw model text | The answer-key overlap check needs the complete reply before students see it. |
| Reveal rendered lines every 55 ms and group lines on long replies | Replay Markdown character by character | Markup stays stable at each width, and the full reveal takes at most 1.35 seconds. |

## Deviations from the plan or `01-interfaces.md`

None.

## Evidence

- `make lint` passed. `RUBRICA_D1_TEST_PORT=55432 make test` reported 119 frontend tests and 547 Python tests passed, with one network test skipped and one existing expected failure.
- `make e2e` reported five Chromium tests passed. It verifies multiple visible reveal steps on the desktop chat page and the immediate view with reduced motion on mobile.
- Manually inspected the first revealed line and completed reply at widths of 390 and 1440 pixels. Verified a reply in the rebuilt local demo at port 8090. It revealed in 17 steps over 935 ms.

## Open items

No implementation items remain. The time to generate and check the reply is unchanged.
