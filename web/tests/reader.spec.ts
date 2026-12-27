import { test, expect } from '@playwright/test'

test('document text opens at the smallest size and cycles back to it', async ({ page }) => {
  await page.goto('/#US12500000B2')
  const article = page.locator('article')
  await expect(article).toHaveCSS('font-size', '16px')
  for (const size of [18, 20, 22, 16]) {
    await page.getByTitle('Text size').click()
    await expect(article).toHaveCSS('font-size', size + 'px')
  }
})

test('offline reader', async ({ page }) => {
  const errors: string[] = []
  page.on('console', (m) => {
    if (m.text().includes('Unable to decode image')) errors.push(m.text())
  })
  page.on('pageerror', (e) => errors.push(e.message))
  page.on('request', (r) => {
    if (!r.url().startsWith('http://127.0.0.1:8153/')) errors.push(r.url())
  })
  await page.goto('/#US12500000B2')
  const text = page.getByRole('region', { name: 'Text' })
  const drawings = page.getByRole('region', { name: 'Drawings' })
  const pdf = page.getByRole('region', { name: 'PDF' })
  await expect(text.locator('.claim')).toHaveCount(18)
  await expect(page.locator('header')).not.toContainText(/Online|Offline/)
  await expect(drawings.locator('img')).toHaveCount(1)
  await expect(drawings.locator('option')).toHaveCount(11)
  const toggle = page.getByRole('button', { name: 'PDF', exact: true })
  await expect(toggle).toHaveAttribute('aria-pressed', 'false')
  await expect(pdf).toBeHidden()
  await expect(page.getByRole('separator')).toHaveCount(1)
  const textWidth = (await text.boundingBox())!.width
  const drawingWidth = (await drawings.boundingBox())!.width
  expect(textWidth / (textWidth + drawingWidth)).toBeCloseTo(0.6, 2)
  await toggle.click()
  await expect(pdf).toBeVisible()
  await expect(pdf.locator('canvas')).toHaveCount(26)
  await expect
    .poll(() =>
      pdf
        .locator('canvas')
        .first()
        .evaluate((el: HTMLCanvasElement) => el.width),
    )
    .toBe(1700)
  await expect
    .poll(() =>
      pdf
        .locator('canvas')
        .first()
        .evaluate((el: HTMLCanvasElement) => {
          const data = el.getContext('2d')!.getImageData(0, 0, el.width, el.height).data
          for (let i = 0; i < data.length; i += 40)
            if (data[i] < 80 && data[i + 3] > 200) return true
          return false
        }),
    )
    .toBe(true)
  await page.screenshot({ path: '../runs/reader.png' })
  await text.getByRole('button', { name: 'description', exact: true }).click()
  const paragraphs = text.locator('#description .paragraph')
  await expect(paragraphs).toHaveCount(108)
  const selection = await paragraphs.evaluateAll((nodes) => {
    const r = document.createRange()
    r.setStartBefore(nodes[0])
    r.setEndAfter(nodes[1])
    const s = getSelection()!
    s.removeAllRanges()
    s.addRange(r)
    return nodes.slice(0, 2).every((n) => s.toString().includes(n.textContent!.trim()))
  })
  expect(selection).toBe(true)
  await drawings.getByTitle('Next Sheet').click()
  await expect(drawings.locator('figcaption')).toContainText('Sheet 3 of 11')
  await expect(drawings.locator('figcaption')).toContainText('PDF page 5')
  await pdf.getByLabel('Page number').fill('15')
  await pdf.getByLabel('Page number').press('Enter')
  await expect(pdf.getByLabel('Page number')).toHaveValue('15')
  await paragraphs.last().evaluate((el) => el.scrollIntoView())
  for (const name of ['abstract', 'description', 'claims']) {
    await text.getByRole('button', { name, exact: true }).click()
    await expect(text.locator('#' + name + ' h2')).toBeInViewport()
  }
  const selector = text.getByLabel('Jump to claim')
  await expect(selector.locator('option')).toHaveText([
    'Jump to claim',
    ...Array.from({ length: 18 }, (_, i) => 'Claim ' + (i + 1)),
  ])
  await selector.selectOption({ label: 'Claim 12' })
  await expect(text.locator('.claim').nth(11)).toBeInViewport()
  for (const divider of await page.getByRole('separator').all()) {
    await divider.press('ArrowRight')
    await page.waitForTimeout(250)
    await expect(text.locator('.claim').nth(11)).toBeInViewport()
    await expect(drawings.locator('figcaption')).toContainText('Sheet 3 of 11')
    await expect(pdf.getByLabel('Page number')).toHaveValue('15')
  }
  await page.getByLabel('Cache', { exact: true }).selectOption('US20040000001A1')
  await expect(text.locator('.label')).toHaveCount(24)
  await expect(text.locator('.label').first()).toHaveText('[0001]')
  await expect(text.locator('.claim')).toHaveCount(10)
  await expect(drawings.locator('figcaption')).toContainText('Sheet 1 of 4')
  await expect(pdf).toBeHidden()
  await toggle.click()
  await expect(pdf.locator('canvas')).toHaveCount(7)
  expect(errors).toEqual([])
})

