import { navigable } from './citations.mjs'
import { passage, type Index } from './reader'

// Only the complement of mapped source spans is locatable. An unresolved
// printed slot by itself says nothing about where to place a mark in HTML.
export function findGaps({ text, nodes, map }: Index): Range[] {
  const mapped = new Set(map.lines.filter((l) => navigable(l)).map((l) => l.col + ':' + l.line))
  const gaps: Range[] = []
  const claims = nodes.find((n) => n.node.parentElement?.closest('#claims-body'))?.start
  function add(start: number, end: number) {
    if (claims !== undefined && start < claims && end > claims) {
      add(start, claims)
      add(claims, end)
      return
    }
    while (start < end && /\s/.test(text[start])) start++
    while (end > start && /\s/.test(text[end - 1])) end--
    if (start < end) gaps.push(passage({ nodes }, start, end))
  }
  let cursor = 0
  for (const row of map.ranges) {
    if (!mapped.has(row.col + ':' + row.line)) continue
    add(cursor, row.start)
    cursor = Math.max(cursor, row.end)
  }
  add(cursor, text.length)
  return gaps
}
