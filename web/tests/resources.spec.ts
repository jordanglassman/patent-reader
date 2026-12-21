import { expect, test } from '@playwright/test'

test('busy reader retains the current edition and retries the requested one explicitly', async ({
  page,
}) => {
  await page.goto('/#US12500000B2')
  const title = page.locator('.bar strong')
  await expect(title).toHaveAttribute('title', 'US12500000B2')
  const requests: string[] = []
  let release!: () => void
  const gate = new Promise<void>((resolve) => {
    release = resolve
  })
  await page.route('**/v1/documents', async (route) => {
    requests.push(route.request().postDataJSON().identifier)
    if (requests.length > 1) return route.continue()
    await gate
    await route.fulfill({
      status: 503,
      headers: { 'Retry-After': '5' },
      json: { detail: 'Processing busy' },
    })
  })
  const input = page.getByLabel('Patent number or URL')
  await input.fill('US20040000001A1')
  await input.press('Enter')
  await expect(page.getByText(/Processing may be queued/)).toBeVisible()
  release()
  const alert = page.getByRole('alert')
  await expect(alert).toContainText('Processing is busy')
  await expect(title).toHaveAttribute('title', 'US12500000B2')
  const retry = alert.getByRole('button', { name: 'Retry' })
  await expect(retry).toHaveAttribute('title', /Try/)
  await retry.click()
  await expect(title).toHaveAttribute('title', 'US20040000001A1')
  expect(requests).toEqual(['US20040000001A1', 'US20040000001A1'])
})

test('usage limits give a wait time without automatically retrying', async ({ page }) => {
  let attempts = 0
  await page.route('**/v1/documents', async (route) => {
    attempts++
    await route.fulfill({
      status: 429,
      headers: { 'Retry-After': '27' },
      json: { detail: 'Usage limit reached' },
    })
  })
  await page.goto('/')
  const input = page.getByLabel('Patent number or URL')
  await input.fill('US12500000B2')
  await input.press('Enter')
  await expect(page.getByRole('alert')).toContainText('Try again in 27 seconds')
  await expect(page.getByRole('button', { name: 'Retry' })).toBeEnabled()
  expect(attempts).toBe(1)
})
