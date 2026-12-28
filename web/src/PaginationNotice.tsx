import type { PageGap } from './model'

export function PaginationNotice({ gap, open }: { gap: PageGap; open: (page: number) => void }) {
  const { beforePage, afterPage, beforePrinted, afterPrinted } = gap
  const pages = [[beforePage, beforePrinted], [afterPage, afterPrinted]]
  return (
    <aside className="paginationNotice" aria-label="PDF page numbering">
      <span>
        <strong>Printed pages jump from {beforePrinted} to {afterPrinted}.</strong>{' '}
        We can’t verify whether any content is missing.
      </span>
      {pages.map(([page, printed]) => (
        <button
          type="button"
          key={page}
          title={`Open PDF page ${page} to inspect printed page ${printed} in full-page view`}
          onClick={() => open(page)}
        >
          PDF page {page} · printed {printed}
        </button>
      ))}
    </aside>
  )
}
