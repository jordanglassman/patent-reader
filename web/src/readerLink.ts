import { createContext } from 'react'
import { privateMode } from './private'

const panes = ['text', 'drawings', 'pdf']
export function linkedEdition() {
  return /^#(US\d{1,11}(?:A[19]?|B[12]))(?:\?|$)/.exec(location.hash)?.[1]
}

// Only serialize known reader positions. Never copy query strings, access tokens,
// personal labels, or arbitrary fragments into a shared URL.
export function readerLink(edition: string) {
  const params = new URLSearchParams(location.hash.split('?')[1])
  const view = params.get('view')?.split(',')
  const visible = panes.flatMap((name, i) => (view?.includes(name) ? [i] : []))
  function number(key: string) {
    const value = params.get(key) ?? ''
    return /^[1-9]\d{0,5}$/.test(value) ? Number(value) : undefined
  }
  const page = number('page')
  const drawing = number('drawing')
  const figure = params.get('figure')?.toUpperCase() ?? ''
  const text = params.get('text') ?? ''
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
  function url() {
    const fields = new URLSearchParams()
    if (shown.includes(2) && position.page) fields.set('page', String(position.page))
    if (shown.includes(1) && position.drawing) fields.set('drawing', String(position.drawing))
    if (shown.includes(1) && position.drawing && position.figure)
      fields.set('figure', position.figure)
    if (shown.includes(1) && position.drawing && position.wholeSheet) fields.set('sheet', 'full')
    if (shown.includes(0) && position.text) fields.set('text', position.text)
    const layout = shown.map((i) => panes[i]).join(',')
    if (layout && layout !== 'text,drawings') fields.set('view', layout)
    return (
      location.origin +
      '/#' +
      edition +
      (fields.size ? '?' + fields.toString().replaceAll('%2C', ',') : '')
    )
  }
  function update(change: Partial<typeof initial>, layout = shown) {
    if (privateMode || linkedEdition() !== edition) return
    Object.assign(position, change)
    shown = layout
    const next = url()
    if (location.href !== next) history.replaceState(null, '', next)
  }
  return { initial, visible, update, url }
}

export const ReaderLink = createContext<ReturnType<typeof readerLink> | null>(null)
