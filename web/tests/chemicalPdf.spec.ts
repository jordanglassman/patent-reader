import { test, expect } from '@playwright/test'

test.skip(!process.env.CHEMICAL_PDF_REPLAY, 'Requires an offline copy of the nine-document cache')

for (const [edition, pages] of [
  ['US20260382516A1', [97, 97, 97, 98, 98, 98]],
  ['US20260367509A1', [79, 79]],
  ['US20260358288A1', [13]],
] as const) {
  test(edition + ' uses reviewed PDF excerpts after one denial', async ({ page }) => {
    let transfers = 0
    await page.route('**/chemistry/*', async (route) => {
      if (route.request().method() === 'GET') return route.continue()
      transfers++
      await route.fulfill({ status: 403 })
    })
    await page.goto('/#' + edition + '?view=text')
    const items = page.locator('#claims-body .structure')
    for (const [i, number] of pages.entries()) {
      const item = items.nth(i)
      await item.scrollIntoViewIfNeeded()
      await expect(item.getByAltText('Chemical structure from PDF')).toBeVisible()
      await expect(item.getByRole('button')).toHaveAttribute(
        'title',
        new RegExp('PDF page ' + number),
      )
    }
    if (pages.length === 6) {
      await items.nth(6).scrollIntoViewIfNeeded()
      await expect(items.nth(6).locator('.missingStructure')).toHaveAttribute(
        'aria-label',
        /unavailable/,
      )
    }
    expect(transfers).toBe(1)
    await items.first().getByRole('button').press('Enter')
    await page.getByRole('dialog').getByRole('button', {name: /View in PDF|Check possible match/}).click()
    await expect(page.getByLabel('Page number', { exact: true })).toHaveValue(String(pages[0]))
  })
}

for (const edition of [
  'US11878977B2',
  'US10899736B2',
  'US12286443B2',
  'US20190233392A1',
  'US20200369669A1',
  'US20240300963A1',
]) {
  test(edition + ' retains the saved claim image', async ({ page }) => {
    const excerpts: string[] = []
    page.on('request', (req) => {
      if (/\/chemistry\/[^/]+\/pdf$/.test(req.url())) excerpts.push(req.url())
    })
    await page.goto('/#' + edition + '?view=text')
    const item = page.locator('#claims-body .structure').first()
    await item.scrollIntoViewIfNeeded()
    await expect(item.getByAltText('Chemical structure', { exact: true })).toBeVisible()
    expect(excerpts).toEqual([])
  })
}

test('automatic suggestion is distinct from a reviewed crop and opens its page', async ({
  page,
}) => {
  await page.route('**/chemistry/*', (route) =>
    route.request().method() === 'POST' ? route.fulfill({ status: 403 }) : route.continue(),
  )
  await page.goto('/#US11878977B2?view=text')
  const first = page.locator('#claims-body .structure').first()
  await first.scrollIntoViewIfNeeded()
  await expect(first.getByAltText('Possible structure · verify in PDF')).toBeVisible()
  const button = first.getByRole('button')
  await expect(button).toHaveAttribute('title', /Possible match.*PDF page 30/)
  await button.press('Enter')
  await page.getByRole('dialog').getByRole('button', {name: /View in PDF|Check possible match/}).click()
  await expect(page.getByLabel('Page number', { exact: true })).toHaveValue('30')
})

for (const [edition, claimPage, correctionPage] of [
  ['US11905292B2', 81, 82],
  ['US12364699B2', 45, 46],
] as const) {
  test(
    edition + ' keeps the issued crop and correction independently accessible',
    async ({ page }) => {
      test.skip(
        !process.env.CHEMICAL_CERTIFICATES,
        'Requires offline saved grants with corrections',
      )
      await page.route('**/chemistry/*', (route) =>
        route.request().method() === 'POST' ? route.fulfill({ status: 403 }) : route.continue(),
      )
      await page.goto('/#' + edition + '?view=text')
      const item = page.locator('#claims-body .structure').last()
      await item.scrollIntoViewIfNeeded()
      const correction = item.getByRole('button', { name: /Certificate of Correction/ })
      await expect(correction).toBeVisible()
      await expect(correction).toHaveAttribute('title', new RegExp('PDF page ' + correctionPage))
      await item.getByRole('button', { name: /Possible match/ }).press('Enter')
      await page.getByRole('dialog').getByRole('button', {name: /View in PDF|Check possible match/}).click()
      const number = page.getByLabel('Page number', { exact: true })
      await expect(number).toHaveValue(String(claimPage))
      await correction.press('Enter')
      await expect(number).toHaveValue(String(correctionPage))
      await expect(item.getByAltText('Possible structure · verify in PDF')).toBeVisible()
    },
  )
}

