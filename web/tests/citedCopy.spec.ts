import { test, expect, type Page } from '@playwright/test'

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => {
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true,
      value: {
        write: async ([item]: ClipboardItem[]) => {
          const html = await (await item.getType('text/html')).text()
          const plain = await (await item.getType('text/plain')).text()
          const doc = new DOMParser().parseFromString(html, 'text/html')
          Object.assign(window, {
            clip: { html, plain, link: doc.querySelector('a')?.href, rich: doc.body.textContent },
          })
        },
      },
    })
  })
})

async function copy(page: Page) {
  await page.evaluate(() => {
    delete (window as any).clip
  })
  await page.getByRole('button', { name: 'Copy with citation', exact: true }).click()
  await expect.poll(() => page.evaluate(() => !!(window as any).clip)).toBe(true)
  return page.evaluate(
    () => (window as any).clip as { plain: string; html: string; rich: string; link?: string },
  )
}

async function options(page: Page, ...names: string[]) {
  const menu = page.getByRole('button', { name: 'Citation options' })
  await menu.click()
  for (const name of names) await page.getByLabel(name, { exact: true }).click()
  await menu.click()
}

async function style(page: Page, value: string) {
  const menu = page.getByRole('button', { name: 'Citation options' })
  await menu.click()
  await page.locator('#citationOptions select').selectOption(value)
  await menu.click()
}

async function select(page: Page, selector: string, phrase?: string) {
  return page
    .locator(selector)
    .first()
    .evaluate((el, phrase) => {
      const range = document.createRange()
      range.selectNodeContents(el)
      if (phrase) {
        const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT)
        while (walker.nextNode()) {
          const text = walker.currentNode
          const start = text.textContent!.indexOf(phrase)
          if (start < 0) continue
          range.setStart(text, start)
          range.setEnd(text, start + phrase.length)
          break
        }
        if (range.toString() !== phrase) throw Error('Missing reviewed selection')
      }
      getSelection()!.removeAllRanges()
      getSelection()!.addRange(range)
      return getSelection()!.toString()
    }, phrase)
}

test('grant selection, independent preferences, links and reload', async ({ page }) => {
  await page.goto('/?tracking=omit#US12500000B2?cite=1:20')
  await expect(page.locator('.folio output')).toHaveText('col. 1, l. 20')
  const phrase = await select(page, '#description-body', 'using artificial intelligence')
  const first = await copy(page)
  expect(first.plain).toBe('“' + phrase + '” Jain, col. 1, l. 20.')
  expect(first.rich).toBe(first.plain)
  await style(page, 'standard')
  const standard = await copy(page)
  expect(standard.plain).toBe('“' + phrase + '” (U.S. Patent No. 12,500,000, col. 1, l. 20).')
  expect(standard.rich).toBe(standard.plain)
  expect(standard.link).toBeUndefined()
  await options(page, 'Hyperlink citation')
  const linked = await copy(page)
  expect(linked.plain).toBe(standard.plain)
  expect(linked.link).toBe(new URL(page.url()).origin + '/#US12500000B2?cite=1:20')
  await options(page, 'Quotation marks', 'Kind code')
  expect((await copy(page)).plain).toBe(phrase + ' (U.S. Patent No. 12,500,000 B2, col. 1, l. 20).')
  await style(page, 'compact')
  await page.reload()
  await expect(page.getByRole('button', { name: 'Explain citation coverage' })).toBeVisible()
  await select(page, '#description-body', phrase)
  const compact = await copy(page)
  expect(compact.plain).toBe(phrase + ' (US 12,500,000 B2, 1:20).')
  expect(compact.link).toContain('?cite=1:20')
})

test('application paragraph, abstract, claims and rich formatting', async ({ page }) => {
  await page.goto('/#US20040000001A1')
  const phrase = await select(
    page,
    '#description-body',
    'This invention relates to a collapsible garment and a method for using the same.',
  )
  expect((await copy(page)).plain).toBe('“' + phrase + '” Holland, [0001].')
  await style(page, 'standard')
  expect((await copy(page)).plain).toBe(
    '“' + phrase + '” (U.S. Patent Application Publication No. 2004/0000001, ¶ [0001]).',
  )
  await options(page, 'Kind code', 'Hyperlink citation')
  const app = await copy(page)
  expect(app.link).toContain('#US20040000001A1?text=paragraph-1')
  expect(app.plain).toContain('2004/0000001 A1, ¶ [0001]')
  await select(page, '#abstract-body')
  expect((await copy(page)).link).toContain('?text=abstract')
  await select(page, '#claims-body .claim')
  const claim = await copy(page)
  expect(claim.plain).toContain('A1, claim 1).')
  expect(claim.link).toContain('?text=claim-1')
  await page.getByLabel('Cache', { exact: true }).selectOption('US20010000001A1')
  await expect(page.locator('.bar strong')).toHaveAttribute('title', 'US20010000001A1')
  await select(page, '#description-body .paragraph:has(sub)')
  const chemical = await copy(page)
  expect(chemical.html).toContain('<sub>')
  expect(chemical.html).not.toMatch(/<button|<svg| class=| id=/)
})

