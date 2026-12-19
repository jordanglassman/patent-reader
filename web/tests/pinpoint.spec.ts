import { expect, test } from '@playwright/test'

test('cross-column links restore a checked range with the PDF open', async ({ page, browser }) => {
  await page.addInitScript(() =>
    Object.defineProperty(navigator, 'clipboard', {
      value: { writeText: async (s: string) => sessionStorage.setItem('link', s) },
    }),
  )
  await page.goto('/?tracking=omit#US12500000B2?token=omit')
  await page.getByLabel('Auto-open PDF').check()
  const input = page.getByLabel('Column and line')
  await input.fill('col. 2, l. 67-col. 3, l. 1')
  await input.press('Enter')
  await expect(page.locator('.folioMark')).toHaveCount(2)
  const share = page.getByRole('button', { name: 'Share citation' })
  await expect(share).toHaveAttribute('title', /full printed lines/)
  await share.click()
  const url = await page.evaluate(() => sessionStorage.getItem('link')!)
  expect(url).toContain('/#US12500000B2?cite=2:67-3:1')
  expect(url).not.toMatch(/omit|page=|text=/)
  await expect(page).toHaveURL(url)
  const other = await browser.newPage()
  await other.goto(url)
  await expect(other.locator('.folio output')).toHaveText('col. 2, l. 67-col. 3, l. 1')
  await expect(other.locator('.folioMark').first()).toBeInViewport()
  await expect(other).toHaveURL(url)
  await other.getByRole('button', { name: 'claims', exact: true }).click()
  await expect(other).not.toHaveURL(/cite=/)
  await other.close()
})

test('a single line restores selected text without opening PDF and supports manual copy', async ({
  page,
}) => {
  await page.addInitScript(() =>
    Object.defineProperty(navigator, 'clipboard', { value: undefined }),
  )
  await page.goto('/#US12500000B2?cite=1:20')
  await expect(page.locator('.folio output')).toHaveText('col. 1, l. 20')
  await expect
    .poll(() => page.evaluate(() => getSelection()?.toString()))
    .toBe('using artificial intelligence in predicting patient outcome to')
  await expect(page.getByRole('region', { name: 'PDF' })).toBeHidden()
  await page.getByRole('button', { name: 'Share citation' }).click()
  const field = page.getByLabel('Citation link to copy')
  await expect(field).toHaveValue(/#US12500000B2\?cite=1:20/)
  await expect(field).toBeFocused()
  await field.press('Escape')
  await expect(field).toHaveCount(0)
})

test('reject gaps, malformed links and editions without printed coordinates', async ({ page }) => {
  await page.goto('/#US12500000B2?cite=1:9-10')
  await expect(page.locator('.folio')).toContainText('No reliable match')
  await expect(page).not.toHaveURL(/cite=/)
  await expect(
    page.getByText('Share citation', { exact: true }).filter({ visible: true }),
  ).toHaveCount(0)
  await page.goto('/#US12500000B2?cite=1:20&cite=1:21')
  await expect(page.getByText(/Invalid citation link/)).toBeVisible()
  await expect(page).not.toHaveURL(/cite=/)
  await page.goto('/#US20040000001A1?cite=1:20')
  await expect(page.getByText(/Printed citations are unavailable/)).toBeVisible()
})

test('a same-column link survives reload until the reader scrolls away', async ({ page }) => {
  await page.goto('/#US12500000B2?cite=1:19-1:20')
  await expect(page.locator('.folio output')).toHaveText('col. 1, ll. 19-20')
  await expect(page).toHaveURL(/cite=1:19-20/)
  await page.reload()
  await expect(page.locator('.folio output')).toHaveText('col. 1, ll. 19-20')
  await expect
    .poll(() => page.locator('.reading').evaluate((el) => el.scrollTop))
    .toBeGreaterThan(0)
  await page.locator('.reading').evaluate((el) => (el.scrollTop = el.scrollHeight))
  await expect(page).not.toHaveURL(/cite=/)
})

test('approximate incoming coordinates stay qualified and cannot be reshared as exact', async ({
  page,
}) => {
  await page.goto('/#US8429346B1?cite=2:15')
  await expect(page.locator('.folio output')).toHaveText('≈ col. 2, l. 15')
  await expect(page.getByRole('button', { name: 'Share citation' })).toHaveCount(0)
  await expect(page).not.toHaveURL(/cite=/)
})

test('a second lookup with Auto-open PDF keeps its passage and URL after reflow', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 720 })
  await page.goto('/#US12500000B2?cite=1:20&drawing=4')
  await expect(page.locator('.folio output')).toHaveText('col. 1, l. 20')
  await page.getByLabel('Auto-open PDF').check()
  const input = page.getByLabel('Column and line')
  await input.fill('2:67-3:1')
  await input.press('Enter')
  await expect(page.locator('.folioMark').first()).toBeInViewport()
  await page.evaluate(() => new Promise<void>((resolve) =>
    requestAnimationFrame(() => requestAnimationFrame(() => resolve()))))
  await expect(page).toHaveURL(/cite=2:67-3:1.*view=text,drawings,pdf/)
  const inView = () => page.evaluate(() => {
    const box = getSelection()!.getRangeAt(0).getBoundingClientRect()
    const pane = document.querySelector('.reading')!.getBoundingClientRect()
    return box.top >= pane.top && box.top < pane.bottom
  })
  await expect.poll(inView).toBe(true)
  await page.reload()
  await expect(page.locator('.folio output')).toHaveText('col. 2, l. 67-col. 3, l. 1')
  await expect.poll(inView).toBe(true)
})
