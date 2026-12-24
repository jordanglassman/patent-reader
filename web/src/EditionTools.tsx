import { privateMode } from './private'
import { ReaderLink } from './readerLink'
import { useContext, useEffect, useState } from 'react'
import { Copy, ExternalLink, Share2 } from 'lucide-react'

export function formattedNumber(edition: string) {
  const wo = /^WO(\d{4})(\d{6})(A[12])?$/.exec(edition)
  if (wo) return 'WO ' + wo[1] + '/' + wo[2] + (wo[3] ? ' ' + wo[3] : '')
  const european = /^EP(\d)(\d{3})(\d{3})(A[12]|B1)$/.exec(edition)
  if (european) return 'EP ' + european.slice(1).join(' ')
  const publication = /^US(\d{4})(\d{6,7})(A\d)$/.exec(edition)
  if (publication) return 'US ' + publication[1] + '/' + publication[2] + ' ' + publication[3]
  const grant = /^US(\d{1,8})(A|B[12])$/.exec(edition)
  if (grant) return 'US ' + grant[1].replace(/\B(?=(\d{3})+(?!\d))/g, ',') + ' ' + grant[2]
}

export function EditionTools({ edition, pending }: { edition: string; pending?: boolean }) {
  const link = useContext(ReaderLink)
  const formatted = formattedNumber(edition) ?? edition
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
      <div className="editionNumber">
        {pending ? <span className="pendingNumber" title={edition}>{formatted}</span>
          : <strong title={edition}>{formatted}</strong>}
        <button
          disabled={pending}
          title={pending ? 'Copy the edition number after verification' : 'Copy ' + formatted}
          aria-label={'Copy ' + formatted}
          onClick={() => copy(formatted)}
        >
          <Copy aria-hidden="true" />
        </button>
      </div>
      {!privateMode && !edition.startsWith('EP') && (
        <a
          title="Open this edition in Google Patents in a new tab"
          href={'https://patents.google.com/patent/' + encodeURIComponent(edition) + '/en'}
          target="_blank"
          rel="noreferrer"
        >
          Google Patents <ExternalLink size={14} />
        </a>
      )}
      {!privateMode && (
        <button disabled={!link} title={link ? 'Copy link to this view' : 'Share this view after verification'}
          onClick={() => link && copy(link.url())}>
          <Share2 /> Share
        </button>
      )}
      {copied && (
        <span role="status">{copied.includes('://') ? 'Link copied' : 'Copied ' + copied}</span>
      )}
      {manual && (
        <div role="alert">
          Clipboard blocked. Press ⌘C or Ctrl+C.
          <input
            title="Press Ctrl+C or ⌘C to copy the selection"
            aria-label={manual.includes('://') ? 'Link to copy' : 'Number to copy'}
            readOnly
            autoFocus
            value={manual}
            onFocus={(e) => e.target.select()}
            onKeyDown={(e) => {
              if (e.key === 'Escape') setManual('')
            }}
          />
          <button title="Close the manual copy field" onClick={() => setManual('')}>Dismiss</button>
        </div>
      )}
    </div>
  )
}
