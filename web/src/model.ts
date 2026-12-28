import { sessionHeaders, privateMode } from './private'
export interface Block {
  source_path: string
  kind: string
  id: string
  text: string
  label: string | null
  attributes: Record<string, string>
  children: Block[]
}
export interface DocumentTree {
  edition: string
  schema: number
  sections: Block[]
  diagnostics: { code: string; location: string }[]
}
export interface Sheet {
  page: number
  printed: [number, number] | null
  href: string
}
export interface PageGap {
  beforePage: number
  afterPage: number
  beforePrinted: number
  afterPrinted: number
}
export interface Manifest {
  edition: string
  revision: string
  complete: boolean
  status: Record<string, string>
  errors: Record<string, string>
  metadata?: {
    proprietors?: string[]
    wo_source?: string | null
    wo_translation?: string | null
    epo_language?: 'en' | 'de' | 'fr'
    epo_bibliography_only?: boolean
    related_wo?: string | null
    title: string | null
    inventors: string[]
    publication_date: string | null
    application_number?: string | null
    filing_date?: string | null
    applicants?: string[]
    applicant_from_filing?: boolean
    application_publication_date?: string | null
    grant_date?: string | null
  }
  html?: { url: string }
  pdf?: { sha256: string; href: string; url: string; pageGap?: PageGap }
  preview?: { sha256: string; href: string; url: string }
  text?: { sha256: string; version: string; href: string; warnings: string[] }
  drawings?: { sheets: Sheet[]; warning: string }
}
export class RequestFailure extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly detail: string,
    readonly foreignPublication?: string,
  ) {
    super(message)
  }
}
export async function read<T>(url: string, body?: object, signal?: AbortSignal): Promise<T> {
  const response = await request(url, body, signal)
  return response.json()
}

async function request(url: string, body?: object, signal?: AbortSignal, progressive = false) {
  const headers = sessionHeaders(url)
  if (progressive) {
    headers.Accept = 'application/x-ndjson'
    headers['X-Reader-PDF'] = '1'
  }
  if (body) headers['Content-Type'] = 'application/json'
  const response = await fetch(url, {
    signal,
    headers,
    redirect: 'error',
    ...(body ? { method: 'POST', body: JSON.stringify(body) } : {}),
  })
  if (!response.ok) {
    if (response.status === 503 && response.headers.has('Retry-After'))
      throw new RequestFailure('Processing is busy. Try again in a few seconds.', 503, 'busy')
    const wait = Number(response.headers.get('Retry-After'))
    if (response.status === 429 && wait > 0)
      throw new RequestFailure('Usage limit reached. Try again in ' + wait + ' seconds.', 429, 'busy')
    const messages: Record<number, string> = {
      503: 'The reader is temporarily unavailable. Please try again shortly.',
      429: 'Too many requests. Please try again shortly.',
      410: 'Your private session ended. Reload to start a new private session.',
      413: 'This document is too large for private mode.',
      404: privateMode
        ? 'This edition is unavailable offline. Private mode has not saved it.'
        : 'This edition is not cached. Choose a saved document or start the server in online mode.',
      422: 'Check the US number or Google Patents URL. Include the kind code for ambiguous editions.',
      502: 'Could not verify this edition with the available sources.',
    }
    const detail = (await response.json().catch(() => null))?.detail
    if (response.status === 404 && detail === 'Publication unavailable')
      throw new RequestFailure('This publication was unavailable. Check the number and kind code.', 404, 'unavailable')
    if (detail?.wo === 'relationship_conflict')
      throw new RequestFailure('This WO publication does not match the EP reference.', 502, 'conflict')
    if (response.status === 422 && (detail === 'This WO publication does not match the EP reference.' ||
      detail === 'Enter a WO publication number with a four-digit year and six-digit serial, optionally followed by A1 or A2.' ||
      detail === 'Enter an EP number with kind A1, A2 or B1.' ||
      detail === 'Include the EP publication kind A1, A2 or B1.' || detail === 'Enter a saved EP number with kind A1, A2 or B1.' ||
      detail === 'Multiple cached editions. Include the kind code.'))
      throw new RequestFailure(detail, 422, 'invalid')
    if (
      response.status === 422 &&
      detail?.code === 'non_us' &&
      typeof detail.publication === 'string' &&
      /^(?!US)[A-Z]{2}\d{1,20}(?:[A-Z]\d?)?$/.test(detail.publication)
    ) {
      const id = detail.publication
      const description = id.startsWith('CN')
        ? 'a Chinese patent document'
        : 'a non-US patent document'
      throw new RequestFailure(
        id +
          ' is ' +
          description +
          (detail.international ? '. This reader supports US, EP and WO publications.'
            : '. Cited References currently supports only US patents and published US applications.'),
        422,
        'non_us',
        id,
      )
    }
    const codes =
      detail && typeof detail === 'object' && !Array.isArray(detail)
        ? Object.entries(detail)
            .filter(
              ([key, value]) =>
                ['html', 'pdf', 'drawings', 'odp'].includes(key) &&
                typeof value === 'string' &&
                /^[a-z_]+$/i.test(value),
            )
            .map(([key, value]) => key + '=' + value)
            .join(', ')
        : ''
    throw new RequestFailure(
      messages[response.status] ?? 'Could not load this resource. Reopen the document to retry.',
      response.status,
      codes,
    )
  }
  return response
}

