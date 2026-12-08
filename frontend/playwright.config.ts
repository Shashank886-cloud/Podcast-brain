import { defineConfig } from '@playwright/test'

export default defineConfig({
  testDir: './e2e',
  timeout: 90_000,
  workers: 1,
  fullyParallel: false,
  // Older tests look at Expert mode; simple_mode.spec.ts clears this to test Simple mode.
  use: { storageState: 'e2e/expert.state.json', baseURL: process.env.PW_BASE || 'http://127.0.0.1:8766', viewport: { width: 1280, height: 860 }, channel: process.env.PW_CHANNEL || 'chrome' },
  webServer: { command: '../scripts/serve_scratch.sh 8766', url: 'http://127.0.0.1:8766/api/health', timeout: 120_000, reuseExistingServer: false },
})
