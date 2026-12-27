import { test, expect } from '@playwright/test'

test.skip(!process.env.CHEMISTRY_REPLAY, 'Requires isolated saved chemistry cache')

test('saved grant loads only visible images, links the scan and marks copied gaps', async ({
  page,
}) => {
  await page.addInitScript(() => {
    Object.defineProperty(navigator, 'clipboard', {
      value: {
        writeText: async (value: string) => {
          document.body.dataset.copied = value
        },
      },
    })
  })
  const requests: string[] = []
  page.on('request', (req) => {
    if (req.url().includes('/chemistry/') || req.url().includes('googleapis.com'))
      requests.push(req.url())
  })
  await page.goto('/#US11597701B2?view=text')
  const claims = page.locator('#claims-body')
  await expect(page.locator('.chemical')).toHaveCount(403)
  await expect(page.locator('.warning')).toHaveCount(0)
  await expect(page.locator('.copyAll')).toHaveAttribute('title', /Chemical images are omitted/)
  const diagram = page.locator('#description-body .structure').first()
  await diagram.scrollIntoViewIfNeeded()
  for (const [i, target] of [3,7,7,7,7,8,9,9].entries()) {
    const structure = page.locator('#description-body .structure').nth(i)
    await structure.scrollIntoViewIfNeeded()
    await structure.locator('img').click()
    await expect(page.getByRole('dialog')).toHaveCount(0)
    await expect(page.locator('.paper[data-page="' + target + '"]')).toBeInViewport({ratio:0.4})
    await expect(page.getByLabel('Page number', {exact:true})).toHaveValue(String(target))
  }
  await diagram.getByRole('button', {name:'Enlarge chemical structure'}).click()
  const viewer = page.getByRole('dialog', {name: 'Chemical structure'})
  await expect(viewer).toBeVisible()
  await expect(viewer.getByText(/View in PDF.*3/)).toBeVisible()
  await viewer.getByRole('button', {name:'Zoom in'}).click()
  await expect(viewer.getByText('150%')).toBeVisible()
  const viewport = viewer.locator('.chemicalViewport')
  await expect.poll(() => viewport.evaluate(el => el.scrollLeft)).toBeGreaterThan(0)
  const before = await viewport.evaluate(el => el.scrollLeft)
  await viewport.hover()
  await page.mouse.down()
  await page.mouse.move(600,450,{steps:3})
  await page.mouse.up()
  await expect.poll(() => viewport.evaluate(el => el.scrollLeft)).not.toBe(before)
  await expect(viewer.locator('button:not([title])')).toHaveCount(0)
  await viewer.getByRole('button', {name:'Fit image to viewer'}).click()
  await expect(viewer.getByText('100%')).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(viewer).toHaveCount(0)
  const first = claims.locator('.structure').first()
  await first.scrollIntoViewIfNeeded()
  await expect(first.locator('img')).toBeVisible()
  expect(await first.locator('img').evaluate((im: HTMLImageElement) => im.naturalWidth)).toBe(900)
  const button = first.locator('button[data-page]')
  await expect(button).toHaveAttribute('title', /PDF page 201/)
  await button.press('Enter')
  await expect(page.locator('.paper[data-page="201"]')).toBeInViewport({ratio:0.4})
  await expect(page.getByLabel('Page number', { exact: true })).toHaveValue('201')
  for (const image of await claims.locator('.chemical').all()) {
    await image.scrollIntoViewIfNeeded()
    await expect(image.locator('img')).toBeVisible()
  }
  const symbol = claims.locator('.chemical.symbol img').first()
  await symbol.click()
  await expect(page.getByLabel('Page number', { exact: true })).toHaveValue('202')
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await claims.getByRole('button', {name:'Enlarge chemical symbol'}).first().click()
  const symbolViewer = page.getByRole('dialog', {name:'Chemical symbol'})
  await expect(symbolViewer).toBeVisible()
  await symbolViewer.getByRole('button', {name:'Close image'}).click()
  await expect(claims.locator('.chemical button[data-page]')).toHaveCount(6)
  expect(await claims.locator('.chemical button[data-page]').evaluateAll((items) =>
    items.map((item) => item.getAttribute('data-page')),
  )).toEqual(['201', '201', '202', '202', '203', '203'])
  await expect(page.locator('.warning')).toHaveCount(0)
  await page.locator('.copyAll').click()
  await expect
    .poll(() =>
      page.evaluate(
        () => document.body.dataset.copied?.match(/Chemical structure omitted/g)?.length,
      ),
    )
    .toBe(387)
  expect(
    await page.evaluate(
      () => document.body.dataset.copied?.match(/Chemical symbol omitted/g)?.length,
    ),
  ).toBe(16)
  expect(await page.evaluate(() => document.body.dataset.copied)).toContain('Chemical images are omitted')
  expect(requests.length).toBeLessThan(30)
  expect(requests.some((url) => url.includes('googleapis.com'))).toBe(false)
})

