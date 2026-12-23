import { defineConfig } from '@playwright/test'

// Opt-in. Uses only the local EP application, which may contact the EPO.
const baseURL = 'http://127.0.0.1:18683'
export default defineConfig({
  testDir: 'tests',
  testMatch: ['epo.live.ts'],
  workers: 1,
  timeout: 90_000,
  expect: { timeout: 30_000 },
  use: { channel: 'chrome', baseURL, viewport: { width: 1440, height: 900 } },
  webServer: {
    command: 'cd .. && .venv/bin/python epo_live.py',
    url: baseURL + '/v1/library',
  },
})
