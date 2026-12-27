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
      {notices.flatMap(({ kind, page: start, endPage = start }) => {
        const label = {
          correction: 'Certificate of Correction',
          disclaimer: 'Disclaimer',
          post_grant_review: 'Post-Grant Review Certificate',
        }[kind]
        const count = endPage - start + 1
        return Array.from({ length: count }, (_, i) => {
          const page = start + i
          return (
            <button
              type="button"
              key={page}
              onClick={() => open(page)}
              title={'Open the original ' + label + ' on PDF page ' + page + ' in full-page view'}
            >
              <FileText size={16} aria-hidden="true" />
              <strong>
                {label}
                {count > 1 && ` · ${i + 1} of ${count}`}
              </strong>
              <span>PDF page {page}</span>
              <ArrowRight size={14} aria-hidden="true" />
            </button>
          )
        })
      })}
      <span>Review the original notice alongside the patent text.</span>
    </aside>
  )
}
