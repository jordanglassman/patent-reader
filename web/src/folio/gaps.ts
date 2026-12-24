import { navigable } from './citations.mjs'
import { offsets, passage, type Index } from './reader'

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

// Only bracket a gap when both verified boundaries belong to one PDF column.
// Otherwise point to a real neighboring row. Never assign a citation to the gap.
export function gapContext(index: Index, gap: Range) {
  const [start, end] = offsets(index, gap)
  if (start == null || end == null) return
  const { lines, ranges } = index.map
  function boundary(row?: (typeof ranges)[number]) {
    return row && lines.find((l) => navigable(l) && l.col === row.col && l.line === row.line)
  }
  const a = boundary(ranges.findLast((r) => r.end <= start))
  const b = boundary(ranges.find((r) => r.start >= end))
  if (
    a &&
    b &&
    a.page === b.page &&
    a.col === b.col &&
    a.status === 'mapped' &&
    b.status === 'mapped'
  ) {
    const y = b.y + b.h
    const x = Math.min(a.x, b.x)
    if (a.y - y > Math.min(a.h, b.h) / 2) {
      const mark = index.mark({ ...a, x, y, w: Math.max(a.x + a.w, b.x + b.w) - x, h: a.y - y })
      return {
        mark,
        note: `Gap · Between ${a.col}:${a.line} and ${b.col}:${b.line} · Context only`,
      }
    }
  }
  const near = a ?? b
  if (near)
    return {
      mark: index.mark(near),
      note: `Gap · ${a ? 'Preceding' : 'Following'} line shown for context`,
    }
}
