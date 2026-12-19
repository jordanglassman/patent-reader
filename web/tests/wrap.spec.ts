import { expect, test } from '@playwright/test'

for (const pane of ['PDF', 'Drawings']) {
  test(
    pane + ' wraps on numbered buttons, content clicks, arrows and step buttons',
    async ({ page }) => {
      await page.goto('/#US12500000B2?view=text,drawings,pdf')
      const viewer = page.getByRole('region', { name: pane })
      const pdf = pane === 'PDF'
      const lastNumber = pdf ? '26' : '11'
      const kind = pdf ? 'Page' : 'Sheet'
      const numbers = viewer.locator('.figureNumbers button')
      const last = numbers.last()
      const first = numbers.first()
      const content = viewer.locator(pdf ? '.paper' : '.advance').last()
      const next = viewer.getByRole('button', { name: 'Next ' + kind })
      const back = viewer.getByRole('button', { name: 'Previous ' + kind })
      async function check(atEnd: boolean) {
        const selected = atEnd ? last : first
        await expect(selected).toHaveAttribute('aria-current', 'true')
        await expect(selected).toHaveText(atEnd ? lastNumber : '1')
        await expect(selected).toBeInViewport({ ratio: 0.95 })
        await expect(page).toHaveURL(
          pdf ? (atEnd ? /page=26&/ : /page=1&/) : atEnd ? /drawing=13&/ : /drawing=3&/,
        )
      }
      await last.click()
      await check(true)
      await expect(last).toHaveAttribute('title', /Wrap to .*1$/)
      await expect(content).toHaveAttribute('title', /Click to wrap/)
      await last.click()
      await check(false)
      await back.click()
      await check(true)
      await content.click()
      await check(false)
      await back.press('ArrowLeft')
      await check(true)
      await next.press('ArrowRight')
      await check(false)
      await last.click()
      await next.click()
      await check(false)
      if (pdf) {
        const input = viewer.getByLabel('Page number')
        await input.fill('0')
        await input.press('Enter')
        await check(false)
      }
    },
  )
}

test('a synthetic single drawing keeps both step buttons disabled', async ({ page }) => {
  await page.route('**/v1/documents', async (route) => {
    const response = await route.fetch()
    const json = await response.json()
    json.drawings.sheets = json.drawings.sheets.slice(0, 1)
    await route.fulfill({ response, json })
  })
  await page.goto('/#US12500000B2')
  const viewer = page.locator('.gallery')
  await expect(viewer.getByTitle('Next Sheet')).toBeDisabled()
  await expect(viewer.getByTitle('Previous Sheet')).toBeDisabled()
  await expect(viewer.locator('.advance')).not.toHaveAttribute('title', /Click/)
})
