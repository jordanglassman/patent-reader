import { privateMode } from './private'
import { useEffect, useState } from 'react'
import { Copy, ExternalLink } from 'lucide-react'

function formattedNumber(edition: string) {
  const publication = /^US(\d{4})(\d{6,7})(A\d)$/.exec(edition)
  if (publication) return 'US ' + publication[1] + '/' + publication[2] + ' ' + publication[3]
  const grant = /^US(\d{1,8})(A|B[12])$/.exec(edition)
  if (grant) return 'US ' + grant[1].replace(/\B(?=(\d{3})+(?!\d))/g, ',') + ' ' + grant[2]
}

export function EditionTools({ edition }: { edition: string }) {
  const formatted = formattedNumber(edition)
  const [copied, setCopied] = useState('')
  const [manual, setManual] = useState('')
  useEffect(() => {
    if (!copied) return
    const timer = setTimeout(() => setCopied(''), 2000)
    return () => clearTimeout(timer)
  }, [copied])

  async function copy(value: string) {
    setCopied('')
    setManual('')
    try {
      await navigator.clipboard.writeText(value)
      setCopied(value)
    } catch {
      setManual(value)
    }
  }

  return (
    <div className="editionTools">
      <strong>{edition}</strong>
      <button title={'Copy ' + edition} aria-label={'Copy ' + edition} onClick={() => copy(edition)}>
        <Copy size={14} /> Copy
      </button>
      {formatted && (
        <button
          title={'Copy ' + formatted}
          aria-label={'Copy ' + formatted}
          onClick={() => copy(formatted)}
        >
          <Copy size={14} /> Formatted
        </button>
      )}
      {!privateMode && <a
        href={'https://patents.google.com/patent/' + encodeURIComponent(edition) + '/en'}
        target="_blank"
        rel="noreferrer"
      >
        Google Patents <ExternalLink size={14} />
      </a>}
      {copied && <span role="status">Copied {copied}</span>}
      {manual && (
        <div role="alert">
          Clipboard blocked. Press ⌘C or Ctrl+C.
          <input
            aria-label="Number to copy"
            readOnly
            autoFocus
            value={manual}
            onFocus={(e) => e.target.select()}
            onKeyDown={(e) => {
              if (e.key === 'Escape') setManual('')
            }}
          />
          <button onClick={() => setManual('')}>Dismiss</button>
        </div>
      )}
    </div>
  )
}
