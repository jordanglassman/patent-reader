import { privateMode, ReaderImage, sessionHeaders } from './private'
import { useColumnJump } from './folio/ColumnLink'
import { ColumnNavigation } from './folio/ColumnNavigation'
import type { Index, Mark } from './folio/reader'
import { IssueBanner } from './IssueBanner'
import type { Issue } from './issues'
import { usePdfViewport } from './usePdfViewport'
import { ViewerNavigation } from './ViewerControls'
import './pages.css'
import { ReaderLink } from './readerLink'
import { useContext, type CSSProperties, useEffect, useRef, useState } from 'react'
import { BetweenHorizontalStart, Maximize, Minus, Plus, ExternalLink } from 'lucide-react'
import {
  getDocument,
  GlobalWorkerOptions,
  type PDFDocumentProxy,
} from 'pdfjs-dist/legacy/build/pdf.mjs'
import worker from 'pdfjs-dist/legacy/build/pdf.worker.min.mjs?url'
import type { Manifest, VerifiedPdf } from './model'

GlobalWorkerOptions.workerSrc = worker

function PdfPage({ pdf, page, doc }: { pdf: PDFDocumentProxy; page: number; doc?: Manifest }) {
  const href = (doc?.pdf ?? doc?.preview)?.href
  const reason = useRef('render failure')
  const canvas = useRef<HTMLCanvasElement>(null)
  const [fallback, setFallback] = useState(false)
  const [error, setError] = useState(false)
  useEffect(() => {
    if (fallback) return
    const el = canvas.current!
    let stopped = false
    let cancel: (() => void) | undefined
    const observer = new IntersectionObserver(
      ([entry]) => {
        if (!entry.isIntersecting) {
          cancel?.()
          el.width = 0
          return
        }
        let active = true
        cancel = () => {
          active = false
        }
        pdf
          .getPage(page)
          .then(async (p) => {
            if (stopped || !active) return
            const viewport = p.getViewport({
              scale: 1700 / p.getViewport({ scale: 1 }).width,
            })
            el.width = Math.floor(viewport.width)
            el.height = Math.floor(viewport.height)
            el.closest('figure')!.style.setProperty(
              '--aspect',
              String(viewport.width / viewport.height),
            )
            const task = p.render({ canvas: el, viewport })
            cancel = () => {
              active = false
              task.cancel()
            }
            await task.promise
          })
          .catch((cause) => {
            if (!stopped && active) {
              console.warn('PDF.js rendering failed, using the local page renderer', page, cause)
              reason.current = cause instanceof Error ? cause.name : 'render failure'
              setFallback(true)
            }
          })
      },
      { rootMargin: '500px' },
    )
    observer.observe(el)
    return () => {
      stopped = true
      cancel?.()
      observer.disconnect()
    }
  }, [pdf, page, fallback])
  if (fallback && !href) return <div className="notice">Waiting for the final page renderer…</div>
  if (fallback)
    return error ? (
      <div className="pageFailure">
        <IssueBanner
          issue={{
            doc,
            stage: 'PDF page display',
            action: 'Go to PDF page ' + page + '.',
            messages: [
              'Page ' + page + ' failed to display in both the browser and the local renderer.',
            ],
            expected: 'Display the page from this cached PDF.',
            details: ['PDF.js: ' + reason.current, 'GET ' + href + '/pages/' + page + ' failed'],
          }}
        />
        {!privateMode && doc?.pdf && (
          <a title="Open this PDF page in a new tab" target="_blank" rel="noreferrer" href={href + '#page=' + page}>
            Open original PDF
          </a>
        )}
      </div>
    ) : (
      <ReaderImage
        src={href + '/pages/' + page}
        draggable={false}
        alt={'PDF page ' + page}
        loading="lazy"
        onLoad={(e) => {
          const img = e.currentTarget
          img
            .closest('figure')!
            .style.setProperty('--aspect', String(img.naturalWidth / img.naturalHeight))
        }}
        onError={() => setError(true)}
      />
    )
  return <canvas ref={canvas} aria-label={'PDF page ' + page} />
}

