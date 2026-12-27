import { test, expect, type Page } from '@playwright/test'

async function lookup(page: Page, value: string) {
  const input = page.getByLabel('Column and line')
  await input.fill(value)
  await input.press('Enter')
}
test('Folio uses the exact displayed text, highlights the PDF and rejects gaps', async ({
  page,
}) => {
  await page.goto('/#US12500000B2')
  await expect(page.getByRole('button', { name: 'Explain citation coverage' })).toBeVisible()
  await page.getByLabel('Auto-open PDF').check()
  await lookup(page, '1:20')
  await expect(page.locator('.folio output')).toHaveText('col. 1, l. 20')
  const mark = page.locator('.pages figure').nth(13).locator('.folioMark')
  await expect(mark).toBeInViewport()
  const pdfPane = page.getByRole('region', { name: 'PDF' })
  await pdfPane.getByTitle('Rotate right 90°').click()
  await expect(mark).toBeInViewport()
  const rotated = (await mark.boundingBox())!
  expect(rotated.height).toBeGreaterThan(rotated.width)
  await pdfPane.getByTitle('Rotate left 90°').click()
  const selected = await page.evaluate(() => {
    const r = Array.from(CSS.highlights.get('folio')!)[0] as Range
    const s = getSelection()!
    s.removeAllRanges()
    s.addRange(r)
    return r.toString()
  })
  expect(selected).toBe('using artificial intelligence in predicting patient outcome to')
  await expect(page.locator('.folio output')).toHaveText('col. 1, l. 20')
  await page.getByRole('button', { name: 'Show in PDF' }).click()
  await expect(mark).toBeInViewport()
  await page.getByRole('region', { name: 'PDF' }).getByTitle('Zoom in').click()
  await expect(mark).toBeInViewport()
  await lookup(page, '2:67-3:1')
  await expect(page.locator('.folio output')).toHaveText('col. 2, l. 67-col. 3, l. 1')
  await expect(page.locator('.folioMark')).toHaveCount(2)
  await lookup(page, '1:9-10')
  await expect(page.locator('.folio')).toContainText('No reliable match')
  await expect(page.locator('.folioMark')).toHaveCount(0)
  await expect(page.locator('.folio output')).toHaveCount(0)
  await lookup(page, 'col. 1, ll. 19-20')
  await expect(page.locator('.folioMark')).toHaveCount(2)
  await page.getByLabel('Cache', { exact: true }).selectOption('US20040000001A1')
  await expect(page.locator('.folio')).toHaveCount(0)
  await expect(page.locator('.folioMark')).toHaveCount(0)
})
test('reviewed grant samples work in both directions', async ({ page }) => {
  await page.goto('/#US12500000B2')
  await expect(page.locator('.coverage')).toBeVisible()
  // Each grant may need a cold rebuild after the matcher changes.
  test.setTimeout(90_000)
  for (const [id, phrase] of [
    ['US12500000B2', 'using artificial intelligence in predicting patient outcome to'],
    ['US12600000B2', 'area for setting up the stacked workpieces'],
    ['US8326735B2', 'An exotic product could have one or more'],
    ['US8429346B1', 'managing data in a storage environment'],
    ['US8734792B2', 'anti-CD22 monoclonal antibodies'],
  ]) {
    if (!(await page.getByLabel('Cache', { exact: true }).locator('option').filter({ hasText: id }).count()))
      continue
    await page.getByLabel('Cache', { exact: true }).selectOption(id)
    await expect(page.locator('.bar strong')).toHaveAttribute('title', id)
    await expect(page.getByRole('button', { name: 'Explain citation coverage' })).toBeVisible({ timeout: 15_000 })
    await lookup(page, '1:20')
    await expect(page.locator('.folio output')).toHaveText('col. 1, l. 20')
    expect(
      await page.evaluate(() => Array.from(CSS.highlights.get('folio')!)[0].toString()),
    ).toContain(phrase)
    await page.evaluate(() => {
      const range = Array.from(CSS.highlights.get('folio')!)[0] as Range
      const selection = getSelection()!
      selection.removeAllRanges()
      selection.addRange(range)
    })
    await expect(page.locator('.folioMark')).toHaveCount(0)
    await expect(page.locator('.folio output')).toHaveText('col. 1, l. 20')
  }
})

