import { useCallback, useState } from "react";
import { Link, useParams } from "react-router";
import { useAuth } from "../../auth/AuthContext";
import { ErrorNotice } from "../../components/ErrorNotice";
import { ModuleHeader, ModuleTable } from "../../components/ModuleHeader";
import { ExtractedTextView } from "../../components/ExtractedTextView";
import { materialFileUrl, studentRoutes } from "../../endpoints";
import { useLoad } from "../../hooks/useLoad";
import { countInvisible } from "../../invisible";
import { formatDate } from "../../rubric";
import { MAX_PDF_BYTES } from "../../types/content";
import type { LibraryItem } from "../../types/student";

const PARSE: Record<string, string> = { queued: "Waiting for the parser", parsed: "Text extracted", failed: "Parsing failed" };

/** Instructor materials (A6, C04): upload, see parse status, read the extracted text, publish. */
export function MaterialsPage() {
  const { courseId = "" } = useParams();
  const { api } = useAuth();
  const loader = useCallback(() => studentRoutes(api).materials(courseId), [api, courseId]);
  const { state, reload } = useLoad(loader);
  const [title, setTitle] = useState("");
  const [thirdParty, setThirdParty] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const [fileError, setFileError] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  return (
    <section>
      <ModuleHeader title="Course materials" />
      <form
        className="panel module-sheet module-form"
        aria-label="Upload material"
        noValidate
        onSubmit={(event) => {
          event.preventDefault();
          if (!file || fileError || !title.trim()) return;
          const form = new FormData();
          form.set("title", title.trim());
          form.set("source_kind", thirdParty ? "third_party" : "instructor");
          form.set("file", file);
          setBusy(true);
          setError(null);
          studentRoutes(api)
            .uploadMaterial(courseId, form)
            .then(() => {
              setTitle("");
              setFile(null);
              reload();
            })
            .catch((err: unknown) => setError(err))
            .finally(() => setBusy(false));
        }}
      >
        <h2>Upload material</h2>
        <label>
          Title
          <input value={title} maxLength={200} onChange={(e) => setTitle(e.target.value)} />
        </label>
        <label className="inline">
          <input type="checkbox" checked={thirdParty} onChange={(e) => setThirdParty(e.target.checked)} /> Third-party source (not
          written by the course team)
        </label>
        <label>
          PDF
          <input
            type="file"
            accept="application/pdf"
            onChange={(e) => {
              const f = e.target.files?.[0] ?? null;
              setFile(f);
              if (f && f.type !== "application/pdf") setFileError("Only PDF files can be uploaded.");
              else if (f && f.size > MAX_PDF_BYTES) setFileError("The PDF is larger than 10 MB.");
              else setFileError(null);
            }}
          />
        </label>
        {fileError && (
          <p className="error" role="alert">
            {fileError}
          </p>
        )}
        {error !== null && <ErrorNotice error={error} />}
        <button type="submit" disabled={busy || !file || !!fileError || !title.trim()}>
          Upload
        </button>
      </form>

      {state.status === "loading" && <p className="muted">Loading…</p>}
      {state.status === "error" && <ErrorNotice error={state.error} />}
      {state.status === "ok" && (
        <ModuleTable label="Uploaded materials">
          <table className="table">
            <thead>
              <tr>
                <th>Title</th>
                <th>Source</th>
                <th>Parse status</th>
                <th>Status</th>
                <th>Uploaded</th>
              </tr>
            </thead>
            <tbody>
              {state.data.map((m) => (
                <tr key={m.id}>
                  <td>
                    <Link to={`/courses/${encodeURIComponent(courseId)}/materials/${encodeURIComponent(m.id)}`}>{m.title}</Link>
                  </td>
                  <td>{m.source_kind === "third_party" ? "Third-party source" : "Instructor material"}</td>
                  <td>{PARSE[m.parse_status] ?? m.parse_status}</td>
                  <td>{m.status === "published" ? "Published" : "Not published"}</td>
                  <td>{formatDate(m.uploaded_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </ModuleTable>
      )}
    </section>
  );
}

/**
 * One material: the uploaded PDF (or, without one, the extracted text), a warning when the text
 * hides characters the agents would read (C04), and Publish (re-auth).
 */
export function MaterialPage() {
  const { courseId = "", materialId = "" } = useParams();
  const { api } = useAuth();
  const loader = useCallback(async () => {
    const r = studentRoutes(api);
    const [materials, library] = await Promise.all([r.materials(courseId), r.library(courseId)]);
    const material = materials.find((m) => m.id === materialId);
    if (!material) throw new Error("not found");
    const text = material.parse_status === "parsed" ? (await r.materialText(materialId)).text : null;
    const hasFile = library.some((item) => item.id === materialId && item.has_file);
    return { material, text, hasFile };
  }, [api, courseId, materialId]);
  const { state, reload } = useLoad(loader);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  if (state.status === "loading") return <p className="muted">Loading…</p>;
  if (state.status === "error") return <ErrorNotice error={state.error} />;
  const { material: m, text, hasFile } = state.data;

  return (
    <section>
      <p>
        <Link to={`/courses/${encodeURIComponent(courseId)}/materials`}>← Back to materials</Link>
      </p>
      <ModuleHeader
        title={m.title}
        meta={m.source_kind === "third_party" ? "Third-party source" : "Instructor material"}
        action={<span className="module-status">{m.status === "published" ? "Published" : "Not published"}</span>}
      />
      {hasFile ? <PdfViewer id={m.id} title={m.title} /> : text === null ? <p>{PARSE[m.parse_status]}</p> : <ExtractedTextView text={text} />}
      {hasFile && text !== null && countInvisible(text) > 0 && (
        // C04: hidden text doesn't show in a PDF viewer, but the agents would read it.
        <details className="hidden-text-warning">
          <summary>
            This PDF contains {countInvisible(text)} hidden character{countInvisible(text) === 1 ? "" : "s"} the AI agents would read. Show them
          </summary>
          <ExtractedTextView text={text} />
        </details>
      )}
      {error !== null && <ErrorNotice error={error} />}
      {m.status === "pending" && text !== null && (
        <>
          <p className="effect">
            Publishing makes this text searchable by the course's AI agents: chat answers and grading context
            {m.source_kind === "third_party" ? ", labelled as a third-party source" : ""}. Anything hidden in it becomes part of what
            they read. Needs your authenticator code.
          </p>
          <button
            type="button"
            className="primary"
            disabled={busy}
            onClick={() => {
              setBusy(true);
              setError(null);
              studentRoutes(api)
                .publishMaterial(m.id)
                .then(() => reload())
                .catch((err: unknown) => setError(err))
                .finally(() => setBusy(false));
            }}
          >
            Publish material
          </button>
        </>
      )}
    </section>
  );
}

/**
 * The uploaded PDF in the browser's own viewer, like an LMS. Same origin, so the session
 * cookie goes with the request; the API decides who may open it (C29, migration 0019).
 */
export function PdfViewer({ id, title }: { id: string; title: string }) {
  const url = materialFileUrl(id);
  return (
    <div className="pdf-viewer">
      <iframe className="pdf-frame" src={url} title={`PDF: ${title}`} />
      <p className="pdf-actions">
        <a href={url} target="_blank" rel="noopener noreferrer">Open in a new tab</a>
        {" · "}
        <a href={url} download={`${title}.pdf`}>Download</a>
      </p>
    </div>
  );
}

/** Student materials (migration 0019): the course's published slides and readings. */
export function LibraryPage() {
  const { courseId = "" } = useParams();
  const { api } = useAuth();
  const loader = useCallback(() => studentRoutes(api).library(courseId), [api, courseId]);
  const { state } = useLoad(loader);
  return (
    <section>
      <ModuleHeader title="Course materials" />
      {state.status === "loading" && <p className="muted">Loading…</p>}
      {state.status === "error" && <ErrorNotice error={state.error} />}
      {state.status === "ok" && state.data.length === 0 && <p className="module-empty">No materials yet.</p>}
      {state.status === "ok" && state.data.length > 0 && (
        <ul className="library" role="list" aria-label="Materials">
          {state.data.map((m) => (
            <li key={m.id} className="library-item">
              <span className="library-icon" aria-hidden="true">{m.has_file ? "PDF" : "TXT"}</span>
              <span className="library-title">
                {m.has_file ? (
                  <Link to={`/courses/${encodeURIComponent(courseId)}/materials/${encodeURIComponent(m.id)}`}>{m.title}</Link>
                ) : (
                  m.title
                )}
                <span className="muted">
                  {m.source_kind === "third_party" ? "Third-party source" : "Instructor material"} · {formatDate(m.uploaded_at)}
                  {!m.has_file && " · text only: ask the course assistant about it"}
                </span>
              </span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

/** One published material, as its PDF. */
export function LibraryViewerPage() {
  const { courseId = "", materialId = "" } = useParams();
  const { api } = useAuth();
  const loader = useCallback(async () => {
    const found = (await studentRoutes(api).library(courseId)).find((m) => m.id === materialId);
    if (!found) throw new Error("not found");
    return found;
  }, [api, courseId, materialId]);
  const { state } = useLoad<LibraryItem>(loader);
  if (state.status === "loading") return <p className="muted">Loading…</p>;
  if (state.status === "error") return <ErrorNotice error={state.error} />;
  const m = state.data;
  return (
    <section>
      <p>
        <Link to={`/courses/${encodeURIComponent(courseId)}/materials`}>← Back to materials</Link>
      </p>
      <ModuleHeader title={m.title} meta={m.source_kind === "third_party" ? "Third-party source" : "Instructor material"} />
      <PdfViewer id={m.id} title={m.title} />
    </section>
  );
}
