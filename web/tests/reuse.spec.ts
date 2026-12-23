import { test, expect, type Page } from '@playwright/test'
import { createHash } from 'node:crypto'

// Receive real ClipboardItem blobs in a private test clipboard. No host clipboard reads or writes.
async function setup(page: Page, mode: 'rich' | 'plain' | 'denied' = 'rich') {
  await page.addInitScript((mode) => {
    const store = { html: '', plain: '', writes: 0 }
    Object.assign(window, { store })
    const clipboard = {
      write:
        mode === 'plain'
          ? undefined
          : async (items: ClipboardItem[]) => {
              if (mode === 'denied') throw new DOMException('Blocked', 'NotAllowedError')
              const item = items[0]
              store.html = await (await item.getType('text/html')).text()
              store.plain = await (await item.getType('text/plain')).text()
              store.writes++
            },
      writeText: async (text: string) => {
        if (mode === 'denied') throw new DOMException('Blocked', 'NotAllowedError')
        store.plain = text
        store.writes++
      },
    }
    Object.defineProperty(navigator, 'clipboard', { value: clipboard })
  }, mode)
  await page.goto('/#US12500000B2')
  await expect(page.locator('.bar strong')).toBeVisible()
}

async function open(page: Page, id: string) {
  await page.getByLabel('Cache', { exact: true }).selectOption(id)
  await expect(page.locator('.bar strong')).toHaveAttribute('title', id)
}
function hash(s: string) {
  return createHash('sha256').update(s.trim().replace(/\s+/g, ' ')).digest('hex')
}
function action(page: Page, name: string) {
  return page.getByRole('button', { name, exact: true })
}
async function copy(page: Page, name: string) {
  await action(page, 'Copy ' + name).click()
  await expect(page.locator('.reuseStatus')).toHaveText('Copied ' + name)
  return page.evaluate(
    () => (window as any).store as { html: string; plain: string; writes: number },
  )
}
async function paste(page: Page) {
  // Chrome's editing engine inserts the two representations independently.
  return page.evaluate(() => {
    const { plain, html } = (window as any).store
    document.querySelector('#editors')?.remove()
    const editors = document.createElement('div')
    editors.id = 'editors'
    editors.style.cssText =
      'position:fixed;top:0;left:-10000px;width:850px;height:600px;overflow:auto'
    document.body.append(editors)
    const text = document.createElement('textarea')
    const rich = document.createElement('div')
    rich.contentEditable = 'true'
    editors.append(text, rich)
    text.focus()
    document.execCommand('insertText', false, plain)
    rich.focus()
    document.execCommand('insertHTML', false, html)
    return { plain: text.value, rich: rich.innerText }
  })
}

test('first, middle, last and all claims match the reviewed solvent publication', async ({
  page,
}) => {
  await setup(page)
  await open(page, 'US20010000001A1')
  // SHA-256 of whitespace-folded M1 source claim blocks, without the preamble.
  const examples = [
    ['Claim 1', '1c30dd8a0250d886023fa2349a16ac389a1c94c6ebb69e4b7f70aa71137a6a3b'],
    ['Claim 8', 'c3a8eeca3fe0950a9bb9b8bd5321611cf6eaab12ef4fe9d61f7844cba29045c5'],
    ['Claim 16', 'fc21a691a25aa4c5f76d117745a6cf8325047cf8302e4c4e5dd220c176ba5264'],
    ['all claims', '7b0703246563e51435c0fad468b83822f4beea6a189074224609ba17973a5c54'],
  ]
  await page.getByRole('button', { name: 'claims', exact: true }).click()
  await page.screenshot({ path: '../runs/claim-actions.png' })
  for (const [i, [name, expected]] of examples.entries()) {
    const clip = await copy(page, name)
    expect(clip.writes).toBe(i + 1)
    expect(clip.html).not.toMatch(/<button|<svg|What is claimed|class=| id=/)
    const pasted = await paste(page)
    expect(hash(pasted.plain)).toBe(expected)
    expect(hash(pasted.rich)).toBe(expected)
    if (i === 0) expect(pasted.plain).toMatch(/comprising:\n+\(a\).*\n+\(b\).*\n+\(c\)/)
    if (i === 3) {
      expect(pasted.plain).toContain('\n16. The method')
      expect(pasted.plain).toContain('The solvent mixture of claim 1 further comprising')
    }
  }
})

