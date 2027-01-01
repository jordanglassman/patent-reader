import { familyTree } from '../src/familyTree'
import { expect, test } from '@playwright/test'
import { relatedApplications } from '../src/relatedApplications'
import type { Block } from '../src/model'

for (const [edition, number] of [
  ['US20140019331A1', '11/977,738'],
  ['US12500000B2', '17/971,778'],
  ['US20260380856A1', '18/405,450'],
  ['US20230176187A1', '10-2021-0171135'],
]) {
  test('Related applications quotes the description for ' + edition, async ({ page }) => {
    await page.goto('/#' + edition)
    const drawer = page.locator('.relatedApplications')
    await expect(drawer.locator(':scope > summary')).toBeVisible()
    await expect(drawer.locator('p')).toBeHidden()
    await drawer.locator(':scope > summary').click()
    const family = drawer.getByRole('group', { name: 'Family tree' })
    await expect(family).toContainText(number)
    await expect(drawer.locator('p')).toBeHidden()
    if (edition === 'US20140019331A1') {
      const first = family.locator(':scope > ul > li')
      await expect(first).toHaveCount(1)
      await expect(first.locator('b')).toHaveText([
        '11/977,738',
        '11/257,379',
        '60/982,646',
        '11/924,333',
        '11/257,379',
      ])
      const branches = first.locator(':scope > ul > li')
      await expect(branches).toHaveCount(3)
      await expect(branches.nth(1)).toContainText('Benefit of 60/982,646 (provisional)')
      await expect(branches.last().locator('li')).toContainText(
        'Continuation-in-part of 11/257,379',
      )
      await expect(family).not.toContainText('Partial tree')
    }
    if (edition === 'US12500000B2')
      await expect(family.locator('li li')).toContainText('Continuation of 16/718,549')
    if (edition === 'US20260380856A1')
      await expect(family.locator('li li')).toContainText('Benefit of 63/611,621')
    await drawer.getByText('Original paragraph', { exact: true }).click()
    const original = page.locator('#description-body .paragraph').first()
    await expect(drawer.locator('p').first()).toHaveText(await original.innerText())
    await expect(drawer).toContainText(number)
    if (edition === 'US20140019331A1') {
      await expect(drawer.locator('p')).toHaveCount(1)
      for (const value of ['[0001]', '11/257,379', '60/982,646', '11/924,333'])
        await expect(drawer).toContainText(value)
    }
    await expect(drawer).not.toContainText('BACKGROUND')
    await drawer.getByRole('button', { name: 'View in description' }).click()
    await expect(original).toBeInViewport()
  })
}

test('synthetic boundaries preserve multiple statements and exclude unrelated text', () => {
  function block(kind: string, text: string, children: Block[] = []): Block {
    return { kind, text, children, source_path: '', attributes: {}, label: null, id: kind }
  }
  const paragraph = (text: string) => block('paragraph', '', [block('text', text)])
  const section = (...children: Block[]) => block('description', '', children)
  const title = block('heading', '', [block('text', 'Cross-reference to related applications')])
  const background = block('heading', '', [block('text', 'Background')])
  const first = paragraph('This application is a continuation-in-part of the earlier filing.')
  const next = paragraph('That application claims priority to another filing.')
  expect(relatedApplications(section(title, first, next, background, first))).toHaveLength(2)
  expect(relatedApplications(section(background, first))).toEqual([])
  expect(relatedApplications(section(title, paragraph('Not applicable.')))).toEqual([])
  expect(relatedApplications(section(first, next))).toHaveLength(1)
  expect(relatedApplications()).toEqual([])
})

test('synthetic ambiguous shorthand and unsupported wording stay unresolved', () => {
  const text =
    'This is a continuation of application No. 12/345,999. ' +
    'This is a divisional of application No. 14/567,999. ' +
    'The ’999 application claims priority to application No. 11/000,001.'
  const result = familyTree([{ text }])
  expect(result.partial).toBe(true)
  expect(result.root).toHaveLength(2)
  expect(result.root.every((node) => !node.parents.length)).toBe(true)
  expect(familyTree([{ text: 'See application No. 12/345,678.' }])).toEqual({
    root: [],
    partial: true,
  })
})

test('family publications are loaded on demand and navigate to the exact edition and back', async ({ page }) => {
  const requests: string[] = []
  page.on('request', r => { if (r.url().endsWith('/family')) requests.push(r.url()) })
  await page.goto('/#US12500000B2')
  const drawer = page.locator('.relatedApplications')
  await expect(drawer).toBeVisible()
  expect(requests).toHaveLength(0)
  await drawer.locator(':scope > summary').click()
  const family = page.getByRole('navigation', { name: 'Patent family' })
  const publication = family.getByRole('link', { name: 'US 2025/0062032 A1' })
  await expect(publication).toHaveAttribute('href', '/#US20250062032A1')
  await expect(family.locator('a[href="/#US11972870B2"]')).toHaveCount(1)
  await expect(family).toContainText('Continuation parent')
  await expect(family.locator('a[href="/#US11482335B2"]')).toHaveCount(1)
  await publication.click()
  await expect(page.locator('.bar strong')).toHaveAttribute('title', 'US20250062032A1')
  await page.goBack()
  await expect(page.locator('.bar strong')).toHaveAttribute('title', 'US12500000B2')
})

test('continuation-in-part links work in both directions', async ({ page }) => {
  await page.goto('/#US20260383835A1')
  for (const [edition, side] of [['US20260387851A1', 'parent'], ['US20260383835A1', 'child']]) {
    await page.locator('.relatedApplications > summary').click()
    const row = page.locator('.familyRow').filter({ hasText: 'Continuation-in-part ' + side })
    await row.locator('a[href="/#' + edition + '"]').click()
    await expect(page.locator('.bar strong')).toHaveAttribute('title', edition)
  }
})

test('divisional children and private navigation never add private edition URLs', async ({ page }) => {
  await page.goto('/#US7417077B2')
  await page.locator('.relatedApplications > summary').click()
  await expect(page.locator('.familyRow').filter({ hasText: 'Divisional child' })).toHaveCount(2)
  await page.goto('/?private=1')
  const query = page.getByLabel('Patent number or URL')
  await query.fill('US12500000B2')
  await query.press('Enter')
  await page.locator('.relatedApplications > summary').click()
  const family = page.getByRole('navigation', { name: 'Patent family' })
  await expect(family).toBeVisible()
  await expect(family.locator('a')).toHaveCount(0)
  await family.getByRole('button', { name: 'US 2025/0062032 A1' }).click()
  await expect(page.locator('.byline')).toContainText('US20250062032A1')
  expect(page.url()).toMatch(/\?private=1$/)
})

test('reported continuation follows the specification and discloses the conflicting table', async ({ page }) => {
  const edition = 'US20260117133A1'
  const library = await page.request.get('/v1/library')
  expect(library.ok()).toBe(true)
  const { editions } = await library.json()
  test.skip(!editions.includes(edition) || !editions.includes('US12530348B2'), 'Saved continuation pair required')
  await page.goto('/#' + edition)
  await page.locator('.relatedApplications > summary').click()
  const family = page.getByRole('navigation', { name: 'Patent family' })
  await expect(family).toContainText('parent table disagrees')
  await expect(family.locator('a[href="/#US12516258B2"]')).toHaveCount(0)
  const row = family.locator('.familyRow').filter({ hasText: '18/680,514' })
  await expect(row).toContainText('Continuation parent')
  await row.locator('a[href="/#US12530348B2"]').click()
  await expect(page.locator('.bar strong')).toHaveAttribute('title', 'US12530348B2')
})