export type VerifiedPdf = { edition: string; sha256: string; ticket: string }
export type EarlyText = { verifiedPdf?: VerifiedPdf; tree: DocumentTree; preview: { title: string | null; sha256: string; metadata?: Manifest['metadata'] } }

export async function openDocument(
  identifier: string,
  mode: string,
  signal: AbortSignal,
  show: (early: EarlyText) => void,
  related_ep?: string,
): Promise<Manifest> {
  const url = privateMode ? '/v1/private/documents' : '/v1/documents'
  const response = await request(url, { identifier, mode, related_ep }, signal, mode === 'open')
  if (!response.headers.get('content-type')?.startsWith('application/x-ndjson'))
    return response.json()
  const stream = response.body?.pipeThrough(new TextDecoderStream()).getReader()
  const interrupted = new RequestFailure('Document processing was interrupted. Please retry.', 503, 'stream')
  if (!stream) throw interrupted
  let pending = ''
  let early: EarlyText | undefined
  try {
    while (true) {
      const { done, value } = await stream.read()
      if (done) throw interrupted
      pending += value
      let end: number
      while ((end = pending.indexOf('\n')) >= 0) {
        const frame = JSON.parse(pending.slice(0, end))
        pending = pending.slice(end + 1)
        if (frame.error) {
          const status = Number(frame.error)
          throw new RequestFailure(
            status === 429 ? 'Usage limit reached. Try again later.' :
              status === 413 ? 'This document is too large for private mode.' : interrupted.message,
            status, 'processing',
          )
        }
        if (!early && frame.preview && /^[a-f0-9]{64}$/.test(frame.preview.sha256)
            && frame.tree?.schema === 1 && /^US\d+(?:A[19]?|B[12])$/.test(frame.tree.edition)
            && Array.isArray(frame.tree.sections)) {
          early = { tree: frame.tree, preview: frame.preview }
          if (!signal.aborted) show(early)
        } else if (early && !early.verifiedPdf && frame.verifiedPdf) {
          const pdf = frame.verifiedPdf
          if (pdf.edition !== early.tree.edition || typeof pdf.sha256 !== 'string'
              || !/^[a-f0-9]{64}$/.test(pdf.sha256) || typeof pdf.ticket !== 'string'
              || !/^[A-Za-z0-9_-]{43}$/.test(pdf.ticket)) throw interrupted
          early = { ...early, verifiedPdf: pdf }
          if (!signal.aborted) show(early)
        } else if (early && frame.manifest?.edition === early.tree.edition) {
          if (early.verifiedPdf && frame.manifest.pdf?.sha256 !== early.verifiedPdf.sha256)
            throw interrupted
          return frame.manifest
        } else throw interrupted
      }
    }
  } catch (error) {
    if (error instanceof RequestFailure) throw error
    throw interrupted
  } finally {
    void stream.cancel().catch(() => {})
  }
}
