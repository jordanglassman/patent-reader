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

// Normalize the two supported 300 dpi US scan wrappers to the same grid.
// Retain only reduced grayscale pages for one bounded search window.
type Raster = { w: number; h: number; data: Float32Array; fine: Uint8Array }
const previews = new WeakMap<PDFDocumentProxy, Map<number, Raster>>()
function ink(source: CanvasImageSource, w: number, h: number): Raster {
  const canvas = document.createElement('canvas')
  canvas.width = w
  canvas.height = h
  const ctx = canvas.getContext('2d')!
  ctx.fillStyle = 'white'
  ctx.fillRect(0, 0, w, h)
  ctx.imageSmoothingQuality = 'high'
  ctx.drawImage(source, 0, 0, w, h)
  const rgba = ctx.getImageData(0, 0, w, h).data
  const data = new Float32Array(w * h)
  for (let i = 0; i < data.length; i++) data[i] = 1 - rgba[4 * i] / 255
  canvas.width = w * 2
  canvas.height = h * 2
  ctx.fillStyle = 'white'
  ctx.fillRect(0, 0, w * 2, h * 2)
  ctx.imageSmoothingQuality = 'high'
  ctx.drawImage(source, 0, 0, w * 2, h * 2)
  const detail = ctx.getImageData(0, 0, w * 2, h * 2).data
  const fine = new Uint8Array(w * h * 4)
  for (let i = 0; i < fine.length; i++) fine[i] = detail[i * 4] < 229 ? 1 : 0
  return { w, h, data, fine }
}

async function preview(pdf: PDFDocumentProxy, n: number, signal: AbortSignal) {
  let cache = previews.get(pdf)
  if (!cache) previews.set(pdf, (cache = new Map()))
  const saved = cache.get(n)
  if (saved) return saved
  const page = await pdf.getPage(n)
  signal.throwIfAborted()
  const raw = page.getViewport({ scale: 1 })
  if (page.rotate || ![792, 3300].includes(raw.height)) return
  const viewport = page.getViewport({ scale: 1650 / raw.height })
  if (viewport.width < 1270 || viewport.width > 1282) return
  const canvas = document.createElement('canvas')
  canvas.width = Math.ceil(viewport.width)
  canvas.height = 1650
  await page.render({ canvas, viewport }).promise
  signal.throwIfAborted()
  const result = ink(canvas, Math.round(viewport.width / 4), 413)
  canvas.width = 0
  if (cache.size >= 17) cache.delete(cache.keys().next().value!)
  cache.set(n, result)
  return result
}

// White gutters can separate independent diagrams on different printed
// pages. Never treat the last diagram alone as the start of the group.
function pieces(image: HTMLImageElement) {
  const w = Math.round(image.naturalWidth / 8),
    h = Math.round(image.naturalHeight / 8)
  if (Math.min(w, h) < 8 || w > 320 || h > 512) return []
  const { data, fine } = ink(image, w, h)
  const bands: Raster[] = []
  let start = -1,
    end = -1
  for (let y = 0; y <= h; y++) {
    let weight = 0
    for (let x = 0; x < w && y < h; x++) weight += data[y * w + x]
    if (weight > 0.18) {
      if (start < 0) start = y
      end = y
    }
    if (start < 0 || (y < h && (h < 115 || y - end < 8))) continue
    let left = w,
      right = 0
    for (let i = start * w; i < (end + 1) * w; i++)
      if (data[i] > 0.035) {
        left = Math.min(left, i % w)
        right = Math.max(right, i % w)
      }
    const width = right - left + 1,
      height = end - start + 1
    if (width >= 8 && height >= 7) {
      const band = new Float32Array(width * height)
      for (let j = 0; j < height; j++) {
        const k = (start + j) * w + left
        band.set(data.subarray(k, k + width), j * width)
      }
      const pixels = new Uint8Array(width * height * 4)
      for (let j = 0; j < height * 2; j++) {
        const k = (start * 2 + j) * 2 * w + left * 2
        pixels.set(fine.subarray(k, k + width * 2), j * width * 2)
      }
      bands.push({ w: width, h: height, data: band, fine: pixels })
    }
    start = -1
  }
  return bands
}

type Hit = { page: number; x: number; y: number; score: number }
// Correlation alone can prefer a related molecule with a slightly better
// subpixel offset. Check for missing AND extra strokes at twice the resolution.
function agreement(part: Raster, sheet: Raster, x: number, y: number) {
  const w = 2 * part.w,
    h = 2 * part.h,
    stride = 2 * sheet.w
  const a = part.fine,
    b = sheet.fine
  let best = 0
  for (let dy = -1; dy <= 1; dy++)
    for (let dx = -1; dx <= 1; dx++) {
      const start = (y * 2 + dy) * stride + x * 2 + dx
      let ink = 0,
        miss = 0
      for (let j = 1; j < h - 1; j++)
        for (let i = 1; i < w - 1; i++) {
          const u = j * w + i,
            v = start + j * stride + i
          const av = a[u],
            bv = b[v]
          ink += av + bv
          if (av === bv) continue
          const p = av ? b : a,
            k = av ? v : u,
            d = av ? stride : w
          if (!(
            p[k - 1] ||
            p[k + 1] ||
            p[k - d] ||
            p[k + d] ||
            p[k - 1 - d] ||
            p[k + 1 - d] ||
            p[k - 1 + d] ||
            p[k + 1 + d]
          ))
            miss++
        }
      if (ink) best = Math.max(best, 1 - miss / ink)
    }
  return best
}

