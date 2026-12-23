import type { Block } from './model'

// Use visible wording only. Source callouts sometimes identify dates or quantities.
const part =
  /\b(?:adapter|antenna|arm|assembly|axis|base|battery|band|beam|block|board|body|bolt|bore|bracket|button|cable|camera|cap|channel|chip|circuit|circuitry|coil|component|computer|conductor|connector|contact|controller|cover|coupling|device|display|door|drive|edge|electrode|element|end|engine|face|fastener|filter|flange|frame|gear|groove|handle|head|heater|hole|housing|input|interface|layer|lens|lever|limb|line|link|lug|machine|member|memory|module|motor|network|node|opening|output|panel|part|pin|pipe|plate|port|portion|processor|pump|receiver|reference numeral|ring|rod|roller|screen|seal|sensor|server|shaft|sheet|signal|slot|spring|step|stopper|support|surface|switch|system|terminal|tip|transmitter|tube|unit|valve|wall|wheel|wire)s?$/i
const quantity =
  /^(?:[.,]\d|\s*(?:[%°±×=]|[-–—/]\s*\d)|\s+(?:to|through|times|mm|cm|nm|km|m|ml|mg|g|kg|hz|khz|mhz|ghz|v|volts?|amps?|pixels?|bits?|bytes?|degrees?|percent|seconds?|minutes?|hours?|days?|inches|feet)\b)/i
const nonPart =
  /\b(?:amino acids?|residues?|days?|hours?|minutes?|seconds?|years?|examples?|claims?|figs?|figures?|tables?|volumes?|pages?|seq id no|ep|us|total|patents?)\.?$/i

export function plainNumerals(text: string, previous?: Block) {
  const hits: { offset: number; value: string }[] = []
  const callout = previous?.kind === 'figure_reference' ? previous.attributes : undefined
  let end = -1
  for (const match of text.matchAll(/\b[1-9]\d{0,4}[a-zA-Z]?\b/g)) {
    const value = match[0]
    const offset = match.index
    const before = text.slice(Math.max(0, offset - 70), offset)
    const after = text.slice(offset + value.length, offset + value.length + 60)
    if (quantity.test(after) || /^(?:18|19|20)\d\d$/.test(value)) continue
    const marked =
      callout?.id === value && !before.trim() && offset <= 70 && !nonPart.test(callout.label ?? '')
    const named = /\s$/.test(before) && part.test(before.trimEnd())
    const listed =
      end >= 0 &&
      offset - end < 24 &&
      /^(?:,\s*(?:(?:and|or)\s+)?|\s+(?:and|or)\s+)$/i.test(text.slice(end, offset))
    if (marked || named || listed) {
      hits.push({ offset, value })
      end = offset + value.length
    }
  }
  return hits
}
