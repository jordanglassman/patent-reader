// Offline benchmark. Reference offsets are pinned independently of Folio.
// Use the production verifier, parser, selection and lookup implementations.
import { readFileSync, writeFileSync } from 'node:fs'
import { pathToFileURL } from 'node:url'
import { verifyMap, cite, locate, parse, unavailable } from './web/src/folio/citations.mjs'

const read = (path) => readFileSync(path, 'utf8')
const root = 'runs/folio1'
const evidence = 'evidence/folio1'

export function reference(text, label, phrase, position, firstPage) {
  if (phrase === '!ambiguous') return null
  if (!Number.isSafeInteger(position) || position < 0 || !phrase.trim())
    throw Error('Invalid reference pin')
  const [col, line] = label.split(':').map(Number)
  const indices = []
  for (let i = 0; i < text.length; i++) if (!/\s/.test(text[i])) indices.push(i)
  const start = indices[position],
    end = indices[position + phrase.replace(/\s/g, '').length - 1] + 1
  const compact = (s) => s.replace(/\s/g, '').toLowerCase()
  if (
    !Number.isInteger(start) ||
    !Number.isInteger(end) ||
    compact(text.slice(start, end)) !== compact(phrase)
  )
    throw Error('Reference text changed at ' + label + ' — review independently')
  return { col, line, start, end, page: firstPage + Math.floor((col - 1) / 2) }
}

export function classify(actual, expected) {
  if (actual.page !== expected.page) return 'wrong_page'
  if (actual.col !== expected.col) return 'wrong_column'
  const d = Math.abs(actual.line - expected.line)
  return !d ? 'correct' : d === 1 ? 'off_one' : 'off_multiple'
}

export function forward(text, map, r) {
  if (!map) return 'unavailable'
  const value = cite(text, map, r.start, r.end)
  if (!value || value === unavailable) return 'unavailable'
  const [a, b] = parse(value)
  if (a.col !== b.col || a.line !== b.line) return 'split'
  const row = map.lines.find((l) => l.col === a.col && l.line === a.line)
  return (value.startsWith('≈') ? 'approx_' : 'high_') + classify(row, r)
}

export function reverse(text, map, query, refs) {
  if (!map) return 'unavailable'
  let result
  try {
    result = locate(text, map, query)
  } catch (e) {
    if (!/reliably|verified|do not exist|selectable text/.test(e.message)) throw e
    return 'unavailable'
  }
  const confidence = result.approximate ? 'approx_' : 'high_'
  for (const r of refs) {
    if (result.start > r.start || result.end < r.end) return confidence + 'wrong_passage'
    const row = map.ranges.find((l) => l.start <= r.start && l.end >= r.end)
    if (!row) return confidence + 'split'
    const status = classify(row, r)
    if (status !== 'correct') return confidence + status
  }
  return confidence + 'correct'
}

export function run() {
  const { cases, processor } = JSON.parse(read(root + '/cases.json'))
  const pins = JSON.parse(read(evidence + '/positions.json'))
  const [header, ...rows] = read(evidence + '/references.psv')
    .trim()
    .split('\n')
    .map((s) => s.split('|'))
  const results = []
  if (
    new Set(rows.map((r) => r[0])).size !== rows.length ||
    Object.keys(cases).some(
      (key) => cases[key].status !== 'retrieval_failed' && !rows.some((r) => r[0] === key),
    )
  )
    throw Error('Incomplete or duplicate benchmark cases')
  for (const [key, first, ...phrases] of rows) {
    if (phrases.length !== 6 || pins[key]?.length !== 6) throw Error('Invalid reference row ' + key)
    const doc = cases[key]
    if (!doc || !['mapped', 'no_scan_map'].includes(doc.status)) throw Error('Missing case ' + key)
    const { text, mapping: map } = JSON.parse(read(root + '/' + key + '/case.json'))
    if (map) {
      if (map.id !== doc.edition || map.processor !== processor) throw Error('Stale map ' + key)
      verifyMap(
        text,
        map,
        Array.from({ length: doc.pages }, () => ({ width: map.width, height: map.height })),
      )
    }
    const refs = phrases.map((phrase, i) => reference(text, header[i + 2], phrase, pins[key][i], +first))
    for (const [i, r] of refs.entries()) {
      results.push([
        key,
        header[i + 2],
        r ? forward(text, map, r) : 'ambiguous',
        r
          ? reverse(text, map, header[i + 2], [r])
          : 'ambiguous_' +
            (map?.lines.find((l) => l.col + ':' + l.line === header[i + 2])?.status ?? 'unavailable'),
      ])
    }
    for (const [query, sample] of [
      ['col. 2, ll. 44–46', refs.slice(1, 4)],
      ['2:67 through 3:1', refs.slice(4)],
    ]) {
      results.push([
        key,
        query,
        '-',
        sample.every(Boolean) ? reverse(text, map, query, sample) : 'ambiguous',
      ])
    }
  }
  for (const [label, index, range] of [
    ['Selection', 2, false],
    ['Line lookup', 3, false],
    ['Range lookup', 3, true],
  ]) {
    const counts = {}
    for (const row of results) {
      if ((row[2] === '-') !== range) continue
      const outcome = row[index]
      counts[outcome] = (counts[outcome] ?? 0) + 1
    }
    console.log(label, counts)
  }
  writeFileSync(
    root + '/scores.tsv',
    [['key', 'query', 'selection', 'lookup'], ...results].map((r) => r.join('\t')).join('\n') + '\n',
  )
}
if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) run()
