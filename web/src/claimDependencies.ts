import type { Block } from './model'

export interface ClaimNode {
  id: string
  label: string
  note: string
  parents: ClaimNode[]
  children: ClaimNode[]
}

function* claims(section: Block): Generator<Block> {
  for (const child of section.children) {
    if (child.kind === 'claim') yield child
    else yield* claims(child)
  }
}

function wording(block: Block, targets: string[]): string {
  if (block.kind === 'claim_reference') targets.push(block.attributes.idref ?? '')
  if (block.kind === 'text') return block.text
  if (block.kind === 'break') return ' '
  return block.children.map((child) => wording(child, targets)).join('')
}

// Only accept explicit references. Do not turn "any preceding claim" into
// guessed edges or silently truncate a range to its first claim.
function references(text: string, limit: number): number[] | undefined {
  const found = new Set<number>()
  const markers = [...text.matchAll(/\bclaims?\b/gi)]
  if (!markers.length) return []
  for (const marker of markers) {
    const tail = text.slice(marker.index + marker[0].length)
    const list =
      /^\s*,?\s*(\d+(?:\s*(?:[-–—]|through\b|to\b|,\s*(?:(?:and|or)\b)?|and\b|or\b)\s*\d+)*)\b/i.exec(
        tail,
      )
    if (!list || /^(?:\s*[-–—/]|\s+(?:through|to)\s+\d)/i.test(tail.slice(list[0].length))) return
    for (const part of list[1].split(/\s*(?:,\s*(?:(?:and|or)\b)?|and\b|or\b)\s*/i)) {
      const bounds = part.split(/\s*(?:[-–—]|through|to)\s*/i).map(Number)
      if (bounds.length > 2) return
      const [first, last = first] = bounds
      if (!first || !Number.isSafeInteger(last) || last < first || last - first >= limit) return
      for (let i = first; i <= last; i++) found.add(i)
    }
  }
  return [...found]
}

export function claimDependencies(section: Block): ClaimNode[] {
  const records = Array.from(claims(section), (block) => {
    const targets: string[] = []
    const text = wording(block, targets).trim().replace(/\s+/g, ' ')
    const label = (block.label ?? '').replace(/\b0+(?=\d)/g, '')
    const prefix = /^(\d{1,9})(?:\.?\s*[-–]\s*(\d{1,9}))?\s*[.)]\s*(.+)$/.exec(text)
    const printed = prefix && (prefix[2] ? +prefix[1] + '-' + +prefix[2] : String(+prefix[1]))
    const valid = !!prefix && printed === label.replace('–', '-')
    const cancelled = valid && /^\(?cancell?ed\)?\.?$/i.test(prefix[3])
    const number = /^\d{1,9}$/.test(label) ? Number(label) : 0
    const node: ClaimNode = { id: block.id, label, note: '', children: [], parents: [] }
    return { number, targets, text, valid, cancelled, node }
  })
  const seen = new Set<number>()
  const duplicate = new Set<number>()
  for (const { number } of records) {
    if (seen.has(number)) duplicate.add(number)
    seen.add(number)
  }
  const earlier = new Map<number, ClaimNode>()
  const roots: ClaimNode[] = []
  for (const { number, targets, text, valid, cancelled, node } of records) {
    if (cancelled) node.note = 'Canceled'
    else if (!valid || !number || duplicate.has(number)) node.note = 'Check numbering'
    else {
      const refs = references(text, records.length)
      const conflict = targets.some((id) => {
        const target = /(?:^|-)CLM-(\d+)$/i.exec(id)
        return !target || !refs?.includes(Number(target[1]))
      })
      if (!refs || conflict || refs.some((n) => n >= number || !earlier.has(n))) {
        node.note = 'Check dependency'
      } else if (!refs.length) node.note = 'Independent'
      else node.parents = refs.map((n) => earlier.get(n)!)
      earlier.set(number, node)
    }
    // Keep one row per source block even for multiple-dependent claims.
    if (node.parents.length === 1) node.parents[0].children.push(node)
    else roots.push(node)
  }
  return roots
}
