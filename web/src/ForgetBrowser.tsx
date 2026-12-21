import { useRef, useState } from 'react'

export function ForgetBrowser({ unrestricted }: { unrestricted: boolean }) {
  const action = 'Forget this browser'
  const dialog = useRef<HTMLDialogElement>(null)
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')

  async function forget() {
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
      <button title="Review clearing reader data and removing this browser’s admission" aria-haspopup="dialog" onClick={() => dialog.current?.showModal()}>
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
          This removes the current admission and clears your Cited References preferences, custom citation names and figure labels in this browser.
          Browser history, downloads and the shared document cache remain. Close other reader tabs first.
          {' '}{unrestricted ? 'Opening the reader again will automatically register this browser.' : 'The current admission rules apply on your next visit.'}
        </p>
        {error && <p role="alert">{error}</p>}
        <div>
          <button title="Keep access and local data" disabled={pending} onClick={() => dialog.current?.close()}>
            Cancel
          </button>
          <button title="Remove this admission and clear saved reader preferences, names and labels" disabled={pending} onClick={forget}>
            {pending ? 'Forgetting…' : 'Confirm forget'}
          </button>
        </div>
      </dialog>
    </>
  )
}
