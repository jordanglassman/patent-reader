import {
  createContext,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from 'react'
import { ZoomIn } from 'lucide-react'
import { ChemicalViewer } from './ChemicalViewer'
import { read, type Manifest } from './model'
import { sessionHeaders } from './private'

type Entry = {
  token: string
  width: number
  height: number
  page: number | null
  locate?: boolean
  excerpt?: boolean
  excerptEnd?: number
}
type Result = {
  split?: boolean
  candidate?: boolean
  correction?: number
  fromPdf?: boolean
  entry?: Entry
  src?: string
  pending?: boolean
}
type Item = { path: string; update: (state: Result) => void }

// One visible asset at a time. Drop queued items on scroll, without cancelling
// an already charged transfer. Never give the browser an upstream address.
class Queue {
  private controller = new AbortController()
  private items = new Map<Element, Item>()
  private pending = new Set<Element>()
  private finished = new Map<string, Result>()
  private index?: Promise<Record<string, Entry>>
  private running = false
  private stopped = false
  private observer = new IntersectionObserver((entries) => {
    for (const row of entries) {
      if (row.isIntersecting && this.items.has(row.target)) this.pending.add(row.target)
      else this.pending.delete(row.target)
    }
    void this.run()
  })

  constructor(readonly base: string) {}

  watch(el: Element, item: Item) {
    this.items.set(el, item)
    this.observer.observe(el)
    return () => {
      this.observer.unobserve(el)
      this.items.delete(el)
      this.pending.delete(el)
    }
  }

  private async run() {
    if (this.running) return
    this.running = true
    const signal = this.controller.signal
    try {
      if (!this.pending.size) return
      // A large structure loading above a symbol can move it out of view
      // before its transfer starts. Page navigation needs only the index.
      this.index ??= read<Record<string, Entry>>(this.base + 'index', undefined, signal).then(entries => {
        if (!signal.aborted) {
          for (const { path, update } of this.items.values()) {
            const entry = entries[path]
            if (entry?.page && entry.token.startsWith('CUSTOM-CHARACTER-'))
              update({ entry, pending: true })
          }
        }
        return entries
      })
      const index = await this.index
      while (this.pending.size && !signal.aborted) {
        const visible = Array.from(this.pending)
        const el = visible.find((node) => node.closest('#claims-body')) ?? visible[0]
        this.pending.delete(el)
        const item = this.items.get(el)
        if (!item) continue
        const { path, update } = item
        let result = this.finished.get(path)
        if (!result) {
          const entry = index[path]
          result = { entry }
          if (!this.stopped && entry && /^(EMI-C|CUSTOM-CHARACTER-)\d{5}$/.test(entry.token)) {
            update({ entry, pending: true })
            const url = this.base + entry.token
            try {
              const response = await fetch(url, {
                method: 'POST',
                headers: sessionHeaders(url),
                signal,
                redirect: 'error',
              })
              if ([401, 403, 410, 429, 503].includes(response.status)) this.stopped = true
              if (response.ok && response.headers.get('content-type') === 'image/png') {
                const blob = await response.blob()
                if (signal.aborted) return
                result.src = URL.createObjectURL(blob)
              }
            } catch {
              this.stopped = true
            }
          }
          // A provider denial stops upstream transfers. The PDF is already local.
          if (
            !result.src &&
            (entry?.locate || (entry?.excerpt && entry.page)) &&
            /^EMI-C\d{5}$/.test(entry.token) &&
            !signal.aborted
          ) {
            update({ entry, pending: true })
            const url = this.base + entry.token + '/pdf'
            try {
              const response = await fetch(url, {
                headers: sessionHeaders(url),
                signal,
                redirect: 'error',
              })
              if (response.ok && response.headers.get('content-type') === 'image/png') {
                const blob = await response.blob()
                if (signal.aborted) return
                const page = Number(response.headers.get('X-Chemistry-Candidate-Page'))
                if (entry.locate && Number.isSafeInteger(page) && page > 0) {
                  const next = response.headers.get('X-Chemistry-Continuation-Page')
                  const end = Number(next)
                  if (next === null || end === page || end === page + 1) {
                    result.entry = { ...entry, page, excerptEnd: next === null ? page : end }
                    result.candidate = true
                    result.split = next !== null
                  }
                  const correction = Number(response.headers.get('X-Chemistry-Correction-Page'))
                  if (Number.isSafeInteger(correction) && correction > page)
                    result.correction = correction
                }
                if (result.candidate || entry.excerpt) {
                  result.src = URL.createObjectURL(blob)
                  result.fromPdf = true
                }
              }
            } catch {
              // Retain the reviewed page link and explicit omission.
            }
          }
          this.finished.set(path, result)
        }
        if (this.items.get(el) === item) update(result)
      }
    } catch {
      this.stopped = true
      this.observer.disconnect()
      this.pending.clear()
    } finally {
      this.running = false
    }
  }

  dispose() {
    this.controller.abort()
    this.observer.disconnect()
    this.pending.clear()
    for (const result of this.finished.values()) if (result.src) URL.revokeObjectURL(result.src)
  }
}

const Context = createContext<{
  queue?: Queue
  open: (page: number) => void
} | null>(null)

export function ChemistryProvider({
  doc,
  open,
  children,
}: {
  doc?: Manifest
  open: (page: number) => void
  children: ReactNode
}) {
  const href = doc?.text?.version?.startsWith('google-html-4:') ? doc.text.href : undefined
  const queue = useMemo(
    () =>
      href && /^\/v1\/(private\/)?documents\/US\d+[AB]\d?\/[a-f0-9]{64}\/text$/.test(href)
        ? new Queue(href.slice(0, -4) + 'chemistry/')
        : undefined,
    [href],
  )
  useEffect(() => () => queue?.dispose(), [queue])
  const value = useMemo(() => ({ queue, open }), [queue, open])
  return <Context.Provider value={value}>{children}</Context.Provider>
}

export function ChemicalImage({ path, symbol }: { path: string; symbol: boolean }) {
  const ctx = useContext(Context)
  const queue = ctx?.queue
  const ref = useRef<HTMLSpanElement>(null)
  const [expanded, expand] = useState(false)
  const [state, update] = useState<Result>({})
  useEffect(() => {
    expand(false)
    update({})
    if (ref.current) return queue?.watch(ref.current, { path, update })
  }, [path, queue])
  const label = symbol ? 'Chemical symbol' : 'Chemical structure'
  const page = state.entry?.page
  const direct = symbol && page && !state.candidate
  const enlarge = state.src && !direct
  const correction = state.correction
  const end = state.entry?.excerptEnd
  const pages = end && page && end > page ? page + '–' + end : page
  const nextPage = state.split && page && end && end > page ? end : undefined
  const message = state.pending
    ? direct ? 'Chemical symbol · PDF p. ' + page : 'Loading ' + label.toLowerCase() + '…'
    : label + ' unavailable' + (page ? '' : ' · Check PDF')
  const content =
    state.src && state.entry ? (
      <img
        src={state.src}
        alt={
          state.candidate
            ? 'Possible structure · verify in PDF'
            : state.fromPdf
              ? label + ' from PDF'
              : label
        }
        onError={() => update(state.candidate ? {} : { entry: state.entry })}
        style={symbol ? { height: '1em' } : { width: (state.entry.width * 96) / 300 + 'px' }}
      />
    ) : (
      <span role="img" className="missingStructure" data-label={message} aria-label={message} />
    )
  return (
    <span ref={ref} className={symbol ? 'chemical symbol' : 'chemical structure'} data-kind={label}>
      {expanded && state.src && ctx && (
        <ChemicalViewer src={state.src} label={label} candidate={state.candidate}
          page={page} open={ctx.open} dismiss={() => expand(false)} />
      )}
      {(state.src || page) && ctx ? (
        <button
          type="button"
          data-enlarge={enlarge ? '' : undefined}
          aria-haspopup={enlarge ? 'dialog' : undefined}
          title={enlarge
            ? 'Enlarge ' + label.toLowerCase() + (page
              ? (state.candidate ? ' · Possible match · verify on PDF page ' : ' · View on PDF page ') + page
              : '')
            : 'Open the original ' + label.toLowerCase() + ' on PDF page ' + page}
          aria-label={enlarge
            ? (state.candidate ? 'Possible match · ' : '') + 'Enlarge ' + label.toLowerCase()
            : label + ' · Open PDF page ' + page}
          data-page={page}
          onClick={() => enlarge ? expand(true) : page && ctx.open(page)}
        >
          {content}
          {state.fromPdf && (
            <span
              className="chemicalSource"
              aria-hidden="true"
              data-label={
                (state.candidate ? 'Possible match · verify in PDF · ' : 'PDF · ') +
                (state.split && pages === page
                  ? 'both columns · p. '
                  : pages === page
                    ? 'p. '
                    : 'pp. ') +
                pages
              }
            />
          )}
        </button>
      ) : (
        content
      )}
      {direct && state.src && ctx && (
        <button type="button" className="symbolZoom" data-enlarge="" aria-haspopup="dialog"
          title="Enlarge chemical symbol" aria-label="Enlarge chemical symbol"
          onClick={() => expand(true)}>
          <ZoomIn size={15} aria-hidden="true" />
        </button>
      )}
      {nextPage && ctx && (
        <button
          type="button"
          className="chemicalSource chemicalContinuation"
          data-label={'View continuation on p. ' + nextPage}
          title={'Open the continuation of this possible structure on PDF page ' + nextPage}
          aria-label={'Open structure continuation on PDF page ' + nextPage}
          onClick={() => ctx.open(nextPage)}
        />
      )}
      {correction && ctx && (
        <button
          type="button"
          className="chemicalSource"
          data-label={'As issued · Check correction on p. ' + correction}
          title={
            'Open the Certificate of Correction on PDF page ' + correction + ' to check for changes'
          }
          aria-label={'As issued · Open Certificate of Correction on PDF page ' + correction}
          onClick={() => ctx.open(correction)}
        />
      )}
    </span>
  )
}