test('electronic grant matches the standalone Folio text-layer fixture', async ({ page }) => {
  const { readFileSync, existsSync } = await import('node:fs')
  const { createHash } = await import('node:crypto')
  const root = '../runs/folio-source/.sites-checkout/tests/data/'
  test.skip(!existsSync(root + 'swing.json'), 'Requires local Folio source fixtures')
  const grant = JSON.parse(readFileSync(root + 'swing.json', 'utf8'))
  const pdf = readFileSync(root + 'US6368227B1-text.pdf')
  const body = await page.evaluate(
    (html) => new DOMParser().parseFromString(html, 'text/html').body.textContent,
    grant.html,
  )
  // Synthetic API envelope around the exact Folio grant text and source PDF.
  const base = '/v1/documents/' + grant.id + '/fixture/'
  const text = {
    edition: grant.id,
    schema: 1,
    diagnostics: [],
    sections: [
      {
        kind: 'description',
        id: 'description',
        attributes: {},
        children: [{ kind: 'text', id: 'text', text: body, attributes: {}, children: [] }],
      },
    ],
  }
  await page.route('**/v1/documents', (route) =>
    route.fulfill({
      json: {
        edition: grant.id,
        revision: 'fixture',
        complete: false,
        status: {},
        errors: {},
        pdf: { href: base + 'pdf', sha256: createHash('sha256').update(pdf).digest('hex') },
        text: { href: base + 'text', version: 'fixture', warnings: [] },
      },
    }),
  )
  await page.route('**/fixture/text', (route) => route.fulfill({ json: text }))
  await page.route('**/fixture/folio', (route) => route.fulfill({ status: 204 }))
  await page.route('**/fixture/pdf', (route) =>
    route.fulfill({ body: pdf, contentType: 'application/pdf' }),
  )
  await page.goto('/#US12500000B2')
  await expect(page.getByRole('button', { name: 'Explain citation coverage' })).toBeVisible()
  await lookup(page, '2:5')
  await expect(page.locator('.folio output')).toHaveText('col. 2, l. 5')
  expect(
    await page.evaluate(() => Array.from(CSS.highlights.get('folio')!)[0].toString()),
  ).toContain('could be replaced with another substantially horizontal')
})

test('selecting a word gives its citation without opening PDF and can copy just the citation', async ({
  page,
}) => {
  await page.addInitScript(() => {
    Object.defineProperty(navigator, 'clipboard', {
      value: {
        writeText: async (s: string) => {
          ;(window as any).citation = s
        },
      },
    })
  })
  await page.goto('/#US12500000B2')
  await expect(page.getByRole('button', { name: 'Explain citation coverage' })).toBeVisible()
  await page.locator('#description-body').evaluate((el) => {
    const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT)
    const phrase = 'using artificial intelligence'
    for (let n = walker.nextNode(); n; n = walker.nextNode()) {
      const pos = n.textContent!.indexOf(phrase)
      if (pos < 0) continue
      getSelection()!.setBaseAndExtent(n, pos + phrase.length, n, pos)
      return
    }
    throw Error('Missing reviewed excerpt')
  })
  await expect(page.locator('.folio output')).toHaveText('col. 1, l. 20')
  await expect(page.getByRole('region', { name: 'PDF' })).toBeHidden()
  await page.getByRole('button', { name: 'Share citation' }).click()
  expect(await page.evaluate(() => (window as any).citation)).toContain('#US12500000B2?cite=1:20')
  await page.getByTitle('Copy citation').click()
  expect(await page.evaluate(() => (window as any).citation)).toBe('col. 1, l. 20')
  await page.getByRole('button', { name: 'Show in PDF' }).click()
  await expect(page.locator('.folioMark')).toBeInViewport()
  await page.getByRole('separator').last().press('ArrowLeft')
  await expect(page.locator('.folioMark')).toBeInViewport()
  const visible = await page.evaluate(() => {
    const range = Array.from(CSS.highlights.get('folio')!)[0] as Range
    const box = range.getBoundingClientRect()
    const pane = document.querySelector('.reading')!.getBoundingClientRect()
    return box.top >= pane.top && box.bottom <= pane.bottom
  })
  expect(visible).toBe(true)
})

test('synthetic fingerprint corruption disables citation lookup', async ({ page }) => {
  await page.route('**/folio', async (route) => {
    const response = await route.fetch()
    const data = await response.json()
    data.textSha256 = 'a'.repeat(64)
    await route.fulfill({ response, json: data })
  })
  await page.goto('/#US12500000B2')
  await expect(page.locator('.coverage')).toContainText('does not match')
  await expect(page.getByLabel('Column and line')).toBeDisabled()
  await expect(page.locator('.folioMark')).toHaveCount(0)
})