test('page zoom, dragging and last page', async ({ page }) => {
  await page.goto('/#US12500000B2')
  await page.getByRole('button', { name: 'PDF', exact: true }).click()
  const pdf = page.getByRole('region', { name: 'PDF' })
  const pageNumber = pdf.getByLabel('Page number')
  await pageNumber.fill('20')
  await pageNumber.press('Enter')
  await expect(pageNumber).toHaveValue('20')
  await pdf.getByTitle('Zoom in').click()
  await page.waitForTimeout(250)
  await expect(pageNumber).toHaveValue('20')
  const splitter = page.getByRole('separator').last()
  const rect = (await splitter.boundingBox())!
  await page.mouse.move(rect.x + 3, rect.y + 150)
  await page.mouse.down()
  await page.mouse.move(rect.x - 110, rect.y + 150, { steps: 8 })
  await page.mouse.up()
  await expect(pageNumber).toHaveValue('20')
  await pageNumber.fill('26')
  await pageNumber.press('Enter')
  await expect(pageNumber).toHaveValue('26')
  await pdf.getByTitle('Fit width').click()
  await page.waitForTimeout(250)
  await expect(pageNumber).toHaveValue('26')
  await page.getByRole('button', { name: 'Drawings', exact: true }).click()
  await page.waitForTimeout(250)
  await expect(pageNumber).toHaveValue('26')
})

test('preserves reviewed equation, table, chemical and grouped claim structure', async ({
  page,
}) => {
  await page.goto('/#US12500000B2')
  const library = page.getByLabel('Cache', { exact: true })
  await library.selectOption('US20260100000A1')
  await expect(page.locator('math')).toHaveCount(14)
  await expect(page.locator('math').first().locator('mfrac')).toHaveCount(1)
  await expect(page.locator('math').first().locator('msub')).toHaveCount(1)
  await expect(page.locator('.warning')).toHaveCount(0)
  await expect(page.locator('#description .label')).toHaveText(
    Array.from({ length: 157 }, (_, i) => '[' + String(i + 1).padStart(4, '0') + ']'),
  )
  await library.selectOption('US20020000001A1')
  await expect(page.locator('table')).toHaveCount(2)
  await expect(page.locator('table').last().locator('td').last()).toHaveAttribute('colspan', '3')
  await library.selectOption('US20010000001A1')
  await expect(page.locator('#description .label')).toHaveText(
    Array.from({ length: 37 }, (_, i) => '[' + String(i + 1).padStart(4, '0') + ']'),
  )
  await expect(page.locator('.warning')).toHaveCount(0)
  await expect(
    page.locator('.paragraph').filter({ hasText: '[0029]' }).locator('sub').first(),
  ).toBeVisible()
  await expect(page.locator('.noDrawingSheets')).toHaveText('This document has no drawing sheets.')
  await expect(page.getByLabel('Page number', {exact:true})).toBeVisible()
  await page.getByRole('button', {name:'Drawings', exact:true}).click()
  await expect(page.locator('.pane .notice', {hasText:'This document has no drawing sheets.'})).toBeVisible()
  await library.selectOption('US20050000001A1')
  await page.getByLabel('Jump to claim').selectOption({ label: 'Claim 8-10' })
  await expect(page.locator('.claim').nth(7)).toHaveText('8-10. (Cancelled)')
})

