import { defineConfig, devices } from "@playwright/test";

// Production browser coverage owns its own config because every spec starts a
// real Python server (the local `ch ui` console or the control-plane Remote UI)
// instead of the static prototype server. There is no webServer block here.
export default defineConfig({
  testDir: "./production",
  outputDir: "./test-results/production",
  fullyParallel: false,
  workers: 1,
  forbidOnly: Boolean(process.env.CI),
  retries: process.env.CI ? 1 : 0,
  timeout: 60_000,
  reporter: process.env.CI
    ? [["github"], ["html", { open: "never", outputFolder: "playwright-report/production" }]]
    : [["list"], ["html", { open: "never", outputFolder: "playwright-report/production" }]],
  expect: {
    timeout: 10_000
  },
  use: {
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
    ignoreHTTPSErrors: true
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
