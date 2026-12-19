import { formattedNumber } from './EditionTools'
import { formats } from './clipboard'
import { cite, unavailable } from './folio/citations.mjs'
import { offsets, type Index } from './folio/reader'
import type { DocumentTree } from './model'
import { privateMode } from './private'
import { pinpoint } from './readerLink'

export type CitationStyle = 'inventor' | 'standard' | 'compact'
export const defaults = {
  quotes: true,
  kind: false,
  links: false,
  symbol: false,
  number: false,
  style: 'inventor' as CitationStyle,
}
export type Preferences = typeof defaults
const key = 'citedCopy.v1'

export function preferences(): Preferences {
  if (privateMode) return defaults
  try {
    const saved = JSON.parse(localStorage.getItem(key) ?? '{}')
    const result = { ...defaults }
    for (const name of ['quotes', 'kind', 'links', 'symbol', 'number'] as const) {
      if (typeof saved?.[name] === 'boolean') result[name] = saved[name]
    }
    if (['inventor', 'standard', 'compact'].includes(saved?.style)) result.style = saved.style
    else if (saved?.compact === true) result.style = 'compact'
    return result
  } catch {
    return defaults
  }
}

export function savePreferences(options: Preferences) {
  if (!privateMode) localStorage.setItem(key, JSON.stringify(options))
}

const nameKey = (edition: string) => 'citationName.v1.' + edition
export function customName(edition: string) {
  if (privateMode) return ''
  try {
    return localStorage.getItem(nameKey(edition))?.slice(0, 80) ?? ''
  } catch {
    return ''
  }
}
export function saveName(edition: string, value: string) {
  if (privateMode) return
  if (value.trim()) localStorage.setItem(nameKey(edition), value.trim())
  else localStorage.removeItem(nameKey(edition))
}

