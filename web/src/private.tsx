import { useEffect, useState, type ImgHTMLAttributes } from 'react'

export const privateMode =
  typeof location !== 'undefined' && new URLSearchParams(location.search).get('private') === '1'

let token = ''
let timer: number
export async function beginPrivate(expire: () => void): Promise<boolean> {
  const response = await fetch('/v1/private', { method: 'POST', cache: 'no-store' })
  if (!response.ok) throw Error('Private mode unavailable')
  const session = await response.json()
  if (!/^[\w-]{43}$/.test(session.token) || typeof session.offline !== 'boolean') throw Error()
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
  const [url, setUrl] = useState<string>()
  useEffect(() => {
    if (!privateMode) return
    const controller = new AbortController()
    let objectUrl: string | undefined
    fetch(src, { headers: sessionHeaders(src), signal: controller.signal, redirect: 'error' })
      .then((response) => {
        if (!response.ok) throw Error()
        return response.blob()
      })
      .then((blob) => {
        if (!controller.signal.aborted) {
          objectUrl = URL.createObjectURL(blob)
          setUrl(objectUrl)
        }
      })
      .catch(() => {
        if (!controller.signal.aborted) setUrl('data:,')
      })
    return () => {
      controller.abort()
      if (objectUrl) URL.revokeObjectURL(objectUrl)
    }
  }, [src])
  return <img {...props} src={privateMode ? url : src} />
}
