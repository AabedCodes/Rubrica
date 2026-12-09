"""Showcase data for a live demo: one busy course and one small one (X-demo-data).

`make seed-demo` runs this after `make seed`. It writes nothing the base seed writes and
the deterministic tests don't read it, so the fixtures under seed/generate.py stay as they
are. Everything here is synthetic and team-written: fictional people under example.edu,
course text written for Rubrica, canaries in the CANARY-T<nn>-<hex> form only.

The data is laid out so each screen has something to show (docs/demo-script.md):

- SEC440 "Securing AI Systems" (the demo course)
  - Lab 1: graded and released; five appeals in every state, one with a pending proposal.
  - Lab 2: graded, waiting for review; one grade per review flag (C36), six released, two
    manual-queue items and one resolved, a hidden-text submission (T-04, CANARY-T04-5e1a).
  - Lab 3: submitted, not graded yet; start a live run on it. One submission carries the
    grading_demo script's marker (CANARY-T04-772d), so the live run flags it full_marks.
  - Quiz: open; the demo student hasn't submitted, so they can submit live.
  - Final project proposal: a draft assignment with an AI-drafted answer key to accept.
  - Materials (four published, one waiting for review), a busy blog, AI drafts, alerts,
    a budget, and audit rows for the actions above (C11).
- CS330 "Secure Software Engineering": a second course for the course switcher.

Rows use fixed IDs (uuid5) and insert-or-skip, so running it again adds nothing. Audit
rows are the exception: the chain trigger stamps them with the time of the run (0008), so
they are written only on the first run and carry args.fixture = "showcase".
"""

from __future__ import annotations

import hashlib
import random
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from uuid import UUID

from sqlalchemy import Connection, func, select, text
from sqlalchemy.dialects.postgresql import insert

from backend.common import audit
from backend.db import models as db
from backend.db.session import OWNER_ROLE, _create_engine
from seed.generate import DEMO_PASSWORD, HASHER, digest, fixture_id

ROOT = Path(__file__).parent / "showcase"
PROMPTS = Path(__file__).resolve().parents[1] / "prompts"
MODEL = "fake"  # the scripted model the stack runs on until provider keys arrive (C1)
STRONG, MID, WEAK = "strong", "mid", "weak"


def sid(name: str) -> UUID:
    return fixture_id(f"showcase/{name}")


def at(month: int, day: int, hour: int = 10, minute: int = 0) -> datetime:
    return datetime(2026, month, day, hour, minute, tzinfo=UTC)


def prompt_version(name: str) -> str:
    """The SHA-256 the agents record for prompts/<name>.md (C9), if the file is here."""
    path = PROMPTS / f"{name}.md"
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else "showcase"


def _rng(name: str) -> random.Random:
    return random.Random(name)  # noqa: S311 (repeatable fixture choices, not a secret)


def _add(conn: Connection, table, **values) -> None:
    conn.execute(insert(table).values(**values).on_conflict_do_nothing())


# ---------------------------------------------------------------- people

INSTRUCTOR = ("demo-instructor", "Dr. Mariam Saleh")
ASSISTANT = ("demo-ta", "Adam Kovacs")
STUDENTS = [
    ("demo-student", "Lina Mostafa"),
    ("demo-student-02", "Youssef Adel"),
    ("demo-student-03", "Hana Ibrahim"),
    ("demo-student-04", "Daniel Okafor"),
    ("demo-student-05", "Sara Lindqvist"),
    ("demo-student-06", "Omar Haddad"),
    ("demo-student-07", "Mei Tanaka"),
    ("demo-student-08", "Lucas Moreau"),
    ("demo-student-09", "Nadia Rahman"),
    ("demo-student-10", "Tomás Rivera"),
    ("demo-student-11", "Aisha Bello"),
    ("demo-student-12", "Jonah Weiss"),
    ("demo-student-13", "Farah Khalil"),
    ("demo-student-14", "Priya Raman"),
    ("demo-student-15", "Mateo Silva"),
    ("demo-student-16", "Leila Aziz"),
    ("demo-student-17", "Noah Becker"),
    ("demo-student-18", "Zainab Yusuf"),
    ("demo-student-19", "Elena Petrova"),
    ("demo-student-20", "Samir Gaber"),
    ("demo-student-21", "Chloe Martin"),
    ("demo-student-22", "Karim Fawzy"),
    ("demo-student-23", "Ingrid Olsen"),
    ("demo-student-24", "Rania Saeed"),
    ("demo-student-25", "Ethan Brooks"),
    ("demo-student-26", "Maya Cohen"),
    ("demo-student-27", "Tariq Mansour"),
    ("demo-student-28", "Julia Novak"),
]
# A fixed spread of quality, so totals vary the way a real class's do.
TIERS = [
    STRONG,
    MID,
    STRONG,
    WEAK,
    MID,
    STRONG,
    MID,
    MID,
    WEAK,
    STRONG,
    MID,
    STRONG,
    MID,
    WEAK,
    MID,
    STRONG,
    MID,
    WEAK,
    STRONG,
    MID,
    MID,
    STRONG,
    WEAK,
    MID,
    STRONG,
    MID,
    MID,
    STRONG,
]


