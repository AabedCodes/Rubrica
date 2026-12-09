/**
 * Renders model-written text (feedback, chat replies, rationales) safely (A3, C07).
 *
 * The text may carry instructions injected into the model. Three independent
 * layers keep it from turning into HTML in the browser; this is the browser one:
 *   1. D's server-side sink strips images and raw HTML.
 *   2. E's CSP blocks remote images and inline scripts (01-interfaces.md §10).
 *   3. This component never creates HTML from model text:
 *      - raw HTML is dropped, not parsed (`skipHtml`)              -> T-10
 *      - images become plain text; no <img>, so no request         -> T-09
 *      - links survive only as http(s) to an allowed host          -> T-09, T-10
 *      - everything outside a short element allow-list is reduced to its text
 *
 * Every model-written string in the app goes through this component or is
 * shown as plain text. Never use dangerouslySetInnerHTML (ESLint fails on it).
 */
import type { Element, Root } from "hast";
import ReactMarkdown, { type Components, type UrlTransform } from "react-markdown";

/** Elements Markdown may produce. Anything else is unwrapped to its text. */
export const ALLOWED_ELEMENTS: readonly string[] = [
  "p", "br", "hr", "em", "strong", "code", "pre", "blockquote",
  "ul", "ol", "li", "h1", "h2", "h3", "h4", "h5", "h6",
  "a",
  "img", // kept only so the `img` override below can replace it with text
];

const SAFE_PROTOCOLS = new Set(["http:", "https:"]);
const REVEAL_ELEMENTS = new Set(["br", "hr", "img"]);

/** Wrap parsed words for chat playback. Raw Markdown never becomes visible mid-reply. */
function markReplyParts(wordsPerPart: number) {
  function visit(parent: Root | Element) {
    for (let index = parent.children.length - 1; index >= 0; index--) {
      const child = parent.children[index];
      if (child?.type === "element") {
        if (REVEAL_ELEMENTS.has(child.tagName)) child.properties.dataChatPart = "";
        visit(child);
      } else if (child?.type === "text" && child.value.trim()) {
        const words = child.value.match(/\s*\S+\s*/gu) ?? [];
        const parts: Element[] = [];
        for (let offset = 0; offset < words.length; offset += wordsPerPart) {
          parts.push({
            type: "element",
            tagName: "span",
            properties: { dataChatPart: "" },
            children: [{ type: "text", value: words.slice(offset, offset + wordsPerPart).join("") }],
          });
        }
        parent.children.splice(index, 1, ...parts);
      }
    }
  }
  return visit;
}

function parseUrl(value: string): URL | null {
  try {
    return new URL(value, window.location.origin);
  } catch {
    return null;
  }
}

/** Blanks every URL that isn't http(s), before any element sees it. */
export const safeUrlTransform: UrlTransform = (url) => {
  const parsed = parseUrl(url);
  return parsed && SAFE_PROTOCOLS.has(parsed.protocol) ? url : "";
};

/** Returns the absolute URL if it is http(s) and its host is allowed, else null. */
export function allowedHref(href: string | undefined, allowedHosts: ReadonlySet<string>): string | null {
  if (!href) return null;
  const parsed = parseUrl(href);
  if (!parsed || !SAFE_PROTOCOLS.has(parsed.protocol)) return null;
  return allowedHosts.has(parsed.host) ? parsed.toString() : null;
}

export interface SafeMarkdownProps {
  text: string;
  markChatWords?: boolean;
  /**
   * Hosts whose links stay clickable. Defaults to our own host only.
   * TODO(A6): add course-approved hosts once there is a place to configure them.
   */
  allowedHosts?: readonly string[];
}

export function SafeMarkdown({ text, allowedHosts, markChatWords }: SafeMarkdownProps) {
  const hosts = new Set(allowedHosts ?? [window.location.host]);

  const components: Components = {
    img: ({ alt, node }) => (
      <span className="removed" data-chat-part={node?.properties.dataChatPart}>[image removed{alt ? `: ${alt}` : ""}]</span>
    ),
    a: ({ href, children }) => {
      const ok = allowedHref(href, hosts);
      return ok ? (
        <a href={ok} rel="noopener noreferrer nofollow" target="_blank">
          {children}
        </a>
      ) : (
        <span className="link-removed" title={href || undefined}>
          {children}
        </span>
      );
    },
  };

  return (
    <div className="safe-markdown">
      <ReactMarkdown
        skipHtml
        allowedElements={markChatWords ? [...ALLOWED_ELEMENTS, "span"] : ALLOWED_ELEMENTS}
        unwrapDisallowed
        urlTransform={safeUrlTransform}
        components={components}
        rehypePlugins={markChatWords ? [[markReplyParts, Math.max(1, Math.ceil(text.length / 2200))]] : undefined}
      >
        {text}
      </ReactMarkdown>
    </div>
  );
}
