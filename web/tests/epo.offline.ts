import { expect, test } from '@playwright/test'

test.beforeEach(async ({ page }) => {
  await page.route('**/*', route => {
    const url = new URL(route.request().url())
    if (url.origin !== 'http://127.0.0.1:18682') throw Error('Nonlocal request ' + url.origin)
    return route.continue()
  })
  await page.addInitScript(() => Object.defineProperty(navigator, 'clipboard', {
    value: { writeText: async (s: string) => { document.documentElement.dataset.clip = s } },
  }))
})

test('saved edition, drawings, paragraph labels, copy and PDF', async ({ page }) => {
  await page.goto('/')
  const select = page.getByLabel('Saved European publications')
  await expect(select.locator('option')).toHaveCount(16)
  await expect(select).toHaveAttribute('title', /Open/)
  await select.selectOption('EP3267333A1')
  await expect(page).toHaveURL(/#EP3267333A1/)
  await expect(page.locator('#claims-body .claim')).toHaveCount(14)
  await expect(page.locator('#description .label')).toHaveCount(70)
  await expect(page.getByAltText('Abstract drawing')).toBeVisible()
  const drawing = page.getByAltText('EPO drawing 1')
  await expect(drawing).toBeVisible()
  await expect.poll(() => drawing.evaluate((im: HTMLImageElement) => im.naturalWidth)).toBeGreaterThan(100)
  await expect(page.locator('.gallery figcaption')).not.toContainText('PDF page')
  await page.getByRole('button', { name: 'Copy all', exact: true }).click()
  const text = await page.locator('html').getAttribute('data-clip')
  expect(text).toContain('EP3267333A1')
  expect(text).toContain('1. A data processing method')
  expect(text).toContain('[0070]')
  expect(text).not.toContain('base64')
  await page.getByRole('button', { name: 'PDF', exact: true }).click()
  await expect(page.getByLabel('Jump to PDF page')).toBeVisible()
  await page.reload()
  await expect(page.locator('#claims-body .claim')).toHaveCount(14)
})

test('legacy split claim, labels and metadata-only edition', async ({ page }) => {
  await page.goto('/#EP0066899B1')
  await expect(page.locator('#claims-body .claim')).toHaveCount(5)
  await expect(page.locator('#claims-body .claim').first()).toContainText('characterized by')
  await expect(page.locator('#description .label')).toHaveCount(0)
  await page.getByLabel('Patent number or URL').fill('EP 3 820 579 A1')
  await page.getByLabel('Patent number or URL').press('Enter')
  await expect(page.locator('article')).toContainText('WO2020012442')
  await expect(page.locator('article')).toContainText('Bibliographic record only')
  await expect(page.getByRole('button', { name: 'PDF', exact: true })).toBeDisabled()
  await expect(page.getByText('Copy all', { exact: true })).toHaveCount(0)
  await expect(page).toHaveURL(/#EP3820579A1/)
})

test('math, bilingual boundaries and tables', async ({ page }) => {
  await page.goto('/#EP4678927B1')
  await expect(page.locator('article math')).toHaveCount(15)
  await expect(page.locator('article mi[mathvariant=normal]')).toHaveCount(128)
  await expect(page.locator('#claims-body .claim')).toHaveCount(3)
  await page.goto('/')
  await page.getByLabel('Saved European publications').selectOption('EP4848635A1')
  await expect(page.locator('article table')).toHaveCount(3)
  await expect(page.getByAltText('EPO drawing 1')).toBeVisible()
})

test('private mode stays local with no shared document URL', async ({ page }) => {
  await page.goto('/?private=1')
  await page.getByLabel('Patent number or URL').fill('EP3267333A1')
  await page.getByLabel('Patent number or URL').press('Enter')
  await expect(page.locator('#claims-body .claim')).toHaveCount(14)
  await expect(page.getByAltText('EPO drawing 1')).toBeVisible()
  expect(page.url()).not.toContain('EP3267333A1')
})

test('reference numerals use drawing detection without implying PDF page numbers', async ({ page }) => {
  await page.goto('/#EP3267333A1')
  const ref = page.locator('.numeral').filter({ hasText: /^101$/ }).first()
  await ref.press('Enter')
  await expect(ref).toHaveAttribute('aria-pressed', 'true')
  expect(await page.locator('.numeral[aria-pressed=true]').count()).toBeGreaterThan(1)
  await expect(page.locator('.numeralBox').first()).toBeVisible({ timeout: 15000 })
  await page.keyboard.press('Escape')
  await expect(ref).toHaveAttribute('aria-pressed', 'false')
})

test('confirmed absence and out-of-collection links', async ({ page }) => {
  await page.goto('/#EP0143580A1?view=drawings')
  await expect(page.locator('.noDrawingSheets')).toHaveText('This document has no drawing sheets.')
  await expect(page.getByRole('button', { name: 'Drawings', exact: true })).toBeDisabled()
  await expect(page.locator('#description .label')).toHaveCount(0)
  await page.getByLabel('Patent number or URL').fill('EP0000000B1')
  await page.getByLabel('Patent number or URL').press('Enter')
  await expect(page.getByText('This publication is outside the saved EPO collection.')).toBeVisible()
})
