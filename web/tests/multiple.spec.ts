import { test, expect } from '@playwright/test'
import { references } from '../src/references'

// Synthetic rejection language and formatting fixtures. No assertion of publication existence.
const rejection = `Application/Control Number: 17/456,789    Art Unit: 2425  Page 4
Claims 1-3, 7 and 11 are rejected under 35 U.S.C. § 102(a)(1) as anticipated
by Smith et al. (U.S. Patent No. 9,542,677 B1; “Smith”, col. 3, ll. 22–44).
Claims 4 – 6 stand rejected under 35 USC 103 over Smith ('677), in view of
Doe (U.S. Patent Application Publication No. 2022/0123456 A1, ¶¶ [0032]–[0049])
and further in view of Wang (WO 2019/209925 A1) and EP 3 820 579 B1.
See also https://patents.google.com/patent/US9542677B1/en?q=US9999999B1
Filed 10/24/2022. 37 C.F.R. § 1.111. Confidential docket 21345678.`
test('extract from mixed synthetic office-action prose', () => {
  expect(references(rejection).map((r) => r.id)).toEqual([
    'US9542677B1',
    'US20220123456A1',
    'WO2019209925A1',
    'EP3820579B1',
  ])
  expect(
    references(
      '35 USC 102(a)(1); 103(a); 18/345,678; Serial No. 17456789; 20230101; CN 1234567 B1; JP 2020/123456; GB1234567; $1,000,000; EP1234567B2; US1234567A1; https://example.org/US9542677B1',
    ),
  ).toEqual([])
  expect(references('Smith 9542677')).toEqual([
    { id: 'US9542677', review: true, missingKind: false },
  ])
})
test('publication variations, explicit kinds, line breaks, and lists', () => {
  for (const country of [
    'U.S. Pat. No. ',
    'U S ',
    'US-',
    'United States Patent Number ',
    'us',
    '',
  ]) {
    for (const num of [
      '9,542,677',
      '9, 542, 677',
      '9 542 677',
      '9.542.677',
      '9‑542‑677',
      '9542677',
    ]) {
      for (const code of [' B 1', 'b1', ' (B1)', '-B1', ', B1']) {
        const s = country + num + code
        expect(
          references(s).map((r) => r.id),
          s,
        ).toEqual(['US9542677B1'])
      }
    }
  }
  for (const num of [
    '2022 / 0123456',
    '2022-0123456',
    '20220123456',
    '2022 0123456',
    '2022/0,123,456',
    '2022/0123\n456',
    '２０２２／０１２３４５６',
  ]) {
    for (const code of [' A 1', 'a1', ' (A1)', '-A1']) {
      const s = 'U.S. Pub. No. ' + num + code
      expect(
        references(s).map((r) => r.id),
        s,
      ).toEqual(['US20220123456A1'])
    }
  }
  expect(
    references('US9542677, US9542677B1; US9542677B2; US20220123456A9').map((r) => r.id),
  ).toEqual(['US9542677B1', 'US9542677B2', 'US20220123456A9'])
  expect(references('9,542,677,11,597,701').map((r) => r.id)).toEqual(['US9542677', 'US11597701'])
  expect(references('WO 2020 / 012 442 A2, EP-3 820 579-A2').map((r) => r.id)).toEqual([
    'WO2020012442A2',
    'EP3820579A2',
  ])
})
test('preview, selection, blocked opening and retry without duplicates', async ({ page }) => {
  await page.goto('/#US12500000B2')
  await expect(page.locator('article')).toBeVisible()
  await page.getByLabel('Open multiple references').click()
  const d = page.getByRole('dialog')
  await expect(d.getByRole('textbox')).toBeFocused()
  await d.getByRole('textbox').fill(rejection + ' EP 1234567')
  await expect(d.getByText('4 of 5 selected')).toBeVisible()
  await d.getByRole('combobox').selectOption('A2')
  await d.getByRole('checkbox', { name: 'US9542677B1' }).uncheck({ timeout: 3000 })
  await page.evaluate(() => {
    const urls: string[] = []
    Object.assign(window, {
      urls,
      open: () =>
        urls.length === 1 && !urls.includes('retry')
          ? null
          : { location: { replace: (s: string) => urls.push(s) } },
    })
  })
  await d.getByText('Open in windows').click()
  await expect(d.getByRole('status')).toContainText('1 opened')
  await expect(d.getByText('3 of 5 selected')).toBeVisible()
  await page.evaluate(() => (window as any).urls.push('retry'))
  await d.getByText('Open in tabs').click()
  expect(await page.evaluate(() => (window as any).urls)).toEqual([
    '/#US20220123456A1',
    'retry',
    '/#WO2019209925A1',
    '/#EP3820579B1',
    '/#EP1234567A2',
  ])
  await expect(d).toHaveCount(0)
})
test('fresh reader focus and separate windows and tabs', async ({ page, context }) => {
  await page.goto('/')
  const q = page.getByLabel('Patent number or URL')
  await expect(q).toBeEnabled()
  const fresh = context.waitForEvent('page')
  await page.getByLabel('New reader window').click()
  const blank = await fresh
  await expect(blank.getByLabel('Patent number or URL')).toBeFocused()
  await blank.close()
  for (const key of ['Shift+Enter', 'Meta+Enter', 'Control+Enter', 'click']) {
    await q.fill('US 12,500,000 B2')
    const next = context.waitForEvent('page')
    if (key === 'click') await page.getByLabel('Open in new window', { exact: true }).click()
    else await q.press(key)
    const child = await next
    await expect(child.locator('article')).toBeVisible({ timeout: 20000 })
    expect(await child.evaluate(() => window.opener === null)).toBe(true)
    await expect(q).toHaveValue('')
    await expect(page.locator('article')).toHaveCount(0)
    await child.close()
  }
})
test('private windows use a fresh session without putting the reference in the URL', async ({
  page,
  context,
}) => {
  await page.goto('/?private=1')
  const q = page.getByLabel('Patent number or URL')
  await q.fill('US12500000B2')
  const next = context.waitForEvent('page')
  await q.press('Shift+Enter')
  const child = await next
  await expect(child.locator('article')).toBeVisible({ timeout: 20000 })
  await expect(child).toHaveURL(/\/?\?private=1$/)
})

