import { plainNumerals } from '../src/plainNumerals'
import { test, expect } from '@playwright/test'

test('saved US12500000B2 numeral 200 tracks the drawing and leaves figure links intact', async ({ page }) => {
  const requests: string[] = []
  page.on('request', (r) => {
    if (r.url().includes('numerals=')) requests.push(r.url())
  })
  await page.goto('/#US12500000B2?drawing=4')
  const first = page.locator('.numeral').filter({ hasText: /^200$/ }).first()
  await expect(first).toBeAttached()
  await expect(page.locator('.figure_link .numeral, .claim .numeral, math .numeral')).toHaveCount(0)
  expect(requests).toHaveLength(0)
  await first.click()
  const marked = page.locator('.numeral[aria-pressed=true]')
  expect((await marked.allTextContents()).length).toBeGreaterThan(2)
  expect((await marked.allTextContents()).every((v) => v === '200')).toBeTruthy()
  const box = page.locator('.numeralBox').first()
  await expect(box).toBeVisible({ timeout: 15000 })
  expect(requests[0]).toContain('/figures/4?numerals=true')
  const drawing = page.getByRole('region', { name: 'Drawings' })
  await drawing.getByTitle('Rotate right 90°').click()
  await drawing.getByTitle('Zoom in').click()
  const rect = await drawing.locator('img').boundingBox()
  const hit = await box.boundingBox()
  expect((hit!.y - rect!.y) / rect!.height).toBeCloseTo(0.807, 1)
  expect((hit!.x - rect!.x) / rect!.width).toBeCloseTo(0.766, 1)
  const other = page.locator('.numeral').filter({ hasText: /^202$/ }).first()
  await other.press('Enter')
  await expect(first).toHaveAttribute('aria-pressed', 'false')
  await expect(other).toHaveAttribute('aria-pressed', 'true')
  await page.keyboard.press('Escape')
  await expect(marked).toHaveCount(0)
  await expect(box).toHaveCount(0)
})

test('wrong PDF identity cannot supply a highlight', async ({ page }) => {
  await page.route('**/figures/*?numerals=true', (route) =>
    route.fulfill({
      json: {
        pdfSha256: 'bad',
        page: 4,
        numerals: [{ label: '200', box: [0.1, 0.2, 0.1, 0.1] }],
      },
    }),
  )
  await page.goto('/#US12500000B2?drawing=4')
  const ref = page.locator('.numeral').filter({ hasText: /^200$/ }).first()
  await ref.click()
  await expect(page.locator('.numeralBar')).toContainText('Incomplete scan')
  await expect(page.locator('.numeralBox')).toHaveCount(0)
  await page.getByTitle('Clear reference highlights (Escape)').click()
  await expect(page.locator('.numeralBar')).toHaveCount(0)
})

test('synthetic sheet matches open hidden drawings and wrap without changing source text', async ({
  page,
}) => {
  await page.route('**/figures/*?numerals=true', (route) => {
    const sheet = Number(new URL(route.request().url()).pathname.split('/').pop())
    return route.fulfill({
      json: {
        pdfSha256: 'b9f5b95efd9fbafb07c6f932871386c182755c78c7cbc4081d9edf54b300a4b7',
        page: sheet,
        numerals: [5, 6].includes(sheet) ? [{ label: '200', box: [0.2, 0.3, 0.1, 0.1] }] : [],
      },
    })
  })
  await page.goto('/#US12500000B2?drawing=4')
  const body = page.locator('#description-body')
  const ref = body.locator('.numeral').filter({ hasText: /^200$/ }).first()
  const before = await body.textContent()
  await page.getByRole('button', { name: 'Drawings', exact: true }).click()
  await ref.click()
  const bar = page.locator('.numeralBar')
  await expect(bar).toContainText('2 possible matches')
  await expect(bar).not.toContainText('Scanning')
  for (const sheet of [5, 6, 5]) {
    await bar.getByText('Next match').click()
    await expect(page.locator('.gallery img')).toHaveAttribute('alt', 'Drawing from page ' + sheet)
    await expect(page.locator('.numeralBox')).toHaveCount(1)
  }
  await ref.click()
  await expect(bar).toHaveCount(0)
  expect(await body.textContent()).toBe(before)
})

test('saved US5044980A links unbolded callouts and keeps the description unchanged', async ({ page }) => {
  await page.goto('/#US5044980A?drawing=2')
  const body = page.locator('#description-body')
  const refs = body.locator('.numeral').filter({ hasText: /^46$/ })
  const text = await body.textContent()
  expect(await refs.count()).toBeGreaterThan(1)
  await expect(body.locator('b .numeral')).toHaveCount(0)
  await refs.first().click()
  await expect(page.locator('.numeralBox').first()).toBeVisible({ timeout: 12000 })
  await expect(body.locator('.numeral[aria-pressed=true]')).toHaveCount(await refs.count())
  expect(await body.textContent()).toBe(text)
  await expect(body.locator('.figureJump .numeral, .figure_link .numeral')).toHaveCount(0)
})

test('saved US5279576A supports lettered lists and unmarked part names', async ({ page }) => {
  await page.goto('/#US5279576A')
  const body = page.locator('#description-body')
  for (const value of ['3a', '7', '11']) {
    await expect(
      body
        .locator('.numeral')
        .filter({ hasText: new RegExp('^' + value + '$') })
        .first(),
    ).toBeAttached()
  }
})

test('two scales recover 210 and 218 without duplicate marks on page 4', async ({ page }) => {
  await page.goto('/#US12500000B2?drawing=4')
  for (const value of ['210', '218']) {
    const ref = page
      .locator('.numeral')
      .filter({ hasText: new RegExp('^' + value + '$') })
      .first()
    await expect(ref).toBeAttached()
    await ref.click()
    await expect(page.locator('.numeralBox')).toHaveCount(1, { timeout: 12000 })
  }
})

test('synthetic plain references exclude figure numbers, dates and measurements', () => {
  const text =
    'FIG. 4, connector 42, 42a and 142, claim 4, a bore 3.5 mm, layer 4 nm, line 1-3, step 2 of FIG. 9 and system 200.'
  expect(plainNumerals(text).map((hit) => hit.value)).toEqual(['42', '42a', '142', '2', '200'])
  expect(plainNumerals('In 1999, the temperature was 20°C, with a gap of 15 mm.')).toEqual([])
})
