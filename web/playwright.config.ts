import { defineConfig } from '@playwright/test'
export default defineConfig({
  testDir: 'tests',
  workers: 1,
  timeout: 30000,
  use: {
    // Pin the reviewed fixture even if an earlier-numbered grant joins the local library.
    storageState: {
      cookies: [],
      origins: [
        {
          origin: 'http://127.0.0.1:8153',
          localStorage: [{ name: 'lastEdition', value: 'US12500000B2' }],
        },
      ],
    },
    channel: 'chrome',
    baseURL: 'http://127.0.0.1:8153',
    viewport: { width: 1440, height: 900 },
  },
  webServer: {
    command:
      'cd .. && PATENT_READER_OFFLINE=1 PATENT_READER_CACHE=runs/m3-pair .venv/bin/python -m uvicorn patent_reader.api:create_app --factory --host 127.0.0.1 --port 8153 --no-access-log',
    url: 'http://127.0.0.1:8153',
    timeout: 10000,
  },
})
