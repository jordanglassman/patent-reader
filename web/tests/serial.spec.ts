import { test, expect } from '@playwright/test'

test('serial variants offer exact publications without treating a slash as a grant', async ({ page }) => {
  await page.goto('/')
  const input = page.getByLabel('Patent number or URL')
  const dialog = page.getByRole('dialog', { name: 'US application 18/680,514' })
  for (const value of ['18/680,514', 'US 18/680514', 'U.S. Application No. 18 / 680,514']) {
    await input.fill(value)
    await input.press('Enter')
    await expect(dialog.getByRole('button', { name: /Published application.*2025\/0370996/ })).toBeVisible()
    await expect(dialog.getByRole('button', { name: /Granted patent.*12,530,348/ })).toBeVisible()
    await page.keyboard.press('Escape')
    await expect(dialog).not.toBeVisible()
  }
  await input.fill('00/000,000')
  await input.press('Enter')
  await expect(page.getByRole('dialog')).toContainText('No match')
  await expect(page.locator('.serialChoice')).toHaveCount(0)
})

test('private serial resolution never queries the local inventory or puts the serial in the URL', async ({ page }) => {
  const urls: string[] = []
  page.on('request', r => urls.push(r.url()))
  await page.goto('/?private=1')
  const input = page.getByLabel('Patent number or URL')
  await input.fill('18/680,514')
  await input.press('Enter')
  await expect(page.locator('.serialChoice')).toHaveCount(2)
  await expect(page.getByRole('dialog').getByRole('link')).toHaveCount(0)
  expect(urls.some(u => u.includes('/applications') || u.includes('680,514'))).toBe(false)
  expect(page.url()).toMatch(/\?private=1$/)
})

test('saved serial opens either exact edition', async ({ page }) => {
  const { editions } = await (await page.request.get('/v1/library')).json()
  const pair = [
    ['18/680,514', 'US20250370996A1', 'US12530348B2'],
    ['18/649,982', 'US20250062032A1', 'US12500000B2'],
  ].find(([, publication, grant]) => editions.includes(publication) && editions.includes(grant))
  if (!pair) return test.skip(true, 'Saved application pair required')
  const [serial, publication, grant] = pair
  await page.goto('/')
  for (const [label, id] of [['Published application', publication], ['Granted patent', grant]]) {
    const input = page.getByLabel('Patent number or URL')
    await input.fill(serial)
    await input.press('Enter')
    await page.locator('.serialChoice').filter({ hasText: label }).click()
    await expect(page.locator('.bar strong')).toHaveAttribute('title', id)
  }
})

test('public filing catalog resolves current and corrected editions in both modes', async ({ page }) => {
  const library = await (await page.request.get('/v1/library')).json()
  test.skip(!library.filingIndex, 'Requires validated 2026 filing catalog')
  for (const mode of ['/', '/?private=1']) {
    await page.goto(mode)
    const input = page.getByLabel('Patent number or URL')
    for (const [serial, expected] of [
      ['18/680,514', '2026-01-20'],
      ['18/471,849', 'Corrected publication'],
      ['17/621,551', 'Withdrawal information is unavailable'],
      ['00/000,000', 'No match'],
    ]) {
      await input.fill(serial)
      await input.press('Enter')
      const dialog = page.getByRole('dialog')
      await expect(dialog).toContainText(expected)
      if (serial === '18/680,514') {
        await expect(dialog.locator('.serialChoice')).toHaveCount(2)
        await expect(dialog).toContainText('2025-12-04')
      }
      expect(page.url()).not.toContain(serial)
      await page.keyboard.press('Escape')
    }
  }
})

test('an open tab offers reload after rollback and never substitutes a bundled answer', async ({ page }) => {
  for (const path of ['/', '/?private=1']) {
    const start = path === '/' ? '/v1/library' : '/v1/private'
    await page.route(start, async (route) => {
      const response = await route.fetch()
      await route.fulfill({ response, json: { ...(await response.json()), filingIndex: true } })
    })
    for (const status of [405, 503]) {
      await page.route('**/filings', route => route.fulfill({ status }), { times: 1 })
      await page.goto(path)
      const input = page.getByLabel('Patent number or URL')
      await input.fill('18/680,514')
      await input.press('Enter')
      const dialog = page.getByRole('dialog')
      await expect(dialog.getByRole('alert')).toContainText(status === 405 ? 'Reload' : 'unavailable')
      await expect(dialog.locator('.serialChoice')).toHaveCount(0)
      await expect(dialog.getByRole('button', {name: 'Reload reader'})).toHaveCount(status === 405 ? 1 : 0)
    }
    await page.unroute(start)
  }
})
