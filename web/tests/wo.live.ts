import { expect, test } from '@playwright/test'

test.beforeEach(async ({ page }) => {
  await page.route('**/*', route => {
    if (new URL(route.request().url()).origin !== 'http://127.0.0.1:18685')
      throw Error('Unexpected external browser request')
    return route.continue()
  })
  await page.addInitScript(() => Object.defineProperty(navigator, 'clipboard', {
    value: { writeText: async (s: string) => { document.documentElement.dataset.clip = s } },
  }))
})

test('EP bibliography links to the verified WO, Copy All, PDF and Back', async ({ page }) => {
  await page.goto('/#EP3820579A1')
  const open = page.getByRole('button', { name: 'Open WO2020012442' })
  await expect(open).toHaveAttribute('title', /PCT application/)
  const request = page.waitForRequest(r => r.url().endsWith('/documents') && r.method() === 'POST')
  await open.press('Enter')
  expect((await request).postDataJSON().related_ep).toMatch(/^EP3820579A1@[a-f0-9]{64}$/)
  await expect(page).toHaveURL(/#WO2020012442A1/)
  await expect(page.locator('#claims-body .claim')).toHaveCount(20)
  await expect(page.getByText(/source used OCR/)).toBeVisible()
  await expect(page.getByAltText('Drawing from page 25')).toBeVisible()
  await page.getByRole('button', {name:'Copy all', exact:true}).click()
  await expect(page.locator('html')).toHaveAttribute('data-clip', /OCR-derived/)
  await page.getByRole('button',{name:'PDF',exact:true}).click()
  await expect(page.getByLabel('Jump to PDF page')).toBeVisible()
  await page.goBack()
  await expect(open).toBeVisible()
})

test('new EP link to translated publication keeps original PDF and labels English copy', async ({ page }) => {
  await page.goto('/#EP3974969B1')
  await page.getByRole('button',{name:'Open WO2021008425'}).click()
  await expect(page).toHaveURL(/#WO2021008425A1/)
  await expect(page.locator('article')).toContainText('Machine translated from Chinese')
  await expect(page.locator('#claims-body .claim')).toHaveCount(26)
  await page.getByRole('button', { name: 'Copy all', exact: true }).click()
  const content = await page.locator('html').getAttribute('data-clip')
  expect(content).toContain('Machine translated from Chinese')
  expect(content).not.toContain('一种系统启动方法')
  await expect(page.getByAltText('Drawing from page 22')).toBeVisible()
})

test('direct A2 and reload', async ({ page }) => {
  await page.goto('/')
  const box = page.getByLabel('Patent number or URL')
  await box.fill('WO 2003/079141 A2')
  await box.press('Enter')
  await expect(page).toHaveURL(/#WO2003079141A2/)
  await expect(page.locator('#claims-body .claim')).toHaveCount(10)
  await page.reload()
  await expect(page.locator('#claims-body .claim')).toHaveCount(10)
})

test('private EP link stays private', async ({ page, request }) => {
  const before=await (await request.get('/v1/library')).json()
  await page.goto('/?private=1')
  const box=page.getByLabel('Patent number or URL')
  await box.fill('EP3820579A1')
  await box.press('Enter')
  await page.getByRole('button',{name:'Open WO2020012442'}).click()
  await expect(page.locator('#claims-body .claim')).toHaveCount(20)
  expect(page.url()).not.toContain('WO2020012442')
  expect(await (await request.get('/v1/library')).json()).toEqual(before)
})

test('automatically extracted sheets link to the correct pages and wrap', async ({ page }) => {
  await page.goto('/#WO2023108697A1')
  const gallery = page.getByRole('region', { name: 'Drawings' })
  await expect(gallery.getByAltText('Drawing from page 20')).toBeVisible()
  await expect(gallery.locator('figcaption')).toContainText('Sheet 1 of 4')
  await gallery.getByRole('button', {name:'Previous Sheet'}).click()
  await expect(gallery.getByAltText('Drawing from page 23')).toBeVisible()
  await expect(page).toHaveURL(/drawing=23/)
  await page.reload()
  await expect(gallery.getByAltText('Drawing from page 23')).toBeVisible()
  await gallery.getByRole('button', {name:'Next Sheet'}).click()
  await expect(gallery.getByAltText('Drawing from page 20')).toBeVisible()
})

test('uncorroborated single sheet keeps the PDF open', async ({ page }) => {
  await page.goto('/#WO2009065610A1')
  await expect(page.getByLabel('Jump to PDF page')).toBeVisible()
  await expect(page.getByText(/Drawing sheets have not been verified separately/)).toBeVisible()
})
