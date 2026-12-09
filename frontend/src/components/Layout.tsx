import { useCallback } from "react";
import { Link, matchPath, NavLink, Outlet, useLocation, useNavigate, useOutletContext } from "react-router";
import { authRoutes } from "../api";
import type { Course } from "../apiTypes";
import { useAuth } from "../auth/AuthContext";
import { useLoad, type LoadState } from "../hooks/useLoad";
import { screensFor } from "../navigation";
import { ControlsProvider, PauseBanner } from "./CourseControls";
import { CourseSwitcher } from "./CourseSwitcher";

type CourseDirectory = { state: LoadState<Course[]>; reload: () => void };
const oversightPaths = new Set(["appeals", "drafts", "manual-queue", "audit", "settings"]);

export function useCourseDirectory() {
  return useOutletContext<CourseDirectory>();
}

export function Layout({ mockMode }: { mockMode: boolean }) {
  const { api, state, logout } = useAuth();
  const navigate = useNavigate();
  const { pathname, search } = useLocation();
  const courseId = matchPath("/courses/:courseId/*", pathname)?.params.courseId;
  const loadCourses = useCallback(() => authRoutes(api).courses(), [api]);
  const courses = useLoad(loadCourses);

  if (state.status !== "signed_in") return null;
  const { me } = state;
  const course = courses.state.status === "ok" ? courses.state.data.find((entry) => entry.id === courseId) : undefined;
  const courseBase = courseId ? `/courses/${encodeURIComponent(courseId)}` : "";
  const viewingCatalog = pathname === "/" && new URLSearchParams(search).get("view") === "courses";
  const initials = me.display_name.trim().split(/\s+/).slice(0, 2).map((part) => part[0]).join("");
  const screens = screensFor(me.role);
  const groups = [
    { name: "Coursework", screens: screens.filter((screen) => !oversightPaths.has(screen.path)) },
    { name: "Oversight", screens: screens.filter((screen) => oversightPaths.has(screen.path)) },
  ];

  return (
    <div className="app">
      <a className="skip-link" href="#main-content">Skip to content</a>
      <nav className="global-nav" aria-label="Workspace">
        <Link to="/" className="brand" aria-label="Rubrica home">
          <span className="brand-mark" aria-hidden="true" />
          <span>Rubrica</span>
        </Link>
        <ul>
          <li><Link to="/" aria-current={pathname === "/" && !viewingCatalog ? "page" : undefined}>Dashboard</Link></li>
          <li><Link to="/?view=courses" aria-current={viewingCatalog ? "page" : courseId ? "location" : undefined}>Courses</Link></li>
        </ul>
      </nav>
      <div className="workspace">
        {mockMode && (
          <div className="banner banner-mock" role="status">
            Mock API: every response is canned test data (src/mocks/). Not connected to the backend.
          </div>
        )}
        <header className="topbar">
          <CourseSwitcher state={courses.state} currentCourseId={courseId} />
          <div className="user">
            <span className="user-avatar" aria-hidden="true">{initials}</span>
            <span className="user-identity">
              <strong>{me.display_name}</strong>
              <span className="muted role-name">{me.role}</span>
            </span>
            <button
              type="button"
              onClick={() => {
                logout().finally(() => navigate("/login", { replace: true }));
              }}
            >
              Sign out
            </button>
          </div>
        </header>
        <div className="body">
          {courseId && (
            <nav aria-label="Course" className="sidenav">
              {course && <p className="sidenav-course">{course.code}</p>}
              <ul>
                <li><NavLink to={courseBase} end>Overview</NavLink></li>
              </ul>
              {groups.map((group) => group.screens.length > 0 && (
                <div className="nav-group" key={group.name}>
                  <p>{group.name}</p>
                  <ul>
                    {group.screens.map((screen) => (
                      <li key={screen.path}>
                        <NavLink to={`${courseBase}/${screen.path}`}>{screen.label}</NavLink>
                      </li>
                    ))}
                  </ul>
                </div>
              ))}
            </nav>
          )}
          <main id="main-content" tabIndex={-1}>
            {courseId ? (
              // key: fresh pause state per course (C30 banner on every course page)
              <ControlsProvider key={courseId} courseId={courseId}>
                <PauseBanner role={me.role} />
                {course && (
                  <div className="course-context">
                    <Link to="/?view=courses">Courses</Link>
                    <span aria-hidden="true">/</span>
                    <Link to={courseBase}>{course.title}</Link>
                  </div>
                )}
                <Outlet context={courses} />
              </ControlsProvider>
            ) : (
              <Outlet context={courses} />
            )}
          </main>
        </div>
      </div>
    </div>
  );
}
