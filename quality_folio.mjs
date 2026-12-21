// Use independently reviewed non-whitespace positions only where the phrase still matches.
import { readFileSync } from 'node:fs'
import { forward, reference, reverse } from './score_folio.mjs'
import { verifyMap } from './web/src/folio/citations.mjs'

const { text, mapping, pages, probes } = JSON.parse(readFileSync(0, 'utf8'))
if (mapping) {
  verifyMap(text, mapping, Array.from({ length: pages }, () => ({
    width: mapping.width, height: mapping.height,
  })))
}
const scores = probes.map(({ label, phrase, position, first, sample, type }) => {
  const ref = reference(text, label, phrase, position, first)
  return {
    sample, type, label, page: ref.page,
    selection: forward(text, mapping, ref),
    lookup: reverse(text, mapping, label, [ref]),
  }
})
console.log(JSON.stringify(scores))