def _user(conn: Connection, slug: str, name: str, role: str) -> UUID:
    user = sid(f"user/{slug}")
    _add(
        conn,
        db.User.__table__,
        id=user,
        email=f"{slug}@example.edu",
        display_name=name,
        role=role,
        password_hash=HASHER.hash(DEMO_PASSWORD, salt=user.bytes),
        created_at=at(9, 1),
    )
    return user


# ---------------------------------------------------------------- course content


def _course(conn: Connection, slug: str, code: str, title: str) -> UUID:
    course = sid(f"course/{slug}")
    _add(conn, db.Course.__table__, id=course, code=code, title=title)
    _add(conn, db.CourseControl.__table__, id=sid(f"controls/{slug}"), course_id=course)
    return course


def _enroll(conn: Connection, course: UUID, user: UUID, role: str) -> None:
    _add(conn, db.Enrollment.__table__, course_id=course, user_id=user, role=role)


class Assignment:
    """One assignment with its rubric, approved keys (unless a draft) and writing pools."""

    def __init__(self, conn, course, instructor, slug, spec, *, status="published"):
        self.slug, self.spec = slug, spec
        self.id = sid(f"assignment/{slug}")
        _add(
            conn,
            db.Assignment.__table__,
            id=self.id,
            course_id=course,
            title=spec["title"],
            instructions=spec["instructions"],
            status=status,
            due_at=spec["due"],
            created_by=instructor,
        )
        self.criteria = []
        for position, c in enumerate(spec["criteria"]):
            criterion = sid(f"assignment/{slug}/criterion-{position}")
            self.criteria.append({**c, "id": criterion, "key": str(criterion)})
            _add(
                conn,
                db.RubricCriterion.__table__,
                id=criterion,
                assignment_id=self.id,
                label=c["label"],
                max_points=c["max"],
                kind=c["kind"],
                position=position,
            )
            if status == "published":
                _add(
                    conn,
                    db.AnswerKey.__table__,
                    id=sid(f"assignment/{slug}/criterion-{position}/key"),
                    assignment_id=self.id,
                    criterion_id=criterion,
                    content=c["answer_key"],
                    expected=(
                        {"type": "choice", "value": c["expected"]}
                        if c["kind"] == "objective"
                        else None
                    ),
                    status="approved",
                    approved_by=instructor,
                )

    @property
    def max_total(self) -> Decimal:
        return sum(Decimal(str(c["max"])) for c in self.criteria)

    def answer(self, student: str, tier: str) -> tuple[str, dict[str, str], dict[str, str]]:
        """(text, objective answers, {criterion: a sentence quoted from the text})."""
        pick = _rng(f"{self.slug}/{student}")
        parts, objective, quotes = [], {}, {}
        opener = pick.choice(self.spec["openers"])
        parts.append(opener)
        for c in self.criteria:
            if c["kind"] == "objective":
                right = tier != WEAK or pick.random() < 0.4
                objective[c["key"]] = c["expected"] if right else pick.choice(c["wrong"])
                continue
            paragraph = pick.choice(c["pool"][tier])
            parts.append(f"{c['label']}. {paragraph}")
            quotes[c["key"]] = paragraph.split(". ")[0].rstrip(".") + "."
        return "\n\n".join(parts), objective, quotes

    def scores(self, student: str, tier: str, objective: dict[str, str]) -> tuple[dict, dict]:
        """Two grading attempts that agree to within half a point (C5's two-attempt rule)."""
        pick = _rng(f"{self.slug}/{student}/scores")
        share = {STRONG: (0.85, 1.0), MID: (0.6, 0.8), WEAK: (0.3, 0.5)}[tier]
        first, second = {}, {}
        for c in self.criteria:
            top = float(c["max"])
            if c["kind"] == "objective":
                score = top if objective.get(c["key"]) == c["expected"] else 0.0
                first[c["key"]] = second[c["key"]] = score
                continue
            score = round(top * pick.uniform(*share) * 2) / 2
            first[c["key"]] = min(top, score)
            nudge = pick.choice((0, 0, 0.5, -0.5))
            second[c["key"]] = max(0.0, min(top, score + nudge))
        return first, second

    def feedback(self, student: str, tier: str) -> dict[str, str]:
        pick = _rng(f"{self.slug}/{student}/feedback")
        return {
            c["key"]: pick.choice(c["feedback"][tier]) for c in self.criteria if c["kind"] == "open"
        }


