import { defineConfig } from '@playwright/test'
const baseURL = 'http://127.0.0.1:18682'
export default defineConfig({
  testDir: 'tests',
  testMatch: ['epo.offline.ts'],
  workers: 1,
  timeout: 45_000,
  expect: { timeout: 10_000 },
  use: { channel: 'chrome', baseURL, viewport: { width: 1440, height: 900 } },
  webServer: {
    command: 'cd .. && .venv/bin/python epo_preview.py "$EP"',
    url: baseURL + '/v1/library',
    timeout: 90_000,
  },
})