test('cross-column grant and multiple numbered paragraphs', async ({ page }) => {
  await page.goto('/#US12500000B2?cite=2:67-3:1')
  await expect(page.locator('.folio output')).toContainText('col. 2, l. 67')
  expect((await copy(page)).plain).toContain('Jain, col. 2, l. 67–col. 3, l. 1.')
  await page.getByLabel('Cache', { exact: true }).selectOption('US20040000001A1')
  await expect(page.locator('.bar strong')).toHaveAttribute('title', 'US20040000001A1')
  await page.evaluate(() => {
    const ps = document.querySelectorAll('#description-body .paragraph')
    const range = document.createRange()
    range.setStart(ps[10], 0)
    range.setEnd(ps[11], ps[11].childNodes.length)
    getSelection()!.removeAllRanges()
    getSelection()!.addRange(range)
  })
  // The drawing heading between 11 and 12 has no paragraph number.
  await page.getByRole('button', { name: 'Copy with citation' }).click()
  await expect(page.locator('.reuseStatus')).toContainText('No reliable citation')
  expect(await page.evaluate(() => (window as any).clip.plain)).toContain('col. 2, l. 67')
  await page.evaluate(() => {
    const ps = document.querySelectorAll('#description-body .paragraph')
    getSelection()!.setBaseAndExtent(ps[9], 0, ps[10], ps[10].childNodes.length)
  })
  expect((await copy(page)).plain).toContain('Holland, [0010]–[0011].')
  await page.evaluate(() => {
    const ps = document.querySelectorAll('#description-body .paragraph')
    getSelection()!.setBaseAndExtent(ps[9], 0, ps[10], 0)
  })
  expect((await copy(page)).plain).toContain('Holland, [0010].')
  await page.evaluate(() => {
    const claims = document.querySelectorAll('#claims-body .claim')
    getSelection()!.setBaseAndExtent(claims[0], 0, claims[1], claims[1].childNodes.length)
  })
  expect((await copy(page)).plain).toContain('Holland, claims 1–2.')
})

test('approximate matches require consent and never lose the qualifier', async ({ page }) => {
  test.setTimeout(90_000)
  await page.goto('/#US8429346B1?cite=2:15')
  // A processor change can require a cold alignment of this scanned grant.
  await expect(page.locator('.folio output')).toContainText('≈', { timeout: 80_000 })
  await options(page, 'Hyperlink citation')
  page.once('dialog', (d) => d.dismiss())
  await page.getByRole('button', { name: 'Copy with citation' }).click()
  expect(await page.evaluate(() => (window as any).clip)).toBeUndefined()
  page.once('dialog', (d) => d.accept())
  const clip = await copy(page)
  expect(clip.plain).toContain('≈')
  expect(clip.link).toBeUndefined()
})

test('private copies use no links or persistent settings', async ({ page }) => {
  await page.goto('/')
  await page.evaluate(() => localStorage.setItem('citationName.v1.US20040000001A1', 'Regular only'))
  await page.goto('/?private=1')
  const before = await page.evaluate(() => JSON.stringify(localStorage))
  await page.getByLabel('Patent number or URL').fill('US20040000001A1')
  await page.getByRole('button', { name: 'Open', exact: true }).click()
  await page.getByRole('button', { name: 'Citation options' }).click()
  await expect(page.getByLabel('Hyperlink citation')).toBeDisabled()
  const name = page.getByLabel('Custom citation name')
  await expect(name).toHaveValue('')
  await name.fill('Private only')
  await page.getByLabel('Kind code').check()
  await page.keyboard.press('Escape')
  await select(page, '#abstract-body')
  const data = await copy(page)
  expect(data.plain).toContain('Private only A1, Abstract')
  expect(data.link).toBeUndefined()
  expect(await page.evaluate(() => JSON.stringify(localStorage))).toBe(before)
})

test('unmapped text, empty selections and clipboard denial never claim success', async ({
  page,
}) => {
  await page.goto('/#US12500000B2')
  const button = page.getByRole('button', { name: 'Copy with citation' })
  const status = page.locator('.reuseStatus')
  await button.click()
  await expect(status).toContainText('Select patent text')
  await select(page, 'h1')
  await button.click()
  await expect(status).toContainText('No reliable citation')
  expect(await page.evaluate(() => (window as any).clip)).toBeUndefined()
  await select(page, '#abstract-body')
  await page.evaluate(() => Object.defineProperty(navigator, 'clipboard', { value: undefined }))
  await button.click()
  await expect(status).toContainText('Could not copy')
  await page.evaluate(() =>
    Object.defineProperty(navigator, 'clipboard', {
      value: {
        writeText: async (plain: string) => Object.assign(window, { clip: { plain } }),
      },
    }),
  )
  await button.press('Enter')
  await expect(status).toContainText('plain text only')
  expect(await page.evaluate(() => (window as any).clip.plain)).toContain('Jain, Abstract.')
})