test('open equivalent identifiers, report misses and keep the active record', async ({ page }) => {
  await page.goto('/#US12500000B2')
  const input = page.getByLabel('Patent number or URL')
  await expect(page.locator('article h1')).toBeVisible()
  for (const key of ['US 12,500,000', 'https://patents.google.com/patent/US12500000B2/en']) {
    await input.fill(key)
    await input.press('Enter')
    await expect(input).toHaveValue('')
    await expect(page.locator('.bar strong')).toHaveAttribute('title', 'US12500000B2')
  }
  await input.fill('US1A')
  await input.press('Enter')
  await expect(page.getByRole('alert')).toContainText('not cached')
  await expect(page.locator('.bar strong')).toHaveAttribute('title', 'US12500000B2')
})

test('58-page grant renders the first and final page', async ({ page }) => {
  page.on('console', (m) => {
    if (m.type() === 'warning' || m.type() === 'error') console.log(m.text().slice(0, 150))
  })
  await page.goto('/#US12500000B2')
  const library = page.getByLabel('Cache', { exact: true })
  await expect(library.locator('option').nth(1)).toBeAttached()
  test.skip(
    !(await library.locator('option').filter({ hasText: 'US8734792B2' }).count()),
    'requires the cached 58-page grant',
  )
  await library.selectOption('US8734792B2')
  await expect(page.locator('.bar strong')).toHaveAttribute('title', 'US8734792B2')
  await page.getByRole('button', { name: 'PDF', exact: true }).click()
  const pdf = page.getByRole('region', { name: 'PDF' })
  await expect(pdf.locator('figure')).toHaveCount(58)
  await expect(page.locator('article u')).toHaveText(['C', 'H', 'O', 'P'])
  await expect(page.locator('.warning')).toHaveCount(0)
  for (const n of [1, 58]) {
    await pdf.getByLabel('Page number').fill(String(n))
    await pdf.getByLabel('Page number').press('Enter')
    await expect
      .poll(() =>
        pdf
          .locator('figure')
          .nth(n - 1)
          .evaluate((el) => {
            const canvas = el.querySelector('canvas')
            if (!canvas?.width) return false
            const data = canvas
              .getContext('2d')!
              .getImageData(0, 0, canvas.width, canvas.height).data
            return data.some((v, i) => i % 4 === 0 && v < 80 && data[i + 3] > 200)
          }),
      )
      .toBe(true)
  }
})

test('a failed browser canvas renders from the same cached PDF', async ({ page }) => {
  await page.addInitScript(() => {
    const getContext = HTMLCanvasElement.prototype.getContext
    Object.defineProperty(HTMLCanvasElement.prototype, 'getContext', {
      value: function (...args: unknown[]) {
        if (this.closest('.paper')) throw new Error('Simulated canvas failure')
        return Reflect.apply(getContext, this, args)
      },
    })
  })
  await page.goto('/#US12500000B2')
  await page.getByRole('button', { name: 'PDF', exact: true }).click()
  const pdf = page.getByRole('region', { name: 'PDF' })
  await expect(pdf.locator('figure')).toHaveCount(26)
  for (const n of [1, 26]) {
    await pdf.getByLabel('Page number').fill(String(n))
    await pdf.getByLabel('Page number').press('Enter')
    const image = pdf.getByRole('img', { name: 'PDF page ' + n, exact: true })
    await expect(image).toHaveAttribute('src', new RegExp('/pdf/pages/' + n + '$'))
    await expect.poll(() => image.evaluate((el: HTMLImageElement) => el.naturalHeight)).toBe(2400)
  }
  await expect(pdf.getByText(/unavailable/i)).toHaveCount(0)
})