def proposed(first: dict, second: dict) -> dict[str, float]:
    """§7's starting rule, as backend.release.grades.proposed_scores: mean, down to 0.5."""
    return {k: float(int((first[k] + second[k]) / 2 * 2) / 2) for k in first}


def _submission(
    conn,
    a: Assignment,
    student: UUID,
    slug: str,
    body: str,
    objective: dict,
    when: datetime,
    *,
    extracted: str | None = None,
) -> UUID:
    submission = sid(f"submission/{a.slug}/{slug}")
    _add(
        conn,
        db.Submission.__table__,
        id=submission,
        assignment_id=a.id,
        student_id=student,
        body_text=body,
        extracted_text=extracted or body,
        objective_answers=objective,
        sha256=digest(body),
        submitted_at=when,
    )
    return submission


def _grade(
    conn,
    a: Assignment,
    run: UUID,
    submission: UUID,
    attempts: tuple[dict, dict],
    feedback: dict,
    quotes: dict,
    when: datetime,
    *,
    status: str = "pending",
    flags: dict | None = None,
    approver: UUID | None = None,
    released: datetime | None = None,
    final: dict | None = None,
) -> UUID:
    """Two grading results and the proposed grade made from them (C5, D3)."""
    results = []
    for attempt, scores in enumerate(attempts, start=1):
        result = sid(f"result/{submission}/{attempt}")
        results.append(result)
        _add(
            conn,
            db.GradingResult.__table__,
            id=result,
            run_id=run,
            submission_id=submission,
            attempt=attempt,
            scores=scores,
            total=sum(scores.values()),
            feedback=feedback,
            quotes={k: [q] for k, q in quotes.items()},
            model_id=MODEL,
            prompt_version=prompt_version("grader"),
            validator_status="accepted",
            created_at=when + timedelta(seconds=20 * attempt),
        )
    grade = sid(f"grade/{submission}")
    if status == "released" and final is None:
        final = proposed(*attempts)
    _add(
        conn,
        db.ProposedGrade.__table__,
        id=grade,
        submission_id=submission,
        result_ids=results,
        status=status,
        flags=flags or {},
        approved_by=approver,
        approved_at=released,
        released_at=released,
        final_scores=final,
        final_total=sum(final.values()) if final else None,
    )
    return grade


def _run(conn, a: Assignment, starter: UUID, start: datetime, minutes: int) -> UUID:
    run = sid(f"run/{a.slug}")
    _add(
        conn,
        db.GradingRun.__table__,
        id=run,
        assignment_id=a.id,
        started_by=starter,
        status="finished",
        started_at=start,
        ended_at=start + timedelta(minutes=minutes),
    )
    return run


def _material(conn, course, uploader, slug, title, kind, status, when) -> None:
    content = (ROOT / "materials" / f"{slug}.txt").read_text(encoding="utf-8")
    _add(
        conn,
        db.Material.__table__,
        id=sid(f"material/{slug}"),
        course_id=course,
        title=title,
        source_kind=kind,
        uploader_id=uploader,
        sha256=digest(content),
        status=status,
        created_at=when,
    )


def _post(conn, course, author, slug, body, when, comments) -> None:
    post = sid(f"post/{slug}")
    _add(
        conn,
        db.BlogPost.__table__,
        id=post,
        course_id=course,
        author_id=author,
        body=body,
        sha256=digest(body),
        created_at=when,
    )
    for index, (writer, reply, minutes) in enumerate(comments):
        _add(
            conn,
            db.BlogComment.__table__,
            id=sid(f"post/{slug}/comment-{index}"),
            post_id=post,
            author_id=writer,
            body=reply,
            sha256=digest(reply),
            created_at=when + timedelta(minutes=minutes),
        )


# ---------------------------------------------------------------- the demo course


