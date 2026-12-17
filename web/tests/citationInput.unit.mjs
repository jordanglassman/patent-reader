import assert from 'node:assert/strict'
import test from 'node:test'
import { parse, format, CitationInputError } from '../src/folio/citations.mjs'

const groups = [
  [
    'col. 3, ll. 45-47',
    [
      'col. 3, ll. 45-47',
      'col 3 l 45 - 47',
      'Column 3, lines 45 through 47',
      'col. 3, line 45 to line 47',
      'COL.3 LNS.45–47',
      '3:45—47',
      '3:45 - 3:47',
      'C3L45-47',
      'c.3, l.45 – l.47',
      'column 3 (lines 45-47)',
      'col 3:45 thru 47',
      '3: lines 45-47',
      '3/45-47',
      '3, ll. 45-47',
      'col. 3, 45-47',
      'col 3 at lines 45-47',
      'lines 45-47 of column 3',
      'll. 45 through 47, col. 3',
      'lines 45 to 47 in col. 3',
      'see, e.g., (col. 3, ll. 45–47).',
      '(see col. 3, ll. 45-47)',
      '[3:45−47];',
      ' Col.\u00a03,\nll.\t45\u201147. ',
      '3：45～47',
      'Col. No. 3 Line #45 to 47',
      'col 003, l.l. 045--047',
      '≈ col. 3, ll. 45-47',
    ],
  ],
  [
    'col. 4, l. 12-col. 5, l. 7',
    [
      'col. 4, l. 12-col. 5, l. 7',
      'cols. 4:12–5:7',
      '4:12 through 5:7',
      'Column 4, line 12 to column 5, line 7',
      'from col 4 ln 12 thru col 5 ln 7',
      'C4L12-C5L7',
      '4:12 - col. 5, l. 7',
      'col.4 ll.12—5:7',
      'Col 4, 12 to Col 5, 7',
      'line 12 of col. 4 through line 7 of col. 5',
      '4:12 → 5:7',
      '4:12-5:7',
      'Col. 4, l. 12, to col. 5, l. 7',
      '4/12-5/7',
    ],
  ],
  ['col. 10, l. 2', ['col. 10 l. 2', '10:2', 'line 2 of col. 10', 'C10L2', 'column 10, line 2.']],
]
for (const [expected, inputs] of groups) {
  test('examiner shorthand for ' + expected, () => {
    for (const input of inputs) {
      assert.equal(format(...parse(input)), expected, input)
      assert.deepEqual(parse(input), parse(expected), input)
    }
  })
}
test('ambiguous, invalid and disjoint references do not select text', () => {
  for (const input of [
    '',
    '3',
    'col. 3',
    'lines 45-47',
    '3 45',
    '3-45-47',
    '3:45-',
    '0:12',
    '3:0',
    '3:47-45',
    '4:12-3:15',
    '3:45, 47',
    '3:45 and 47',
    '3:45-47; 4:1-3',
    '3:45-47-48',
    '3:45-47, 49-50',
    'col. 3, ll. 45 et seq.',
    'claim 3, lines 45–47',
    'US1234567B2 col.3 l.45',
    'Fig. 3:45',
    '3:45-9007199254740992',
    '3:45 to col. 4',
    '3:4 5',
    '[0034]',
    '3:45/47',
    '1'.repeat(10000),
  ]) {
    assert.throws(() => parse(input), CitationInputError, input)
  }
})
