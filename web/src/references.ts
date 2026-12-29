// Parse locally. A match is a candidate, never evidence that a document exists.
export type Reference = { id: string; review: boolean; missingKind: boolean }
const pattern =
  /(?<![\p{L}\d])(?:(US|EP|WO)[\s:#-]*)?([12]\d{3}(?:\s*[\/.-]\s*|\s+)?(?:\d[ ,.-]+\d{3}[ ,.-]+\d{3}|\d{7}|\d{3}[ ,.-]+\d{3}|\d{6})|\d{1,2}(?:[.,-]\s*|\s+)\d{3}(?:[.,-]\s*|\s+)\d{3}|\d{1,3}[,.]\s*\d{3}|\d{1,11})(?:,?[\s-]*\(?([A-Z]\s*\d{1,2}|A(?![a-z]))\)?)?(?![\p{L}\d])/giu
const foreign =
  /\b(?:CN|JP|KR|GB|DE|FR|CA|AU|IN|ES|RU|TW|CH|IT|BR|MX|PCT|D|RE|USD|ISBN|ISSN|TEL|FAX|DOCKET|SERIAL(?:\s+NUMBER)?|APPLICATION\s+(?:NO|NUMBER)|CONTROL\s+NO)[\s.:#-]*(?:NO\.?\s*)?$/i
export function references(raw: string): Reference[] {
  const input = raw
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
    // Split adjacent list entries without disturbing thousands separators.
    .replace(/(\d{1,2},\d{3},\d{3}|\d{7,11}),(?=\d{1,2},\d{3},\d{3}\b|\d{7,11}\b)/g, '$1; ')
    .replace(/(\b\d{4}\s*\/\s*)(\d{1,6})\s+(\d{1,6})(?!\d)/g, (m, year, a, b) =>
      a.length + b.length === 7 ? year + a + b : m,
    )
  const found = new Map<string, Reference>()
  const trimmed = input.trim()
  for (const m of input.matchAll(pattern)) {
    const [, prefix, number, code] = m
    const start = m.index! + m[0].indexOf(number)
    const before = input.slice(Math.max(0, start - 75), start)
    const after = input.slice(start + number.length, start + number.length + 22)
    // Do not treat a statutory subsection such as 102(a) as a grant.
    const kind =
      code?.toUpperCase() === 'A' && !/^A/i.test(after) && !/^\s+A\b/.test(after)
        ? ''
        : (code ?? '').replace(/\s/g, '').toUpperCase()
    const digits = number.replace(/\D/g, '')
    const office = prefix?.toUpperCase() ?? 'US'
    const tagged =
      !!prefix ||
      /\b(?:pat(?:ent)?s?|pub(?:lication)?s?|pgpub|uspn)\.?\s*(?:nos?\.?|number)?[\s:#-]*$/i.test(
        before,
      )
    if (!prefix && (foreign.test(before) || /\d\s*\/\s*$|[$€£]\s*$|\d[.,-]$/.test(before))) continue
    if (/^[.,]\d{1,3}(?!\d)|^\s*\/\s*\d/.test(after)) continue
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
    const id = office + value + kind
    if (!found.has(id) || !review)
      found.set(id, { id, review, missingKind: office === 'EP' && !kind })
  }
  const explicit = new Set(
    [...found.keys()].filter((id) => /[AB]\d?$/.test(id)).map((id) => id.replace(/[AB]\d?$/, '')),
  )
  return [...found.values()].filter((r) => !explicit.has(r.id))
}