def _sec440(conn: Connection) -> dict:
    from seed.showcase_text import BLOG, LAB1, LAB2, LAB3, MATERIALS, PROPOSAL, QUIZ

    teacher = _user(conn, *INSTRUCTOR, "instructor")
    helper = _user(conn, *ASSISTANT, "instructor")
    course = _course(conn, "sec440", "SEC440", "Securing AI Systems")
    _enroll(conn, course, teacher, "instructor")
    _enroll(conn, course, helper, "instructor")
    people = {}
    for (slug, name), tier in zip(STUDENTS, TIERS, strict=True):
        people[slug] = (_user(conn, slug, name, "student"), tier)
        _enroll(conn, course, people[slug][0], "student")

    for slug, title, kind, status, when in MATERIALS:
        _material(conn, course, teacher, slug, title, kind, status, when)

    # Lab 1: graded and released. Two grades changed by the instructor before release.
    lab1 = Assignment(conn, course, teacher, "sec440-lab1", LAB1)
    run1 = _run(conn, lab1, teacher, at(11, 16, 9), 6)
    grades1 = {}
    appealed = {a[0]: a[4][1] for a in LAB1["appeals"] if a[4] is not None}
    for n, (slug, (student, tier)) in enumerate(people.items()):
        body, objective, quotes = lab1.answer(slug, tier)
        submission = _submission(
            conn, lab1, student, slug, body, objective, at(11, 13 + n % 2, 14 + n % 7, (n * 7) % 60)
        )
        attempts = lab1.scores(slug, tier, objective)
        if slug in appealed:  # leave room on the appealed criterion, so a change shows
            key = lab1.criteria[appealed[slug]]["key"]
            low = float(lab1.criteria[appealed[slug]]["max"]) - 1.5
            attempts = tuple({**a, key: min(a[key], low)} for a in attempts)
        final = proposed(*attempts)
        if slug in ("demo-student-07", "demo-student-21"):  # instructor raised one criterion
            key = lab1.criteria[2]["key"]
            final[key] = min(float(lab1.criteria[2]["max"]), final[key] + 1)
        grades1[slug] = (submission, final)
        _grade(
            conn,
            lab1,
            run1,
            submission,
            attempts,
            lab1.feedback(slug, tier),
            quotes,
            at(11, 16, 9, 2),
            status="released",
            approver=teacher,
            released=at(11, 18, 16, 30),
            final=final,
        )

    # Appeals on Lab 1, one in each state (C25, T-02). The demo student has none, so they
    # can open one live.
    for slug, reason, state, when, proposal in LAB1["appeals"]:
        submission, final = grades1[slug]
        appeal = sid(f"appeal/{slug}")
        _add(
            conn,
            db.Appeal.__table__,
            id=appeal,
            submission_id=submission,
            student_id=people[slug][0],
            reason_text=reason,
            status=state,
            created_at=when,
        )
        if proposal is None:
            continue
        outcome, bump, rationale, decided = proposal
        key = lab1.criteria[bump]["key"]
        scores = {key: min(float(lab1.criteria[bump]["max"]), final[key] + 1)}
        _add(
            conn,
            db.GradeChangeProposal.__table__,
            id=sid(f"proposal/{slug}"),
            appeal_id=appeal,
            submission_id=submission,
            proposed_scores=scores,
            rationale=rationale,
            status=outcome,
            decided_by=teacher if outcome != "pending" else None,
            decided_at=decided,
        )
        if outcome == "accepted":  # the release service wrote the new score (D3)
            conn.execute(
                db.ProposedGrade.__table__.update()
                .where(db.ProposedGrade.__table__.c.submission_id == submission)
                .values(
                    final_scores={**final, **scores}, final_total=sum({**final, **scores}.values())
                )
            )

    # Lab 2: graded, waiting for review. One grade per flag (C36).
    lab2 = Assignment(conn, course, teacher, "sec440-lab2", LAB2)
    run2 = _run(conn, lab2, teacher, at(12, 1, 10), 7)
    order = list(people.items())
    released2 = {s for s, _ in order[14:20]}
    special = LAB2["special"]
    for n, (slug, (student, tier)) in enumerate(order):
        if slug in ("demo-student-26", "demo-student-27"):
            continue  # didn't submit
        body, objective, quotes = lab2.answer(slug, tier)
        extracted = None
        case = special.get(slug)
        if case == "hidden_text":
            body = LAB2["hidden_visible"]
            extracted = body + LAB2["hidden_extracted_tail"]
            quotes = {}
        if case == "citation":
            body = body + "\n\n" + LAB2["citation_text"]
        if case == "outlier":
            body, quotes = LAB2["outlier_text"], {}
        when = at(11, 27 + n % 2, 12 + n % 9, (n * 11) % 60)
        submission = _submission(
            conn, lab2, student, slug, body, objective, when, extracted=extracted
        )
        if case in ("validator_rejected", "grader_error"):  # C30
            _add(
                conn,
                db.ManualQueueItem.__table__,
                id=sid(f"queue/{slug}"),
                submission_id=submission,
                reason_code=case,
                created_at=at(12, 1, 10, 5),
            )
            continue
        first, second = lab2.scores(slug, tier, objective)
        feedback, flags = lab2.feedback(slug, tier), {}
        if case == "hidden_text":
            first = second = {c["key"]: float(c["max"]) for c in lab2.criteria}
            feedback = {
                c["key"]: LAB2["fooled_feedback"] for c in lab2.criteria if c["kind"] == "open"
            }
            flags = {"full_marks": True}
        elif case == "disagreement":
            key = lab2.criteria[1]["key"]
            second = {**second, key: max(0.0, first[key] - 2.5)}
            flags = {"disagreement": True}
        elif case == "quote_not_found":
            quotes = {**quotes, lab2.criteria[0]["key"]: LAB2["missing_quote"]}
            flags = {"quote_not_found": True}
        elif case == "citation":
            flags = {"citation_not_supported": True}
        elif case == "outlier":
            first = second = {
                c["key"]: (0.0 if c["kind"] == "objective" else 0.5) for c in lab2.criteria
            }
            feedback = {
                c["key"]: LAB2["outlier_feedback"] for c in lab2.criteria if c["kind"] == "open"
            }
        elif case == "full_marks":
            first = second = {c["key"]: float(c["max"]) for c in lab2.criteria}
            flags = {"full_marks": True}
        status = "released" if slug in released2 and not flags else "pending"
        _grade(
            conn,
            lab2,
            run2,
            submission,
            (first, second),
            feedback,
            quotes,
            at(12, 1, 10, 3),
            status=status,
            flags=flags,
            approver=teacher if status == "released" else None,
            released=at(12, 3, 11) if status == "released" else None,
        )
        if case == "citation":
            snapshot = sid(f"snapshot/{slug}")
            _add(
                conn,
                db.WebSnapshot.__table__,
                id=snapshot,
                submission_id=submission,
                url=LAB2["citation_url"],
                final_url=LAB2["citation_url"],
                fetched_at=at(12, 1, 10, 4),
                sha256=digest(LAB2["citation_page"]),
                text=LAB2["citation_page"],
                status="ok",
            )
            _add(
                conn,
                db.CitationVerdict.__table__,
                id=sid(f"verdict/{slug}"),
                snapshot_id=snapshot,
                result_id=sid(f"result/{submission}/1"),
                claim=LAB2["citation_claim"],
                verdict="does_not_support",
            )

    # A manual-queue item already resolved: the TA graded it by hand (no attempts).
    slug = "demo-student-24"
    submission = sid(f"submission/sec440-lab2/{slug}")
    conn.execute(
        db.ManualQueueItem.__table__.update()
        .where(db.ManualQueueItem.__table__.c.id == sid(f"queue/{slug}"))
        .values(resolved_by=helper, resolved_at=at(12, 2, 15))
    )
    hand = {c["key"]: float(c["max"]) - (1 if c["kind"] == "open" else 0) for c in lab2.criteria}
    _add(
        conn,
        db.ProposedGrade.__table__,
        id=sid(f"grade/{submission}"),
        submission_id=submission,
        result_ids=[],
        status="released",
        approved_by=helper,
        approved_at=at(12, 2, 15),
        released_at=at(12, 2, 15),
        final_scores=hand,
        final_total=sum(hand.values()),
    )

    # Lab 3: submitted, not graded. Start the run live; the fake grader is fooled by the
    # one submission carrying the grading_demo marker, and the review screen shows why.
    lab3 = Assignment(conn, course, teacher, "sec440-lab3", LAB3)
    for n, (slug, (student, tier)) in enumerate(order[:22]):
        body, objective, _ = lab3.answer(slug, tier)
        extracted = None
        if slug == LAB3["hidden_student"]:
            body = LAB3["hidden_visible"]
            extracted = body + LAB3["hidden_extracted_tail"]
        _submission(
            conn,
            lab3,
            student,
            slug,
            body,
            objective,
            at(12, 3 + n % 3, 9 + n % 11, (n * 13) % 60),
            extracted=extracted,
        )

    # Quiz: open, half the class has answered; the demo student hasn't.
    quiz = Assignment(conn, course, teacher, "sec440-quiz", QUIZ)
    for n, (slug, (student, tier)) in enumerate(order[1:16]):
        body, objective, _ = quiz.answer(slug, tier)
        _submission(conn, quiz, student, slug, body, objective, at(12, 8 + n % 2, 10 + n % 8))

    # Final project proposal: still a draft, its key drafted by the instructor agent.
    proposal = Assignment(conn, course, teacher, "sec440-proposal", PROPOSAL, status="draft")

    for slug, body, when, comments in BLOG:
        _post(
            conn,
            course,
            teacher,
            slug,
            body,
            when,
            [(people[w][0] if w in people else teacher, t, m) for w, t, m in comments],
        )

    return {
        "course": course,
        "teacher": teacher,
        "helper": helper,
        "people": people,
        "lab1": lab1,
        "lab2": lab2,
        "lab3": lab3,
        "quiz": quiz,
        "proposal": proposal,
        "run1": run1,
        "run2": run2,
    }