for (const [edition, start, end] of [
  ['US12780867B2', 117, 118],
  ['US20220213105A1', 64, 65],
  ['US20230024521A1', 35, 35],
] as const) {
  test(edition + ' displays both printed fragments and links the source', async ({ page }) => {
    const small = edition === 'US12780867B2'
    test.skip(
      !(small ? process.env.CHEMICAL_SMALL : process.env.CHEMICAL_SPLITS),
      'Requires the saved split chemistry document',
    )
    await page.route('**/chemistry/*', (route) =>
      route.request().method() === 'POST' ? route.fulfill({ status: 403 }) : route.continue(),
    )
    await page.goto('/#' + edition + '?view=text')
    const item = page.locator('#claims-body .structure').last()
    await item.scrollIntoViewIfNeeded()
    const img = item.getByAltText('Possible structure · verify in PDF')
    await expect(img).toBeVisible()
    expect(
      await img.evaluate((el: HTMLImageElement) => el.naturalHeight / el.naturalWidth),
    ).toBeGreaterThan(small ? 0.65 : start === end ? 3 : 1.8)
    const open = item.getByRole('button', { name: /Possible match/ })
    await expect(open.locator('.chemicalSource')).toHaveAttribute(
      'data-label',
      start === end ? /both columns.*35/ : new RegExp(start + '–' + end),
    )
    await open.press('Enter')
    await page.getByRole('dialog').getByRole('button', {name: /View in PDF|Check possible match/}).click()
    const number = page.getByLabel('Page number', { exact: true })
    await expect(number).toHaveValue(String(start))
    const continuation = item.getByRole('button', { name: /continuation/ })
    if (start !== end) {
      await expect(continuation).toHaveAttribute('title', new RegExp('PDF page ' + end))
      await continuation.press('Enter')
      await expect(number).toHaveValue(String(end))
    } else {
      await expect(continuation).toHaveCount(0)
    }
  })
}

test('description suggestions open the earlier occurrence, separate from claim 19', async ({
  page,
}) => {
  await page.route('**/chemistry/*', (route) =>
    route.request().method() === 'POST' ? route.fulfill({ status: 403 }) : route.continue(),
  )
  await page.goto('/#US20260358288A1?view=text')
  const first = page.locator('#description-body .structure').first()
  await first.scrollIntoViewIfNeeded()
  await expect(first.getByAltText('Possible structure · verify in PDF')).toBeVisible()
  const button = first.getByRole('button')
  await expect(button).toHaveAttribute('title', /Possible match.*PDF page 8$/)
  await button.press('Enter')
  await page.getByRole('dialog').getByRole('button', {name: /View in PDF|Check possible match/}).click()
  await expect(page.getByLabel('Page number', { exact: true })).toHaveValue('8')
})

for (const [edition, indices, pages] of [
  ['US20230181743A1', [29, 30], [167, 168]],
  ['US20260199255A1', [0, 2, 4], [52, 53, 54]],
] as const) {
  test(edition + ' opens full-width claim diagrams after a denial', async ({ page }) => {
    test.skip(!process.env.CHEMICAL_WIDE, 'Requires both saved full-width applications')
    await page.route('**/chemistry/*', (route) =>
      route.request().method() === 'POST' ? route.fulfill({ status: 403 }) : route.continue(),
    )
    await page.goto('/#' + edition + '?view=text')
    const items = page.locator('#claims-body .structure')
    for (const [i, index] of indices.entries()) {
      const item = items.nth(index)
      await item.scrollIntoViewIfNeeded()
      const image = item.getByAltText('Possible structure · verify in PDF')
      await expect(image).toBeVisible()
      await expect
        .poll(() => image.evaluate((img: HTMLImageElement) => img.naturalWidth))
        .toBeGreaterThan(500)
      const button = item.getByRole('button')
      await expect(button).toHaveAttribute(
        'title',
        new RegExp('Possible match.*PDF page ' + pages[i]),
      )
      await button.press('Enter')
      await page.getByRole('dialog').getByRole('button', {name: /View in PDF|Check possible match/}).click()
      await expect(page.getByLabel('Page number', { exact: true })).toHaveValue(String(pages[i]))
    }
  })
}

test('multipage certificate links both issued claim diagrams to its first page', async ({
  page,
}) => {
  test.skip(!process.env.CHEMICAL_MULTIPAGE, 'Requires the saved seven-page certificate')
  await page.route('**/chemistry/*', (route) =>
    route.request().method() === 'POST' ? route.fulfill({ status: 403 }) : route.continue(),
  )
  await page.goto('/#US12084453B2?view=text')
  const items = page.locator('#claims-body .structure')
  for (const index of [-3, -2]) {
    const item = items.nth(index)
    await item.scrollIntoViewIfNeeded()
    await expect(item.getByAltText('Possible structure · verify in PDF')).toBeVisible()
    const correction = item.getByRole('button', { name: /Certificate of Correction/ })
    await expect(correction).toHaveAttribute('title', /PDF page 114/)
    await item.getByRole('button', { name: /Possible match/ }).press('Enter')
    await page.getByRole('dialog').getByRole('button', {name: /View in PDF|Check possible match/}).click()
    const number = page.getByLabel('Page number', { exact: true })
    await expect(number).toHaveValue('111')
    await correction.press('Enter')
    await expect(number).toHaveValue('114')
  }
})