test('margin labels follow printed anchors through reflow and stay outside selectable text', async ({
  page,
}) => {
  await page.goto('/#US12500000B2')
  const toggle = page.getByRole('checkbox', { name: 'Margin labels' })
  await expect(toggle).toBeChecked()
  await expect(toggle).toBeEnabled()
  const marker = page.locator('.marginGuide [data-column="1"][data-line="20"]')
  await expect(marker).toBeAttached()
  await expect(page.locator('.marginGuide [data-column="1"][data-line="5"]')).toHaveCount(0)
  await expect(page.locator('article .marginGuide')).toHaveCount(0)
  await marker.click()
  await expect(page.locator('.folioMark')).toBeInViewport()
  await expect(page.locator('.folio output')).toHaveText('col. 1, l. 20')
  await page.getByRole('button', {name: 'PDF', exact: true}).click()
  await lookup(page, '1:20')
  async function aligned() {
    await expect(marker).toBeInViewport()
    await expect
      .poll(() =>
        marker.evaluate((el) => {
          const range = Array.from(CSS.highlights.get('folio')!)[0] as Range
          const start = range.getClientRects()[0]
          const box = el.getBoundingClientRect()
          if (box.right >= start.left) return Infinity
          return Math.abs(box.top + box.height / 2 - start.top - start.height / 2)
        }),
      )
      .toBeLessThan(3)
  }
  await aligned()
  await page.getByTitle('Text size').click()
  await aligned()
  await page.getByRole('button', { name: 'PDF', exact: true }).click()
  await aligned()
  await page.getByRole('separator', { name: 'Resize Text' }).press('ArrowLeft')
  await aligned()
  await page.getByRole('region', { name: 'Text' }).screenshot({ path: '../runs/folio-margin.png' })
  await toggle.uncheck()
  await expect(page.locator('.marginGuide')).toHaveCount(0)
  await expect(page.locator('.folio output')).toHaveText('col. 1, l. 20')
  await toggle.check()
  await aligned()
  await expect(page.locator('.marginGuide .newColumn[data-column="3"]')).toHaveCount(1)
  await page.getByLabel('Cache', { exact: true }).selectOption('US20040000001A1')
  await expect(toggle).toHaveCount(0)
  await expect(page.locator('.marginGuide')).toHaveCount(0)
})

test('coverage help explains the current count and gaps and dismisses without moving text', async ({
  page,
}) => {
  await page.goto('/#US12500000B2')
  const info = page.getByRole('button', { name: 'Explain citation coverage' })
  const note = page.getByRole('note', { name: 'Citation coverage' })
  await expect(info).toBeVisible()
  await expect(page.locator('.coverage')).not.toContainText(/matched|approximate|gaps/)
  await expect(page.locator('#coverageHelp')).toBeHidden()
  const before = await page.locator('article h1').boundingBox()
  await info.click()
  await expect(note).toContainText(/[\d,]+ printed PDF lines matched with high confidence · [\d,]+ approximate/)
  await expect(note).toContainText('check the original PDF')
  await expect(note).not.toContainText('Partial coverage')
  await expect(note.locator('.gapExample + div')).toContainText('Amber bars mark gaps')
  await expect(note).not.toContainText('Press Enter')
  await expect(note.locator('.marginLegend span')).toHaveCount(3)
  await expect(note.locator('[data-approximate]')).toHaveAttribute('data-line', '55')
  await expect(note.locator('.newColumn')).toHaveAttribute('data-column', '2')
  expect((await note.innerText()).match(/Amber bars/g)).toHaveLength(1)
  const gaps = await page.locator('.gapBar').count()
  await expect(note).toContainText(gaps + ' gaps')
  await note.screenshot({ path: '../runs/citation-coverage.png' })
  await expect(note).toBeInViewport({ ratio: 0.99 })
  expect(await page.locator('article h1').boundingBox()).toEqual(before)
  await page.keyboard.press('Escape')
  await expect(note).toBeHidden()
  await info.press('Enter')
  await expect(note).toBeVisible()
  await page.locator('article h1').click()
  await expect(note).toBeHidden()
})

