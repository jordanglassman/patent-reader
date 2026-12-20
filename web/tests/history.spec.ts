import { expect, test, type Page } from '@playwright/test'

async function hosted(page: Page) {
  await page.route('**/v1/library', (route) =>
    route.fulfill({ json: { privateLibrary: true, editions: [], offline: true } }),
  )
}

test('hosted startup retires only legacy history and keeps navigation in URLs', async ({
  page,
}) => {
  await hosted(page)
  await page.goto('/')
  await expect(page.getByLabel('Patent number or URL')).toBeEnabled()
  await page.evaluate(() => {
    localStorage.setItem('lastEdition', 'US12500000B2')
    localStorage.setItem('privateLibrary', 'malformed legacy data')
    localStorage.setItem('citationName.v1.US12500000B2', 'Jain II')
    localStorage.setItem('figureLabels:synthetic:3', '1')
    localStorage.setItem('citedCopy.v1', '{"kind":true}')
    localStorage.setItem('cited.theme', 'paper')
  })
  const opens: string[] = []
  page.on('request', (r) => {
    if (r.url().endsWith('/v1/documents')) opens.push(r.postDataJSON().identifier)
  })
  await page.reload()
  const input = page.getByLabel('Patent number or URL')
  await expect(input).toBeEnabled()
  await expect(page.locator('article')).toHaveCount(0)
  await expect(page.getByRole('combobox', { name: /^(Cache|Library)$/ })).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'Random' })).toHaveCount(0)
  expect(opens).toEqual([])
  const stored = () => page.evaluate(() => ({ ...localStorage }))
  const prefs = { 'citedCopy.v1': '{"kind":true}', 'cited.theme': 'paper' }
  const expected = {
    ...prefs,
    'citationName.v1.US12500000B2': 'Jain II',
    'figureLabels:synthetic:3': '1',
  }
  expect(await stored()).toEqual(expected)
  for (const id of ['US12500000B2', 'US20040000001A1']) {
    await input.fill(id)
    await input.press('Enter')
    await expect(page.locator('.bar strong')).toHaveAttribute('title', id)
    expect(await stored()).toEqual(expected)
  }
  await page.goBack()
  await expect(page.locator('.bar strong')).toHaveAttribute('title', 'US12500000B2')
  await page.goForward()
  await expect(page.locator('.bar strong')).toHaveAttribute('title', 'US20040000001A1')
  await page.goto('/')
  await expect(input).toBeEnabled()
  await expect(page.locator('article')).toHaveCount(0)
  expect(await stored()).toEqual(expected)
  const other = await page.context().newPage()
  await hosted(other)
  await other.goto('/#US12500000B2?cite=1:20')
  await expect(other.locator('.folio output')).toHaveText('col. 1, l. 20')
  await other.getByRole('button', { name: 'Citation options' }).click()
  const name = other.getByLabel('Custom citation name')
  await expect(name).toHaveValue('Jain II')
  const clear = page.getByRole('button', { name: 'Clear saved personalizations' })
  await expect(clear).toHaveAttribute('title', /figure labels/)
  page.once('dialog', (d) => d.dismiss())
  await clear.click()
  expect(await stored()).toEqual(expected)
  page.once('dialog', (d) => d.accept())
  await clear.click()
  await expect(page.getByRole('status')).toContainText('cleared')
  expect(await stored()).toEqual(prefs)
  await expect(name).toHaveValue('')
  await other.close()
})

test('private selections leave the clipboard unchanged until explicit copy', async ({ page }) => {
  await page.addInitScript(() => {
    Object.defineProperty(navigator, 'clipboard', {
      value: {
        write: async ([item]: ClipboardItem[]) => {
          Object.assign(window, { clip: await (await item.getType('text/plain')).text() })
        },
      },
    })
  })
  await page.goto('/?private=1')
  const input = page.getByLabel('Patent number or URL')
  await input.fill('US12500000B2')
  await input.press('Enter')
  const abstract = page.locator('#abstract-body')
  await abstract.dblclick({ position: { x: 42, y: 14 } })
  const selection = await page.evaluate(() => getSelection()?.toString())
  expect(selection?.trim()).toBeTruthy()
  expect(await page.evaluate(() => (window as any).clip)).toBeUndefined()
  await page.getByRole('button', { name: 'Copy with citation', exact: true }).click()
  await expect
    .poll(() => page.evaluate(() => (window as any).clip))
    .toBe('“' + selection + '” Jain, Abstract.')
})

test('local inventory remains available without opening a saved document', async ({ page }) => {
  await page.goto('/')
  const cache = page.getByRole('combobox', { name: 'Cache', exact: true })
  await expect(cache).toBeVisible()
  await expect(cache).toHaveAttribute('title', 'Open a locally cached document')
  await expect(page.locator('header label.library')).toContainText('Cache')
  await expect(page.getByLabel('Library')).toHaveCount(0)
  await expect(page.locator('article')).toHaveCount(0)
  await cache.selectOption('US12500000B2')
  await expect(page.locator('article')).toBeVisible()
  expect(await page.evaluate(() => Object.keys(localStorage))).toEqual([])
})

test('blocked history migration warns without preventing a direct link', async ({ page }) => {
  await hosted(page)
  await page.addInitScript(() => {
    Storage.prototype.removeItem = () => {
      throw new DOMException('Blocked', 'SecurityError')
    }
  })
  await page.goto('/#US12500000B2')
  await expect(page.getByText(/Previous reading history could not be cleared/)).toBeVisible()
  await expect(page.locator('article')).toBeVisible()
})