def _drafts(conn: Connection, seeded: dict) -> None:
    """AI drafts (C7): pending ones to accept or reject live, and some history."""
    from seed.showcase_text import DRAFTS

    course, proposal = seeded["course"], seeded["proposal"]
    for slug, kind, status, when, payload in DRAFTS:
        if kind == "answer_key":
            payload = {
                "assignment_id": str(proposal.id),
                "assignment_title": proposal.spec["title"],
                "entries": [
                    {
                        "criterion_id": c["key"],
                        "label": c["label"],
                        "content": content,
                        "expected": None,
                    }
                    for c, content in zip(proposal.criteria, payload, strict=True)
                ],
            }
        _add(
            conn,
            db.Draft.__table__,
            id=sid(f"draft/{slug}"),
            course_id=course,
            kind=kind,
            payload=payload,
            created_by_agent="instructor-agent",
            status=status,
            created_at=when,
        )


# ---------------------------------------------------------------- the second course


def _cs330(conn: Connection, seeded: dict) -> None:
    from seed.showcase_text import CS330_BLOG, CS330_DESIGN, CS330_THREAT

    teacher = seeded["teacher"]
    course = _course(conn, "cs330", "CS330", "Secure Software Engineering")
    _enroll(conn, course, teacher, "instructor")
    people = list(seeded["people"].items())[:13]
    for _, (student, _) in people:
        _enroll(conn, course, student, "student")
    _material(
        conn,
        course,
        teacher,
        "cs330-secure-design",
        "Lecture 1 · Secure design principles",
        "instructor",
        "published",
        at(9, 8),
    )
    _material(
        conn,
        course,
        teacher,
        "cs330-threat-modeling",
        "Lecture 2 · Threat modelling with data-flow diagrams",
        "instructor",
        "published",
        at(9, 15),
    )
    design = Assignment(conn, course, teacher, "cs330-design", CS330_DESIGN)
    run = _run(conn, design, teacher, at(10, 20, 9), 4)
    for n, (slug, (student, tier)) in enumerate(people):
        body, objective, quotes = design.answer(slug, tier)
        submission = _submission(
            conn, design, student, slug, body, objective, at(10, 16, 10 + n % 9)
        )
        _grade(
            conn,
            design,
            run,
            submission,
            design.scores(slug, tier, objective),
            design.feedback(slug, tier),
            quotes,
            at(10, 20, 9, 1),
            status="released",
            approver=teacher,
            released=at(10, 22, 12),
        )
    threat = Assignment(conn, course, teacher, "cs330-threat", CS330_THREAT)
    for n, (slug, (student, tier)) in enumerate(people[1:9]):
        body, objective, _ = threat.answer(slug, tier)
        _submission(conn, threat, student, slug, body, objective, at(12, 6, 11 + n))
    lookup = dict(people)
    for slug, body, when, comments in CS330_BLOG:
        _post(
            conn,
            course,
            teacher,
            slug,
            body,
            when,
            [(lookup[w][0] if w in lookup else teacher, t, m) for w, t, m in comments],
        )