test('batch tabs preserve the source document and pass only unique IDs', async ({
  page,
  context,
}) => {
  // Page 2 precedes the drawings. Pin an actual sheet so late cover
  // detection cannot change the source URL during the batch.
  await page.goto('/#US12500000B2?drawing=5&sheet=full')
  await expect(page.locator('.gallery img')).toHaveAttribute('alt', 'Drawing from page 5')
  await expect(page.locator('article')).toBeVisible()
  const source = page.url()
  const sent: string[] = []
  context.on('request', (req) => {
    if (req.method() === 'POST' && req.url().endsWith('/v1/documents'))
      sent.push(req.postDataJSON().identifier)
  })
  await page.getByRole('button', { name: 'Open multiple references' }).click()
  await page
    .getByRole('dialog')
    .getByRole('textbox')
    .fill(
      'Claim 1 is rejected under 35 U.S.C. § 103 over Smith (US 11,597,701 B2) in view of Baker (US 12,600,000 B2). See also US11597701B2.',
    )
  await page.getByText('Open in tabs').click()
  await expect.poll(() => context.pages().length).toBe(3)
  for (const child of context.pages().filter((p) => p !== page))
    await expect(child.locator('article')).toBeVisible({ timeout: 20000 })
  expect(sent.sort()).toEqual(['US11597701B2', 'US12600000B2'])
  await expect(page).toHaveURL(source)
  await expect(page.locator('article')).toBeVisible()
})

for (const target of ['tabs', 'windows']) {
  test(
    'blank reader takes the first selected reference for ' + target,
    async ({ page, context }) => {
      await page.goto('/')
      await page.getByRole('button', { name: 'Open multiple references' }).click()
      const dialog = page.getByRole('dialog')
      await dialog
        .getByRole('textbox')
        .fill('US12600000B2; US12500000B2; US11597701B2; US12500000B2')
      await dialog.getByRole('checkbox', { name: 'US12600000B2' }).uncheck()
      const next = context.waitForEvent('page')
      await dialog.getByText('Open in ' + target).click()
      const other = await next
      await expect(page.locator('.bar strong')).toHaveAttribute('title', 'US12500000B2')
      await expect(other.locator('.bar strong')).toHaveAttribute('title', 'US11597701B2')
      expect(context.pages()).toHaveLength(2)
    },
  )
}
test('one selection in a blank private reader stays in that session', async ({ page, context }) => {
  await page.goto('/?private=1')
  await page.getByRole('button', { name: 'Open multiple references' }).click()
  const d = page.getByRole('dialog')
  await d.getByRole('textbox').fill('US12500000B2; US12500000B2')
  await d.getByText('Open in tabs').click()
  await expect(page.locator('article')).toBeVisible({ timeout: 20000 })
  await expect(page).toHaveURL(/\?private=1$/)
  expect(context.pages()).toHaveLength(1)
})