function template(part: Raster) {
  const { w, h, data } = part
  const mean = data.reduce((s, v) => s + v, 0) / data.length
  const centered = data.map((v) => v - mean)
  const norm = centered.reduce((s, v) => s + v * v, 0)
  // Sample distributed strokes first. Dense text is rejected by the
  // subsequent full normalized correlation, including all white space.
  const strokes: number[] = []
  const white: number[] = []
  for (let i = 0; i < data.length; i++)
    if (data[i] > mean + 0.065) strokes.push(i)
    else if (data[i] < mean) white.push(i)
  if (norm < 0.08 || strokes.length < 12 || !white.length) return
  return (sheet: Raster, page: number) => {
    const stride = sheet.w
    const sample = (list: number[], count: number) =>
      Int32Array.from({ length: count }, (_, k) => {
        const i = list[Math.floor(((k + 0.5) * list.length) / count)]
        return Math.floor(i / w) * stride + (i % w)
      })
    const dark = sample(strokes, 48),
      background = sample(white, 48)
    const pixels = sheet.data
    // Shortlist offsets by foreground/background contrast before the more
    // expensive full comparison. Bound work even on dense printed pages.
    const candidates = new Float32Array(16)
    const offsets = new Int32Array(16)
    let weakest = 0
    for (let y = 0; y <= sheet.h - h; y++)
      for (let x = 0; x <= stride - w; x++) {
        const start = y * stride + x
        let contrast = 0
        for (let k = 0; k < 12; k++)
          contrast += pixels[start + dark[k]] - pixels[start + background[k]]
        if (contrast < 0.34) continue
        for (let k = 12; k < 48; k++)
          contrast += pixels[start + dark[k]] - pixels[start + background[k]]
        if (contrast <= candidates[weakest]) continue
        candidates[weakest] = contrast
        offsets[weakest] = start
        for (let k = 0; k < candidates.length; k++)
          if (candidates[k] < candidates[weakest]) weakest = k
      }
    const hits: Hit[] = []
    for (const start of offsets) {
      const x = start % stride,
        y = Math.floor(start / stride)
      let total = 0,
        squares = 0,
        dot = 0,
        i = 0
      for (let row = 0; row < h; row++) {
        const k = start + row * stride
        for (let col = 0; col < w; col++) {
          const v = pixels[k + col]
          total += v
          squares += v * v
          dot += v * centered[i++]
        }
      }
      const variance = squares - (total * total) / data.length
      if (variance < 0.08) continue
      const score = dot / Math.sqrt(variance * norm)
      if (score < 0.43) continue
      const nearby = hits.find(
        (v) => Math.abs(v.x - x) < 6 && Math.abs(v.y - y) < 6,
      )
      if (nearby) {
        if (score > nearby.score) Object.assign(nearby, { x, y, score })
      } else hits.push({ page, x, y, score })
    }
    return hits
      .sort((a, b) => b.score - a.score)
      .slice(0, 10)
      .map((hit) => ({ ...hit, score: agreement(part, sheet, hit.x, hit.y) }))
      .filter((hit) => hit.score > 0.89)
  }
}

// Compare alternative starts, not just the single strongest fragment.
// Require supporting fragments in printed order on the same or next page.
function choose(parts: Raster[], matches: Hit[][]) {
  const starts = new Map<number, number>()
  for (const start of matches[0]) {
    let paths = [{ ...start, total: start.score }]
    for (let i = 1; i < matches.length; i++) {
      const next = []
      for (const hit of matches[i]) {
        if (hit.page > start.page + 1) continue
        let best = 0
        for (const prev of paths) {
          if (
            hit.page === prev.page + 1 ||
            (hit.page === prev.page && hit.y >= prev.y + parts[i - 1].h - 2)
          )
            best = Math.max(best, prev.total)
        }
        if (best) next.push({ ...hit, total: best + hit.score })
      }
      paths = next
    }
    for (const path of paths)
      starts.set(
        start.page,
        Math.max(starts.get(start.page) ?? 0, path.total / parts.length),
      )
  }
  const ranked = [...starts].sort((a, b) => b[1] - a[1])
  if (
    ranked.length &&
    ranked[0][1] >= 0.975 &&
    ranked[0][1] - (ranked[1]?.[1] ?? 0) > 0.007
  )
    return ranked[0][0]
}

export async function possiblePage(
  pdf: PDFDocumentProxy,
  image: HTMLImageElement,
  first: number,
  last: number,
  signal: AbortSignal,
) {
  if (first < 1 || last > pdf.numPages || last < first || last - first > 16)
    return
  const parts = pieces(image)
  if (!parts.length || parts.length > 10) return
  const templates = parts.map(template)
  const matches: Hit[][] = parts.map(() => [])
  for (let n = first; n <= last; n++) {
    signal.throwIfAborted()
    const sheet = await preview(pdf, n, signal)
    if (!sheet) return
    if (n > first && (n - first) % 3 === 0)
      await new Promise((resolve) => setTimeout(resolve, 0))
    signal.throwIfAborted()
    for (const [i, match] of templates.entries()) {
      if (!match) return
      matches[i].push(...match(sheet, n))
    }
  }
  return choose(parts, matches)
}