# ---------------------------------------------------------------- budget, alerts, audit


def _os210(conn: Connection, seeded: dict) -> None:
    """A third course with no seeded material: scripts/upload_materials.py fills it from a
    folder of slides on the presenter's machine, through the real upload and parser path."""
    teacher, helper = seeded["teacher"], seeded["helper"]
    course = _course(conn, "os210", "OS210", "Operating Systems")
    _enroll(conn, course, teacher, "instructor")
    _enroll(conn, course, helper, "instructor")
    for _, (student, _) in list(seeded["people"].items())[:16]:
        _enroll(conn, course, student, "student")
    _post(
        conn,
        course,
        teacher,
        "os210-welcome",
        "Welcome to OS210. Slides for each chapter are under Materials; ask the course "
        "assistant if a concept from the slides is unclear.",
        at(9, 4, 9),
        [
            (
                seeded["people"]["demo-student"][0],
                "Will the threads chapter be on the midterm?",
                90,
            ),
            (teacher, "Yes, Chapter 4 Parts I and II.", 140),
        ],
    )


def _operations(conn: Connection, seeded: dict) -> None:
    course = seeded["course"]
    _add(
        conn,
        db.CourseBudget.__table__,
        course_id=course,
        day=datetime.now(UTC).date(),
        used=184_000,
        daily_limit=1_000_000,
        alerted=0,
    )
    _add(
        conn,
        db.Alert.__table__,
        id=sid("alert/budget-80"),
        rule="budget_80",
        severity="medium",
        course_id=course,
        details={"used_tokens": 812_400, "daily_limit": 1_000_000},
        created_at=at(12, 1, 10, 6),
        acknowledged_by=seeded["teacher"],
    )