test('amber gaps explain unmapped text and navigate both ways across reflow', async ({ page }) => {
  await page.goto('/#US12500000B2')
  const bars = page.locator('.gapBar')
  const first = bars.first()
  const info = page.getByRole('button', { name: 'Explain citation coverage' })
  const help = page.getByRole('note', { name: 'Citation coverage' })
  const next = help.getByRole('button', { name: 'Next gap' })
  const prev = help.getByRole('button', { name: 'Previous gap' })
  await expect(first).toBeAttached()
  expect(await bars.count()).toBeGreaterThan(2)
  await expect(page.locator('article .gapBar')).toHaveCount(0)
  await info.click()
  await page.locator('.gapCount').click()
  await expect(first).toHaveAttribute('data-active', 'true')
  await expect(page.locator('.folio output')).toHaveCount(0)
  await first.locator('button').click()
  await expect(page.locator('.folioMark[data-context]')).toBeInViewport()
  await expect(help).toBeHidden()
  await info.click()
  await expect(help).toContainText('Amber bars')
  await expect(first).toHaveAttribute('data-active', 'true')
  await expect(first.locator('button')).toHaveAttribute('title', /Check the original PDF/)
  await next.click()
  async function aligned(i: number) {
    const icon = bars.nth(i).locator('button')
    await expect(icon).toBeInViewport()
    await expect(bars.nth(i)).toHaveAttribute('data-active', 'true')
    await expect
      .poll(() =>
        icon.evaluate((el) => {
          const r = (Array.from(CSS.highlights.get('folioGap')!)[0] as Range).cloneRange()
          r.collapse(true)
          return Math.abs(el.getBoundingClientRect().top - r.getBoundingClientRect().top)
        }),
      )
      .toBeLessThan(4)
  }
  await aligned(1)
  await page.getByRole('region', { name: 'Text' }).screenshot({ path: '../runs/gap-guide.png' })
  await prev.click()
  await aligned(0)
  await page.keyboard.press('Escape')
  await expect(help).toBeHidden()
  await page.getByTitle('Text size').click()
  await info.click()
  await next.click()
  await aligned(0)
  await page.keyboard.press('Escape')
  await page.getByRole('checkbox', { name: 'Margin labels' }).uncheck()
  await expect(bars).toHaveCount(0)
  await info.click()
  await next.click()
  await aligned(0)
  await page.keyboard.press('Escape')
  await page.getByLabel('Cache', { exact: true }).selectOption('US20040000001A1')
  await expect(bars).toHaveCount(0)
  expect(await page.evaluate(() => CSS.highlights.has('folioGap'))).toBe(false)
})

test('US8429346B1 page 9 distinguishes approximate positions from gaps', async ({ page }) => {
  await page.goto('/#US12500000B2')
  await expect(page.locator('.coverage')).toBeVisible()
  const library = page.getByLabel('Cache', { exact: true })
  test.skip(
    !(await library.locator('option').filter({ hasText: 'US8429346B1' }).count()),
    'Local fixture absent',
  )
  await library.selectOption('US8429346B1')
  await expect(page.locator('.bar strong')).toHaveAttribute('title', 'US8429346B1')
  await expect(page.getByRole('button', { name: 'Explain citation coverage' })).toBeVisible()
  await lookup(page, '2:9-10')
  await expect(page.locator('.folio output')).toHaveText('col. 2, ll. 9-10')
  const selected = await page.evaluate(() => {
    const range = Array.from(CSS.highlights.get('folio')!)[0] as Range
    const selection = getSelection()!
    selection.removeAllRanges()
    selection.addRange(range)
    return range.toString()
  })
  expect(selected).toContain('receiving a storage access request, a respective host computer')
  await expect(page.locator('.folioMark')).toHaveCount(0)
  await expect(page.locator('.folio output')).toHaveText('col. 2, ll. 9-10')
  await page.evaluate(() => {
    const nodes = document.createTreeWalker(
      document.querySelector('#description-body')!,
      NodeFilter.SHOW_TEXT,
    )
    const phrase = 'the client has access to the shared'
    while (nodes.nextNode()) {
      const node = nodes.currentNode
      const start = node.textContent!.indexOf(phrase)
      if (start < 0) continue
      getSelection()!.setBaseAndExtent(node, start, node, start + phrase.length)
      return
    }
    throw Error('Missing disputed passage')
  })
  await expect(page.locator('.folio output')).toHaveText('≈ col. 2, l. 15')
  await expect(page.getByRole('button', { name: 'Share citation' })).toHaveCount(0)
  await expect(page).not.toHaveURL(/cite=/)
  await expect(page.locator('.marginGuide [data-column="2"][data-line="15"]')).toHaveAttribute(
    'data-approximate',
    'true',
  )
  await page.evaluate(() =>
    Object.defineProperty(navigator, 'clipboard', {
      value: {
        writeText: async (s: string) => {
          ;(window as any).citation = s
        },
      },
    }),
  )
  await page.getByRole('button', {name:'Show approximate 2:15 in PDF'}).press('Enter')
  await expect(page.locator('.folioMark')).toBeInViewport()
  await page.getByTitle('Copy citation').click()
  expect(await page.evaluate(() => (window as any).citation)).toBe('≈ col. 2, l. 15')
  await page.getByRole('button', { name: 'Show in PDF' }).click()
  await expect(page.locator('.folioMark')).toHaveCount(1)
  for (const [query, count] of [
    ['2:15', 1],
    ['2:12', 2],
    ['2:10-20', 10],
  ] as const) {
    await lookup(page, query)
    await expect(page.locator('.folio output')).toHaveText(
      query === '2:10-20' ? '≈ col. 2, ll. 10-20' : '≈ col. 2, l. ' + query.slice(2),
    )
    await expect(page.locator('.folio')).toContainText('Approximate · ±1 line')
    await expect(page.locator('.folioMark')).toHaveCount(count)
  }
  const passage = await page.evaluate(() => Array.from(CSS.highlights.get('folio')!)[0].toString())
  expect(passage).toContain('servers are able to promptly retrieve data')
  expect(passage).toContain('A storage area network can also be logically divided into')
  await lookup(page, '2:20')
  await expect(page.locator('.folio output')).toHaveText('col. 2, l. 20')
})

