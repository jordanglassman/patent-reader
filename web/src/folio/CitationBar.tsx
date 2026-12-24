import { ReaderLink, pinpoint } from '../readerLink'
import { useContext, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import type { PDFDocumentProxy } from 'pdfjs-dist/legacy/build/pdf.mjs'
import { Copy } from 'lucide-react'
import { HelpButton, MarginLegend, UsageHelp } from './CitationHelp'
import { cite, locate, parse, format, unavailable, CitationInputError } from './citations.mjs'
import { loadIndex, offsets, passage, type Index, type Mark } from './reader'
import type { Manifest } from '../model'
import { GapControls } from './GapControls'
import { createPortal } from 'react-dom'
import { MarginGuide } from './MarginGuide'
import { findGaps, gapContext } from './gaps'
import './folio.css'

type Props = {
  index?: Index
  setIndex: (index: Index) => void
  revealText: () => void
  guide: boolean
  setGuide: (value: boolean) => void
  doc?: Manifest
  pdf?: PDFDocumentProxy | null
  show: (marks: Mark[], openPdf?: boolean) => void
}
export function Citations({ doc, pdf, show, index, setIndex, guide, setGuide, revealText }: Props) {
  const link = useContext(ReaderLink)
  const pendingTip = doc ? undefined : 'Citation tools will be available after verification'
  const [manual, setManual] = useState('')
  const [autoOpenPdf, setAutoOpenPdf] = useState(false)
  const [status, setStatus] = useState('Checking printed lines…')
  const coverage = useMemo(() => {
    if (!index) return
    const { lines, unknownPages } = index.map
    const gaps = findGaps(index)
    return {
      approximate: lines.filter((l) => l.status === 'approximate' && !l.between).length,
      count: lines.filter((l) => l.status === 'mapped').length,
      gaps,
      partial:
        gaps.length > 0 ||
        lines.some((l) => l.status === 'unresolved') ||
        Boolean(unknownPages?.length),
    }
  }, [index])
  const [gapId, setGapId] = useState<number | null>(null)
  const [result, setResult] = useState('')
  const [note, setNote] = useState('')
  const [query, setQuery] = useState(link?.requested ?? '')
  const lookupSelection = useRef<Range | null>(null)
  const pendingSelection = useRef<Range | null>(null)
  // Wait for hidden panes to open, but finish transferring focus in the
  // same commit. A later animation frame could steal the next keystroke.
  useLayoutEffect(() => {
    const range = pendingSelection.current
    if (!range) return
    pendingSelection.current = null
    const el = document.querySelector<HTMLElement>('.reading')
    const selection = getSelection()
    el?.focus({ preventScroll: true })
    selection?.removeAllRanges()
    lookupSelection.current = range
    selection?.addRange(range)
    requestAnimationFrame(() => {
      if (lookupSelection.current !== range || !el?.isConnected) return
      const first = range.getClientRects()[0]
      if (first) el.scrollTop += first.top - el.getBoundingClientRect().top - 50
      // Record this passage before ResizeObserver can restore the prior
      // anchor on a pane change. Native scroll delivery waits another frame.
      el.dispatchEvent(new Event('scroll'))
      link?.pin(result.startsWith('≈') ? '' : pinpoint(result), el.scrollTop)
    })
  })
  useEffect(() => {
    if (pdf === null && link?.pending()) link.pin('')
    if (!pdf || !doc) return
    const controller = new AbortController()
    loadIndex(doc, pdf, controller.signal)
      .then((data) => {
        if (controller.signal.aborted) return
        setIndex(data)
      })
      .catch((e) => {
        if (controller.signal.aborted) return
        if (link?.pending()) link.pin('')
        setStatus(e.message || 'Mapping unavailable.')
      })
    return () => controller.abort()
  }, [doc, pdf, setIndex, link])
  useEffect(() => {
    if (!index) return
    const ready = index
    function select() {
      const selection = getSelection()
      if (!selection?.rangeCount || selection.isCollapsed) return
      const range = selection.getRangeAt(0)
      // A lookup creates a native selection for keyboard copying. Ignore only
      // that Range instance so manual reselection still runs reverse lookup.
      if (range === lookupSelection.current) return
      if (!document.querySelector('article')?.contains(range.commonAncestorContainer)) return
      lookupSelection.current = null
      link?.pin('')
      setGapId(null)
      setManual('')
      const [a, b] = offsets(ready, range)
      const citation = a == null || b == null ? unavailable : cite(ready.text, ready.map, a, b)
      CSS.highlights?.delete('folio')
      show([])
      setNote(citation === unavailable ? 'Selection includes unmapped text. Check the PDF.' : '')
      setResult(citation === unavailable ? '' : citation)
    }
    document.addEventListener('selectionchange', select)
    select()
    return () => {
      document.removeEventListener('selectionchange', select)
      CSS.highlights?.delete('folio')
    }
  }, [index, show, link])
  useEffect(() => {
    const requested = link?.pending()
    if (index && requested) jump(requested, false)
  }, [index, link])
  function inspectGap(id: number | null) {
    if (!index || !coverage) return
    if (id === null && gapId === null) return
    if (id !== null) {
      revealText()
      const gap = coverage.gaps[id]
      requestAnimationFrame(() => {
        const pane = gap.startContainer.parentElement?.closest('.reading')
        const first = gap.getClientRects()[0]
        if (pane && first) {
          pane.scrollTop += first.top - pane.getBoundingClientRect().top - 48
          pane.dispatchEvent(new Event('scroll'))
        }
      })
    }
    setGapId(id)
    link?.pin('')
    setResult('')
    setManual('')
    CSS.highlights?.delete('folio')
    const selection = getSelection()
    if (selection?.rangeCount && selection.getRangeAt(0) === lookupSelection.current)
      selection.removeAllRanges()
    lookupSelection.current = null
    const context = id === null ? undefined : gapContext(index, coverage.gaps[id])
    setNote(id === null ? '' : (context?.note ?? 'Gap · No nearby PDF line could be located.'))
    show(context ? [{ ...context.mark, context: true }] : [], true)
  }
  function jump(value: string, openPdf = autoOpenPdf) {
    if (!index) return
    setManual('')
    link?.pin('')
    setGapId(null)
    const selection = getSelection()
    if (selection?.rangeCount && selection.getRangeAt(0) === lookupSelection.current)
      selection.removeAllRanges()
    lookupSelection.current = null
    try {
      const [a, b] = parse(value)
      const label = format(a, b)
      const gap = index.map.lines.find(
        (l) =>
          l.status === 'unresolved' &&
          (l.col > a.col || (l.col === a.col && l.line >= a.line)) &&
          (l.col < b.col || (l.col === b.col && l.line <= b.line)),
      )
      if (gap) {
        const why =
          gap.reason === 'row_count'
            ? ' The printed margin numbers and the count of text rows disagree.'
            : gap.reason === 'tick_disagreement'
              ? ' The row position disagrees with the printed margin numbers.'
              : ''
        throw Error(
          'No reliable match at ' +
            format(gap, gap) +
            '.' +
            why +
            ' Check PDF page ' +
            gap.page +
            '.',
        )
      }
      const { start, end, approximate, bounds } = locate(index.text, index.map, label)
      const range = passage(index, start, end)
      const marks = index.marks(bounds)
      if (!marks.length) throw Error('No matching PDF line.')
      CSS.highlights?.set('folio', new Highlight(range))
      setResult(approximate ? '≈ ' + label : label)
      setNote('')
      pendingSelection.current = range.cloneRange()
      show(marks, openPdf)
    } catch (e) {
      CSS.highlights?.delete('folio')
      show([])
      setResult('')
      setNote(
        e instanceof Error && e.message.startsWith('No reliable match')
          ? e.message
          : e instanceof CitationInputError
            ? e.message
            : 'No reliable match for the entire range. Check for a gap or blank line in the PDF.',
      )
    }
  }
  return (
    <div className="folio">
      <strong>Col. / line</strong>
      <HelpButton id="usageHelp" label="How to use citations" />
      <UsageHelp />
      <form
        onSubmit={(e) => {
          e.preventDefault()
          jump(query)
        }}
      >
        <input
          aria-label="Column and line"
          disabled={!index}
          placeholder="3:45–47 or col. 3, ll. 45–47"
          title={
            pendingTip ?? 'Paste one range, e.g. col. 4, l. 12 through col. 5, l. 7 or 4:12–5:7'
          }
          onFocus={(e) => e.currentTarget.select()}
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
        <button
          title={pendingTip ?? 'Select the passage at this column and line'}
          type="submit"
          disabled={!index}
        >
          Go
        </button>
      </form>
      <label
        className="guideToggle"
        title={
          pendingTip ?? 'Show approximate positions of mapped PDF columns and lines, e.g. 3:45'
        }
      >
        <input
          type="checkbox"
          title={pendingTip ?? 'Show approximate printed line positions in the margin'}
          checked={guide}
          disabled={!index}
          onChange={(e) => setGuide(e.target.checked)}
        />
        Margin labels
      </label>
      <label
        className="guideToggle"
        title={pendingTip ?? 'Open the PDF on successful citation lookups'}
      >
        <input
          type="checkbox"
          title={pendingTip ?? 'Open the PDF on successful citation lookups'}
          disabled={!doc}
          checked={autoOpenPdf}
          onChange={(e) => setAutoOpenPdf(e.target.checked)}
        />
        Auto-open PDF
      </label>
      {result && (
        <>
          <output className={result.startsWith('≈') ? 'approximate' : 'verified'}>{result}</output>
          {result.startsWith('≈') && <small>Approximate · ±1 line</small>}
          <button
            title="Copy citation"
            onClick={async () => {
              try {
                await navigator.clipboard.writeText(result)
                setNote('Citation copied.')
              } catch {
                setNote('Clipboard blocked. Select the citation to copy it manually.')
              }
            }}
          >
            <Copy />
          </button>
          {link && !result.startsWith('≈') && (
            <button
              title="Copy a link to the full printed lines of this citation"
              onClick={async () => {
                const url = link.url(pinpoint(result))
                try {
                  await navigator.clipboard.writeText(url)
                  setManual('')
                  setNote('Citation link copied.')
                } catch {
                  setManual(url)
                  setNote('Clipboard blocked. Press ⌘C or Ctrl+C.')
                }
              }}
            >
              Share citation
            </button>
          )}
          {manual && (
            <input
              aria-label="Citation link to copy"
              title="Press Ctrl+C or ⌘C to copy the citation link, or Escape to close"
              readOnly
              autoFocus
              value={manual}
              onFocus={(e) => e.currentTarget.select()}
              onKeyDown={(e) => {
                if (e.key === 'Escape') {
                  setManual('')
                  setNote('')
                }
              }}
            />
          )}
          <button
            title="Open the PDF and highlight this citation"
            onClick={() => jump(result, true)}
          >
            Show in PDF
          </button>
        </>
      )}
      <span aria-live="polite">{note}</span>
      <span className="coverage">
        {!doc ? (
          'Waiting for verification…'
        ) : coverage ? (
          <>
            <span title="Printed PDF rows linked to reader text with high confidence">
              {coverage.count.toLocaleString()} PDF lines matched
            </span>
            {' · '}
            <span title="The text was located, but the printed line number may be off by one">
              {coverage.approximate.toLocaleString()} approximate
            </span>
            {' · '}
            {coverage.gaps.length ? (
              <button
                className="gapCount"
                title={
                  gapId === null
                    ? 'Show the first unmapped passage and nearby PDF context'
                    : 'Show the next unmapped passage and nearby PDF context'
                }
                onClick={() => inspectGap(((gapId ?? -1) + 1) % coverage.gaps.length)}
              >
                {coverage.gaps.length.toLocaleString() +
                  (coverage.gaps.length === 1 ? ' gap' : ' gaps')}
              </button>
            ) : coverage.partial ? (
              'Partial coverage'
            ) : (
              '0 gaps'
            )}
            <HelpButton id="coverageHelp" label="Explain citation coverage" />
          </>
        ) : pdf === null ? (
          'Citations unavailable. The PDF failed to load. Open the PDF pane for details.'
        ) : (
          status
        )}
      </span>
      {guide &&
        index &&
        createPortal(
          <MarginGuide index={index} open={(value) => jump(value, true)} />,
          index.nodes[0].node.parentElement!.closest('.reading')!,
        )}
      {coverage && (
        <div
          id="coverageHelp"
          className="citationHelp"
          popover="auto"
          role="note"
          aria-label="Citation coverage"
        >
          <strong>Citation coverage</strong>
          <p>
            The reader linked {coverage.count.toLocaleString()} printed PDF{' '}
            {coverage.count === 1 ? 'line' : 'lines'} to the text with high confidence. Another{' '}
            {coverage.approximate.toLocaleString()} have estimated line numbers. These counts use
            the rows printed in the patent, regardless of how text wraps on screen.
            {index?.map.headers && (
              <>
                {' '}
                It found printed column numbers on {index.map.headers.length} PDF{' '}
                {index.map.headers.length === 1 ? 'page' : 'pages'}.
              </>
            )}
          </p>
          {coverage.partial && (
            <p>
              <b>Partial coverage.</b> Each gap is a stretch of reader text without a reliable
              match. A single gap can span several PDF lines. For citations that cross a gap, check
              the original PDF.
              {index?.map.unknownPages?.length
                ? ' Unverified column headers on PDF ' +
                  (index.map.unknownPages.length === 1 ? 'page ' : 'pages ') +
                  index.map.unknownPages.join(', ') +
                  '.'
                : ''}
            </p>
          )}
          <MarginLegend />
          <p>Even high-confidence matches can be wrong. Verify citations against the PDF.</p>
          {coverage.gaps.length > 0 && (
            <GapControls current={gapId} inspect={inspectGap} gaps={coverage.gaps} guide={guide} />
          )}
        </div>
      )}
    </div>
  )
}
