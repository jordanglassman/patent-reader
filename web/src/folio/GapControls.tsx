import { useLayoutEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { CircleAlert } from 'lucide-react'

type Props = {
  gaps: Range[]
  current: number | null
  inspect: (id: number | null) => void
  guide: boolean
}
type Bar = { id: number; top: number; height: number }

export function GapControls({ gaps, guide, current, inspect }: Props) {
  const pane = gaps[0].startContainer.parentElement!.closest<HTMLElement>('.reading')!
  const [bars, setBars] = useState<Bar[]>([])
  const controls = useRef<HTMLDivElement>(null)
  useLayoutEffect(() => {
    const help = controls.current!.closest<HTMLElement>('[popover]')!
    // A delayed toggle event can clear the new marker clicked outside the panel.
    function close(event: Event) {
      if ((event as ToggleEvent).newState === 'closed') inspect(null)
    }
    help.addEventListener('beforetoggle', close)
    return () => help.removeEventListener('beforetoggle', close)
  }, [inspect])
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
    inspect(id)
  }
  return (
    <div className="gapControls" ref={controls}>
      <div className="gapNav">
        <button
          title="Jump to the previous unmapped passage and show nearby PDF context"
          onClick={() => move(-1)}
        >
          Previous gap
        </button>
        <span aria-live="polite">
          {current === null
            ? gaps.length === 1
              ? '1 gap'
              : gaps.length + ' gaps'
            : current + 1 + ' of ' + gaps.length}
        </span>
        <button
          title="Jump to the next unmapped passage and show nearby PDF context"
          onClick={() => move(1)}
        >
          Next gap
        </button>
      </div>
      {guide &&
        createPortal(
          <div className="gapMargin">
            {bars.map(({ id, top, height }) => (
              <div
                key={id}
                className="gapBar"
                style={{ top, height, ['--gap-height' as string]: height + 'px' }}
                data-active={id === current}
              >
                <button
                  aria-label={'Inspect citation gap ' + (id + 1)}
                  title="Check the original PDF near this gap. The exact lines are unknown."
                  onClick={() => inspect(id)}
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