test('a scan map cannot assign text to a column absent from that page', async ({ page }) => {
  await page.route('**/folio', async (route) => {
    const response = await route.fetch()
    const data = await response.json()
    data.headers[0].left += 2
    data.headers[0].right += 2
    await route.fulfill({ response, json: data })
  })
  await page.goto('/#US12500000B2')
  await expect(page.locator('.coverage')).toContainText('does not match the printed column headers')
  await expect(page.getByLabel('Column and line')).toBeDisabled()
})

test('range lookup follows the PDF pane visibility by default', async ({ page }) => {
  await page.goto('/#US12500000B2')
  await expect(page.getByRole('button', { name: 'Explain citation coverage' })).toBeVisible()
  await expect(page.getByLabel('Auto-open PDF')).not.toBeChecked()
  await lookup(page, '1:19-20')
  await expect(page.locator('.folio output')).toContainText('19')
  await expect(page.getByRole('region', { name: 'PDF' })).toBeHidden()
  await page.getByRole('button', { name: 'PDF', exact: true }).click()
  await lookup(page, '3:45-47')
  const marks = page.locator('.pages figure').nth(14).locator('.folioMark')
  await expect(marks).toHaveCount(3)
  await expect(marks.first()).toBeInViewport()
})

test('office action ranges select text, highlight the PDF and clear stale results', async ({
  page,
}) => {
  await page.goto('/#US12500000B2')
  await expect(page.getByRole('button', { name: 'Explain citation coverage' })).toBeVisible()
  const output = page.locator('.folio output')
  await page.getByLabel('Auto-open PDF').check()
  const marks = page.locator('.folioMark')
  const selection = () => page.evaluate(() => getSelection()?.toString() || '')
  let expected = ''
  for (const query of [
    'col. 3, ll. 45-47',
    'C3L45—47',
    '(see column 3, lines 45 through 47).',
    '3:45-47',
  ]) {
    await lookup(page, query)
    await expect(output).toHaveText('col. 3, ll. 45-47')
    await expect(marks).toHaveCount(3)
    await expect.poll(selection).not.toBe('')
    if (!expected)
      expected = await page.evaluate(() => Array.from(CSS.highlights.get('folio')!)[0].toString())
    expect(await selection()).toBe(expected)
    await expect(marks.first()).toBeInViewport()
  }
  await lookup(page, 'Col 2, line 67 to Column 3 line 1')
  await expect(output).toHaveText('col. 2, l. 67-col. 3, l. 1')
  await expect(marks).toHaveCount(2)
  await expect.poll(selection).not.toBe('')
  for (const [query, note] of [
    ['3:45, 47', 'Enter one range'],
    ['3:47-45', 'before its start'],
    ['col. 1 lines 9–10', 'No reliable match'],
  ]) {
    await lookup(page, query)
    await expect(page.locator('.folio')).toContainText(note)
    await expect(output).toHaveCount(0)
    await expect(marks).toHaveCount(0)
    expect(await page.evaluate(() => CSS.highlights.has('folio'))).toBe(false)
    expect(
      await page.evaluate(() =>
        document.querySelector('article')!.contains(getSelection()?.anchorNode ?? null),
      ),
    ).toBe(false)
  }
})

