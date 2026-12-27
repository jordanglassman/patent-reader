import { useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { Minus, Plus, X } from 'lucide-react'

type Props = {
  src: string
  label: string
  candidate?: boolean
  page?: number | null
  open: (page: number) => void
  dismiss: () => void
}

export function ChemicalViewer({ src, label, candidate, page, open, dismiss }: Props) {
  const dialog = useRef<HTMLDialogElement>(null)
  const viewport = useRef<HTMLDivElement>(null)
  const drag = useRef<{ x: number; y: number } | null>(null)
  const [zoom, setZoom] = useState(100)
  useEffect(() => {
    const node = dialog.current!
    node.showModal()
    return () => node.close()
  }, [])
  function scale(next: number) {
    const box = viewport.current!
    const ratio = next / zoom
    const x = (box.scrollLeft + box.clientWidth / 2) * ratio - box.clientWidth / 2
    const y = (box.scrollTop + box.clientHeight / 2) * ratio - box.clientHeight / 2
    setZoom(next)
    requestAnimationFrame(() => box.scrollTo(x, y))
  }
  return createPortal(
    <dialog
      ref={dialog}
      className="chemicalViewer"
      aria-label={label}
      title="Click outside the image viewer or press Escape to close"
      onClose={dismiss}
      onClick={(event) => {
        event.stopPropagation()
        if (event.target === event.currentTarget) dialog.current?.close()
      }}
      onKeyDown={(event) => event.stopPropagation()}
    >
      <div className="chemicalToolbar">
        <strong>{label}</strong>
        <button
          type="button"
          title="Zoom out"
          aria-label="Zoom out"
          disabled={zoom === 100}
          onClick={() => scale(zoom - 50)}
        >
          <Minus size={18} />
        </button>
        <button
          type="button"
          title="Fit image to viewer"
          aria-label="Fit image to viewer"
          onClick={() => scale(100)}
        >
          {zoom}%
        </button>
        <button
          type="button"
          title="Zoom in"
          aria-label="Zoom in"
          disabled={zoom === 400}
          onClick={() => scale(zoom + 50)}
        >
          <Plus size={18} />
        </button>
        <button
          type="button"
          title="Close image (Esc)"
          aria-label="Close image"
          onClick={() => dialog.current?.close()}
        >
          <X size={18} />
        </button>
      </div>
      <div
        ref={viewport}
        className="chemicalViewport"
        data-zoomed={zoom > 100}
        title={zoom > 100 ? 'Drag or use arrow keys to pan' : 'Use Zoom in to inspect details'}
        tabIndex={0}
        aria-label="Image. Use arrow keys or drag to pan when zoomed."
        onPointerDown={(event) => {
          if (zoom === 100 || event.button !== 0) return
          const box = event.currentTarget
          box.setPointerCapture(event.pointerId)
          drag.current = { x: box.scrollLeft + event.clientX, y: box.scrollTop + event.clientY }
        }}
        onPointerMove={(event) => {
          if (drag.current && event.currentTarget.hasPointerCapture(event.pointerId))
            event.currentTarget.scrollTo(
              drag.current.x - event.clientX,
              drag.current.y - event.clientY,
            )
        }}
        onLostPointerCapture={() => {
          drag.current = null
        }}
      >
        <img
          src={src}
          alt={label}
          draggable={false}
          style={{ width: zoom + '%', height: zoom + '%' }}
        />
      </div>
      <div className="chemicalToolbar">
        <span>
          {candidate
            ? 'Possible match · verify in PDF'
            : zoom > 100
              ? 'Drag to pan'
              : 'Use + to zoom'}
        </span>
        {page && (
          <button
            type="button"
            title={'Open PDF page ' + page + ' to check this image'}
            onClick={() => {
              dialog.current?.close()
              open(page)
            }}
          >
            {candidate ? 'Check possible match' : 'View in PDF'} · p. {page}
          </button>
        )}
      </div>
    </dialog>,
    document.body,
  )
}