test('saved grant opens the PDF and links inline symbols by occurrence', async ({ page }) => {
  await page.goto('/#US11597701B2')
  const number = page.getByLabel('Page number', { exact: true })
  await expect(number).toBeVisible()
  await expect(page.locator('.noDrawingSheets')).toHaveText('This document has no drawing sheets.')
  await page.getByRole('button', {name:'Drawings', exact:true}).click()
  await expect(page.locator('.pane .notice', {hasText:'This document has no drawing sheets.'})).toBeVisible()
  await page.getByRole('button', {name:'Drawings', exact:true}).click()
  await page.getByRole('button', {name:'PDF', exact:true}).click()
  await expect(number).toBeHidden()
  const symbols = page.locator('.chemical.symbol')
  const pages = [24,49,49,50,50,56,56,57,57,70,186,187,188,191,202,203]
  await expect(symbols).toHaveCount(pages.length)
  for (const [i, target] of pages.entries()) {
    const symbol = symbols.nth(i)
    await symbol.scrollIntoViewIfNeeded()
    const jump = symbol.locator('button[data-page]')
    await expect(jump).toHaveAttribute('title', new RegExp('PDF page ' + target + '$'))
    await jump.press('Enter')
    await expect(number).toBeVisible()
    await expect(number).toHaveValue(String(target))
    await expect(symbol.locator('button:not([title])')).toHaveCount(0)
  }
})

test('denied application stops transfers and keeps verified PDF links', async ({ page }) => {
  let posts = 0
  await page.route('**/chemistry/*', async (route) => {
    if (route.request().method() === 'GET') return route.continue()
    posts++
    await route.fulfill({ status: 403 })
  })
  await page.goto('/#US20260382726A1?view=text')
  await expect(page.locator('.chemical')).toHaveCount(150)
  const items = page.locator('#claims-body .chemical')
  for (const item of await items.all()) {
    await item.scrollIntoViewIfNeeded()
    await expect(item.getByRole('button')).toHaveAttribute('title', /PDF page 6[67]/)
    await expect(item.locator('.missingStructure')).toBeVisible()
  }
  await items.last().getByRole('button').click()
  await expect(page.getByLabel('Page number', { exact: true })).toHaveValue('67')
  expect(posts).toBe(1)
})

test('private chemistry uses only session routes and cannot see the regular image cache', async ({
  page,
}) => {
  const urls: string[] = []
  page.on('request', (req) => {
    if (req.url().includes('/chemistry/')) urls.push(new URL(req.url()).pathname)
  })
  await page.goto('/?private=1')
  const input = page.getByLabel('Patent number or URL')
  await input.fill('US11597701B2')
  const mapping = page.waitForResponse((r) => r.url().endsWith('/folio'), { timeout: 80000 })
  await input.press('Enter')
  const first = page.locator('#claims-body .chemical').first()
  await first.scrollIntoViewIfNeeded()
  await expect(first.locator('button[data-page]')).toHaveAttribute('title', /page 201/)
  await expect(first.locator('.missingStructure')).toHaveAttribute('aria-label', /unavailable/)
  expect(urls.length).toBeGreaterThan(1)
  expect(urls.every((url) => url.startsWith('/v1/private/'))).toBe(true)
  expect(page.url()).not.toContain('US11597701B2')
  expect((await mapping).status()).toBe(200)
})

test('saved grant finds repeated formulas without reviewed page metadata', async ({page}) => {
  await page.route('**/chemistry/index', async route => {
    const response = await route.fetch()
    const json = await response.json()
    for (const entry of Object.values(json) as {page:number|null}[]) entry.page = null
    await route.fulfill({response,json})
  })
  await page.goto('/#US11597701B2')
  for (const [i, target] of [3,7].entries()) {
    const structure = page.locator('#description-body .structure').nth(i)
    await structure.scrollIntoViewIfNeeded()
    const button = structure.locator('button[data-location]')
    await button.locator('img').click({timeout:15000})
    await expect(button).toHaveAttribute('data-location', 'Possible match · Check PDF p. ' + target, {timeout:6000})
    await expect(page.locator('.paper[data-page="' + target + '"]')).toBeInViewport({ratio:0.4})
  }
})