test('abstract and description retain their exact scope and numbering', async ({ page }) => {
  await setup(page)
  await open(page, 'US20040000001A1')
  for (const [name, expected] of [
    ['abstract', '97d1bffed568eb83a0a3259fa6d86a8d4afa7c2b58c81dc18064404214667efd'],
    ['description', 'e2dd0b1eaf6d0499e86da45f8ac094d4a58b2a9371098d255bc7b96910cbe46a'],
  ]) {
    const clip = await copy(page, name)
    const pasted = await paste(page)
    expect(hash(pasted.plain)).toBe(expected)
    expect(hash(pasted.rich)).toBe(expected)
    if (name === 'description') {
      expect(clip.plain.match(/\[\d{4}\]/g)).toHaveLength(24)
      expect(clip.plain).toMatch(/\n\[0002\] /)
      expect(clip.html).toContain('<h3>')
    }
  }
})

test('grouped claims, chemistry, superscripts, equations and tables survive rich insertion', async ({
  page,
}) => {
  await setup(page)
  await open(page, 'US20050000001A1')
  expect((await copy(page, 'Claim 8-10')).plain).toBe('8-10. (Cancelled)')
  await open(page, 'US20010000001A1')
  await copy(page, 'description')
  await paste(page)
  await expect(page.locator('#editors sub').first()).toBeAttached()
  await open(page, 'US20020000001A1')
  await copy(page, 'description')
  await paste(page)
  await expect(page.locator('#editors table')).toHaveCount(2)
  await expect(page.locator('#editors table').last().locator('td').last()).toHaveAttribute(
    'colspan',
    '3',
  )
  await open(page, 'US20260100000A1')
  const clip = await copy(page, 'description')
  for (const number of ['0081', '0083', '0088', '0089', '0096', '0110']) {
    for (const content of [clip.plain, clip.html])
      expect(content.split('[' + number + ']')).toHaveLength(2)
  }
  expect(clip.plain.includes('R_(F)=(n-1)/(B\u2062C)')).toBe(true)
  await paste(page)
  await expect(page.locator('#editors math')).toHaveCount(14)
  await expect(page.locator('#editors math').first().locator('mfrac')).toHaveCount(1)
  await expect(page.locator('#editors math msup').first()).toBeAttached()
})

test('preserves superscripts and underlining from the cached grant', async ({ page }) => {
  await setup(page)
  test.skip(
    !(await page
      .getByLabel('Cache', { exact: true })
      .locator('option')
      .filter({ hasText: 'US8734792B2' })
      .count()),
    'requires cached grant',
  )
  await open(page, 'US8734792B2')
  await copy(page, 'description')
  await paste(page)
  await expect(page.locator('#editors sup').first()).toBeAttached()
  await expect(page.locator('#editors u')).toHaveText(['C', 'H', 'O', 'P'])
})

test('plain-only clipboard warns about formatting loss', async ({ page }) => {
  await setup(page, 'plain')
  await action(page, 'Copy Claim 12').click()
  await expect(page.getByRole('alert')).toContainText('plain text only')
  expect(await page.evaluate(() => (window as any).store.plain)).toMatch(/^12\./)
})

test('blocked clipboard selects the exact target for manual copy', async ({ page }) => {
  await setup(page, 'denied')
  await action(page, 'Copy Claim 12').click()
  await expect(page.getByRole('alert')).toContainText('selected')
  const selection = await page.evaluate(() => getSelection()?.toString().trim())
  expect(selection).toBe((await page.locator('.claim').nth(11).innerText()).trim())
  expect(await page.evaluate(() => (window as any).store.writes)).toBe(0)
})

test('manual copy after blocked Copy all claims excludes UI and preamble', async ({ page }) => {
  await setup(page, 'denied')
  await action(page, 'Copy all claims').click()
  await expect(page.getByRole('alert')).toBeVisible()
  const copied = await page.evaluate(() => {
    const data = new DataTransfer()
    const source = getSelection()!.getRangeAt(0).startContainer
    source.dispatchEvent(
      new ClipboardEvent('copy', { clipboardData: data, bubbles: true, cancelable: true }),
    )
    return { html: data.getData('text/html'), plain: data.getData('text/plain') }
  })
  expect(copied.plain).toMatch(/^1\. A method/)
  expect(copied.plain).toContain('\n18. The system')
  expect(copied.html).toContain('predicting patient response')
  expect(copied.html).not.toMatch(/<button|<svg|What is claimed/)
})