test('long examiner range retains the approximate qualifier across pages', async ({ page }) => {
  await page.goto('/#US12500000B2')
  const library = page.getByLabel('Cache', { exact: true })
  await expect(page.getByRole('button', { name: 'Explain citation coverage' })).toBeVisible()
  test.skip(
    !(await library.locator('option').filter({ hasText: 'US8326735B2' }).count()),
    'Local fixture absent',
  )
  await library.selectOption('US8326735B2')
  await expect(page.locator('.bar strong')).toHaveAttribute('title', 'US8326735B2')
  await expect(page.getByRole('button', { name: 'Explain citation coverage' })).toBeVisible()
  await lookup(page, 'col. 4, l. 12-col. 5, l. 7')
  await expect(page.locator('.folio output')).toHaveText('≈ col. 4, l. 12-col. 5, l. 7')
  await expect(page.locator('.pages figure:has(.folioMark)')).toHaveCount(2)
  await expect
    .poll(() => page.evaluate(() => getSelection()?.toString().length ?? 0))
    .toBeGreaterThan(100)
})

test('a missing PDF worker ends the citation check even with PDF hidden', async ({ page }) => {
  await page.route('**/pdf.worker*.mjs', (route) => route.fulfill({ status: 404 }))
  await page.goto('/#US12500000B2')
  await expect(page.locator('.coverage')).toContainText('The PDF failed to load')
  await expect(page.getByLabel('Column and line')).toBeDisabled()
})

test('citation instructions are beside the input and separate from coverage', async ({ page }) => {
  await page.goto('/#US12500000B2')
  await page.getByRole('button', { name: 'How to use citations' }).press('Enter')
  const help = page.getByRole('note', { name: 'Using citations' })
  await expect(help).toContainText('col. 4, l. 12–col. 5, l. 7')
  await expect(help).toContainText('Select text in the description or claims')
  await expect(help).toContainText('≈')
  await expect(help).not.toContainText('Amber bars')
  await expect(help).toBeInViewport({ ratio: 0.99 })
  await help.screenshot({ path: '../runs/citation-usage.png' })
  await page.getByRole('button', { name: 'Explain citation coverage' }).click()
  await expect(help).toBeHidden()
  await expect(page.getByRole('note', { name: 'Citation coverage' })).toBeVisible()
})

test('US7417077B2 selects 4:3–5:1 across the reference and figure descriptions', async ({ page }) => {
  await page.goto('/#US12500000B2')
  const library = page.getByLabel('Cache', { exact: true })
  await expect(page.locator('.bar strong')).toBeVisible()
  test.skip(!(await library.locator('option').filter({ hasText: 'US7417077B2' }).count()), 'Requires saved grant')
  await library.selectOption('US7417077B2')
  await expect(page.locator('.bar strong')).toHaveAttribute('title', 'US7417077B2')
  await expect(page.getByRole('button', { name: 'Explain citation coverage' })).toBeVisible({ timeout: 20000 })
  await lookup(page, 'col. 4, l. 3-col.5, l. 1')
  const output = page.locator('.folio output')
  const expected = 'col. 4, l. 3-col. 5, l. 1'
  await expect(output).toHaveText(expected)
  const passage = await page.evaluate(() => getSelection()!.toString())
  expect(passage).toMatch(/^In order to achieve these objects/)
  expect(passage).toContain('J. Dent.')
  expect(passage).toContain('α-tricalcium phosphate')
  expect(passage).toContain('substitute material having improved characteristics')
  expect(passage).toMatch(/the viscosity of the material should be adapted to render$/)
  await expect(page.locator('.pages figure').nth(6).locator('.folioMark')).toHaveCount(61)
  await expect(page.locator('.pages figure').nth(7).locator('.folioMark')).toHaveCount(1)
  await page.evaluate(() => {
    const selection = getSelection()!
    const range = selection.getRangeAt(0).cloneRange()
    selection.removeAllRanges()
    selection.addRange(range)
  })
  await expect(page.locator('.folioMark')).toHaveCount(0)
  await expect(output).toHaveText(expected)
  await lookup(page, '4:57')
  await expect(page.locator('.folio')).toContainText('No reliable match')
})

