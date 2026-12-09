import { useLayoutEffect, useRef, type ReactNode } from "react";

const LINE_INTERVAL_MS = 55;
const MAX_REVEAL_MS = 1350;

/** Reveal rendered lines without splitting Markdown syntax or reparsing the reply. */
export function ReplyReveal({ children }: { children: ReactNode }) {
  const viewport = useRef<HTMLDivElement>(null);

  useLayoutEffect(() => {
    const frame = viewport.current;
    if (!frame?.clientWidth || !frame.animate) return;
    const motion = window.matchMedia("(prefers-reduced-motion: reduce)");
    if (motion.matches) return;
    const body = frame.querySelector(".chat-answer");
    if (!body) return;

    const top = frame.getBoundingClientRect().top;
    const fullHeight = frame.scrollHeight;
    const walker = document.createTreeWalker(body, NodeFilter.SHOW_TEXT);
    const range = document.createRange();
    const bottoms: number[] = [];
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      if (!node.textContent?.trim()) continue;
      range.selectNodeContents(node);
      for (const rect of range.getClientRects()) {
        if (rect.width) bottoms.push(Math.ceil(rect.bottom - top) + 3);
      }
    }
    // Inline runs on one baseline can have slightly different font metrics.
    const lines: number[] = [];
    let previous = -Infinity;
    for (const bottom of bottoms.sort((a, b) => a - b)) {
      if (bottom - previous > 4) lines.push(bottom);
      else lines[lines.length - 1] = bottom;
      previous = bottom;
    }
    if (lines.length < 2) return;

    const stride = Math.ceil((lines.length * LINE_INTERVAL_MS) / MAX_REVEAL_MS);
    const heights = [...lines.filter((_, i) => i % stride === 0), fullHeight];
    frame.dataset.revealing = "";
    const animation = frame.animate(
      heights.map((height) => ({ height: `${Math.min(height, fullHeight)}px`, easing: "step-end" })),
      { duration: Math.min(MAX_REVEAL_MS, (heights.length - 1) * LINE_INTERVAL_MS) },
    );
    const complete = () => {
      delete frame.dataset.revealing;
      animation.cancel();
      frame.removeEventListener("focusin", complete);
      window.removeEventListener("resize", complete);
      motion.removeEventListener("change", complete);
    };
    animation.onfinish = complete;
    frame.addEventListener("focusin", complete);
    window.addEventListener("resize", complete);
    motion.addEventListener("change", complete);
    return complete;
  }, []);

  return <div className="chat-reply-reveal" ref={viewport}>{children}</div>;
}