test('hovering over search actions keeps the whole toolbar stationary', async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem('cited.theme', 'midnight'))
  await page.goto('/')
  const search = page.getByLabel('Patent number or URL')
  await expect(search).toBeEnabled()
  await expect(page.getByRole('button', { name: 'Random' })).toBeVisible()
  await page.evaluate(() => document.fonts.ready.then(() => true))
  const controls = page.locator('header form button')
  const bounds = () =>
    page.locator('header form, header form input, header form button').evaluateAll((nodes) =>
      nodes.map((node) => {
        const { x, y, width, height } = node.getBoundingClientRect()
        return [x, y, width, height]
      }),
    )
  for (const width of [1440, 1024, 390]) {
    await page.setViewportSize({ width, height: 900 })
    for (const value of ['', 'US9542677B1']) {
      await search.fill(value)
      await page.mouse.move(0, 0)
      const original = await bounds()
      for (const button of await controls.all()) {
        await button.hover()
        expect(await bounds(), width + 'px ' + (await button.getAttribute('title'))).toEqual(
          original,
        )
      }
    }
  }
})

test('private refusal preserves the remaining selection across dismissal and retry', async ({
  page,
  context,
}) => {
  const sent: string[] = []
  context.on('request', (r) => {
    if (r.url().endsWith('/v1/private/documents')) sent.push(r.postDataJSON().identifier)
  })
  await page.goto('/?private=1')
  const multiple = page.getByRole('button', { name: 'Open multiple references' })
  await multiple.click()
  const dialog = page.getByRole('dialog')
  await dialog.getByRole('textbox').fill('US12500000B2; US11597701B2')
  await context.route('**/v1/private', (r) => r.fulfill({ status: 429 }), { times: 1 })
  await dialog.getByText('Open in tabs').click()
  await expect(dialog.getByRole('status')).toContainText('1 opened')
  await expect.poll(() => context.pages().length).toBe(1)
  await dialog.getByText('Keep for later').click()
  await expect(page.locator('article')).toBeVisible()
  await multiple.click()
  await expect(dialog.getByRole('checkbox', { name: 'US12500000B2' })).toBeDisabled()
  await expect(dialog.getByRole('checkbox', { name: 'US11597701B2' })).toBeChecked()
  await dialog.getByText('Retry in windows').click()
  await expect(dialog).toBeHidden()
  await expect.poll(() => sent).toEqual(['US12500000B2', 'US11597701B2'])
  expect(context.pages()).toHaveLength(2)
})

test('private batch budgets the occupied reader and preserves manual OCR approval', async ({
  page,
  context,
}) => {
  // Simulate the hosted ceiling with the offline local server.
  await context.route('**/v1/private', async (route) => {
    const response = await route.fetch()
    await route.fulfill({ response, json: { ...(await response.json()), sessionLimit: 2 } })
  })
  await page.goto('/?private=1')
  const input = page.getByLabel('Patent number or URL')
  await input.fill('US12500000B2')
  await input.press('Enter')
  await expect(page.locator('article')).toBeVisible()
  await page.getByRole('button', { name: 'Open multiple references' }).click()
  const d = page.getByRole('dialog')
  await d.getByRole('textbox').fill('US11597701B2; US 2O15/O195767 A1')
  const correction = d.getByRole('checkbox').last()
  await expect(correction).not.toBeChecked()
  await correction.check()
  await d.getByText('Open in tabs').click()
  await expect(d.getByRole('status')).toContainText('1 opened. Up to 2')
  expect(context.pages()).toHaveLength(2)
  await expect(page.locator('.bar strong')).toHaveAttribute('title', 'US12500000B2')
  await page.keyboard.press('Escape')
  await page.getByRole('button', { name: 'Open multiple references' }).click()
  await expect(correction).toBeChecked()
  await expect(d.getByRole('checkbox').first()).toBeDisabled()
})
