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
  await options(page, 'Compact format')
  await page.reload()
  await expect(page.locator('.coverage')).toContainText('matched')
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
  await page.getByLabel('Library').selectOption('US20010000001A1')
  await expect(page.locator('.bar strong')).toHaveAttribute('title', 'US20010000001A1')
  await select(page, '#description-body .paragraph:has(sub)')
  const chemical = await copy(page)
  expect(chemical.html).toContain('<sub>')
  expect(chemical.html).not.toMatch(/<button|<svg| class=| id=/)
})

test('cross-column grant and multiple numbered paragraphs', async ({ page }) => {
  await page.goto('/#US12500000B2?cite=2:67-3:1')
  await expect(page.locator('.folio output')).toContainText('col. 2, l. 67')
  expect((await copy(page)).plain).toContain('col. 2, l. 67–col. 3, l. 1).')
  await page.getByLabel('Library').selectOption('US20040000001A1')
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
  expect((await copy(page)).plain).toContain('¶¶ [0010]–[0011]).')
  await page.evaluate(() => {
    const ps = document.querySelectorAll('#description-body .paragraph')
    getSelection()!.setBaseAndExtent(ps[9], 0, ps[10], 0)
  })
  expect((await copy(page)).plain).toContain('¶ [0010]).')
  await page.evaluate(() => {
    const claims = document.querySelectorAll('#claims-body .claim')
    getSelection()!.setBaseAndExtent(claims[0], 0, claims[1], claims[1].childNodes.length)
  })
  expect((await copy(page)).plain).toContain('claims 1–2).')
})

test('approximate matches require consent and never lose the qualifier', async ({ page }) => {
  await page.goto('/#US8429346B1?cite=2:15')
  await expect(page.locator('.folio output')).toContainText('≈')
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
  await page.goto('/?private=1')
  const before = await page.evaluate(() => JSON.stringify(localStorage))
  await page.getByLabel('Patent number or URL').fill('US20040000001A1')
  await page.getByRole('button', { name: 'Open', exact: true }).click()
  await page.getByRole('button', { name: 'Citation options' }).click()
  await expect(page.getByLabel('Hyperlink citation')).toBeDisabled()
  await page.getByLabel('Kind code').check()
  await page.keyboard.press('Escape')
  await select(page, '#abstract-body')
  const data = await copy(page)
  expect(data.plain).toContain('A1, Abstract')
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
  expect(await page.evaluate(() => (window as any).clip.plain)).toContain('Abstract).')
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
