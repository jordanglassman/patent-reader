import { createContext, useContext, useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { Link2, Unlink2 } from 'lucide-react'
import type { Index } from './reader'

type Column = Index['columns'][number]
type Control = { current?: number; jump: (target: Column) => void }
type Pair = { text?: Control; pdf?: Control }
const ColumnLink = createContext<{
  linked: boolean
  pair: Pair
  toggle: () => void
} | null>(null)

export function useLinkedPanes() {
  const sync = useContext(ColumnLink)
  return sync?.linked ? sync.pair : undefined
}

export function ColumnProvider({
  bothVisible,
  reveal,
  children,
}: {
  bothVisible: boolean
  reveal: () => void
  children: ReactNode
}) {
  const [linked, setLinked] = useState(false)
  const pair = useRef<Pair>({})
  useLayoutEffect(() => {
    if (!bothVisible) setLinked(false)
  }, [bothVisible])
  function toggle() {
    if (!linked) reveal()
    setLinked(!linked)
  }
  return (
    <ColumnLink.Provider value={{ linked, pair: pair.current, toggle }}>
      {children}
    </ColumnLink.Provider>
  )
}

export function LinkColumns({ index }: { index: Index }) {
  const sync = useContext(ColumnLink)
  if (!sync || !index.columns.length) return null
  const { linked, pair, toggle } = sync
  return (
    <button
      type="button"
      className="linkColumns"
      aria-pressed={linked}
      title={
        linked
          ? 'Unlink scrolling and column navigation in Text and PDF'
          : 'Sync scrolling and column navigation in both panes. The PDF wheel follows printed lines instead of zooming'
      }
      onClick={() => {
        toggle()
        if (linked) return
        const text = index.columns.find((c) => c.col === pair.text?.current)
        const pdf = index.columns.find((c) => c.col === pair.pdf?.current)
        if (text) pair.pdf?.jump(text)
        else if (pdf) pair.text?.jump(pdf)
      }}
    >
      {linked ? <Link2 /> : <Unlink2 />} Link columns
    </button>
  )
}

export function useColumnJump(
  pane: keyof Pair,
  current: number | undefined,
  jump: Control['jump'],
) {
  const sync = useContext(ColumnLink)
  const pair = sync?.pair
  useLayoutEffect(() => {
    if (!pair) return
    pair[pane] = { current, jump }
    return () => {
      delete pair[pane]
    }
  }, [pair, pane, current, jump])
  return (target: Column) => {
    jump(target)
    if (sync?.linked) pair?.[pane === 'text' ? 'pdf' : 'text']?.jump(target)
  }
}
