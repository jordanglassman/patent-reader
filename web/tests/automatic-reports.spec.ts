import { expect, test } from '@playwright/test'

for (const mode of ['online', 'private', 'offline', 'disabled']) {
  test('Copy bug report background delivery in ' + mode, async ({ page }) => {
    const sent: string[] = []
    const checks: string[] = []
    await page.addInitScript(() => {
      Object.defineProperty(navigator, 'clipboard', {
        value: {
          writeText: async (text: string) => {
            document.body.dataset.copied = text
          },
        },
      })
    })
    await page.route('**/v1/library', (route) =>
      route.fulfill({ json: { offline: mode === 'offline', editions: [] } }),
    )
    await page.route('**/v1/private', (route) =>
      route.fulfill({ json: { offline: false, token: 'a'.repeat(43) } }),
    )
    await page.route('**/v1/**documents', (route) =>
      route.fulfill({ status: 422, json: { detail: 'invalid' } }),
    )
    await page.route('**/v1/bug-reports', (route) => {
      checks.push(route.request().method())
      return route.fulfill({ json: { automatic: mode !== 'disabled' } })
    })
    await page.route('**/v1/bug-reports/automatic', (route) => {
      sent.push(route.request().postDataJSON().diagnostics)
      return route.fulfill({ status: 502 })
    })
    await page.goto(mode === 'private' ? '/?private=1' : '/')
    const input = page.getByLabel('Patent number or URL')
    await expect(input).toBeEnabled()
    await input.fill('https://patents.google.com/patent/US1A/en?q=secretquery')
    await input.press('Enter')
    const button = page.getByRole('button', { name: 'Copy bug report' })
    await expect(button).toBeVisible()
    if (mode === 'online') await expect.poll(() => sent.length).toBe(1)
    if (mode === 'disabled') await expect.poll(() => checks.length).toBe(1)
    await button.click()
    await expect(page.getByRole('button', { name: 'Copied', exact: true })).toBeVisible()
    const copied = await page.locator('body').getAttribute('data-copied')
    expect(copied).not.toContain('secretquery')
    expect(sent).toEqual(mode === 'online' ? [copied] : [])
    if (mode === 'offline' || mode === 'private') expect(checks).toEqual([])
    if (mode === 'online') {
      await page.getByRole('button', { name: 'Dismiss' }).click()
      await input.press('Enter')
      await expect.poll(() => sent.length).toBe(2)
    }
  })
}