test('unknown PDF headers warn in the toolbar without routine counts', async ({ page }) => {
  await page.route('**/folio', async route => {
    const response = await route.fetch()
    const data = await response.json()
    data.unknownPages = [1]
    await route.fulfill({ response, json: data })
  })
  await page.goto('/#US12500000B2')
  await expect(page.locator('.coverage')).toHaveText('Some PDF pages lack verified column numbers.')
  await page.getByRole('button', { name: 'Explain citation coverage' }).click()
  await expect(page.locator('#coverageHelp')).toContainText('Unverified column headers on PDF page 1.')
})

test('printed columns navigate each pane independently across page boundaries', async ({ page }) => {
  await page.goto('/#US12500000B2?view=text,pdf')
  const text = page.getByLabel('Printed column in text', { exact: true })
  const pdf = page.getByLabel('Printed column in PDF', { exact: true })
  const number = page.getByLabel('Page number', { exact: true })
  const button = (name: string) => page.getByRole('button', { name, exact: true })
  await text.selectOption('1')
  await expect(button('Previous column in text')).toBeDisabled()
  await button('Next column in text').click()
  await expect(text).toHaveValue('2')
  await expect(number).toHaveValue('1')
  await expect(button('Previous column in PDF')).toBeDisabled()
  await button('Next column in PDF').click()
  await expect(pdf).toHaveValue('1')
  await expect(number).toHaveValue('14')
  const mark = page.locator('.paper .columnStart')
  await expect(mark).toBeInViewport()
  const left = (await mark.boundingBox())!.x
  await button('Next column in PDF').press('Enter')
  await expect(pdf).toHaveValue('2')
  await expect(number).toHaveValue('14')
  expect((await mark.boundingBox())!.x).toBeGreaterThan(left)
  await button('Next column in PDF').click()
  await expect(number).toHaveValue('15')
  await expect(text).toHaveValue('2')
  await button('Previous column in text').click()
  await expect(text).toHaveValue('1')
  await expect(pdf).toHaveValue('3')
  await pdf.selectOption('1')
  await expect(number).toHaveValue('14')
  await expect(mark).toBeInViewport()
  await page.getByLabel('Cache', { exact: true }).selectOption('US20040000001A1')
  await expect(page.locator('.columnNav')).toHaveCount(0)
})

test('linked columns and PDF column fit are opt-in, bidirectional and reversible', async ({ page }) => {
  await page.goto('/#US12500000B2?view=text')
  const text = page.getByLabel('Printed column in text', { exact: true })
  const pdf = page.getByLabel('Printed column in PDF', { exact: true })
  const button = (name: string) => page.getByRole('button', { name, exact: true })
  const link = button('Link columns')
  const fit = button('Fit column')
  await expect(link).toHaveAttribute('aria-pressed', 'false')
  await text.selectOption('2')
  await link.click()
  await expect(link).toHaveAttribute('aria-pressed', 'true')
  await expect(pdf).toHaveValue('2')
  await expect(fit).toHaveAttribute('aria-pressed', 'false')
  await fit.click()
  await expect(fit).toHaveAttribute('aria-pressed', 'true')
  const pages = page.locator('.pdfViewer .pages')
  async function checkFit() {
    const mark = pages.locator('.folioMark')
    await expect(mark).toBeInViewport()
    const box = (await pages.boundingBox())!
    const row = (await mark.boundingBox())!
    expect(row.x).toBeGreaterThanOrEqual(box.x - 1)
    expect(row.x + row.width).toBeLessThanOrEqual(box.x + box.width + 1)
    expect(row.y - box.y).toBeLessThan(box.height * .2)
    expect((await pages.locator('.paper:has(.folioMark)').boundingBox())!.width).toBeGreaterThan(box.width * 1.5)
  }
  await checkFit()
  await button('Next column in PDF').press('Enter')
  await expect(text).toHaveValue('3')
  await expect(pdf).toHaveValue('3')
  await checkFit()
  await text.selectOption('4')
  await expect(pdf).toHaveValue('4')
  await checkFit()
  await page.setViewportSize({width:1250,height:810})
  await checkFit()
  await link.click()
  await button('Previous column in text').click()
  await expect(pdf).toHaveValue('4')
  await fit.click()
  await expect(fit).toHaveAttribute('aria-pressed', 'false')
  await expect(page.locator('.pdfViewer .percent')).toHaveText('100%')
  await fit.click()
  await page.locator('.pdfViewer').getByTitle('Zoom out').click()
  await expect(fit).toHaveAttribute('aria-pressed', 'false')
  await link.click()
  await button('PDF').click()
  await expect(link).toHaveAttribute('aria-pressed', 'false')
})

