import { defineConfig, devices } from "@playwright/test";
// E2E_BASE_URL runs the suite against an already-running stack (no servers started).
const external = process.env.E2E_BASE_URL;
export default defineConfig({
  testDir: "./tests",
  fullyParallel: false,
  workers: 1,
  use: {
    baseURL: external || "http://127.0.0.1:3000",
    trace: "retain-on-failure",
  },
  projects: [
    {
      name: "chromium",
      use: {
        ...devices["Desktop Chrome"],
        viewport: { width: 1440, height: 1000 },
      },
    },
  ],
  webServer: external
    ? undefined
    : [
        {
          command:
            "../backend/.venv/bin/python -m uvicorn app.main:app --app-dir ../backend --port 8000",
          url: "http://127.0.0.1:8000/api/health",
          reuseExistingServer: true,
        },
        {
          command: "npm run dev",
          url: "http://127.0.0.1:3000",
          reuseExistingServer: true,
          timeout: 120000,
        },
      ],
});
