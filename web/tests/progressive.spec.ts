import { expect, test, type Page } from '@playwright/test'

// Hold a synthetic stream between two frames made from the offline fixture.
async function stage(page: Page, result: 'same' | 'corrected' | 'failed' | 'mismatch') {
  await page.addInitScript((result) => {
    const original = window.fetch.bind(window)
    window.fetch = async (url, options) => {
      const response = await original(url, options)
      if (url !== '/v1/documents' || new Headers(options?.headers).get('Accept') !== 'application/x-ndjson')
        return response
      const manifest = await response.json()
      const tree = await (await original(manifest.text.href)).json()
      const preview = {
        title: 'Synthetic stream test',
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
  await page.goto('/#US12500000B2')
  await expect(page.locator('[data-early]')).toContainText('Synthetic stream test')
  await expect(page.locator('.busy')).toContainText('Provisional text')
  await expect(page.locator('article button, article a, .toggles')).toHaveCount(0)
}

test('read claims before PDF completion and keep the reading position', async ({ page }) => {
  await stage(page, 'same')
  await page.getByTitle('Read the provisional claims').click()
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
  await page.getByTitle('Read the provisional claims').click()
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
