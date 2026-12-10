import { useCallback, useEffect, useId, useRef, useState } from "react";
import { Link, matchPath, NavLink, Outlet, useLocation, useNavigate, useOutletContext } from "react-router";
import { authRoutes } from "../api";
import type { Course } from "../apiTypes";
import { useAuth } from "../auth/AuthContext";
import { useLoad, type LoadState } from "../hooks/useLoad";
import { COURSE_SCREENS, screensFor } from "../navigation";
import { AssistantLauncher } from "./AssistantLauncher";
import { ControlsProvider, PauseBanner } from "./CourseControls";
import { UserAvatar } from "./UserAvatar";

type CourseDirectory = { state: LoadState<Course[]>; reload: () => void };
const oversightPaths = new Set(["appeals", "drafts", "manual-queue", "audit", "settings"]);

export function useCourseDirectory() {
  return useOutletContext<CourseDirectory>();
}

function coursePath(id: string) {
  return `/courses/${encodeURIComponent(id)}`;
}

function Icon({ d }: { d: string }) {
  return (
    <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" focusable="false">
      <path d={d} fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}
const HOME_ICON = "M4 10.5 12 4l8 6.5V19a1 1 0 0 1-1 1h-4.5v-6h-5v6H5a1 1 0 0 1-1-1z";
const MENU_ICON = "M4 7h16M4 12h16M4 17h16";
const CLOSE_ICON = "m6 6 12 12M18 6 6 18";
const SIGN_OUT_ICON = "M15 4h3a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-3M10 16l-4-4 4-4M6 12h10";

/** Where the reader is: Home › course › section. The last item is the current page. */
function Breadcrumbs({ course, pathname }: { course: Course; pathname: string }) {
  const base = coursePath(course.id);
  const section = matchPath("/courses/:courseId/:section/*", pathname)?.params.section;
  const screen = COURSE_SCREENS.find((s) => s.path === section);
  const deeper = Boolean(screen) && !matchPath("/courses/:courseId/:section", pathname);
  return (
    <nav aria-label="Breadcrumb" className="breadcrumbs">
      <ol>
        <li><Link to="/">Home</Link></li>
        <li>{screen ? <Link to={base}>{course.code}</Link> : <span aria-current="page">{course.code}</span>}</li>
        {screen && (
          <li>{deeper ? <Link to={`${base}/${screen.path}`}>{screen.label}</Link> : <span aria-current="page">{screen.label}</span>}</li>
        )}
      </ol>
    </nav>
  );
}

/**
 * App shell: one sidebar holds every way around the app (Home, each course, and the
 * current course's screens), so there is a single place to look. On narrow screens the
 * sidebar becomes a drawer behind a Menu button.
 */
export function Layout() {
  const { api, state, logout } = useAuth();
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const courseId = matchPath("/courses/:courseId/*", pathname)?.params.courseId;
  const loadCourses = useCallback(() => authRoutes(api).courses(), [api]);
  const courses = useLoad(loadCourses);
  // The drawer remembers the page it was opened on, so following a link closes it.
  const [menuOpenOn, setMenuOpenOn] = useState<string | null>(null);
  const menuOpen = menuOpenOn === pathname;
  const setMenuOpen = (open: boolean) => setMenuOpenOn(open ? pathname : null);
  const menuButton = useRef<HTMLButtonElement>(null);
  const sidebarId = useId();
  const coursesLabelId = useId();

  useEffect(() => {
    if (!menuOpen) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      setMenuOpenOn(null);
      menuButton.current?.focus();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [menuOpen]);

  if (state.status !== "signed_in") return null;
  const { me } = state;
  const courseList = courses.state.status === "ok" ? courses.state.data : [];
  const course = courseList.find((entry) => entry.id === courseId);
  const screens = screensFor(me.role);
  const groups = [
    { name: "Coursework", screens: screens.filter((screen) => !oversightPaths.has(screen.path)) },
    { name: "Oversight", screens: screens.filter((screen) => oversightPaths.has(screen.path)) },
  ];

  return (
    <div className="app" data-menu-open={menuOpen ? "" : undefined}>
      <a className="skip-link" href="#main-content">Skip to content</a>
      <header className="mobile-bar">
        <Link to="/" className="brand" aria-label="Rubrica home">
          <span className="brand-mark" aria-hidden="true" />
          <span>Rubrica</span>
        </Link>
        <button
          ref={menuButton}
          type="button"
          className="menu-toggle"
          aria-expanded={menuOpen}
          aria-controls={sidebarId}
          onClick={() => setMenuOpen(!menuOpen)}
        >
          <Icon d={menuOpen ? CLOSE_ICON : MENU_ICON} />
          <span>{menuOpen ? "Close" : "Menu"}</span>
        </button>
      </header>
      <div className="sidebar-scrim" aria-hidden="true" onClick={() => setMenuOpen(false)} />

      <aside id={sidebarId} className="sidebar">
        <Link to="/" className="brand sidebar-brand" aria-label="Rubrica home">
          <span className="brand-mark" aria-hidden="true" />
          <span>Rubrica</span>
        </Link>

        <nav aria-label="Workspace" className="sidebar-nav">
          <ul className="sidebar-links">
            <li>
              <NavLink to="/" end className="sidebar-link">
                <Icon d={HOME_ICON} />
                <span>Home</span>
              </NavLink>
            </li>
          </ul>

          <p className="sidebar-label" id={coursesLabelId}>Courses</p>
          {courses.state.status === "loading" && <p className="sidebar-note" role="status">Loading courses…</p>}
          {courses.state.status === "error" && (
            <p className="sidebar-note">
              Courses didn't load. <button type="button" className="sidebar-retry" onClick={courses.reload}>Try again</button>
            </p>
          )}
          {courses.state.status === "ok" && courseList.length === 0 && <p className="sidebar-note">You aren't enrolled in a course yet.</p>}
          <ul className="sidebar-courses" aria-labelledby={coursesLabelId}>
            {courseList.map((entry, index) => {
              const current = entry.id === courseId;
              const base = coursePath(entry.id);
              return (
                <li key={entry.id} className={current ? "sidebar-course is-current" : "sidebar-course"} data-tone={index % 3}>
                  <Link to={base} className="sidebar-course-link" aria-current={current && pathname === base ? "page" : undefined}>
                    <span className="sidebar-course-swatch" aria-hidden="true" />
                    <span className="sidebar-course-name">
                      <strong>{entry.code}</strong>
                      <span>{entry.title}</span>
                    </span>
                  </Link>
                  {current && (
                    <nav aria-label="Course" className="course-nav">
                      {groups.map((group) => (group.name === "Coursework" || group.screens.length > 0) && (
                        <div className="nav-group" key={group.name}>
                          {group.name === "Oversight" && <p className="nav-group-label" aria-hidden="true">{group.name}</p>}
                          <ul role="list" aria-label={group.name}>
                            {group.name === "Coursework" && <li><NavLink to={base} end>Overview</NavLink></li>}
                            {group.screens.map((screen) => (
                              <li key={screen.path}>
                                <NavLink to={`${base}/${screen.path}`}>{screen.label}</NavLink>
                              </li>
                            ))}
                          </ul>
                        </div>
                      ))}
                    </nav>
                  )}
                </li>
              );
            })}
          </ul>
        </nav>

        <div className="sidebar-user">
          <UserAvatar name={me.display_name} />
          <span className="user-identity">
            <strong>{me.display_name}</strong>
            <span className="role-name">{me.role}</span>
          </span>
          <button
            type="button"
            className="sign-out"
            onClick={() => {
              logout().finally(() => navigate("/login", { replace: true }));
            }}
          >
            <Icon d={SIGN_OUT_ICON} />
            <span>Sign out</span>
          </button>
        </div>
      </aside>

      <main id="main-content" tabIndex={-1}>
        {courseId ? (
          // key: fresh pause state per course (C30 banner on every course page)
          <ControlsProvider key={courseId} courseId={courseId}>
            <PauseBanner role={me.role} />
            {course && <Breadcrumbs course={course} pathname={pathname} />}
            <Outlet context={courses} />
            {me.role === "student" && !pathname.endsWith("/chat") && <AssistantLauncher courseId={courseId} />}
          </ControlsProvider>
        ) : (
          <Outlet context={courses} />
        )}
      </main>
    </div>
  );
}
