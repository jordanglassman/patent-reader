import { expect, test, type Page } from '@playwright/test'

const input = (page: Page) => page.getByLabel('Patent number or URL')
async function open(page: Page, value: string, edition: string) {
  await input(page).fill(value)
  await input(page).press('Enter')
  await expect(page.locator('.bar strong')).toHaveAttribute('title', edition)
}

test.beforeEach(async ({page,request}) => {
  const library = await (await request.get('/v1/library')).json()
  test.skip(!library.editions.includes('WO2023108697A1') || !library.editions.includes('EP3785419B1'),
    'Requires the combined offline sample')
  expect(library.offline).toBe(true)
  await page.route('**/*', route => {
    if (new URL(route.request().url()).origin !== 'http://127.0.0.1:8153')
      throw Error('Unexpected external browser request')
    return route.continue()
  })
})

test('the main reader switches US, EP and WO editions and restores US navigation', async ({ page }) => {
  await page.goto('/')
  await expect(input(page)).toHaveAttribute('title', /US.*EP.*WO/)
  await expect(page.getByRole('combobox', {name:'Cache'})).toHaveAttribute('title', /US.*EP.*WO/)
  await open(page, '12,500,000', 'US12500000B2')
  await expect(page.locator('#claims-body .claim')).toHaveCount(18)
  await open(page, 'EP 3 785 419 B1', 'EP3785419B1')
  await expect(page.locator('#claims-body .claim')).toHaveCount(14)
  await expect(page.getByAltText('EPO drawing 1')).toBeVisible()
  await open(page, 'https://patents.google.com/patent/WO2023108697A1/en?q=test', 'WO2023108697A1')
  await expect(page.getByAltText('Drawing from page 20')).toBeVisible()
  await expect(page).toHaveURL(/#WO2023108697A1\?drawing=20$/)
  await page.goBack()
  await expect(page.getByAltText('EPO drawing 1')).toBeVisible()
  await page.getByRole('combobox',{name:'Cache'}).selectOption('US20140019331A1')
  await expect(page.locator('.relatedApplications')).toBeVisible()
  await expect(page.locator('.bar strong')).toHaveAttribute('title','US20140019331A1')
})

for (const privateMode of [false,true]) {
  test('EP bibliography to WO and back to US, private=' + privateMode, async ({page}) => {
    await page.goto(privateMode ? '/?private=1' : '/')
    await open(page,'US12500000B2','US12500000B2')
    await open(page,'EP3820579A1','EP3820579A1')
    const link=page.getByRole('button',{name:'Open WO2020012442'})
    await expect(link).toHaveAttribute('title',/PCT application/)
    await link.press('Enter')
    await expect(page.locator('#claims-body .claim')).toHaveCount(20)
    await expect(page.getByAltText('Drawing from page 25')).toBeVisible()
    if (privateMode) expect(new URL(page.url()).hash).toBe('')
    await open(page,'US12500000B2','US12500000B2')
    await expect(page.locator('#claims-body .claim')).toHaveCount(18)
  })
}
