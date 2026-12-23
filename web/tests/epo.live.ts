import { test, expect } from '@playwright/test'

test.beforeEach(async ({ page }) => {
  await page.route('**/*', route => {
    if (new URL(route.request().url()).origin !== 'http://127.0.0.1:18683')
      throw Error('Unexpected external browser request')
    return route.continue()
  })
})

test('live European publication and cached reopening', async ({ page }) => {
  await page.goto('/')
  await expect(page.getByText(/Live EPO retrieval/)).toBeVisible()
  const input = page.getByLabel('Patent number or URL')
  await input.fill('EP 3 785 419 B1')
  await input.press('Enter')
  await expect(page.locator('#claims-body .claim')).toHaveCount(14)
  await expect(page.locator('article')).toContainText('European Patent Office · Local reader')
  await expect(page.getByAltText('EPO drawing 1')).toBeVisible()
  await page.getByRole('button', { name: 'PDF', exact: true }).click()
  await expect(page.getByLabel('Jump to PDF page')).toBeVisible()
  await page.reload()
  await expect(page.locator('#claims-body .claim')).toHaveCount(14)
  await input.fill('EP3785419')
  await input.press('Enter')
  await expect(page.getByText('Include the EP publication kind A1, A2 or B1.')).toBeVisible()
})

test('private EPO open leaves library unchanged', async ({ page, request }) => {
  const before = await (await request.get('/v1/library')).json()
  await page.goto('/?private=1')
  await expect(page.getByText(/EPO receives the requested number/)).toBeVisible()
  const input = page.getByLabel('Patent number or URL')
  await input.fill('EP 2 278 894 B1')
  await input.press('Enter')
  await expect(page.locator('#claims-body .claim')).toHaveCount(11)
  await expect(page.getByAltText('EPO drawing 1')).toBeVisible()
  expect(page.url()).not.toContain('EP2278894')
  expect(await (await request.get('/v1/library')).json()).toEqual(before)
})
