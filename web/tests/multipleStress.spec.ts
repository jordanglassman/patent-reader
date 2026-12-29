import { test, expect, type Page } from '@playwright/test'
import { references } from '../src/references'

// All prose and pairings are synthetic. Never fetch the generated documents.
const selected = (text: string) =>
  references(text)
    .filter((r) => !r.review && !r.missingKind)
    .map((r) => r.id)
const noise = [
  'Application/Control Number: 17/123,456    Art Unit: 3689   Page 3 of 21',
  '35 U.S.C. §§ 102(a)(1), 102(a)(2), 103 and 112(b). 37 C.F.R. § 1.111.',
  'Filed 11/28/2023. Mailed 2024-03-08. Response due 20240608.',
  'See FIGS. 1–12, ¶¶ [0012]–[0018], col. 12, ll. 23–58, claims 1, 5, 11–19.',
  'Application Serial No. 18/456,789. Priority 63/123,456. PCT/US2021/012345.',
  'JP 2020/123456, DE 10 2018 123 456 A1, CN 1234567 B1, GB 1234567.',
  'Examiner (571) 272-1000. Fax 1-800-555-1212. Docket No. 20240001234.',
  'https://example.org/US9999999B1?patent=US1234567B1 and DOI: 10.1000/1234567',
  'The ’677 patent, Jones et al. (Smith at 8:15–19), § 103(a), claims 8–10.',
  'USD 2,000,000.00 and $1,000,000. EP1234567B2 and US D1,234,567 S1.',
]
test('synthetic non-publication controls do not generate requests', () => {
  for (const line of noise) expect(selected(line), line).toEqual([])
  expect(selected(noise.join('\n'))).toEqual([])
})
test('1,200 synthetic rejection combinations retain the exact two references', () => {
  const grants = [
    'U.S. Pat. No. 9,542,677 B1',
    'US9542677B1',
    'us-9-542-677-b1',
    'US 9,542,\n677 B1',
    '9 542 677 (B1)',
    'US\u00a09,542,677\u00a0B1',
  ]
  const apps = [
    'US20220123456A1',
    '2022/0123456 A1',
    'U.S. Pat. App. Pub. No. 2022/0123456 A1',
    'US 2022/0123\n456 A1',
    'US ２０２２／０１２３４５６ Ａ１',
  ]
  const separators = [' in view of ', '\r\nand further in view of ', ' ;\t', ' — combined with ']
  for (const n of noise)
    for (const g of grants)
      for (const a of apps)
        for (const sep of separators) {
          const text = [
            n,
            'Claims 2–8 are rejected under 35 U.S.C. § 103 over Smith (' +
              g +
              ')' +
              sep +
              'Doe (' +
              a +
              ').',
            'Smith (US9542677B1) also teaches the limitation.',
          ].join('\n')
          expect(selected(text), text).toEqual(['US9542677B1', 'US20220123456A1'])
        }
})
test('every split within a seven-digit publication serial and all supported explicit kinds', () => {
  const digits = '0123456'
  for (let i = 1; i < digits.length; i++)
    for (const sep of ['\n', '\r\n', '\t', '\u00a0'])
      for (const kind of ['A1', 'A9']) {
        const input = 'US 2020/' + digits.slice(0, i) + sep + digits.slice(i) + ' ' + kind
        expect(selected(input), input).toEqual(['US20200123456' + kind])
      }
  for (const [id, kinds] of [
    ['EP3820579', ['A1', 'A2', 'B1']],
    ['WO2020012442', ['A1', 'A2']],
    ['US9542677', ['B1', 'B2']],
    ['US20220123456', ['A1', 'A9']],
  ] as const) {
    const ids = kinds.map((k) => id + k)
    expect(selected([id, ...ids, ...ids].join('; '))).toEqual(ids)
  }
})
test('1,000 distinct candidates interleaved with 4,000 duplicates and noise', () => {
  const ids = Array.from({ length: 1000 }, (_, i) => 'US' + (9100000 + i) + 'B2')
  const input = ids
    .map((id, i) => noise[i % noise.length] + '\n' + (id + '; ').repeat(5))
    .join('\n')
  expect(selected(input)).toEqual(ids)
})

