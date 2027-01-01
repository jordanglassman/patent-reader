import { test, expect } from '@playwright/test'

test('footer information and email fallback on a narrow screen', async ({ page }) => {
  await page.addInitScript(() => {
    Object.defineProperty(navigator, 'clipboard', {
      value: {
        writeText: async (text: string) => {
          document.body.dataset.report = text
        },
      },
    })
  })
  await page.setViewportSize({ width: 360, height: 700 })
  await page.goto('/')
  const footer = page.getByRole('contentinfo')
  for (const name of ['About', 'Privacy']) {
    await footer.getByRole('button', { name }).click()
    const dialog = page.getByRole('dialog', { name })
    await expect(dialog).toBeInViewport({ ratio: 1 })
    await expect(dialog).toContainText(name === 'About' ? 'Sources and accuracy' : 'Sensitive research')
    await expect(dialog.getByRole('button', { name: 'Close' })).toBeInViewport()
    await page.keyboard.press('Escape')
  }
  await footer.getByRole('button', { name: 'Submit a bug report' }).click()
  await expect(page.getByText(/Report delivery is unavailable/)).toBeVisible()
  await expect(page.getByRole('button', { name: 'Copy report' })).toBeDisabled()
  await expect(page.getByRole('button', { name: 'Send report' })).toHaveCount(0)
  await expect(page.getByRole('dialog')).toBeInViewport({ ratio: 1 })
  await page.getByLabel('What went wrong?').fill('Copy example')
  await page.getByRole('button', { name: 'Copy report' }).click()
  await expect(page.getByText('Copied', { exact: true })).toBeVisible()
  await expect(page.locator('body')).toHaveAttribute(
    'data-report',
    /Reader description: Copy example/,
  )
  await page.getByText('Cancel', { exact: true }).click()
  await expect(footer.getByRole('button', { name: 'Submit a bug report' })).toBeFocused()
})

for (const privateTab of [false, true]) {
  test('explicit submission, failure and retry, private=' + privateTab, async ({ page }) => {
    const sent: unknown[] = []
    await page.route('**/v1/bug-reports', async (route) => {
      if (route.request().method() === 'GET') return route.fulfill({ json: { enabled: true } })
      sent.push(route.request().postDataJSON())
      if (sent.length === 1) return route.fulfill({ status: 502 })
      await route.fulfill({ status: 204, headers: { 'X-Report-Reference': 'CR-ABCDEF123456' } })
    })
    await page.goto(privateTab ? '/?private=1' : '/')
    const input = page.getByLabel('Patent number or URL')
    await expect(input).toBeEnabled()
    await input.fill('12500000')
    await input.press('Enter')
    await expect(page.locator('.bar strong')).toHaveAttribute('title', 'US12500000B2', {
      timeout: 20000,
    })
    await page.getByText('Submit a bug report').click()
    const dialog = page.getByRole('dialog')
    const edition = dialog.getByRole('checkbox')
    if (privateTab) await expect(edition).toHaveCount(0)
    else await expect(edition).not.toBeChecked()
    const send = dialog.getByRole('button', { name: 'Send report' })
    await expect(send).toBeDisabled()
    await expect(dialog.getByLabel('Category')).toHaveCSS('opacity', '1')
    await dialog.getByLabel('Category').selectOption('Text or formatting')
    await dialog.getByLabel('What went wrong?').fill('Sample problem')
    expect(sent).toHaveLength(0)
    await send.click()
    await expect(dialog.getByText(/could not be confirmed/)).toBeVisible()
    const expected = { category: 'Text or formatting', description: 'Sample problem' }
    expect(sent).toEqual([expected])
    if (!privateTab) await edition.check()
    await send.click()
    await expect(dialog.getByText('Your report has been submitted.', { exact: true })).toBeVisible()
    await expect(dialog.getByRole('status')).toContainText('Reference number: CR-ABCDEF123456')
    expect(sent[1]).toEqual(privateTab ? expected : { ...expected, edition: 'US12500000B2' })
    await dialog.getByText('Done', { exact: true }).click()
    await expect(dialog).toHaveCount(0)
  })
}

test('shared report limit preserves the draft and gives a retry time', async ({ page }) => {
  let attempts = 0
  await page.route('**/v1/bug-reports', (route) => {
    if (route.request().method() === 'GET') return route.fulfill({ json: { enabled: true } })
    attempts++
    return route.fulfill({ status: 429, headers: { 'Retry-After': ['1', '121', '86400'][attempts - 1] } })
  })
  await page.goto('/')
  await page.getByText('Submit a bug report').click()
  const dialog = page.getByRole('dialog')
  const draft = dialog.getByLabel('What went wrong?')
  await draft.fill('Synthetic description')
  for (const wait of ['1 second', '3 minutes', '24 hours']) {
    await dialog.getByRole('button', { name: 'Send report' }).click()
    await expect(dialog.getByRole('status')).toContainText('Try again in ' + wait + '.')
    await expect(draft).toHaveValue('Synthetic description')
    await expect(dialog.getByText(/submitted|Reference number/)).toHaveCount(0)
  }
  expect(attempts).toBe(3)
})

test('disclose GitHub delivery before sending a report', async ({ page }) => {
  await page.route('**/v1/bug-reports', route => route.fulfill({ json: { enabled: true, delivery: 'github' } }))
  await page.goto('/')
  await page.getByText('Submit a bug report').click()
  await expect(page.getByRole('dialog')).toContainText('private Cited References issue tracker on GitHub')
  await expect(page.getByText('Send report')).toHaveAttribute('title', 'Send this report to Cited References')
})
