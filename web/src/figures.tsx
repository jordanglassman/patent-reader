import { privateMode } from './private'
import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'
import { read, type Manifest, type Sheet } from './model'
import { reviewedFigures } from './figureLabels'

type Box = [number, number, number, number]
type Detection = { label: string; box: Box | null }
type Result = { pdfSha256: string; page: number; figures: Detection[] }
function valid({ label, box }: Detection) {
  if (typeof label !== 'string' || !/^\d{1,3}[A-Z]?$/.test(label)) return false
  return box === null || validBox(box)
}
export function validBox(box: Box) {
  return (
    Array.isArray(box) &&
    box.length === 4 &&
    box.every((v) => Number.isFinite(v) && v >= 0) &&
    box[2] > 0 &&
    box[3] > 0 &&
    box[0] + box[2] <= 1 &&
    box[1] + box[3] <= 1
  )
}

export type Cover = { page: number; box: Box }
export function useCover(doc: Manifest) {
  const [cover, setCover] = useState<Cover | null>()
  useEffect(() => {
    const pdf = doc.pdf,
      sheets = doc.drawings?.sheets
    if (doc.edition.startsWith('EP') || !pdf || !sheets?.length) {
      setCover(null)
      return
    }
    const controller = new AbortController()
    const timeout = window.setTimeout(() => controller.abort(), 5000)
    let current = true
    read<{ pdfSha256: string; match: Cover | null }>(
      pdf.href.replace(/\/pdf$/, '/representative'),
      undefined,
      controller.signal,
    )
      .then(({ pdfSha256, match }) => {
        if (!current) return
        setCover(
          pdfSha256 === pdf.sha256 &&
            match &&
            validBox(match.box) &&
            sheets.some((s) => s.page === match.page)
            ? match
            : null,
        )
      })
      .catch(() => {
        if (current) setCover(null)
      })
      .finally(() => window.clearTimeout(timeout))
    return () => {
      current = false
      controller.abort()
      window.clearTimeout(timeout)
    }
  }, [doc])
  return cover
}

// The cover identifies artwork. A shared sheet needs a unique spatial match
// before we can assign that artwork to a particular printed figure number.
export function coverTarget(entries: Target[], cover: Cover | null) {
  if (!cover) return
  const candidates = entries.filter((e) => e.page === cover.page)
  if (candidates.length === 1) return candidates[0]
  const [x, y, w, h] = cover.box
  const matches = candidates.filter((e) => {
    if (!e.box) return false
    const [a, b, c, d] = e.box
    const overlap =
      Math.max(0, Math.min(x + w, a + c) - Math.max(x, a)) *
      Math.max(0, Math.min(y + h, b + d) - Math.max(y, b))
    return overlap > 0.8 * w * h
  })
  if (matches.length === 1) return matches[0]
}

