import { test, expect } from '@playwright/test'

test('brand opens home without restoring the last edition and titles follow navigation', async ({
  page,
}) => {
  await page.goto('/#US20040000001A1')
  await expect(page).toHaveTitle('CR · US 2004/0000001 A1')
  await page.getByRole('link', { name: 'Cited References home' }).click()
  await expect(page.getByRole('heading', { name: 'Open a patent' })).toBeVisible()
  await expect(page).toHaveTitle('Cited References')
  await page.getByLabel('Cache', { exact: true }).selectOption('US12500000B2')
  await expect(page).toHaveTitle('CR · US 12,500,000 B2')
  await page.goBack()
  await expect(page).toHaveTitle('Cited References')
  await page.goBack()
  await expect(page).toHaveTitle('CR · US 2004/0000001 A1')
})

test('Share reopens the exact edition, paragraph, drawing and PDF page in a fresh browser', async ({
  page,
  browser,
}) => {
  await page.addInitScript(() => {
    Object.defineProperty(navigator, 'clipboard', {
      value: { writeText: async (value: string) => sessionStorage.setItem('copy', value) },
    })
  })
  await page.goto('/?tracking=test#US20040000001A1')
  await expect(page.locator('.bar strong')).toHaveAttribute('title', 'US20040000001A1')
  await page.getByRole('button', { name: 'PDF', exact: true }).click()
  await page.getByTitle('Next Sheet').click()
  const number = page.getByLabel('Page number')
  await number.fill('6')
  await number.press('Enter')
  const paragraph = page.getByLabel('Paragraph number')
  await paragraph.fill('12')
  await paragraph.press('Enter')
  await expect(page).toHaveURL(
    /#US20040000001A1\?page=6&drawing=3&figure=2&text=paragraph-12&view=text,drawings,pdf$/,
  )
  await page.getByRole('button', { name: 'Share', exact: true }).click()
  await expect(page.getByText('Link copied')).toBeVisible()
  const link = await page.evaluate(() => sessionStorage.getItem('copy')!)
  expect(link).toBe(page.url())
  expect(link).not.toContain('tracking')
  const other = await browser.newPage()
  await other.goto(link)
  await expect(other.getByLabel('Page number')).toHaveValue('6')
  await expect(other.locator('.gallery img')).toHaveAttribute('alt', 'Drawing from page 3')
  await expect(other.locator('.label').nth(11)).toBeInViewport()
  await expect(other).toHaveURL(link)
  await other.close()
})

test('edition history restores a claim, with a manual fallback on clipboard denial', async ({
  page,
}) => {
  await page.addInitScript(() =>
    Object.defineProperty(navigator, 'clipboard', { value: undefined }),
  )
  await page.goto('/#US12500000B2')
  await page.getByLabel('Jump to claim').selectOption({ label: 'Claim 12' })
  await expect(page).toHaveURL(/text=claim-12/)
  await page.getByRole('button', { name: 'Share', exact: true }).click()
  await expect(page.getByLabel('Link to copy')).toHaveValue(page.url())
  await page.getByLabel('Cache', { exact: true }).selectOption('US20040000001A1')
  await expect(page).toHaveURL(/#US20040000001A1/)
  await page.goBack()
  await expect(page.locator('.claim').nth(11)).toBeInViewport()
  await expect(page).toHaveURL(/text=claim-12/)
})

test('malformed edition never falls through to the previous document', async ({ page }) => {
  await page.goto('/#US123invalid')
  await expect(page.getByText(/Invalid US edition/).first()).toBeVisible()
  await expect(page.locator('article')).toHaveCount(0)
})

test('a PDF-only link handles an unavailable page explicitly', async ({ page }) => {
  await page.goto('/#US12500000B2?page=999&view=pdf')
  await expect(page.getByText('Linked PDF page 999 is unavailable.')).toBeVisible()
  await expect(page.locator('.reading')).toBeHidden()
  await expect(page.getByLabel('Page number')).toHaveValue('1')
})
