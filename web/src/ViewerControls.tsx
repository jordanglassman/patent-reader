import { useLayoutEffect, useRef } from 'react'
import { ChevronLeft, ChevronRight } from 'lucide-react'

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

type Entry = { id: string; number: string; title: string; page: number }
type Props<T extends Entry> = {
  entries: T[]
  current: string
  representative?: string
  kind: 'Page' | 'Sheet'
  previous?: () => void
  next?: () => void
  choose: (entry: T) => void
}
export function ViewerNavigation<T extends Entry>({
  entries,
  current,
  representative,
  kind,
  previous,
  next,
  choose,
}: Props<T>) {
  const track = useRef<HTMLDivElement>(null)
  const pages = kind === 'Page'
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
          className="step"
          title={'Previous ' + kind}
          aria-label={'Previous ' + kind}
          disabled={!previous}
          onClick={previous}
        >
          <ChevronLeft />
          <span>Back</span>
        </button>
        <select
          aria-label={pages ? 'Jump to PDF page' : 'Jump to figure or sheet'}
          value={current}
          onChange={(e) => choose(entries[e.currentTarget.selectedIndex])}
        >
          {entries.map((item) => (
            <option key={item.id} value={item.id}>
              {pages
                ? item.title
                : item.title +
                  ' · p. ' +
                  item.page +
                  (item.id === representative ? ' · Representative' : '')}
            </option>
          ))}
        </select>
        <button
          className="step"
          title={'Next ' + kind}
          aria-label={'Next ' + kind}
          disabled={!next}
          onClick={next}
        >
          <span>Next</span>
          <ChevronRight />
        </button>
      </nav>
      <div className="figureNumbers" ref={track}>
        {entries.map((item) => (
          <button
            key={item.id}
            aria-label={item.title}
            title={
              pages
                ? item.title
                : item.title +
                  ' · PDF page ' +
                  item.page +
                  (item.id === representative ? ' · Representative figure' : '')
            }
            aria-current={current === item.id}
            onClick={() => choose(item)}
          >
            {item.id === representative && <span aria-hidden="true">★ </span>}
            {item.number}
          </button>
        ))}
      </div>
    </>
  )
}
