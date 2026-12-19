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
