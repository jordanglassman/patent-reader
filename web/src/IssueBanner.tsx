import { privateMode } from './private'
import { createContext, useContext, useState, useEffect, useRef } from 'react'
import { AlertCircle, Copy, X } from 'lucide-react'
import { report, type Issue } from './issues'

export const Offline = createContext(true)

async function sendDiagnostics(text: string) {
  const endpoint = '/v1/bug-reports'
  const status = await fetch(endpoint, { cache: 'no-store', redirect: 'error', signal: AbortSignal.timeout(8000) })
  if (!status.ok || (await status.json()).automatic !== true) return
  // Keep the request below the server limit even for long lists of source paths.
  const encode = new TextEncoder()
  let diagnostics = text
  while (diagnostics.length > 12000 || encode.encode(JSON.stringify({ diagnostics })).length > 16000) {
    diagnostics = diagnostics.slice(0, Math.floor(diagnostics.length * 0.85)) + '\n[Diagnostics truncated]'
  }
  const response = await fetch(endpoint + '/automatic', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ diagnostics }),
    redirect: 'error',
    keepalive: true,
    signal: AbortSignal.timeout(30000),
  })
  const reference = response.headers.get('X-Report-Reference')
  if (response.status === 204 && reference && /^CR-[A-F0-9]{12}$/.test(reference)) return reference
}

function CopyReport({ text }: { text: string }) {
  const offline = useContext(Offline)
  const button = useRef<HTMLButtonElement>(null)
  const [reference, setReference] = useState<string>()
  const attempted = useRef(false)
  useEffect(() => {
    if (privateMode || offline || attempted.current || !button.current) return
    // A report inside a hidden pane should wait until the user can see it.
    const observer = new IntersectionObserver((entries) => {
      if (attempted.current || !entries.some(entry => entry.isIntersecting)) return
      attempted.current = true
      observer.disconnect()
      // A reporting failure must never create another warning or block copying.
      void sendDiagnostics(text).then(setReference).catch(() => {})
    })
    observer.observe(button.current)
    return () => observer.disconnect()
  }, [offline, text])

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
      {reference && <small className="reportReceipt" role="status">✓ Report submitted · {reference}</small>}
      <button
        ref={button}
        title={state === 'copied' ? 'Copy the bug report again' : 'Copy the issue details and document identifiers'}
        className="copyReport"
        onClick={copy}
        aria-live="polite"
      >
        <Copy />
        {state === 'copied' ? 'Copied' : 'Copy bug report'}
      </button>
      {state === 'manual' && (
        <label className="manualReport">
          Clipboard access was blocked. Copy the selected report with ⌘C or Ctrl+C.
          <textarea
            title="Press Ctrl+C or ⌘C to copy the report"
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
        <a title="Check the cited PDF page in a new tab" href={issue.doc.pdf.href + '#page=' + issue.pdfPage} target="_blank" rel="noreferrer">
          Open PDF page {issue.pdfPage}
        </a>
      )}
      {!privateMode && issue.foreignPublication && (
        <a
          title="Open this publication in Google Patents in a new tab"
          href={'https://patents.google.com/patent/' + encodeURIComponent(issue.foreignPublication) + '/en'}
          target="_blank"
          rel="noreferrer"
        >
          Open in Google Patents
        </a>
      )}
      <CopyReport key={text} text={text} />
      {retry && <button title="Try the failed operation again" onClick={retry}>Retry</button>}
      {dismiss && (
        <button title="Dismiss" onClick={dismiss}>
          <X />
        </button>
      )}
    </div>
  )
}
