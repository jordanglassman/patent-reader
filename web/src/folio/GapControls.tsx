import { useLayoutEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { CircleAlert } from 'lucide-react'

type Props = { gaps: Range[]; guide: boolean; revealText: () => void }
type Bar = { id: number; top: number; height: number }

export function GapControls({ gaps, guide, revealText }: Props) {
  const pane = gaps[0].startContainer.parentElement!.closest<HTMLElement>('.reading')!
  const [current, setCurrent] = useState<number | null>(null)
  const [bars, setBars] = useState<Bar[]>([])
  const controls = useRef<HTMLDivElement>(null)
  useLayoutEffect(() => {
    const help = controls.current!.closest<HTMLElement>('[popover]')!
    function close() {
      if (!help.matches(':popover-open')) setCurrent(null)
    }
    help.addEventListener('toggle', close)
    return () => help.removeEventListener('toggle', close)
  }, [])
  useLayoutEffect(() => {
    if (current === null) return
    CSS.highlights?.set('folioGap', new Highlight(gaps[current]))
    return () => {
      CSS.highlights?.delete('folioGap')
    }
  }, [current, gaps])
  useLayoutEffect(() => {
    if (!guide) return
    const article = pane.querySelector('article')!
    function measure() {
      if (!article.clientWidth) return
      const origin = pane.getBoundingClientRect().top - pane.scrollTop
      const positions: Bar[] = []
      gaps.forEach((gap, id) => {
        const start = gap.cloneRange(),
          end = gap.cloneRange()
        start.collapse(true)
        end.collapse(false)
        const a = start.getBoundingClientRect(),
          b = end.getBoundingClientRect()
        if (!a.height) return
        positions.push({ id, top: a.top - origin, height: Math.max(18, b.bottom - a.top) })
      })
      setBars(positions)
    }
    const observer = new ResizeObserver(measure)
    observer.observe(article)
    return () => observer.disconnect()
  }, [pane, guide, gaps])

  function move(direction: number) {
    // Start near the current reading position. Subsequent clicks step through
    // every gap, even when several of them start on the same displayed row.
    let id: number
    if (current !== null) id = (current + direction + gaps.length) % gaps.length
    else {
      const here = pane.scrollTop
      const nearby =
        direction > 0
          ? bars.find((bar) => bar.top + bar.height > here)
          : bars.findLast((bar) => bar.top < here)
      id = nearby?.id ?? (direction > 0 ? 0 : gaps.length - 1)
    }
    revealText()
    setCurrent(id)
    requestAnimationFrame(() => {
      if (!pane.isConnected) return
      const start = gaps[id].cloneRange()
      start.collapse(true)
      pane.scrollTop += start.getBoundingClientRect().top - pane.getBoundingClientRect().top - 48
    })
  }
  function explain(id: number) {
    setCurrent(id)
    const help = controls.current!.closest<HTMLElement>('[popover]')!
    help.style.top = pane.getBoundingClientRect().top + 'px'
    if (!help.matches(':popover-open')) help.showPopover()
  }
  return (
    <div className="gapControls" ref={controls}>
      <p>
        Amber bars mark text without a reliable column and line match. The text is still available to
        read and copy.
      </p>
      <div className="gapNav">
        <button onClick={() => move(-1)}>Previous gap</button>
        <span aria-live="polite">
          {current === null
            ? gaps.length === 1
              ? '1 gap'
              : gaps.length + ' gaps'
            : current + 1 + ' of ' + gaps.length}
        </span>
        <button onClick={() => move(1)}>Next gap</button>
      </div>
      {guide &&
        createPortal(
          <div className="gapMargin">
            {bars.map(({ id, top, height }) => (
              <div key={id} className="gapBar" style={{ top, height }} data-active={id === current}>
                <button
                  aria-label={'Explain citation gap ' + (id + 1)}
                  title="Folio couldn’t match this passage to printed lines. Check the original PDF."
                  onClick={() => explain(id)}
                >
                  <CircleAlert aria-hidden="true" />
                </button>
              </div>
            ))}
          </div>,
          pane,
        )}
    </div>
  )
}
