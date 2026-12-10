import { useLayoutEffect, useRef, type ReactNode } from "react";
import { SafeMarkdown } from "../../components/SafeMarkdown";

const FIRST_PARTS = 2;
const PART_INTERVAL_MS = 36;
const MAX_REVEAL_MS = 2700;

/** Show small groups of words from the checked reply while keeping its Markdown intact. */
export function ReplyReveal({ text, children }: { text: string; children?: ReactNode }) {
  const viewport = useRef<HTMLDivElement>(null);

  useLayoutEffect(() => {
    const frame = viewport.current;
    if (!frame?.clientWidth) return;
    const motion = window.matchMedia("(prefers-reduced-motion: reduce)");
    if (motion.matches) return;
    const parts = [...frame.querySelectorAll<HTMLElement>("[data-chat-part]")];
    const remaining = parts.length - FIRST_PARTS;
    if (remaining <= 0) return;

    let shown = FIRST_PARTS;
    let animation = 0;
    let caret: HTMLElement | undefined;
    frame.dataset.revealing = "";
    for (const part of parts.slice(shown)) part.hidden = true;

    const moveCaret = () => {
      caret?.removeAttribute("data-chat-caret");
      caret = parts[shown - 1];
      if (caret?.tagName === "SPAN") caret.dataset.chatCaret = "";
    };
    const complete = () => {
      window.cancelAnimationFrame(animation);
      for (const part of parts.slice(shown)) part.hidden = false;
      caret?.removeAttribute("data-chat-caret");
      frame.removeAttribute("data-revealing");
      frame.removeEventListener("focusin", complete);
      motion.removeEventListener("change", complete);
    };

    moveCaret();
    frame.addEventListener("focusin", complete);
    motion.addEventListener("change", complete);
    const started = performance.now();
    const duration = Math.min(MAX_REVEAL_MS, remaining * PART_INTERVAL_MS);
    const tick = (now: number) => {
      const progress = Math.max(0, (now - started) / duration);
      if (progress >= 1) {
        complete();
        return;
      }
      const next = FIRST_PARTS + Math.floor(progress * remaining);
      if (next > shown) {
        for (const part of parts.slice(shown, next)) part.hidden = false;
        shown = next;
        moveCaret();
      }
      animation = window.requestAnimationFrame(tick);
    };
    animation = window.requestAnimationFrame(tick);
    return complete;
  }, [text]);

  return (
    <div className="chat-reply-reveal" ref={viewport}>
      <div className="chat-answer"><SafeMarkdown text={text} markChatWords /></div>
      {children}
    </div>
  );
}
