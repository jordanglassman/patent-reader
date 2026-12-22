import { test, expect } from '@playwright/test'
import editions from '../src/randomEditions.json' with { type: "json" }

test('Random fills the number and opens the other saved edition offline', async ({ page }) => {
  const ids = ['US12500000B2', 'US20010000001A1']
  await page.route('**/v1/library', (route) =>
    route.fulfill({ json: { offline: true, editions: ids } }),
  )
  await page.goto('/#US12500000B2')
  await expect(page.locator('.bar strong')).toHaveAttribute('title', ids[0])
  const button = page.getByRole('button', { name: 'Random', exact: true })
  const input = page.getByLabel('Patent number or URL')
  await input.fill('unused')
  const requests: unknown[] = []
  await page.route('**/v1/documents', async (route) => {
    requests.push(route.request().postDataJSON())
    await route.continue()
  })
  await button.click()
  await expect(page.locator('.bar strong')).toHaveAttribute('title', ids[1])
  await expect(input).toHaveValue('')
  expect(requests).toEqual([{ identifier: ids[1], mode: 'open' }])
  await button.click()
  await expect(page.locator('.bar strong')).toHaveAttribute('title', ids[0])
})

test('Random picks an uncached published edition online and leaves a failed number available', async ({
  page,
}) => {
  const saved = ['US12500000B2']
  await page.route('**/v1/library', (route) =>
    route.fulfill({ json: { offline: false, editions: saved } }),
  )
  await page.goto('/#US12500000B2')
  await expect(page.locator('.bar strong')).toHaveAttribute('title', saved[0])
  await expect(page.locator('header')).not.toContainText(/Online|Offline/)
  const button = page.getByRole('button', { name: 'Random', exact: true })
  const input = page.getByLabel('Patent number or URL')
  let release!: () => void
  const gate = new Promise<void>((resolve) => {
    release = resolve
  })
  await page.route('**/v1/documents', async (route) => {
    await gate
    await route.fulfill({ status: 502, json: { detail: { html: 'Unavailable' } } })
  })
  const sent = page.waitForRequest('**/v1/documents')
  await button.click()
  const { identifier, mode } = (await sent).postDataJSON()
  expect(mode).toBe('open')
  expect(editions).toContain(identifier)
  expect(saved).not.toContain(identifier)
  await expect(input).toHaveValue(identifier)
  await expect(button).toBeDisabled()
  release()
  await expect(page.getByRole('alert')).toBeVisible()
  await expect(input).toHaveValue(identifier)
  await expect(page.locator('.bar strong')).toHaveAttribute('title', saved[0])
  await button.click()
  await expect(input).not.toHaveValue(identifier)
})

test('Random is unavailable with an empty offline library', async ({ page }) => {
  await page.route('**/v1/library', (route) =>
    route.fulfill({ json: { offline: true, editions: [] } }),
  )
  await page.goto('/')
  await expect(page.getByRole('button', { name: 'Random', exact: true })).toBeDisabled()
})

import { pickEdition } from '../src/randomEdition'
import latest from '../src/latestApplications.json' with { type: "json" }

test('Random splits evenly by kind and favors recent applications regardless of pool sizes', () => {
  const counts = { grant: 0, recent: 0, older: 0 }
  for (let i = 0; i < 10; i++) {
    for (let j = 0; j < 10; j++) {
      const draws = [i / 10, j / 10, 0]
      const id = pickEdition(editions, () => draws.shift()!)
      if (latest.includes(id)) counts.recent++
      else if (/A[19]$/.test(id)) counts.older++
      else counts.grant++
    }
  }
  expect(counts).toEqual({ grant: 50, recent: 40, older: 10 })
  for (const id of [latest[0], 'US20010000001A1', 'US2000000A']) {
    expect(pickEdition([id])).toBe(id)
  }
})

test('hosted Random submits one public sample without displaying the shared cache', async ({ page }) => {
  await page.route('**/v1/library', route =>
    route.fulfill({ json: { privateLibrary: true, offline: false, editions: [] } }),
  )
  const opens: string[] = []
  await page.route('**/v1/documents', route => {
    const body = route.request().postDataJSON()
    expect(body.mode).toBe('open')
    opens.push(body.identifier)
    return route.fulfill({ status: 502, json: { detail: { html: 'Unavailable' } } })
  })
  await page.goto('/')
  const button = page.getByRole('button', { name: 'Random', exact: true })
  await expect(button).toHaveAttribute('title', /Open a random US/)
  await expect(page.getByRole('combobox', { name: /^(Cache|Library)$/ })).toHaveCount(0)
  await button.click()
  await expect(page.getByRole('alert')).toBeVisible()
  expect(opens).toHaveLength(1)
  expect(editions).toContain(opens[0])
  await expect(page.getByLabel('Patent number or URL')).toHaveValue(opens[0])
})