test('synthetic numbering conflict withholds the citation', async ({ page }) => {
  await page.route('**/text', async (route) => {
    const response = await route.fetch()
    const json = await response.json()
    json.diagnostics.push({ code: 'paragraph_label_conflict', location: 'description' })
    await route.fulfill({ response, json })
  })
  await page.goto('/#US20040000001A1')
  await select(page, '#description-body .paragraph')
  await page.getByRole('button', { name: 'Copy with citation' }).click()
  await expect(page.locator('.reuseStatus')).toContainText('No reliable citation')
  expect(await page.evaluate(() => (window as any).clip)).toBeUndefined()
})

test('custom name stays with the exact edition, survives reload and clears', async ({ page }) => {
  await page.goto('/#US20040000001A1')
  const phrase = await select(page, '#description-body', 'This invention relates')
  const menu = page.getByRole('button', { name: 'Citation options' })
  const name = page.getByLabel('Custom citation name')
  await menu.click()
  await expect(name).toHaveAttribute('placeholder', 'Holland')
  await name.fill('Holland II')
  await page.getByLabel('Paragraph symbol (¶)').check()
  await page.getByLabel('Hyperlink citation').check()
  await menu.click()
  const clip = await copy(page)
  expect(clip.plain).toBe('“' + phrase + '” Holland II, ¶ [0001].')
  expect(clip.rich).toBe(clip.plain)
  expect(clip.link).toBe(new URL(page.url()).origin + '/#US20040000001A1?text=paragraph-1')
  await page.reload()
  await select(page, '#description-body', phrase)
  expect((await copy(page)).plain).toBe(clip.plain)
  await options(page, 'Document number', 'Kind code', 'Quotation marks')
  expect((await copy(page)).plain).toBe(phrase + ' Holland II, US 2004/0000001 A1, ¶ [0001].')
  await page.getByLabel('Cache', { exact: true }).selectOption('US12500000B2')
  await expect(page.locator('.bar strong')).toHaveAttribute('title', 'US12500000B2')
  await select(page, '#abstract-body')
  expect((await copy(page)).plain).toContain(' Jain, US 12,500,000 B2, Abstract.')
  await page.getByLabel('Cache', { exact: true }).selectOption('US20040000001A1')
  await expect(page.locator('.bar strong')).toHaveAttribute('title', 'US20040000001A1')
  await select(page, '#description-body', phrase)
  await menu.click()
  await expect(name).toHaveValue('Holland II')
  await name.fill('')
  await name.press('Enter')
  expect((await copy(page)).plain).toContain(' Holland, US 2004/0000001 A1, ¶ [0001].')
  expect(
    await page.evaluate(() => localStorage.getItem('citationName.v1.US20040000001A1')),
  ).toBeNull()
})

test('synthetic first-inventor names and fallback never borrow a later inventor', async ({
  page,
}) => {
  let first = ''
  await page.route('**/v1/documents', async (route) => {
    const response = await route.fetch()
    const json = await response.json()
    json.metadata.inventors = first ? [first, 'Later Inventor'] : []
    await route.fulfill({ response, json })
  })
  for (const [name, expected] of [
    ['Jane M. de la Cruz, Jr.', 'de la Cruz'],
    ['Lee-Smith, Alice', 'Lee-Smith'],
    ['Ada O’Neill', 'O’Neill'],
    ['LEE Min', 'LEE'],
    ['Unknown', 'US 2004/0000001'],
    ['Not listed', 'US 2004/0000001'],
    ['李 明', 'US 2004/0000001'],
    ['', 'US 2004/0000001'],
  ]) {
    first = name
    await page.goto('/#US20040000001A1')
    await select(page, '#abstract-body')
    expect((await copy(page)).plain).toContain('” ' + expected + ', Abstract.')
    await page.goto('about:blank')
  }
})

test('existing compact preferences and locally entered markup remain safe', async ({ page }) => {
  await page.addInitScript(() =>
    localStorage.setItem(
      'citedCopy.v1',
      JSON.stringify({ compact: true, kind: true, quotes: false }),
    ),
  )
  await page.goto('/#US20040000001A1')
  const phrase = await select(page, '#description-body', 'This invention relates')
  expect((await copy(page)).plain).toBe(phrase + ' (US 2004/0000001 A1, [0001]).')
  await style(page, 'inventor')
  const menu = page.getByRole('button', { name: 'Citation options' })
  await menu.click()
  await page.getByLabel('Custom citation name').fill('<b>Test</b>')
  await menu.click()
  const result = await copy(page)
  expect(result.plain).toBe(phrase + ' <b>Test</b> A1, [0001].')
  expect(result.html).toContain('&lt;b&gt;Test&lt;/b&gt;')
})
