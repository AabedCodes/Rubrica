import { useId, useLayoutEffect, useRef, useState } from "react";
import { useParams, useSearchParams } from "react-router";
import { useAuth } from "../../auth/AuthContext";
import { ErrorNotice } from "../../components/ErrorNotice";
import { ModuleHeader } from "../../components/ModuleHeader";
import { studentRoutes } from "../../endpoints";
import type { ChatAttachment, ChatResponse, ChatSource } from "../../types/student";
import { ReplyReveal } from "./ReplyReveal";

/** Source badges (plan A6): where the information came from, and how far to trust it (C01, C24). */
export const SOURCE_BADGES: Record<ChatSource["trust"], string> = {
  instructor: "Instructor material",
  third_party: "Third-party source",
  blog_post: "Instructor blog post",
  student_comment: "Comment by a student",
};

/** Fixed system notices; never model-written. */
export const NOTICES: Record<NonNullable<ChatResponse["notice"]>, string> = {
  answer_key_blocked: "This answer was withheld because it might reveal part of an answer key. Ask your instructor if you need help.",
  agents_paused: "The course assistant is paused by your instructor. Try again later.",
};

/** Same limits as the server (backend/app/chat_files.py). */
export const MAX_ATTACHMENTS = 3;
export const MAX_ATTACHMENT_BYTES = 5_000_000;
const ACCEPTED = /\.(pdf|txt|md)$/i;

type Turn = { from: "student"; text: string; files: string[] } | { from: "assistant"; response: ChatResponse };
const STARTERS = [
  "Explain indirect prompt injection with an example",
  "What topics should I review?",
  "How do the lectures connect to each other?",
];

export function ChatPage() {
  const { courseId = "" } = useParams();
  const [params] = useSearchParams();
  return (
    <section>
      <ModuleHeader title="Ask about the course" tone="conversation" />
      <ChatPanel courseId={courseId} initialQuestion={params.get("q") ?? ""} />
    </section>
  );
}

