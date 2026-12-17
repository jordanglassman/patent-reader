import { useEffect, useRef, type PointerEvent as ReactPointerEvent } from 'react'

// Only a mouse gesture begun in the article may replace the clipboard.
// Programmatic selections (including clipboard error recovery) are ignored.
export function useMouseCopy(copy: (range: Range, text: string) => void) {
  const gesture = useRef<AbortController | null>(null)
  useEffect(() => () => gesture.current?.abort(), [])
  return (event: ReactPointerEvent<HTMLElement>) => {
    gesture.current?.abort()
    if (event.pointerType !== 'mouse' || event.button !== 0 || !event.isPrimary) return
    if (event.target instanceof Element && event.target.closest('button,a,select,input,textarea,.reuse'))
      return
    const article = event.currentTarget
    const pointer = event.pointerId
    const before = window.getSelection()
    const prior = before?.rangeCount && !before.isCollapsed ? before.getRangeAt(0).cloneRange() : null
    const controller = new AbortController()
    gesture.current = controller
    const options = { signal: controller.signal }
    const cancel = () => controller.abort()
    window.addEventListener('blur', cancel, options)
    window.addEventListener('pointercancel', cancel, options)
    window.addEventListener('dragstart', cancel, options)
    window.addEventListener(
      'keydown',
      (e) => {
        if (e.key === 'Escape') cancel()
      },
      options,
    )
    window.addEventListener(
      'pointerup',
      (e) => {
        if (e.pointerId !== pointer) return
        cancel()
        const selection = window.getSelection()
        if (e.button !== 0 || !selection?.rangeCount || selection.isCollapsed) return
        const range = selection.getRangeAt(0)
        if (!article.contains(range.commonAncestorContainer)) return
        if (
          prior &&
          range.compareBoundaryPoints(Range.START_TO_START, prior) === 0 &&
          range.compareBoundaryPoints(Range.END_TO_END, prior) === 0
        )
          return
        const text = selection.toString()
        if (text.trim()) copy(range.cloneRange(), text)
      },
      options,
    )
  }
}
