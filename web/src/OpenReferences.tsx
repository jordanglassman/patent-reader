import { applicationSerial } from './ApplicationLookup'
import { useEffect, useRef, useState, useMemo } from 'react'
import { createPortal } from 'react-dom'
import { ArrowUpRight, Layers, Plus, X } from 'lucide-react'
import { privateMode, privateSessionLimit, PrivateCapacity } from './private'
import { references } from './references'
import './openReferences.css'

type Target = 'window' | 'tab'
const blocked =
  'Your browser blocked a new window or tab. Allow pop-ups for this site or open one reference at a time.'
type Result = 'accepted' | 'full' | 'failed' | 'blocked'
function problem(result: Result) {
  if (result === 'blocked') return blocked
  if (result === 'full')
    return (
      'Up to ' +
      privateSessionLimit +
      ' private readers at once, including this one. Close another private reader or wait for space, then retry.'
    )
  return 'Private transfer unconfirmed. Check the new reader before retrying.'
}

function launch(target: Target, id = '', report?: (result: Result) => void) {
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
    let sent = false
    const finish = (result: Result) => {
      clearTimeout(timeout)
      channel.close()
      report?.(result)
    }
    const timeout = setTimeout(() => finish('failed'), 30000)
    channel.onmessage = ({ data }) => {
      if (data === 'ready' && !sent) {
        sent = true
        channel.postMessage(id)
      } else if (data === 'accepted' && sent) finish(data)
      else if (data === 'full' || data === 'failed') {
        if (!sent && report) child.close()
        finish(data)
      }
    }
    url += '#receive-' + nonce
  } else url += '#' + id
  child.location.replace(url)
  return true
}
function privateChannel() {
  if (!/^#receive-[a-f0-9-]{36}$/.test(location.hash)) return
  const channel = new BroadcastChannel('reader-' + location.hash.slice(9))
  history.replaceState(null, '', '/?private=1')
  return channel
}

export function rejectPrivate(error: unknown) {
  const channel = privateChannel()
  channel?.postMessage(error instanceof PrivateCapacity ? 'full' : 'failed')
  channel?.close()
}

export function receivePrivate(open: (id: string) => void, fail: () => void) {
  const channel = privateChannel()
  if (!channel) return
  const timeout = setTimeout(() => {
    channel.close()
    fail()
  }, 8000)
  channel.onmessage = (e) => {
    clearTimeout(timeout)
    if (typeof e.data === 'string' && (applicationSerial(e.data) === e.data || references(e.data)[0]?.id === e.data)) {
      open(e.data)
      channel.postMessage('accepted')
    } else {
      channel.postMessage('failed')
      fail()
    }
    channel.close()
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
  const [hidden, setHidden] = useState(false)
  useEffect(() => {
    if (!available) {
      setDraft(undefined)
      setHidden(false)
    }
  }, [available])
  const [message, setMessage] = useState('')
  const input = useRef<HTMLButtonElement>(null)
  const field = () => input.current?.form?.querySelector('input')
  function single(target: Target) {
    const serial = applicationSerial(query)
    const refs = serial ? [{ id: serial, review: false, missingKind: false }] : references(query)
    if (refs.length !== 1 || refs[0].missingKind || refs[0].review) {
      if (!hidden) setDraft(query)
      setHidden(false)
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
        title={
          hidden
            ? 'Resume your remaining private references'
            : 'Paste a list or office action and choose references to open'
        }
        disabled={!available}
        onClick={() => {
          setMessage('')
          if (!hidden) setDraft(query)
          setHidden(false)
        }}
      >
        <Layers />
        <span>{hidden ? 'Resume list' : 'Open multiple'}</span>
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
            hidden={hidden}
            hide={() => setHidden(true)}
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
  hidden,
  hide,
  close,
  openHere,
}: {
  initial: string
  hidden: boolean
  hide: () => void
  close: (opened: boolean) => void
  openHere?: (id: string) => void
}) {
  const dialog = useRef<HTMLDialogElement>(null)
  const [text, setText] = useState(initial)
  const [selected, setSelected] = useState<Record<string, boolean>>({})
  const [approved, setApproved] = useState<Record<string, boolean>>({})
  const [kinds, setKinds] = useState<Record<string, string>>({})
  const [opened, setOpened] = useState<string[]>([])
  const [error, setError] = useState('')
  const [waiting, setWaiting] = useState(false)
  useEffect(() => {
    if (hidden) return dialog.current?.close()
    dialog.current?.showModal()
    dialog.current?.querySelector('textarea')?.focus()
  }, [hidden])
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
  async function send(target: Target) {
    const success = [...opened]
    if (reuse) success.push(reuse.id)
    const siblings = chosen.filter((r) => r !== reuse)
    // The current reader already holds one slot. The server decides actual availability.
    const limit = privateMode ? privateSessionLimit - 1 : siblings.length
    const pending: Promise<Result>[] = []
    let failure: Result | undefined
    // Create all popups inside the user gesture, before awaiting any handoff.
    for (const r of siblings.slice(0, limit)) {
      let started = false
      const result = new Promise<Result>((resolve) => {
        started = launch(target, r.id, resolve)
        if (!started) resolve('blocked')
        else if (!privateMode) resolve('accepted')
      })
      pending.push(result)
      if (!started) break
    }
    if (reuse) openHere?.(reuse.id)
    setWaiting(true)
    const results = await Promise.all(pending)
    results.forEach((result, i) => {
      if (result === 'accepted') success.push(siblings[i].id)
      else failure ??= result
    })
    setWaiting(false)
    if (success.length === opened.length + chosen.length) close(true)
    else {
      setOpened(success)
      setError(problem(failure ?? 'full'))
    }
  }
  const cancel = () => close(!!opened.length)
  return (
    <dialog
      ref={dialog}
      className="multipleRefs"
      aria-labelledby="multiTitle"
      onCancel={(e) => {
        e.preventDefault()
        if (!waiting) {
          if (privateMode && error) hide()
          else cancel()
        }
      }}
    >
      <div className="refLine">
        <h2 id="multiTitle">Open multiple references</h2>
        <button
          disabled={waiting}
          title="Close and discard the pasted text"
          aria-label="Close"
          onClick={cancel}
        >
          <X />
        </button>
      </div>
      <p>
        Paste numbers, Google Patents links or a rejection. Only the references you choose will be
        requested. The pasted text stays in this window.
      </p>
      <textarea
        disabled={waiting}
        aria-label="Reference list or office action"
        title="Paste text to find US, EP and WO references"
        spellCheck={false}
        autoComplete="off"
        value={text}
        onChange={(e) => {
          setApproved({})
          setText(e.target.value)
          setError('')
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
            disabled={waiting}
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
                disabled={waiting || !r.enabled}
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
                disabled={waiting}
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
        {waiting
          ? 'Waiting for the new readers…'
          : error
            ? opened.length + ' opened. ' + error
            : corrections
              ? 'Unselected corrections stay closed.'
              : 'Check the list before opening. Serial numbers and shortened citations may be skipped. Your browser may ask to allow pop-ups.'}
      </p>
      <div className="refActions">
        {privateMode && error && (
          <button
            disabled={waiting}
            title="Keep your selections in this private reader. Choose Open multiple to resume."
            onClick={hide}
          >
            Keep for later
          </button>
        )}
        {(['tab', 'window'] as const).map((target) => (
          <button
            key={target}
            disabled={waiting || !chosen.length}
            title={
              waiting
                ? 'Waiting for confirmation'
                : privateMode && error
                  ? 'Retry selected references in ' + target + 's'
                  : reuse
                    ? chosen.length === 1
                      ? 'Open the selected reference here'
                      : 'Open the first reference here and each remaining reference in a new ' +
                        target
                    : 'Open each selected reference in its own ' + target
            }
            onClick={() => send(target)}
          >
            {privateMode && error ? 'Retry' : 'Open'} in {target}s
          </button>
        ))}
      </div>
    </dialog>
  )
}
