// Standalone HTTPS smoke test. Only use disposable invitations on loopback.
import { chromium, expect } from '@playwright/test'
import { readFileSync } from 'node:fs'

const [first, second] = readFileSync(0, 'utf8').trim().split('\n')
for (const url of [first, second]) {
  if (!/^https:\/\/127\.0\.0\.1:\d+\/invite#[\w-]{43}$/.test(url)) throw Error('Expected local link')
}
const browser = await chromium.launch({ channel: 'chrome' })
try {
  const options = { ignoreHTTPSErrors: true }
  const page = await browser.newPage(options)
  const other = await browser.newPage(options)
  const origin = new URL(first).origin
  await page.goto(first)
  await expect(page).toHaveURL(origin + '/')
  await expect(page.getByText('Enter Patent Reader')).toBeVisible()
  await expect(page.getByLabel('Library')).toHaveCount(0)
  await page.getByText('Enter Patent Reader').click()
  const library = page.getByLabel('Library')
  await expect(library.locator('option')).toHaveCount(1)
  for (const id of ['US12500000B2', 'US20010000001A1']) {
    const input = page.getByLabel('Patent number or URL')
    await input.fill(id)
    await input.press('Enter')
    await expect(page.locator('.bar strong')).toHaveText(id, { timeout: 20000 })
  }
  await page.reload()
  await expect(library.locator('option')).toHaveCount(3)
  await expect(page.locator('.bar strong')).toHaveText('US20010000001A1')
  await other.goto(first)
  await other.getByText('Enter Patent Reader').click()
  await expect(other.getByRole('status')).toContainText('unavailable')
  await other.goto(second)
  await other.getByText('Enter Patent Reader').click()
  await expect(other.getByLabel('Library').locator('option')).toHaveCount(1)
  const stored = await page.evaluate(() => JSON.stringify(localStorage))
  await page.getByRole('button', { name: 'Private', exact: true }).click()
  await expect(library).toHaveCount(0)
  const query = page.getByLabel('Patent number or URL')
  await query.fill('US12500000B2')
  await query.press('Enter')
  await expect(page.locator('.bar strong')).toHaveText('US12500000B2')
  expect(await page.evaluate(() => JSON.stringify(localStorage))).toEqual(stored)
  await page.getByRole('button', { name: 'End private session' }).click()
  await expect(page.locator('.bar strong')).toHaveText('US20010000001A1')
  page.once('dialog', dialog => dialog.accept())
  await page.getByText('Forget this browser').click()
  await expect(page.getByText('Private access')).toBeVisible()
  await expect(other.getByLabel('Library')).toBeVisible()
  console.log('HTTPS admission, history isolation, reuse and forget checks passed')
} finally {
  await browser.close()
}
