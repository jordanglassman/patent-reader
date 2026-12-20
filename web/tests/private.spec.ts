import { test, expect } from '@playwright/test'

test('private opening isolates storage, text, Folio, sheets and PDF through exit', async ({
  page,
}) => {
  const paths: string[] = []
  const errors: string[] = []
  page.on('pageerror', (e) => errors.push(e.message))
  page.on('request', (request) => {
    const url = new URL(request.url())
    if (url.pathname.startsWith('/v1/')) paths.push(url.pathname)
  })
  await page.goto('/?private=1')
  const query = page.getByLabel('Patent number or URL')
  await expect(query).toBeEnabled()
  await expect(page.getByLabel('Cache', { exact: true })).toHaveCount(0)
  await expect(page.locator('article')).toHaveCount(0)
  const before = await page.evaluate(() => JSON.stringify(localStorage))
  await query.fill('US12500000B2')
  const map = page.waitForResponse((r) => r.url().endsWith('/folio'))
  await page.getByRole('button', { name: 'Open', exact: true }).click()
  await expect(page.locator('.claim')).toHaveCount(18)
  const drawing = page.getByRole('region', { name: 'Drawings' }).locator('img')
  await expect(drawing).toHaveAttribute('src', /^blob:/)
  await expect
    .poll(() => drawing.evaluate((img: HTMLImageElement) => img.naturalWidth))
    .toBeGreaterThan(0)
  await page.getByRole('button', { name: 'PDF', exact: true }).click()
  await expect(page.locator('.pdfViewer canvas')).toHaveCount(26)
  expect((await map).ok()).toBe(true)
  const citation = page.getByLabel('Column and line')
  await citation.fill('1:20')
  await citation.press('Enter')
  await expect(page.locator('.folio output')).toHaveText('col. 1, l. 20')
  await expect(page.getByRole('button', { name: 'Share citation' })).toHaveCount(0)
  expect(page.url()).not.toContain('cite=')
  await expect(page).toHaveTitle('Cited References')
  await expect(page.locator('.brand')).toHaveAttribute('href', '/?private=1')
  expect(page.url()).not.toContain("US12500000")
  await expect(page.getByRole("button", { name: "Share" })).toHaveCount(0)
  expect(await page.evaluate(() => JSON.stringify(localStorage))).toEqual(before)
  expect(paths.every((p) => p.startsWith('/v1/private'))).toBe(true)
  expect(await page.locator('a[target="_blank"]').count()).toBe(0)
  await page.screenshot({ path: '../runs/private-session.png' })
  const end = page.waitForRequest((r) => r.url().endsWith('/private/end'))
  await page.getByRole('button', { name: 'End private session' }).click()
  await end
  await expect(page.getByLabel('Cache', { exact: true })).toBeVisible()
  expect(errors).toEqual([])
})

test('switch and reload start blank and never save a last edition', async ({
  page,
}) => {
  await page.goto('/#US12500000B2')
  await expect(page.locator('article')).toBeVisible()
  await page.getByRole('button', { name: 'Private', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Private session' })).toBeVisible()
  const query = page.getByLabel('Patent number or URL')
  await query.fill('US20040000001A1')
  await query.press('Enter')
  await expect(page.locator('article')).toBeVisible()
  expect(await page.evaluate(() => localStorage.getItem('lastEdition'))).toBeNull()
  await page.reload()
  await expect(query).toBeEnabled()
  await expect(query).toHaveValue('')
  await expect(page.locator('article')).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'End private session' })).toBeVisible()
})

test('private mode stays closed when admission fails', async ({ page }) => {
  const paths: string[] = []
  page.on('request', (r) => {
    if (r.url().includes('/v1/')) paths.push(new URL(r.url()).pathname)
  })
  await page.route('**/v1/private', (route) => route.fulfill({ status: 429 }))
  await page.goto('/?private=1')
  await expect(page.getByText(/Could not start a private session/)).toBeVisible()
  await expect(page.getByLabel('Patent number or URL')).toBeDisabled()
  expect(paths).toEqual(['/v1/private'])
})