async function beginDrag(page: Page) {
  const paragraph = page.locator('#abstract .paragraph').first()
  await paragraph.scrollIntoViewIfNeeded()
  const box = (await paragraph.boundingBox())!
  const start = { x: box.x + 3, y: box.y + 13 }
  await page.mouse.move(start.x, start.y)
  await page.mouse.down()
  await page.mouse.move(start.x + 163, start.y, { steps: 12 })
  return start
}

test('drag copies once on release, while Copy still gets the complete section', async ({
  page,
}) => {
  await setup(page)
  await open(page, 'US20040000001A1')
  await expect(page.getByRole('button', { name: /^Select / })).toHaveCount(0)
  await beginDrag(page)
  expect(await page.evaluate(() => (window as any).store.writes)).toBe(0)
  await page.mouse.up()
  await expect(page.locator('.reuseStatus')).toHaveText('Copied selection')
  const { selected, store } = await page.evaluate(() => ({
    selected: getSelection()?.toString(),
    store: (window as any).store,
  }))
  expect(selected).toContain('collapsible')
  expect(store.writes).toBe(1)
  expect(store.plain).toBe(selected)
  expect(store.html).toBe('<div>' + selected + '</div>')
  const full = await copy(page, 'abstract')
  expect(full.writes).toBe(2)
  expect(hash(full.plain)).toBe('97d1bffed568eb83a0a3259fa6d86a8d4afa7c2b58c81dc18064404214667efd')
})

test('clicks, canceled drags and programmatic selections leave clipboard untouched', async ({
  page,
}) => {
  await setup(page)
  const { x, y } = await beginDrag(page)
  await page.keyboard.press('Escape')
  await page.mouse.up()
  await page.mouse.click(x, y)
  await page.locator('h1').evaluate((el) => getSelection()?.selectAllChildren(el))
  await action(page, 'description').click()
  expect(await page.evaluate(() => (window as any).store.writes)).toBe(0)
})

test('double-click copies the selected word', async ({ page }) => {
  await setup(page)
  await open(page, 'US20040000001A1')
  const paragraph = page.locator('#abstract .paragraph').first()
  await paragraph.dblclick({ position: { x: 42, y: 14 } })
  await expect(page.locator('.reuseStatus')).toHaveText('Copied selection')
  expect(await page.evaluate(() => (window as any).store.plain.trim())).toBe('collapsible')
})

test('denied automatic copy leaves the mouse selection available', async ({ page }) => {
  await setup(page, 'denied')
  await beginDrag(page)
  const before = await page.evaluate(() => getSelection()?.toString())
  await page.mouse.up()
  await expect(page.getByRole('alert')).toContainText('Could not copy selection')
  expect(await page.evaluate(() => getSelection()?.toString())).toBe(before)
  expect(await page.evaluate(() => (window as any).store.writes)).toBe(0)
})

test('paragraph buttons copy only the adjacent numbered or unnumbered paragraph', async ({
  page,
}) => {
  await setup(page)
  const body = page.locator('#description-body')
  const paragraphs = body.locator('.paragraph')
  const buttons = body.getByRole('button', { name: 'Copy paragraph', exact: true })
  await expect(buttons).toHaveCount(108)
  const target = paragraphs.nth(1)
  const expected = (await target.innerText()).trim()
  await buttons.nth(1).click()
  await expect(page.locator('.reuseStatus')).toHaveText('Copied paragraph')
  expect(await page.evaluate(() => (window as any).store.plain)).toBe(expected)

  await open(page, 'US20040000001A1')
  await expect(body.getByRole('button', { name: /^Copy paragraph / })).toHaveCount(24)
  for (const number of ['0001', '0012', '0024']) {
    const label = '[' + number + ']'
    const clip = await copy(page, 'paragraph ' + label)
    expect(clip.plain).toBe((await paragraphs.filter({ hasText: label }).innerText()).trim())
    expect(clip.plain.match(/\[\d{4}\]/g)).toEqual([label])
    expect(clip.html).not.toMatch(/<button|<svg|Copy paragraph/)
  }
  await open(page, 'US20010000001A1')
  const formula = await copy(page, 'paragraph [0029]')
  const pasted = await paste(page)
  for (const text of [pasted.plain, pasted.rich]) {
    expect(text.trim()).toMatch(/^\[0029\]\s+The solvent/)
    expect(text.match(/\[0029\]/g)).toHaveLength(1)
  }
  expect(formula.html).toContain('C<sub>3</sub>H<sub>7</sub>Br')
})