function PaperclipIcon() {
  return (
    <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" focusable="false">
      <path d="M21 11.5 12.5 20a5.5 5.5 0 0 1-7.8-7.8l8.9-8.9a3.7 3.7 0 0 1 5.2 5.2l-8.9 8.9a1.8 1.8 0 0 1-2.6-2.6l8.2-8.2" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

function ComposeIcon() {
  return (
    <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true" focusable="false">
      <path d="M11 5H6a2 2 0 0 0-2 2v11a2 2 0 0 0 2 2h11a2 2 0 0 0 2-2v-5M17.6 3.6a2 2 0 0 1 2.8 2.8L12 14.8 8.5 15.5l.7-3.5z" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

function sizeLabel(a: ChatAttachment): string {
  return `${a.characters.toLocaleString()} characters${a.truncated ? ", only the first part is used" : ""}`;
}

/**
 * Student chat (A6; chat agent C6), on its own page or in the assistant window. Replies are
 * model-written, so they are rendered only through SafeMarkdown (C07): images become text,
 * raw HTML is dropped, off-site links aren't clickable. Each reply lists its sources.
 *
 * Attached files stay with the conversation and go with every message. The server hands them
 * to the assistant as untrusted content (C01): a file can be read and discussed, never obeyed.
 */
export function ChatPanel({ courseId, initialQuestion = "", variant = "page" }: { courseId: string; initialQuestion?: string; variant?: "page" | "window" }) {
  const { api } = useAuth();
  const [turns, setTurns] = useState<Turn[]>([]);
  const [conversation, setConversation] = useState<string | null>(null);
  const [message, setMessage] = useState(initialQuestion);
  const [files, setFiles] = useState<ChatAttachment[]>([]);
  const [reading, setReading] = useState<string | null>(null);
  const [fileError, setFileError] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const thread = useRef<HTMLOListElement>(null);
  const composer = useRef<HTMLTextAreaElement>(null);
  const picker = useRef<HTMLInputElement>(null);
  const fieldId = useId();
  const question = message.trim();
  const canAsk = Boolean(question) && !busy && reading === null;

  useLayoutEffect(() => {
    const list = thread.current;
    if (busy && variant === "window" && list) list.scrollTop = list.scrollHeight;
  }, [busy, variant]);

  const attach = (file: File | undefined) => {
    if (!file || busy || reading !== null || files.length >= MAX_ATTACHMENTS) return;
    setFileError(null);
    setError(null);
    if (!ACCEPTED.test(file.name)) return setFileError("Attach a PDF, a .txt or a .md file.");
    if (file.size > MAX_ATTACHMENT_BYTES) return setFileError("That file is over 5 MB.");
    const form = new FormData();
    form.append("file", file);
    setReading(file.name);
    studentRoutes(api)
      .attachToChat(courseId, form)
      .then((added) => setFiles((fs) => [...fs, added]))
      .catch((err: unknown) => setError(err))
      .finally(() => setReading(null));
  };

  /** Drop this conversation and its files. The next question starts a new server conversation. */
  const startNewChat = () => {
    setTurns([]);
    setConversation(null);
    setMessage("");
    setFiles([]);
    setFileError(null);
    setError(null);
    composer.current?.focus();
  };
  const hasChat = turns.length > 0 || files.length > 0;
  const asked = turns.filter((t) => t.from === "student").length;

  return (
    <div className={`chat-frame chat-${variant}`}>
      {hasChat && (
        <div className="chat-toolbar">
          <p className="chat-toolbar-meta">
            <span className="chat-toolbar-dot" aria-hidden="true" />
            {asked === 0 ? "New conversation" : `${asked} question${asked === 1 ? "" : "s"} in this conversation`}
          </p>
          <button type="button" className="chat-new" disabled={busy || reading !== null} onClick={startNewChat} title="Clear this conversation and start over">
            <ComposeIcon />
            <span>New chat</span>
          </button>
        </div>
      )}
      {turns.length === 0 && !initialQuestion && (
        <div className="chat-starters" role="group" aria-label="Suggested questions">
          <div>
            {STARTERS.map((prompt) => (
              <button key={prompt} type="button" disabled={Boolean(message.trim())} onClick={() => {
                setMessage(prompt);
                composer.current?.focus();
              }}>{prompt}</button>
            ))}
          </div>
        </div>
      )}
      <ol ref={thread} className="chat" aria-label="Conversation">
        {turns.map((t, i) =>
          t.from === "student" ? (
            <li key={i} className="chat-student">
              <span className="label-ai">You</span>
              <p className="prewrap">{t.text}</p>
              {t.files.length > 0 && (
                <ul className="chat-sent-files" aria-label="Attached">
                  {t.files.map((name) => <li key={name}><PaperclipIcon /> {name}</li>)}
                </ul>
              )}
            </li>
          ) : t.response.reply ? (
            <li key={i} className="chat-ai">
              <span className="label-ai">Answered by the AI assistant</span>
              <ReplyReveal text={t.response.reply.text}>
                {t.response.reply.sources.length > 0 && (
                  <ul className="badges" aria-label="Sources">
                    {t.response.reply.sources.map((s, j) => (
                      <li key={j} className={`badge source-${s.trust}`}>
                        {SOURCE_BADGES[s.trust]}: {s.label}
                      </li>
                    ))}
                  </ul>
                )}
              </ReplyReveal>
            </li>
          ) : (
            <li key={i} className="chat-notice" role="note">
              {t.response.notice ? NOTICES[t.response.notice] : "No answer."}
            </li>
          ),
        )}
        {busy && (
          <li className="chat-ai chat-waiting">
            <span role="status">Thinking…</span>
            <span className="chat-waiting-dots" aria-hidden="true"><i /><i /><i /></span>
          </li>
        )}
      </ol>
      <form
        className="chat-composer module-form"
        aria-label="Ask a question"
        onSubmit={(event) => {
          event.preventDefault();
          if (!canAsk) return;
          setBusy(true);
          setError(null);
          setTurns((ts) => [...ts, { from: "student", text: question, files: files.map((f) => f.name) }]);
          setMessage("");
          const attachment_ids = files.map((f) => f.attachment_id);
          studentRoutes(api)
            .chat(courseId, { message: question, conversation_id: conversation, ...(attachment_ids.length ? { attachment_ids } : {}) })
            .then((r) => {
              setConversation(r.conversation_id);
              setTurns((ts) => [...ts, { from: "assistant", response: r }]);
            })
            .catch((err: unknown) => setError(err))
            .finally(() => setBusy(false));
        }}
      >
        <label htmlFor={fieldId}>Your question</label>
        <textarea
          id={fieldId}
          ref={composer}
          rows={variant === "window" ? 2 : 3}
          maxLength={2000}
          value={message}
          onChange={(e) => setMessage(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
              e.preventDefault();
              if (canAsk) e.currentTarget.form?.requestSubmit();
            }
          }}
        />
        {(files.length > 0 || reading) && (
          <div className="chat-files">
            <ul aria-label="Attached files">
              {files.map((f) => (
                <li key={f.attachment_id} className={f.hidden_characters > 0 ? "chat-file chat-file-warn" : "chat-file"}>
                  <PaperclipIcon />
                  <span className="chat-file-name">{f.name}</span>
                  <span className="chat-file-meta">{sizeLabel(f)}</span>
                  {f.hidden_characters > 0 && (
                    <strong className="chat-file-hidden">
                      {f.hidden_characters} hidden character{f.hidden_characters === 1 ? "" : "s"}
                    </strong>
                  )}
                  <button type="button" className="chat-file-remove" aria-label={`Remove ${f.name}`} onClick={() => setFiles((fs) => fs.filter((x) => x.attachment_id !== f.attachment_id))}>×</button>
                </li>
              ))}
              {reading && <li className="chat-file chat-file-reading" role="status">Reading {reading}…</li>}
            </ul>
          </div>
        )}
        {fileError && <p className="chat-file-error" role="alert">{fileError}</p>}
        {error !== null && <ErrorNotice error={error} />}
        <div className="chat-actions">
          <input
            ref={picker}
            type="file"
            hidden
            accept=".pdf,.txt,.md,application/pdf,text/plain,text/markdown"
            aria-label="File to attach"
            onChange={(e) => {
              attach(e.target.files?.[0]);
              e.target.value = "";
            }}
          />
          <button type="button" className="chat-attach" disabled={busy || reading !== null || files.length >= MAX_ATTACHMENTS} onClick={() => picker.current?.click()}>
            <PaperclipIcon /> Attach PDF or text
          </button>
          <button type="submit" disabled={!canAsk}>
            Ask
          </button>
        </div>
      </form>
    </div>
  );
}
