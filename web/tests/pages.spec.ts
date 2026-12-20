import { test, expect } from '@playwright/test'

test('PDF pans at fit and zoom, anchors the wheel and advances only on click', async ({ page }) => {
  await page.goto('/#US12500000B2')
  await page.getByRole('button', { name: 'PDF', exact: true }).click()
  const pdf = page.getByRole('region', { name: 'PDF' })
  const first = pdf.locator('canvas').first()
  const number = pdf.getByLabel('Page number')
  await expect(first).toBeInViewport({ ratio: 0.99 })
  const before = (await first.boundingBox())!
  const x = before.x + before.width * 0.4,
    y = before.y + before.height * 0.55
  async function drag() {
    const box = (await first.boundingBox())!
    await page.mouse.move(x, y)
    await page.mouse.down()
    await page.mouse.move(x + 55, y - 42, { steps: 6 })
    await page.mouse.up()
    const after = (await first.boundingBox())!
    expect(after.x - box.x).toBeCloseTo(55, 0)
    expect(after.y - box.y).toBeCloseTo(-42, 0)
    await expect(number).toHaveValue('1')
  }
  await drag()
  await pdf.getByTitle('Fit page to window').click()
  await expect.poll(async () => Math.abs((await first.boundingBox())!.x - before.x)).toBeLessThan(2)
  await page.mouse.move(x, y)
  await page.mouse.wheel(0, 100)
  await expect(pdf.locator('.percent')).toHaveText('125%')
  const zoomed = (await first.boundingBox())!
  expect(Math.abs(zoomed.x + zoomed.width * 0.4 - x)).toBeLessThan(2)
  expect(Math.abs(zoomed.y + zoomed.height * 0.55 - y)).toBeLessThan(2)
  await drag()
  await page.mouse.move(x, y)
  await page.mouse.wheel(0, -100)
  await expect(pdf.locator('.percent')).toHaveText('100%')
  await page.mouse.click(x, y)
  await expect(number).toHaveValue('2')
  await pdf.getByTitle('Previous Page').click()
  await expect(number).toHaveValue('1')
  await expect(pdf.getByTitle('Previous Page')).toHaveAttribute('title', /Wrap to Page 26/)
  await page.evaluate(() => Object.defineProperty(document, 'hasFocus', { value: () => false }))
  expect(
    await first.evaluate((el) =>
      el.dispatchEvent(new WheelEvent('wheel', { deltaY: 100, bubbles: true, cancelable: true })),
    ),
  ).toBe(true)
  await expect(pdf.locator('.percent')).toHaveText('100%')
})

test('PDF navigation and Fit follow the page through three, two and one pane', async ({ page }) => {
  await page.goto('/#US12500000B2')
  await page.getByRole('button', { name: 'PDF', exact: true }).click()
  const pdf = page.getByRole('region', { name: 'PDF' })
  const number = pdf.getByLabel('Page number')
  await pdf.getByLabel('Jump to PDF page').selectOption('26')
  await expect(pdf.getByTitle('Next Page')).toHaveAttribute('title', /Wrap to Page 1/)
  await pdf.getByRole('button', { name: 'Page 23', exact: true }).click()
  await pdf.getByRole('button', { name: 'Next Page', exact: true }).click()
  await expect(number).toHaveValue('24')
  await pdf.getByRole('button', { name: 'Next Page', exact: true }).press('ArrowLeft')
  await expect(number).toHaveValue('23')
  for (const toggle of ['', 'Drawings', 'Text', 'Text', 'Drawings']) {
    if (toggle) await page.getByRole('button', { name: toggle, exact: true }).click()
    await expect(pdf.locator('.figureNumbers [aria-current=true]')).toBeInViewport({ ratio: 0.95 })
    await expect(pdf.locator('canvas').nth(22)).toBeInViewport({ ratio: 0.99 })
    await expect(number).toHaveValue('23')
    await expect
      .poll(() =>
        pdf
          .locator('nav, .tools')
          .evaluateAll((els) => els.every((el) => el.scrollWidth <= el.clientWidth)),
      )
      .toBe(true)
    await pdf.getByTitle('Zoom in').click()
    await pdf.getByTitle('Fit page to window').click()
    await expect(pdf.locator('canvas').nth(22)).toBeInViewport({ ratio: 0.99 })
  }
  await pdf.locator('.pages').evaluate((el) => (el.scrollTop += el.clientHeight))
  await expect(number).toHaveValue('24')
})

test('rotation fits only the selected sheet or page and survives navigation', async ({ page }) => {
  await page.goto('/#US12500000B2')
  await page.getByRole('button', { name: 'PDF', exact: true }).click()
  for (const [name, kind, selector] of [
    ['Drawings', 'Sheet', 'img'],
    ['PDF', 'Page', 'canvas'],
  ]) {
    const pane = page.getByRole('region', { name })
    const image = pane.locator(selector).first()
    await expect(image).toBeInViewport({ ratio: 0.98 })
    const landscape = () => image.evaluate(el => {
      const box = el.getBoundingClientRect()
      return box.width > box.height
    })
    await pane.getByTitle('Rotate right 90°').click()
    await expect.poll(landscape).toBe(true)
    await expect(image).toBeInViewport({ ratio: 0.98 })
    await pane.getByTitle('Next ' + kind).click()
    const next = kind === 'Sheet' ? image : pane.locator(selector).nth(1)
    await expect(next).toBeInViewport({ ratio: 0.98 })
    expect((await next.boundingBox())!.height).toBeGreaterThan((await next.boundingBox())!.width)
    await pane.getByTitle('Previous ' + kind).click()
    await expect.poll(landscape).toBe(true)
    await pane.getByTitle('Rotate left 90°').click()
    await expect.poll(landscape).toBe(false)
  }
})
