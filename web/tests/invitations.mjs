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
  await expect(page.getByText('Enter Cited References')).toBeVisible()
  await expect(page.getByLabel('Library')).toHaveCount(0)
  await page.getByText('Enter Cited References').click()
  const library = page.getByLabel('Library')
  await expect(library.locator('option')).toHaveCount(1)
  for (const id of ['US12500000B2', 'US20010000001A1']) {
    const input = page.getByLabel('Patent number or URL')
    await input.fill(id)
    await input.press('Enter')
    await expect(page.locator('.bar strong')).toHaveAttribute('title', id, { timeout: 20000 })
  }
  await page.reload()
  await expect(library.locator('option')).toHaveCount(3)
  await expect(page.locator('.bar strong')).toHaveAttribute('title', 'US20010000001A1')
  await other.goto(first)
  await other.getByText('Enter Cited References').click()
  await expect(other.getByRole('status')).toContainText('unavailable')
  await other.goto(second)
  await other.getByText('Enter Cited References').click()
  await expect(other.getByLabel('Library').locator('option')).toHaveCount(1)
  const stored = await page.evaluate(() => JSON.stringify(localStorage))
  await page.getByRole('button', { name: 'Private', exact: true }).click()
  await expect(library).toHaveCount(0)
  const query = page.getByLabel('Patent number or URL')
  await query.fill('US12500000B2')
  await query.press('Enter')
  await expect(page.locator('.bar strong')).toHaveAttribute('title', 'US12500000B2')
  expect(await page.evaluate(() => JSON.stringify(localStorage))).toEqual(stored)
  await page.getByRole('button', { name: 'End private session' }).click()
  await expect(page.locator('.bar strong')).toHaveAttribute('title', 'US20010000001A1')
  const forget = page.getByRole('button', { name: 'Forget this browser' })
  const dialog = page.getByRole('dialog', { name: 'Forget this browser?' })
  const cancel = dialog.getByRole('button', { name: 'Cancel' })
  const confirm = dialog.getByRole('button', { name: 'Confirm forget' })
  let attempts = 0
  page.on('request', req => { if (req.url() === origin + '/access/forget') attempts++ })
  await forget.click()
  await expect(cancel).toBeFocused()
  await page.keyboard.press('Escape')
  await expect(forget).toBeFocused()
  await forget.click()
  await cancel.click()
  await expect(dialog).toBeHidden()
  expect(attempts).toBe(0)
  expect(await page.evaluate(() => JSON.stringify(localStorage))).toEqual(stored)
  await forget.click()
  await page.route('**/access/forget', route => route.fulfill({ status: 503 }), { times: 1 })
  await confirm.click()
  await expect(dialog.getByRole('alert')).toContainText('try again')
  expect(await page.evaluate(() => JSON.stringify(localStorage))).toEqual(stored)
  await confirm.click()
  await expect(page.getByText('Private access')).toBeVisible()
  await expect(other.getByLabel('Library')).toBeVisible()
  console.log('HTTPS admission, history isolation, reuse and forget checks passed')
} finally {
  await browser.close()
}
