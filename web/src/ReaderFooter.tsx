import { useEffect, useRef, useState } from 'react'
import { Bug } from 'lucide-react'
import './footer.css'

const categories = [
  'Citation or highlighting',
  'Text or formatting',
  'PDF or drawings',
  'Opening a document',
  'Other',
]
const endpoint = '/v1/bug-reports'

function ReportDialog({ edition, close }: { edition?: string; close: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null)
  const [category, setCategory] = useState('Other')
  const [description, setDescription] = useState('')
  const [include, setInclude] = useState(false)
  const [state, setState] = useState<'checking' | 'disabled' | 'ready' | 'sending' | 'sent'>(
    'checking',
  )
  const [reference, setReference] = useState('')
  const [notice, setNotice] = useState('')
  const sending = state === 'sending'
  const report = {
    category,
    description: description.trim(),
    ...(include && edition ? { edition } : {}),
  }

  useEffect(() => {
    dialog.current?.showModal()
    const controller = new AbortController()
    const timer = window.setTimeout(() => controller.abort(), 8000)
    fetch(endpoint, { signal: controller.signal, redirect: 'error' })
      .then(async (r) => setState(r.ok && (await r.json()).enabled === true ? 'ready' : 'disabled'))
      .catch(() => setState('disabled'))
      .finally(() => window.clearTimeout(timer))
    return () => controller.abort()
  }, [])

  async function send() {
    if (state !== 'ready' || !report.description) return
    setState('sending')
    setNotice('')
    try {
      const res = await fetch(endpoint, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(report),
        redirect: 'error',
        signal: AbortSignal.timeout(30000),
      })
      if (res.status === 204) {
        setReference(res.headers.get('X-Report-Reference') ?? '')
        setState('sent')
        return
      }
      setNotice(
        res.status === 429
          ? 'Report limit reached. Please try again later.'
          : 'Email submission could not be confirmed. Your draft is still here.',
      )
    } catch {
      setNotice('Email submission could not be confirmed. Your draft is still here.')
    }
    setState('ready')
  }

  async function copy() {
    try {
      await navigator.clipboard.writeText(
        [
          'Cited References bug report',
          'Category: ' + category,
          ...(report.edition ? ['Edition: ' + report.edition] : []),
          'Reader description: ' + report.description,
        ].join('\n'),
      )
      setNotice('Copied')
    } catch {
      setNotice('Clipboard access was blocked. Select your description to copy it manually.')
    }
  }

  return (
    <dialog
      aria-labelledby="reportTitle"
      className="reportDialog"
      ref={dialog}
      onClose={close}
      onCancel={(event) => {
        if (sending) event.preventDefault()
      }}
    >
      <h2 id="reportTitle">Submit a bug report</h2>
      {state === 'sent' ? (
        <div role="status">
          <p>Your report has been submitted.</p>
          {reference && (
            <p>
              Reference number: <strong>{reference}</strong>
            </p>
          )}
        </div>
      ) : (
        <>
          <p>
            {state === 'disabled'
              ? 'Email reporting is unavailable. You can copy your report instead.'
              : 'Your report goes to the Cited References team by email.'}{' '}
            Leave out confidential information.
          </p>
          <label>
            Category
            <select
              title="Choose the area affected by the problem"
              value={category}
              disabled={sending}
              onChange={(e) => {
                setCategory(e.target.value)
                setNotice('')
              }}
            >
              {categories.map((c) => (
                <option key={c}>{c}</option>
              ))}
            </select>
          </label>
          <label>
            What went wrong?
            <textarea
              title="Describe the problem and what you expected"
              rows={5}
              maxLength={1500}
              placeholder="What did you do, and what did you expect to happen?"
              autoComplete="off"
              spellCheck={false}
              disabled={sending}
              value={description}
              onChange={(e) => {
                setDescription(e.target.value)
                setNotice('')
              }}
            />
          </label>
          {edition && (
            <label className="includeEdition">
              <input
                type="checkbox"
                title="Add only this publication number to the report"
                checked={include}
                disabled={sending}
                onChange={(e) => {
                  setInclude(e.target.checked)
                  setNotice('')
                }}
              />
              Include {edition}
            </label>
          )}
          <small>
            Only the category and description
            {include && edition ? ' plus the selected publication number' : ''} will be shared.
          </small>
          {notice && <p role="status">{notice}</p>}
        </>
      )}
      <div className="reportActions">
        <button
          title={state === 'sent' ? 'Return to the reader' : 'Close and discard this draft'}
          disabled={sending}
          onClick={() => dialog.current?.close()}
        >
          {state === 'sent' ? 'Done' : 'Cancel'}
        </button>
        {state !== 'sent' && state !== 'checking' && (
          <button
            className="reportPrimary"
            disabled={!report.description || sending}
            title={
              state === 'disabled'
                ? 'Copy this report to the clipboard'
                : sending
                  ? 'Waiting for email confirmation'
                  : 'Email this report to Cited References'
            }
            onClick={state === 'disabled' ? copy : send}
          >
            {state === 'disabled' ? 'Copy report' : sending ? 'Sending…' : 'Send report'}
          </button>
        )}
      </div>
    </dialog>
  )
}

export function ReaderFooter({ edition }: { edition?: string }) {
  const info = useRef<HTMLDialogElement>(null)
  const [section, setSection] = useState<'About' | 'Privacy'>('About')
  const [draft, setDraft] = useState<{ edition?: string }>()
  return (
    <footer className="readerFooter">
      <strong>Cited References</strong>
      <button
        title="Learn about Cited References and its sources"
        onClick={() => {
          setSection('About')
          info.current?.showModal()
        }}
      >
        About
      </button>
      <button
        title="Read how documents and reports are handled"
        onClick={() => {
          setSection('Privacy')
          info.current?.showModal()
        }}
      >
        Privacy
      </button>
      <dialog ref={info} className="reportDialog" aria-labelledby="infoTitle">
        <h2 id="infoTitle">{section}</h2>
        {section === 'About' ? (
          <>
            <p>
              Cited References helps you read US patents and published applications. Compare text,
              drawings and the published PDF side by side.
            </p>
            <p>
              Sources include Google Patents and the USPTO. Formatting and citation matches can be
              incomplete. Check the published PDF before quoting or citing a passage.
            </p>
          </>
        ) : (
          <>
            <p>
              Regular reading can save documents and the date they were last opened in a shared
              cache. Your browser may remember URLs, preferences and custom labels.
            </p>
            <p>
              Private mode skips shared cache writes. It does not hide online requests from source
              providers or bypass browser admission and usage limits.
            </p>
            <p>
              In the online local reader, when Copy bug report appears, the reader automatically
              emails the diagnostic report if configured. It can include the publication number,
              revision and error details. Private mode skips automatic reports.
            </p>
            <p>
              Submitting this form shares your category and description by email,
              plus the publication number only if you select it. Private mode omits that option.
              Avoid confidential details. Copying a report only writes to your clipboard.
            </p>
          </>
        )}
        <div className="reportActions">
          <button
            className="reportPrimary"
            title="Return to the reader"
            onClick={() => info.current?.close()}
          >
            Close
          </button>
        </div>
      </dialog>
      <button
        title="Describe a problem and review what to share"
        onClick={() => setDraft({ edition })}
      >
        <Bug aria-hidden="true" /> Submit a bug report
      </button>
      {draft && <ReportDialog edition={draft.edition} close={() => setDraft(undefined)} />}
    </footer>
  )
}
