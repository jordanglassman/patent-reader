// Parse locally. A match is a candidate, never evidence that a document exists.
export type Reference = { id: string; review: boolean; missingKind: boolean; original?: string }
const pattern =
  /(?<![\p{L}\d])(?:(US|EP|WO)[\s:#-]*)?([12]\d{3}(?:\s*[\/.-]\s*|\s+)?(?:\d[ ,.-]+\d{3}[ ,.-]+\d{3}|\d{7}|\d{3}[ ,.-]+\d{3}|\d{6})|\d{1,2}(?:[.,-]\s*|\s+)\d{3}(?:[.,-]\s*|\s+)\d{3}|\d{1,3}[,.]\s*\d{3}|\d{1,11})(?:,?[\s-]*\(?((?!P\s*\d)[A-Z]\s*\d{1,2}|A(?![a-z]))\)?)?(?![\p{L}\d])/giu
// Test the local context before treating a number without an authority as US.
const foreign =
  /\b(?:CN|JP|KR|GB|DE|FR|CA|AU|ES|RU|TW|CH|IT|BR|MX|PCT|D|RE|USD|Japanese|Chinese|German|Korean|Canadian|British|French|Australian|Indian)(?:\s+(?:pat(?:ent)?|app(?:l(?:ication)?)?|pub(?:lication)?|laid-open)\.?){0,4}[\s.:#-]*(?:(?:nos?|number)\.?\s*[:#-]?\s*)?$/i
const administrative =
  /\b(?:ISBN|ISSN|EXHIBIT|EXH|APPENDIX|TEL|FAX|DOCKET|SERIAL|CUSTOMER|CONFIRMATION|CONTROL|APPLICATION\s*\/\s*CONTROL|ATTORNEY\s+REF|FILE|CASE|ORDER|PHONE|ART UNIT|APPLICATION\s+(?:NO|NUMBER))[\s.:#-]*(?:(?:no|number|id)\.?\s*[:#-]?\s*)?$/i
const measurement =
  /^\s*(?:[kmgtµμn]?(?:hz|bytes?|bits?|bps|w|v|ohms?|pa|joules?|watts?|volts?|amps?|seconds?|meters?|grams?)|packets?|frames?|requests?|transactions?|records?|events?|pixels?|cycles?|samples?|rpm|operations?|[kmgt]b|[cmµμn]m|kg|ms|ns|kwh)\b/i

// Only repair US citations with an explicit authority, a complete number
// and a compatible kind. Never substitute letters in surrounding prose.
const grant = /([\dOILB]{1,2}[ \t,._-]{1,6}[\dOILB]{3}[ \t,._-]{1,6}[\dOILB]{3}|[\dOILB]{7,8})/
const publication = /([\dOILB]{4}[ \t/_-]{1,5}[\dOILB](?:[ \t_-]{0,3}[\dOILB]){6}|[\dOILB]{11})/
const kindGap = /[ \t_,\-]{0,5}\(?/
const repairable = new RegExp(
  String.raw`(?<![\p{L}\d])US[ \t_:#-]{0,6}(?:` +
    grant.source +
    kindGap.source +
    '(B[ _-]?[12Il!])|' +
    publication.source +
    kindGap.source +
    '(A[ _-]?[19Il!])' +
    String.raw`)\)?(?![\p{L}\d])`,
  'giu',
)

function normalizeCitations(source: string) {
  const proposals = new Map<number, string>()
  let shift = 0
  const input = source.replace(repairable, (match, g, b, p, a, index) => {
    const rawNumber = (g ?? p).replace(/[ \t,._/-]/g, '').toUpperCase()
    const rawKind = (b ?? a).replace(/[ _-]/g, '').toUpperCase()
    const number = rawNumber.replace(/O/g, '0').replace(/[IL]/g, '1').replace(/B/g, '8')
    const kind = rawKind.replace(/[IL!]/g, '1')
    const changes = (rawNumber.match(/[OILB]/g)?.length ?? 0) + Number(rawKind !== kind)
    if (changes > 3 || (p && !/^[12]/.test(number))) return match
    const canonical = 'US' + number + kind
    // Record the source against its position, so an independent clean
    // citation can still be selected, regardless of order.
    if (changes) proposals.set(index + shift, match)
    shift += canonical.length - match.length
    return canonical
  })
  return { input, proposals }
}

export function references(raw: string): Reference[] {
  const source = raw
    .normalize('NFKC')
    .replace(/[\u00ad\u200b]/g, '')
    .replace(/[‐‑‒–—−]/g, '-')
    .replace(
      /https?:\/\/[^\s<>"()]+/gi,
      (url) =>
        ' ' +
        (/^https?:\/\/patents\.google\.com\/patent\/((?:US|WO|EP)\d+[A-Z]?\d?)(?=[/?#.,;:]|$)/i.exec(
          url,
        )?.[1] ?? '') +
        ' ',
    )
    .replace(/\bUnited States\b/gi, 'US')
    .replace(/\b(?=U\.?\s*S|E\.?\s*P|W\.?\s*O)([UEW])\.?\s*([SPO])\.?(?=\s|[-:#\d])/gi, '$1$2')
    .replace(
      /\b(US|EP|WO)\s+(?:(?:pat(?:ent)?s?|app(?:l(?:ication)?)?|pub(?:lication)?s?|pgpub|nos?|numbers?)\.?[\s:#-]+){1,6}(?=\d)/gi,
      '$1 ',
    )
    .replace(/(\b\d{4}\s*\/\s*)(\d{1,6})\s+(\d{1,6})(?!\d)/g, (m, year, a, b) =>
      a.length + b.length === 7 ? year + a + b : m,
    )
  const { input, proposals } = normalizeCitations(source)
  const found = new Map<string, Reference>()
  const trimmed = input.trim()
  let lastEnd = -1
  for (const m of input.matchAll(pattern)) {
    const [, prefix, number, code] = m
    const start = m.index! + m[0].indexOf(number)
    const before = input.slice(Math.max(0, start - 75), start)
    const after = input.slice(start + number.length, start + number.length + 22)
    // A separated initial in an author name is not a legacy grant kind.
    // Preserve a compact kind followed by sentence punctuation.
    const kind =
      code?.toUpperCase() === 'A' && !/^A/i.test(after) && !/^[ \t]+A\b(?!\.\s*\p{L})/u.test(after)
        ? ''
        : (code ?? '').replace(/\s/g, '').toUpperCase()
    const digits = number.replace(/\D/g, '')
    const office = prefix?.toUpperCase() ?? 'US'
    const tagged =
      !!prefix ||
      /\b(?:pat(?:ent)?s?|pub(?:lication)?s?|pgpub|uspn)\.?\s*(?:nos?\.?|number)?[\s:#-]*$/i.test(
        before,
      )
    // A comma immediately after a complete citation may start a new entry.
    // Don't use a digit from a preceding kind code as part of the next number.
    const adjacent = start === lastEnd + 1 && before.endsWith(',')
    if (
      !prefix &&
      (foreign.test(before) ||
        /\bIN\s*(?:Patent\s*)?(?:No\.?\s*)?$/.test(before) ||
        administrative.test(before) ||
        /\d\s*\/\s*$|[$€£]\s*$/.test(before) ||
        (!adjacent && /\d[.,-]$/.test(before)))
    )
      continue
    if (!tagged && !kind && measurement.test(after)) continue
    if (/^\s*\/\s*\d|^\.\d/.test(after)) continue
    if (
      /^,\d/.test(after) &&
      !/^,(?:\d{1,2},\d{3},\d{3}|\d{4}\/\d{7}|\d{1,3}:\d{1,3}|\d{7,11})(?!\d)/.test(after)
    )
      continue
    let value = digits
    let review = false
    if (office === 'EP') {
      if (digits.length !== 7 || !/^(A[12]|B1)?$/.test(kind) || !Number(digits)) continue
    } else if (office === 'WO') {
      if (digits.length !== 10 || !/^(A[12])?$/.test(kind)) continue
    } else if (digits.length === 11) {
      if (!/^[12]/.test(digits) || !/^(A[19])?$/.test(kind)) continue
      review = !tagged && !kind && !number.includes('/') && !/^20\d{9}$/.test(number)
    } else {
      if (number.includes('/') || !/^(A|B[12])?$/.test(kind)) continue
      if (tagged || kind) value = value.replace(/^0+/, '')
      if (!/^[1-9]\d{0,7}$/.test(value)) continue
      if (value.length < 6 && (!kind || !tagged) && !/^US\s*\d+$/i.test(trimmed)) continue
      if (!tagged && !kind) {
        if (
          value.length < 7 ||
          /^(?:19|20)\d{2}(?:0[1-9]|1[012])(?:0[1-9]|[12]\d|3[01])$/.test(value)
        )
          continue
        if (
          /\b(?:claims?|pages?|figs?|paragraphs?|art unit|phone|order|id|case|file|confirmation)\s*(?:no\.?)?[\s:#-]*$/i.test(
            before,
          )
        )
          continue
        review =
          !number.includes(',') &&
          !(/(?:^|[\n;,])\s*$/.test(before) && /^\s*(?:[\n;,]|$)/.test(after))
      }
    }
    lastEnd = m.index! + m[0].length
    const id = office + value + kind
    const original = proposals.get(m.index!)
    if (original) {
      if (!found.has(id)) found.set(id, { id, review: true, missingKind: false, original })
    } else if (!found.has(id) || !review || found.get(id)?.original)
      found.set(id, { id, review, missingKind: office === 'EP' && !kind })
  }
  const explicit = new Set(
    [...found.keys()]
      .filter((id) => !found.get(id)?.original)
      .filter((id) => /[AB]\d?$/.test(id))
      .map((id) => id.replace(/[AB]\d?$/, '')),
  )
  return [...found.values()].filter((r) => !explicit.has(r.id))
}
