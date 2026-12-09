# C6: Shorter waits and progressive chat text

- **Author:** A (@NourElghaly)
- **Date finished:** 2026-12-10
- **PR / commits:** #80, branch `A/course-workspace-demo`
- **Threats / controls:** T-01, T-09, T-10, C07, C23, C30
- **Feeds report sections:** §3 verification evidence, §9 demo
- **AI assistance:** Codex (GPT-6) implemented the chat latency changes and browser reveal, ran verification, and wrote this entry.

## What was done

- The browser reveals checked replies in small word groups with a moving caret. Markdown is parsed once so links, emphasis, and code keep their formatting as the words appear.
- Live chat defaults to Claude Sonnet 5.5 with low effort and starts tool calls without up-front thinking. The chat prompt asks for short answers to simple questions and preserves detail on request.
- The LLM proxy caps each upstream TCP connection attempt at five seconds before trying another route or returning a connection error for the client to retry.

## How

The server still completes the turn, checks for answer-key overlap and pause status, and returns either an approved reply or a fixed notice. `SafeMarkdown` marks word groups after parsing the approved reply. `ReplyReveal` shows the first groups immediately, reveals the rest on animation frames for at most 2.7 seconds, and displays the sources at the end. Reduced motion displays the whole reply at once.

## Decisions

| Decision | Alternatives considered | Why |
|---|---|---|
| Reveal the approved reply by word groups | Forward provider tokens before checking the reply, or continue clipping by line | The complete-reply check must finish before the student sees any answer text. Word groups show progress inside each line. |
| Default live chat to Sonnet 5.5 at low effort | Keep Opus 5.5 at medium effort for quick questions | The latency change is limited to chat. The role-specific and global environment overrides remain available. |
| Limit upstream connect attempts at the proxy | Change provider tool rules or let a failed connect wait one minute | A local provider retry followed a 61-second Squid TCP tunnel failure. The new timeout only covers connection establishment. |

## Deviations from the plan or `01-interfaces.md`

None. The API contract is unchanged. This change edits the protected `prompts/chat.md` because reply length contributes to the observed latency. Course grounding, attachment handling, and answer-key instructions remain in place.

## Evidence

- `make lint`, `make pins`, and `make e2e` passed. Browser coverage checks the first two parts, continued growth, final source badges, and the immediate reduced-motion view. Mock screenshots were inspected at widths of 390 and 1440 pixels.
- The baseline live request “What is a trust boundary? Give one example.” returned its approved 404-word reply in 12.7 seconds. A Sonnet 5.5 trial before the proxy timeout change returned in 6.4 seconds on a successful connection. A separate trial spent 61 seconds in the failed connection before retrying.
- The same question on the final live build began revealing its 223-word reply after 7.1 seconds. The first two words were visible immediately after approval, with the complete reply displayed at 9.9 seconds. These are individual local demo measurements.
- `RUBRICA_D1_TEST_PORT=55432 make test` passed with 118 frontend tests, 548 backend tests, one existing expected failure, and one network skip. This includes the blocked-answer regression and the Sonnet request configuration test. Squid accepted the new connection timeout when its configuration was parsed under the runtime user.

## Open items

Live latency depends on the provider and retrieval, and the whole reply still needs to pass the answer-key check before playback begins.
