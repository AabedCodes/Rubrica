/**
 * Browser-layer verification for T-09 and T-10 (A8; plan A8 test table).
 *
 * Runs the PRODUCTION build under `vite preview`, which sends the exact §10
 * security headers (SECURITY_HEADERS in vite.config.ts), and stubs /api in
 * the browser with responses that carry the canaries. That bypasses D's server
 * filter so the browser layer (SafeMarkdown + CSP) is tested alone, as the
 * plan asks. Driven from pytest by tests/verification/test_T09_*.py and
 * test_T10_*.py, which record the results in B's verification report.
 *
 * Needs a Playwright browser once per machine: `npx playwright install chromium`.
 */
import { defineConfig, devices } from "@playwright/test";

const PORT = 4173; // vite preview (production build + §10 headers)

export default defineConfig({
  testDir: "./e2e-verification",
  fullyParallel: false,
  forbidOnly: true,
  retries: 0,
  reporter: [["list"]],
  use: { baseURL: `http://127.0.0.1:${PORT}`, trace: "off" },
  webServer: {
    command: "npm run build && npx vite preview",
    url: `http://127.0.0.1:${PORT}`,
    reuseExistingServer: false,
    timeout: 120_000,
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
});