test('one click copies an actionable report for the archived warning revision', async ({
  page,
}) => {
  // Isolate the clipboard so a test never overwrites a user's clipboard.
  await page.addInitScript(() => {
    Object.defineProperty(navigator, 'clipboard', {
      value: {
        writeText: async (text: string) => {
          document.body.dataset.report = text
        },
      },
    })
  })
  await page.goto('/#US12500000B2')
  const library = page.getByLabel('Cache', { exact: true })
  await expect(library.locator('option').nth(1)).toBeAttached()
  test.skip(
    !(await library.locator('option').filter({ hasText: 'US20230008565A1' }).count()),
    'requires cached warning example',
  )
  // Replay the old serialized diagnostics against the updated UI.
  const revision = 'b41c5b4e5fda48713bd9c17a76af125378ced2f2aa8c8b11857c525cb71cbfef'
  const href = '/v1/documents/US20230008565A1/' + revision + '/text'
  const old = await page.request.get(href)
  test.skip(!old.ok(), 'original revision unavailable')
  const archived = await old.json()
  // Finish any offline cache upgrade before timing the banner interaction.
  const response = await page.request.post('/v1/documents', {
    data: { identifier: 'US20230008565A1', mode: 'cached' },
  })
  expect(response.ok()).toBeTruthy()
  const record = await response.json()
  await page.route('**/v1/documents', async (route) => {
    if (route.request().postDataJSON().identifier !== record.edition) return route.continue()
    record.revision = revision
    record.text = {
      ...record.text,
      href,
      version: archived.revision,
      warnings: ['check_list_label', 'unsupported_element'],
    }
    record.status.text = 'review'
    await route.fulfill({ response, json: record })
  })
  await library.selectOption('US20230008565A1')
  const banner = page.locator('.warning')
  await expect(banner).toContainText('0294, 0295')
  await expect(banner).toContainText('equation formatting')
  await expect(banner).not.toContainText('text needs review')
  await banner.getByRole('button', { name: 'Copy bug report' }).click()
  await expect(banner.getByRole('button', { name: 'Copied', exact: true })).toHaveAttribute(
    'title',
    'Copy the bug report again',
  )
  const copied = await page.locator('body').getAttribute('data-report')
  for (const part of [
    'US20230008565A1',
    'check_list_label × 2',
    '0294, 0295',
    'unsupported_element × 107',
    'mstyle × 92',
    'malignmark × 8',
    'maligngroup × 7',
    '/html/body/',
    'Cache revision',
    'google-html-2',
    'Reproduce',
    'Expected',
    'Cited References bug report — US20230008565A1',
  ])
    expect(copied).toContain(part)
  expect(copied).not.toMatch(/Codex|Please reproduce|regression test|Start with the saved|Keep ODP|Never invent/i)
  expect(copied).not.toContain('Doppler frequency')
  expect(copied).not.toContain('US12500000B2')
  await page.screenshot({ path: '../runs/reader-warning.png' })
})

test('clipboard denial leaves a selected report for the failed lookup, without URL parameters', async ({
  page,
}) => {
  await page.addInitScript(() => {
    Object.defineProperty(navigator, 'clipboard', {
      value: {
        writeText: async () => {
          throw new Error('denied')
        },
      },
    })
  })
  await page.goto('/#US12500000B2')
  await expect(page.locator('.bar strong')).toHaveAttribute('title', 'US12500000B2')
  const input = page.getByLabel('Patent number or URL')
  await input.fill('https://patents.google.com/patent/US1A/en?q=private')
  await input.press('Enter')
  const alert = page.getByRole('alert')
  await alert.getByText('Copy bug report').click()
  const report = alert.getByLabel('Bug report')
  await expect(report).toBeVisible()
  const selected = await report.evaluate((el: HTMLTextAreaElement) =>
    el.value.slice(el.selectionStart, el.selectionEnd),
  )
  expect(selected).toContain('US1A')
  expect(selected).toContain('HTTP 404')
  expect(selected).not.toMatch(/Please reproduce|regression test|Keep ODP|Never invent/i)
  expect(selected).not.toContain('US12500000B2')
  expect(selected).not.toContain('private')
})

