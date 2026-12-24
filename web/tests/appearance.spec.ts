import { test, expect } from '@playwright/test'

test('all six themes preserve the reading position and System follows the OS', async ({ page }) => {
  await page.goto('/#US12500000B2')
  await expect(page.locator('.brand')).toContainText('Cited References')
  await expect(page.locator('.brand small')).toHaveText('a better patent reader')
  await expect(page).toHaveTitle('CR · US 12,500,000 B2')
  await page.getByLabel('Jump to claim').selectOption({ label: 'Claim 12' })
  await expect(page).toHaveURL(/claim-12/)
  // Wait for the representative drawing to join the claim in the reader URL.
  await expect(page).toHaveURL(/drawing=4.*claim-12/)
  const position = page.url()
  const claim = page.locator('.claim').nth(11)
  await page.getByRole('button', { name: 'Appearance' }).click()
  const menu = page.getByRole('dialog', { name: 'Appearance' })
  const colors = new Set()
  for (const name of ['Classic', 'Paper', 'Soft Gray', 'Dark', 'Midnight', 'High Contrast']) {
    const choice = menu.getByRole('button', { name, exact: true })
    await choice.click()
    await expect(choice).toHaveAttribute('aria-pressed', 'true')
    await expect(claim).toBeInViewport()
    await expect(page).toHaveURL(position)
    colors.add(
      await page.evaluate(() =>
        [
          getComputedStyle(document.documentElement).backgroundColor,
          getComputedStyle(document.querySelector('article')!).color,
        ].join('/'),
      ),
    )
  }
  expect(colors.size).toBe(6)
  await page.emulateMedia({ colorScheme: 'dark' })
  await menu.getByRole('button', { name: 'System' }).click()
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark')
  await page.emulateMedia({ colorScheme: 'light' })
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'classic')
  await page.reload()
  await page.emulateMedia({ colorScheme: 'dark' })
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark')
})

test('PDF and drawing filters are independent and persist only in regular tabs', async ({
  page,
}) => {
  await page.goto('/#US12500000B2')
  await page.getByRole('button', { name: 'PDF', exact: true }).click()
  const palette = page.getByRole('button', { name: 'Appearance', exact: true })
  await palette.click()
  await page.getByRole('button', { name: 'Dark', exact: true }).click()
  const pdf = page.locator('.paper canvas').first()
  const image = page.locator('.gallery img')
  await expect(pdf).toHaveCSS('filter', 'none')
  await page.getByLabel('Drawings appearance').selectOption('inverted')
  await expect(image).toHaveCSS('filter', /invert\(1\)/)
  await expect(pdf).toHaveCSS('filter', 'none')
  await page.getByLabel('PDF appearance').selectOption('warm')
  await expect(pdf).toHaveCSS('filter', /sepia/)
  await page.keyboard.press('Escape')
  await page.reload()
  await expect(image).toHaveCSS('filter', /invert/)
  await expect(pdf).toHaveCSS('filter', /sepia/)
  await palette.click()
  await page.screenshot({ path: '../runs/appearance-dark.png' })
  await page.keyboard.press('Escape')
  await page.getByRole('button', { name: 'Private', exact: true }).click()
  await expect(page.getByLabel('Patent number or URL')).toBeEnabled()
  await palette.click()
  await expect(page.getByLabel('PDF appearance')).toHaveValue('warm')
  await page.getByLabel('PDF appearance').selectOption('dim')
  await page.getByRole('button', { name: 'Paper', exact: true }).click()
  await page.keyboard.press('Escape')
  await page.getByRole('button', { name: 'End private session' }).click()
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark')
  await palette.click()
  await expect(page.getByLabel('PDF appearance')).toHaveValue('warm')
})

test('narrow screens keep appearance controls reachable', async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 740 })
  await page.goto('/#US12500000B2')
  await expect(page.locator('article')).toBeVisible()
  await page.getByRole('button', { name: 'Appearance' }).click()
  const menu = page.getByRole('dialog', { name: 'Appearance' })
  await menu.getByRole('button', { name: 'Paper', exact: true }).click()
  await expect(menu).toBeInViewport({ ratio: 0.99 })
  expect(await menu.evaluate((el) => el.scrollWidth <= el.clientWidth)).toBe(true)
  await page.screenshot({ path: '../runs/appearance-paper.png' })
})

test('inverted PDF keeps the same Folio highlight geometry and original canvas', async ({
  page,
}) => {
  await page.goto('/#US12500000B2')
  await expect(page.getByRole('button', { name: 'Explain citation coverage' })).toBeVisible()
  await page.getByLabel('Auto-open PDF').check()
  const lookup = page.getByLabel('Column and line')
  await lookup.fill('1:20')
  await lookup.press('Enter')
  const mark = page.locator('.folioMark').first()
  await expect(mark).toBeInViewport()
  const canvas = page.locator('.paper').nth(13).locator('canvas')
  await expect
    .poll(() => canvas.evaluate((el) => (el as HTMLCanvasElement).width))
    .toBeGreaterThan(0)
  const before = await mark.boundingBox()
  const pixel = () =>
    canvas.evaluate((el) =>
      Array.from((el as HTMLCanvasElement).getContext('2d')!.getImageData(1, 1, 1, 1).data),
    )
  const original = await pixel()
  await page.getByRole('button', { name: 'Appearance' }).click()
  await page.getByLabel('PDF appearance').selectOption('inverted')
  await expect(canvas).toHaveCSS('filter', /invert/)
  await expect(mark).toHaveCSS('mix-blend-mode', 'normal')
  expect(await mark.boundingBox()).toEqual(before)
  expect(await pixel()).toEqual(original)
})
