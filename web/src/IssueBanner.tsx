import { privateMode } from './private'
import { createContext, useContext, useState, useEffect, useRef } from 'react'
import { AlertCircle, Copy, X } from 'lucide-react'
import { report, type Issue } from './issues'

export const Offline = createContext(true)

function CopyReport({ text }: { text: string }) {
  const [state, setState] = useState<'ready' | 'copied' | 'manual'>('ready')
  const manual = useRef<HTMLTextAreaElement>(null)
  useEffect(() => {
    if (state === 'manual') manual.current?.select()
    if (state === 'copied') {
      const timer = setTimeout(() => setState('ready'), 3500)
      return () => clearTimeout(timer)
    }
  }, [state])
  async function copy() {
    try {
      await navigator.clipboard.writeText(text)
      setState('copied')
    } catch {
      setState('manual')
      manual.current?.select()
    }
  }
  return (
    <>
      <button className="copyReport" onClick={copy} aria-live="polite">
        <Copy />
        {state === 'copied' ? 'Copied for Codex' : 'Copy bug report'}
      </button>
      {state === 'manual' && (
        <label className="manualReport">
          Clipboard access was blocked. Copy the selected report with ⌘C or Ctrl+C.
          <textarea
            aria-label="Bug report"
            readOnly
            ref={manual}
            value={text}
            onFocus={(e) => e.target.select()}
          />
        </label>
      )}
    </>
  )
}

export function IssueBanner({
  issue,
  dismiss,
  retry,
}: {
  issue: Issue
  dismiss?: () => void
  retry?: () => void
}) {
  const offline = useContext(Offline)
  const text = report(issue, offline, privateMode)
  return (
    <div className="warning" role={dismiss ? 'alert' : 'status'}>
      <AlertCircle />
      <div className="explanation">
        {issue.messages.map((m) => (
          <div key={m}>{m}</div>
        ))}
      </div>
      {!privateMode && issue.pdfPage && issue.doc?.pdf && (
        <a href={issue.doc.pdf.href + '#page=' + issue.pdfPage} target="_blank" rel="noreferrer">
          Open PDF page {issue.pdfPage}
        </a>
      )}
      {!privateMode && issue.foreignPublication && (
        <a
          href={'https://patents.google.com/patent/' + encodeURIComponent(issue.foreignPublication) + '/en'}
          target="_blank"
          rel="noreferrer"
        >
          Open in Google Patents
        </a>
      )}
      <CopyReport key={text} text={text} />
      {retry && <button onClick={retry}>Retry</button>}
      {dismiss && (
        <button title="Dismiss" onClick={dismiss}>
          <X />
        </button>
      )}
    </div>
  )
}
