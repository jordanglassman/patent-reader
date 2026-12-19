import { useLayoutEffect, useRef } from 'react'

// Keep the point near the top in the same logical block during reflow.
export function useAnchor(selector: string) {
  const root = useRef<HTMLDivElement>(null)
  const anchor = useRef<{ item: HTMLElement; fraction: number; gap: number } | undefined>(undefined)
  function remember() {
    const el = root.current
    if (!el?.clientWidth) return
    const line = el.getBoundingClientRect().top + 16
    const items = el.querySelectorAll<HTMLElement>(selector)
    for (const item of items) {
      const box = item.getBoundingClientRect()
      if (box.bottom <= line || !box.height) continue
      const offset = line - box.top
      anchor.current = { item, fraction: Math.max(0, offset / box.height), gap: Math.min(0, offset) }
      return item
    }
  }
  function restore() {
    const el = root.current
    const saved = anchor.current
    if (!saved || !el?.clientWidth || !el.contains(saved.item)) return
    const box = saved.item.getBoundingClientRect()
    const delta = box.top + saved.fraction * box.height + saved.gap - el.getBoundingClientRect().top - 16
    if (Math.abs(delta) > 0.5) el.scrollTop += delta
  }
  useLayoutEffect(() => {
    const observer = new ResizeObserver(restore)
    observer.observe(root.current!)
    return () => observer.disconnect()
  }, [])
  useLayoutEffect(restore)
  return { root, remember }
}
