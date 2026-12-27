import { useNumeralMatches } from './Numerals'
import { privateMode, ReaderImage } from './private'
import { ReaderLink } from './readerLink'
import { useContext, useLayoutEffect, useRef, useState } from 'react'
import { ExternalLink, Maximize, Minus, Plus, Pencil } from 'lucide-react'
import type { Manifest, Sheet } from './model'
import { useCover, coverTarget, type Cover, type Figures, type Target } from './figures'
import { IssueBanner } from './IssueBanner'
import { adjacentIndex, limitZoom, wheelZoom, ViewerNavigation, useRotations, rotatedBox } from './ViewerControls'
import './drawings.css'

export const noDrawingSheets = 'This document has no drawing sheets.'

type Props = { doc: Manifest; figures: Figures; request?: { item: Target } }
export function Drawings({ doc, figures, request }: Props) {
  const cover = useCover(doc)
  const sheets = doc.drawings?.sheets
  if (!sheets?.length)
    return (
      <div className="notice">
        {doc.status.drawings === 'confirmed_absent'
          ? noDrawingSheets
          : 'No verified sheets available. Check the PDF.'}
      </div>
    )
  return (
    <Gallery cover={cover ?? null} doc={doc} sheets={sheets} figures={figures} request={request} />
  )
}

