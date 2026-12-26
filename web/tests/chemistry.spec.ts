import { test, expect } from '@playwright/test'

test.skip(!process.env.CHEMISTRY_REPLAY, 'Requires isolated saved chemistry cache')

test('saved grant loads only visible images, links the scan and marks copied gaps', async ({
  page,
}) => {
  await page.addInitScript(() => {
    Object.defineProperty(navigator, 'clipboard', {
      value: {
        writeText: async (value: string) => {
          document.body.dataset.copied = value
        },
      },
    })
  })
  const requests: string[] = []
  page.on('request', (req) => {
    if (req.url().includes('/chemistry/') || req.url().includes('googleapis.com'))
      requests.push(req.url())
  })
  await page.goto('/#US11597701B2?view=text')
  const claims = page.locator('#claims-body')
  await expect(page.locator('.chemical')).toHaveCount(403)
  const first = claims.locator('.structure').first()
  await first.scrollIntoViewIfNeeded()
  await expect(first.locator('img')).toBeVisible()
  expect(await first.locator('img').evaluate((im: HTMLImageElement) => im.naturalWidth)).toBe(900)
  const button = first.getByRole('button')
  await expect(button).toHaveAttribute('title', /PDF page 201/)
  await button.press('Enter')
  await expect(page.getByLabel('Page number', { exact: true })).toHaveValue('201')
  for (const image of await claims.locator('.chemical').all()) {
    await image.scrollIntoViewIfNeeded()
    await expect(image.locator('img')).toBeVisible()
  }
  await expect(claims.locator('.chemical button[data-page]')).toHaveCount(6)
  expect(await claims.locator('.chemical button[data-page]').evaluateAll((items) =>
    items.map((item) => item.getAttribute('data-page')),
  )).toEqual(['201', '201', '202', '202', '203', '203'])
  await expect(page.locator('.warning')).not.toContainText('cannot display some source elements')
  await page.locator('.copyAll').click()
  await expect
    .poll(() =>
      page.evaluate(
        () => document.body.dataset.copied?.match(/Chemical structure omitted/g)?.length,
      ),
    )
    .toBe(387)
  expect(
    await page.evaluate(
      () => document.body.dataset.copied?.match(/Chemical symbol omitted/g)?.length,
    ),
  ).toBe(16)
  expect(requests.length).toBeLessThan(30)
  expect(requests.some((url) => url.includes('googleapis.com'))).toBe(false)
})

test('denied application stops transfers and keeps verified PDF links', async ({ page }) => {
  let posts = 0
  await page.route('**/chemistry/*', async (route) => {
    if (route.request().method() === 'GET') return route.continue()
    posts++
    await route.fulfill({ status: 403 })
  })
  await page.goto('/#US20260382726A1?view=text')
  await expect(page.locator('.chemical')).toHaveCount(150)
  const items = page.locator('#claims-body .chemical')
  for (const item of await items.all()) {
    await item.scrollIntoViewIfNeeded()
    await expect(item.getByRole('button')).toHaveAttribute('title', /PDF page 6[67]/)
    await expect(item.locator('.missingStructure')).toBeVisible()
  }
  await items.last().getByRole('button').click()
  await expect(page.getByLabel('Page number', { exact: true })).toHaveValue('67')
  expect(posts).toBe(1)
})

test('private chemistry uses only session routes and cannot see the regular image cache', async ({
  page,
}) => {
  const urls: string[] = []
  page.on('request', (req) => {
    if (req.url().includes('/chemistry/')) urls.push(new URL(req.url()).pathname)
  })
  await page.goto('/?private=1')
  const input = page.getByLabel('Patent number or URL')
  await input.fill('US11597701B2')
  const mapping = page.waitForResponse((r) => r.url().endsWith('/folio'), { timeout: 80000 })
  await input.press('Enter')
  const first = page.locator('#claims-body .chemical').first()
  await first.scrollIntoViewIfNeeded()
  await expect(first.getByRole('button')).toHaveAttribute('title', /page 201/)
  await expect(first.locator('.missingStructure')).toHaveAttribute('aria-label', /unavailable/)
  expect(urls.length).toBeGreaterThan(1)
  expect(urls.every((url) => url.startsWith('/v1/private/'))).toBe(true)
  expect(page.url()).not.toContain('US11597701B2')
  expect((await mapping).status()).toBe(200)
})
