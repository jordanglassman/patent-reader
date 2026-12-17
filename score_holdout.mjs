// Offline blind follow-up. Each phrase is pinned independently of Folio.
import { readFileSync, writeFileSync } from 'node:fs'
import { verifyMap } from './web/src/folio/citations.mjs'
import { reference, forward, reverse } from './score_folio.mjs'

const sample = process.argv[2] ?? 'folio2'
if (!['folio2', 'folio3', 'folio4'].includes(sample)) throw Error('Unknown sample')
const root = 'runs/' + sample + '/'
const evidence = 'evidence/' + sample + '/'
const read = (path) => readFileSync(path, 'utf8').trim()
const { cases, processor } = JSON.parse(read(root + 'cases.json'))
const pins = JSON.parse(read(evidence + 'positions.json'))
const docs = new Map()
const results = [['key', 'page', 'type', 'query', 'selection', 'lookup']]
const diagnostics = [['key', 'query', 'status']]
function reason(doc, mapping, col, line) {
  if (!mapping) return doc.status
  const row = mapping.lines.find((l) => l.col === col && l.line === line)
  return row ? (row.reason ?? row.status) : 'missing_column'
}
for (const row of read(evidence + 'references.psv')
  .split('\n')
  .slice(1)) {
  const [key, page, col, line, type, first, next] = row.split('|')
  const id = key + '/' + col + ':' + line
  const positions = pins[id]
  const phrases = next ? [first, next] : [first]
  if (!first || positions?.length !== phrases.length)
    throw Error('Invalid pins ' + id)
  delete pins[id]
  const doc = cases[key]
  if (!docs.has(key)) {
    if (doc.status === 'identity_unverified') docs.set(key, {})
    else {
      if (!['mapped', 'no_scan_map'].includes(doc.status))
        throw Error('Processing failed ' + key)
      const data = JSON.parse(read(root + key + '/case.json'))
      const map = data.mapping
      if (map) {
        if (map.processor !== processor || map.id !== doc.edition)
          throw Error('Stale map ' + key)
        verifyMap(
          data.text,
          map,
          Array.from({ length: doc.pages }, () => ({
            width: map.width,
            height: map.height,
          })),
        )
      }
      docs.set(key, data)
    }
  }
  const { text, mapping } = docs.get(key)
  const refs = phrases.map((phrase, i) => {
    const label = col + ':' + (+line + i)
    const ref =
      text &&
      reference(
        text,
        label,
        phrase,
        positions[i],
        +page - Math.floor((+col - 1) / 2),
      )
    if (
      !ref ||
      !mapping ||
      !mapping.ranges.some((r) => r.col === +col && r.line === +line + i)
    ) {
      diagnostics.push([key, label, reason(doc, mapping, +col, +line + i)])
    }
    results.push([
      key,
      page,
      type,
      label,
      ref ? forward(text, mapping, ref) : doc.status,
      ref ? reverse(text, mapping, label, [ref]) : doc.status,
    ])
    return ref
  })
  if (next) {
    const query = col + ':' + line + '–' + (+line + 1)
    results.push([
      key,
      page,
      type,
      query,
      '-',
      text ? reverse(text, mapping, query, refs) : doc.status,
    ])
  }
}
if (Object.keys(pins).length || docs.size !== Object.keys(cases).length)
  throw Error('Incomplete sample')
writeFileSync(
  root + 'scores.tsv',
  results.map((row) => row.join('\t')).join('\n') + '\n',
)
writeFileSync(
  root + 'diagnostics.tsv',
  diagnostics.map((row) => row.join('\t')).join('\n') + '\n',
)
