import { ChevronLeft, ChevronRight } from 'lucide-react'
import { useLayoutEffect, useMemo, useRef, useState, type RefObject } from 'react'
import { useColumnJump } from './ColumnLink'
import { passage, type Index } from './reader'
import './columns.css'

type Column = Index['columns'][number]
type Props = {
  index: Index
  current?: number
  page?: number
  jump: (column: Column) => void
}

export function ColumnNavigation({ index, current, page, jump }: Props) {
  const { columns } = index
  if (!columns.length) return null
  const pane = page === undefined ? 'text' : 'PDF'
  const previous = columns.findLast((c) =>
    current === undefined ? c.page < (page ?? 1) : c.col < current,
  )
  const next = columns.find((c) =>
    current === undefined ? c.page >= (page ?? 1) : c.col > current,
  )
  const describe = (c: Column) =>
    `Column ${c.col} · PDF page ${c.page} · First mapped line ${c.approximate ? '≈' : ''}${c.line}`
  function arrow(direction: string, target?: Column) {
    const label = direction + ' column in ' + pane
    return (
      <button
        type="button"
        aria-label={label}
        disabled={!target}
        title={
          target
            ? `Go to ${describe(target)} in ${pane}`
            : 'No ' + direction.toLowerCase() + ' mapped column'
        }
        onClick={() => target && jump(target)}
      >
        {direction === 'Previous' ? <ChevronLeft /> : <ChevronRight />}
      </button>
    )
  }
  const title = 'Jump to a printed column in ' + pane
  return (
    <div className="columnNav" role="group" aria-label={'Printed columns in ' + pane}>
      {arrow('Previous', previous)}
      <label title={title}>
        Col. {current ?? '–'}
        <select
          aria-label={'Printed column in ' + pane}
          title={title}
          value={current ?? ''}
          onChange={(e) => {
            const target = columns.find((c) => c.col === Number(e.currentTarget.value))
            if (target) jump(target)
          }}
        >
          <option value="" disabled>
            Choose column
          </option>
          {columns.map((c) => (
            <option key={c.col} value={c.col}>
              {describe(c)}
            </option>
          ))}
        </select>
      </label>
      {arrow('Next', next)}
    </div>
  )
}

export function TextColumns({
  index,
  pane,
}: {
  index: Index
  pane: RefObject<HTMLDivElement | null>
}) {
  const [current, setCurrent] = useState<number>()
  const clear = useRef<number | undefined>(undefined)
  const anchors = useMemo(
    () =>
      index.columns.map((c) => ({
        column: c,
        range: passage(index, c.start, c.start + 1),
      })),
    [index],
  )
  useLayoutEffect(() => {
    const el = pane.current!
    function update() {
      if (!el.clientWidth) return
      const top = el.getBoundingClientRect().top + 32
      let lo = 0,
        hi = anchors.length
      while (lo < hi) {
        const mid = (lo + hi) >>> 1
        if (anchors[mid].range.getBoundingClientRect().top <= top) lo = mid + 1
        else hi = mid
      }
      setCurrent(anchors[lo - 1]?.column.col)
    }
    const observer = new ResizeObserver(update)
    observer.observe(el.querySelector('article')!)
    el.addEventListener('scroll', update)
    return () => {
      observer.disconnect()
      el.removeEventListener('scroll', update)
      clearTimeout(clear.current)
      CSS.highlights?.delete('columnStart')
    }
  }, [anchors, pane])
  function jump(c: Column) {
    const el = pane.current!
    const range = passage(index, c.start, c.end)
    const first = range.getClientRects()[0]
    if (!first) return
    el.scrollTop += first.top - el.getBoundingClientRect().top - 14
    el.dispatchEvent(new Event('scroll'))
    setCurrent(c.col)
    CSS.highlights?.set('columnStart', new Highlight(range))
    clearTimeout(clear.current)
    clear.current = window.setTimeout(() => CSS.highlights?.delete('columnStart'), 2400)
  }
  const navigate = useColumnJump('text', current, jump)
  return <ColumnNavigation index={index} current={current} jump={navigate} />
}