function personalLabels(key: string) {
  if (privateMode) return []
  try {
    return (localStorage.getItem(key) ?? '').split(' ').filter((v) => /^[a-z0-9.-]{1,12}$/i.test(v))
  } catch {
    return []
  }
}
const empty: Sheet[] = []
export function useFigures(doc?: Manifest) {
  const sheets = doc?.drawings?.sheets ?? empty
  const keyFor = (s: Sheet) => 'figureLabels:' + doc?.revision + ':' + s.page
  const defaults = useMemo(() => sheets.map((s) => personalLabels(keyFor(s))), [sheets, doc?.revision])
  const [edited, setPersonal] = useState<string[][]>()
  const personal = edited ?? defaults
  useEffect(() => {
    if (privateMode || !doc) return
    function sync(event: StorageEvent) {
      if (event.key === null || event.key.startsWith('figureLabels:' + doc?.revision + ':'))
        setPersonal(sheets.map((sheet) => personalLabels(keyFor(sheet))))
    }
    window.addEventListener('storage', sync)
    return () => window.removeEventListener('storage', sync)
  }, [doc?.revision, sheets])
  function save(index: number, values: string[]) {
    if (!privateMode) {
      if (values.length) localStorage.setItem(keyFor(sheets[index]), values.join(' '))
      else localStorage.removeItem(keyFor(sheets[index]))
    }
    setPersonal(personal.map((v, i) => (i === index ? values : v)))
  }
  const reviewed = useMemo(
    () => sheets.map((s) => reviewedFigures(doc?.pdf?.sha256, s.page)),
    [sheets, doc?.pdf],
  )
  const [found, setFound] = useState<Record<number, Detection[]>>({})
  const [complete, setComplete] = useState(false)
  useEffect(() => {
    const pdf = doc?.pdf
    if (!pdf) return
    const { href, sha256 } = pdf
    const controller = new AbortController()
    async function scan() {
      for (const [i, s] of sheets.entries()) {
        if (controller.signal.aborted) return
        if (reviewed[i].length === 1) continue
        try {
          const result = await read<Result>(
            href.replace(/\/pdf$/, '/figures/' + s.page),
            undefined,
            controller.signal,
          )
          if (
            result.pdfSha256 !== sha256 ||
            result.page !== s.page ||
            !Array.isArray(result.figures) ||
            !result.figures.every(valid)
          )
            continue
          if (!controller.signal.aborted && result.figures.length)
            setFound((prev) => ({ ...prev, [i]: result.figures }))
        } catch {
          /* Sheet navigation remains available without local recognition. */
        }
      }
      if (!controller.signal.aborted) setComplete(true)
    }
    void scan()
    return () => controller.abort()
  }, [doc?.pdf, sheets, reviewed])
  const entries = useMemo(
    () =>
      sheets.flatMap((s, i) => {
        const detected = found[i] ?? []
        const known = reviewed[i].length ? reviewed[i] : personal[i]
        const names = known.length ? known : detected.map((d) => d.label)
        const exact =
          names.length === detected.length &&
          new Set(names.map((name) => name.toUpperCase())).size === names.length &&
          names.every((name) => detected.some((d) => d.label === name.toUpperCase()))
        const ordinal = s.printed?.[0] ?? i + 1
        const prefix = reviewed[i].length
          ? 'Fig. '
          : personal[i].length
            ? 'My Fig. '
            : 'Detected Fig. '
        return (names.length ? names : ['']).map((fig, j) => ({
          id: i + '-' + j,
          i,
          j,
          fig: fig.toUpperCase(),
          automatic: !known.length && !!fig,
          number: fig || String(ordinal),
          title: fig ? prefix + fig : 'Sheet ' + ordinal,
          standalone: doc?.edition.startsWith('EP'),
          page: s.page,
          box:
            exact && names.length > 1
              ? detected.find((d) => d.label === fig.toUpperCase())?.box
              : null,
        }))
      }),
    [sheets, found, reviewed, personal, doc?.edition],
  )
  const links = useMemo(() => {
    const targets = new Map<string, (typeof entries)[number] | null>()
    // Personal and verified names take precedence even if several sheets
    // produced the same OCR reading. Never break a tie by sheet order.
    const known = new Set(entries.filter((e) => !e.automatic).map((e) => e.fig))
    for (const item of entries) {
      if (!item.fig || (item.automatic && (!complete || known.has(item.fig)))) continue
      targets.set(item.fig, targets.has(item.fig) ? null : item)
    }
    return targets
  }, [entries, complete])
  return { entries, links, reviewed, personal, save, scanning: !!doc?.pdf && !complete }
}
export type Figures = ReturnType<typeof useFigures>
export type Target = Figures['entries'][number]
export const FigureContext = createContext<{
  links: Figures['links']
  jump: (item: Target) => void
} | null>(null)

export function FigureJump({ name, children }: { name: string; children: ReactNode }) {
  const context = useContext(FigureContext)
  const item = context?.links.get(name.toUpperCase())
  return (
    <span
      {...(item && context
        ? {
            role: 'link',
            tabIndex: 0,
            className: 'figureJump',
            title: 'Show ' + item.title + (item.standalone ? ' on drawing sheet ' : ' on PDF page ') + item.page,
            onClick: (e: React.MouseEvent) => {
              if (!e.detail || window.getSelection()?.isCollapsed) context.jump(item)
            },
            onKeyDown: (e: React.KeyboardEvent) => {
              if (e.key === 'Enter') context.jump(item)
            },
          }
        : {})}
    >
      {children}
    </span>
  )
}
