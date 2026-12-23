import { useLayoutEffect, useRef, useState } from 'react'
import { ChevronLeft, ChevronRight, RotateCcw, RotateCw } from 'lucide-react'

export function limitZoom(value: number) {
  return Math.max(50, Math.min(400, value))
}

// Both viewers follow the same wheel direction and trackpad sensitivity.
export function wheelZoom(event: WheelEvent, zoom: number) {
  if (
    !document.hasFocus() ||
    !event.deltaY ||
    event.ctrlKey ||
    event.metaKey ||
    event.shiftKey ||
    Math.abs(event.deltaX) > Math.abs(event.deltaY)
  )
    return zoom
  event.preventDefault()
  const unit = event.deltaMode === WheelEvent.DOM_DELTA_PIXEL ? 1 : 40
  const step = Math.min(25, Math.max(1, Math.round((Math.abs(event.deltaY) * unit) / 4)))
  return limitZoom(zoom + Math.sign(event.deltaY) * step)
}

export function useRotations() {
  const [turns, setTurns] = useState<Record<number, number>>({})
  function rotate(page: number, delta: number) {
    setTurns((old) => ({ ...old, [page]: ((old[page] ?? 0) + delta + 4) % 4 }))
  }
  return { turns, rotate }
}

// Coordinates are fractions of the original sheet, before display rotation.
export function rotatedBox(box: readonly number[], turns: number) {
  let [x, y, w, h] = box
  for (let i = 0; i < turns; i++) {
    ;[x, y, w, h] = [1 - y - h, x, h, w]
  }
  return [x, y, w, h]
}

// Only relative navigation wraps. Direct links and typed pages stay bounded.
export function adjacentIndex(index: number, delta: -1 | 1, count: number) {
  return (index + delta + count) % count
}

type Entry = { standalone?: boolean; id: string; number: string; title: string; page: number }
type Props<T extends Entry> = {
  entries: T[]
  current: string
  representative?: string
  kind: 'Page' | 'Sheet'
  rotate: (delta: number) => void
  step: (delta: -1 | 1) => void
  choose: (entry: T) => void
}
export function ViewerNavigation<T extends Entry>({
  entries,
  current,
  representative,
  kind,
  rotate,
  step,
  choose,
}: Props<T>) {
  const track = useRef<HTMLDivElement>(null)
  const pages = kind === 'Page'
  const single = entries.length === 1
  const first = entries[0]
  const last = entries[entries.length - 1]
  const wrap = !single && current === last.id
  function stepTip(direction: 'Previous' | 'Next') {
    const name = direction + ' ' + kind
    if (single) return name + ' unavailable · Only one ' + kind.toLowerCase()
    if (direction === 'Previous' && current === first.id) return name + ' · Wrap to ' + last.title
    if (direction === 'Next' && wrap) return name + ' · Wrap to ' + first.title
    return name
  }
  useLayoutEffect(() => {
    const row = track.current!
    function center() {
      const button = row.querySelector<HTMLElement>('[aria-current=true]')
      if (button) row.scrollLeft = button.offsetLeft + (button.offsetWidth - row.clientWidth) / 2
    }
    center()
    const observer = new ResizeObserver(center)
    observer.observe(row)
    return () => observer.disconnect()
  }, [current, entries.length])
  return (
    <>
      <nav aria-label={pages ? 'PDF navigation' : 'Drawing navigation'}>
        <button
          className="rotate"
          title="Rotate left 90°"
          aria-label="Rotate left 90°"
          onClick={() => rotate(-1)}
        >
          <RotateCcw />
        </button>
        <button
          className="step"
          title={stepTip('Previous')}
          aria-label={'Previous ' + kind}
          disabled={single}
          onClick={() => step(-1)}
        >
          <ChevronLeft />
          <span>Back</span>
        </button>
        <select
          title={pages ? 'Choose a PDF page' : 'Choose a figure or drawing sheet'}
          aria-label={pages ? 'Jump to PDF page' : 'Jump to figure or sheet'}
          value={current}
          onChange={(e) => choose(entries[e.currentTarget.selectedIndex])}
        >
          {entries.map((item) => (
            <option key={item.id} value={item.id}>
              {pages
                ? item.title
                : item.title +
                  (item.standalone ? ' · sheet ' : ' · p. ') +
                  item.page +
                  (item.id === representative ? ' · Representative' : '')}
            </option>
          ))}
        </select>
        <button
          className="step"
          title={stepTip('Next')}
          aria-label={'Next ' + kind}
          disabled={single}
          onClick={() => step(1)}
        >
          <span>Next</span>
          <ChevronRight />
        </button>
        <button
          className="rotate"
          title="Rotate right 90°"
          aria-label="Rotate right 90°"
          onClick={() => rotate(1)}
        >
          <RotateCw />
        </button>
      </nav>
      <div className="figureNumbers" ref={track}>
        {entries.map((item) => (
          <button
            key={item.id}
            aria-label={item.title}
            title={
              wrap && item.id === current
                ? 'Wrap to ' + first.title
                : pages
                  ? item.title
                  : item.title +
                    (item.standalone ? ' · sheet ' : ' · PDF page ') +
                    item.page +
                    (item.id === representative ? ' · Representative figure' : '')
            }
            aria-current={current === item.id}
            onClick={() => {
              if (wrap && item.id === current) {
                track.current?.querySelector('button')?.focus({ preventScroll: true })
                step(1)
              } else choose(item)
            }}
          >
            {item.id === representative && <span aria-hidden="true">★ </span>}
            {item.number}
          </button>
        ))}
      </div>
    </>
  )
}