test('edition controls copy exact digits and link to the current edition', async ({ page }) => {
  await setup(page)
  for (const [id, pretty] of [
    ['US12500000B2', 'US 12,500,000 B2'],
    ['US20040000001A1', 'US 2004/0000001 A1'],
  ]) {
    await open(page, id)
    await expect(page.locator('.editionNumber strong')).toHaveText(pretty)
    await expect(page.locator('.editionTools').getByRole('button', { name: /^Copy / })).toHaveCount(
      1,
    )
    await action(page, 'Copy ' + pretty).click()
    await expect(page.locator('.editionTools [role=status]')).toHaveText('Copied ' + pretty)
    expect(await page.evaluate(() => (window as any).store.plain)).toBe(pretty)
    const link = page.getByRole('link', { name: 'Google Patents', exact: true })
    await expect(link).toHaveAttribute('href', 'https://patents.google.com/patent/' + id + '/en')
    await expect(link).toHaveAttribute('target', '_blank')
  }
})

test('blocked clipboard leaves the formatted number selected', async ({ page }) => {
  await setup(page, 'denied')
  await action(page, 'Copy US 12,500,000 B2').click()
  const field = page.getByLabel('Number to copy')
  await expect(field).toBeFocused()
  expect(
    await field.evaluate((e: HTMLInputElement) =>
      e.value.slice(e.selectionStart!, e.selectionEnd!),
    ),
  ).toBe('US 12,500,000 B2')
})

test('US2000000A opens the drawing and preserves incomplete claim 2 with a PDF warning', async ({
  page,
}) => {
  await setup(page)
  test.skip(
    !(await page.getByLabel('Cache', { exact: true }).locator('option').filter({ hasText: 'US2000000A' }).count()),
    'Requires the saved historical grant',
  )
  await open(page, 'US2000000A')
  const warning = page.locator('.warning')
  await expect(warning).toContainText('Claim 2 is missing text')
  await expect(warning).toContainText('no separate abstract')
  await expect(warning).not.toContainText('could not obtain')
  await expect(warning.getByRole('link', { name: 'Open PDF page 3' })).toHaveAttribute(
    'href',
    /\/pdf#page=3$/,
  )
  await expect(page.locator('.gallery img')).toHaveAttribute('alt', 'Drawing from page 1')
  await expect(page.locator('#abstract')).toHaveCount(0)
  await expect(page.locator('#description')).not.toContainText('What I claim is')
  await expect(page.locator('#claims .claim')).toHaveCount(3)
  await page.getByLabel('Jump to claim').selectOption({ label: 'Claim 2' })
  await expect(page.locator('.claim').nth(1)).toBeInViewport()
  const claim = await copy(page, 'Claim 2')
  expect(claim.plain.trim()).toMatch(/^2\. The combination/)
  expect(claim.plain).toContain('of annular windings')
  expect(claim.plain).not.toContain('3. The combination')
  const all = await copy(page, 'all claims')
  expect(all.plain).not.toMatch(/What I claim is|JOSEPH LEDWINKA/)
  expect(all.plain).toContain('3. The combination')
  await expect(warning).toBeVisible()
  await page.getByRole('button', { name: 'PDF', exact: true }).click()
  await expect(page.locator('.pdfViewer canvas')).toHaveCount(3)
})