function Gallery({
  doc,
  sheets,
  figures,
  request,
  cover,
}: Props & { sheets: Sheet[]; cover: Cover | null }) {
  const { reviewed: labels, personal, entries, save } = figures
  const representative = coverTarget(entries, cover)
  const link = useContext(ReaderLink)
  const linkedSheet = sheets.findIndex((s) => s.page === link?.initial.drawing)
  const requestedFigure = linkedSheet >= 0 ? link?.initial.figure : ''
  const [wholeSheet, setWholeSheet] = useState(linkedSheet >= 0 && !!link?.initial.wholeSheet)
  // The first verified sheet is usable while the optional cover search runs.
  // A link or user choice takes precedence even if the match arrives later.
  const [chosen, setChosen] = useState<number>()
  const coverIndex = sheets.findIndex((s) => s.page === cover?.page)
  const index = chosen ?? (linkedSheet >= 0 ? linkedSheet : Math.max(0, coverIndex))
  const [focused, setFocus] = useState<boolean>()
  const [label, setLabel] = useState<number>()
  const [zoom, setZoom] = useState(100)
  const [sourceAspect, setAspect] = useState(8.5 / 11)
  const [failedSheet, setFailedSheet] = useState<string>()
  const [editing, setEditing] = useState(false)
  const [saveError, setSaveError] = useState(false)
  const stage = useRef<HTMLDivElement>(null)
  const drag = useRef({ x: 0, y: 0, left: 0, top: 0, moved: false })
  const [pan, setPan] = useState({ x: 0, y: 0 })
  function reset() {
    setFocus(false)
    setZoom(100)
    setPan({ x: 0, y: 0 })
  }
  const sheet = sheets[index]
  const refs = useNumeralMatches(doc, sheets, index)
  const { turns, rotate } = useRotations()
  const turn = turns[sheet.page] ?? 0
  const aspect = turn % 2 ? 1 / sourceAspect : sourceAspect
  // Detection can finish after the sheet loads. Explicit navigation always wins.
  const shared = entries.filter((item) => item.i === index)
  function publicFigure(name: string) {
    if (!name || (!labels[index].length && personal[index].length)) return
    const matches = shared.filter((item) => item.fig === name)
    return matches.length === 1 ? matches[0] : undefined
  }
  const pending = label === undefined ? requestedFigure : ''
  const linked = pending ? publicFigure(pending) : undefined
  const defaultFigure = chosen === undefined && representative?.i === index ? representative : undefined
  const selected = label ?? linked?.j ?? defaultFigure?.j ?? 0
  const active = shared[selected] ?? shared[0]
  const current = active.id
  const position = entries.indexOf(active)
  const missing = pending && !linked
  const selectedFigure = label !== undefined || linked || defaultFigure
  const figure =
    selectedFigure && !wholeSheet && shared.length > 1 && publicFigure(active.fig) ? active.fig : ''
  useLayoutEffect(() => {
    link?.update({
      drawing: sheet.page,
      wholeSheet,
      figure: missing ? (figures.scanning ? pending : '') : figure,
    })
  }, [link, sheet.page, figure, missing, pending, figures.scanning, wholeSheet])

  function keepPosition() {
    // Protect zoom, pan, rotation and editing as well as sheet navigation.
    if (chosen !== undefined) return
    setChosen(index)
    if (defaultFigure && !pending) setLabel(selected)
    if (!box) setFocus(false)
  }
  function step(delta: -1 | 1) {
    if (entries.length < 2) return
    const target = entries[adjacentIndex(position, delta, entries.length)]
    if (target) go(target.i, target.j)
  }
  function go(i: number, j?: number) {
    if (i < 0 || i >= sheets.length) return
    setWholeSheet(false)
    setChosen(i)
    setLabel(j ?? 0)
    if (j === undefined || !entries.find((item) => item.i === i && item.j === j)?.box) reset()
    if (j !== undefined) setFocus(true)
    setFailedSheet(undefined)
    setEditing(false)
    setSaveError(false)
  }
  useLayoutEffect(() => {
    if (request) go(request.item.i, request.item.j)
  }, [request])
  const onCover = cover?.page === sheet.page
  const focus = focused ?? (!wholeSheet && (!!requestedFigure || onCover))
  const showBadge = onCover && (!representative || representative.id === current)
  const box = selectedFigure && !missing ? active.box : null
  // Mask adjacent figures only during Fit. Pan, zoom and Sheet retain the original image.
  const clipPath =
    focus && box
      ? `inset(${box[1] * 100}% ${(1 - box[0] - box[2]) * 100}% ${(1 - box[1] - box[3]) * 100}% ${box[0] * 100}%)`
      : undefined
  useLayoutEffect(() => {
    if (!focus || !box) return
    const [x, y, w, h] = rotatedBox(box, turn)
    const el = stage.current!
    function center() {
      const width = el.clientWidth - 12,
        height = el.clientHeight - 12
      if (width <= 0 || height <= 0) return
      const base = Math.min(width, height * aspect)
      const scale = limitZoom(Math.floor((100 * Math.min(width / w, (height * aspect) / h)) / base))
      setZoom(scale)
      setPan({
        x: ((0.5 - x - w / 2) * base * scale) / 100,
        y: ((0.5 - y - h / 2) * base * scale) / 100 / aspect,
      })
    }
    center()
    const observer = new ResizeObserver(center)
    observer.observe(el)
    return () => observer.disconnect()
  }, [box, aspect, focus, turn])
  function changeZoom(next: number) {
    setFocus(false)
    setPan((p) => ({ x: (p.x * next) / zoom, y: (p.y * next) / zoom }))
    setZoom(next)
  }
  useLayoutEffect(() => {
    const el = stage.current!
    function wheel(event: WheelEvent) {
      const image = event.target
      if (!(image instanceof HTMLImageElement)) return
      const next = wheelZoom(event, zoom)
      if (next === zoom) return
      const rect = image.getBoundingClientRect()
      // Keep the point beneath the cursor fixed as the sheet scales about its center.
      const viewport = el.getBoundingClientRect()
      const ratio = next / zoom
      setPan({
        x:
          event.clientX -
          viewport.left -
          viewport.width / 2 -
          (event.clientX - rect.left - rect.width / 2) * ratio,
        y:
          event.clientY -
          viewport.top -
          viewport.height / 2 -
          (event.clientY - rect.top - rect.height / 2) * ratio,
      })
      setFocus(false)
      setZoom(next)
    }
    // React delegates wheel events passively. Cancel scrolling only for drawing zoom.
    el.addEventListener('wheel', wheel, { passive: false })
    return () => el.removeEventListener('wheel', wheel)
  }, [zoom])
  const last = position === entries.length - 1
  const european = doc.edition.startsWith('EP')
  const caption = sheet.printed
    ? 'Sheet ' + sheet.printed.join(' of ')
    : 'Drawing ' + (index + 1) + ' of ' + sheets.length
  return (
    <figure
      className="gallery"
      onPointerDownCapture={keepPosition}
      onClickCapture={keepPosition}
      onKeyDownCapture={keepPosition}
      onWheelCapture={keepPosition}
      onKeyDown={(e) => {
        if (e.target instanceof HTMLSelectElement || e.target instanceof HTMLInputElement) return
        if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
          e.preventDefault()
          step(e.key === 'ArrowRight' ? 1 : -1)
        }
      }}
    >
      {link?.initial.drawing && linkedSheet < 0 && (
        <span className="previewLabel" role="alert">
          The linked drawing sheet is unavailable.
        </span>
      )}
      {missing && !figures.scanning && (
        <span className="previewLabel" role="alert">
          Linked figure unavailable. Showing the whole sheet.
        </span>
      )}
      <div className="tools drawingTools">
        <button
          title="Zoom out"
          disabled={zoom <= 50}
          onClick={() => changeZoom(limitZoom(zoom - 25))}
        >
          <Minus />
        </button>
        <span className="percent">{zoom}%</span>
        <button
          title="Zoom in"
          disabled={zoom >= 400}
          onClick={() => changeZoom(limitZoom(zoom + 25))}
        >
          <Plus />
        </button>
        <button
          title="Fit figure to window"
          aria-label="Fit figure to window"
          onClick={() => {
            setWholeSheet(false)
            if (box) setFocus(true)
            else reset()
          }}
        >
          <Maximize />
          Fit
        </button>
        {box && (
          <button
            onClick={() => {
              setWholeSheet(true)
              reset()
            }}
            title="Fit whole sheet"
          >
            Sheet
          </button>
        )}
        <span className="grow" />
        {!labels[index].length && (
          <button
            title="Label figures on this sheet"
            aria-expanded={editing}
            onClick={() => setEditing(!editing)}
          >
            <Pencil />
          </button>
        )}
        {!privateMode && doc.pdf && (
          <a
            title="Open published PDF"
            href={european ? doc.pdf.href : doc.pdf.href + '#page=' + sheet.page}
            target="_blank"
            rel="noreferrer"
          >
            <ExternalLink />
          </a>
        )}
      </div>
      {editing && (
        <form
          className="figureEditor"
          onSubmit={(e) => {
            e.preventDefault()
            const values = String(new FormData(e.currentTarget).get('labels'))
              .split(/[,\s]+/)
              .filter(Boolean)
            try {
              save(index, values)
              go(index)
            } catch {
              setSaveError(true)
            }
          }}
        >
          <label>
            My figure numbers on this sheet
            <input
              name="labels"
              autoComplete="off"
              defaultValue={personal[index].join(' ')}
              placeholder="e.g. 2A 2B"
              maxLength={250}
              pattern="([a-zA-Z0-9.\-]{1,12}([, ]+|$))*"
              title="Separate figure numbers with spaces or commas."
            />
          </label>
          <button title={privateMode ? 'Apply labels for this session' : 'Save figure labels in this browser'}>{privateMode ? 'Apply for now' : 'Save locally'}</button>
          {saveError && (
            <span role="alert">Browser storage unavailable. Labels were not saved.</span>
          )}
        </form>
      )}
      {refs.active && (
        <div className="numeralBar">
          <strong>{refs.active}</strong>
          <span role="status">
            {refs.found ? refs.found + ' possible ' + (refs.found === 1 ? 'match' : 'matches') : refs.pending ? '' : 'No matches detected'}
            {refs.pending && ' Scanning…'}{refs.incomplete && ' · Incomplete scan'}
          </span>
          {refs.target >= 0 && (refs.target !== index || clipPath) && (
            <button type="button" title="Show the whole drawing sheet containing a possible match"
              onClick={() => { go(refs.target); setWholeSheet(true) }}>
              {refs.target === index ? 'Show sheet' : 'Next match'}
            </button>
          )}
          <button type="button" title="Clear reference highlights (Escape)" onClick={refs.clear}>Clear</button>
        </div>
      )}
      <div className="drawingStage" ref={stage}>
        {failedSheet === sheet.href ? (
          <IssueBanner
            issue={{
              doc,
              stage: 'Drawing display',
              action: 'Open drawing ' + (index + 1) + ' in the Drawings pane.',
              messages: [
                'Drawing ' +
                  (index + 1) +
                  (european ? ' could not be displayed. Check the PDF.' : ' could not be displayed. Check PDF page ' + sheet.page + '.'),
              ],
              expected: 'Display the drawing sheet.',
              details: ['GET ' + sheet.href + ' failed'],
            }}
            retry={() => setFailedSheet(undefined)}
          />
        ) : (
          <button
            className="advance"
            data-sideways={!!(turn % 2)}
            title={
              (entries.length === 1 ? '' : last ? 'Click to wrap to ' + entries[0].title + ' · ' : 'Click for next drawing · ') +
              'Scroll to zoom · Drag to pan'
            }
            aria-disabled={entries.length === 1}
            onPointerDown={(e) => {
              if (!e.isPrimary || e.button !== 0) return
              const viewport = stage.current!.getBoundingClientRect()
              const rect = e.currentTarget.getBoundingClientRect()
              drag.current = {
                x: e.clientX,
                y: e.clientY,
                left: rect.left + rect.width / 2 - viewport.left - viewport.width / 2,
                top: rect.top + rect.height / 2 - viewport.top - viewport.height / 2,
                moved: false,
              }
              e.currentTarget.setPointerCapture(e.pointerId)
            }}
            onPointerMove={(e) => {
              if (!e.currentTarget.hasPointerCapture(e.pointerId)) return
              const start = drag.current
              const dx = e.clientX - start.x
              const dy = e.clientY - start.y
              if (!start.moved && Math.hypot(dx, dy) < 4) return
              start.moved = true
              setFocus(false)
              setPan({ x: start.left + dx, y: start.top + dy })
            }}
            onClick={(e) => {
              // Pointer capture ends before click. Keep keyboard activation independent of dragging.
              if (e.detail === 0 || !drag.current.moved) step(1)
            }}
            style={{
              width:
                'calc(min(100cqw - 12px, (100cqh - 12px) * ' + aspect + ') * ' + zoom / 100 + ')',
              aspectRatio: aspect,
              // Leave a draggable strip visible even after resizing the pane.
              translate: `clamp(40px - 50cqw - 50%, ${pan.x}px, 50cqw + 50% - 40px)
                          clamp(40px - 50cqh - 50%, ${pan.y}px, 50cqh + 50% - 40px)`,
            }}
          >
            <span className="rotatedContent" style={{ rotate: turn * 90 + 'deg', clipPath }}>
              <ReaderImage
                key={sheet.href}
                fetchPriority="high"
                src={sheet.href}
                alt={european ? 'EPO drawing ' + sheet.page : 'Drawing from page ' + sheet.page}
                onLoad={({ currentTarget: img }) => setAspect(img.naturalWidth / img.naturalHeight)}
                draggable={false}
                onError={() => setFailedSheet(sheet.href)}
              />
              {refs.hits.map(({ box: [x, y, w, h] }, i) => (
                <span key={i} aria-hidden="true" className="numeralBox"
                  style={{ left: x * 100 + '%', top: y * 100 + '%', width: w * 100 + '%', height: h * 100 + '%' }} />
              ))}
            </span>
          </button>
        )}
      </div>
      <figcaption aria-live="polite">
        {showBadge && (
          <strong className="coverBadge" title="Matched to the artwork on the published PDF cover">
            {representative ? 'Representative figure' : 'Representative figure on this sheet'}
          </strong>
        )}
        {figures.scanning && (
          <>
            Reading labels…<span>·</span>
          </>
        )}
        {active.automatic || box || (showBadge && representative?.fig) ? (
          <>
            {active.title}
            <span>·</span>
          </>
        ) : null}
        {caption}
        <span>·</span>{european ? 'EPO drawing' : 'PDF page ' + sheet.page}
      </figcaption>
      <ViewerNavigation
        kind="Sheet"
        rotate={(delta) => {
          rotate(sheet.page, delta)
          if (!focus || !box) reset()
        }}
        entries={entries}
        representative={representative?.id}
        current={current}
        step={step}
        choose={(item) => go(item.i, item.j)}
      />
    </figure>
  )
}
