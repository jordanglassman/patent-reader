import { useLayoutEffect, useRef, useState, type PointerEvent } from 'react'
import { adjacentIndex, limitZoom, wheelZoom, useRotations } from './ViewerControls'
import type { Mark } from './folio/reader'

// Keep a point on a PDF page aligned with a point in the pane. Fractions
// survive pane resizing and asynchronous changes to a page's aspect ratio.
type Anchor = { page: number; x: number; y: number; u: number; v: number }
const centered = (page: number): Anchor => ({ page, x: 0.5, y: 0.5, u: 0.5, v: 0.5 })

export function usePdfViewport(count: number, marks: Mark[]) {
  const root = useRef<HTMLDivElement>(null)
  const [current, setCurrent] = useState(1)
  const [view, setView] = useState({ zoom: 100, width: false })
  const { turns, rotate } = useRotations()
  const anchor = useRef(centered(1))
  const drag = useRef({ x: 0, y: 0, left: 0, top: 0, moved: false })
  function remember() {
    const el = root.current
    if (!el?.clientWidth || !count) return
    const pane = el.getBoundingClientRect()
    const y = pane.top + el.clientHeight / 2
    const i = Array.from(el.children).findIndex((f) => f.getBoundingClientRect().bottom > y)
    const page = i < 0 ? count : i + 1
    const rect = el.children[page - 1].firstElementChild!.getBoundingClientRect()
    if (!rect.width || !rect.height) return
    anchor.current = {
      ...centered(page),
      x: (pane.left + el.clientWidth / 2 - rect.left) / rect.width,
      y: (y - rect.top) / rect.height,
    }
    setCurrent(page)
  }
  function restore() {
    const el = root.current
    const a = anchor.current
    if (!el?.clientWidth || !count) return
    const pane = el.getBoundingClientRect()
    const rect = el.children[a.page - 1]?.firstElementChild?.getBoundingClientRect()
    if (!rect?.width) return
    el.scrollLeft += rect.left + rect.width * a.x - pane.left - el.clientWidth * a.u
    el.scrollTop += rect.top + rect.height * a.y - pane.top - el.clientHeight * a.v
    remember()
  }
  function step(delta: -1 | 1, from = current) {
    if (count > 1) go(adjacentIndex(from - 1, delta, count) + 1)
  }
  function go(page: number) {
    if (!Number.isInteger(page) || page < 1 || page > count) return
    anchor.current = centered(page)
    if (view.zoom > 100 || view.width) {
      // Start enlarged pages at their upper left, without hiding small pages.
      const el = root.current!
      const box = el.children[page - 1].firstElementChild!.getBoundingClientRect()
      if (box.width > el.clientWidth)
        Object.assign(anchor.current, { x: 0, u: 12 / el.clientWidth })
      if (box.height > el.clientHeight)
        Object.assign(anchor.current, { y: 0, v: 12 / el.clientHeight })
    }
    restore()
  }
  function fit(width = false) {
    anchor.current = centered(current)
    const el = root.current!
    const box = el.children[current - 1].firstElementChild!.getBoundingClientRect()
    if (width && (el.clientWidth - 24) * box.height > el.clientHeight * box.width)
      Object.assign(anchor.current, { y: 0, v: 12 / el.clientHeight })
    setView({ zoom: 100, width })
  }
  useLayoutEffect(() => {
    if (!count) return
    const el = root.current!
    const observer = new ResizeObserver(restore)
    observer.observe(el)
    el.querySelectorAll('.paper').forEach((p) => observer.observe(p))
    return () => observer.disconnect()
  }, [count])
  useLayoutEffect(restore, [view, count, turns])
  useLayoutEffect(() => {
    const first = marks[0]
    if (!first || !count) return
    const el = root.current!
    const paper = el.children[first.page - 1].firstElementChild!
    const rect = paper.getBoundingClientRect()
    const mark = paper.querySelector('.folioMark')!.getBoundingClientRect()
    anchor.current = centered(first.page)
    if (rect.width > el.clientWidth)
      anchor.current.x = (mark.left + mark.width / 2 - rect.left) / rect.width
    if (rect.height > el.clientHeight)
      anchor.current.y = (mark.top + mark.height / 2 - rect.top) / rect.height
    restore()
  }, [marks, count])
  useLayoutEffect(() => {
    const el = root.current!
    function wheel(event: WheelEvent) {
      const paper = event.target instanceof Element && event.target.closest<HTMLElement>('.paper')
      if (!paper || paper.querySelector('.pageFailure')) return
      const zoom = wheelZoom(event, view.zoom)
      if (zoom === view.zoom) return
      const rect = paper.getBoundingClientRect(),
        pane = el.getBoundingClientRect()
      anchor.current = {
        page: Number(paper.dataset.page),
        x: (event.clientX - rect.left) / rect.width,
        y: (event.clientY - rect.top) / rect.height,
        u: (event.clientX - pane.left) / el.clientWidth,
        v: (event.clientY - pane.top) / el.clientHeight,
      }
      setView({ ...view, zoom })
    }
    el.addEventListener('wheel', wheel, { passive: false })
    return () => el.removeEventListener('wheel', wheel)
  }, [view])
  function zoomBy(delta: number) {
    // Toolbar zoom follows the active citation while it is in view.
    // A manual pan away from the citation takes precedence.
    const el = root.current!
    const page = el.children[current - 1].firstElementChild!
    const mark = page.querySelector('.folioMark')?.getBoundingClientRect()
    const pane = el.getBoundingClientRect()
    if (
      mark &&
      mark.top >= pane.top &&
      mark.bottom <= pane.bottom &&
      mark.right > pane.left &&
      mark.left < pane.right
    ) {
      const box = page.getBoundingClientRect()
      anchor.current = {
        ...centered(current),
        x: (mark.left + mark.width / 2 - box.left) / box.width,
        y: (mark.top + mark.height / 2 - box.top) / box.height,
      }
    }
    setView({ ...view, zoom: limitZoom(view.zoom + delta) })
  }
  function down(e: PointerEvent<HTMLDivElement>) {
    if (!e.isPrimary || e.button !== 0 || e.currentTarget.querySelector('.pageFailure')) return
    const el = root.current!
    drag.current = {
      x: e.clientX,
      y: e.clientY,
      left: el.scrollLeft,
      top: el.scrollTop,
      moved: false,
    }
    e.currentTarget.setPointerCapture(e.pointerId)
  }
  function move(e: PointerEvent<HTMLDivElement>) {
    if (!e.currentTarget.hasPointerCapture(e.pointerId)) return
    const start = drag.current
    const dx = e.clientX - start.x,
      dy = e.clientY - start.y
    if (!start.moved && Math.hypot(dx, dy) < 4) return
    start.moved = true
    root.current!.scrollTo(start.left - dx, start.top - dy)
  }
  return {
    root,
    current,
    go,
    step,
    fit,
    view,
    remember,
    zoomBy,
    turns,
    rotatePage(delta: number) {
      rotate(current, delta)
      fit()
    },
    paperEvents: {
      onPointerDown: down,
      onPointerMove: move,
      onClick: (e: React.MouseEvent<HTMLDivElement>) => {
        if (!drag.current.moved && !e.currentTarget.querySelector('.pageFailure'))
          step(1, Number(e.currentTarget.dataset.page))
      },
    },
  }
}