test('linked scrolling follows mapped lines in either direction without wheel zoom', async ({ page }) => {
  await page.goto('/#US12500000B2?view=text,pdf')
  const text = page.getByLabel('Printed column in text', {exact:true})
  const pdf = page.getByLabel('Printed column in PDF', {exact:true})
  const link = page.getByRole('button', { name:'Link columns' })
  const reading = page.locator('.reading')
  const pages = page.locator('.pdfViewer .pages')
  await text.selectOption('2')
  await link.click()
  await expect(pdf).toHaveValue('2')
  const mark = pages.locator('.folioMark')
  const position = () => mark.evaluate(e => (e as HTMLElement).style.top)
  const first = await position()
  await reading.hover()
  await page.mouse.wheel(0, 300)
  await expect.poll(position).not.toBe(first)
  const top = () => reading.evaluate(e => e.scrollTop)
  const before = await top()
  await pages.hover()
  await page.mouse.wheel(0, 144)
  await expect.poll(top).toBeGreaterThan(before)
  await expect(page.locator('.pdfViewer .percent')).toHaveText('100%')
  await page.getByRole('button', {name:'Fit column'}).click()
  await text.selectOption('3')
  await pages.hover()
  const start = await top()
  await pages.evaluate(e => { e.scrollTop += 240 })
  await expect.poll(top).toBeGreaterThan(start)
  const moved = await top()
  await page.mouse.wheel(0, 144)
  await expect.poll(top).toBeGreaterThan(moved)
  await text.selectOption('4')
  await text.selectOption('3')
  await page.mouse.wheel(0, -120)
  await expect(text).toHaveValue('2')
  await expect(pdf).toHaveValue('2')
  await link.click()
  await reading.hover()
  await page.mouse.wheel(0, 800)
  await expect(text).toHaveValue('3')
  await expect(pdf).toHaveValue('2')
})

test('a reviewed notice opens the original page at full fit and survives repeated use', async ({ page }) => {
  await page.goto('/#US12500000B2')
  const library = page.getByLabel('Cache', { exact: true })
  await expect(library).toBeVisible()
  test.skip(!(await library.locator('option').filter({hasText:'US7417077B2'}).count()), 'Requires saved grant')
  await library.selectOption('US7417077B2')
  const notice = page.getByRole('button',{name:/Certificate of Correction.*PDF page 14/})
  await expect(notice).toHaveAttribute('title',/PDF page 14/)
  await expect(page.locator('.coverage')).not.toContainText('lack verified')
  await notice.press('Enter')
  const counter = page.getByLabel('Page number',{exact:true})
  await expect(counter).toHaveValue('14')
  await page.getByLabel('Printed column in PDF',{exact:true}).selectOption('4')
  await page.getByRole('button',{name:'Fit column',exact:true}).click()
  await notice.click()
  await expect(counter).toHaveValue('14')
  await expect(page.getByRole('button',{name:'Fit column',exact:true})).toHaveAttribute('aria-pressed','false')
  await expect(page.locator('.pages .paper[data-page="14"]')).toBeInViewport({ratio:.97})
  await library.selectOption('US12500000B2')
  await expect(page.locator('.bar strong')).toHaveAttribute('title','US12500000B2')
  await expect(page.locator('.grantNotices')).toHaveCount(0)
})

test('synthetic out-of-bounds notice leaves the unknown-header warning intact', async ({page}) => {
  await page.route('**/folio',async route=>{
    const response=await route.fetch()
    const data=await response.json()
    data.unknownPages=[999]
    data.notices=[{kind:'correction',page:999,evidence:'header'}]
    await route.fulfill({response,json:data})
  })
  await page.goto('/#US12500000B2')
  await expect(page.locator('.coverage')).toContainText('Some PDF pages lack verified column numbers.')
  await expect(page.locator('.grantNotices')).toHaveCount(0)
})

test('synthetic incomplete review pair cannot hide a page warning', async ({ page }) => {
  await page.route('**/folio', async route => {
    const response = await route.fetch()
    const data = await response.json()
    const first = Math.max(...data.headers.map((h: { page: number }) => h.page)) + 1
    data.unknownPages = [first]
    data.notices = [{ kind: 'post_grant_review', page: first, endPage: first + 1, evidence: 'header' }]
    await route.fulfill({ response, json: data })
  })
  await page.goto('/#US12500000B2')
  await expect(page.locator('.coverage')).toContainText('Some PDF pages lack verified column numbers.')
  await expect(page.locator('.grantNotices')).toHaveCount(0)
})
