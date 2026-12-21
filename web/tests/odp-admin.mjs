// Only run against the isolated, synthetic local fixture.
import { chromium, expect } from '@playwright/test'
import { readFileSync } from 'node:fs'

const link = readFileSync(0, 'utf8').trim()
if (!/^http:\/\/127\.0\.0\.1:18682\/admin\/odp#[\w-]{43}$/.test(link)) throw Error('Invalid fixture URL')
const browser = await chromium.launch({ channel: 'chrome' })
try {
  const page = await browser.newPage({ viewport: { width: 960, height: 980 } })
  const origin = new URL(link).origin
  await page.route('**/*', r => new URL(r.request().url()).origin===origin ? r.continue() : r.abort())
  await page.goto(link)
  const status = page.locator('#status')
  const click = name => page.getByRole('button',{name,exact:true}).click()
  await expect(status).toHaveText('Disabled')
  expect(new URL(page.url()).hash).toBe('')
  await page.locator('#hour').fill('4')
  await page.locator('#day').fill('8')
  await click('Save limits')
  await expect(page.locator('#hourUsage')).toHaveText('0 / 4')
  page.once('dialog', d => d.accept())
  await click('Enable fallback')
  await expect(status).toHaveText('Ready')
  const lookup = () => page.evaluate(async () => {
    const response = await fetch('/v1/documents', { method: 'POST',
      headers: {'Content-Type':'application/json'},
      body: JSON.stringify({identifier:'US1234567B2',mode:'refresh'}) })
    return response.json()
  })
  expect((await lookup()).detail.odp).toBe('no_xml')
  await click('Refresh')
  await expect(page.locator('#hourUsage')).toHaveText('1 / 4')
  if (process.env.ODP_SCREENSHOT) await page.screenshot({ path:process.env.ODP_SCREENSHOT,fullPage:true })
  await click('Disable ODP now')
  await expect(status).toHaveText('Disabled')
  await lookup()
  await click('Refresh')
  await expect(page.locator('#hourUsage')).toHaveText('1 / 4')
  await expect(page.locator('#counts')).toContainText('Blocked1')
  page.once('dialog', d => d.accept())
  await click('Unload key')
  await expect(status).toHaveText('No session key')
  await expect(page.locator('#enable')).toBeDisabled()
  await page.setViewportSize({width:375,height:850})
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBeTruthy()
  expect(await page.locator('button,input').evaluateAll(nodes=>nodes.every(n=>n.title.trim()))).toBeTruthy()
  expect(await page.evaluate(()=>localStorage.length + sessionStorage.length)).toBe(0)
  console.log('Local operator controls, outage, emergency stop, mobile layout and tooltips passed')
} finally {
  await browser.close()
}
