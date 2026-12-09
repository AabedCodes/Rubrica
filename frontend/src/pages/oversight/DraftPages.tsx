import { useCallback, useState } from "react";
import { Link, useParams } from "react-router";
import { useAuth } from "../../auth/AuthContext";
import { ErrorNotice } from "../../components/ErrorNotice";
import { ModuleHeader, ModuleTable } from "../../components/ModuleHeader";
import { SafeMarkdown } from "../../components/SafeMarkdown";
import { oversightRoutes } from "../../endpoints";
import { useLoad } from "../../hooks/useLoad";
import { formatDate } from "../../rubric";
import type { Draft, DraftAnswerKeyPayload, DraftAssignmentPayload } from "../../types/oversight";
import type { ChatResponse } from "../../types/student";
import { NOTICES, SOURCE_BADGES } from "../student/ChatPage";

const KIND: Record<Draft["kind"], string> = { assignment: "Assignment", answer_key: "Answer key", rubric: "Rubric" };

/** What accepting a draft does, in plain words (C25). */
export function draftEffect(d: Draft): string {
  if (d.kind === "assignment") {
    const pl = d.payload as DraftAssignmentPayload;
    return `Accepting creates a new DRAFT assignment "${pl.title}" with ${pl.criteria.length} criteria. Nothing is published and students see nothing until you publish it yourself.`;
  }
  const pl = d.payload as DraftAnswerKeyPayload;
  return `Accepting replaces the answer key of "${pl.assignment_title}" with these ${pl.entries.length} entries. Objective marking and the answer-key check use it from then on. This needs your authenticator code.`;
}

function draftTitle(d: Draft): string {
  return d.kind === "assignment" ? (d.payload as DraftAssignmentPayload).title : `Key for ${(d.payload as DraftAnswerKeyPayload).assignment_title}`;
}

const DRAFT_PROMPT = "Draft an assignment on indirect prompt injection";

/**
 * Ask the instructor agent (C7) for a draft. It has no tool that creates or publishes
 * anything: what it makes lands in the list below as a pending draft to review (C25).
 * Its reply is model-written, so it goes through SafeMarkdown (C07).
 */
