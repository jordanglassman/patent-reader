import { useRef, useState } from 'react'

export function ForgetBrowser({ unrestricted }: { unrestricted: boolean }) {
  const action = unrestricted ? 'Clear browsing data' : 'Forget this browser'
  const dialog = useRef<HTMLDialogElement>(null)
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')

  async function forget() {
    if (unrestricted) {
      try {
        for (const key of Object.keys(localStorage)) {
          if (key === 'privateLibrary' || key === 'lastEdition' || key.startsWith('figureLabels:'))
            localStorage.removeItem(key)
        }
        window.location.replace('/')
      } catch {
        setError('Could not clear Cited References data. Please try again.')
      }
      return
    }
    setPending(true)
    setError('')
    try {
      const response = await fetch('/access/forget', { method: 'POST', redirect: 'error' })
      if (response.status !== 204) throw Error()
    } catch {
      setError('Could not confirm that this browser was forgotten. Please try again.')
      setPending(false)
      return
    }
    try {
      localStorage.clear()
    } finally {
      window.location.replace('/?forgot=1')
    }
  }

  return (
    <>
      <button aria-haspopup="dialog" onClick={() => dialog.current?.showModal()}>
        {action}
      </button>
      <dialog
        ref={dialog}
        className="forgetBrowser"
        aria-labelledby="forgetTitle"
        aria-describedby="forgetDetail"
        onCancel={(event) => {
          if (pending) event.preventDefault()
        }}
        onClose={() => setError('')}
      >
        <h2 id="forgetTitle">{action}?</h2>
        <p id="forgetDetail">
          {unrestricted
            ? 'This clears your Cited References history and personal figure labels in this browser. Your access and shared documents stay unchanged.'
            : 'This ends access and clears your Cited References history and figure labels in this browser. The current admission rules apply on your next visit.'}
        </p>
        {error && <p role="alert">{error}</p>}
        <div>
          <button disabled={pending} onClick={() => dialog.current?.close()}>
            Cancel
          </button>
          <button disabled={pending} onClick={forget}>
            {unrestricted ? 'Clear data' : pending ? 'Forgetting…' : 'Confirm forget'}
          </button>
        </div>
      </dialog>
    </>
  )
}
