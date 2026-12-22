import { expect, test, type Page } from '@playwright/test'

// Delay the cover response independently of the verified US12500000B2 sheets.
async function holdCover(page: Page) {
  let release!: () => void
  const gate = new Promise<void>((resolve) => {
    release = resolve
  })
  await page.route('**/representative', async (route) => {
    await gate
    await route.fulfill({
      json: {
        pdfSha256: 'b9f5b95efd9fbafb07c6f932871386c182755c78c7cbc4081d9edf54b300a4b7',
        match: { page: 4, box: [0.1, 0.1, 0.5, 0.5] }, // synthetic region
      },
    })
  })
  return async () => {
    release()
    await expect(page.locator('.gallery option').filter({ hasText: 'Representative' })).toHaveCount(
      1,
    )
  }
}

async function expectSheet(page: Page, number: number) {
  const img = page.locator('.gallery img')
  await expect(img).toHaveAttribute('alt', 'Drawing from page ' + number)
  await expect
    .poll(() => img.evaluate((el: HTMLImageElement) => el.naturalWidth))
    .toBeGreaterThan(0)
}

test('private drawing displays while cover matching is pending and follows a verified match', async ({
  page,
}) => {
  const resume = await holdCover(page)
  await page.goto('/?private=1')
  await page.getByLabel('Patent number or URL').fill('US12500000B2')
  await page.getByRole('button', { name: 'Open', exact: true }).click()
  await expectSheet(page, 3)
  await expect(page.locator('.gallery img')).toHaveAttribute('src', /^blob:/)
  await expect(page.locator('.coverBadge')).toHaveCount(0)
  await resume()
  await expectSheet(page, 4)
  await expect(page.locator('.coverBadge')).toBeVisible()
  await expect(page).not.toHaveURL(/US12500000/)
})

for (const action of ['zoom', 'navigate', 'link', 'text jump', 'rotate'] as const) {
  test('late cover preserves ' + action, async ({ page }) => {
    const resume = await holdCover(page)
    await page.goto('/#US12500000B2' + (action === 'link' ? '?drawing=6&sheet=full' : ''))
    const region = page.locator('.gallery')
    await expectSheet(page, action === 'link' ? 6 : 3)
    if (action === 'zoom') await region.getByTitle('Zoom in').click()
    if (action === 'navigate')
      await region.getByRole('button', { name: 'Fig. 4', exact: true }).click()
    if (action === 'text jump')
      await page
        .locator('#description-body .figureJump')
        .filter({ hasText: /FIG\. 4\s*$/i })
        .first()
        .click()
    if (action === 'rotate') await region.getByTitle('Rotate right 90°').click()
    await resume()
    await expectSheet(page, action === 'zoom' || action === 'rotate' ? 3 : 6)
    await expect(region.locator('.coverBadge')).toHaveCount(0)
    if (action === 'zoom') await expect(region.locator('.percent')).toHaveText('125%')
    if (action === 'link') await expect(page).toHaveURL(/drawing=6&sheet=full/)
    if (action === 'rotate')
      await expect(region.locator('.rotatedContent')).toHaveCSS('rotate', '90deg')
  })
}

test('failure of the first image does not hide a later verified sheet', async ({ page }) => {
  const resume = await holdCover(page)
  await page.route('**/sheet-3', (route) => route.fulfill({ status: 409 }))
  await page.goto('/#US12500000B2')
  await expect(page.locator('.gallery')).toContainText('could not be displayed')
  await resume()
  await expectSheet(page, 4)
  await expect(page.locator('.coverBadge')).toBeVisible()
})

test('zoom on a multi-figure sheet does not select an arbitrary figure', async ({ page }) => {
  await page.route('**/representative', (route) => route.abort())
  await page.goto('/#US20040000001A1?drawing=3')
  const region = page.locator('.gallery')
  await expectSheet(page, 3)
  await region.getByTitle('Zoom in').click()
  await expect(region.locator('.percent')).toHaveText('125%')
  await expect(page).not.toHaveURL(/figure=/)
})
