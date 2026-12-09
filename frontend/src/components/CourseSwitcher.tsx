import { useId } from "react";
import { useNavigate } from "react-router";
import type { Course } from "../apiTypes";
import type { LoadState } from "../hooks/useLoad";

export function CourseSwitcher({ state, currentCourseId }: { state: LoadState<Course[]>; currentCourseId: string | undefined }) {
  const id = useId();
  const navigate = useNavigate();

  return (
    <div className="course-switcher">
      <label htmlFor={id}>Course</label>
      <select
        id={id}
        value={state.status === "ok" && state.data.some((course) => course.id === currentCourseId) ? currentCourseId : ""}
        disabled={state.status !== "ok" || state.data.length === 0}
        onChange={(e) => {
          if (e.target.value) navigate(`/courses/${encodeURIComponent(e.target.value)}`);
        }}
      >
        <option value="">{state.status === "error" ? "Courses unavailable" : state.status === "loading" ? "Loading courses…" : "Choose a course"}</option>
        {state.status === "ok" && state.data.map((c) => (
          <option key={c.id} value={c.id}>
            {c.code}: {c.title}
          </option>
        ))}
      </select>
    </div>
  );
}
