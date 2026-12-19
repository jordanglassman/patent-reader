export interface Filing {
  number: string
  relation: string
  date?: string
  provisional: boolean
  parents: Filing[]
}

const subject =
  /(?:^|[.;] )(?:(?:this(?: (?:patent )?application)?|the present application)|the ['’‘](\d{3}) application) |,? (which) /gi
const priority =
  /^(?:also )?claims (?:the )?(priority|benefit)(?: under 35 U\.?\s*S\.?\s*C\.?\s*§?\s*\d+(?:\([a-z]\))?)? (?:to|from|of) /i
const continuity =
  /^is (?:also )?(?:a |an )?(continuation[- ]in[- ]part|continuation|divisional|division) of /i
const serial =
  /^(?:U\.?S\.? )?(provisional )?(?:patent )?application (?:Ser(?:ial)?\.? )?(?:No\.? )?(\d{2}\/\d{3},?\d{3})(?![\d/])/i
const korean = /^Korean Patent Application No\.? (\d{2}-\d{4}-\d{7})\b/i
const filed = /^,? filed (?:on )?([a-z]{3,9}\.? \d{1,2},? \d{4})\b/i

// Parse only adjacent subject, relationship and identifier phrases. Repeated
// ancestors stay on each stated path, without expanding a graph recursively.
export function familyTree(excerpts: { text: string }[]) {
  const root: Filing[] = []
  const known: Filing[] = []
  let partial = false
  for (const { text } of excerpts) {
    const line = text
      .replace(/\s+/g, ' ')
      .replace(/[‐‑–—]/g, '-')
      .trim()
    let previous: Filing | undefined
    let end = 0
    let count = 0
    for (const match of line.matchAll(subject)) {
      const [, suffix, relative] = match
      let parents: Filing[] | undefined = root
      if (relative) {
        parents = previous && match.index === end ? previous.parents : undefined
      } else if (suffix) {
        const options = known.filter((node) => node.number.endsWith(suffix))
        parents = options.length === 1 ? options[0].parents : undefined
      }
      previous = undefined
      let offset = match.index + match[0].length
      const clause = line.slice(offset)
      const kind = continuity.exec(clause)
      const claim = priority.exec(clause)
      if (!kind && !claim) continue
      offset += (kind ?? claim)![0].length
      if (kind && /^and /i.test(line.slice(offset))) {
        const combined = priority.exec(line.slice(offset + 4))
        if (!combined) continue
        offset += 4 + combined[0].length
      }
      const us = serial.exec(line.slice(offset))
      const kr = korean.exec(line.slice(offset))
      if (!parents || (!us && !kr) || known.length >= 64) {
        partial = true
        continue
      }
      offset += (us ?? kr)![0].length
      const date = filed.exec(line.slice(offset))
      end = offset + (date?.[0].length ?? 0)
      const relation = kind
        ? /in[- ]part/i.test(kind[1])
          ? 'Continuation-in-part of'
          : /^div/i.test(kind[1])
            ? 'Divisional of'
            : 'Continuation of'
        : claim![1].toLowerCase() === 'benefit'
          ? 'Benefit of'
          : 'Priority to'
      previous = {
        number: us ? us[2] : 'KR ' + kr![1],
        provisional: !!us?.[1],
        relation,
        date: date?.[1],
        parents: [],
      }
      parents.push(previous)
      known.push(previous)
      count++
    }
    const identifiers = line.match(/\b(?:\d{2}\/\d{3},?\d{3}|\d{2}-\d{4}-\d{7})\b/g)
    if (!count || count !== identifiers?.length) partial = true
  }
  return { root, partial }
}
