import { useEffect, useRef, useState, useMemo } from 'react'
import { createPortal } from 'react-dom'
import { ArrowUpRight, Layers, Plus, X } from 'lucide-react'
import { privateMode } from './private'
import { references } from './references'
import './openReferences.css'

type Target = 'window' | 'tab'
const blocked =
  'Your browser blocked a new window or tab. Allow pop-ups for this site or open one reference at a time.'
function launch(target: Target, id = '') {
  const child = window.open(
    'about:blank',
    '_blank',
    target === 'window' ? 'popup=yes,width=1280,height=900' : '',
  )
  if (!child || child.closed) return false
  child.opener = null
  let url = privateMode ? '/?private=1' : '/'
  if (!id) url += '#search'
  else if (privateMode) {
    // Never put private identifiers in history or storage.
    const nonce = crypto.randomUUID()
    const channel = new BroadcastChannel('reader-' + nonce)
    const timeout = setTimeout(() => channel.close(), 30000)
    channel.onmessage = (e) => {
      if (e.data === 'ready') {
        channel.postMessage(id)
        channel.close()
        clearTimeout(timeout)
      }
    }
    url += '#receive-' + nonce
  } else url += '#' + id
  child.location.replace(url)
  return true
}
export function receivePrivate(open: (id: string) => void, fail: () => void) {
  if (!/^#receive-[a-f0-9-]{36}$/.test(location.hash)) return
  const channel = new BroadcastChannel('reader-' + location.hash.slice(9))
  history.replaceState(null, '', '/?private=1')
  const timeout = setTimeout(() => {
    channel.close()
    fail()
  }, 8000)
  channel.onmessage = (e) => {
    channel.close()
    clearTimeout(timeout)
    if (typeof e.data === 'string' && references(e.data)[0]?.id === e.data) open(e.data)
    else fail()
  }
  channel.postMessage('ready')
}
export function OpenReferences({
  query,
  clear,
  available,
  openHere,
}: {
  openHere?: (id: string) => void
  query: string
  clear: () => void
  available: boolean
}) {
  const [draft, setDraft] = useState<string>()
  const [message, setMessage] = useState('')
  const input = useRef<HTMLButtonElement>(null)
  const field = () => input.current?.form?.querySelector('input')
  function single(target: Target) {
    const refs = references(query)
    if (refs.length !== 1 || refs[0].missingKind || refs[0].review) {
      setDraft(query)
      return
    }
    if (launch(target, refs[0].id)) {
      setMessage('')
      clear()
      field()?.focus()
    } else setMessage(blocked)
  }
  useEffect(() => {
    const el = field()
    if (!el) return
    function key(e: KeyboardEvent) {
      if (e.key !== 'Enter' || e.isComposing || !(e.metaKey || e.ctrlKey || e.shiftKey)) return
      e.preventDefault()
      if (query.trim() && !e.repeat) single(e.shiftKey ? 'window' : 'tab')
    }
    el.addEventListener('keydown', key)
    return () => el.removeEventListener('keydown', key)
  })
  return (
    <>
      <button
        ref={input}
        type="button"
        className="refAction"
        aria-label="Open in new window"
        disabled={!available || !query.trim()}
        title="Open this reference in a new window (Shift + Enter) or tab (⌘ / Ctrl + Enter)"
        onClick={() => single('window')}
      >
        <ArrowUpRight />
      </button>
      <button
        type="button"
        className="refAction"
        aria-label="Open multiple references"
        title="Paste a list or office action and choose references to open"
        disabled={!available}
        onClick={() => {
          setMessage('')
          setDraft(query)
        }}
      >
        <Layers />
        <span>Open multiple</span>
      </button>
      <button
        type="button"
        className="refAction"
        aria-label="New reader window"
        title="Open a blank reader window with the search field focused"
        onClick={() => setMessage(launch('window') ? '' : blocked)}
      >
        <Plus />
      </button>
      {message && (
        <div className="refAlert" role="alert">
          {message}
          <button
            type="button"
            aria-label="Dismiss"
            title="Dismiss this message"
            onClick={() => setMessage('')}
          >
            <X />
          </button>
        </div>
      )}
      {draft !== undefined &&
        createPortal(
          <Multiple
            initial={draft}
            openHere={openHere}
            close={(opened) => {
              setDraft(undefined)
              if (opened) {
                clear()
                field()?.focus()
              }
            }}
          />,
          document.body,
        )}
    </>
  )
}

function Multiple({
  initial,
  close,
  openHere,
}: {
  initial: string
  close: (opened: boolean) => void
  openHere?: (id: string) => void
}) {
  const dialog = useRef<HTMLDialogElement>(null)
  const [text, setText] = useState(initial)
  const [selected, setSelected] = useState<Record<string, boolean>>({})
  const [approved, setApproved] = useState<Record<string, boolean>>({})
  const [kinds, setKinds] = useState<Record<string, string>>({})
  const [opened, setOpened] = useState<string[]>([])
  const [error, setError] = useState(false)
  useEffect(() => {
    dialog.current?.showModal()
    dialog.current?.querySelector('textarea')?.focus()
  }, [])
  const refs = useMemo(() => references(text), [text])
  const rows = refs.map((r) => {
    const id = r.id + (kinds[r.id] ?? '')
    const done = opened.includes(id)
    const enabled = !done && (!r.missingKind || !!kinds[r.id])
    const checked = r.original ? !!approved[id] : (selected[r.id] ?? !r.review)
    return { ...r, key: r.id, id, done, enabled, checked: enabled && checked }
  })
  const chosen = rows.filter((r) => r.checked)
  const bulk = rows.filter((r) => r.enabled && !r.original)
  const corrections = rows.some((r) => r.original && !r.done)
  const allSelected = bulk.length > 0 && bulk.every((r) => r.checked)
  const clear = allSelected || (!bulk.length && chosen.length > 0)
  const reuse = openHere && !opened.length ? chosen[0] : undefined
  function send(target: Target) {
    const success = [...opened]
    // Launch siblings within the click gesture before starting the current reader.
    // Even if a popup is blocked, keep the first selection here and skip it on retry.
    if (reuse) success.push(reuse.id)
    for (const r of chosen) {
      if (r === reuse) continue
      if (!launch(target, r.id)) break
      success.push(r.id)
    }
    if (reuse) openHere?.(reuse.id)
    if (success.length === opened.length + chosen.length) close(true)
    else {
      setOpened(success)
      setError(true)
    }
  }
  const cancel = () => close(!!opened.length)
  return (
    <dialog ref={dialog} className="multipleRefs" aria-labelledby="multiTitle" onCancel={cancel}>
      <div className="refLine">
        <h2 id="multiTitle">Open multiple references</h2>
        <button title="Close and discard the pasted text" aria-label="Close" onClick={cancel}>
          <X />
        </button>
      </div>
      <p>
        Paste numbers, Google Patents links or a rejection. Only the references you choose will be
        requested. The pasted text stays in this window.
      </p>
      <textarea
        aria-label="Reference list or office action"
        title="Paste text to find US, EP and WO references"
        spellCheck={false}
        autoComplete="off"
        value={text}
        onChange={(e) => {
          setApproved({})
          setText(e.target.value)
          setError(false)
        }}
        placeholder="Claims 1–5 are rejected under 35 U.S.C. § 103 over Smith (US 9,542,677 B1) in view of Jones (US 2022/0123456 A1)…"
      />
      <div className="refLine">
        <strong aria-live="polite">
          {refs.length
            ? chosen.length + ' of ' + refs.length + ' selected'
            : text.trim()
              ? 'No references recognized'
              : 'US · EP · WO'}
        </strong>
        {(bulk.length > 0 || clear) && (
          <button
            title={
              clear
                ? 'Deselect all references, including approved corrections'
                : corrections
                  ? 'Select references without OCR corrections. Check each proposed correction separately.'
                  : 'Select all available references'
            }
            onClick={() => {
              if (clear) setApproved({})
              setSelected(Object.fromEntries(bulk.map((r) => [r.key, !clear])))
            }}
          >
            {clear ? 'Clear selection' : corrections ? 'Select uncorrected' : 'Select all'}
          </button>
        )}
      </div>
      {corrections && (
        <p className="ocrHint">
          Check each proposed OCR correction against the source. Select corrections individually.
        </p>
      )}
      <div className="refList">
        {rows.map((r) => (
          <div className="refLine" key={r.key}>
            <label>
              <input
                type="checkbox"
                title={
                  r.done
                    ? 'Already opened'
                    : !r.enabled
                      ? 'Choose the publication kind first'
                      : r.checked
                        ? 'Exclude this reference'
                        : r.original
                          ? 'Approve this proposed OCR correction and include the reference'
                          : 'Include this reference'
                }
                disabled={!r.enabled}
                checked={r.checked}
                onChange={(e) =>
                  r.original
                    ? setApproved({ ...approved, [r.id]: e.target.checked })
                    : setSelected({ ...selected, [r.key]: e.target.checked })
                }
              />
              {r.original ? (
                <span className="ocrPair">
                  <small>
                    Original <bdi>{r.original}</bdi>
                  </small>
                  <span>
                    Proposed <bdi>{r.id}</bdi>
                  </span>
                </span>
              ) : (
                r.key
              )}
            </label>
            {r.done ? (
              <small>Opened</small>
            ) : r.missingKind ? (
              <select
                title="Choose the published EP kind code"
                aria-label={'Kind for ' + r.key}
                value={kinds[r.key] ?? ''}
                onChange={(e) => setKinds({ ...kinds, [r.key]: e.target.value })}
              >
                <option value="">Choose kind</option>
                {['A1', 'A2', 'B1'].map((k) => (
                  <option key={k}>{k}</option>
                ))}
              </select>
            ) : r.original ? null : r.review ? (
              <small>Check number</small>
            ) : null}
          </div>
        ))}
      </div>
      <p role="status">
        {error
          ? opened.length + ' opened. ' + blocked
          : corrections
            ? 'Unselected corrections stay closed.'
            : 'Check the list before opening. Serial numbers and shortened citations may be skipped. Your browser may ask to allow pop-ups.'}
      </p>
      <div className="refActions">
        {(['tab', 'window'] as const).map((target) => (
          <button
            key={target}
            disabled={!chosen.length}
            title={
              reuse
                ? chosen.length === 1
                  ? 'Open the selected reference here'
                  : 'Open the first reference here and each remaining reference in a new ' + target
                : 'Open each selected reference in its own ' + target
            }
            onClick={() => send(target)}
          >
            Open in {target}s
          </button>
        ))}
      </div>
    </dialog>
  )
}
