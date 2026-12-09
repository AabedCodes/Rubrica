import { useCallback } from "react";
import { Link, useParams } from "react-router";
import { ApiError } from "../../api";
import { useAuth } from "../../auth/AuthContext";
import { ErrorNotice } from "../../components/ErrorNotice";
import { GradeActions } from "../../components/GradeActions";
import { ReleasedGradeView } from "../../components/GradeBits";
import { ModuleHeader } from "../../components/ModuleHeader";
import { contentRoutes } from "../../endpoints";
import { useLoad } from "../../hooks/useLoad";
import { formatDate } from "../../rubric";

/**
 * Student's released grades (A2). Uses §10 GET /assignments/{id}/my-submission
 * per published assignment, which only carries a grade once released (R10).
 */
export function MyGradesPage() {
  const { courseId = "" } = useParams();
  const { api } = useAuth();
  const loader = useCallback(async () => {
    const r = contentRoutes(api);
    const assignments = await r.listAssignments(courseId);
    return Promise.all(
      assignments.map(async (assignment) => ({
        assignment,
        mine: await r.mySubmission(assignment.id).catch((err: unknown) => {
          if (err instanceof ApiError && err.status === 404) return null;
          throw err;
        }),
      })),
    );
  }, [api, courseId]);
  const { state } = useLoad(loader);
  const released = state.status === "ok" ? state.data.filter(({ mine }) => mine?.grade).length : 0;
  const waiting = state.status === "ok" ? state.data.filter(({ mine }) => mine && !mine.grade).length : 0;

  return (
    <section>
      <ModuleHeader title="My grades" tone="review" description="Scores and feedback appear after your instructor releases them." />
      {state.status === "loading" && <p className="muted">Loading…</p>}
      {state.status === "error" && <ErrorNotice error={state.error} />}
      {state.status === "ok" && state.data.length === 0 && <p className="module-empty">No assignments yet.</p>}
      {state.status === "ok" && state.data.length > 0 && (
        <>
          <dl className="grade-summary" aria-label="Assignment status totals">
            <div><dt>Released</dt><dd>{released}</dd></div>
            <div><dt>Awaiting release</dt><dd>{waiting}</dd></div>
            <div><dt>Not submitted</dt><dd>{state.data.length - released - waiting}</dd></div>
          </dl>
          <div className="table-scroll" role="region" aria-label="Gradebook">
            <table className="table gradebook">
              <thead>
                <tr><th scope="col">Assignment</th><th scope="col">Submission</th><th scope="col">Score</th></tr>
              </thead>
              <tbody>
                {state.data.map(({ assignment, mine }) => (
                  <tr key={assignment.id}>
                    <th scope="row">
                      <Link to={`/courses/${encodeURIComponent(courseId)}/assignments/${encodeURIComponent(assignment.id)}`}>{assignment.title}</Link>
                      <span className="gradebook-meta muted">Due <time dateTime={assignment.due_at}>{formatDate(assignment.due_at)}</time></span>
                    </th>
                    <td>
                      {!mine ? <span className="badge">Not submitted.</span> : !mine.grade ? <span className="badge badge-flag">Submitted; not released yet.</span> : <span className="badge badge-ok">Released</span>}
                      {mine && <span className="gradebook-meta muted">Submitted <time dateTime={mine.submitted_at}>{formatDate(mine.submitted_at)}</time></span>}
                    </td>
                    <td>
                      {mine?.grade ? (
                        <a className="grade-score" href={`#feedback-${encodeURIComponent(assignment.id)}`} aria-label={`Feedback for ${assignment.title}: ${mine.grade.total} out of ${mine.grade.max_total}`}>
                          {mine.grade.total} / {mine.grade.max_total}
                        </a>
                      ) : "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {state.data.map(({ assignment, mine }) => mine?.grade && (
            <article key={assignment.id} id={`feedback-${assignment.id}`} className="card grade-feedback" tabIndex={-1}>
              <h2>{assignment.title}</h2>
              <ReleasedGradeView grade={mine.grade} />
              <GradeActions courseId={courseId} submissionId={mine.id} assignmentTitle={assignment.title} />
            </article>
          ))}
        </>
      )}
    </section>
  );
}
