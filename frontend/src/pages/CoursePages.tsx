import { useCallback, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router";
import type { Course, Role } from "../apiTypes";
import { useAuth } from "../auth/AuthContext";
import { ErrorNotice } from "../components/ErrorNotice";
import { useCourseDirectory } from "../components/Layout";
import { contentRoutes } from "../endpoints";
import { useLoad } from "../hooks/useLoad";
import type { CourseScreen } from "../navigation";
import { formatDate } from "../rubric";

function coursePath(id: string) {
  return `/courses/${encodeURIComponent(id)}`;
}

function CourseWorkHeading({ courseId }: { courseId: string }) {
  return (
    <h2 className="work-heading">
      <Link to={`${coursePath(courseId)}/assignments`}>
        <span>Course work</span>
        <span className="work-heading-action" aria-hidden="true">View all</span>
      </Link>
    </h2>
  );
}

function CourseCards({ courses }: { courses: Course[] }) {
  return (
    <ul className="course-list">
      {courses.map((course) => (
        <li className="course-card" key={course.id}>
          <Link to={coursePath(course.id)}>
            <span className="course-card-cover"><span>{course.code}</span></span>
            <span className="course-card-copy"><strong>{course.title}</strong><span className="role-name muted">{course.role}</span></span>
          </Link>
        </li>
      ))}
    </ul>
  );
}

function CourseWork({ courseId, role }: { courseId: string; role: Role }) {
  const { api } = useAuth();
  const loader = useCallback(async () => {
    const assignments = await contentRoutes(api).listAssignments(courseId);
    const now = Date.now();
    return [...assignments].sort((a, b) => {
      const aTime = new Date(a.due_at).getTime();
      const bTime = new Date(b.due_at).getTime();
      return Number(aTime < now) - Number(bTime < now) || (aTime < now ? bTime - aTime : aTime - bTime);
    });
  }, [api, courseId]);
  const { state, reload } = useLoad(loader);
  const base = `${coursePath(courseId)}/assignments`;
  if (state.status === "loading") return <p className="muted" role="status">Loading course work…</p>;
  if (state.status === "error") return <><ErrorNotice error={state.error} /><button type="button" onClick={reload}>Retry course work</button></>;
  if (state.data.length === 0) return <p className="muted">No assignments yet.</p>;

  return (
    <ul className="work-list">
      {state.data.slice(0, 4).map((assignment) => {
        const path = `${base}/${encodeURIComponent(assignment.id)}`;
        return (
          <li key={assignment.id}>
            <Link className="work-entry-link" to={path} aria-label={assignment.title}>
              <span className="work-mark" aria-hidden="true" />
              <span className="work-entry">
                <span className="work-entry-title">{assignment.title}</span>
                <span className="muted">{assignment.status === "draft" ? "Draft" : "Due " + formatDate(assignment.due_at)}</span>
              </span>
            </Link>
            {role === "instructor" && assignment.status === "published" && <Link className="work-review" to={`${path}/review`} aria-label={`Review grades for ${assignment.title}`}>Review</Link>}
          </li>
        );
      })}
    </ul>
  );
}

export function HomePage() {
  const { state: auth } = useAuth();
  const { state, reload } = useCourseDirectory();
  const [params] = useSearchParams();
  const [selected, setSelected] = useState("");
  const catalog = params.get("view") === "courses";
  const courses = state.status === "ok" ? state.data : [];
  const course = courses.find((entry) => entry.id === selected) ?? courses[0];
  if (auth.status !== "signed_in") return null;

  return (
    <section className="dashboard">
      <header className="dashboard-head">
        <h1>{catalog ? "Your courses" : `Hello, ${auth.me.display_name}`}</h1>
        <p className="muted">{catalog ? "Open a course to see its assignments and tools." : "Your courses and assignments in one place."}</p>
      </header>
      <nav aria-label="Dashboard views" className="workspace-tabs">
        <Link to="/" aria-current={!catalog ? "page" : undefined}>Overview</Link>
        <Link to="/?view=courses" aria-current={catalog ? "page" : undefined}>Course directory</Link>
      </nav>
      {state.status === "loading" && <p className="muted" role="status">Loading courses…</p>}
      {state.status === "error" && <div className="panel"><ErrorNotice error={state.error} /><button type="button" onClick={reload}>Retry courses</button></div>}
      {state.status === "ok" && !course && <p>You are not enrolled in any course.</p>}
      {catalog ? <CourseCards courses={courses} /> : (
        <div className="dashboard-grid">
          {course && (
            <section className="panel coursework-panel">
              <CourseWorkHeading courseId={course.id} />
              <label className="work-filter">
                Course work for
                <select value={course.id} onChange={(event) => setSelected(event.target.value)}>
                  {courses.map((entry) => <option key={entry.id} value={entry.id}>{entry.title}</option>)}
                </select>
              </label>
              <CourseWork key={course.id} courseId={course.id} role={auth.me.role} />
            </section>
          )}
          <section className="dashboard-courses" aria-label="Enrolled courses">
            <div className="panel-heading"><h2>Your courses</h2>{course && <Link to="/?view=courses">Browse</Link>}</div>
            <CourseCards courses={courses} />
          </section>
        </div>
      )}
    </section>
  );
}

export function CourseOverviewPage() {
  const { courseId } = useParams();
  const { state: auth } = useAuth();
  const { state } = useCourseDirectory();
  const course = state.status === "ok" ? state.data.find((entry) => entry.id === courseId) : undefined;
  return (
    <section>
      <header className="course-heading"><h1>Course overview</h1>{course && <p>{course.code} · {course.title}</p>}</header>
      {courseId && course && auth.status === "signed_in" && (
        <div className="dashboard-grid">
          <section className="panel coursework-panel">
            <CourseWorkHeading courseId={courseId} />
            <CourseWork key={courseId} courseId={courseId} role={auth.me.role} />
          </section>
          <section className="panel course-tools">
            <h2>Quick actions</h2>
            {auth.me.role === "instructor" ? (
              <><Link className="button-link primary-link" to={`${coursePath(courseId)}/assignments/new`}>Create an assignment</Link><Link to={`${coursePath(courseId)}/manual-queue`}>Review manual grading</Link></>
            ) : (
              <><Link className="button-link primary-link" to={`${coursePath(courseId)}/grades`}>See released grades</Link><Link to={`${coursePath(courseId)}/chat`}>Ask about course material</Link></>
            )}
          </section>
        </div>
      )}
      {state.status === "ok" && !course && <p className="muted">This course is unavailable. Choose one of your courses above.</p>}
      {state.status === "loading" && <p className="muted" role="status">Loading course…</p>}
      {state.status === "error" && <ErrorNotice error={state.error} />}
    </section>
  );
}

/** Placeholder until the screen's own task builds it. */
export function PlaceholderPage({ screen }: { screen: CourseScreen }) {
  return (
    <section>
      <h1>{screen.label}</h1>
      <p className="muted">This screen arrives in task {screen.task}.</p>
    </section>
  );
}

export function NotAvailablePage() {
  return (
    <section>
      <h1>Not available</h1>
      <p>This screen is not available for your role.</p>
    </section>
  );
}

export function NotFoundPage() {
  return (
    <section>
      <h1>Page not found</h1>
      <p>
        <Link to="/">Back to your courses</Link>
      </p>
    </section>
  );
}
