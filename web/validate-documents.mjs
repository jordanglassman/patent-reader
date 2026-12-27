// Offline rendering checks. Fulfill every request from the isolated replay.
// No server, login, mail, provider calls, or production browser profile.
import { chromium } from 'playwright'
import { readFileSync, renameSync, writeFileSync, existsSync } from 'node:fs'
import { resolve, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { createHash } from 'node:crypto'
import assert from 'node:assert/strict'

const dist = fileURLToPath(new URL('./dist/', import.meta.url))
const origin = 'http://127.0.0.1:8189'
const hash = (data) => createHash('sha256').update(data).digest('hex')
const read = (path) => JSON.parse(readFileSync(path))
const run = resolve(process.argv[2])
const summary = read(join(run, 'summary.json'))
const queue = read(join(run, 'queue.json'))
assert.equal(summary.pending.length, 0, 'Finish backend replay first')
assert.equal(Object.keys(queue).length, Object.keys(summary.results).length)
// Independently reviewed printed column 1 line 20, also used in tests/folio.spec.ts.
const excerpts = {
  US12500000B2: 'using artificial intelligence in predicting patient outcome to',
  US12600000B2: 'area for setting up the stacked workpieces',
  US8326735B2: 'An exotic product could have one or more',
  US8429346B1: 'managing data in a storage environment',
  US8734792B2: 'anti-CD22 monoclonal antibodies',
}

async function check(browser, edition, record) {
  const result = {
    edition,
    revision: record.revision,
    status: 'failed',
    stage: 'inputs',
  }
  const folder = join(run, 'render', edition)
  const context = await browser.newContext({
    serviceWorkers: 'block',
    viewport: { width: 1650, height: 900 },
  })
  try {
    assert.match(edition, /^US[0-9]+(?:A1|A|B1|B2)$/)
    assert.equal(queue[edition], record.revision)
    assert.equal(record.fingerprint, summary.fingerprint)
    const data = readFileSync(join(folder, 'document.json'))
    assert.equal(hash(data), record.document_sha256)
    const doc = JSON.parse(data)
    assert.equal(doc.edition, edition)
    assert.equal(doc.revision, record.revision)
    const files = new Map(
      [doc.pdf, doc.text, ...doc.drawings.sheets].map((a) => [a.href, a.sha256]),
    )
    const base = doc.pdf.href.slice(0, -4)
    const errors = new Set()
    await context.route('**/*', async (route) => {
      const req = route.request()
      const url = new URL(req.url())
      const p = url.pathname
      if (url.origin !== origin || p.includes('bug-reports')) {
        errors.add('blocked_external_or_mail')
        return route.abort()
      }
      if (p === '/') return route.fulfill({ path: join(dist, 'index.html') })
      if (/^\/(assets|wasm)\/[\w.-]+$/.test(p) && existsSync(join(dist, p)))
        return route.fulfill({ path: join(dist, p) })
      if (p === '/v1/library')
        return route.fulfill({ json: { offline: true, editions: [edition] } })
      if (
        p === '/v1/documents' &&
        req.method() === 'POST' &&
        req.postDataJSON().identifier === edition
      )
        return route.fulfill({ json: doc })
      if (files.has(p)) {
        const key = files.get(p)
        assert.match(key, /^[a-f0-9]{64}$/)
        const body = readFileSync(join(folder, 'objects', key))
        assert.equal(hash(body), key)
        return route.fulfill({
          body,
          contentType:
            p === doc.pdf.href
              ? 'application/pdf'
              : p === doc.text.href
                ? 'application/json'
                : 'image/png',
        })
      }
      if (p === base + '/folio') {
        if (!record.map_sha256) return route.fulfill({ status: 204 })
        const body = readFileSync(join(folder, 'map.json'))
        assert.equal(hash(body), record.map_sha256)
        return route.fulfill({ body, contentType: 'application/json' })
      }
      // Optional image analysis is outside the rendering test.
      if (p === base + '/representative')
        return route.fulfill({
          json: { pdfSha256: doc.pdf.sha256, match: null },
        })
      if (p.startsWith(base + '/figures/'))
        return route.fulfill({
          json: {
            pdfSha256: doc.pdf.sha256,
            page: Number(p.split('/').at(-1)),
            figures: [],
          },
        })
      errors.add('unexpected_request')
      return route.abort()
    })
    const page = await context.newPage()
    page.setDefaultTimeout(12000)
    page.on('pageerror', () => errors.add('page_exception'))
    const start = Date.now()
    result.stage = 'text'
    await page.goto(origin + '/#' + edition + '?view=text,drawings,pdf')
    await page.locator('.bar strong[title="' + edition + '"]').waitFor()
    await page.waitForFunction(
      () => document.querySelector('.reading article')?.innerText.trim().length > 0,
    )
    result.stage = 'pdf'
    await page.waitForFunction(() => {
      const c = document.querySelector('.pdfViewer canvas')
      if (!c?.width || c.width === 300) return false
      const pixels = c.getContext('2d').getImageData(0, 0, c.width, c.height).data
      let dark = 0,
        light = 0
      for (let i = 0; i < pixels.length; i += 128) {
        if (pixels[i + 3] === 255) pixels[i] < 120 ? dark++ : light++
        if (dark > 10 && light > 100) return true
      }
      return false
    })
    assert.equal(await page.locator('.pages figure').count(), record.pages)
    if (record.sheets) {
      result.stage = 'sheet'
      const img = page.getByAltText('Drawing from page ' + doc.drawings.sheets[0].page, {
        exact: true,
      })
      await img.waitFor()
      await img.evaluate((el) => el.decode())
      result.sheet = true
    }
    if (record.citations) {
      result.stage = 'citation_controls'
      await page.getByRole('button', { name: 'Link columns', exact: true }).waitFor()
    }
    if (record.issues.includes('citations.no_scan_map')) {
      result.stage = 'citation_fallback'
      await page.waitForFunction(() => {
        const el = document.querySelector('.folio .coverage')
        return (
          el &&
          !el.innerText.includes('Checking printed lines') &&
          (el.innerText.trim() || el.querySelector('button'))
        )
      })
      result.fallback = (await page.locator('.folio .coverage').innerText()) || 'mapped'
    }
    const attachments = record.map_sha256 ? (read(join(folder, 'map.json')).notices ?? []) : []
    const notices = attachments.flatMap(n => Array.from(
      { length: (n.endPage ?? n.page) - n.page + 1 }, (_, i) => ({ ...n, page: n.page + i }),
    ))
    const buttons = page.locator('.grantNotices button')
    assert.equal(await buttons.count(), notices.length)
    if (record.citations?.unknown_pages > notices.length) {
      await page
        .getByText('Some PDF pages lack verified column numbers.', { exact: true })
        .waitFor()
    }
    if (notices.length) {
      result.stage = 'notice'
      result.notices = []
      for (const [i, notice] of notices.entries()) {
        const label = { correction: 'Certificate of Correction', disclaimer: 'Disclaimer',
          post_grant_review: 'Post-Grant Review Certificate' }[notice.kind]
        const button = buttons.nth(i)
        assert((await button.innerText()).includes(label))
        assert((await button.getAttribute('title')).includes('PDF page ' + notice.page))
        await page.getByRole('button', { name: 'PDF', exact: true }).click()
        await button.press('Enter')
        const counter = page.getByLabel('Page number', { exact: true })
        await page.waitForFunction(
          (n) => document.querySelector('.pdfViewer input')?.value === String(n),
          notice.page,
        )
        assert.equal(Number(await counter.inputValue()), notice.page)
        await page.waitForFunction((n) => {
          const c = document.querySelector('.pages figure:nth-child(' + n + ') canvas')
          if (!c || c.width < 500) return false
          const r = c.getBoundingClientRect()
          if (r.top < 0 || r.bottom > innerHeight) return false
          const data = c.getContext('2d').getImageData(0, 0, c.width, Math.floor(c.height / 4)).data
          return data.some((v, i) => i % 4 === 0 && v < 110 && data[i + 3] === 255)
        }, notice.page)
        result.notices.push(notice)
        await page.screenshot({ path: join(run, edition + '-notice-' + notice.page + '.png') })
      }
    }
    if (excerpts[edition]) {
      result.stage = 'reviewed_excerpt'
      const input = page.getByLabel('Column and line')
      await input.fill('1:20')
      await input.press('Enter')
      await page.waitForFunction(
        (phrase) =>
          Array.from(CSS.highlights.get('folio') ?? []).some((r) => r.toString().includes(phrase)),
        excerpts[edition],
      )
      await page.locator('.folioMark').first().waitFor()
      result.excerpt = true
    }
    if (['US12500000B2', 'US20260363976A1', 'US9542677B1'].includes(edition))
      await page.screenshot({ path: join(run, edition + '-reader.png') })
    result.stage = 'runtime'
    assert.deepEqual([...errors], [])
    Object.assign(result, {
      status: 'passed',
      stage: 'done',
      elapsed_ms: Date.now() - start,
    })
  } catch (err) {
    result.error = err.name
    console.error(edition, result.stage, err.message.slice(0, 160))
  } finally {
    await context.close()
  }
  return result
}

const browser = await chromium.launch({
  channel: 'chrome',
  headless: true,
  args: [
    '--disable-background-networking',
    '--disable-component-update',
    '--host-resolver-rules=MAP * ~NOTFOUND',
  ],
})
try {
  const cases = Object.entries(summary.results)
  const report = {
    fingerprint: summary.fingerprint,
    bundle: hash(readFileSync(join(dist, 'index.html'))),
    results: [],
  }
  for (const [edition, row] of cases) {
    const r =
      row.status === 'failed'
        ? { edition, status: 'blocked', stage: 'backend' }
        : await check(browser, edition, row)
    report.results.push(r)
    console.log(edition, r.status, r.stage)
    if (r.status !== 'passed') process.exitCode = 1
    writeFileSync(join(run, 'browser.part'), JSON.stringify(report, null, 2), {
      mode: 0o600,
    })
    renameSync(join(run, 'browser.part'), join(run, 'browser.json'))
  }
} finally {
  await browser.close()
}
