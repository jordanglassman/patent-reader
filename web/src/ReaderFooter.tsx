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

function retryNotice(value: string | null) {
  const seconds = Number(value)
  if (!Number.isSafeInteger(seconds) || seconds < 1)
    return 'Report limit reached. Try again later. Your draft is still here.'
  const [size, unit]: [number, string] =
    seconds >= 3600 ? [3600, 'hour'] : seconds >= 60 ? [60, 'minute'] : [1, 'second']
  const amount = Math.ceil(seconds / size)
  const wait = `in ${amount} ${unit}${amount === 1 ? '' : 's'}`
  return `Report limit reached. Try again ${wait}. Your draft is still here.`
}

function ReportDialog({ edition, close }: { edition?: string; close: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null)
  const [category, setCategory] = useState('Other')
  const [description, setDescription] = useState('')
  const [include, setInclude] = useState(false)
  const [state, setState] = useState<'checking' | 'disabled' | 'ready' | 'sending' | 'sent'>(
    'checking',
  )
  const [github, setGithub] = useState(false)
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
      .then(async (r) => {
        const status = r.ok ? await r.json() : {}
        setGithub(status.delivery === 'github')
        setState(status.enabled === true ? 'ready' : 'disabled')
      })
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
          ? retryNotice(res.headers.get('Retry-After'))
          : 'Report submission could not be confirmed. Your draft is still here.',
      )
    } catch {
      setNotice('Report submission could not be confirmed. Your draft is still here.')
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
            {state === 'checking' ? 'Checking report delivery…' : state === 'disabled'
              ? 'Report delivery is unavailable. You can copy your report instead.'
              : github
                ? 'Your report goes to the private Cited References issue tracker on GitHub.'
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
                  ? 'Waiting for a report reference'
                  : 'Send this report to Cited References'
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

export type InfoSection = 'About' | 'Privacy'

export function ReaderInfo({ section, close, wo, european, offline }: { wo?: boolean; european?: boolean; offline?: boolean; section: InfoSection; close: () => void }) {
  const info = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    info.current?.showModal()
  }, [])
  return (
    <dialog
      ref={info}
      className="reportDialog readerInfo"
      aria-labelledby="infoTitle"
      onClose={close}
    >
      <h2 id="infoTitle">{section === 'About' ? 'About Cited References' : 'Privacy'}</h2>
      <div className="infoBody" tabIndex={0}>
        {european ? (
          <>
            <p>{wo ? 'This local reader uses the European Patent Office for EP publications and Google Patents for WO publications. Electronic text can include recognition and translation errors.' : 'This local preview reads European Patent Office publications in their source language.'} Check the original PDF before citing. Printed reference links are unavailable.</p>
            {section === 'Privacy' && <>
              <p>{offline ? 'Only saved files are used.' : wo ? 'The EPO receives EP publication numbers and Google receives WO publication numbers, along with the network address, on uncached requests, retries and private opens. Following a related publication link requests that document. Regular documents are saved locally.' : 'The EPO receives publication numbers and the network address on uncached requests, retries and private opens. Regular documents are cached on this computer.'}</p>
              <p>Private mode keeps one document in memory. The shared rate limiter stores transfer times, sizes and cooldowns without publication numbers. Browser history can retain regular document URLs. Automatic email reporting is disabled.</p>
            </>}
          </>
        ) : section === 'About' ? (
          <>
            <p>
              Cited References is an independent patent reader designed to make reviewing and citing
               {wo ? 'US, EP and WO publications' : 'U.S. patents and published patent applications'} faster and easier.
            </p>
            <p>
              Read specifications and claims alongside drawings and original publication PDFs,
              navigate by column and line or paragraph number, and copy passages with formatted
              citations.
            </p>
            {wo && <p>EP and WO reading includes source PDFs when verified. Printed citation links are limited to supported US documents. WO text may be OCR-derived or machine translated.</p>}
            <h3>Sources and accuracy</h3>
            <p>
              Document data comes from Google Patents and the United States Patent and Trademark
              Office (USPTO){wo && ', as well as the European Patent Office (EPO)'}.
            </p>
            <p>
              Text, formatting, drawings and citation mappings are processed automatically and may
              contain errors or omissions. Always verify material passages and citations against the
              original publication before relying on them.
            </p>
            <p>
              Cited References is independent of, and is not affiliated with or endorsed by, Google
              or the USPTO.
            </p>
          </>
        ) : (
          <>
            <h3>Document retrieval</h3>
            <p>
              Cited References retrieves public patent documents from third-party sources, including
              {wo ? 'Google Patents and the USPTO for US documents, the EPO for EP and Google Patents for WO. Uncached requests, retries and online private opens disclose the requested number and network address. EP and WO transfer limits store timing and sizes without document numbers.' : 'Google Patents and the USPTO. These providers may receive the publication numbers requested.'}
            </p>
            <p>As you scroll through US documents, the reader may request uncached chemical images from Google, including in Private mode. Google can see the requested image, the publication it belongs to and the server’s network address. Private images stay in temporary memory.</p>
            <h3>Regular reading</h3>
            <p>
              Documents may be stored in a shared server cache to improve performance. The cache may
              retain the date a document was last opened. Your browser may also retain document
              URLs, display preferences, citation names and custom figure labels.
            </p>
            <h3>Private reading</h3>
            <p>
              Private mode keeps the current document in temporary memory, skips shared cache writes
              and keeps the publication number out of the browser URL. Automatic bug reporting and
              automatic copying of selected text are disabled.
            </p>
            <p>
              Private sessions expire after 30 minutes without a document request. Private mode does
              not prevent upstream providers from receiving document requests or disable browser
              admission and security controls.
            </p>
            <h3>Automatic error reporting</h3>
            <p>
              When automatic reporting is enabled, the online reader sends technical diagnostics to
              the operator of Cited References when “Copy bug report” appears. You do not need to
              click the button. Reports go to a private GitHub issue tracker or by email, depending on server settings. Recurring problems may share one reference.
            </p>
            <p>
              Reports may include the affected publication number, software version, document
              revision, processing details and error locations. They exclude your name, email
              address, clipboard contents, selected passages and personal annotations.
            </p>
            <p>Automatic reporting is disabled in Private mode and offline.</p>
            <h3>Reports you submit</h3>
            <p>
              You can send a category and description to the destination shown on the form. Including the publication number is
              optional and only available in regular mode. Please do not include confidential,
              privileged or personally identifying information.
            </p>
            <h3>Sensitive research</h3>
            <p>
              Although patent publications are public, the identity of documents you are researching
              may be confidential. Consider using Private mode when reviewing sensitive matters.
            </p>
          </>
        )}
      </div>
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
  )
}

export function ReaderFooter({
  edition,
  showInfo,
}: {
  edition?: string
  showInfo: (section: InfoSection) => void
}) {
  const [draft, setDraft] = useState<{ edition?: string }>()
  return (
    <footer className="readerFooter">
      <strong>Cited References</strong>
      <button
        title="Learn about Cited References and its sources"
        onClick={() => showInfo('About')}
      >
        About
      </button>
      <button
        title="Read how documents and reports are handled"
        onClick={() => showInfo('Privacy')}
      >
        Privacy
      </button>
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
