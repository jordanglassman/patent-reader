import { defineConfig } from '@playwright/test'

// Explicit opt-in. The loopback reader can contact the EPO and Google Patents.
const baseURL = 'http://127.0.0.1:18684'
export default defineConfig({
  testDir: 'tests',
  testMatch: ['wo.live.ts'],
  workers: 1,
  timeout: 90_000,
  expect: { timeout: 35_000 },
  use: { channel: 'chrome', baseURL, viewport: { width: 1440, height: 900 } },
  webServer: {
    command: 'cd .. && .venv/bin/python wo_live.py',
    url: baseURL + '/v1/library',
  },
})
