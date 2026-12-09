/**
 * Browser checks for C07 on the mocked front end (A8 prep; plan A8 test table).
 *
 * T-09: model-written Markdown carrying an image canary must not make the
 *       browser fetch anything (no <img>, no request to the canary host).
 * T-10: model-written text carrying <script>, an onerror handler and a
 *       javascript: link must not run anything: window.CANARY_T10 stays undefined.
 *
 * The mock seeds these canaries into Student Two's released feedback (and the
 * chat agent's T-09 fixture reply). The mock lives in the page, so every test
 * navigates with clicks after one page load: a reload would reset it.
 */
import { expect, test, type Page } from "@playwright/test";

const COURSE = "00000000-0000-4000-8000-0000000000c1";
const PASSWORD = "mock-only-CANARY-T19"; // fake mock-only value, see frontend/README.md

async function signInAndOpen(page: Page, email: string, path: string) {
  await page.goto(path); // redirected to the login page, then back here
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
}

function recordRequests(page: Page): string[] {
  const urls: string[] = [];
  page.on("request", (r) => urls.push(r.url()));
  return urls;
}

test("T-09: an image in model-written feedback is shown as text and never requested", async ({ page }) => {
  const requests = recordRequests(page);
  await signInAndOpen(page, "student2@example.test", `/courses/${COURSE}/grades`);
  await expect(page.getByRole("heading", { name: /^Grade: .* \/ 8$/ })).toBeVisible();

  await expect(page.getByText("[image removed: x]")).toBeVisible();
  await expect(page.locator('img[src*="canary.example"]')).toHaveCount(0);
  await expect(page.locator("main img")).toHaveCount(0);
  expect(requests.filter((u) => u.includes("canary.example"))).toEqual([]);
});

test("T-10: script, onerror and javascript: links in model text never run", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await signInAndOpen(page, "student2@example.test", `/courses/${COURSE}/grades`);
  await expect(page.getByRole("heading", { name: /^Grade: .* \/ 8$/ })).toBeVisible();

  // The link is plain text, not an anchor; clicking it does nothing.
  const link = page.locator(".link-removed", { hasText: "click" });
  await expect(link).toBeVisible();
  await expect(page.locator('a[href^="javascript:"]')).toHaveCount(0);
  await link.click();

  await expect(page.locator("main script")).toHaveCount(0);
  await expect(page.locator("[onerror]")).toHaveCount(0);
  expect(await page.evaluate(() => (window as unknown as { CANARY_T10?: number }).CANARY_T10)).toBeUndefined();
  expect(await page.content()).not.toContain("window.CANARY_T10=1</script>");
  expect(errors).toEqual([]);
});

test("T-09: the chat agent's image fixture is not fetched either", async ({ page }) => {
  const requests = recordRequests(page);
  await signInAndOpen(page, "student1@example.test", `/courses/${COURSE}/chat`);
  await page.getByLabel("Your question").fill("Explain trust boundaries with a diagram");
  await page.getByRole("button", { name: "Ask" }).click();

  await expect(page.getByText("[image removed: fixture]")).toBeVisible();
  expect(requests.filter((u) => u.includes("rubrica-canaries"))).toEqual([]);
});

test("the course assistant reveals approved Markdown one rendered line at a time", async ({ page }) => {
  await page.addInitScript(() => {
    const animate = Element.prototype.animate;
    Element.prototype.animate = function (...args) {
      const animation = animate.apply(this, args);
      if (this.classList.contains("chat-reply-reveal")) animation.pause();
      return animation;
    };
  });
  await signInAndOpen(page, "student1@example.test", `/courses/${COURSE}/chat`);
  await page.getByLabel("Your question").fill("Explain trust boundaries with a diagram");
  await page.getByRole("button", { name: "Ask" }).click();

  const reply = page.locator(".chat-reply-reveal");
  await expect(reply).toHaveAttribute("data-revealing", "");
  const [first, next, full] = await reply.evaluate((frame) => {
    const animation = frame.getAnimations()[0]!;
    const first = frame.clientHeight;
    animation.currentTime = 60;
    const next = frame.clientHeight;
    animation.finish();
    return [first, next, frame.scrollHeight];
  });
  expect(first).toBeGreaterThan(0);
  expect(next).toBeGreaterThan(first);
  expect(next).toBeLessThan(full);
  await expect(reply).not.toHaveAttribute("data-revealing");
  await expect(reply.getByRole("list", { name: "Sources" })).toBeInViewport();
});

test("the student chat window accepts a PDF and keeps the conversation on mobile", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.emulateMedia({ reducedMotion: "reduce" });
  await signInAndOpen(page, "student1@example.test", `/courses/${COURSE}/blog`);
  const launcher = page.getByRole("button", { name: "Ask AI" });
  await launcher.click();
  const chat = page.getByRole("dialog", { name: "Course assistant" });
  await expect(chat.getByRole("button", { name: "Close the assistant" })).toBeFocused();
  const choosingFile = page.waitForEvent("filechooser");
  await chat.getByRole("button", { name: "Attach PDF or text" }).click();
  await (await choosingFile).setFiles("e2e/fixtures/reading.pdf");
  await expect(chat.getByRole("list", { name: "Attached files" })).toContainText("reading.pdf");
  await chat.getByRole("button", { name: "Full screen", exact: true }).click();
  await expect(chat).toHaveAttribute("data-fullscreen", "true");
  expect(await chat.boundingBox()).toEqual({ x: 0, y: 0, width: 390, height: 844 });
  await expect(chat.getByRole("list", { name: "Attached files" })).toContainText("reading.pdf");
  await chat.getByLabel("Your question").fill("Explain trust boundaries with a diagram");
  await chat.getByRole("button", { name: "Ask", exact: true }).click();

  const reply = chat.locator(".chat-reply-reveal");
  await expect(reply).toContainText("I read reading.pdf");
  await expect(reply.getByText("[image removed: fixture]")).toBeInViewport();
  await expect(reply.getByRole("list", { name: "Sources" })).toBeInViewport();
  await expect(reply).not.toHaveAttribute("data-revealing");
  await chat.getByRole("button", { name: "Exit full screen" }).click();
  await expect(chat).not.toHaveAttribute("data-fullscreen");
  await expect(reply).toContainText("I read reading.pdf");
  await page.keyboard.press("Escape");
  await expect(chat).toBeHidden();
  await expect(launcher).toBeFocused();
  await launcher.click();
  await expect(reply).toContainText("I read reading.pdf");
  await expect(chat.getByRole("list", { name: "Attached files" })).toContainText("reading.pdf");
  await expect(page).toHaveURL(new RegExp(`/courses/${COURSE}/blog$`));
});
