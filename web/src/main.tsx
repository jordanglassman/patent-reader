import { ApplicationLookup, applicationSerial } from './ApplicationLookup'
import { OpenReferences, receivePrivate, rejectPrivate } from './OpenReferences'
import { WoEnabled, OpenFamily } from './FamilyNavigation'
import { NumeralProvider } from './Numerals'
import { ReaderFooter, ReaderInfo, type InfoSection } from './ReaderFooter'
import { Appearance } from './Appearance'
import { ReaderLink, readerLink, linkedEdition } from './readerLink'
import { ForgetBrowser } from './ForgetBrowser'
import { privateMode, beginPrivate, endPrivate } from './private'
import type { PDFDocumentProxy } from 'pdfjs-dist/legacy/build/pdf.mjs'
import { ColumnProvider } from './folio/ColumnLink'
import { ChemistryProvider } from './Chemistry'
import { PaginationNotice } from './PaginationNotice'
import { GrantNotices } from './folio/GrantNotices'
import { Citations } from './folio/CitationBar'
import type { Index, Mark } from './folio/reader'
import { Fragment, memo, useCallback, useLayoutEffect, useMemo, useEffect, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import {
  BookOpen,
  LockKeyhole,
  FileText,
  Images,
  File,
  ArrowRight,
  FolderOpen,
  PanelLeft,
  Shuffle,
} from 'lucide-react'
import { IssueBanner, Offline } from './IssueBanner'
import { documentIssue, safeIdentifier, type Issue } from './issues'
import { RequestFailure, read, openDocument, type EarlyText, type Manifest, type DocumentTree } from './model'
import { EditionTools, formattedNumber } from './EditionTools'
import { TextPane, readingPosition } from './TextPane'
import { FigureContext, useFigures, type Target } from './figures'
import { Drawings, noDrawingSheets } from './Drawings'
import { Pages } from './Pages'
import { pickEdition } from './randomEdition'
import testEditions from './randomEditions.json'
import '@fontsource-variable/inter/index.css'
import './style.css'

// Per-sheet recognition updates the gallery repeatedly. Keep unrelated
// document trees mounted and only refresh figure links that consume context.
const DocumentText = memo(TextPane)
const DocumentPages = memo(Pages)
const names = ['Text', 'Drawings', 'PDF']
const icons = [FileText, Images, File]
function Workspace({ doc, tree, early }: { doc?: Manifest; tree?: DocumentTree; early?: EarlyText }) {
  const edition = early?.tree.edition ?? doc!.edition
  const pending = !!early
  const noSheets = doc?.status.drawings === 'confirmed_absent'
  const layout = useMemo(
    () => privateMode || (pending && linkedEdition() !== edition) ? null : readerLink(edition, noSheets),
    [edition, pending, noSheets],
  )
  const link = early ? null : layout
  const [selection, setVisible] = useState<number[]>()
  const defaults = useMemo(() => {
    if (doc && /^(EP|WO)/.test(doc.edition)) {
      const allowed = [true, !!doc.drawings?.sheets.length, !!doc.pdf]
      const requested = layout?.visible.filter(i => allowed[i])
      if (requested?.length) return requested
      if ((noSheets || layout?.initial.page) && doc.pdf) return [0, 2]
      if (doc.drawings?.sheets.length) return [0, 1]
      return doc.edition.startsWith('WO') && doc.pdf ? [0, 2] : [0]
    }
    if (layout?.visible.length) return layout.visible
    if (layout?.initial.page) return layout.initial.drawing ? [0, 1, 2] : [0, 2]
    if (!doc) return [0, 1]
    if (!tree && (doc.pdf || doc.preview)) return [2]
    if (doc.preview || (doc.pdf && !doc.drawings?.sheets.length)) return [0, 2]
    if (!doc.pdf && !doc.drawings?.sheets.length) return [0]
    return [0, 1]
  }, [doc, layout, tree, noSheets])
  const visible = selection ?? defaults
  useEffect(() => link?.update({}, visible), [link, visible])
  const supportsCitations = tree && doc?.pdf && /^US\d+(?:A|B[12])$/.test(doc.edition)
  useEffect(() => {
    if (!supportsCitations && link?.pending()) link.pin('')
  }, [supportsCitations, link])
  const figures = useFigures(doc)
  const [request, setRequest] = useState<{ item: Target }>()
  const jump = useCallback((item: Target) => {
    setVisible((v = defaults) => (v.includes(1) ? v : [...v, 1].sort()))
    setRequest({ item })
  }, [defaults])
  const figureLinks = useMemo(() => ({ links: figures.links, jump }), [figures.links, jump])
  // The visible flex weights 42:28 give a 60:40 split with PDF hidden.
  const [widths, setWidths] = useState([42, 28, 30])
  const [pdf, setPdf] = useState<PDFDocumentProxy | null>()
  const [noticeRequest, setNoticeRequest] = useState<{ page: number }>()
  const openPage = useCallback((page: number) => {
    setVisible(v => (v ?? defaults).includes(2) ? v ?? defaults : [...(v ?? defaults), 2])
    setNoticeRequest({ page })
  }, [defaults])
  const [index, setIndex] = useState<Index>()
  const [guide, setGuide] = useState(true)
  const [marks, setMarks] = useState<Mark[]>([])
  const show = useCallback((next: Mark[], openPdf = false) => {
    setMarks((prev) => (!prev.length && !next.length ? prev : next))
    if (next.length) {
      setVisible((v = defaults) => {
        if (openPdf) return v.includes(1) ? [0, 1, 2] : [0, 2]
        return v.includes(0) ? v : [0, ...v]
      })
    }
  }, [defaults])
  function toggle(i: number) {
    setVisible((v = defaults) =>
      v.includes(i) ? (v.length > 1 ? v.filter((j) => j !== i) : v) : [...v, i].sort(),
    )
  }
  function shift(i: number, delta: number, original: number[]) {
    const j = visible[visible.indexOf(i) + 1]
    const next = original.slice()
    const change = Math.max(14 - original[i], Math.min(original[j] - 14, delta))
    next[i] += change
    next[j] -= change
    setWidths(next)
  }
  return (
    <NumeralProvider reveal={() => {
      if (doc?.drawings?.sheets.length) setVisible(v => (v ?? defaults).includes(1) ? v : [...(v ?? defaults), 1].sort())
    }}>
    <ReaderLink.Provider value={link}>
    <ColumnProvider bothVisible={visible.includes(0) && visible.includes(2)}
      reveal={() => setVisible(visible.includes(1) ? [0, 1, 2] : [0, 2])}>
      <div className="bar">
        <EditionTools edition={edition} pending={pending} />
        <span className="short">{early?.preview.title ?? doc?.metadata?.title}</span>
        <div className="toggles">
          {names.map((name, i) => {
            const Icon = icons[i]
            const unavailable = /^(EP|WO)/.test(edition) && ((i === 1 && !doc?.drawings?.sheets.length) || (i === 2 && !doc?.pdf))
            const pendingPdf = i === 2 && early && !early.verifiedPdf
            return (
              <button
                key={name}
                disabled={!!pendingPdf || unavailable}
                title={unavailable ? name + ' unavailable for this saved edition' : pendingPdf ? 'The PDF will be available after verification'
                  : visible.includes(i)
                  ? visible.length === 1 ? 'Keep at least one pane open' : 'Hide the ' + name + ' pane'
                  : 'Show the ' + name + ' pane'}
                aria-pressed={visible.includes(i)} onClick={() => toggle(i)}>
                <Icon />
                {name}
              </button>
            )
          })}
        </div>
      </div>
      {noSheets && <div className="noDrawingSheets" role="status">{noDrawingSheets}</div>}
      {doc?.pdf?.pageGap && <PaginationNotice gap={doc.pdf.pageGap} open={openPage} />}
      <GrantNotices notices={index?.map.notices} open={openPage} />
      {link?.invalidCitation && <span className="previewLabel" role="alert">Invalid citation link. Check the column and line range.</span>}
      {link?.requested && !supportsCitations && <span className="previewLabel" role="alert">Printed citations are unavailable for this edition.</span>}
      {(supportsCitations || (early && /^US\d+(?:A|B[12])$/.test(edition))) && (
        <Citations
          key={early ? 'pending' : 'ready'}
          doc={doc}
          pdf={pdf}
          show={show}
          index={index}
          setIndex={setIndex}
          guide={guide}
          setGuide={setGuide}
          revealText={() => {
            setGuide(true)
            setVisible((v = defaults) => (v.includes(0) ? v : [0, ...v]))
          }}
        />
      )}
      <main>
        {names.map((name, i) => {
          const Icon = icons[i]
          const shown = visible.includes(i)
          return (
            <Fragment key={name}>
              <div
                className="pane"
                aria-label={name}
                role="region"
                hidden={!shown}
                style={{ flex: widths[i] }}
              >
                <div className="mobile">
                  <Icon />
                  {name}
                </div>
                {i === 0 ? (
                  <FigureContext.Provider value={figureLinks}>
                    <ChemistryProvider pdf={pdf} index={index} doc={doc} open={openPage}>
                      <DocumentText doc={doc} tree={early?.tree ?? tree} early={early} index={index} />
                    </ChemistryProvider>
                  </FigureContext.Provider>
                ) : early && (i === 1 || !early.verifiedPdf) ? (
                  <div className="pendingPane" role="status">
                    <Icon aria-hidden="true" />
                    {i === 1 ? 'Preparing drawings…' : 'Checking PDF…'}
                  </div>
                ) : i === 1 ? (
                  doc && <Drawings doc={doc} figures={figures} request={request} />
                ) : (
                  <DocumentPages noticeRequest={noticeRequest} index={index} doc={doc} offer={early?.verifiedPdf} marks={marks} onReady={setPdf} />
                )}
              </div>
              {shown && visible.at(-1) !== i && (
                <div
                  role="separator"
                  title="Drag or use the arrow keys to resize the panes"
                  aria-orientation="vertical"
                  tabIndex={0}
                  aria-label={'Resize ' + name}
                  className="divider"
                  onKeyDown={(e) => {
                    if (e.key === 'ArrowLeft' || e.key === 'ArrowRight')
                      shift(i, e.key === 'ArrowLeft' ? -2 : 2, widths)
                  }}
                  onPointerDown={(e) => {
                    const target = e.currentTarget
                    target.setPointerCapture(e.pointerId)
                    const start = e.clientX
                    const scale =
                      visible.reduce((sum, k) => sum + widths[k], 0) /
                      target.parentElement!.clientWidth
                    target.onpointermove = (event) =>
                      shift(i, (event.clientX - start) * scale, widths)
                    target.onlostpointercapture = () => {
                      target.onpointermove = null
                    }
                  }}
                />
              )}
            </Fragment>
          )
        })}
      </main>
    </ColumnProvider>
    </ReaderLink.Provider>
    </NumeralProvider>
  )
}

function ClearPersonalizations() {
  const [message, setMessage] = useState('')
  function clear() {
    if (!window.confirm('Remove all custom citation names and personal figure labels in this browser? Your preferences and access will stay unchanged.')) return
    try {
      for (const key of Object.keys(localStorage)) {
        if (key.startsWith('citationName.v1.') || key.startsWith('figureLabels:')) localStorage.removeItem(key)
      }
      setMessage('Custom citation names and personal figure labels cleared.')
    } catch {
      setMessage('Could not clear all personalizations. Check browser storage settings.')
    }
  }
  return (
    <>
      <button className="clearPersonal" title="Remove custom citation names and personal figure labels from this browser" onClick={clear}>
        Clear saved personalizations
      </button>
      {message && <p role="status">{message}</p>}
    </>
  )
}

function App() {
  const [available, setAvailable] = useState(false)
  const [storageWarning, setStorageWarning] = useState(false)
  const [sessionMessage, setSessionMessage] = useState('Starting private session…')
  const [unrestricted, setUnrestricted] = useState(false)
  const [indexed, setIndexed] = useState(false)
  const [hosted, setHosted] = useState<boolean>()
  const [saved, setSaved] = useState<string[]>([])
  const [info, showInfo] = useState<InfoSection>()
  const [githubReports, setGithubReports] = useState(false)
  const [automatic, setAutomatic] = useState(false)
  const [wo, setWo] = useState(false)
  const [european, setEuropean] = useState(false)
  const combined = wo && !european
  const [offline, setOffline] = useState(true)
  const numberTip = combined
    ? 'Open a US grant or application, an EP publication with kind A1, A2 or B1, or a WO publication by number or Google Patents URL'
    : wo ? 'Enter an EP or WO publication number or its Google Patents URL'
    : european ? offline ? 'Enter a saved European publication number or its Google Patents URL'
      : 'Enter an EP publication number with kind A1, A2 or B1, or its Google Patents URL'
    : 'Enter a US patent number, publication number or Google Patents URL'
  const numberExample = combined ? 'US, EP or WO number or Google Patents URL'
    : wo ? 'EP or WO publication number or URL'
    : european ? 'European publication, e.g. EP 3 267 333 A1'
    : 'US patent number, publication or Google Patents URL'
  const [doc, setDoc] = useState<Manifest>()
  const [tree, setTree] = useState<DocumentTree>()
  const [error, setError] = useState<Issue>()
  const warning = useMemo(() => (doc ? documentIssue(doc, tree) : undefined), [doc, tree])
  const [early, setEarly] = useState<EarlyText>()
  const [workspaceKey, setWorkspaceKey] = useState(0)
  const restore = useRef<ReturnType<typeof readingPosition>>(undefined)
  useLayoutEffect(() => {
    const pos = restore.current
    restore.current = undefined
    if (!pos) return
    const pane = document.querySelector<HTMLElement>('.scroll.reading')
    const item = document.getElementById(pos.id)
    if (pane?.clientWidth && item && pane.contains(item) && pos.text &&
        item.textContent?.endsWith(pos.text)) {
      const box = item.getBoundingClientRect()
      pane.scrollTop += box.top - pane.getBoundingClientRect().top + pos.fraction * box.height
    }
  }, [doc])
  const [busy, setBusy] = useState(false)
  const [waiting, setWaiting] = useState(false)
  const [retryOpen, setRetryOpen] = useState<{ identifier: string; mode: string }>()
  useEffect(() => {
    if (!busy) {
      setWaiting(false)
      return
    }
    const timer = window.setTimeout(() => setWaiting(true), 2000)
    return () => window.clearTimeout(timer)
  }, [busy])
  const [filing, setFiling] = useState<string>()
  const [query, setQuery] = useState('')
  const search = useRef<HTMLInputElement>(null)
  useEffect(() => {
    if (available && location.hash === '#search') {
      history.replaceState(null, '', location.pathname + location.search)
      search.current?.focus()
    }
  }, [available])
  const pending = useRef<AbortController | null>(null)
  const previousRandom = useRef('')
  const candidates = useMemo(() => {
    if (hosted) return testEditions.filter((id) => id !== doc?.edition)
    if (offline || european) return saved.filter((id) => id !== doc?.edition)
    const cached = new Set(saved)
    const fresh = testEditions.filter((id) => !cached.has(id))
    return fresh.length ? fresh : testEditions.filter((id) => id !== doc?.edition)
  }, [hosted, offline, european, saved, doc?.edition])
  function openRandom() {
    if (busy || !candidates.length) return
    const choices =
      candidates.length > 1 ? candidates.filter((id) => id !== previousRandom.current) : candidates
    const identifier = european ? choices[Math.floor(Math.random() * choices.length)] : pickEdition(choices)
    previousRandom.current = identifier
    setQuery(identifier)
    void open(identifier)
  }
  async function open(identifier: string, mode = 'open', localInventory = hosted === false) {
    const serial = applicationSerial(identifier)
    if (serial && !european) {
      setFiling(serial)
      return
    }
    pending.current?.abort()
    const controller = (pending.current = new AbortController())
    setError(undefined)
    setRetryOpen(undefined)
    setEarly(undefined)
    setBusy(true)
    let shown: EarlyText | undefined
    try {
      const d = await openDocument(identifier, mode, controller.signal, (preview) => {
        if (!shown) setWorkspaceKey((key) => key + 1)
        shown = preview
        setEarly(preview)
      }, wo && doc?.edition.startsWith('EP') && identifier === doc.metadata?.related_wo
        ? doc.edition + '@' + doc.revision : undefined)
      if (controller.signal.aborted) return
      let t: DocumentTree | undefined
      if (shown && d.text?.sha256 === shown.preview.sha256) {
        t = shown.tree
      } else if (d.text) {
        try {
          const data = await read<DocumentTree>(d.text.href, undefined, controller.signal)
          if (data.schema !== 1 || data.edition !== d.edition) throw Error()
          t = data
        } catch (e) {
          if (!controller.signal.aborted)
            setError({
              doc: d,
              stage: 'Load normalized text',
              action: 'Open the edition and inspect the Text pane.',
              messages: ['The reader could not load matching text. Reopen the document to retry.'],
              expected: 'Show structured text for the selected edition.',
              details: [
                e instanceof RequestFailure
                  ? 'HTTP ' + e.status
                  : 'Text request, schema or edition check failed',
              ],
            })
        }
      }
      if (controller.signal.aborted) return
      if (shown && t && (privateMode || linkedEdition() !== d.edition || !location.hash.includes('?')))
        restore.current = readingPosition()
      if (!privateMode && linkedEdition() !== d.edition) {
        const path = '/#' + d.edition
        history.pushState(null, '', path)
      }
      if (!shown && d.revision !== doc?.revision) setWorkspaceKey((key) => key + 1)
      setDoc(d)
      setTree(t)
      setQuery('')
      if (privateMode) return
      document.title = 'CR · ' + (formattedNumber(d.edition) ?? d.edition)
      if (localInventory) setSaved((ids) => ids.includes(d.edition) ? ids : [...ids, d.edition])
    } catch (e) {
      if (!controller.signal.aborted) {
        if (shown) setWorkspaceKey((key) => key + 1)
        if (e instanceof RequestFailure && (e.status === 429 || e.status === 503))
          setRetryOpen({ identifier, mode })
        setError({
          requested:
            (e instanceof RequestFailure && e.foreignPublication) || safeIdentifier(identifier),
          foreignPublication: e instanceof RequestFailure ? e.foreignPublication : undefined,
          stage: 'Open document',
          action:
            'Submit the requested identifier using POST /v1/documents with mode ' + mode + '.',
          messages: [
            european && e instanceof RequestFailure && e.status === 404
              ? offline ? 'This publication is outside the saved EPO collection.' : 'This publication was unavailable. Check the number and kind code.'
              : e instanceof RequestFailure
              ? e.message
              : 'The reader could not open this document. Check that the local server is running.',
          ],
          expected:
            'Open the requested edition when available or explain why it cannot be retrieved.',
          details: [
            e instanceof RequestFailure
              ? 'HTTP ' + e.status + ' ' + e.detail
              : 'Local request failed',
          ],
        })
      }
    } finally {
      if (!controller.signal.aborted) {
        setBusy(false)
        setEarly(undefined)
      }
    }
  }
  useEffect(() => {
    if (privateMode) {
      void beginPrivate(() => {
        pending.current?.abort()
        setEarly(undefined)
        setAvailable(false)
        setBusy(false)
        setDoc(undefined)
        setTree(undefined)
        setQuery('')
        setError(undefined)
        setRetryOpen(undefined)
        setFiling(undefined)
        setSessionMessage(
          'Private session ended after 30 minutes without a request. Reload to start again.',
        )
        void endPrivate()
      }, (ep, enabled, catalog) => { setEuropean(ep); setWo(enabled); setIndexed(catalog) })
        .then((offline) => {
          setOffline(offline)
          setAvailable(true)
          receivePrivate(id => void open(id), () => setSessionMessage('Could not transfer this reference. Enter the number again.'))
        })
        .catch((error) => {
          rejectPrivate(error)
          setSessionMessage('Could not start a private session. Close unused private tabs and reload.')
        })
      return
    }
    // Retire only the old history keys, including malformed values. Older tabs
    // may still write them until refreshed, so repeat on each regular startup.
    try {
      localStorage.removeItem('privateLibrary')
      localStorage.removeItem('lastEdition')
    } catch {
      setStorageWarning(true)
    }
    const navigate = () => location.reload()
    window.addEventListener('popstate', navigate)
    read<{ filingIndex?: boolean; woEnabled?: boolean; europeanPreview?: boolean; reportDelivery?: string; automaticReports?: boolean; offline: boolean; editions: string[]; privateLibrary?: boolean; unrestricted?: boolean }>('/v1/library')
      .then(({ filingIndex, woEnabled, europeanPreview, offline, editions, privateLibrary, unrestricted, automaticReports, reportDelivery }) => {
        setWo(woEnabled === true)
        setEuropean(europeanPreview === true)
        setGithubReports(reportDelivery === 'github')
        setAutomatic(!offline && automaticReports === true)
        setIndexed(filingIndex === true)
        setHosted(!!privateLibrary)
        setUnrestricted(unrestricted === true)
        if (!privateLibrary) setSaved(editions)
        setOffline(offline)
        setAvailable(true)
        if (pending.current) return
        const requested = applicationSerial(location.hash.slice(1)) ?? linkedEdition() ?? /^#(US(?:[1-9]\d{0,7}|[12]\d{10})|WO\d{10})$/.exec(location.hash)?.[1]
        if (requested) void open(requested, 'open', !privateLibrary)
        else if (woEnabled && /^#(EP|WO)/i.test(location.hash)) {
          setError({ stage: 'Reader link', messages: ['Invalid publication link. Include the publication kind.'], action: 'Open a reader link.', expected: 'An EP or WO edition with kind code.', details: [] })
        } else if (/^#US/i.test(location.hash)) {
          setError({ stage: 'Reader link', messages: ['Invalid US edition in this link.'], action: 'Open a reader link.', expected: 'A US edition with kind code.', details: [] })
        }
      })
      .catch(() =>
        setError({
          stage: 'Reader startup',
          messages: ['The reader could not start. Check the server and reload.'],
          action: 'Load the reader and inspect GET /v1/library.',
          expected: 'Load reader availability and cache mode.',
          details: [],
        }),
      )
    return () => window.removeEventListener('popstate', navigate)
  }, [])
  return (
    <WoEnabled.Provider value={wo}><Offline.Provider value={offline}>
      <header className={privateMode ? 'privateHeader' : undefined}>
        <a
          className="brand"
          href={privateMode ? '/?private=1' : '/#home'}
          aria-label="Cited References home"
          title={privateMode ? 'Start a new private session' : 'Return to the reader home screen'}
        >
          <BookOpen />
          <div>Cited References<small>a better patent reader</small></div>
        </a>
        <form
          onSubmit={(e) => {
            e.preventDefault()
            if (query.trim()) void open(query)
          }}
        >
          <input
            ref={search}
            aria-label="Patent number or URL"
            title={numberTip + (!european ? ' · US application serials such as 18/680,514 show available publications' : '') + ' · Enter here · Shift + Enter in a new window · ⌘ / Ctrl + Enter in a new tab'}
            autoComplete="off"
            spellCheck={false}
            disabled={!available}
            placeholder={numberExample}
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            required
          />
          <button title={applicationSerial(query) ? "Choose a publication for this US application" : "Open the requested document"} disabled={busy || !available}>
            Open <ArrowRight />
          </button>
          <OpenReferences
            query={query}
            clear={() => setQuery('')}
            available={available}
            openHere={available && !doc && !early && !busy && !error ? open : undefined}
          />
          {!privateMode && available && (!hosted || !offline) && (
            <button
              type="button"
              className="randomOpen"
              aria-label="Random"
              title={
                offline || european
                  ? 'Open another random saved document'
                  : 'Open a random US grant or published application (50/50). Applications favor the newest sample.'
              }
              disabled={busy || !candidates.length}
              onClick={openRandom}
            >
              <Shuffle aria-hidden="true" />
              <span>Random</span>
            </button>
          )}
        </form>
        {!privateMode && hosted === false && (
          <label className="picker library">
            <FolderOpen />
            {european ? wo ? 'Library' : 'EP library' : 'Cache'}
            <select title={combined ? 'Open a saved US, EP or WO publication without contacting its source' : wo ? 'Open a cached EP or WO publication' : european ? 'Open a saved European publication' : 'Open a locally cached document'}
                aria-label={european ? wo ? 'Saved EP and WO publications' : 'Saved European publications' : 'Cache'} value="" onChange={(e) => open(e.target.value, 'cached')}>
              <option value="" disabled>
                {european ? 'Choose a publication' : 'Cached documents'}
              </option>
              {saved.map((id) => (
                <option key={id} value={id}>{european ? formattedNumber(id) : id}</option>
              ))}
            </select>
          </label>
        )}
        {privateMode ? (
          <button
            className="privateToggle"
            title="End this session and return to the regular reader"
            onClick={() => {
              pending.current?.abort()
              void endPrivate()
              location.replace('/')
            }}
          >
            <LockKeyhole /> End private session
          </button>
        ) : (
          <button
            className="privateToggle"
            title="Read in memory without saving documents or automatically copying selections"
            disabled={busy}
            onClick={() => location.replace('/?private=1')}
          >
            <LockKeyhole /> Private
          </button>
        )}
        {!privateMode && hosted && <ForgetBrowser unrestricted={unrestricted} />}
        <Appearance />
      </header>
      {available && filing && <ApplicationLookup key={filing} indexed={indexed} serial={filing} local={hosted === false} offline={offline} doc={doc}
        close={() => { setFiling(undefined); search.current?.focus() }} open={id => void open(id)} />}
      {storageWarning && <p role="alert">Browser storage unavailable. Previous reading history could not be cleared.</p>}
      {busy && !early && (
        <div role="status" className="openingStatus">
          {waiting ? 'Still opening the document. Processing may be queued…' : 'Opening document…'}
        </div>
      )}
      {error && <IssueBanner issue={error} retry={retryOpen && !busy ? () => open(retryOpen.identifier, retryOpen.mode) : undefined} dismiss={() => setError(undefined)} />}
      {!early && warning && doc && (
        <IssueBanner issue={warning} retry={!busy && (!european || !offline) ? () => open(doc.edition, 'retry') : undefined} />
      )}
      {early || doc ? (
        <OpenFamily.Provider value={busy ? null : id => void open(id)}>
          <Workspace key={workspaceKey} early={early} doc={early ? undefined : doc} tree={early ? undefined : tree} />
        </OpenFamily.Provider>
      ) : (
        !busy && (
          <div className="empty">
            <PanelLeft size={40} />
            <h1>{privateMode ? 'Private session' : 'Open a patent'}</h1>
            {privateMode ? (
              available ? (
                <>
                  <p>
                    This tab keeps one document in memory and skips shared cache writes. Browser admission and usage limits still apply on hosted sites. Select text freely. Use Copy or a keyboard shortcut to put it on the clipboard.
                  </p>
                  <p>
                    {offline
                      ? combined ? 'Offline · Open a saved US, EP or WO publication in memory.' : european ? 'Offline · Enter a saved EP edition.' : 'Offline · Enter a cached US edition to read it without updating cache usage.'
                      : combined ? 'Private · US requests go to Google Patents and the USPTO, EP requests to the EPO and WO requests to Google Patents.' : wo ? 'Private · The EPO receives EP requests and Google Patents receives WO requests. Transfer usage is recorded without identifiers.' : european ? 'Private · The EPO receives the requested number. Only aggregate transfer usage is saved.'
                      : 'Online · Google Patents and the USPTO receive retrieval requests.'}
                  </p>
                  <p>
                    Ends when you close or reload this tab, or after 30 minutes without a document
                    request.
                  </p>
                </>
              ) : (
                sessionMessage
              )
            ) : (
              <>
                {combined ? <>
                  <p>Enter a US patent, publication or application serial (e.g. 18/680,514), an EP publication with A1, A2 or B1, or a WO number such as WO 2020/012442.</p>
                  <p>{offline
                    ? hosted ? 'Enter a previously saved publication. Online retrieval is disabled.'
                      : 'Choose a saved publication from Cache. Online retrieval is disabled.'
                    : <>Uncached requests go to Google Patents and the USPTO for US documents, the EPO for EP and Google Patents for WO.
                      {!hosted && ' Regular opens are saved locally.'}</>}</p>
                </> : offline
                  ? european ? <>European publications · Offline preview
                    <p>Select a saved record from the EP library above. Some records contain only bibliographic details.</p>
                  </> : 'Enter a cached US edition. Online retrieval is disabled.'
                  : wo ? <>European and international publications
                    <p>Enter an EP number with A1, A2 or B1, or a WO number such as WO 2020/012442.</p>
                    <p>Uncached EP requests go to the EPO and WO requests go to Google Patents. Regular opens are saved locally.</p>
                  </> : european ? <>European publications · Live EPO retrieval
                    <p>Include A1, A2 or B1. The European Patent Office receives uncached publication numbers. Regular opens save documents locally.</p>
                  </> : 'Enter a US grant number, publication number or Google Patents URL above.'}
                <p>The reader keeps no personal reading history. Your browser may remember document URLs, citation names and figure labels.</p>
                {hosted && (
                  <p>
                    This browser is remembered for 90 days after each visit. Regular reads can leave documents and last-open dates in a shared cache.
                    {!offline && ' Source providers receive requested publication numbers.'}
                    {' '}Use Private to skip shared cache writes.
                  </p>
                )}
                {automatic && (
                  <p className="reportDisclosure">
                    Technical errors may be reported automatically{githubReports ? ' to a private GitHub issue tracker' : ''}, including the affected publication number.
                    Use <strong>Private mode</strong> to disable automatic reporting.{' '}
                    <button title="Read about automatic reports and Private mode" onClick={() => showInfo('Privacy')}>Learn more</button>
                  </p>
                )}
                <ClearPersonalizations />
              </>
            )}
          </div>
        )
      )}
      {info && <ReaderInfo wo={wo} european={european} offline={offline} section={info} close={() => showInfo(undefined)} />}
      <ReaderFooter showInfo={showInfo} edition={privateMode || busy || error || early ? undefined : doc?.edition} />
    </Offline.Provider></WoEnabled.Provider>
  )
}
createRoot(document.getElementById('root')!).render(<App />)