const defects: [string, string, string[]][] = [
  [
    'adjacent applications',
    '2019/0123456A1,2020/0123456A1',
    ['US20190123456A1', 'US20200123456A1'],
  ],
  ['adjacent grants', 'US 9,542,677 B1,11,597,701 B2', ['US9542677B1', 'US11597701B2']],
  ['page locator', 'US 9,542,677 p 5', ['US9542677']],
  ['author initial', 'US 9,542,677\nA. Smith', ['US9542677']],
  ['foreign publication', 'JP Patent No. 9,542,677', []],
  ['technical quantity', 'The oscillator runs at 1,000,000 Hz.', []],
  ['administrative ID', 'Application No. 17/123,456; Customer Number 20240001234', []],
]
for (const [name, text, expected] of defects)
  test('recognition regression — ' + name, () => {
    const actual = selected(text)
    expect(actual, text).toEqual(expected)
  })

async function preview(page: Page) {
  const requests: string[] = []
  await page.route('**/*', (route) => {
    const request = route.request()
    const url = new URL(request.url())
    if (
      url.hostname !== '127.0.0.1' ||
      request.method() !== 'GET' ||
      (url.pathname.startsWith('/v1/') && url.pathname !== '/v1/library')
    ) {
      requests.push(request.method() + ' ' + url.pathname)
      return route.abort()
    }
    return route.continue()
  })
  await page.goto('/')
  await page.getByRole('button', { name: 'Open multiple references' }).click()
  const dialog = page.getByRole('dialog')
  const box = dialog.getByRole('textbox')
  await expect(box).toBeFocused()
  return { dialog, box, requests }
}
test('large paste, edits, clearing, escape and reopening send no office action', async ({
  page,
}) => {
  const { dialog, box, requests } = await preview(page)
  const rows = Array.from({ length: 250 }, (_, i) => 'US' + (8100000 + i) + 'B2')
  await box.fill(
    rows.map((r, i) => noise[i % noise.length] + '\n' + (r + '; ').repeat(10)).join('\n'),
  )
  const checks = dialog.getByRole('checkbox')
  await expect(checks).toHaveCount(250)
  await dialog.getByText('Clear selection').click()
  await expect(dialog.getByText('Open in windows')).toBeDisabled()
  await dialog.getByText('Select all').click()
  await checks.last().uncheck()
  await expect(dialog.getByText('249 of 250 selected')).toBeVisible()
  await box.fill('Smith 9542677; EP 3 820 579')
  await expect(dialog.getByText('0 of 2 selected')).toBeVisible()
  await expect(dialog.getByText('Open in tabs')).toBeDisabled()
  await dialog.getByRole('combobox').selectOption('B1')
  await expect(dialog.getByText('1 of 2 selected')).toBeVisible()
  await box.clear()
  await expect(checks).toHaveCount(0)
  await box.fill('SYNTHETIC-PRIVATE-NOTE US9542677B1')
  await box.press('Escape')
  await page.getByRole('button', { name: 'Open multiple references' }).click()
  await expect(box).toHaveValue('')
  expect(
    await page.evaluate(() => JSON.stringify([localStorage, sessionStorage, location.href])),
  ).not.toContain('SYNTHETIC-PRIVATE-NOTE')
  expect(requests).toEqual([])
})
test('block after two successes and retry six references without duplicating earlier windows', async ({
  page,
}) => {
  const { dialog, box, requests } = await preview(page)
  const ids = [
    'US9542677B1',
    'US11597701B2',
    'US20220123456A1',
    'WO2019209925A1',
    'EP3820579B1',
    'US12500000B2',
  ]
  // Aborting the simulated first request can trigger a diagnostic settings check.
  await page.route('**/v1/bug-reports', (route) => route.fulfill({ json: { automatic: false } }))
  const local: string[] = []
  await page.route('**/v1/documents', (route) => {
    local.push(route.request().postDataJSON().identifier)
    return route.abort()
  })
  await box.fill([...ids, ...ids].join('\n'))
  await page.evaluate(() => {
    const urls: string[] = []
    let calls = 0
    Object.assign(window, {
      urls,
      open: () =>
        ++calls === 2 ? null : { location: { replace: (url: string) => urls.push(url) } },
    })
  })
  await dialog.getByText('Open in windows').click()
  await expect(dialog.getByText('4 of 6 selected')).toBeVisible()
  await expect(dialog.getByText('Opened', { exact: true })).toHaveCount(2)
  await dialog.getByText('Open in tabs').click()
  await expect.poll(() => local).toEqual([ids[0]])
  expect(await page.evaluate(() => Reflect.get(window, 'urls'))).toEqual(
    ids.slice(1).map((id) => '/#' + id),
  )
  expect(requests).toEqual([])
})

