import { defineConfig, devices } from "@playwright/test";

// Firefox/WebKit production smoke gate. Kept separate from the required
// Chromium production suite so a browser-engine issue is visible without
// widening the merge-blocking set.
export default defineConfig({
  testDir: "./production",
  outputDir: "./test-results/cross-browser",
  fullyParallel: false,
  workers: 1,
  forbidOnly: Boolean(process.env.CI),
  retries: process.env.CI ? 1 : 0,
  timeout: 60_000,
  reporter: process.env.CI
    ? [["github"], ["html", { open: "never", outputFolder: "playwright-report/cross-browser" }]]
    : [["list"], ["html", { open: "never", outputFolder: "playwright-report/cross-browser" }]],
  expect: {
    timeout: 10_000
  },
  use: {
    trace: "retain-on-failure",
    screenshot: "only-on-failure"
  },
  projects: [
    {
      name: "firefox",
      use: {
        ...devices["Desktop Firefox"],
        viewport: { width: 1440, height: 1024 }
      }
    },
    {
      name: "webkit",
      use: {
        ...devices["Desktop Safari"],
        viewport: { width: 1440, height: 1024 }
      }
    }
  ]
});
