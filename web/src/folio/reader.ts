import { checkElectronic, verifyScan } from './scan'
import { sessionHeaders } from '../private'
import { navigable } from './citations.mjs'
import type { PDFDocumentProxy } from 'pdfjs-dist/legacy/build/pdf.mjs'
import type { Manifest } from '../model'
import { verifyMap, parse, type LineMap, type Line } from './citations.mjs'

export type Mark = { context?: boolean; column: number; page: number; left: string; top: string; width: string; height: string }
export type Index = {
  columns: { col: number; page: number; line: number; start: number; end: number; approximate: boolean; left: number; right: number; marks: Mark[] }[]
  readingRows: Index['columns']
  text: string
  map: LineMap
  mark: (line: Line) => Mark
  marks: (query: string) => Mark[]
  nodes: { node: Text; start: number; end: number }[]
}

// The same literal runs as folio.body_text. Never index toolbar text, printed
// paragraph labels added by the renderer, or hidden accessibility strings.
export function body() {
  let text = ''
  const nodes: Index['nodes'] = []
  for (const root of document.querySelectorAll('#description-body,#claims-body')) {
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT)
    for (let node = walker.nextNode() as Text | null; node; node = walker.nextNode() as Text | null) {
      if (node.parentElement?.closest('.reuse,.label') || !node.length) continue
      const start = text.length
      text += node.data
      nodes.push({ node, start, end: text.length })
    }
  }
  return { text, nodes }
}

async function sha(text: string) {
  const bytes = new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text)))
  return Array.from(bytes, (n) => n.toString(16).padStart(2, '0')).join('')
}

async function electronic(pdf: PDFDocumentProxy, text: string, signal: AbortSignal) {
  const pages: { width: number; height: number; items: unknown[] }[] = []
  for (let i = 1; i <= pdf.numPages; i++) {
    signal.throwIfAborted()
    const page = await pdf.getPage(i)
    const [x, y, right, top] = page.view
    const items = page.rotate
      ? []
      : (await page.getTextContent()).items.flatMap((t) =>
          'str' in t && t.str.trim()
            ? [{ str: t.str, x: t.transform[4] - x, y: t.transform[5] - y, w: t.width, h: t.height }]
            : [],
        )
    if (items.length) await checkElectronic(page)
    pages.push({ width: right - x, height: top - y, items })
  }
  signal.throwIfAborted()
  if (!pages.some((p) => p.items.length))
    throw Error('Folio could not verify the printed columns and lines in this scan. Check the PDF.')
  const map = await new Promise<LineMap>((resolve, reject) => {
    const worker = new Worker(new URL('./align.mjs', import.meta.url), { type: 'module' })
    signal.addEventListener(
      'abort',
      () => {
        worker.terminate()
        reject(signal.reason)
      },
      { once: true },
    )
    worker.onmessage = ({ data }) => {
      worker.terminate()
      if (data.error) reject(Error('Alignment failed.'))
      else resolve(data)
    }
    worker.onerror = () => {
      worker.terminate()
      reject(Error('Alignment failed.'))
    }
    worker.postMessage({ pages, text })
  })
  return { map, pages }
}

