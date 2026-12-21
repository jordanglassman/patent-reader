import { defineConfig } from '@playwright/test'

// Opt in explicitly. The saved XML and PDF evidence must remain outside Git.
const baseURL = 'http://127.0.0.1:18681'
export default defineConfig({
  testDir: 'tests',
  testMatch: ['redbook.offline.ts', 'tooltips.spec.ts'],
  workers: 1,
  expect: { timeout: 25_000 },
  timeout: 60_000,
  use: { channel: 'chrome', baseURL, viewport: { width: 1440, height: 900 } },
  webServer: {
    command: 'cd .. && .venv/bin/python redbook_replay.py --serve' + (process.env.LEVEL_2E ? ' --level-2e' : ''),
    url: baseURL + '/v1/library',
    timeout: 210_000,
  },
})