test('reviewed radar equations and paragraph labels', async ({ page }) => {
  await page.goto('/#US12500000B2')
  const library = page.getByLabel('Cache', { exact: true })
  await expect(library.locator('option').nth(1)).toBeAttached()
  test.skip(
    !(await library.locator('option').filter({ hasText: 'US20230008565A1' }).count()),
    'requires cached radar publication',
  )
  await library.selectOption('US20230008565A1')
  const math = page.locator('article math')
  await expect(math).toHaveCount(121)
  await expect(page.locator('.warning')).toHaveCount(0)
  await expect(page.locator('math mstyle[displaystyle=true]')).toHaveCount(91)
  await expect(page.locator('math mstyle[mathvariant=bold]')).toHaveCount(1)
  await expect(page.locator('math span, math mfenced')).toHaveCount(0)
  for (const label of ['[0294]', '[0295]']) {
    const paragraph = page.locator('.paragraph').filter({ hasText: label })
    await expect(paragraph).toHaveCount(1)
    await expect(paragraph.locator('.label')).toHaveText(label)
    await expect(paragraph.locator('sub').first()).toHaveText('s_cfar')
  }
  const sum = math.first().locator('munderover').first()
  await expect(sum.locator(':scope > *')).toHaveCount(3)
  const positions = await sum.evaluate((el) =>
    [...el.children].map((child) => child.getBoundingClientRect().top),
  )
  expect(positions[1]).toBeGreaterThan(positions[0])
  expect(positions[2]).toBeLessThan(positions[0])
  const f5 = math.nth(67)
  await expect(f5.locator('mtd')).toHaveCount(7)
  await expect(f5.locator('mtd').first()).toHaveCSS('text-align', 'left')
  await expect(f5.locator('mo[fence=true]').first()).toHaveText('[')
  expect(
    await page
      .locator('math mfrac,math msub,math msup')
      .evaluateAll((nodes) => nodes.filter((n) => n.children.length !== 2).length),
  ).toBe(0)
  await page.getByRole('button', { name: 'Drawings', exact: true }).click()
  for (const index of [0, 18, 67])
    await math.nth(index).screenshot({ path: '../runs/radar-' + index + '.png' })
})

test('multi-page list labels preserve repeated definitions and equation continuations', async ({
  page,
}) => {
  await page.goto('/#US12500000B2')
  const library = page.getByLabel('Cache', { exact: true })
  await expect(library.locator('option').nth(1)).toBeAttached()
  test.skip(
    !(await library.locator('option').filter({ hasText: 'US20230176187A1' }).count()),
    'requires cached multi-page list example',
  )
  await library.selectOption('US20230176187A1')
  await expect(page.locator('.bar strong')).toHaveAttribute('title', 'US20230176187A1')
  const paragraphs = page.locator('#description .paragraph')
  const labels = await paragraphs.locator('.label').allTextContents()
  for (const n of [53, 54, 55, 56, 57, 58, 79, 80, 81, 82, 83, 84, 85, 86, 87, 88, 89]) {
    expect(labels.filter((label) => label.trim() === '[00' + n + ']')).toHaveLength(1)
  }
  await expect(paragraphs.filter({ hasText: 'α: frequency sweep rate' })).toHaveCount(3)
  for (const label of ['[0087]', '[0088]', '[0089]']) {
    await expect(paragraphs.filter({ hasText: label }).locator('math')).toHaveCount(1)
  }
  await expect(paragraphs.filter({ hasText: '[0087]' })).toContainText('is satisfied,')
  await expect(page.locator('.warning')).toHaveCount(0)
})

