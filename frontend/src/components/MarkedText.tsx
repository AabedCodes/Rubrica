import { markInvisible, type Segment } from "../invisible";

/** One segment as React nodes: text stays text, invisible characters and blank runs become visible markers. */
export function SegmentView({ seg }: { seg: Segment }) {
  if (seg.kind === "text") return <>{seg.text}</>;
  if (seg.kind === "blank") {
    return (
      <mark className="invisible-mark" aria-label={`${seg.lines} blank lines collapsed`}>
        ⟦{seg.lines} blank lines⟧
      </mark>
    );
  }
  return (
    <mark className="invisible-mark" title={seg.name} aria-label={`${seg.name} (${seg.code})`}>
      ⟦{seg.code}⟧
    </mark>
  );
}

/**
 * A short student- or model-supplied string (a quote, a cited URL, a claim)
 * with every invisible character shown as a marker (E's #17 review): a U+202E
 * inside a URL could otherwise make it display as a different domain.
 */
export function MarkedText({ text }: { text: string }) {
  return (
    <>
      {markInvisible(text).map((seg, i) => (
        <SegmentView key={i} seg={seg} />
      ))}
    </>
  );
}
