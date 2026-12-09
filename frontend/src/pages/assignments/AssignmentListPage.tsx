import { useCallback } from "react";
import { Link, useParams } from "react-router";
import { useAuth } from "../../auth/AuthContext";
import { ErrorNotice } from "../../components/ErrorNotice";
import { ModuleHeader, ModuleTable } from "../../components/ModuleHeader";
import { contentRoutes } from "../../endpoints";
import { useLoad } from "../../hooks/useLoad";
import { formatDate } from "../../rubric";

export function AssignmentListPage() {
  const { courseId = "" } = useParams();
  const { api, state: auth } = useAuth();
  const isInstructor = auth.status === "signed_in" && auth.me.role === "instructor";
  const loader = useCallback(() => contentRoutes(api).listAssignments(courseId), [api, courseId]);
  const { state } = useLoad(loader);
  const base = `/courses/${encodeURIComponent(courseId)}/assignments`;

  return (
    <section>
      <ModuleHeader
        title="Assignments"
        description={isInstructor ? "Create assignments, manage drafts, and review grades." : "Open an assignment to see its instructions, rubric, and deadline."}
        action={isInstructor ? <Link className="button-link primary-link" to={`${base}/new`}>New assignment</Link> : undefined}
      />
      {state.status === "loading" && <p className="muted">Loading…</p>}
      {state.status === "error" && <ErrorNotice error={state.error} />}
      {state.status === "ok" && state.data.length === 0 && <p className="module-empty">No assignments yet.</p>}
      {state.status === "ok" && state.data.length > 0 && (
        <ModuleTable label="Course assignments">
          <table className={isInstructor ? "table" : "table assignment-table-student"}>
            <thead>
              <tr>
                <th>Title</th>
                {isInstructor && <th>Status</th>}
                <th>Due</th>
                {isInstructor && <th>Grading</th>}
              </tr>
            </thead>
            <tbody>
              {state.data.map((a) => (
                <tr key={a.id}>
                  <td>
                    <Link className="assignment-title-link" to={`${base}/${encodeURIComponent(a.id)}`}>
                      <span className="work-mark" aria-hidden="true" />{a.title}
                    </Link>
                  </td>
                  {isInstructor && <td><span className={`badge${a.status === "published" ? " badge-ok" : ""}`}>{a.status === "published" ? "Published" : "Draft"}</span></td>}
                  <td>{formatDate(a.due_at)}</td>
                  {isInstructor && (
                    <td>{a.status === "published" ? <Link className="work-review" to={`${base}/${encodeURIComponent(a.id)}/review`}>Review grades</Link> : "—"}</td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </ModuleTable>
      )}
    </section>
  );
}
