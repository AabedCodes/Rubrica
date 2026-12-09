import { useEffect, useId, useRef, useState } from "react";
import { Link } from "react-router";
import { ChatPanel } from "../pages/student/ChatPage";

function SparkIcon() {
  return (
    <svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true" focusable="false">
      <path d="M12 2.5c.5 4.6 2.4 6.9 7 7.5-4.6.6-6.5 2.9-7 7.5-.5-4.6-2.4-6.9-7-7.5 4.6-.6 6.5-2.9 7-7.5Z" fill="currentColor" />
      <path d="M19 15.5c.2 1.8 1 2.7 2.7 2.9-1.8.2-2.5 1.1-2.7 2.9-.2-1.8-1-2.7-2.7-2.9 1.8-.2 2.5-1.1 2.7-2.9Z" fill="currentColor" opacity=".7" />
    </svg>
  );
}

/**
 * The course assistant on every course page (students; C6): a round button in the corner
 * that opens the chat in a side panel, so a question never means leaving the page. The panel
 * stays mounted once opened, so the conversation survives closing and reopening it.
 */
export function AssistantLauncher({ courseId }: { courseId: string }) {
  const [open, setOpen] = useState(false);
  const [started, setStarted] = useState(false);
  const panelId = useId();
  const button = useRef<HTMLButtonElement>(null);
  const panel = useRef<HTMLElement>(null);

  useEffect(() => {
    if (open) panel.current?.querySelector("textarea")?.focus();
  }, [open]);

  const close = () => {
    setOpen(false);
    button.current?.focus();
  };

  return (
    <>
      <button
        ref={button}
        type="button"
        className="assistant-fab"
        aria-expanded={open}
        aria-controls={started ? panelId : undefined}
        onClick={() => {
          setStarted(true);
          setOpen((o) => !o);
        }}
      >
        <SparkIcon />
        <span>{open ? "Close" : "Ask AI"}</span>
      </button>
      {started && (
        <aside
          ref={panel}
          id={panelId}
          className="assistant-drawer"
          aria-label="Course assistant"
          hidden={!open}
          onKeyDown={(e) => {
            if (e.key === "Escape") close();
          }}
        >
          <header className="assistant-drawer-head">
            <span className="assistant-drawer-mark" aria-hidden="true"><SparkIcon /></span>
            <div>
              <h2>Course assistant</h2>
              <p>Explains your course material. It can't see answer keys or change grades.</p>
            </div>
            <Link to={`/courses/${encodeURIComponent(courseId)}/chat`} className="assistant-drawer-full" onClick={() => setOpen(false)}>
              Full page
            </Link>
            <button type="button" className="assistant-drawer-close" aria-label="Close the assistant" onClick={close}>×</button>
          </header>
          <ChatPanel courseId={courseId} variant="drawer" />
        </aside>
      )}
    </>
  );
}
