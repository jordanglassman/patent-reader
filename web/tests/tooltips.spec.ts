import { test, expect } from '@playwright/test'
import { readFileSync } from 'node:fs'
import ts from 'typescript'

const controls = 'a,button,input,select,textarea,summary'

test('reader controls declare tooltips even in conditional views', () => {
  const missing: string[] = []
  for (const file of ts.sys.readDirectory('src', ['.tsx'])) {
    const source = ts.createSourceFile(
      file,
      readFileSync(file, 'utf8'),
      ts.ScriptTarget.Latest,
      true,
    )
    function visit(node: ts.Node) {
      if (ts.isJsxOpeningElement(node) || ts.isJsxSelfClosingElement(node)) {
        const attrs = node.attributes.properties.filter(ts.isJsxAttribute)
        const attr = (key: string) => attrs.find((a) => a.name.getText() === key)
        if (
          controls.split(',').includes(node.tagName.getText()) ||
          attr('onClick') ||
          attr('role')?.initializer?.getText() === '"separator"'
        ) {
          const tip = attr('title')?.initializer
          if (!tip || (ts.isStringLiteral(tip) && !tip.text.trim()))
            missing.push(
              file + ':' + (source.getLineAndCharacterOfPosition(node.getStart()).line + 1),
            )
        }
      }
      ts.forEachChild(node, visit)
    }
    visit(source)
  }
  expect(missing).toEqual([])
})

test('admin and admission markup includes tips for all controls', async ({ page }) => {
  for (const filename of ['admin', 'admin_access', 'admission']) {
    const html = readFileSync('../patent_reader/' + filename + '.html', 'utf8')
    const missing = await page.evaluate(
      ({ html, controls }) => {
        const doc = new DOMParser().parseFromString(html, 'text/html')
        return Array.from(doc.querySelectorAll(controls))
          .filter((el) => !el.getAttribute('title')?.trim())
          .map((el) => el.id || el.tagName)
      },
      { html, controls },
    )
    expect(missing, filename).toEqual([])
  }
})

test('reader hover tips describe the next action', async ({ page }) => {
  await page.goto('/#US12500000B2')
  const pdf = page.getByRole('button', { name: 'PDF', exact: true })
  await pdf.hover()
  await expect(pdf).toHaveAttribute('title', 'Show the PDF pane')
  await pdf.click()
  await expect(pdf).toHaveAttribute('title', 'Hide the PDF pane')
  const size = page.getByTitle('Text size')
  await expect(size).toHaveAttribute('title', /Increase to 18 px/)
  for (let i = 0; i < 3; i++) await size.click()
  await expect(size).toHaveAttribute('title', /Reset to 16 px/)
  await page.getByRole('button', { name: 'Appearance', exact: true }).click()
  await expect(page.getByRole('button', { name: 'System' })).toHaveAttribute('title', /device/)
  const missing = await page
    .locator(controls)
    .evaluateAll((nodes) =>
      nodes.filter((n) => !n.getAttribute('title')?.trim()).map((n) => n.outerHTML.slice(0, 100)),
    )
  expect(missing).toEqual([])
})
