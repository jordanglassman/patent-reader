import { FileText, ArrowRight } from 'lucide-react'
import type { GrantNotice } from './citations.mjs'

export function GrantNotices({
  notices,
  open,
}: {
  notices?: GrantNotice[]
  open: (page: number) => void
}) {
  if (!notices?.length) return null
  return (
    <aside className="grantNotices" aria-label="Notices in the issued patent PDF">
      {notices.map(({ kind, page }) => {
        const label = kind === 'correction' ? 'Certificate of Correction' : 'Disclaimer'
        return (
          <button
            type="button"
            key={page}
            onClick={() => open(page)}
            title={'Open the original ' + label + ' on PDF page ' + page + ' in full-page view'}
          >
            <FileText size={16} aria-hidden="true" />
            <strong>{label}</strong>
            <span>PDF page {page}</span>
            <ArrowRight size={14} aria-hidden="true" />
          </button>
        )
      })}
      <span>Review the original notice alongside the patent text.</span>
    </aside>
  )
}
