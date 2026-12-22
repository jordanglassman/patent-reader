import { expect, test, type Page } from '@playwright/test'

// Hold a synthetic stream between two frames made from the offline fixture.
async function stage(page: Page, result: 'same' | 'corrected' | 'failed' | 'mismatch', edition = 'US12500000B2') {
  await page.addInitScript((result) => {
    const original = window.fetch.bind(window)
    window.fetch = async (url, options) => {
      const response = await original(url, options)
      if (url !== '/v1/documents' || new Headers(options?.headers).get('Accept') !== 'application/x-ndjson')
        return response
      const manifest = await response.json()
      const tree = await (await original(manifest.text.href)).json()
      const preview = {
        title: manifest.metadata.title,
        metadata: manifest.metadata,
        sha256: result === 'corrected' ? 'a'.repeat(64) : manifest.text.sha256,
      }
      if (result === 'corrected') tree.sections[0].attributes.title = 'Temporary heading'
      const encode = (value: object) => new TextEncoder().encode(JSON.stringify(value) + '\n')
      const stream = new ReadableStream({
        start(controller) {
          const data = encode({ preview, tree })
          controller.enqueue(data.slice(0, 21))
          controller.enqueue(data.slice(21))
          window.addEventListener('finish-open', () => {
            if (result === 'mismatch') manifest.edition = 'US1234567B2'
            if (result !== 'failed') controller.enqueue(encode({ manifest }))
            controller.close()
          }, { once: true })
        },
      })
      return new Response(stream, { headers: { 'Content-Type': 'application/x-ndjson' } })
    }
  }, result)
  await page.goto('/#' + edition)
  await expect(page.locator('[data-early] .bibliography')).toBeVisible()
  await expect(page.locator('.verification')).toContainText('before citing')
  await expect(page.locator('article .reuse button:enabled, article a.source, .citedCopy button:enabled')).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'PDF', exact: true })).toBeDisabled()
  await expect(page.getByRole('region', { name: 'Drawings' })).toContainText('Preparing drawings')
}

test('read claims before PDF completion and keep the reading position', async ({ page }) => {
  await stage(page, 'same')
  await page.getByTitle('Go to the start of the claims').click()
  const claim = page.locator('article .claim').first()
  await expect(claim).toBeInViewport()
  await page.evaluate(() => window.dispatchEvent(new Event('finish-open')))
  await expect(page.locator('.bar strong')).toHaveAttribute('title', 'US12500000B2')
  await expect(page.locator('[data-early]')).toHaveCount(0)
  await expect(claim).toBeInViewport()
  await expect(page.getByRole('button', { name: 'Drawings', exact: true })).toBeVisible()
})

test('a changed text digest loads the verified revision', async ({ page }) => {
  await stage(page, 'corrected')
  await expect(page.locator('article')).toContainText('Temporary heading')
  await page.getByTitle('Go to the start of the claims').click()
  await page.evaluate(() => window.dispatchEvent(new Event('finish-open')))
  await expect(page.locator('.bar strong')).toHaveAttribute('title', 'US12500000B2')
  await expect(page.locator('article')).not.toContainText('Temporary heading')
  await expect(page.locator('article .claim').first()).toBeInViewport()
})

for (const result of ['failed', 'mismatch'] as const) {
  test('discard provisional text on ' + result + ' stream', async ({ page }) => {
    await stage(page, result)
    await page.evaluate(() => window.dispatchEvent(new Event('finish-open')))
    await expect(page.locator('article')).toHaveCount(0)
    await expect(page.getByText(/Document processing was interrupted/)).toBeVisible()
  })
}

