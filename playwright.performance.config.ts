import path from 'node:path'
import { defineConfig, devices } from '@playwright/test'

const performanceDataRoot = path.resolve(`.performance-data-${process.pid}`)
process.env.ARCADV_E2E_DATA_ROOT = performanceDataRoot

export default defineConfig({
  testDir: './tests/performance',
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 90_000,
  reporter: 'list',
  outputDir: 'test-results/performance',
  globalTeardown: './tests/e2e/global-teardown.ts',
  use: {
    baseURL: 'http://127.0.0.1:5173',
    viewport: { width: 1440, height: 900 },
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
  webServer: [
    {
      command: `python tests/performance/prepare_large_project.py --data-root "${performanceDataRoot}" && python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000`,
      url: 'http://127.0.0.1:8000/api/health',
      env: { ARCADV_DATA_ROOT: performanceDataRoot },
      reuseExistingServer: false,
      timeout: 120_000,
    },
    {
      command: 'npm --prefix frontend run dev -- --host 127.0.0.1',
      url: 'http://127.0.0.1:5173',
      reuseExistingServer: false,
      timeout: 120_000,
    },
  ],
})
