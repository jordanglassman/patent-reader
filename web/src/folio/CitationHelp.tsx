import { CircleAlert, Info } from 'lucide-react'

export function HelpButton({ id, label }: { id: string; label: string }) {
  return (
    <button
      type="button"
      className="citationInfo"
      aria-label={label}
      title={label}
      popoverTarget={id}
      onClick={(event) => {
        const rect = event.currentTarget.getBoundingClientRect()
        const help = document.getElementById(id)!
        help.style.top = rect.bottom + 6 + 'px'
        if (id === 'usageHelp')
          help.style.left = Math.max(12, Math.min(rect.left, innerWidth - 392)) + 'px'
      }}
    >
      <Info />
    </button>
  )
}

export function UsageHelp() {
  return (
    <div
      id="usageHelp"
      className="citationHelp"
      popover="auto"
      role="note"
      aria-label="Using citations"
    >
      <strong>Using citations</strong>
      <p>
        <b>Find a passage.</b> Enter one citation in Col. / line and press Enter. Try any of these
        formats.
      </p>
      <ul>
        <li>3:45–47</li>
        <li>col. 3, ll. 45–47</li>
        <li>col. 4, l. 12–col. 5, l. 7</li>
      </ul>
      <p>Press ⌘C or Ctrl+C to copy the selected passage.</p>
      <p>
        <b>Get a citation.</b> Select text in the description or claims to see its printed column
        and line numbers. Use <b>Copy citation</b> to copy the reference.
      </p>
      <p>
        <b>Share citation.</b> In a regular tab, copy a link to the full printed lines of a
        high-confidence match. The recipient’s reader checks the match again.
      </p>
      <p>
        <b>Approximate citations.</b> If the line number falls between two rows, Folio shows both.
        Copied references keep the ≈ symbol.
      </p>
    </div>
  )
}

export function MarginLegend({ hasGaps }: { hasGaps: boolean }) {
  return (
    <>
      <p>
        <b>Margin examples</b> · Numbers usually appear every five printed lines.
      </p>
      <div className="marginLegend">
        <span aria-hidden="true" data-column="1" data-line="50" />
        <div>Column 1, line 50. High-confidence match.</div>
        <span aria-hidden="true" className="newColumn" data-column="2" data-line="1" />
        <div>The first label in a new column has a shaded background.</div>
        <span aria-hidden="true" data-column="1" data-line="55" data-approximate="true" />
        <div>≈ means the text was found, but its line number may be one printed line higher or lower.</div>
        {hasGaps && (
          <>
            <div className="gapExample" aria-hidden="true">
              <CircleAlert />
            </div>
            <div>
              Amber bars mark gaps where the reader couldn’t verify the printed line numbers.
              Click a bar to check the original PDF. The dashed outline shows nearby text only.
            </div>
          </>
        )}
      </div>
    </>
  )
}
