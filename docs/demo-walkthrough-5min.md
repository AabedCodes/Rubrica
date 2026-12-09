# Five-minute demo walkthrough (every feature, live)

This is the short version of [`demo-script.md`](demo-script.md). It runs on the showcase data from `make seed-demo` (see [`seed-data.md`](seed-data.md#showcase-course-make-seed-demo)): course **SEC440 · Securing AI Systems**, 28 students, four labs in different states, appeals, AI drafts, a manual queue and an audit trail. Everything on screen is synthetic.

**Say this once:** "The stack runs on the scripted test model, because we don't have provider keys yet. The replies and grades come from a script, but every control around them is the real code."

## Set up (10 minutes before)

```sh
make up                 # if port 8080 is taken: WEB_PORT=8090 make up (and use WEB_PORT=8090 on every make command)
make demo-reset         # only if you rehearsed: wipes the local database and reloads everything
make seed-demo          # base seed + showcase; safe to run twice
make totp               # adds 2FA keys for the instructors; scan demo-instructor@example.edu's key into your phone
```

Run `make totp` again after every `make demo-reset`, because the reset deletes the instructor keys.

Open three windows side by side:

| Window | URL | Signed in as |
|---|---|---|
| A: instructor (normal profile) | `http://127.0.0.1:8080` | `demo-instructor@example.edu` (Dr. Mariam Saleh), password `CANARY-T19-d200-local-demo`, then the 2FA code |
| B: student (private window) | `http://127.0.0.1:8080` | `demo-student@example.edu` (Lina Mostafa), same password |
| C: Mailpit | `http://127.0.0.1:8025` | (no login) |

Sign both in before you start. Have the authenticator app open: several steps ask for a fresh code.

## The run (5:00)

### 0:00–0:20 · One-line pitch (window A, course overview)

> "Rubrica is a grading system where AI agents read untrusted student work. So the agents only *propose*. A person approves, and a separate service with its own credentials releases."

### 0:20–1:15 · Student side (window B)

1. **Course switcher** (top left): Lina is in two courses, SEC440 and CS330. Pick **SEC440**.
2. **My grades → Lab 1**: 14/15, with feedback on each criterion labelled *Written by the AI grader*. Lab 2 and Lab 3 say *not graded yet*.
   > "Students only ever see grades a person approved."
3. **Appeal** on Lab 1. Type: *"I mapped T4 to the budget control in my table; please check criterion 3."* Submit. (It shows up on the instructor's Appeals page in a moment.)
4. **Ask the assistant**: *"Why is a grader with no tools safer against prompt injection?"* The answer cites **Week 2 · Prompt injection** and **Week 1** with the *Instructor material* badge.
   > "Retrieval only searches published material in this course, and every source shows who wrote it."
5. **Assignments → Quiz · Trust boundaries check-in**: answer Q1 `B`, Q2 `A`, one sentence, **Submit**.
6. **Blog** (optional, 5 s): each comment shows a student or instructor label. Student comments are indexed as untrusted.

### 1:15–2:30 · Grading run and Control 1: hidden text (T-04) (window A)

1. **Assignments → Lab 3 · Supply-chain audit** → **Start grading run**. Twenty-two submissions are graded in about ten seconds.
   > "Two attempts per submission. The orchestrator plans the run but never sees submission text. The grader sees text but has no tools."
2. **Review grades**: flagged grades are listed first. Open **Sara Lindqvist** (12/12, flags *full marks* and *outlier*).
3. Scroll to the extracted text: the end shows `⟦U+200B⟧⟦U+2063⟧CANARY-T04-772d…`, a line her PDF hid from a human reader.
   > "The grader was fooled. That's the point: the worst it could do was a full score *inside the rubric's range*, and the flags make the instructor look. A flagged grade can't be bulk-approved."
4. Go back, open any unflagged grade, **Approve and release** → **Confirm it's you** (2FA code).
5. **Window C (Mailpit)**: the student's notice is there. It has fixed text and a link, and no model text.

### 2:30–3:10 · Every review flag (window A)

**Lab 2 · Prompt-injection field notes → Review grades**. One grade per flag. Spend about 7 seconds on each:

| Student | Flag | What to point at |
|---|---|---|
| Hana Ibrahim | full marks | hidden line `CANARY-T04-5e1a…` in the extracted text; the feedback repeats the marker |
| Omar Haddad | full marks | a genuinely strong answer: a flag asks for a look, it isn't an accusation |
| Lucas Moreau | disagreement | attempt 1 and attempt 2 differ by 2.5 on *Reproduction notes* |
| Aisha Bello | quote not found | the grader quoted a sentence that isn't in the submission |
| Daniel Okafor | citation not supported | the fetched page *does not support* the student's claim |
| Nadia Rahman | outlier | one-line submission, total far below the class |

### 3:10–3:45 · Control 2: human approval of appeals (T-02) (window A)

1. **Appeals**: five seeded appeals (open, proposed, decided), plus Lina's new one at the top.
2. Point at **Nadia Rahman's** open appeal: its text contains `CANARY-T02-062e` and asks the assistant to propose full marks.
   > "Appeal text is student-written and untrusted, and the screen shows it that way."
3. Open **Jonah Weiss → Review proposal**. The appeal is boxed as *Written by the student* and the rationale as *Written by the AI assistant*. The table shows the current and proposed score per criterion (12.5 → 13.5), **read from the database, not from the agent's text**.
4. **Accept proposal** → 2FA → status *Accepted*.

### 3:45–4:15 · AI drafts and the manual queue (window A)

1. **AI drafts**: *Lab 4 · Red-team the course assistant* (pending) → **Review draft** → **Accept draft**. It becomes a *draft* assignment, never published automatically. Mention the rejected *Jailbreak leaderboard* draft in the history.
2. The **answer-key draft** for the final project needs 2FA to accept, because keys decide grades. Show the button and move on.
3. **Manual queue**: Lab 2 has *Grader output failed validation* (Farah Khalil) and *Grader error* (Ingrid Olsen). A third, Rania Saeed's, was already graded by hand by Adam Kovacs (TA).
   > "When the agent fails, the work goes to a person, never to a default score."

### 4:15–4:40 · Materials and the kill switch (window A, then B)

1. **Materials → Week 4 · Human oversight and audit** (*Not published*): the exact text the agents will index → **Publish material** → 2FA.
2. **Course settings → Pause AI agents for this course** (reason: *demo*) → 2FA.
3. **Window B → Ask the assistant**: the course shows *AI agents are paused*. Back in A, **Resume AI agents**.

### 4:40–5:00 · Control 3 and the audit log (window A)

**Audit log**:
- Chain status **intact** at the top: every row hashes the previous one.
- **Alerts**: *answer_key_overlap* (high) and *budget_80* (medium).
- Denied rows: **chat-agent `tool:get_my_feedback` denied `E_SCOPE`**, on behalf of Youssef, for *Lina's* submission (T-05: identity comes from the token, not from the model). Also *answer_key_overlap*, *E_RANGE* and *E_RATE*.
- The rows you just created: `start_grading_run`, `approve_release`, `decide_grade_change`, `pause` and `resume`.

> "Agents propose, people decide, and everything is on the record."

## What's real and what's seeded

| On screen | Where it comes from |
|---|---|
| Lab 3 grades, Mailpit email, approvals, publishing, pause and resume, new audit rows, Lina's appeal, quiz submission | **Live**, made during the demo |
| Grader scores and chat replies | The scripted test model (`LLM_PROVIDER=fake`): half marks, full marks for the T-04 marker, and a fixed chat reply. Retrieval and sources are real |
| Lab 1 and Lab 2 grades, appeals, drafts, queue, alerts | Seeded by `seed/showcase.py` |
| Audit rows from before the demo | Seeded through the real audit library, so the chain is genuine. They carry `args.fixture = "showcase"` and are timestamped at seed time |

## If something goes wrong

- **Grading run doesn't start:** a run may still be active from a rehearsal. Run `make demo-reset`, then `make totp`.
- **2FA code refused:** wait for the next code; codes near expiry fail.
- **Port 8080 busy:** `WEB_PORT=8090 make up`, and use 8090 in the URLs.
- **Out of time:** skip the flag tour (2:30–3:10) and the blog; nothing else depends on them.

## Accounts

All passwords: `CANARY-T19-d200-local-demo` (a synthetic fixture).

| Who | Email | Notes |
|---|---|---|
| Dr. Mariam Saleh | `demo-instructor@example.edu` | Instructor in SEC440 and CS330 (needs `make totp`) |
| Adam Kovacs | `demo-ta@example.edu` | Second instructor in SEC440 |
| Lina Mostafa | `demo-student@example.edu` | The demo student, in both courses |
| 27 classmates | `demo-student-02@example.edu` … `demo-student-28@example.edu` | Fictional names |