test('saved grant retains cache access after denial and holds position on an unmatchable image', async ({ page }) => {
  let posts = 0
  let cacheReads = 0
  await page.route('**/chemistry/*', route => {
    if (route.request().method() === 'GET') return route.continue()
    posts++
    return route.fulfill({status:403})
  })
  await page.route('**/chemistry/*/cached', route => {
    cacheReads++
    // Synthetic blank image with no usable strokes.
    if (route.request().url().endsWith('/EMI-C00011/cached'))
      return route.fulfill({contentType:'image/png', body:Buffer.from(
        'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII=','base64')})
    return route.continue()
  })
  await page.goto('/#US11597701B2')
  const figures = page.locator('.chemical.structure')
  await figures.first().scrollIntoViewIfNeeded()
  await expect.poll(() => posts).toBe(1)
  const claim = page.locator('#claims-body .structure').first()
  await claim.scrollIntoViewIfNeeded()
  await claim.locator('img').click()
  const number = page.getByLabel('Page number', {exact:true})
  await expect(number).toHaveValue('201')
  const blank = figures.nth(9)
  await blank.scrollIntoViewIfNeeded()
  const btn = blank.locator('button[data-location]')
  await btn.locator('img').click()
  await expect(btn).toHaveAttribute('data-location', /No reliable match/)
  await expect(number).toHaveValue('201')
  await expect(page.locator('.paper[data-page="201"]')).toBeInViewport({ratio:0.4})
  expect(cacheReads).toBeGreaterThan(1)
  expect(posts).toBe(1)
})

test('saved grant checks grouped fragments and distinguishes Structure 30 from 30b', async ({page}) => {
  // Never fetch upstream. The first refusal exercises subsequent cache-only navigation.
  await page.route('**/chemistry/*', r => r.request().method() === 'POST'
    ? r.fulfill({status:403}) : r.continue())
  await page.goto('/#US11597701B2')
  const structures = page.locator('.chemical.structure')
  await structures.first().scrollIntoViewIfNeeded()
  await expect(structures.first().locator('.missingStructure')).toHaveAttribute('aria-label', /unavailable/)
  for (const [ordinal, target] of [[14,12],[108,43]]) {
    const item = structures.nth(ordinal-1)
    await item.scrollIntoViewIfNeeded()
    await item.locator('img').click()
    await expect(item.locator('button[data-location]')).toHaveAttribute('data-location','Possible match · Check PDF p. '+target)
    await expect(page.locator('.paper[data-page="'+target+'"]')).toBeInViewport({ratio:0.4})
  }
})

test('saved grant uses captions and cached neighbors for the 18 ambiguous images', async ({ page }) => {
  test.setTimeout(90000)
  // Previously audited start pages, in reader order. Start out of sequence
  // so success cannot depend on having clicked neighboring images already.
  const targets = [
    [77,37], [16,15], [17,16], [20,20], [21,21], [32,28], [36,29],
    [49,32], [50,32], [60,34], [61,34], [63,34], [64,35], [71,36],
    [75,36], [76,37], [78,37], [79,37],
  ]
  let posts = 0
  await page.route('**/chemistry/*', route => {
    if (route.request().method() === 'GET') return route.continue()
    posts++
    return route.fulfill({status:403})
  })
  await page.goto('/#US11597701B2')
  const items = page.locator('.chemical.structure')
  await items.first().scrollIntoViewIfNeeded()
  await expect.poll(() => posts).toBe(1)
  for (const [position, expected] of targets) {
    const item = items.nth(position-1)
    await expect(async () => {
      await item.scrollIntoViewIfNeeded()
      await expect(item.locator('img')).toBeVisible({timeout:500})
    }).toPass({timeout:10000})
    const button = item.locator('button[data-location]')
    await button.press('Enter')
    await expect(button).toHaveAttribute('data-location','Possible match · Check PDF p. '+expected)
    await expect(page.locator('.paper[data-page="'+expected+'"]')).toBeInViewport({ratio:0.4})
  }
  expect(posts).toBe(1)
})

test('saved grant leaves the PDF in place without cached neighbors for a tie', async ({page}) => {
  await page.route('**/chemistry/*', r => r.request().method() === 'POST'
    ? r.fulfill({status:403}) : r.continue())
  await page.route('**/chemistry/*/cached', r => r.request().url().endsWith('/EMI-C00078/cached')
    ? r.continue() : r.fulfill({status:404}))
  await page.goto('/#US11597701B2')
  const items = page.locator('.chemical.structure')
  await items.first().scrollIntoViewIfNeeded()
  await expect(items.first().locator('.missingStructure')).toHaveAttribute('aria-label', /unavailable/)
  const item = items.nth(76)
  await item.scrollIntoViewIfNeeded()
  await item.locator('img').click()
  await expect(item.locator('button[data-location]')).toHaveAttribute('data-location', /No reliable match/)
  await expect(page.getByLabel('Page number', {exact:true})).toHaveValue('1')
})