export async function loadIndex(
  doc: Manifest,
  pdf: PDFDocumentProxy,
  signal: AbortSignal,
): Promise<Index> {
  const { text, nodes } = body()
  if (!text.trim()) throw Error('Missing structured grant text.')
  const url = doc.pdf!.href.replace(/\/pdf$/, '/folio')
  const response = await fetch(url, { signal, headers:sessionHeaders(url), redirect:'error' })
  if (response.status === 503) throw Error('Column processing is busy. Reopen the edition shortly.')
  if (!response.ok) throw Error('Unable to load the column map.')
  let map: LineMap
  let pages: { width: number; height: number }[]
  if (response.status === 204) {
    ;({ map, pages } = await electronic(pdf, text, signal))
  } else {
    const data = await response.json()
    if (
      data.id !== doc.edition ||
      data.pdfSha256 !== doc.pdf?.sha256 ||
      data.textSha256 !== (await sha(text))
    )
      throw Error('The column map does not match this document.')
    map = data
    if (!map.headers?.length) throw Error('Missing printed column headers.')
    const pairs = new Map<number, number>()
    for (const { page, left, right } of map.headers) {
      if (
        !Number.isSafeInteger(page) ||
        page < 1 ||
        page > pdf.numPages ||
        pairs.has(page) ||
        !Number.isSafeInteger(left) ||
        left < 1 ||
        left % 2 !== 1 ||
        right !== left + 1
      )
        throw Error('Invalid printed column headers.')
      pairs.set(page, left)
    }
    // An optional notice may explain an unknown page, never replace a
    // mapped column or weaken the underlying citation checks.
    const last = Math.max(...pairs.keys())
    const notices = map.notices
    if (notices !== undefined && (!Array.isArray(notices) || notices.length > 4 ||
      notices.some((n, i) => {
        if (!n || !Number.isSafeInteger(n.page) || n.page <= last ||
            !['correction', 'disclaimer', 'post_grant_review'].includes(n.kind) ||
            !['header', 'reviewed'].includes(n.evidence)) return true
        const end = n.endPage === undefined ? n.page : n.endPage
        if (!Number.isSafeInteger(end) || end < n.page || end > pdf.numPages ||
            end - n.page >= 12 || (i > 0 && n.page <= (notices[i-1].endPage ?? notices[i-1].page)) ||
            (n.kind === 'disclaimer' && end !== n.page) ||
            (n.kind === 'post_grant_review' && end !== n.page + 1)) return true
        for (let p = n.page; p <= end; p++)
          if (!Array.isArray(map.unknownPages) || !map.unknownPages.includes(p)) return true
        return false
      }))) {
      delete map.notices
    }
    for (const line of map.lines) {
      const left = pairs.get(line.page)
      if (left === undefined || (line.col !== left && line.col !== left + 1))
        throw Error('A citation does not match the printed column headers.')
    }
    if ('scanCrop' in data) {
      if (data.width !== 2560 - 2 * data.scanCrop || data.height !== 3300)
        throw Error('Incorrect scan dimensions.')
      for (const page of pairs.keys()) {
        signal.throwIfAborted()
        await verifyScan(await pdf.getPage(page), data.scanCrop)
      }
    }
    pages = Array.from({ length: pdf.numPages }, () => ({ width: data.width, height: data.height }))
  }
  verifyMap(text, map, pages)
  if (!map.lines.some((l) => navigable(l))) throw Error('No reliable printed line matches.')
  function mark(l: Line) {
    const { width, height } = pages[l.page - 1]
    return {
      page: l.page,
      column: l.col,
      left: (l.x / width) * 100 + '%',
      top: ((height - l.y - l.h) / height) * 100 + '%',
      width: (l.w / width) * 100 + '%',
      height: (l.h / height) * 100 + '%',
    }
  }
  function marks(query: string) {
    const [a, b] = parse(query)
    return map.lines
      .filter(
        (l) =>
          navigable(l) &&
          (l.col > a.col || (l.col === a.col && l.line >= a.line)) &&
          (l.col < b.col || (l.col === b.col && l.line <= b.line)),
      )
      .map(mark)
  }
  // A column can start with an unmapped heading. Use its first supported row,
  // without pretending it is printed line one.
  const columns: Index['columns'] = []
  const rows = new Map(map.lines.filter(l => navigable(l)).map(l => [l.col + ':' + l.line, l]))
  const readingRows: Index['columns'] = []
  for (const span of map.ranges) {
    const line = rows.get(span.col + ':' + span.line)
    if (!line) continue
    // Measure the entire mapped column, including rows wider than its heading.
    const width = pages[line.page - 1].width
    const left = line.x / width, right = (line.x + line.w) / width
    const row = { ...span, left, right, approximate: line.status === 'approximate', marks: [mark(line)] }
    readingRows.push(row)
    const last = columns.at(-1)
    if (last && last.col === line.col) {
      last.left = Math.min(last.left, left)
      last.right = Math.max(last.right, right)
    } else {
      columns.push({ ...row })
    }
  }
  return { text, nodes, map, marks, mark, columns, readingRows }
}

export function offsets(index: Index, range: Range) {
  function offset(node: Node, pos: number) {
    const match = index.nodes.find((n) => n.node === node)
    if (match) return match.start + pos
    if (!(node instanceof Element) || !node.closest('#description-body,#claims-body')) return
    const r = document.createRange()
    r.setStart(node, pos)
    r.collapse(true)
    return index.nodes.find((n) => r.comparePoint(n.node, 0) >= 0)?.start ?? index.text.length
  }
  return [offset(range.startContainer, range.startOffset), offset(range.endContainer, range.endOffset)]
}

export function passage({ nodes }: Pick<Index, 'nodes'>, start: number, end: number) {
  const a = nodes.find((n) => n.end > start)!
  const b = nodes.find((n) => n.end >= end)!
  const range = document.createRange()
  range.setStart(a.node, start - a.start)
  range.setEnd(b.node, end - b.start)
  return range
}
