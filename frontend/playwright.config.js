import { defineConfig, devices } from "@playwright/test"
import path from "node:path"

const rel = process.platform === "win32" ? "../backend/venv/Scripts/python.exe" : "../backend/venv/bin/python"
const PY = `"${process.env.E2E_PYTHON || path.resolve(rel)}"`

// Everything runs locally: in-memory database, fake Groq. No real keys needed.
export default defineConfig({
  testDir: "./e2e",
  timeout: 60_000,
  expect: { timeout: 15_000 },
  workers: 1,
  retries: process.env.CI ? 1 : 0,
  reporter: [["list"]],
  use: { baseURL: "http://127.0.0.1:5174", trace: "retain-on-failure", ...devices["Desktop Chrome"], channel: process.env.E2E_CHANNEL || undefined },
  projects: [
    { name: "desktop", use: { viewport: { width: 1440, height: 900 } } },
    { name: "mobile", use: { viewport: { width: 390, height: 844 }, hasTouch: true } },
  ],
  webServer: [
    { command: `${PY} e2e/fake_groq.py 5056`, url: "http://127.0.0.1:5056", reuseExistingServer: !process.env.CI, timeout: 30_000 },
    {
      command: `${PY} app.py`,
      cwd: "../backend",
      stdout: "ignore",
      url: "http://127.0.0.1:5001/",
      reuseExistingServer: !process.env.CI,
      timeout: 60_000,
      env: {
        MONGO_URI: "mock", GROQ_API_KEY: "fake", JWT_SECRET: "e2e-secret-e2e-secret-e2e-secret", PORT: "5001",
        GROQ_BASE_URL: "http://127.0.0.1:5056", CORS_ORIGINS: "http://127.0.0.1:5174", FRONTEND_URL: "http://127.0.0.1:5174",
        RATE_LIMIT_ENABLED: "0", FLASK_DEBUG: "0",
      },
    },
    {
      command: "npx vite --host 127.0.0.1 --port 5174 --strictPort",
      url: "http://127.0.0.1:5174",
      reuseExistingServer: !process.env.CI,
      timeout: 60_000,
      env: { VITE_API_BASE_URL: "http://127.0.0.1:5001" },
    },
  ],
})
