import { test, expect } from '@playwright/test'
import { reviewedFigures } from '../src/figureLabels'

test('single sheet, click advance, direct jumps, fitting and pane layouts', async ({ page }) => {
  await page.goto('/#US12500000B2')
  const region = page.getByRole('region', { name: 'Drawings' })
  const image = region.locator('img')
  const stage = region.locator('.drawingStage')
  const select = region.getByLabel('Jump to figure or sheet')
  const prev = region.getByTitle('Previous Sheet')
  const next = region.getByTitle('Next Sheet')
  await expect(image).toHaveAttribute('alt', 'Drawing from page 4')
  await expect(region.locator('.coverBadge')).toHaveText('Representative figure')
  await expect(select.locator('option:checked')).toHaveText('Fig. 2 · p. 4 · Representative')
  await expect(select.locator('option')).toHaveCount(11)
  await expect(region.locator('.figureNumbers button')).toHaveCount(11)
  await prev.click()
  await expect(region.locator('.coverBadge')).toHaveCount(0)
  await expect(prev).toHaveAttribute('title', /Wrap to Fig\. 11/)
  await image.click()
  await expect(image).toHaveAttribute('alt', 'Drawing from page 4')
  await prev.click()
  await expect(prev).toHaveAttribute('title', /Wrap to Fig\. 11/)
  await region.getByRole('button', { name: 'Fig. 4', exact: true }).click()
  await expect(region.locator('figcaption')).toContainText('Sheet 4 of 11')
  await select.selectOption({ label: 'Fig. 11 · p. 13' })
  await expect(next).toHaveAttribute('title', /Wrap to Fig\. 1/)
  await expect(region.getByTitle('Open published PDF')).toHaveAttribute('href', /#page=13$/)
  await prev.press('ArrowLeft')
  await expect(region.locator('figcaption')).toContainText('Sheet 10 of 11')
  for (const toggle of ['', 'PDF', 'Text', 'PDF', 'Text']) {
    if (toggle) await page.getByRole('button', { name: toggle, exact: true }).click()
    await expect(image).toHaveAttribute('alt', 'Drawing from page 12')
    await expect(region.locator('.figureNumbers [aria-current=true]')).toBeInViewport({
      ratio: 0.95,
    })
    await expect
      .poll(() =>
        region
          .locator('nav, .drawingTools')
          .evaluateAll((nodes) => nodes.every((n) => n.scrollWidth <= n.clientWidth)),
      )
      .toBe(true)
    expect((await next.boundingBox())!.height).toBeGreaterThanOrEqual(42)
    await image.evaluate((img: HTMLImageElement) => img.decode())
    const before = (await image.boundingBox())!
    await region.getByTitle('Zoom in').click()
    expect((await image.boundingBox())!.width).toBeGreaterThan(before.width * 1.2)
    await expect(region.locator('.percent')).toHaveText('125%')
    await region.getByTitle('Fit figure to window').click()
    await expect(region.locator('.percent')).toHaveText('100%')
    await expect
      .poll(() =>
        stage.evaluate(
          (el) => el.scrollWidth <= el.clientWidth && el.scrollHeight <= el.clientHeight,
        ),
      )
      .toBe(true)
    await expect(image).toBeInViewport({ ratio: 0.99 })
  }
})

test('different figure labels navigate to their shared sheet', async ({ page }) => {
  await page.goto('/#US12500000B2')
  await page.getByLabel('Cache', { exact: true }).selectOption('US20040000001A1')
  const viewer = page.locator('.gallery')
  await viewer.getByLabel('Jump to figure or sheet').selectOption({ label: 'Fig. 3 · p. 3' })
  await expect(viewer.locator('figcaption')).toContainText('Sheet 2 of 4')
  await viewer.getByRole('button', { name: 'Fig. 2' }).click()
  await expect(viewer.locator('img')).toHaveAttribute('alt', 'Drawing from page 3')
  await expect(page).toHaveURL(/drawing=3&figure=2/)
  await viewer.locator('img').click()
  await expect(viewer.locator('select option:checked')).toHaveText('Fig. 3 · p. 3')
  await expect(page).toHaveURL(/drawing=3&figure=3/)
  await viewer.getByTitle('Next Sheet').click()
  await expect(viewer.locator('select option:checked')).toHaveText('Fig. 4 · p. 4')
  await expect(page).not.toHaveURL(/figure=/)
  await viewer.getByTitle('Previous Sheet').click()
  await expect(viewer.locator('select option:checked')).toHaveText('Fig. 3 · p. 3')
})

test('unknown PDF revision uses sheet numbers and separate personal labels', async ({ page }) => {
  // Synthetic revision mismatch, no changes to the actual cache.
  await page.route('**/v1/documents', async (route) => {
    const response = await route.fetch()
    const json = await response.json()
    json.pdf.sha256 = '0'.repeat(64)
    await route.fulfill({ response, json })
  })
  await page.goto('/#US12500000B2')
  const viewer = page.locator('.gallery')
  await expect(viewer.locator('select option:checked')).toHaveText('Sheet 1 · p. 3')
  await expect(viewer.locator('.coverBadge')).toHaveCount(0)
  await viewer.getByTitle('Label figures on this sheet').click()
  await viewer.getByLabel('My figure numbers on this sheet').fill('1')
  await viewer.getByText('Save locally').click()
  await page.reload()
  await expect(viewer.locator('select option:checked')).toHaveText('My Fig. 1 · p. 3')
  await viewer.locator('img').click()
  await expect(viewer.locator('select option:checked')).toHaveText('Sheet 2 · p. 4')
})

test('long figure list keeps a lettered target visible in a narrow pane', async ({ page }) => {
  await page.goto('/#US12500000B2')
  const library = page.getByLabel('Cache', { exact: true })
  await expect(page.locator('.gallery')).toBeVisible()
  test.skip(
    !(await library.locator('option').filter({ hasText: 'US20230008565A1' }).count()),
    'Optional radar drawing fixture',
  )
  await page.setViewportSize({ width: 960, height: 760 })
  await library.selectOption('US20230008565A1')
  const viewer = page.locator('.gallery')
  await viewer.getByLabel('Jump to figure or sheet').selectOption({ label: 'Fig. 26C · p. 28' })
  await expect(viewer.locator('figcaption')).toContainText('Sheet 27 of 54')
  await expect(viewer.getByRole('button', { name: 'Fig. 26C' })).toBeInViewport({ ratio: 0.99 })
  await viewer.getByTitle('Next Sheet').click()
  await expect(viewer.locator('select option:checked')).toHaveText('Fig. 27 · p. 29')
})

test('a missing drawing has a retry and does not prevent advancing', async ({ page }) => {
  await page.route('**/sheet-4', (route) => route.abort(), { times: 1 })
  await page.goto('/#US12500000B2')
  const region = page.getByRole('region', { name: 'Drawings' })
  await expect(region.getByText(/could not be displayed/)).toBeVisible()
  await region.getByRole('button', { name: /Retry/i }).click()
  await expect
    .poll(() => region.locator('img').evaluate((img: HTMLImageElement) => img.naturalWidth))
    .toBeGreaterThan(0)
  await region.locator('img').click()
  await expect(region.locator('figcaption')).toContainText('Sheet 3 of 11')
})

test('wheel zoom follows the pointer only on the focused drawing', async ({ page }) => {
  await page.goto('/#US12500000B2')
  const viewer = page.locator('.gallery')
  const img = viewer.locator('img')
  const percent = viewer.locator('.percent')
  await img.evaluate((el: HTMLImageElement) => el.decode())
  const before = (await img.boundingBox())!
  const x = before.x + before.width * 0.4,
    y = before.y + before.height * 0.55
  await page.mouse.move(x, y)
  await page.mouse.wheel(0, 100)
  await expect(percent).toHaveText('125%')
  const after = (await img.boundingBox())!
  expect(Math.abs(after.x + after.width * 0.4 - x)).toBeLessThan(2)
  expect(Math.abs(after.y + after.height * 0.55 - y)).toBeLessThan(2)
  await page.mouse.wheel(0, -100)
  await expect(percent).toHaveText('100%')
  await page.locator('.reading').hover()
  await page.mouse.wheel(0, 120)
  await expect
    .poll(() => page.locator('.reading').evaluate((el) => el.scrollTop))
    .toBeGreaterThan(0)
  await expect(percent).toHaveText('100%')
  await page.evaluate(() => Object.defineProperty(document, 'hasFocus', { value: () => false }))
  expect(
    await img.evaluate((el) =>
      el.dispatchEvent(new WheelEvent('wheel', { deltaY: -100, bubbles: true, cancelable: true })),
    ),
  ).toBe(true)
  await expect(percent).toHaveText('100%')
})

test('dragging pans a zoomed drawing without consuming the next click', async ({ page }) => {
  await page.goto('/#US12500000B2')
  const viewer = page.locator('.gallery')
  const img = viewer.locator('img')
  await img.evaluate((el: HTMLImageElement) => el.decode())
  for (let i = 0; i < 4; i++) await viewer.getByTitle('Zoom in').click()
  const before = (await img.boundingBox())!
  const x = before.x + before.width / 2,
    y = before.y + before.height / 2
  await page.mouse.move(x, y)
  await page.mouse.down()
  await page.mouse.move(x + 65, y - 50, { steps: 8 })
  await page.mouse.up()
  const after = (await img.boundingBox())!
  expect(after.x - before.x).toBeCloseTo(65, 0)
  expect(after.y - before.y).toBeCloseTo(-50, 0)
  await expect(viewer.locator('figcaption')).toContainText('Sheet 2 of 11')
  await page.mouse.click(x, y)
  await expect(viewer.locator('figcaption')).toContainText('Sheet 3 of 11')
})

test('pan immediately at 100% and recenter using Fit or a sheet change', async ({ page }) => {
  await page.goto('/#US12500000B2')
  const viewer = page.locator('.gallery')
  const img = viewer.locator('img')
  await img.evaluate((el: HTMLImageElement) => el.decode())
  const before = (await img.boundingBox())!
  const x = before.x + before.width / 2,
    y = before.y + before.height / 2
  async function pan() {
    await page.mouse.move(x, y)
    await page.mouse.down()
    await page.mouse.move(x - 70, y + 45, { steps: 6 })
    await page.mouse.up()
    const after = (await img.boundingBox())!
    expect(after.x - before.x).toBeCloseTo(-70, 0)
    expect(after.y - before.y).toBeCloseTo(45, 0)
    await expect(viewer.locator('.percent')).toHaveText('100%')
    await expect(viewer.locator('figcaption')).toContainText('Sheet 2 of 11')
  }
  await pan()
  await viewer.getByTitle('Fit figure to window').click()
  expect(await img.boundingBox()).toEqual(before)
  await pan()
  await page.mouse.click(x, y)
  await expect(viewer.locator('figcaption')).toContainText('Sheet 3 of 11')
  const next = (await img.boundingBox())!
  expect(next.x + next.width / 2).toBeCloseTo(x, 0)
  expect(next.y + next.height / 2).toBeCloseTo(y, 0)
})

test('linked references reopen drawings without changing the patent text', async ({ page }) => {
  await page.goto('/#US12500000B2')
  const body = page.locator('#description-body')
  const ref = body
    .locator('.figureJump')
    .filter({ hasText: /FIG\. 4\s*$/i })
    .first()
  await expect(ref).toBeAttached()
  const text = await body.textContent()
  await page.getByRole('button', { name: 'Drawings', exact: true }).click()
  await ref.click()
  await expect(page.locator('.gallery img')).toHaveAttribute('alt', 'Drawing from page 6')
  expect(await body.textContent()).toBe(text)
})

test('synthetic shared sheet fits 4A and 4B and preserves manual overrides', async ({ page }) => {
  const sha = '0'.repeat(64)
  await page.route('**/v1/documents', async (route) => {
    const response = await route.fetch()
    const json = await response.json()
    json.pdf.sha256 = sha
    await route.fulfill({ response, json })
  })
  await page.route('**/figures/*', (route) => {
    const p = Number(route.request().url().split('/').pop())
    const figures =
      p === 3
        ? [
            { label: '4A', box: [0.2, 0.1, 0.6, 0.3] },
            { label: '4B', box: [0.2, 0.6, 0.6, 0.3] },
          ]
        : p < 6
          ? [{ label: '4', box: null }]
          : []
    return route.fulfill({ json: { pdfSha256: sha, page: p, figures } })
  })
  await page.goto('/#US12500000B2')
  const viewer = page.locator('.gallery')
  const img = viewer.locator('img')
  await img.evaluate((el: HTMLImageElement) => el.decode())
  for (const [label, center] of [
    ['4A', 0.25],
    ['4B', 0.75],
  ] as const) {
    await viewer.getByRole('button', { name: 'Detected Fig. ' + label }).click()
    await expect
      .poll(async () => {
        const rect = (await img.boundingBox())!
        const stage = (await viewer.locator('.drawingStage').boundingBox())!
        return Math.abs(rect.y + rect.height * center - stage.y - stage.height / 2)
      })
      .toBeLessThan(2)
    await expect(viewer.locator('.percent')).not.toHaveText('100%')
  }
  await viewer.getByTitle('Fit whole sheet').click()
  await expect(viewer.locator('.percent')).toHaveText('100%')
  await expect(page.locator('.figureJump').filter({ hasText: /FIG\. 4\s*$/i })).toHaveCount(0)
  await viewer.getByTitle('Label figures on this sheet').click()
  await viewer.getByLabel('My figure numbers on this sheet').fill('4')
  await viewer.getByText('Save locally').click()
  await expect(viewer.locator('select option:checked')).toHaveText('My Fig. 4 · p. 3')
  await expect(
    page
      .locator('.figureJump')
      .filter({ hasText: /FIG\. 4\s*$/i })
      .first(),
  ).toBeAttached()
})

test('US8429346B1 printed figure 3 links to the lower drawing on sheet 2', async ({ page }) => {
  await page.goto('/#US12500000B2')
  await page.getByLabel('Cache', { exact: true }).selectOption('US8429346B1')
  const viewer = page.locator('.gallery')
  await expect(viewer.getByRole('button', { name: 'Detected Fig. 3', exact: true })).toBeAttached({
    timeout: 15000,
  })
  const ref = page
    .locator('#description-body .figureJump')
    .filter({ hasText: /FIG\. 3\s*$/i })
    .first()
  await ref.click({ timeout: 15000 })
  await expect(viewer.locator('img')).toHaveAttribute('alt', 'Drawing from page 3')
  await expect(viewer.locator('.percent')).not.toHaveText('100%')
  await expect(viewer.locator('select option:checked')).toHaveText('Detected Fig. 3 · p. 3')
  await viewer.getByTitle('Fit whole sheet').click()
  await ref.press('Enter')
  await expect(viewer.locator('.percent')).not.toHaveText('100%')
})

test('a shared sheet opens at the matching region, with no extra entry', async ({ page }) => {
  await page.route('**/representative', (route) =>
    route.fulfill({
      json: {
        pdfSha256: 'a38dc649be73a31960264653bb8e6883162491bcb279b7efe596c7a1bf53fb95',
        match: { page: 3, box: [0.3, 0.65, 0.4, 0.2] },
      },
    }),
  )
  await page.route('**/figures/3', (route) =>
    route.fulfill({
      json: {
        pdfSha256: 'a38dc649be73a31960264653bb8e6883162491bcb279b7efe596c7a1bf53fb95',
        page: 3,
        figures: [
          { label: '2', box: [0.2, 0.1, 0.6, 0.3] },
          { label: '3', box: [0.2, 0.6, 0.6, 0.3] },
        ],
      },
    }),
  )
  await page.goto('/#US12500000B2')
  await page.getByLabel('Cache', { exact: true }).selectOption('US20040000001A1')
  const viewer = page.locator('.gallery')
  await expect(viewer.locator('select option:checked')).toHaveText('Fig. 3 · p. 3 · Representative')
  await expect(viewer.locator('option')).toHaveCount(6)
  await expect(viewer.locator('.percent')).not.toHaveText('100%')
  await viewer.getByRole('button', { name: 'Fig. 2', exact: true }).click()
  await expect(viewer.locator('.coverBadge')).toHaveCount(0)
  await viewer.getByRole('button', { name: 'Fig. 3', exact: true }).click()
  await expect(viewer.locator('.coverBadge')).toBeVisible()
  await page.goto('/#US20040000001A1?drawing=3')
  await expect(page).toHaveURL(/drawing=3&figure=3/)
  await expect(viewer.locator('.rotatedContent')).toHaveCSS('clip-path', /inset\(60%/)
  await viewer.getByTitle('Fit whole sheet').click()
  await expect(page).toHaveURL(/drawing=3&sheet=full/)
  await page.reload()
  await expect(viewer.getByTitle('Fit whole sheet')).toBeVisible()
  await expect(viewer.locator('.percent')).toHaveText('100%')
  await expect(viewer.locator('.rotatedContent')).toHaveCSS('clip-path', 'none')
  await viewer.getByTitle('Fit figure to window').click()
  await expect(page).toHaveURL(/drawing=3&figure=3/)
})
test('a failed cover comparison leaves the first sheet unmarked', async ({ page }) => {
  await page.route('**/representative', (route) => route.abort())
  await page.goto('/#US12500000B2')
  await expect(page.locator('.gallery img')).toHaveAttribute('alt', 'Drawing from page 3')
  await expect(page.locator('.coverBadge')).toHaveCount(0)
})

test('synthetic single sheet uses detected figure order and restores a late label', async ({
  page,
}) => {
  await page.route('**/v1/documents', async (route) => {
    const response = await route.fetch()
    const json = await response.json()
    json.pdf.sha256 = '0'.repeat(64)
    json.drawings.sheets = json.drawings.sheets.slice(0, 1)
    await route.fulfill({ response, json })
  })
  await page.route('**/representative', (route) => route.abort())
  await page.route('**/figures/3', (route) =>
    route.fulfill({
      json: {
        pdfSha256: '0'.repeat(64),
        page: 3,
        figures: [
          { label: '1', box: [0.2, 0.1, 0.6, 0.3] },
          { label: '2B', box: [0.2, 0.6, 0.6, 0.3] },
        ],
      },
    }),
  )
  await page.goto('/#US12500000B2?drawing=3')
  const viewer = page.locator('.gallery')
  const next = viewer.getByTitle('Next Sheet')
  const back = viewer.getByTitle('Previous Sheet')
  await expect(viewer.locator('option')).toHaveCount(2)
  await expect(next).toBeEnabled()
  await expect(back).toBeEnabled()
  await next.click()
  await expect(page).toHaveURL(/drawing=3&figure=2B/)
  await next.click()
  await expect(page).toHaveURL(/drawing=3&figure=1/)
  await back.click()
  await expect(page).toHaveURL(/drawing=3&figure=2B/)
  let release!: () => void
  const wait = new Promise<void>((resolve) => {
    release = resolve
  })
  await page.route('**/figures/3', async (route) => {
    await wait
    await route.fallback()
  })
  await page.reload()
  await expect(viewer).toBeVisible()
  await expect(page).toHaveURL(/figure=2B/)
  release()
  await expect(viewer.locator('select option:checked')).toContainText('Detected Fig. 2B')
  await expect(viewer.locator('.percent')).not.toHaveText('100%')
  await viewer.getByTitle('Fit whole sheet').click()
  await expect(page).not.toHaveURL(/figure=/)
  await back.click()
  await expect(page).toHaveURL(/drawing=3&figure=1/)
  await next.press('ArrowRight')
  await expect(page).toHaveURL(/drawing=3&figure=2B/)
  await back.press('ArrowLeft')
  await viewer.locator('select').selectOption({ index: 1 })
  await expect(page).toHaveURL(/drawing=3&figure=2B/)
  await viewer.getByTitle('Label figures on this sheet').click()
  await viewer.getByLabel('My figure numbers on this sheet').fill('5 6')
  await viewer.getByText('Save locally').click()
  await next.click()
  await expect(page).not.toHaveURL(/figure=/)
})

test('US20260384463A1 page link recognizes the cover flowchart as Fig. 1', async ({ page }) => {
  await page.goto('/#home')
  const library = page.getByLabel('Cache', { exact: true })
  await expect(library.locator('option').nth(1)).toBeAttached()
  test.skip(!(await library.locator('option').filter({ hasText: 'US20260384463A1' }).count()), 'Requires saved publication')
  await page.goto('/#US20260384463A1?page=1&drawing=2&view=text,drawings,pdf')
  const viewer = page.getByRole('region', { name: 'Drawings' })
  await expect(viewer.locator('.coverBadge')).toHaveText('Representative figure')
  await expect(viewer.locator('option:checked')).toHaveText('Fig. 1 · p. 2 · Representative')
  await expect(viewer.locator('option')).toHaveCount(3)
  await expect(page.getByLabel('Page number')).toHaveValue('1')
  await viewer.getByTitle('Next Sheet').click()
  await expect(viewer.locator('option:checked')).toHaveText('Fig. 2 · p. 3')
  await expect(viewer.locator('.coverBadge')).toHaveCount(0)
})


test('both reviewed US20260384463A1 captures identify the same three figures', () => {
  for (const digest of [
    '46857a7bc8a4728ed9be48510e9b055d6a1044d73d09ac0a49e7fdaca7c27ef7',
    '8cb87e16f7ab029d3164784439db56dca38914da07375ea57245005fb389d651',
  ]) {
    expect([1, 2, 3, 4, 5].map((page) => reviewedFigures(digest, page))).toEqual([
      [], ['1'], ['2'], ['3'], [],
    ])
  }
})