test('US11459333B2 retains both grouped claim images in order after a denial', async ({ page }) => {
  test.skip(!process.env.CHEMICAL_GROUPS, 'Requires the saved grouped grant')
  await page.route('**/chemistry/*', (route) =>
    route.request().method() === 'POST' ? route.fulfill({ status: 403 }) : route.continue(),
  )
  await page.goto('/#US11459333B2?view=text')
  const items = page.locator('#claims-body .structure')
  for (const [i, physical] of [31, 32].entries()) {
    const item = items.nth(i - 2)
    await item.scrollIntoViewIfNeeded()
    const image = item.getByAltText('Possible structure · verify in PDF')
    await expect(image).toBeVisible()
    await expect
      .poll(() => image.evaluate((el: HTMLImageElement) => el.naturalHeight))
      .toBeGreaterThan(550)
    const link = item.getByRole('button', { name: /Possible match/ })
    await expect(link).toHaveAttribute('title', new RegExp('PDF page ' + physical + '$'))
    await link.press('Enter')
    await page.getByRole('dialog').getByRole('button', {name: /View in PDF|Check possible match/}).click()
    await expect(page.getByLabel('Page number', { exact: true })).toHaveValue(String(physical))
  }
})

test('padded grant filenames retain uncertain PDF links after a denial', async ({ page }) => {
  test.skip(!process.env.CHEMICAL_PADDED, 'Requires the saved older grants')
  await page.route('**/chemistry/*', (route) =>
    route.request().method() === 'POST' ? route.fulfill({ status: 403 }) : route.continue(),
  )
  await page.goto('/#US9000161B2?view=text')
  const item = page.locator('#claims-body .structure').last()
  await item.scrollIntoViewIfNeeded()
  await expect(item.getByAltText('Possible structure · verify in PDF')).toBeVisible()
  const link = item.getByRole('button', { name: /Possible match/ })
  await expect(link).toHaveAttribute('title', /PDF page 112$/)
  await link.press('Enter')
  await page.getByRole('dialog').getByRole('button', {name: /View in PDF|Check possible match/}).click()
  await expect(page.getByLabel('Page number', { exact: true })).toHaveValue('112')
  await page.goto('/#US8309718B2?view=text')
  const unmatched = page.locator('.structure').last()
  await unmatched.scrollIntoViewIfNeeded()
  await expect(unmatched.locator('.missingStructure')).toBeVisible()
})

for (const [edition, pages] of [
  ['US11635686B2', [89, 90, 90]],
  ['US20050090529A1', [179, 180, 180, 181, 181, 182, 182, 183, 184, 184]],
  ['US20200048262A1', [195, 195]],
] as const) {
  test(edition + ' links each claim stack to its first physical page', async ({ page }) => {
    test.skip(!process.env.CHEMICAL_STACKS, 'Requires the saved grouped claims')
    await page.route('**/chemistry/*', (route) =>
      route.request().method() === 'POST' ? route.fulfill({ status: 403 }) : route.continue(),
    )
    await page.goto('/#' + edition + '?view=text')
    const items = page.locator('#claims-body .structure')
    for (const [i, physical] of pages.entries()) {
      const item = items.nth(i - pages.length)
      await item.scrollIntoViewIfNeeded()
      await expect(item.getByAltText('Possible structure · verify in PDF')).toBeVisible()
      const link = item.getByRole('button', { name: /Possible match/ })
      await expect(link).toHaveAttribute('title', new RegExp('PDF page ' + physical + '$'))
      await link.press('Enter')
      await page.getByRole('dialog').getByRole('button', {name: /View in PDF|Check possible match/}).click()
      await expect(page.getByLabel('Page number', { exact: true })).toHaveValue(String(physical))
    }
  })
}

test('variable print spacing keeps all four claim images linked to page 52', async ({ page }) => {
  test.skip(!process.env.CHEMICAL_SPACING, 'Requires the saved application with paired diagrams')
  await page.route('**/chemistry/*', (route) =>
    route.request().method() === 'POST' ? route.fulfill({ status: 403 }) : route.continue(),
  )
  await page.goto('/#US20260265235A1?view=text')
  const items = page.locator('#claims-body .structure')
  for (let i = -4; i < 0; i++) {
    const item = items.nth(i)
    await item.scrollIntoViewIfNeeded()
    const image = item.getByAltText('Possible structure · verify in PDF')
    await expect(image).toBeVisible()
    await expect
      .poll(() => image.evaluate((el: HTMLImageElement) => el.naturalHeight))
      .toBeGreaterThan(300)
    const link = item.getByRole('button', { name: /Possible match/ })
    await expect(link).toHaveAttribute('title', /PDF page 52$/)
    await link.press('Enter')
    await page.getByRole('dialog').getByRole('button', {name: /View in PDF|Check possible match/}).click()
    await expect(page.getByLabel('Page number', { exact: true })).toHaveValue('52')
  }
})
