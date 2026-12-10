/** Material PDF viewer: full screen toggles on the whole viewer and follows the browser's state. */
import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { PdfViewer } from "./MaterialsPages";

function stubFullscreen() {
  let current: Element | null = null;
  Object.defineProperty(document, "fullscreenEnabled", { configurable: true, value: true });
  Object.defineProperty(document, "fullscreenElement", { configurable: true, get: () => current });
  const request = vi.fn(function (this: Element) {
    current = (this as Element | undefined) ?? null;
    document.dispatchEvent(new Event("fullscreenchange"));
    return Promise.resolve();
  });
  const exit = vi.fn(() => {
    current = null;
    document.dispatchEvent(new Event("fullscreenchange"));
    return Promise.resolve();
  });
  Object.defineProperty(HTMLElement.prototype, "requestFullscreen", { configurable: true, value: request });
  Object.defineProperty(document, "exitFullscreen", { configurable: true, value: exit });
  return { request, exit, leaveWithEsc: () => act(() => void exit()) };
}

afterEach(() => {
  for (const key of ["fullscreenEnabled", "fullscreenElement", "exitFullscreen"]) Reflect.deleteProperty(document, key);
  Reflect.deleteProperty(HTMLElement.prototype, "requestFullscreen");
});

describe("PDF viewer full screen", () => {
  it("puts the whole viewer in full screen and offers the way back out", async () => {
    const { request, exit, leaveWithEsc } = stubFullscreen();
    const user = userEvent.setup();
    const { container } = render(<PdfViewer id="m1" title="Week 1 slides" />);

    await user.click(screen.getByRole("button", { name: "Full screen" }));
    expect(request.mock.contexts[0]).toBe(container.querySelector(".pdf-viewer"));
    const exitButton = screen.getByRole("button", { name: "Exit full screen" });
    expect(exitButton.getAttribute("aria-pressed")).toBe("true");

    await user.click(exitButton);
    expect(exit).toHaveBeenCalledTimes(1);
    expect(screen.getByRole("button", { name: "Full screen" })).toBeTruthy();

    // Leaving with Esc (the browser's own exit) also resets the button.
    await user.click(screen.getByRole("button", { name: "Full screen" }));
    leaveWithEsc();
    expect(screen.getByRole("button", { name: "Full screen" }).getAttribute("aria-pressed")).toBe("false");
  });

  it("hides the button where the browser can't go full screen", () => {
    render(<PdfViewer id="m1" title="Week 1 slides" />);
    expect(screen.queryByRole("button", { name: "Full screen" })).toBeNull();
    expect(screen.getByRole("link", { name: "Download" })).toBeTruthy();
  });
});
