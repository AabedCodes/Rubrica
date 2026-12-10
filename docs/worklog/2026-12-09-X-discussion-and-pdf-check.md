# X: Discussion and PDF demo check

- **Author:** Codex, on behalf of the requester
- **Date finished:** 2026-12-09
- **PR / commits:** PR #80; sidebar and blog at `686e1f5`; PDF guard in the working tree alongside the in-progress C10 changes
- **Threats / controls:** C01, C07, C29
- **Feeds report sections:** §3 verification and §9 demo walkthrough
- **AI assistance:** Codex (GPT-6.2) designed and verified the sidebar and blog, added the PDF send guard and its regression test, and wrote this entry.

## What was done

- The course navigation separates section labels from links and highlights the current page for both roles.
- The blog uses a thread layout with quiet metadata, compact actions, and a collapsible instructor composer. Students can reply; instructors can publish, reply, and moderate. GitHub Discussions and Discourse provided references for keeping the original post separate from the replies.
- The student assistant waits for an attachment upload and extraction before enabling send. Enter and the Ask button use the same guard.

## How

The existing C10 upload route and isolated PDF parsing handle the file. `ChatPanel` disables sending while the response is pending and then sends the extracted attachment ID with the question. The regression test holds a mock PDF upload open and checks that Enter sends nothing until the attachment is ready.

## Decisions

| Decision | Alternatives considered | Why |
|---|---|---|
| Share the send guard across the full page and drawer | Add a separate PDF-specific composer | Both surfaces use the same attachment and question state. |
| Keep blog replies attached to the original post | Add nested discussion levels | The existing API represents one level of replies. |

## Deviations from the plan or `01-interfaces.md`

None in this follow-up. The send guard uses C10's existing attachment contract.

## Evidence

- `make lint` and `make test` passed with 119 frontend tests, 260 Python passes, and 289 local skips.
- Chromium exercised student replies, instructor publishing and moderation, and both navigation layouts at 390 px and 1440 px.
- The running stack on port 8090 accepted the showcase student's login and returned HTTP 201 with extracted text for a synthetic PDF. The new send guard was verified locally in the frontend suite.

## Open items

The C10 edits were still in progress in the shared working tree during verification.
