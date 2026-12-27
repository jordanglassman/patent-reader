import { Copy } from 'lucide-react'
import { createContext, useContext } from 'react'

export const ImageCopyNote = createContext('')
export type ReuseAction = (id: string, name: string) => void
export const ReuseContext = createContext<ReuseAction | null>(null)

export function Reuse({ id, name, compact = false }: { id: string; name: string; compact?: boolean }) {
  const note = useContext(ImageCopyNote)
  const perform = useContext(ReuseContext)
  return (
    <span className={compact ? 'reuse compact' : 'reuse'}>
      <button
        type="button"
        disabled={!perform}
        title={perform ? 'Copy ' + name + note : 'Copy ' + name + ' after verification'}
        aria-label={'Copy ' + name}
        onClick={() => perform?.(id, name)}
      >
        <Copy />
        {!compact && 'Copy'}
      </button>
    </span>
  )
}
