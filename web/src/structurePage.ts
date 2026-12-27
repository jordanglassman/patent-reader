import type { PDFDocumentProxy } from 'pdfjs-dist/legacy/build/pdf.mjs'
import type { Index } from './folio/reader'

// Repeated formulae can be identical. Restrict the search to the surrounding
// printed text in this document, never the first match in the whole file.
export function pageWindow(el: HTMLElement, index: Index) {
  let offset = 0
  for (const { node, end } of index.nodes) {
    if (!node.isConnected) return
    if (el.compareDocumentPosition(node) & Node.DOCUMENT_POSITION_FOLLOWING)
      break
    offset = end
  }
  let first = 0
  for (const r of index.map.ranges) {
    if (r.end <= offset) first = r.page
    if (r.start >= offset) {
      if (first && r.page >= first && r.page - first <= 16)
        return { first, last: r.page }
      break
    }
  }
}

function ink(source: CanvasImageSource, width: number, height: number) {
  const canvas = document.createElement('canvas')
  canvas.width = width
  canvas.height = height
  const ctx = canvas.getContext('2d')!
  ctx.fillStyle = 'white'
  ctx.fillRect(0, 0, width, height)
  ctx.imageSmoothingQuality = 'high'
  ctx.drawImage(source, 0, 0, width, height)
  const data = ctx.getImageData(0, 0, width, height).data
  return Float32Array.from(
    { length: width * height },
    (_, i) => 1 - data[i * 4] / 255,
  )
}

// Zero-mean normalized cross correlation on reduced grayscale previews.
// Sample the strongest strokes, then score promising windows in full.
function score(
  sheet: Float32Array,
  w: number,
  h: number,
  pattern: Float32Array,
  pw: number,
  ph: number,
) {
  const mean = pattern.reduce((a, b) => a + b, 0) / pattern.length
  const centered = pattern.map((v) => v - mean)
  const norm = centered.reduce((s, v) => s + v * v, 0)
  if (norm < 0.1) return 0
  const pos = (i: number) => Math.floor(i / pw) * w + (i % pw)
  const strokes = Array.from(pattern.keys())
    .sort((a, b) => pattern[b] - pattern[a])
    .slice(0, 32)
    .map(pos)
  let best = 0
  for (let y = 0; y <= h - ph; y++)
    for (let x = 0; x <= w - pw; x++) {
      const start = y * w + x
      let strength = 0
      for (const i of strokes) strength += sheet[start + i]
      if (strength < strokes.length * 0.055) continue
      let sum = 0,
        squares = 0,
        dot = 0,
        i = 0
      for (let row = 0; row < ph; row++) {
        const k = start + row * w
        for (let col = 0; col < pw; col++) {
          const v = sheet[k + col]
          sum += v
          squares += v * v
          dot += v * centered[i++]
        }
      }
      const variance = squares - (sum * sum) / pattern.length
      if (variance > 0.1)
        best = Math.max(best, dot / Math.sqrt(variance * norm))
    }
  return best
}

export async function possiblePage(
  pdf: PDFDocumentProxy,
  image: HTMLImageElement,
  first: number,
  last: number,
  signal: AbortSignal,
) {
  const pw = Math.round(image.naturalWidth / 12),
    ph = Math.round(image.naturalHeight / 12)
  if (Math.min(pw, ph) < 8 || pw * ph > 12500) return
  const pattern = ink(image, pw, ph)
  const results = []
  for (let n = first; n <= last; n++) {
    signal.throwIfAborted()
    const page = await pdf.getPage(n)
    // The same 300 dpi scan may be wrapped in pixels or PDF points.
    const raw = page.getViewport({ scale: 1 })
    if (page.rotate || ![792, 3300].includes(raw.height)) return
    const viewport = page.getViewport({ scale: 792 / raw.height })
    if (viewport.width < 610 || viewport.width > 616) return
    const canvas = document.createElement('canvas')
    canvas.width = Math.ceil(viewport.width)
    canvas.height = Math.ceil(viewport.height)
    await page.render({ canvas, viewport }).promise
    signal.throwIfAborted()
    const w = Math.round((viewport.width * 25) / 72),
      h = Math.round((viewport.height * 25) / 72)
    results.push({
      page: n,
      score: score(ink(canvas, w, h), w, h, pattern, pw, ph),
    })
  }
  results.sort((a, b) => b.score - a.score)
  if (
    results[0]?.score >= 0.56 &&
    results[0].score - (results[1]?.score ?? 0) > 0.09
  )
    return results[0].page
}
