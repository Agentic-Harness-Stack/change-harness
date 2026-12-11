import { defineConfig, devices } from "@playwright/test";

const baseURL = process.env.UI_PROTOTYPE_URL ?? "http://127.0.0.1:4173";

export default defineConfig({
  testDir: "./specs",
  outputDir: "./test-results/prototype",
  fullyParallel: true,
  forbidOnly: Boolean(process.env.CI),
  retries: process.env.CI ? 2 : 0,
  workers: process.env.CI ? 1 : undefined,
  reporter: process.env.CI
    ? [["github"], ["html", { open: "never", outputFolder: "playwright-report/prototype" }]]
    : [["list"], ["html", { open: "never", outputFolder: "playwright-report/prototype" }]],
  expect: {
    timeout: 5_000
  },
  use: {
    baseURL,
    trace: "retain-on-failure",
    screenshot: "only-on-failure"
  },
  projects: [
    {
      name: "chromium",
      use: {
        ...devices["Desktop Chrome"],
        channel: "chromium",
        viewport: { width: 1440, height: 1024 }
      }
    }
  ],
  webServer: {
    command: "node fixtures/static-server.mjs",
    url: baseURL,
    reuseExistingServer: !process.env.CI,
    timeout: 30_000
  }
});