// Synthetic timing gates around the saved US12500000B2 PDF.
async function offerPdf(page: Page, expired = false) {
  const requests: string[] = []
  page.on('request', req => {
    if (/\/(opening-pdf|pdf)$/.test(req.url())) requests.push(new URL(req.url()).pathname)
  })
  await page.route('**/opening-pdf', async route => {
    expect(route.request().headers()['x-reader-pdf']).toBe('x'.repeat(43))
    if (expired) return route.fulfill({ status: 404 })
    const doc = await page.request.post('/v1/documents', { data: { identifier: 'US12500000B2' } })
    const manifest = await doc.json()
    await route.fulfill({ response: await page.request.get(manifest.pdf.href) })
  })
  await page.addInitScript(() => {
    const original = window.fetch.bind(window)
    window.fetch = async (url, options) => {
      const response = await original(url, options)
      if (url !== '/v1/documents' || new Headers(options?.headers).get('X-Reader-PDF') !== '1')
        return response
      const manifest = await response.json()
      const tree = await (await original(manifest.text.href)).json()
      const preview = { metadata: manifest.metadata, title: manifest.metadata.title, sha256: manifest.text.sha256 }
      const verifiedPdf = { edition: manifest.edition, sha256: manifest.pdf.sha256, ticket: 'x'.repeat(43) }
      const stream = new ReadableStream({
        start(controller) {
          const send = (value: object) => controller.enqueue(new TextEncoder().encode(JSON.stringify(value) + '\n'))
          send({ preview, tree })
          send({ verifiedPdf })
          window.addEventListener('finish-open', e => {
            if ((e as CustomEvent).detail) manifest.pdf.sha256 = '0'.repeat(64)
            send({ manifest })
            controller.close()
          }, { once: true })
        },
      })
      return new Response(stream, { headers: { 'Content-Type': 'application/x-ndjson' } })
    }
  })
  await page.goto('/#US12500000B2')
  const toggle = page.getByRole('button', { name: 'PDF', exact: true })
  await expect(toggle).toHaveAttribute('title', 'Show the PDF pane')
  await toggle.press('Enter')
  await expect(toggle).toHaveAttribute('title', 'Hide the PDF pane')
  await expect(page.locator('[data-early]')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Drawings', exact: true })).toHaveAttribute('aria-pressed', 'true')
  return requests
}

test('verified PDF retains page, zoom and worker during publication', async ({ page }) => {
  const requests = await offerPdf(page)
  const input = page.getByLabel('Page number', { exact: true })
  await expect(page.locator('canvas').first()).toHaveAttribute('width', '1700')
  await input.fill('4')
  await input.press('Enter')
  await expect(input).toHaveValue('4')
  await page.locator('.pdfViewer').getByTitle('Zoom in').click()
  await expect(page.locator('.pdfViewer .percent')).toHaveText('125%')
  const pane = page.getByRole('region', { name: 'PDF', exact: true })
  const before = await pane.boundingBox()
  await page.evaluate(() => window.dispatchEvent(new Event('finish-open')))
  await expect(page.locator('.bar strong')).toHaveAttribute('title', 'US12500000B2')
  await expect(input).toHaveValue('4')
  await expect(page.locator('.pdfViewer .percent')).toHaveText('125%')
  expect(await pane.boundingBox()).toEqual(before)
  expect(requests).toEqual(['/v1/opening-pdf'])
  expect(page.url()).not.toContain('xxx')
})

test('expired early offer retries from final revision', async ({ page }) => {
  const requests = await offerPdf(page, true)
  await expect(page.locator('.pdfViewer')).toContainText('Waiting for the final PDF')
  await page.evaluate(() => window.dispatchEvent(new Event('finish-open')))
  await expect(page.locator('canvas').first()).toHaveAttribute('width', '1700')
  expect(requests).toHaveLength(2)
})

test('a different final PDF discards the open viewer', async ({ page }) => {
  await offerPdf(page)
  await expect(page.locator('canvas').first()).toHaveAttribute('width', '1700')
  await page.evaluate(() => window.dispatchEvent(new CustomEvent('finish-open', { detail: true })))
  await expect(page.getByText(/Document processing was interrupted/)).toBeVisible()
  await expect(page.locator('.pdfViewer')).toHaveCount(0)
})


async function geometry(page: Page) {
  return page.evaluate(() => {
    return ['.bar', 'main', '.pane[aria-label="Text"]', '.tabs', '.reading', 'article h1',
      '.bibliography', 'article section', 'article .copyRow', '.tabs .citedCopy', '.pane[aria-label="Drawings"]'].map((selector) => {
      const { x, y, width, height } = document.querySelector(selector)!.getBoundingClientRect()
      return [selector, x, y, width, height]
    })
  })
}

for (const edition of ['US12500000B2', 'US20040000001A1']) {
  for (const width of [1440, 390]) {
    test('stable opening geometry ' + edition + ' at ' + width, async ({ page }) => {
      await page.setViewportSize({ width, height: 900 })
      await stage(page, 'same', edition)
      await page.evaluate(() => document.fonts.ready)
      const original = await page.locator('article').elementHandle()
      const before = await geometry(page)
      await page.evaluate(() => window.dispatchEvent(new Event('finish-open')))
      await expect(page.locator('[data-early]')).toHaveCount(0)
      await expect(page.locator('.bar strong')).toHaveAttribute('title', edition)
      expect(await original!.evaluate((node) => node === document.querySelector('article'))).toBe(true)
      expect(await geometry(page)).toEqual(before)
    })
  }
}
