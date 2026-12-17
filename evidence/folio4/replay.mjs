// Offline checks for the fourth sample. The original phrase pins predate tuning.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { cite, locate, verifyMap } from '../../web/src/folio/citations.mjs'
import { reference, forward, reverse } from '../../score_folio.mjs'

const read = (path) => readFileSync(path, 'utf8').trim()
const { processor, cases } = JSON.parse(read('runs/folio4/cases.json'))
const references = read('evidence/folio4/references.psv').split('\n').slice(1)
const positions = JSON.parse(read('evidence/folio4/positions.json'))
const specialRows = {
  'US7804652/2:26': '5.0<f1/fw<6.5 (1)',
  'US7804652/10:10': '4 49.085 5.72 1.78800 47.4',
  'US6522476/8:24': '0.35<R/f2<0.55 (4)',
  'US6522476/10:35': 'STOP INFINITY 0.700',
}
const qualifiedClaims = new Set(['US4539951/13:5', 'US12016958/24:10'])

// Native sizes observed on the retained PDFs, independent of the generated maps.
const narrow = new Set(['US4539951', 'US5180368', 'US5507390', 'US6243662', 'US6522476', 'US6589086'])

for (const [key, doc] of Object.entries(cases)) {
  test(key + ' round-trips the pinned passages with their qualifiers', () => {
    const { text, mapping } = JSON.parse(read('runs/folio4/' + key + '/case.json'))
    assert.equal(mapping.processor, processor)
    assert.equal(mapping.id, doc.edition)
    const [width, height] = narrow.has(key) ? [2320, 3408] : [2560, 3300]
    verifyMap(text, mapping, Array.from({ length: doc.pages }, () => ({ width, height })))
    const targets = references.filter(row => row.startsWith(key + '|'))
    assert.ok(targets.length)
    for (const target of targets) {
      const [, page, col, n, kind, first, next] = target.split('|')
      const pin = key + '/' + col + ':' + n
      const approx = kind !== 'claim' || qualifiedClaims.has(pin)
      const status = approx ? 'approx_correct' : 'high_correct'
      const refs = [first, next].filter(Boolean).map((phrase, i) => {
        const label = col + ':' + (+n + i)
        const ref = reference(text, label, phrase, positions[pin][i], +page - Math.floor((+col-1)/2))
        assert.equal(forward(text, mapping, ref), status, label)
        assert.equal(reverse(text, mapping, label, [ref]), status, label)
        return ref
      })
      const query = col + ':' + n + (next ? '–' + (+n+1) : '')
      assert.equal(reverse(text, mapping, query, refs), status)
      const span = locate(text, mapping, query)
      assert.equal(cite(text, mapping, span.start, span.end), (approx ? '≈ ' : '') + span.bounds)
      if (kind !== 'claim') {
        assert.equal(text.slice(span.start, span.end).replace(/\s+/g, ' '), specialRows[pin])
      }
    }
  })
}