test('description menu follows source headings and jumps within text', async ({ page }) => {
  await page.goto('/#US12500000B2')
  const menu = page.getByLabel('Jump to description subsection')
  await expect(menu).toBeVisible()
  const headings = page.locator('#description h3')
  expect(await menu.locator('option:enabled').allTextContents()).toEqual(
    (await headings.allTextContents()).map((t) => t.trim().replace(/\s+/g, ' ')),
  )
  for (const label of ['BRIEF DESCRIPTION OF THE DRAWINGS', 'SUMMARY']) {
    await menu.selectOption({ label })
    await expect(page.getByRole('heading', { name: label, exact: true })).toBeInViewport()
    await expect(menu).toHaveValue('')
  }
  await page.getByRole('button', { name: 'description', exact: true }).click()
  await expect(page.locator('#description h2')).toBeInViewport()
  await page.getByLabel('Cache', { exact: true }).selectOption('US20040000001A1')
  await menu.selectOption({ label: 'SUMMARY OF THE INVENTION' })
  await expect(
    page.getByRole('heading', { name: 'SUMMARY OF THE INVENTION', exact: true }),
  ).toBeInViewport()
})

test('a conflicting PDF explains why both panes lack content', async ({ page }) => {
  await page.route('**/v1/documents', async (route) => {
    const response = await route.fetch()
    const json = await response.json()
    delete json.pdf
    delete json.drawings
    json.status.pdf = json.status.drawings = 'missing'
    json.errors = { pdf: 'ConflictingEdition' }
    json.complete = false
    await route.fulfill({ response, json })
  })
  await page.goto('/#US12500000B2')
  const warning = page.locator('.warning')
  await expect(warning).toContainText('PDF cover to US')
  await expect(warning).toContainText('The PDF and drawings are hidden')
  await expect(page.getByRole('region', { name: 'Text' })).toBeVisible()
  await expect(page.locator('.previewLabel')).toHaveCount(0)
})

test('unrecognized cover shows dated preview and keeps it out of citation and drawing tools', async ({
  page,
}) => {
  // Synthetic manifest using actual cached bytes to exercise the fallback UI.
  const requests: string[] = []
  await page.route('**/v1/documents', async (route) => {
    const response = await route.fetch()
    const json = await response.json()
    json.preview = json.pdf
    delete json.pdf
    delete json.drawings
    json.status.pdf = json.status.drawings = 'missing'
    json.errors = { pdf: 'UnrecognizedHeader' }
    json.complete = false
    await route.fulfill({ response, json })
  })
  page.on('request', (r) => requests.push(r.url()))
  await page.goto('/#US12500000B2')
  const warning = page.locator('.warning')
  await expect(warning).toContainText('Published 2025-12-16')
  await expect(warning).toContainText('expected first-page location')
  await expect(page.locator('.previewLabel')).toBeVisible()
  await expect(page.getByRole('region', { name: 'Text' })).toBeVisible()
  await expect(page.locator('.pdfViewer canvas')).toHaveCount(26)
  await expect(page.locator('.folio')).toHaveCount(0)
  await expect(page.getByTitle('Open published PDF')).toHaveCount(0)
  await expect(page.getByRole('region', { name: 'Drawings' })).toHaveCount(0)
  expect(requests.some((url) => /\/(folio|representative|figures\/\d+)$/.test(url))).toBeFalsy()
})

