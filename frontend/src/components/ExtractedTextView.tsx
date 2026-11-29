import { countBlankRuns, countInvisible, markForReview } from "../invisible";
import { SegmentView } from "./MarkedText";

/**
 * Exactly the text the AI grader read (A5, C36). Monospace, whitespace kept,
 * and every invisible character replaced by a visible marker, so hidden
 * instructions (white-on-white text, zero-width or bidi characters) show up.
 * Rendered as React text nodes only: nothing in it is ever treated as HTML.
 */
export function ExtractedTextView({ text }: { text: string }) {
  const hidden = countInvisible(text);
  const blankRuns = countBlankRuns(text);
  return (
    <section aria-label="Text the grader read" className="extracted">
      <p className="note">
        This is the text the AI grader read, including any text that was hidden in the original file.
        {hidden > 0 && (
          <strong>
            {" "}
            {hidden} invisible character{hidden === 1 ? " is" : "s are"} marked like ⟦U+200B⟧.
          </strong>
        )}
        {blankRuns > 0 && (
          <strong>
            {" "}
            {blankRuns} long run{blankRuns === 1 ? "" : "s"} of blank lines {blankRuns === 1 ? "is" : "are"} collapsed: read past
            the ⟦… blank lines⟧ marker{blankRuns === 1 ? "" : "s"}.
          </strong>
        )}
      </p>
      <pre className="extracted-text">
        {markForReview(text).map((seg, i) => (
          <SegmentView key={i} seg={seg} />
        ))}
      </pre>
    </section>
  );
}
