import { useId, useRef, useState } from "react";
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
 * The course assistant opens over the student's current page (C6). Keep the chat mounted
 * after its first opening so the conversation and attachments survive closing the window.
 */
export function AssistantLauncher({ courseId }: { courseId: string }) {
  const [started, setStarted] = useState(false);
  const [expanded, setExpanded] = useState(false);
  const panelId = useId();
  const titleId = useId();
  const launcher = useRef<HTMLButtonElement>(null);
  const closeButton = useRef<HTMLButtonElement>(null);

  return (
    <>
      <button
        ref={launcher}
        type="button"
        className="assistant-launcher"
        aria-haspopup="dialog"
        popoverTarget={panelId}
        onClick={() => setStarted(true)}
      >
        <SparkIcon />
        <span>Ask AI</span>
      </button>
      <div
        id={panelId}
        className="assistant-window"
        role="dialog"
        aria-labelledby={titleId}
        popover="auto"
        data-fullscreen={expanded || undefined}
        onToggle={(event) => {
          if (event.newState === "open") {
            closeButton.current?.focus();
          } else {
            setExpanded(false);
            // Submitting disables the focused button until the reply arrives.
            if (document.activeElement === document.body) launcher.current?.focus();
          }
        }}
      >
        <header className="assistant-window-header">
          <span className="assistant-window-mark" aria-hidden="true"><SparkIcon /></span>
          <h2 id={titleId}>Course assistant</h2>
          <button
            type="button"
            className="assistant-window-size"
            aria-label={expanded ? "Exit full screen" : "Full screen"}
            onClick={() => setExpanded(!expanded)}
          >
            <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" focusable="false">
              <path d={expanded ? "M4 9h5V4m6 0v5h5M4 15h5v5m6 0v-5h5" : "M9 4H4v5m11-5h5v5M4 15v5h5m6 0h5v-5"} fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
            </svg>
            <span>{expanded ? "Exit full screen" : "Full screen"}</span>
          </button>
          <button
            ref={closeButton}
            type="button"
            className="assistant-window-close"
            aria-label="Close the assistant"
            popoverTarget={panelId}
            popoverTargetAction="hide"
          >
            <svg viewBox="0 0 24 24" width="19" height="19" aria-hidden="true" focusable="false">
              <path d="m6 6 12 12M18 6 6 18" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
            </svg>
          </button>
        </header>
        {started && <ChatPanel courseId={courseId} variant="window" />}
      </div>
    </>
  );
}