export function Pages({
  noticeRequest,
  doc,
  offer,
  marks,
  index,
  onReady,
}: {
  doc?: Manifest
  noticeRequest?: { page: number }
  offer?: VerifiedPdf
  index?: Index
  marks: Mark[]
  onReady: (pdf: PDFDocumentProxy | null) => void
}) {
  const [pdf, setPdf] = useState<PDFDocumentProxy>()
  const [error, setError] = useState<Issue>()
  const count = pdf?.numPages ?? 0
  const [focus, setFocus] = useState<{ column: Index['columns'][number]; prior: Mark[] }>()
  const column = focus?.prior === marks ? focus.column : undefined
  const displayed = column?.marks ?? marks
  const { root, current, go, step, fit, fitColumn, view, zoomBy, scroll, linked, turns, rotatePage, paperEvents } =
    usePdfViewport(count, displayed, index, target => navigate(target), noticeRequest)
  const active = displayed.find(m => m.page === current)?.column
  const target = index?.columns.find(c => c.col === active)
    ?? index?.columns.find(c => c.page >= current) ?? index?.columns.at(-1)
  const navigate = useColumnJump('pdf', active, target =>
    setFocus({column: {...target, marks: [...target.marks]}, prior: marks}))
  const link = useContext(ReaderLink)
  useEffect(() => {
    if (count && link?.initial.page) go(link.initial.page)
  }, [count, link])
  useEffect(() => {
    if (count) link?.update({ page: current })
  }, [count, link, current])
  const entries = Array.from({ length: count }, (_, i) => ({
    page: i + 1,
    title: 'Page ' + (i + 1),
    id: String(i + 1),
    number: String(i + 1),
  }))
  // Keep the same PDF.js worker and viewport when the final digest matches.
  // A late or failed one-shot fetch retries only from the published revision.
  const [missed, setMissed] = useState(false)
  const source = doc?.pdf ?? doc?.preview
  const digest = source?.sha256 ?? (missed ? undefined : offer?.sha256)
  useEffect(() => {
    if (!digest) return
    const url = source?.href ?? (privateMode ? '/v1/private/opening-pdf' : '/v1/opening-pdf')
    const headers = sessionHeaders(url)
    if (offer) headers['X-Reader-PDF'] = offer.ticket
    const task = getDocument({
      url,
      httpHeaders: headers,
      disableRange: !!offer,
      isOffscreenCanvasSupported: false,
      isImageDecoderSupported: false,
      stopAtErrors: true,
      wasmUrl: location.origin + '/wasm/',
    })
    let active = true
    task.promise.then(
      (value) => {
        if (active) {
          setPdf(value)
          if (doc?.pdf || offer) onReady(value)
        }
      },
      (cause) => {
        if (!active) return
        if (offer) {
          setMissed(true)
          return
        }
        if (doc?.pdf) onReady(null)
        setError({
          doc,
          stage: 'PDF initialization',
          action: 'Open the PDF pane.',
          messages: [
            doc?.pdf
              ? privateMode
                ? 'The PDF could not be opened in the reader.'
                : 'The PDF could not be opened in the reader. Use the arrow above to open the original file.'
              : 'The unverified scan could not be displayed.',
          ],
          expected: 'Show the PDF pages.',
          details: [
            'GET ' + url,
            cause instanceof Error ? cause.name : 'PDF.js load failure',
          ],
        })
      },
    )
    return () => {
      active = false
      void task.destroy()
    }
  }, [digest, missed, onReady])
  return (
    <div
      className="pdfViewer"
      onKeyDown={(e) => {
        if (e.target instanceof HTMLInputElement || e.target instanceof HTMLSelectElement) return
        if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
          e.preventDefault()
          step(e.key === 'ArrowRight' ? 1 : -1)
        }
      }}
    >
      {link?.initial.page && count > 0 && link.initial.page > count && (
        <span className="previewLabel" role="alert">Linked PDF page {link.initial.page} is unavailable.</span>
      )}
      {doc?.preview && (
        <strong className="previewLabel">
          Unverified PDF preview · Check the patent number before use
        </strong>
      )}
      <div className="tools">
        <label className="counter">
          {!!count && (
            <>
              <input
                key={current}
                title="Enter a PDF page number and press Enter"
                aria-label="Page number"
                defaultValue={current}
                inputMode="numeric"
                onFocus={(e) => e.target.select()}
                onBlur={(e) => {
                  if (Number(e.target.value) !== current) go(Number(e.target.value))
                  e.target.value = String(current)
                }}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') e.currentTarget.blur()
                }}
              />{' '}
              / {count}
            </>
          )}
        </label>
        {index && count > 0 && (
          <ColumnNavigation index={index} page={current}
            current={active} jump={navigate} />
        )}
        <span className="grow" />
        {target && (
          <button type="button" className="fitColumn" aria-pressed={view.column}
            aria-label="Fit column" disabled={!view.column && !!turns[target.page]}
            title={!view.column && turns[target.page] ? 'Rotate the PDF page upright to fit a printed column' : view.column ? 'Return to full-page PDF view' : 'Fit printed column ' + target.col + ' to the PDF pane and follow column changes'}
            onClick={() => {
              if (view.column) return fit()
              if (!active) navigate(target)
              fitColumn(target, displayed.find(m => m.page === current && m.column === target.col))
            }}>
            <BetweenHorizontalStart /><span>Fit column</span>
          </button>
        )}
        <button title="Zoom out" disabled={!count || view.zoom <= 50} onClick={() => zoomBy(-25)}>
          <Minus />
        </button>
        <button title="Fit width" disabled={!count} className="percent" onClick={() => fit(true)}>
          {view.zoom}%
        </button>
        <button title="Zoom in" disabled={!count || view.zoom >= 400} onClick={() => zoomBy(25)}>
          <Plus />
        </button>
        <button
          title="Fit page to window"
          aria-label="Fit page to window"
          disabled={!count}
          onClick={() => fit()}
        >
          <Maximize />
          <span>Fit</span>
        </button>
        <span className="grow" />
        {!privateMode && doc?.pdf && (
          <a
            title="Open published PDF"
            href={doc.pdf.href + '#page=' + current}
            target="_blank"
            rel="noreferrer"
          >
            <ExternalLink />
          </a>
        )}
      </div>
      {error && <IssueBanner issue={error} />}
      <div
        className="scroll pages"
        ref={root}
        tabIndex={0}
        onScroll={() => {
          const row = scroll()
          if (row) setFocus({ column: row, prior: marks })
        }}
        style={{ '--scale': view.zoom / 100 } as CSSProperties}
        data-width={view.width}
      >
        {entries.map(({ page }) => (
          <figure key={page} data-sideways={!!(turns[page] % 2)}>
            <div
              className="paper"
              data-page={page}
              {...paperEvents}
              title={
                (count === 1 ? '' : page === count ? 'Click to wrap to Page 1 · ' : 'Click to advance · ') +
                (linked ? 'Scroll to follow mapped lines in both panes · Drag to pan' : 'Scroll to zoom · Drag to pan')
              }
            >
              <div className="rotatedContent" style={{ rotate: (turns[page] ?? 0) * 90 + 'deg' }}>
                <PdfPage doc={doc} pdf={pdf!} page={page} />
                {displayed
                  .filter((m) => m.page === page)
                  .map(({ page, context, column: _col, ...style }, k) => (
                    <span aria-hidden="true" className={column ? "folioMark columnStart" : "folioMark"} data-context={context} key={k} style={style} />
                  ))}
              </div>
            </div>
            <figcaption>Page {page}</figcaption>
          </figure>
        ))}
        {!count && !error && (
          <div className="notice">
            {offer && missed ? 'Waiting for the final PDF…' : offer || source ? 'Loading PDF…' : 'PDF unavailable.'}
          </div>
        )}
      </div>
      {count > 0 && (
        <ViewerNavigation
          kind="Page"
          rotate={rotatePage}
          entries={entries}
          current={String(current)}
          step={step}
          choose={(item) => go(item.page)}
        />
      )}
    </div>
  )
}