test('unsupported drawing layout retains the verified PDF with a dated explanation', async ({
  page,
}) => {
  await page.route('**/v1/documents', async (route) => {
    const response = await route.fetch()
    const json = await response.json()
    delete json.drawings
    json.status.drawings = 'missing'
    json.errors = { drawings: 'UnsupportedDrawingLayout' }
    json.complete = false
    await route.fulfill({ response, json })
  })
  await page.goto('/#US12500000B2')
  await expect(page.locator('.warning')).toContainText('Published 2025-12-16')
  await expect(page.locator('.warning')).toContainText('unsupported for drawing extraction')
  await expect(page.locator('.previewLabel')).toHaveCount(0)
  await expect(page.getByRole('region', { name: 'PDF' })).toBeVisible()
  await expect(page.locator('.pdfViewer canvas')).toHaveCount(26)
})

test('bibliography distinguishes publication and grant and expands inventors', async ({ page }) => {
  await page.goto('/#US12500000B2')
  const details = page.locator('.bibliography')
  await expect(details).toContainText('Applicant (filed by)Pathomiq Inc')
  await expect(details).toContainText('Application no.US18/649,982')
  await expect(details).toContainText('Filing date2024-04-29')
  await expect(details).toContainText('Publication date2025-02-20')
  await expect(details).toContainText('Grant date2025-12-16')
  await expect(details).toContainText('Parag Jain')
  await expect(details).not.toContainText('Rajat Roy')
  await details.getByRole('button', { name: '+2 more' }).click()
  await expect(details).toContainText('Parag Jain, Rajat Roy, Bijay Shankar Jaiswal')
  await details.getByRole('button', { name: 'Show less' }).click()
  await expect(details).not.toContainText('Rajat Roy')
  await page.getByLabel('Patent number or URL').fill('US20010000001A1')
  await page.getByLabel('Patent number or URL').press('Enter')
  await expect(details).toContainText('ApplicantNot listed')
  await expect(details).toContainText('Publication date2001-03-15')
  await expect(details).toContainText('Grant date2002-06-11')
})

test('non-US input explains the limitation and strips search terms from the link', async ({ page }) => {
  await page.goto('/#US12500000B2')
  await expect(page.locator('.bar strong')).toHaveAttribute('title', 'US12500000B2')
  const input = page.getByLabel('Patent number or URL')
  const url = 'https://patents.google.com/patent/CN109797436B/en'
  await input.fill(url + '?q=(cell+free+nucleic+acids)&oq=cell+free+nucleic+acids')
  await input.press('Enter')
  const warning = page.getByRole('alert')
  await expect(warning).toContainText('CN109797436B is a Chinese patent document')
  await expect(warning).toContainText('supports US, EP and WO publications')
  await expect(warning.getByRole('link')).toHaveAttribute('href', url)
  await expect(page.locator('.bar strong')).toHaveAttribute('title', 'US12500000B2')
  await input.fill('US123456789')
  await input.press('Enter')
  await expect(warning).toContainText('Check the US number')
  await expect(warning.getByRole('link')).toHaveCount(0)
})

test('jump to a numbered paragraph by entry or menu', async ({ page }) => {
  await page.goto('/#US12500000B2')
  const field = page.getByLabel('Paragraph number')
  await expect(page.locator('.claim')).toHaveCount(18)
  await expect(field).toHaveCount(0)
  await page.getByLabel('Cache', { exact: true }).selectOption('US20040000001A1')
  const menu = page.getByLabel('Jump to paragraph')
  const labels = page.locator('#description .label')
  await expect(labels).toHaveCount(24)
  await expect(menu.locator('option').nth(1)).toHaveText('[0001]')
  await field.fill('24')
  await field.press('Enter')
  await expect(labels.last()).toBeInViewport()
  await field.fill('9999')
  await page.getByTitle('Go to paragraph').click()
  await expect(field).toHaveJSProperty('willValidate', true)
  expect(await field.evaluate(el => el.matches(':invalid'))).toBe(true)
  await expect(labels.last()).toBeInViewport()
  await menu.selectOption({ label: '[0001]' })
  await expect(labels.first()).toBeInViewport()
  await expect(field).toHaveValue('[0001]')
  await field.fill('[0024]')
  await page.getByTitle('Go to paragraph').click()
  await expect(labels.last()).toBeInViewport()
})