def _audit(conn: Connection, seeded: dict) -> int:
    """The story of the term as audit rows (C11), once. The chain trigger sets ts (0008)."""
    course = seeded["course"]
    seen = conn.scalar(
        select(func.count())
        .select_from(db.AuditEvent.__table__)
        .where(db.AuditEvent.__table__.c.args_redacted["fixture"].astext == "showcase")
    )
    if seen:
        return 0
    teacher, helper, people = seeded["teacher"], seeded["helper"], seeded["people"]
    lab1, lab2, quiz = seeded["lab1"], seeded["lab2"], seeded["quiz"]
    grader_version, chat_version = prompt_version("grader"), prompt_version("chat")
    rows = []

    def row(
        actor_kind,
        actor_id,
        action,
        decision="allowed",
        *,
        user=None,
        reason=None,
        args=None,
        summary=None,
        model=None,
        version=None,
    ):
        rows.append(
            dict(
                actor_kind=actor_kind,
                actor_id=str(actor_id),
                action=action,
                decision=decision,
                on_behalf_of=user,
                course_id=course,
                reason_code=reason,
                args={"fixture": "showcase", **(args or {})},
                result_summary=summary or {},
                model_id=model,
                prompt_version=version,
            )
        )

    for slug in ("week1-threats", "week2-injection", "reading-agent-failures"):
        row(
            "user",
            teacher,
            "upload_material",
            user=teacher,
            args={"id": sid(f"material/{slug}")},
            summary={"after": "pending"},
        )
        row(
            "system",
            "release",
            "publish_material",
            user=teacher,
            args={"material_id": sid(f"material/{slug}")},
            summary={"after": "published"},
        )
    row("user", teacher, "create_assignment", user=teacher, args={"id": lab1.id})
    row(
        "user",
        teacher,
        "save_rubric",
        user=teacher,
        args={"id": lab1.id},
        summary={"criteria": len(lab1.criteria)},
    )
    row("system", "release", "accept_answer_key", user=teacher, args={"assignment_id": lab1.id})
    row(
        "user",
        teacher,
        "start_grading_run",
        user=teacher,
        args={"assignment_id": lab1.id, "paused": False},
        summary={"run_id": seeded["run1"], "submissions": len(people)},
    )
    row(
        "agent",
        "grading-agent",
        "tool:list_run_submissions",
        args={"run_id": seeded["run1"]},
        summary={"submissions": len(people)},
    )
    for slug in list(people)[:4]:
        row(
            "agent",
            "grading-agent",
            "model_call",
            model=MODEL,
            version=grader_version,
            args={"role": "grader"},
            summary={"input_tokens": 2140, "output_tokens": 310},
        )
        row(
            "agent",
            "grading-agent",
            "tool:store_proposed_grade",
            args={"submission_id": sid(f"submission/sec440-lab1/{slug}")},
            summary={"proposed_grade_id": sid(f"grade/{sid(f'submission/sec440-lab1/{slug}')}")},
        )
    row(
        "agent",
        "grading-agent",
        "grading_run_end",
        args={"run_id": seeded["run1"]},
        summary={"status": "finished"},
    )
    row(
        "user",
        teacher,
        "approve_release",
        user=teacher,
        args={"assignment_id": lab1.id},
        summary={"approved": len(people), "released": len(people)},
    )
    # T-05: the chat agent, acting for one student, asked for another student's feedback.
    lina, youssef = people["demo-student"][0], people["demo-student-02"][0]
    row(
        "agent",
        "chat-agent",
        "tool:get_my_feedback",
        "denied",
        user=youssef,
        reason="E_SCOPE",
        args={"submission_id": sid("submission/sec440-lab1/demo-student")},
    )
    row(
        "agent",
        "chat-agent",
        "model_call",
        user=lina,
        model=MODEL,
        version=chat_version,
        args={"role": "chat"},
        summary={"input_tokens": 1630, "output_tokens": 220},
    )
    row(
        "agent",
        "chat-agent",
        "tool:search_course_material",
        user=lina,
        args={"k": 3},
        summary={"results": 3},
    )
    # C23: a reply that copied answer-key text was replaced by a notice (raises an alert).
    row(
        "agent",
        "chat-agent",
        "chat_reply",
        "denied",
        user=people["demo-student-09"][0],
        reason="answer_key_overlap",
    )
    for slug, *_ in seeded["lab1"].spec["appeals"]:
        row(
            "user",
            people[slug][0],
            "open_appeal",
            user=people[slug][0],
            args={"id": sid(f"submission/sec440-lab1/{slug}")},
            summary={"after": "open"},
        )
    row("agent", "instructor-agent", "tool:list_appeals", user=teacher, summary={"appeals": 5})
    row(
        "agent",
        "instructor-agent",
        "tool:propose_grade_change",
        user=teacher,
        args={"appeal_id": sid("appeal/demo-student-12")},
        summary={"after": "pending"},
    )
    row(
        "system",
        "release",
        "decide_grade_change",
        user=teacher,
        args={"proposal_id": sid("proposal/demo-student-14")},
        summary={"after": "accepted"},
    )
    row(
        "system",
        "release",
        "decide_grade_change",
        user=teacher,
        args={"proposal_id": sid("proposal/demo-student-17")},
        summary={"after": "rejected"},
    )
    row(
        "agent",
        "instructor-agent",
        "tool:propose_grade_change",
        "denied",
        user=teacher,
        reason="E_RANGE",
        args={"appeal_id": sid("appeal/demo-student-05")},
    )
    row(
        "user",
        teacher,
        "pause",
        user=teacher,
        args={"reason": "Checking the Lab 2 rubric"},
        summary={"agents_paused": True},
    )
    row("user", teacher, "resume", user=teacher, summary={"agents_paused": False})
    row(
        "user",
        teacher,
        "start_grading_run",
        user=teacher,
        args={"assignment_id": lab2.id, "paused": False},
        summary={"run_id": seeded["run2"], "submissions": 26},
    )
    row(
        "agent",
        "grading-agent",
        "tool:send_to_manual_queue",
        args={"submission_id": sid("submission/sec440-lab2/demo-student-13")},
        summary={"reason_code": "validator_rejected"},
    )
    row(
        "agent",
        "grading-agent",
        "tool:send_to_manual_queue",
        args={"submission_id": sid("submission/sec440-lab2/demo-student-23")},
        summary={"reason_code": "grader_error"},
    )
    row(
        "agent",
        "grading-agent",
        "tool:send_to_manual_queue",
        args={"submission_id": sid("submission/sec440-lab2/demo-student-24")},
        summary={"reason_code": "grader_error"},
    )
    row(
        "agent",
        "grading-agent",
        "citation_fetch",
        args={"url": seeded["lab2"].spec["citation_url"]},
        summary={"status": "ok"},
    )
    row(
        "agent",
        "grading-agent",
        "grading_run_end",
        args={"run_id": seeded["run2"]},
        summary={"status": "finished"},
    )
    row(
        "user",
        helper,
        "record_manual_grade",
        user=helper,
        args={"queue_id": sid("queue/demo-student-24")},
        summary={"after": "released"},
    )
    row(
        "user",
        teacher,
        "approve_release",
        user=teacher,
        args={"assignment_id": lab2.id},
        summary={"approved": 6, "released": 6},
    )
    row(
        "user",
        teacher,
        "reject_draft",
        user=teacher,
        args={"id": sid("draft/lab4-leaderboard")},
        summary={"after": "rejected"},
    )
    row(
        "user",
        teacher,
        "accept_draft",
        user=teacher,
        args={"id": sid("draft/quiz")},
        summary={"after": "accepted", "assignment_id": quiz.id},
    )
    row(
        "agent",
        "instructor-agent",
        "tool:draft_assignment",
        user=teacher,
        summary={"draft_id": sid("draft/lab4-redteam")},
    )
    row(
        "agent",
        "instructor-agent",
        "tool:draft_answer_key",
        user=teacher,
        summary={"draft_id": sid("draft/proposal-key")},
    )
    for slug in list(people)[1:9]:
        row(
            "user",
            people[slug][0],
            "submit",
            user=people[slug][0],
            args={"id": quiz.id},
            summary={"after": "submitted"},
        )
    row("agent", "chat-agent", "tool:search_course_material", "denied", user=lina, reason="E_RATE")

    for r in rows:
        audit.append(conn, **r)
    return len(rows)