// Adversarial combinations: no private office actions or live retrieval.
const distractions = [
  'JP Patent No. 9,542,670; CN Patent Application Publication No. 2020/0123456 A1.',
  'Customer No.: 20240001234. Confirmation number 20240001235. Attorney Docket # 20340001236.',
  'Samples at 1,000,000 Hz, 2,500,000 pixels and 3,000,000 bytes.',
  'Japanese Pat. No. 9,542,670; German Patent No. 8,765,432.',
  'Application/Control Number 17/123,456. Filed 11/07/2020. See 37 C.F.R. § 1.111.',
  'PCT/US2021/012345 and https://example.org/US9999999B1?query=US1111111B1',
]
const pairs: [string, string[]][] = [
  ['2019/0123456A1,2020/0123456A1', ['US20190123456A1', 'US20200123456A1']],
  ['US 9,542,677 B1,11,597,701 B2', ['US9542677B1', 'US11597701B2']],
  ['9,542,677,2020/0123456 A1', ['US9542677', 'US20200123456A1']],
  ['EP 3 820 579 B1,WO 2019/209925 A1', ['EP3820579B1', 'WO2019209925A1']],
  ['US9542677B1,11597701B2', ['US9542677B1', 'US11597701B2']],
]
const suffixes = [' p 5', ' (p5)', '\nA. Chen et al.', ',4:10–12', ' at ¶¶ [0020]–[0031]']
function* adversarial() {
  for (const noise of distractions)
    for (const [pair, ids] of pairs)
      for (const locator of suffixes)
        for (const law of [
          '35 U.S.C. § 102(a)(1)',
          '35 USC 103',
          '35 U.S.C. § 103(a)',
          '35 USC § 102(b)',
        ])
          for (const sep of ['\n', '\r\n', '\t', ' — ']) {
            const text = [
              noise,
              'Claims 1–7 are rejected under ' +
                law +
                ' over Doe (U.S. Patent No. 12,500,000' +
                locator +
                ').',
              'Further references: ' + pair + '. See also US 12,500,000.',
              noise,
            ].join(sep)
            yield { text, expected: ['US12500000', ...ids] }
          }
}
test('2,400 synthetic rejection combinations exclude misleading context and preserve exact kinds', () => {
  let count = 0
  for (const { text, expected } of adversarial()) {
    expect(
      references(text).map((r) => r.id),
      text,
    ).toEqual(expected)
    expect(selected(text), text).toEqual(expected)
    count++
  }
  expect(count).toBe(2400)
})
test('explicit legacy kinds, nested punctuation and neighboring publications remain distinct', () => {
  for (const [input, expected] of [
    ['US5123456A. Smith et al.', ['US5123456A']],
    ['US 5,123,456 A (1992)', ['US5123456A']],
    ['JP Patent No. 9,542,677; US Patent No. 9,542,677', ['US9542677']],
    ['See in Patent No. 9,542,677', ['US9542677']],
    ['US 9,542,677 p. 8; US 9,542,677 p5', ['US9542677']],
    ['US 2020/0123456\nA. Garcia', ['US20200123456']],
    ['1,000,000,000 Hz; $1,000,000.00', []],
    [
      'US 9,542,677 B1,11,597,701 B2,2020/0123456 A1',
      ['US9542677B1', 'US11597701B2', 'US20200123456A1'],
    ],
  ] as const)
    expect(selected(input), input).toEqual(expected)
})
test('actual dialog checks all seven regressions and a sample across the new matrix', async ({
  page,
}) => {
  const { dialog, box, requests } = await preview(page)
  const cases = defects.map(([, text, expected]) => ({ text, expected }))
  let index = 0
  for (const example of adversarial()) if (index++ % 97 === 0) cases.push(example)
  for (const { text, expected } of cases) {
    await box.fill(text)
    await expect(dialog.getByRole('checkbox')).toHaveCount(expected.length)
    expect(await dialog.locator('label:has(input:checked)').allTextContents(), text).toEqual(
      expected,
    )
  }
  expect(requests).toEqual([])
})

