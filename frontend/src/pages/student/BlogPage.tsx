import { useCallback, useEffect, useId, useRef, useState, type ReactNode } from "react";
import { useParams } from "react-router";
import { useAuth } from "../../auth/AuthContext";
import { ErrorNotice } from "../../components/ErrorNotice";
import { SafeMarkdown } from "../../components/SafeMarkdown";
import { UserAvatar } from "../../components/UserAvatar";
import { studentRoutes } from "../../endpoints";
import { useLoad } from "../../hooks/useLoad";
import type { Author } from "../../types/student";

/** Who wrote it, in words (plan A6): student comments are visibly marked as such (TB-5). */
export function authorLabel(a: Author, kind: "post" | "comment"): string {
  if (kind === "post") return "Instructor blog post";
  return a.role === "student" ? "Comment by a student" : "Comment by the instructor";
}

/**
 * Course blog (A6, D7). Blog text is untrusted: it is rendered only through
 * SafeMarkdown, and students' comments are labelled as written by students.
 */
export function BlogPage() {
  const { courseId = "" } = useParams();
  const { api, state: auth } = useAuth();
  const instructor = auth.status === "signed_in" && auth.me.role === "instructor";
  const loader = useCallback(() => studentRoutes(api).blogPosts(courseId), [api, courseId]);
  const { state, reload } = useLoad(loader);
  const [composing, setComposing] = useState(false);
  const [newPost, setNewPost] = useState("");
  const [publishing, setPublishing] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const composerId = useId();
  const postField = useRef<HTMLTextAreaElement>(null);
  const newPostButton = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (composing) postField.current?.focus();
  }, [composing]);

  const act = async (request: () => Promise<unknown>) => {
    setError(null);
    try {
      await request();
      reload();
      return true;
    } catch (err: unknown) {
      setError(err);
      return false;
    }
  };

  return (
    <section className="course-blog">
      <header className="board-heading">
        <h1>Course blog</h1>
        {instructor && (
          <button
            className="board-button board-secondary"
            type="button"
            ref={newPostButton}
            aria-expanded={composing}
            aria-controls={composerId}
            onClick={() => setComposing((open) => !open)}
          >
            {composing ? "Close editor" : "New post"}
          </button>
        )}
      </header>
      {error !== null && <ErrorNotice error={error} />}
      {instructor && (
        <form
          id={composerId}
          className="board-new-post board-composer"
          hidden={!composing}
          aria-label="New post"
          onSubmit={async (event) => {
            event.preventDefault();
            const text = newPost.trim();
            if (!text || publishing) return;
            setPublishing(true);
            const saved = await act(() => studentRoutes(api).createPost(courseId, text));
            setPublishing(false);
            if (saved) {
              setNewPost("");
              setComposing(false);
              newPostButton.current?.focus();
            }
          }}
        >
          <label>
            Post (Markdown)
            <textarea ref={postField} rows={4} value={newPost} readOnly={publishing} onChange={(e) => setNewPost(e.target.value)} />
          </label>
          <button className="board-button board-primary" type="submit" disabled={publishing || !newPost.trim()}>
            {publishing ? "Publishing…" : "Publish post"}
          </button>
        </form>
      )}
      {state.status === "loading" && <p className="muted">Loading…</p>}
      {state.status === "error" && <ErrorNotice error={state.error} />}
      {state.status === "ok" && state.data.length === 0 && <p className="module-empty">No posts yet.</p>}
      {state.status === "ok" &&
        state.data.map((post) => (
          <article key={post.id} className="blog-thread" aria-label={`Post by ${post.author.display_name}`}>
            <div className="blog-message blog-original">
              <PostMeta author={post.author} createdAt={post.created_at} kind="post" action={instructor && (
                <button className="board-button board-moderate" type="button" aria-label="Delete post" onClick={() => void act(() => studentRoutes(api).deletePost(post.id))}>
                  Delete<span className="board-moderation-subject"> post</span>
                </button>
              )} />
              <div className="blog-message-text"><SafeMarkdown text={post.body} /></div>
            </div>
            {post.comments.length > 0 && (
              <div className="blog-replies">
                <h2>{post.comments.length} {post.comments.length === 1 ? "reply" : "replies"}</h2>
                <ul className="blog-reply-list" role="list" aria-label="Replies">
                  {post.comments.map((comment) => (
                    <li className="blog-message" key={comment.id} aria-label={`Comment by ${comment.author.display_name}`}>
                      <PostMeta author={comment.author} createdAt={comment.created_at} kind="comment" action={instructor && (
                        <button className="board-button board-moderate" type="button" aria-label="Delete comment" onClick={() => void act(() => studentRoutes(api).deleteComment(comment.id))}>
                          Delete<span className="board-moderation-subject"> comment</span>
                        </button>
                      )} />
                      <div className="blog-message-text"><SafeMarkdown text={comment.body} /></div>
                    </li>
                  ))}
                </ul>
              </div>
            )}
            <CommentForm onSubmit={(body) => act(() => studentRoutes(api).comment(post.id, body))} />
          </article>
        ))}
    </section>
  );
}

function PostMeta({ author, createdAt, kind, action }: { author: Author; createdAt: string; kind: "post" | "comment"; action?: ReactNode }) {
  const date = new Date(createdAt);
  const timestamp = Number.isNaN(date.getTime()) ? createdAt : date.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
  return (
    <header className="blog-author">
      <UserAvatar name={author.display_name} />
      <div className="blog-author-details">
        <strong>{author.display_name}</strong>
        <div className="blog-meta">
          <span className="blog-role">{authorLabel(author, kind)}</span>
          <time dateTime={createdAt}>{timestamp}</time>
        </div>
      </div>
      {action}
    </header>
  );
}

function CommentForm({ onSubmit }: { onSubmit: (body: string) => Promise<boolean> }) {
  const [body, setBody] = useState("");
  const [posting, setPosting] = useState(false);
  return (
    <form
      className="board-composer blog-composer"
      aria-label="Add a comment"
      onSubmit={async (event) => {
        event.preventDefault();
        const text = body.trim();
        if (!text || posting) return;
        setPosting(true);
        if (await onSubmit(text)) setBody("");
        setPosting(false);
      }}
    >
      <label>
        Your comment
        <textarea rows={2} maxLength={2000} value={body} readOnly={posting} onChange={(e) => setBody(e.target.value)} />
      </label>
      <button className="board-button board-primary" type="submit" disabled={posting || !body.trim()}>
        {posting ? "Posting…" : "Comment"}
      </button>
    </form>
  );
}
