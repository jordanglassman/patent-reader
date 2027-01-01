import { useEffect, useRef, useState } from 'react'
import { X } from 'lucide-react'
import { formattedNumber } from './EditionTools'
import { read, RequestFailure, type Manifest } from './model'
import { privateMode } from './private'
import index from './applicationNumbers.json'

// Require a slash. Eight bare digits can be a grant and must stay on the existing path.
export function applicationSerial(input: string) {
  const m =
    /^(?:U\.?\s*S\.?\s*)?(?:(?:patent\s+)?(?:application|appl\.?)\s*)?(?:ser(?:ial)?\.?\s*)?(?:(?:no\.?|number|#)\s*:?\s*)?(\d{2})\s*\/\s*(\d{3})\s*,?\s*(\d{3})$/i.exec(
      input.trim(),
    )
  return m ? m[1] + '/' + m[2] + ',' + m[3] : undefined
}

const publication = /^US(?:\d{11}A[19]|\d{1,8}(?:A|B[12]))$/
type Filing = { edition: string; day: string; withdrawalUnchecked: boolean }
export function ApplicationLookup({
  indexed,
  serial,
  local,
  offline,
  doc,
  close,
  open,
}: {
  indexed: boolean
  serial: string
  local: boolean
  offline: boolean
  doc?: Manifest
  close: () => void
  open: (edition: string) => void
}) {
  const dialog = useRef<HTMLDialogElement>(null)
  const [matches, setMatches] = useState<string[]>()
  const [records, setRecords] = useState<Filing[]>([])
  const [failed, setFailed] = useState(false)
  const [problem, setProblem] = useState('')
  const [reload, setReload] = useState(false)
  useEffect(() => {
    setProblem('')
    setReload(false)
    setRecords([])
    setMatches(undefined)
    setFailed(false)
    dialog.current?.showModal()
    const controller = new AbortController()
    const ids = new Set<string>((index as Record<string, string[]>)[serial] ?? [])
    async function lookup() {
      try {
        if (indexed) {
          const path = privateMode ? '/v1/private/filings' : '/v1/filings'
          const rows = await read<Filing[]>(path, { serial }, controller.signal)
          if (!controller.signal.aborted) {
            setRecords(rows)
            setMatches(rows.map((r) => r.edition).filter((id) => publication.test(id)))
          }
          return
        }
        if (local && !privateMode) {
          const saved = await read<string[]>('/v1/applications', { serial }, controller.signal)
          for (const id of saved) if (publication.test(id)) ids.add(id)
        }
        if (doc?.edition.startsWith('US') && doc.metadata?.application_number === 'US' + serial) {
          ids.add(doc.edition)
          const base = privateMode ? '/v1/private' : '/v1'
          const family = await read<{
            links: { application: string; edition: string; group: string }[]
          }>(
            base + '/documents/' + doc.edition + '/' + doc.revision + '/family',
            undefined,
            controller.signal,
          )
          for (const row of family.links) {
            if (
              row.group === 'edition' &&
              doc.metadata?.application_number === row.application &&
              row.application === 'US' + serial &&
              publication.test(row.edition)
            )
              ids.add(row.edition)
          }
        }
      } catch (error) {
        if (controller.signal.aborted) return
        if (indexed) {
          const status = error instanceof RequestFailure ? error.status : 0
          const changed = [404, 405, 410].includes(status)
          setReload(changed)
          setProblem(changed
            ? (privateMode
              ? 'Reload to start a new private session. The current document will close.'
              : 'The reader has changed. Reload to see the available lookup options.')
            : status === 429 && error instanceof RequestFailure
              ? error.message
              : 'Application lookup is unavailable. Try again later or enter a publication number.')
          return
        }
        setFailed(true)
      }
      if (!controller.signal.aborted)
        setMatches(
          [...ids]
            .filter((id) => publication.test(id))
            .sort((a, b) => b.length - a.length || a.localeCompare(b)),
        )
    }
    void lookup()
    return () => controller.abort()
  }, [serial, local, doc, indexed])
  return (
    <dialog
      className="multipleRefs applicationChoices"
      ref={dialog}
      aria-labelledby="serialTitle"
      onCancel={close}
    >
      <div className="refLine">
        <h2 id="serialTitle">US application {serial}</h2>
        <button
          type="button"
          title="Close application lookup"
          aria-label="Close application lookup"
          onClick={close}
        >
          <X size={18} />
        </button>
      </div>
      {problem ? (
        <>
          <p role="alert">{problem}</p>
          {reload && (
            <button
              type="button"
              title={privateMode ? 'Close this private document and start a new session' : 'Reload the current reader version'}
              onClick={() => window.location.reload()}
            >
              Reload reader
            </button>
          )}
        </>
      ) : !matches ? (
        <p role="status">Checking publication numbers…</p>
      ) : (
        <>
          <p>
            {matches.length
              ? 'Choose a document for this filing. Other publications may exist.'
              : failed
                ? 'Lookup incomplete. Try a patent or publication number.'
                : 'No match in the available records. Try a patent or publication number instead.'}
          </p>
          {records.some((r) => r.withdrawalUnchecked) && (
            <p role="status">Withdrawal information is unavailable for September 22, 2026 grants. Verify the grant before relying on it.</p>
          )}
          {matches.map((id) => (
            <button
              key={id}
              type="button"
              className="serialChoice"
              title={
                'Open ' +
                formattedNumber(id) +
                (privateMode ? ' in this private session' : ' in the reader')
              }
              onClick={() => {
                close()
                open(id)
              }}
            >
              <span>
                {id.endsWith('A9')
                  ? 'Corrected publication'
                  : id.endsWith('A1')
                    ? 'Published application'
                    : 'Granted patent'}
              </span>
              <strong>{formattedNumber(id)}</strong>
              {indexed && <span>{records.find((r) => r.edition === id)?.day}</span>}
            </button>
          ))}
          {failed && <p role="status">Some records could not be checked.</p>}
          {!privateMode && !offline && (
            <a
              href={'https://patents.google.com/?q=' + encodeURIComponent('US ' + serial)}
              target="_blank"
              rel="noopener noreferrer"
              title="Send this application number to Google Patents in a new tab"
            >
              Look up this number on Google Patents ↗
            </a>
          )}
        </>
      )}
    </dialog>
  )
}
