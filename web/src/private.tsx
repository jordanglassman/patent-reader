import { useLayoutEffect, useRef, type ImgHTMLAttributes } from 'react'

export const privateMode =
  typeof location !== 'undefined' && new URLSearchParams(location.search).get('private') === '1'

export let privateSessionLimit = 2
export class PrivateCapacity extends Error {}

let token = ''
let timer: number
export async function beginPrivate(expire: () => void, preview?: (active: boolean, wo: boolean, indexed: boolean) => void): Promise<boolean> {
  const response = await fetch('/v1/private', { method: 'POST', cache: 'no-store' })
  if (response.status === 429) throw new PrivateCapacity()
  if (!response.ok) throw Error('Private mode unavailable')
  const session = await response.json()
  if (!/^[\w-]{43}$/.test(session.token) || typeof session.offline !== 'boolean') throw Error()
  preview?.(session.europeanPreview === true, session.woEnabled === true, session.filingIndex === true)
  if (Number.isSafeInteger(session.sessionLimit) && session.sessionLimit >= 1 && session.sessionLimit <= 4)
    privateSessionLimit = session.sessionLimit
  token = session.token
  const reset = () => {
    window.clearTimeout(timer)
    timer = window.setTimeout(expire, 30 * 60 * 1000)
  }
  window.addEventListener('private-request', reset)
  window.addEventListener('pagehide', () => void endPrivate(), { once: true })
  window.addEventListener('pageshow', (event) => {
    if (event.persisted) location.reload()
  })
  reset()
  return session.offline
}

export function sessionHeaders(url: string): Record<string, string> {
  if (!privateMode) return {}
  if (!token || !url.startsWith('/v1/private/')) throw Error('Private session unavailable')
  window.dispatchEvent(new Event('private-request'))
  return { 'X-Reader-Session': token }
}

export async function endPrivate() {
  if (!token) return
  const key = token
  token = ''
  window.clearTimeout(timer)
  await fetch('/v1/private/end', {
    method: 'POST',
    headers: { 'X-Reader-Session': key },
    keepalive: true,
  }).catch(() => undefined)
}

// Private images require a header. Keep credentials out of URLs and error reports.
export function ReaderImage({
  src,
  ...props
}: ImgHTMLAttributes<HTMLImageElement> & { src: string }) {
  const image = useRef<HTMLImageElement>(null)
  useLayoutEffect(() => {
    const target = image.current
    if (!privateMode || !target) return
    // Start during commit. The private blob can decode without waiting for
    // another React render of the newly opened document.
    const controller = new AbortController()
    let objectUrl: string | undefined
    fetch(src, {
      headers: sessionHeaders(src),
      signal: controller.signal,
      redirect: 'error',
      priority: props.fetchPriority,
    })
      .then((response) => {
        if (!response.ok) throw Error()
        return response.blob()
      })
      .then((blob) => {
        if (!controller.signal.aborted) {
          objectUrl = URL.createObjectURL(blob)
          target.src = objectUrl
        }
      })
      .catch(() => {
        if (!controller.signal.aborted) target.src = 'data:,'
      })
    return () => {
      controller.abort()
      target.removeAttribute('src')
      if (objectUrl) URL.revokeObjectURL(objectUrl)
    }
  }, [src, props.fetchPriority])
  return <img {...props} ref={image} src={privateMode ? undefined : src} />
}
