import { expect, test } from '@playwright/test'
import { claimDependencies } from '../src/claimDependencies'
import type { Block } from '../src/model'

test('the grant tree preserves both roots and jumps to a nested claim', async ({ page }) => {
  await page.goto('/#US12500000B2')
  await page.getByRole('button', { name: 'claims', exact: true }).click()
  const drawer = page.locator('#claims .claimTree')
  const summary = drawer.locator('summary')
  await expect(summary).toBeInViewport()
  await expect(drawer.locator('ul').first()).toBeHidden()
  await summary.click()
  await expect(drawer.getByRole('button')).toHaveCount(18)
  const roots = drawer.locator('.claimBranches > ul > li')
  await expect(roots.locator(':scope > button')).toHaveText(['Claim 1', 'Claim 10'])
  await expect(roots.first().locator('ul > li').first().locator('li button')).toHaveText('Claim 3')
  await expect(page.locator('#claims-body')).not.toContainText('Claim dependency tree')
  const link = drawer.getByRole('button', { name: 'Claim 12', exact: true })
  await expect(link).toHaveAttribute('title', 'Jump to claim 12')
  await link.click()
  await expect(page.locator('#claims-body .claim').nth(11)).toBeInViewport()
  await expect(page).toHaveURL(/text=claim-12/)
  await page.getByRole('button', { name: 'claims', exact: true }).click()
  await summary.click()
  await expect(link).toBeHidden()
})

test('grouped canceled claims stay together and link to their source block', async ({ page }) => {
  await page.goto('/#US20050000001A1')
  await page.locator('.claimTree summary').click()
  const range = page.locator('.claimTree').getByRole('button', { name: 'Claim 8-10', exact: true })
  await expect(range.locator('..')).toContainText('Canceled')
  await range.click()
  await expect(page.locator('.claim').nth(7)).toBeInViewport()
})

test('synthetic multiple dependencies, ambiguous wording and conflicting links', () => {
  function block(kind: string, text = '', children: Block[] = []): Block {
    return { kind, text, label: null, attributes: {}, children, id: kind, source_path: '' }
  }
  function claim(n: number, body: string, target?: string) {
    const content = block('text', n + '. ' + body)
    const ref = block('claim_reference', '', [content])
    if (target) ref.attributes.idref = target
    return { ...block('claim', '', [target ? ref : content]), label: String(n), id: String(n) }
  }
  const roots = claimDependencies(
    block('claims', '', [
      claim(1, 'A device.'),
      claim(2, 'Another device.'),
      claim(3, 'A device of either claim 1 or 2.'),
      claim(4, 'A device of any of claims 1–3.'),
      claim(5, 'The device of any preceding claim.'),
      claim(6, 'The device of claim 1.', 'CLM-00002'),
      claim(7, 'The device of claim 8.'),
      claim(8, 'The device of claim 99999999999999999999.'),
      claim(9, 'The device of claim 9.'),
    ]),
  )
  expect(roots[2].parents.map((p) => p.label)).toEqual(['1', '2'])
  expect(roots[3].parents.map((p) => p.label)).toEqual(['1', '2', '3'])
  expect(roots.slice(4).map((n) => n.note)).toEqual(Array(5).fill('Check dependency'))
})