// Synthetic OCR errors. Proposed spellings are test expectations, not authoritative records.
const ocrText = `US 11,374,85B B2
US 1O,542,O7O B2
US 2O15/O195767 A1
US 2017/02651OO A1
US 2023/0008565 Al
US 2008/0221970 A!`
const separatorText = `US 11 , 374 , 858 B2
US_10542070_B2
US 8,543,-499 B2
US 2015 / 019 57 67 A1
US2017/0265-100A1
US 2001 / 0011245 (A-1)`
const nonReferences = `Attorney Docket No. 20240001234
Application No. 18/111,222
Serial No. 17/456,789
Customer No. 20150195767
Exhibit 12345678
Memory: 8,000,000 bytes
Throughput: 2,000,000 packets per second
Image resolution: 3,000,000 pixels
Cost: $9,542,677
35 USC 102(a)(1); 37 CFR 1.132`
const suggestions = [
  'US11374858B2',
  'US10542070B2',
  'US20150195767A1',
  'US20170265100A1',
  'US20230008565A1',
  'US20080221970A1',
]
const formatted = [
  'US11374858B2',
  'US10542070B2',
  'US8543499B2',
  'US20150195767A1',
  'US20170265100A1',
  'US20010011245A1',
]
test('cases 6–8 keep proposed changes separate from separator cleanup', () => {
  expect(references(ocrText).map((r) => r.original)).toEqual(ocrText.split('\n'))
  expect(references(ocrText).map((r) => r.id)).toEqual(suggestions)
  expect(selected(ocrText)).toEqual([])
  expect(selected(separatorText)).toEqual(formatted)
  expect(references(nonReferences)).toEqual([])
  for (const item of [ocrText + '\n' + separatorText, separatorText + '\n' + ocrText]) {
    expect(selected(item).sort()).toEqual([...formatted].sort())
    expect(
      references(item)
        .filter((r) => r.original)
        .map((r) => r.id),
    ).toEqual(suggestions.slice(-2))
  }
})
test('mixed office actions never approve OCR guesses or lose adjacent clean citations', () => {
  let count = 0
  for (const prefix of ['US ', 'U.S. ', 'U.S. Patent No. ', 'US-', 'US_'])
    for (const [n, raw] of ocrText.split('\n').entries())
      for (const sep of [',', '; ', '\n', ' in view of '])
        for (const noise of [
          'Exhibit 20010011245',
          'Throughput: 2,000,000 packets/s',
          '12,000,000 frames per second',
          'APPENDIX 12345678',
          '3,000,000 transactions per minute',
          '2,000,000 records',
          '8,000,000 requests/sec',
          'Exh. No. 12345678',
          '4,000,000 events/s',
          'Customer number: 20150195767',
        ]) {
          const text =
            noise +
            '\nClaims 2–6 rejected under 35 USC 103 over ' +
            prefix +
            raw.slice(3) +
            sep +
            'US12500000B2.'
          const refs = references(text)
          expect(
            refs.map((r) => r.id),
            text,
          ).toEqual([suggestions[n], 'US12500000B2'])
          expect(selected(text), text).toEqual(['US12500000B2'])
          count++
        }
  expect(count).toBe(1200)
})
test('editing a paste invalidates OCR approvals and bulk selection cannot grant them', async ({
  page,
}) => {
  const { dialog, box, requests } = await preview(page)
  await box.fill(nonReferences)
  await expect(dialog.getByRole('checkbox')).toHaveCount(0)
  await box.fill(separatorText)
  await expect(dialog.getByText('6 of 6 selected')).toBeVisible()
  await box.fill(ocrText)
  await expect(dialog.getByText('0 of 6 selected')).toBeVisible()
  await expect(dialog.getByText('Open in windows')).toBeDisabled()
  await expect(dialog.getByText('Open in tabs')).toBeDisabled()
  await expect(dialog.locator('.ocrPair small bdi')).toHaveText(ocrText.split('\n'))
  await expect(dialog.locator('.ocrPair span bdi')).toHaveText(suggestions)
  const first = dialog.getByRole('checkbox', { name: /US11374858B2/ })
  await first.check()
  await expect(dialog.getByText('1 of 6 selected')).toBeVisible()
  await box.fill(ocrText + '\nUS12500000B2')
  await expect(first).not.toBeChecked()
  await dialog.getByText('Clear selection').click()
  await dialog.getByText('Select uncorrected').click()
  await expect(dialog.getByText('1 of 7 selected')).toBeVisible()
  await expect(first).not.toBeChecked()
  await dialog.getByText('Clear selection').click()
  await first.check()
  await dialog.getByRole('checkbox', { name: /US20170265100A1/ }).check()
  const sent: string[] = []
  await page.route('**/v1/bug-reports', (r) => r.fulfill({ json: { automatic: false } }))
  await page.route('**/v1/documents', (r) => {
    sent.push(r.request().postDataJSON().identifier)
    return r.abort()
  })
  await page.evaluate(() => {
    const urls: string[] = []
    Object.assign(window, {
      urls,
      open: () => ({ location: { replace: (s: string) => urls.push(s) } }),
    })
  })
  await dialog.getByText('Open in tabs').click()
  await expect.poll(() => sent).toEqual(['US11374858B2'])
  expect(await page.evaluate(() => Reflect.get(window, 'urls'))).toEqual(['/#US20170265100A1'])
  expect(requests).toEqual([])
})
