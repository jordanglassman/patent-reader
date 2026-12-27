import { createContext } from 'react'
import { privateMode } from './private'
import { parse } from './folio/citations.mjs'

export function pinpoint(value: string) {
  const [a, b] = parse(value)
  const start = a.col + ':' + a.line
  if (a.col !== b.col) return start + '-' + b.col + ':' + b.line
  return a.line === b.line ? start : start + '-' + b.line
}

const panes = ['text', 'drawings', 'pdf']
export function linkedEdition() {
  return /^#(US\d{1,11}(?:A[19]?|B[12])|EP\d{7}(?:A[12]|B1)|WO\d{10}A[12])(?:\?|$)/.exec(location.hash)?.[1]
}

// Only serialize known reader positions. Never copy query strings, access tokens,
// personal labels, or arbitrary fragments into a shared URL.
export function readerLink(edition: string, noSheets = false) {
  const params = new URLSearchParams(location.hash.split('?').slice(1).join('?'))
  const view = params.get('view')?.split(',')
  const visible = panes.flatMap((name, i) => (view?.includes(name) ? [i] : []))
  function number(key: string) {
    const value = params.get(key) ?? ''
    return /^[1-9]\d{0,5}$/.test(value) ? Number(value) : undefined
  }
  const citations = params.getAll('cite')
  const raw = citations[0] ?? ''
  let requested = ''
  if (citations.length === 1 && /^\d{1,6}:\d{1,6}(?:-(?:\d{1,6}:)?\d{1,6})?$/.test(raw)) {
    try {
      requested = pinpoint(raw)
    } catch {
      // Invalid order or zero coordinates. Never echo arbitrary fragment data.
    }
  }
  const invalidCitation = citations.length > 0 && !requested
  const page = requested ? undefined : number('page')
  const drawing = number('drawing')
  const figure = params.get('figure')?.toUpperCase() ?? ''
  const text = requested ? '' : (params.get('text') ?? '')
  const initial = {
    page,
    drawing,
    wholeSheet: !!drawing && !figure && params.get('sheet') === 'full',
    figure: drawing && /^\d{1,3}[A-Z]?$/.test(figure) ? figure : '',
    text: /^(?:abstract|claims|description|claim|paragraph|block)(?:-\d{1,6})?$/.test(text)
      ? text
      : '',
  }
  const position = { ...initial }
  let shown = visible
  let active = ''
  let pinnedTop: number | undefined
  function url(citation = shown.includes(0) ? active : '') {
    const fields = new URLSearchParams()
    if (citation) fields.set('cite', citation)
    else if (shown.includes(2) && position.page) fields.set('page', String(position.page))
    if (shown.includes(1) && position.drawing) fields.set('drawing', String(position.drawing))
    if (shown.includes(1) && position.drawing && position.figure)
      fields.set('figure', position.figure)
    if (shown.includes(1) && position.drawing && position.wholeSheet) fields.set('sheet', 'full')
    if (!citation && shown.includes(0) && position.text) fields.set('text', position.text)
    const layout = (citation && !shown.includes(0) ? [0, ...shown] : shown)
      .map((i) => panes[i])
      .join(',')
    if (layout && (noSheets || layout !== 'text,drawings')) fields.set('view', layout)
    return (
      location.origin +
      '/#' +
      edition +
      (fields.size ? '?' + fields.toString().replaceAll('%2C', ',').replaceAll('%3A', ':') : '')
    )
  }
  function update(change: Partial<typeof initial>, layout = shown) {
    if (privateMode || linkedEdition() !== edition) return
    const previousPage = position.page
    Object.assign(position, change)
    shown = layout
    if (!shown.includes(0) || (change.page && shown.includes(2) && change.page !== previousPage))
      active = ''
    const next = url(pending || active)
    if (location.href !== next) history.replaceState(null, '', next)
  }
  // Keep an incoming coordinate across pane initialization, but don't offer
  // it through Share until Folio has resolved the complete range.
  let pending = requested
  function pin(citation: string, top?: number) {
    pending = ''
    active = citation
    pinnedTop = top
    update({})
  }
  function moveText(text: string, top?: number) {
    if (top === undefined || top !== pinnedTop) active = ''
    if (top === undefined) pending = ''
    update({ text })
  }
  return {
    initial,
    visible,
    update,
    url,
    requested,
    invalidCitation,
    pin,
    moveText,
    pending: () => pending,
  }
}

export const ReaderLink = createContext<ReturnType<typeof readerLink> | null>(null)