test('US8293508B2 preserves small capitals in the reader and rich copies', async ({ page }) => {
  await setup(page)
  const id = 'US8293508B2'
  test.skip(
    !(await page.getByLabel('Cache', { exact: true }).locator('option').filter({ hasText: id }).count()),
    'Requires the local small-caps grant',
  )
  await open(page, id)
  await expect(page.locator('.warning')).toHaveCount(0)
  const caps = page.locator('#description .small_caps')
  await expect(caps).toHaveCount(11)
  await expect(caps.first()).toHaveCSS('font-size', '12px')
  const row = page.locator('.copyRow').filter({ has: page.locator('.small_caps') })
  await row.getByRole('button', { name: 'Copy paragraph', exact: true }).click()
  await expect(page.locator('.reuseStatus')).toHaveText('Copied paragraph')
  const clip = await page.evaluate(() => (window as any).store)
  expect(clip.plain).toContain('DICTIONARY OF MICROBIOLOGY AND MOLECULAR BIOLOGY, 2D ED.')
  expect(clip.plain).toContain('THE HARPER COLLINS DICTIONARY OF BIOLOGY')
  expect(clip.html.match(/font-size: 75%/g)).toHaveLength(11)
  expect(clip.html).toContain('D<span style="font-size: 75%;">ICTIONARY OF </span>M')
  await caps.first().scrollIntoViewIfNeeded()
  await row.screenshot({ path: '../runs/smallcaps-reader.png' })
  // Start well inside the run so the first character stays outside the selection.
  await caps.first().evaluate((el) => el.scrollIntoView({ block: 'center', behavior: 'instant' }))
  await caps.first().hover({ position: { x: 12, y: 6 } })
  await page.mouse.down()
  await caps.first().hover({ position: { x: 48, y: 6 } })
  await page.mouse.up()
  await expect(page.locator('.reuseStatus')).toHaveText('Copied selection')
  const selected = await page.evaluate(() => (window as any).store)
  expect(selected.html).toContain('<span style="font-size: 75%;">' + selected.plain + '</span>')
})

test('reviewed inline claim 4 copies separately with a PDF boundary warning', async ({ page }) => {
  await setup(page)
  const id = 'US20260386463A1'
  test.skip(
    !(await page.getByLabel('Cache', { exact: true }).locator('option').filter({ hasText: id }).count()),
    'Requires saved publication',
  )
  await open(page, id)
  await expect(page.locator('.warning')).toContainText('groups claims 3 and 4 together')
  await expect(page.getByRole('link', { name: 'Open PDF page 29' })).toHaveAttribute(
    'href',
    /#page=29$/,
  )
  await expect(page.locator('.claim')).toHaveCount(20)
  const selector = page.getByLabel('Jump to claim')
  await selector.selectOption({ label: 'Claim 4' })
  await expect(page.locator('.claim').nth(3)).toBeInViewport()
  const fourth = await copy(page, 'Claim 4')
  expect(fourth.plain.trim()).toBe(
    '4. The method of claim 1, wherein the calibrated BEM is a Holistic Energy Model.',
  )
  expect(fourth.html).toContain('<b>4</b>')
  const third = await copy(page, 'Claim 3')
  expect(third.plain.trim()).toMatch(/retrofit BEM$/)
})

test('Copy all exports the complete bibliography and each source section once as plain text', async ({ page }) => {
  await setup(page)
  const all = action(page, 'Copy all')
  await expect(all).toHaveAttribute('title', /plain text/)
  await all.click()
  await expect(page.locator('.reuseStatus')).toHaveText('Copied all available text')
  const text = await page.evaluate(() => (window as any).store.plain as string)
  expect(text).toContain('# US12500000B2 — Systems and methods for predicting patient outcome to cancer therapy')
  expect(text).toContain('Inventors: Parag Jain; Rajat Roy; Bijay Shankar Jaiswal')
  expect(text).toContain('Applicants at filing: Pathomiq Inc')
  expect(text).toContain('Grant date: 2025-12-16')
  expect(text.match(/^## .+/gm)).toEqual(['## Abstract', '## Description', '## Claims (18)'])
  expect(text).not.toMatch(/Claim dependency tree|Show less|Copy with citation|Copy all|View in description/)
  const claims = await copy(page, 'all claims')
  expect(text.endsWith(claims.plain)).toBeTruthy()
  await open(page, 'US20040000001A1')
  await all.click()
  await expect(page.locator('.reuseStatus')).toHaveText('Copied all available text')
  const publication = await page.evaluate(() => (window as any).store.plain as string)
  expect(publication).toContain('Application publication date: 2004-01-01')
  expect(publication).not.toContain('Grant date:')
  expect(publication.match(/\[\d{4}\]/g)).toHaveLength(24)
  expect(publication).toContain((await copy(page, 'description')).plain)
})

test('Copy all offers a selected plain text fallback when clipboard permission is denied', async ({ page }) => {
  await setup(page, 'denied')
  await action(page, 'Copy all').click()
  const field = page.getByLabel('All document text')
  await expect(field).toBeFocused()
  expect(await field.evaluate((e: HTMLTextAreaElement) => e.selectionStart === 0 && e.selectionEnd === e.value.length)).toBe(true)
  expect(await field.inputValue()).toContain('## Claims (18)')
  await page.getByTitle('Close manual document copy').click()
  await expect(field).toHaveCount(0)
})