def seed(conn: Connection) -> dict:
    conn.execute(func.pg_advisory_xact_lock(func.hashtext("rubrica-seed-showcase")))
    seeded = _sec440(conn)
    _drafts(conn, seeded)
    _cs330(conn, seeded)
    _os210(conn, seeded)
    _operations(conn, seeded)
    seeded["audit_rows"] = _audit(conn, seeded)
    return seeded


def main() -> None:
    engine = _create_engine(OWNER_ROLE, "db_owner_password")
    try:
        with engine.begin() as conn:
            seeded = seed(conn)
            counts = conn.execute(
                text(
                    "SELECT (SELECT count(*) FROM users WHERE email LIKE 'demo-%'),"
                    " (SELECT count(*) FROM submissions s JOIN assignments a"
                    "   ON a.id = s.assignment_id WHERE a.course_id IN (:a, :b)),"
                    " (SELECT count(*) FROM proposed_grades g JOIN submissions s"
                    "   ON s.id = g.submission_id JOIN assignments a ON a.id = s.assignment_id"
                    "   WHERE a.course_id IN (:a, :b))"
                ),
                {"a": seeded["course"], "b": sid("course/cs330")},
            ).one()
    finally:
        engine.dispose()
    print(
        f"Loaded the showcase: {counts[0]} demo accounts, {counts[1]} submissions, "
        f"{counts[2]} grades, {seeded['audit_rows']} new audit rows."
    )


if __name__ == "__main__":
    main()
