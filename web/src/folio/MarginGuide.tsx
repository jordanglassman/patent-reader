import { navigable } from './citations.mjs'
import { useLayoutEffect, useMemo, useRef, useState } from 'react'
import type { Index } from './reader'

// Use the first mapped line in each five-line group. Never move a printed
// number onto a neighboring row when the boundary itself is unavailable.
function anchors({ map, nodes }: Index) {
  const mapped = new Map(
    map.lines.filter((l) => navigable(l)).map((l) => [l.col + ':' + l.line, l.status]),
  )
  const seen = new Set<string>()
  const result = []
  let i = 0
  let previousColumn = 0
  for (const { col, line, start } of map.ranges) {
    const group = col + ':' + Math.floor(line / 5)
    if (seen.has(group) || !mapped.has(col + ':' + line)) continue
    while (i < nodes.length && nodes[i].end <= start) i++
    const run = nodes[i]
    if (!run || start < run.start) continue
    const range = document.createRange()
    range.setStart(run.node, start - run.start)
    range.setEnd(run.node, start - run.start + 1)
    result.push({
      col,
      line,
      range,
      approximate: mapped.get(col + ':' + line) === 'approximate',
      first: col !== previousColumn,
    })
    previousColumn = col
    seen.add(group)
  }
  return result
}

type Label = { col: number; line: number; top: number; first: boolean; approximate: boolean }
export function MarginGuide({ index, open }: { index: Index; open: (label: string) => void }) {
  const root = useRef<HTMLDivElement>(null)
  const points = useMemo(() => anchors(index), [index])
  const [labels, setLabels] = useState<Label[]>([])
  useLayoutEffect(() => {
    const guide = root.current!
    const article = guide.parentElement!.querySelector('article')!
    function layout() {
      if (!article.clientWidth) return
      const origin = guide.getBoundingClientRect().top
      const next: Label[] = []
      for (const { col, line, range, first, approximate } of points) {
        const rect = range.getClientRects()[0]
        if (!rect?.height) continue
        const top = rect.top + rect.height / 2 - origin
        const previous = next.at(-1)
        if (previous && top - previous.top < 22) {
          if (!first) continue
          next.pop()
        }
        next.push({ col, line, top, first, approximate })
      }
      setLabels(next)
    }
    const observer = new ResizeObserver(layout)
    observer.observe(article)
    return () => observer.disconnect()
  }, [points])
  return (
    <div className="marginGuide" ref={root}>
      {labels.map(({ col, line, top, first, approximate }) => (
        <button
          type="button"
          aria-label={`Show ${approximate ? 'approximate ' : ''}${col}:${line} in PDF`}
          title={`Highlight column ${col}, line ${line} in the PDF${approximate ? ' · Estimated line number. Check the printed margin.' : ''}`}
          onClick={() => open(col + ':' + line)}
          key={col + ':' + line}
          className={first ? 'newColumn' : undefined}
          style={{ top }}
          data-approximate={approximate || undefined}
          data-column={col}
          data-line={line}
        />
      ))}
    </div>
  )
}
