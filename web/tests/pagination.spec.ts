import { test, expect } from '@playwright/test'

// Opt-in replay of the reviewed application manifests and their exact saved assets.
const replay = process.env.DRAWING_CACHE_REPLAY === '1'
for (const edition of ['US20110178063A1', 'US20240208972A1', 'US20200192223A1']) {
  test('PDF numbering and claim warnings stay separate for ' + edition, async ({ page }) => {
    test.skip(!replay, 'Requires the reviewed applications in the isolated offline reader cache')
    await page.goto('/#' + edition)
    await expect(page.locator('.noDrawingSheets')).toBeVisible()
    await expect(page.getByText(/drawing sequence could not be verified/)).toHaveCount(0)
    const notice = page.getByLabel('PDF page numbering')
    if (edition === 'US20200192223A1') {
      await expect(notice).toHaveCount(0)
      await expect(page.getByText(/Claim numbers are out of order/).first()).toBeVisible()
      return
    }
    await expect(notice).toContainText('Printed pages jump from 103 to 105')
    for (const [target, printed] of [[104, 103], [105, 105]]) {
      await page.getByRole('button', { name: 'PDF', exact: true }).click()
      const link = notice.getByRole('button', { name: `PDF page ${target} · printed ${printed}` })
      await expect(link).toHaveAttribute('title', new RegExp(`Open PDF page ${target}.*printed page ${printed}`))
      await link.press('Enter')
      await expect(page.getByLabel('Page number', { exact: true })).toHaveValue(String(target))
      await expect(page.locator('.pages figure').nth(target - 1).locator('canvas')).toBeInViewport()
    }
  })
}
