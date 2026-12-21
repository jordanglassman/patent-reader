import { expect, test, type Page } from '@playwright/test'

test.beforeEach(async ({ page, baseURL }) => {
  await page.route('**/*', (route) =>
    new URL(route.request().url()).origin === baseURL ? route.continue() : route.abort(),
  )
  await page.addInitScript(() => {
    Object.defineProperty(navigator, 'clipboard', {
      value: {
        write: async ([item]: ClipboardItem[]) => {
          const plain = await (await item.getType('text/plain')).text()
          const html = await (await item.getType('text/html')).text()
          Object.assign(window, { clip: { plain, html } })
        },
      },
    })
  })
})

async function copy(page: Page, target: string) {
  await page.evaluate(() => Reflect.deleteProperty(window, 'clip'))
  await page.getByRole('button', { name: 'Copy ' + target, exact: true }).click()
  await page.waitForFunction(() => 'clip' in window)
  return page.evaluate(() => (window as Window & { clip?: { plain: string; html: string } }).clip!)
}

test('XML text, claim tree, printed line and PDF highlight agree', async ({ page }) => {
  await page.goto('/#US12500000B2?cite=1:20')
  await expect(page.getByText(/Offline preview · USPTO XML/)).toBeVisible()
  await expect(page.locator('#description-body .label')).toHaveCount(0)
  await expect(page.locator('.folio output')).toHaveText('col. 1, l. 20', {
    timeout: 45000,
  })
  const excerpt = await page.evaluate(() => {
    const line = Array.from(CSS.highlights.get('folio')!)[0] as Range
    const selection = getSelection()!
    selection.removeAllRanges()
    selection.addRange(line)
    return selection.toString()
  })
  expect(excerpt).toBe('using artificial intelligence in predicting patient outcome to')
  const cited = await copy(page, 'with citation')
  expect(cited.plain).toBe('“' + excerpt + '” Jain, col. 1, l. 20.')
  await page.getByRole('button', { name: 'Show in PDF' }).click()
  await expect(page.locator('.pages figure').nth(13).locator('.folioMark')).toBeInViewport()
  await page.locator('#claims .claimTree summary').click()
  await expect(page.locator('.claimBranches > ul > li > button')).toHaveText([
    'Claim 1',
    'Claim 10',
  ])
})

test('grouped cancellations and nested claim parts survive copying', async ({ page }) => {
  await page.goto('/#US20050000001A1')
  await expect(page.locator('#claims-body .claim')).toHaveCount(20)
  const clip = await copy(page, 'all claims')
  expect(clip.plain).toMatch(/8\.?\s*[-–]\s*10\..*cancel/i)
  expect(clip.plain).toContain('22.')
  expect(clip.html).toContain('margin-left')
  expect(clip.html).not.toMatch(/button|<svg|Claim dependency tree/)
})

test('copy numbered list paragraphs once and preserve equations', async ({ page }) => {
  await page.goto('/#US20260100000A1')
  const clip = await copy(page, 'paragraph [0081]')
  expect(clip.plain.match(/\[0081\]/g)).toHaveLength(1)
  expect(clip.plain).toContain('Where BC')
  expect(clip.plain).not.toContain('[0082]')
  const all = await copy(page, 'description')
  expect(all.html.match(/<math\b/g)).toHaveLength(14)
  expect(all.html).toContain('<mfrac')
  expect(all.plain).toContain(')/(')
})

test('keep chemical scripts adjacent and preserve CALS tables', async ({ page }) => {
  await page.goto('/#US20180000016A1')
  const claim = await copy(page, 'Claim 7')
  expect(claim.html).toContain('NH<sub>4</sub><sup>+</sup>')
  expect(claim.plain).toContain('NH4+')
  const section = await copy(page, 'description')
  expect(section.html.match(/<table\b/g)).toHaveLength(4)
  expect(section.html).toContain('colspan="5"')
})

test('missing chemistry assets are explicit and a study miss uses HTML', async ({ page }) => {
  await page.goto('/#US9359325B2')
  await expect(page.getByText(/references chemical structure images/).first()).toBeVisible()
  await expect(page.locator('#description-body mspace[width]').first()).toBeAttached()
  await page.goto('/#US6962155B1')
  await expect(page.locator('.bar strong')).toHaveAttribute('title', 'US6962155B1')
  await expect(page.locator('#claims-body .claim').first()).toBeVisible()
  await expect(page.getByText(/Offline preview · USPTO XML/)).toHaveCount(0)
})

test('a missing formula is visible at claim 19 and excluded from copied text', async ({ page }) => {
  await page.goto('/#US20260358288A1')
  const markers = page.getByRole('img', { name: /Chemical structure missing from text/ })
  await expect(markers).toHaveCount(9)
  const marker = page.locator('#claims-body .missingStructure')
  await expect(marker).toBeVisible()
  expect(await marker.textContent()).toBe('')
  const clip = await copy(page, 'Claim 19')
  expect(clip.plain).toContain('Formula (II)')
  expect(clip.plain + clip.html).not.toMatch(/structure omitted|missingStructure|<img|Check PDF/)
  await expect(page.locator('.reuseStatus')).toContainText('Chemical structure omitted')
})

test('a recovered table citation stays approximate when selected and copied', async ({ page }) => {
  await page.goto('/#US7019912B2?cite=6:60')
  await expect(page.locator('.folio output')).toContainText('≈', { timeout: 45000 })
  const excerpt = await page.evaluate(() => {
    const line = Array.from(CSS.highlights.get('folio')!)[0] as Range
    const selection = getSelection()!
    selection.removeAllRanges()
    selection.addRange(line)
    return selection.toString()
  })
  expect(excerpt).toContain('−2.095')
  page.once('dialog', (d) => d.accept())
  const cited = await copy(page, 'with citation')
  expect(cited.plain).toContain('≈')
  expect(cited.plain).toContain('−2.095')
  expect(cited.html).not.toContain('<a ')
})
