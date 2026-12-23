import { createContext, useContext, useEffect, useState, type ReactNode } from 'react'
import { read, type Sheet, type Manifest } from './model'
import { validBox } from './figures'

const Numerals = createContext<{ active: string; select: (value: string) => void }>({
  active: '',
  select: () => {},
})

export function NumeralProvider({ reveal, children }: { reveal: () => void; children: ReactNode }) {
  const [active, setActive] = useState('')
  function select(value: string) {
    if (value && value !== active) reveal()
    setActive(value === active ? '' : value)
  }
  useEffect(() => {
    if (!active) return
    function escape(e: KeyboardEvent) {
      if (e.key === 'Escape' && !e.defaultPrevented && !document.querySelector('dialog[open]')) setActive('')
    }
    window.addEventListener('keydown', escape)
    return () => window.removeEventListener('keydown', escape)
  }, [active])
  return <Numerals.Provider value={{ active, select }}>{children}</Numerals.Provider>
}

export function Numeral({ value, children }: { value: string; children: ReactNode }) {
  const { active, select } = useContext(Numerals)
  const pressed = active === value
  return (
    <span
      className="numeral"
      role="button"
      tabIndex={0}
      aria-pressed={pressed}
      title={
        pressed
          ? 'Clear highlights for ' + value
          : 'Highlight reference ' + value + ' in the text and look for it in drawings'
      }
      onClick={(e) => {
        if (!e.detail || window.getSelection()?.isCollapsed) select(value)
      }}
      onKeyDown={(e) => {
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault()
          if (!e.repeat) select(value)
        }
      }}
    >
      {children}
    </span>
  )
}

type Hit = { label: string; box: [number, number, number, number] }
type Result = { pdfSha256: string; page: number; numerals: Hit[] }
type Matches = Record<number, Hit[] | null>

export function useNumeralMatches(doc: Manifest, sheets: Sheet[], index: number) {
  const { active, select } = useContext(Numerals)
  const [pages, setPages] = useState<Matches>({})
  const pdf = doc.pdf
  // Keep the click in memory. Only fetch sheet-level detections, never the selected label.
  const scanning = !!active
  useEffect(() => {
    if (!scanning || !pdf) return
    const controller = new AbortController()
    const { signal } = controller
    const { href, sha256 } = pdf
    async function scan() {
      for (const sheet of [sheets[index], ...sheets.filter((_, i) => i !== index)]) {
        if (signal.aborted) return
        const page = sheet.page
        if (pages[page]) continue
        let hits: Hit[] | null = null
        try {
          const data = await read<Result>(
            href.replace(/\/pdf$/, '/figures/' + page + '?numerals=true'),
            undefined,
            signal,
          )
          if (
            data.pdfSha256 === sha256 &&
            data.page === page &&
            Array.isArray(data.numerals) &&
            data.numerals.every(
              (hit) =>
                typeof hit.label === 'string' && /^\d{1,5}[a-z]?$/i.test(hit.label) && validBox(hit.box),
            )
          )
            hits = data.numerals
        } catch {
          /* A failed scan is distinct from no match. */
        }
        if (signal.aborted) return
        setPages((prev) => ({ ...prev, [page]: hits }))
      }
    }
    void scan()
    return () => controller.abort()
  }, [scanning, pdf, sheets, index])
  const matches = sheets.map((s) => pages[s.page]?.filter((hit) => hit.label === active) ?? [])
  const found = matches.flat().length
  const pending = pdf && sheets.some((s) => pages[s.page] === undefined)
  const incomplete = !pdf || sheets.some((s) => pages[s.page] === null)
  const next = matches.findIndex((_, offset) => matches[(index + offset + 1) % sheets.length].length > 0)
  return {
    active,
    clear: () => select(''),
    hits: matches[index],
    found,
    pending,
    incomplete,
    target: next < 0 ? -1 : (index + next + 1) % sheets.length,
  }
}