// Metadata contains display names, not separately verified family names.
export function surname(full?: string) {
  if (typeof full !== 'string') return ''
  const name = full
    .trim()
    .replace(/\s+/g, ' ')
    .replace(/,? (?:Jr\.?|Sr\.?|II|III|IV|V)$/i, '')
  if (
    /^(unknown inventor|not (listed|provided|available)|inventor unknown|name withheld)$/i.test(
      name,
    )
  )
    return ''
  const word = /^\p{L}[\p{L}\p{M}]*(?:['’‐‑-]\p{L}[\p{L}\p{M}]*)*$/u
  const valid = (s: string) => word.test(s) && s.length > 1
  const parts = name.split(/, */)
  if (
    parts.length === 2 &&
    parts[1].split(' ').every((t) => word.test(t) || /^\p{L}\.$/u.test(t)) &&
    parts[0].split(' ').every(valid)
  )
    return parts[0]
  const tokens = name.split(' ')
  if (tokens.length < 2 || !tokens.every((t) => word.test(t) || /^\p{L}\.$/u.test(t))) return ''
  let i = tokens.length - 1
  if (!valid(tokens[i]) || tokens[i].toUpperCase() === tokens[i].toLowerCase()) return ''
  const caps = tokens
    .map((t, j) => (valid(t) && t === t.toUpperCase() && t !== t.toLowerCase() ? j : -1))
    .filter((j) => j >= 0)
  if (caps.length === 1 && caps[0] === 0) return tokens[0]
  if (caps.length && !caps.includes(i)) return ''
  while (
    i > 1 &&
    /^(?:da|das|de|del|della|der|den|di|do|dos|du|la|le|van|von|zu|zur)$/i.test(tokens[i - 1])
  )
    i--
  return tokens.slice(i).join(' ')
}

type Reference = { label: string; target: string; approximate?: boolean }

function numbered(
  range: Range,
  body: Element,
  anchors: Map<string, string>,
  claims: boolean,
  compact: boolean,
): Reference | undefined {
  const selector = claims ? '.claim' : '.paragraph'
  const nodes = Array.from(body.querySelectorAll(selector))
  const selected = nodes.filter((n) => {
    if (!range.intersectsNode(n)) return false
    // Dragging to the start of the next block selects none of its text.
    if (!n.contains(range.startContainer) && !n.contains(range.endContainer)) return true
    const part = range.cloneRange()
    if (!n.contains(range.startContainer)) part.setStart(n, 0)
    if (!n.contains(range.endContainer)) part.setEnd(n, n.childNodes.length)
    return !!part.toString().trim()
  })
  if (!selected.length) return
  // A heading or unnumbered material between numbered blocks has no such locator.
  const fragment = range.cloneContents()
  if (!selected[0].contains(range.commonAncestorContainer)) {
    fragment.querySelectorAll(selector + ',.reuse').forEach((n) => n.remove())
    if (fragment.textContent?.trim()) return
  }
  const labels = nodes.map((n) =>
    claims
      ? /^\s*0*([1-9]\d{0,5})[.)](?!\d)/.exec(n.textContent ?? '')?.[1]
      : /^\[(\d{1,6})\]$/.exec(n.querySelector(':scope > .label')?.textContent?.trim() ?? '')?.[1],
  )
  const start = nodes.indexOf(selected[0])
  const values = labels.slice(start, start + selected.length)
  const first = values[0]
  if (!first || !Number(first)) return
  const counts = new Map<number, number>()
  for (const n of labels) if (n) counts.set(+n, (counts.get(+n) ?? 0) + 1)
  if (values.some((n, i) => !n || +n !== +first + i || counts.get(+n) !== 1)) return
  const prefix = claims ? 'claim-' : 'paragraph-'
  if (selected.some((n, i) => anchors.get(n.id) !== prefix + Number(values[i]))) return
  const plural = values.length > 1
  const claimPrefix = compact ? ['cl. ', 'cls. '] : ['claim ', 'claims ']
  const paragraphPrefix = compact ? ['', ''] : ['¶ ', '¶¶ ']
  const wording = (claims ? claimPrefix : paragraphPrefix)[plural ? 1 : 0]
  const display = (n: string) => (claims ? n : '[' + n + ']')
  return {
    label: wording + display(first) + (plural ? '–' + display(values.at(-1)!) : ''),
    target: 'text=' + prefix + Number(first),
  }
}

export function reference(
  range: Range,
  tree: DocumentTree,
  anchors: Map<string, string>,
  index: Index | undefined,
  compact: boolean,
): Reference | undefined {
  const node = range.commonAncestorContainer
  const body = (node instanceof Element ? node : node.parentElement)?.closest(
    '#abstract-body,#claims-body,#description-body',
  )
  if (!body || !body.closest('article') || !range.toString().trim()) return
  const warnings = tree.diagnostics.map((d) => d.code)
  if (warnings.includes('identity_conflict')) return
  if (body.id === 'abstract-body') return { label: 'Abstract', target: 'text=abstract' }
  if (body.id === 'claims-body') {
    if (
      warnings.some((c) =>
        [
          'invalid_claim',
          'claim_sequence_conflict',
          'claim_count_conflict',
          'orphan_claim_text',
        ].includes(c),
      )
    )
      return
    return numbered(range, body, anchors, true, compact)
  }
  if (/A[19]$/.test(tree.edition)) {
    if (
      warnings.some((c) =>
        /paragraph_label|paragraph_sequence|detached_marker|check_inline_prefix|check_list_label/.test(
          c,
        ),
      )
    )
      return
    return numbered(range, body, anchors, false, compact)
  }
  if (!index) return
  const [a, b] = offsets(index, range)
  if (a == null || b == null) return
  const result = cite(index.text, index.map, a, b)
  if (!result || result === unavailable) return
  const coordinate = pinpoint(result)
  const approximate = result.startsWith('≈')
  return {
    label: (compact ? (approximate ? '≈ ' : '') + coordinate : result).replace('-', '–'),
    target: 'cite=' + coordinate,
    approximate,
  }
}

export function citedFormats(
  range: Range,
  text: string,
  edition: string,
  ref: Reference,
  options: Preferences,
  name: string,
) {
  const formatted = formattedNumber(edition)
  if (!formatted) throw new Error('Unknown edition')
  const inventor = options.style === 'inventor'
  const prefix =
    inventor || options.style === 'compact'
      ? 'US '
      : /A[19]$/.test(edition)
        ? 'U.S. Patent Application Publication No. '
        : 'U.S. Patent No. '
  const number = options.kind ? formatted.slice(3) : formatted.slice(3).split(' ')[0]
  const identity =
    inventor && name
      ? name +
        (options.number ? ', US ' + number : options.kind ? ' ' + formatted.split(' ').at(-1) : '')
      : prefix + number
  const label = inventor && !options.symbol ? ref.label.replace(/^¶¶? /, '') : ref.label
  const citation = identity + ', ' + label
  const href =
    options.links && !privateMode && !ref.approximate
      ? location.origin + '/#' + edition + '?' + ref.target
      : undefined
  return formats(range, text, {
    citation,
    href,
    quotes: options.quotes,
    inventor,
  })
}