function AskAssistant({ courseId, onReply }: { courseId: string; onReply: () => void }) {
  const { api } = useAuth();
  const [message, setMessage] = useState("");
  const [conversation, setConversation] = useState<string | null>(null);
  const [response, setResponse] = useState<ChatResponse | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  return (
    <form
      className="panel module-sheet module-form"
      aria-label="Ask the AI assistant"
      onSubmit={(event) => {
        event.preventDefault();
        const text = message.trim();
        if (!text || busy) return;
        setBusy(true);
        setError(null);
        oversightRoutes(api)
          .askAssistant(courseId, text, conversation)
          .then((r) => {
            setConversation(r.conversation_id);
            setResponse(r);
            setMessage("");
            onReply();
          })
          .catch((err: unknown) => setError(err))
          .finally(() => setBusy(false));
      }}
    >
      <label>
        Ask the AI assistant
        <textarea rows={2} maxLength={4000} placeholder={DRAFT_PROMPT} value={message} onChange={(e) => setMessage(e.target.value)} />
      </label>
      <p className="muted">It searches this course's published material and saves a draft here. Nothing is created or published until you accept it.</p>
      {error !== null && <ErrorNotice error={error} />}
      {busy && <p role="status" className="muted">Waiting for the assistant…</p>}
      {response && (
        <div className="chat-ai" role="region" aria-label="Written by the AI assistant">
          <span className="label-ai">Written by the AI assistant</span>
          {response.reply ? <SafeMarkdown text={response.reply.text} /> : <p role="note">{response.notice ? NOTICES[response.notice] : "No answer."}</p>}
          {response.reply && response.reply.sources.length > 0 && (
            <ul className="badges" aria-label="Sources">
              {response.reply.sources.map((s, j) => (
                <li key={j} className={`badge source-${s.trust}`}>
                  {SOURCE_BADGES[s.trust]}: {s.label}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
      <div>
        <button type="button" className="secondary" disabled={busy} onClick={() => setMessage(DRAFT_PROMPT)}>
          Use the example
        </button>{" "}
        <button type="submit" disabled={busy || !message.trim()}>
          Ask
        </button>
      </div>
    </form>
  );
}

export function DraftsPage() {
  const { courseId = "" } = useParams();
  const { api } = useAuth();
  const loader = useCallback(() => oversightRoutes(api).drafts(courseId), [api, courseId]);
  const { state, reload } = useLoad(loader);
  return (
    <section>
      <ModuleHeader title="Drafts from the AI assistant" tone="review" />
      <AskAssistant courseId={courseId} onReply={reload} />
      {state.status === "loading" && <p className="muted">Loading…</p>}
      {state.status === "error" && <ErrorNotice error={state.error} />}
      {state.status === "ok" && state.data.length === 0 && <p className="module-empty">No drafts.</p>}
      {state.status === "ok" && state.data.length > 0 && (
        <ModuleTable label="AI drafts">
          <table className="table">
            <thead>
              <tr>
                <th>Kind</th>
                <th>Title</th>
                <th>Created</th>
                <th>Status</th>
                <th>Review</th>
              </tr>
            </thead>
            <tbody>
              {state.data.map((d) => (
                <tr key={d.id}>
                  <td>{KIND[d.kind]}</td>
                  <td>{draftTitle(d)}</td>
                  <td>{formatDate(d.created_at)}</td>
                  <td>{d.status}</td>
                  <td>
                    <Link to={`/courses/${encodeURIComponent(courseId)}/drafts/${encodeURIComponent(d.id)}`}>Review draft</Link>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </ModuleTable>
      )}
    </section>
  );
}

/** Confirmation screen for a draft (C25): the exact content that would take effect, from the database. */
export function DraftConfirmPage() {
  const { courseId = "", draftId = "" } = useParams();
  const { api } = useAuth();
  const loader = useCallback(() => oversightRoutes(api).draft(draftId), [api, draftId]);
  const { state, reload } = useLoad(loader);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  if (state.status === "loading") return <p className="muted">Loading…</p>;
  if (state.status === "error") return <ErrorNotice error={state.error} />;
  const d = state.data;
  const act = (accept: boolean) => {
    setBusy(true);
    setError(null);
    const r = oversightRoutes(api);
    (accept ? r.acceptDraft(d.id) : r.rejectDraft(d.id))
      .then(() => reload())
      .catch((err: unknown) => setError(err))
      .finally(() => setBusy(false));
  };

  return (
    <section>
      <p>
        <Link to={`/courses/${encodeURIComponent(courseId)}/drafts`}>← Back to drafts</Link>
      </p>
      <ModuleHeader title={`${KIND[d.kind]} draft`} tone="review" action={<span className="module-status">{d.status}</span>} />
      <section aria-label="Drafted by the AI assistant" className="box box-ai">
        <span className="label-ai">Drafted by the AI assistant ({d.created_by_agent}): check every line</span>
        {d.kind === "assignment" ? <AssignmentPayload p={d.payload as DraftAssignmentPayload} /> : <KeyPayload p={d.payload as DraftAnswerKeyPayload} />}
      </section>
      <section aria-label="Decision">
        <h2>Decision</h2>
        {error !== null && <ErrorNotice error={error} />}
        {d.status === "pending" ? (
          <>
            <p className="effect">{draftEffect(d)}</p>
            <div className="actions actions-left">
              <button type="button" className="primary" disabled={busy} onClick={() => act(true)}>
                Accept draft
              </button>
              <button type="button" disabled={busy} onClick={() => act(false)}>
                Reject draft
              </button>
            </div>
          </>
        ) : (
          <p>This draft was {d.status}.</p>
        )}
      </section>
    </section>
  );
}

function AssignmentPayload({ p }: { p: DraftAssignmentPayload }) {
  return (
    <>
      <h3>{p.title}</h3>
      <p className="prewrap">{p.instructions}</p>
      <table className="table compact">
        <thead>
          <tr>
            <th>Criterion</th>
            <th>Kind</th>
            <th>Max</th>
          </tr>
        </thead>
        <tbody>
          {p.criteria.map((c, i) => (
            <tr key={i}>
              <td>{c.label}</td>
              <td>{c.kind}</td>
              <td>{c.max_points}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  );
}

function KeyPayload({ p }: { p: DraftAnswerKeyPayload }) {
  return (
    <>
      <h3>Answer key for {p.assignment_title}</h3>
      <table className="table compact">
        <thead>
          <tr>
            <th>Criterion</th>
            <th>Key text</th>
            <th>Expected</th>
          </tr>
        </thead>
        <tbody>
          {p.entries.map((e) => (
            <tr key={e.criterion_id}>
              <td>{e.label}</td>
              <td className="prewrap">{e.content}</td>
              <td>{e.expected ?? "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  );
}
