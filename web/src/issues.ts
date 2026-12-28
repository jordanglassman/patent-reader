import type { Block, DocumentTree, Manifest } from './model'

export type Issue = {
  messages: string[]
  stage: string
  details: string[]
  expected: string
  action: string
  doc?: Manifest
  requested?: string
  foreignPublication?: string
  pdfPage?: number
}

const explanations: Record<string, string> = {
  wo_ocr: 'The source used OCR for this WO publication. Check wording and numbering against the PDF.',
  wo_translation: 'This is a machine translation. Check the original language in the published PDF before quoting.',
  missing_structure_image:
    'The source references chemical structure images. Images load when visible and are omitted from copied text. Verify formulas and symbols in the PDF.',
  historical_transcription:
    'The published grant has no separate abstract. The electronic text contains transcription errors. Check the scan before quoting.',
  unsupported_math_layout:
    'Some equation alignment or styling could not be reproduced. Check formulas in the PDF before relying on them.',
  check_inline_prefix:
    'Some paragraphs also start with their number in the source text. Check the numbering against the PDF before quoting.',
  invalid_span: 'Some table cells may span the wrong rows or columns. Check the table in the PDF.',
  invalid_claim:
    'A claim appears empty or nested inside another claim. Verify its wording in the PDF.',
  claim_sequence_conflict:
    'Claim numbers are out of order or disagree with the claim text. Verify the numbering in the PDF.',
  claim_count_conflict:
    'The reader could not reconcile the number of claims. Check the full claims section in the PDF.',
  orphan_claim_text:
    'Some claim text has no clear claim number. Check the claim boundaries in the PDF.',
  paragraph_label_conflict:
    'The source gives conflicting paragraph numbers. Check them in the PDF.',
  paragraph_sequence_conflict:
    'The paragraph numbers skip or repeat a number. Check the sequence in the PDF.',
  invalid_paragraph_label:
    'The reader could not interpret a paragraph number. Verify it in the PDF.',
  detached_marker: 'A paragraph number could not be matched to its text. Verify it in the PDF.',
  malformed_html:
    'The source document has broken formatting. Some text may be missing or misplaced.',
  blocked_content:
    'The reader excluded embedded content that it cannot safely display. Check the PDF for omitted material.',
  hidden_content:
    'The source includes hidden text that may appear in the reader. Compare it with the PDF.',
  identity_conflict: 'The source identifies a different edition. Its text was withheld.',
  structured_text_unavailable:
    'No structured text was available for this edition. Use the PDF if available.',
}
const sections: Record<string, string> = {
  missing_section: 'The source does not provide a separate',
  duplicate_section: 'The source contains conflicting copies of the',
  empty_section: 'The source provides no text for the',
  ambiguous_content: 'The reader could not identify the content of the',
}

function indexLabels(nodes: Block[], labels: Map<string, string>) {
  for (const node of nodes) {
    if (node.label) labels.set(node.source_path, node.label)
    indexLabels(node.children, labels)
  }
}

export function documentIssue(doc: Manifest, tree?: DocumentTree): Issue | undefined {
  if (doc.edition.startsWith('EP') && !doc.text && !doc.pdf && doc.metadata &&
    (!doc.metadata.epo_language || doc.metadata.epo_bibliography_only) && !Object.keys(doc.errors).length)
    return undefined  // The reader identifies bibliographic records inline.
  const messages = new Set<string>()
  const details: string[] = []
  const pdfProblem = doc.errors.pdf
  const preview = !!doc.preview && !doc.pdf
  if (preview)
    messages.add(
      'The reader could not confirm the patent number in the expected first-page location. The scan is shown for inspection only. Drawings and printed citations are unavailable.',
    )
  const groups = new Map<string, string[]>()
  const labels = new Map<string, string>()
  let pdfPage: number | undefined
  for (const { code, location } of tree?.diagnostics ?? []) {
    const paths = groups.get(code) ?? []
    paths.push(location)
    groups.set(code, paths)
  }
  for (const code of doc.text?.warnings ?? []) if (!groups.has(code)) groups.set(code, [])
  if (groups.has('check_list_label')) indexLabels(tree?.sections ?? [], labels)
  for (const [code, paths] of groups) {
    // A supported image is a clipboard limitation, not a normalization failure.
    if (code === 'chemical_image_reference') continue
    const examples = paths.slice(0, 3)
    if (code === 'inline_claim_boundary') {
      const section = tree?.sections.find((s) => s.kind === 'claims')
      const claims: Block[] = []
      function collect(node: Block) {
        if (node.kind === 'claim') claims.push(node)
        else node.children.forEach(collect)
      }
      if (section) collect(section)
      const index = claims.findIndex(
        (c) => c.attributes.label_source === 'inline' && paths.includes(c.source_path),
      )
      const page = Number(claims[index]?.attributes.pdf_page)
      if (Number.isSafeInteger(page) && page > 0) pdfPage = page
      if (index > 0 && section?.attributes.declared_count) {
        const previous = Number(claims[index - 1].label)
        const label = claims[index].label
        messages.add(
          `The electronic source lists ${section.attributes.declared_count} claims and groups claims ${previous} and ${label} together. The reader separates them at the bold ${label}. Verify the boundary${pdfPage ? ' on PDF page ' + pdfPage : ''} before quoting.`,
        )
      } else
        messages.add('An inline claim number may start a separate claim. Check the published PDF.')
    } else if (code === 'incomplete_claim') {
      const claims = tree?.sections.find((s) => s.kind === 'claims')?.children ?? []
      const affected = claims.filter((n) => n.kind === 'claim' && paths.includes(n.source_path))
      if (!affected.length)
        messages.add('The electronic claims are incomplete. Check the published PDF.')
      for (const claim of affected) {
        const page = Number(claim.attributes.pdf_page)
        if (Number.isSafeInteger(page) && page > 0) pdfPage = page
        messages.add(
          'Claim ' +
            claim.label +
            ' is missing text in the electronic source. Use ' +
            (pdfPage ? 'PDF page ' + pdfPage : 'the published PDF') +
            ' for the complete claim.',
        )
      }
    } else if (code === 'check_list_label') {
      const nums = paths.map((p) => labels.get(p)).filter(Boolean)
      const list = nums.length
        ? ' ' + nums.slice(0, 8).join(', ') + (nums.length > 8 ? '…' : '')
        : ''
      messages.add(
        'The source uses list items for some paragraphs. Verify paragraph numbers' +
          list +
          ' against the PDF before citing them.',
      )
      details.push('Inferred paragraph labels: ' + nums.join(', '))
    } else if (code === 'unsupported_element') {
      const tags = new Map<string, string[]>()
      for (const path of paths) {
        const tag =
          path
            .split('/')
            .pop()
            ?.replace(/\[\d+\]$/, '') ?? 'unknown'
        const hits = tags.get(tag) ?? []
        hits.push(path)
        tags.set(tag, hits)
      }
      const equations = paths.filter((p) => /\/math(?:\[\d+\])?\//.test(p)).length
      if (equations)
        messages.add(
          'Some equation formatting is unsupported. Check symbols, limits and alignment in the PDF before relying on a formula.',
        )
      const chemistry = paths.filter((p) => /\/chemistry(?:\[\d+\])?(?:\/|$)/.test(p)).length
      if (chemistry && !groups.has('missing_structure_image') && !groups.has('chemical_image_reference'))
        messages.add(
          'Some chemical structures are supplied as images and are missing from the text pane. Check the PDF before quoting or copying formulas.',
        )
      if (!paths.length || equations + chemistry < paths.length || (chemistry && groups.has('chemical_image_reference')))
        messages.add(
          'The reader cannot display some source elements reliably. Check the PDF for missing text or formatting.',
        )
      for (const [tag, locations] of tags)
        details.push('Element ' + tag + ' × ' + locations.length + ' — ' + locations[0])
    } else if (Object.hasOwn(sections, code)) {
      if (
        code === 'missing_section' &&
        paths.includes('abstract') &&
        paths.includes('claims') &&
        tree?.sections.some((s) => s.kind === 'description')
      ) {
        messages.add(
          'The source supplies one description without separate abstract or claims sections. Claims may appear at the end of the text.',
        )
        for (const name of paths.filter((p) => p !== 'abstract' && p !== 'claims'))
          messages.add('The source lacks a separate ' + name + ' section.')
      } else
        for (const name of paths.length ? paths : ['document'])
          messages.add(
            sections[code] + ' ' + name + ' section.' + (doc.pdf ? ' Check the PDF.' : ''),
          )
    } else
      messages.add(
        explanations[code] ??
          'The reader could not verify part of the document. Check the PDF before quoting.',
      )
    details.push(
      code +
        ' × ' +
        (paths.length || 'unknown') +
        (examples.length ? ' — ' + examples.join(', ') : ''),
    )
  }
  const pdfErrors: Record<string, string> = {
    ConflictingEdition: `The reader couldn’t match the number and date on the PDF cover to ${doc.edition}. The PDF and drawings are hidden to avoid showing the wrong document.`,
    wo_limited: 'PDF retrieval was rate limited. Retry later to check for the PDF.',
    unverified_wo: 'The WO PDF cover could not be matched to the publication number, kind and date. The PDF is withheld.',
    unverified_ep: 'The EPO PDF cover could not be matched to this edition and date. PDF and drawings are withheld.',
    InvalidPdf: 'The downloaded file is not a complete PDF.',
    UnrecognizedHeader:
      'The patent number could not be verified in the expected first-page location.',
    HTTPStatusError: 'The public PDF source rejected the download.',
    RemoteProtocolError: 'The PDF source interrupted the download. Retry to retrieve and verify the PDF.',
    ReadTimeout: 'The PDF download timed out.',
    ConnectTimeout: 'The connection to the PDF source timed out.',
    ConnectError: 'The reader could not connect to the PDF source.',
    CalledProcessError: 'Local PDF processing failed before the document could be verified.',
  }
  const missing: Record<string, string> = {
    text: 'Structured text is unavailable. Use the PDF if available.',
    metadata: 'Bibliographic details are unavailable. Check the cover page.',
    pdf: pdfErrors[pdfProblem] ?? 'The reader could not obtain a verified PDF for this edition.',
    drawings:
      doc.edition.startsWith('WO') ? 'Drawing sheets have not been verified separately. View them in the PDF pane.' :
      doc.errors.drawings === 'UnsupportedDrawingLayout'
        ? 'The PDF page layout is unsupported for drawing extraction. View the drawings in the PDF pane.'
        : 'The reader could not obtain verified drawing sheets. This does not establish that the document has no drawings.',
  }
  for (const [key, state] of Object.entries(doc.status)) {
    if (state === 'missing' && ((preview && key === 'pdf') || (key === 'drawings' && !doc.pdf)))
      continue
    if (state === 'missing') messages.add(missing[key] ?? 'Part of the document is unavailable.')
    if (state === 'review') {
      if (key === 'metadata')
        messages.add('Some bibliographic details are missing. Verify them on the cover page.')
      if (key === 'drawings')
        messages.add(
          'The drawing sequence could not be verified. Check the full PDF for missing or out-of-order sheets.',
        )
      if (key === 'text' && !groups.size)
        messages.add('Some text could not be verified. Compare it with the PDF.')
    }
  }
  const gap = doc.pdf?.pageGap
  if (gap) details.push(
    `PDF pages ${gap.beforePage} and ${gap.afterPage} show printed pages ${gap.beforePrinted} and ${gap.afterPrinted}. Completeness unverified.`,
  )
  if (doc.drawings?.warning) details.push(doc.drawings.warning)
  for (const [key, value] of Object.entries(doc.errors)) {
    details.push(key + ' — ' + value)
    if (key === 'odp') {
      if (value === 'conflict')
        messages.add('The USPTO response could not be verified. Check the saved edition against the PDF.')
      else if (value === 'cached_html')
        messages.add('This local edition uses saved Google Patents HTML.')
      else if (value === 'no_xml')
        messages.add('No matching USPTO XML was available. The local reader tried the anonymous source.')
      else
        messages.add('USPTO XML retrieval is unavailable. Check the local session before retrying.')
    } else if (key === 'refresh')
      messages.add('The update failed. The previous saved edition is still displayed.')
    else if (value === 'missing_or_corrupt')
      messages.add('A cached file is missing or damaged. Retry while online to download it again.')
    else if (!messages.size || doc.status[key] === 'ready')
      messages.add('The reader could not update all files. Retry to check the sources again.')
  }
  if (!messages.size) return
  const date = doc.metadata?.publication_date
  const dated =
    preview ||
    doc.status.pdf === 'missing' ||
    doc.status.drawings === 'review' ||
    doc.status.drawings === 'missing' ||
    groups.has('historical_transcription') ||
    groups.has('missing_section')
  const lines = [...messages]
  if (dated)
    lines[0] = (date ? 'Published ' + date : 'Publication date unavailable') + ' · ' + lines[0]
  return {
    doc,
    pdfPage,
    stage: groups.has('chemical_image_reference') && groups.size === 1 && !doc.pdf
      ? 'Document retrieval and validation'
      : groups.size ? 'Document normalization and display' : 'Document retrieval and validation',
    action: 'Open this edition by number and inspect the warning and the affected content.',
    expected:
      'Preserve source wording, numbering and formatting. Identify any remaining uncertainty accurately.',
    messages: lines,
    details,
  }
}

// Only carry an identifier, never a pasted URL query, fragment or arbitrary free text.
export function safeIdentifier(input: string) {
  const value = input.trim()
  const id =
    value.match(/^https:\/\/patents\.google\.com\/patent\/((?:US|EP|WO)[0-9A-Z]+)(?:\/|[?#]|$)/i)?.[1] ??
    value
  return /^(?:(?:US|EP|WO)\s*)?[0-9][0-9 ,/-]*(?:\s*[AB][129]?)?$/i.test(id)
    ? id.slice(0, 50)
    : 'unrecognized input (omitted)'
}

export function report(issue: Issue, offline: boolean, privateSession = false) {
  const d = issue.doc
  const target = d?.edition ?? issue.requested
  return [
    'Cited References bug report' + (target ? ' — ' + target : ''),
    'Stage: ' + issue.stage,
    'Server: ' + (offline ? 'offline' : 'online') + ' · Reader API v1',
    privateSession
      ? 'Reproduce: Start a private session and enter the edition above. Inspect the warning there.'
      : 'Reproduce: ' + issue.action,
    'Observed: ' + issue.messages.join(' '),
    'Expected: ' + issue.expected,
    ...(d
      ? [
          'Edition: ' + d.edition,
          (privateSession ? 'Private revision: ' : 'Cache revision: ') + d.revision,
          'Artifact states: ' + JSON.stringify(d.status),
          ...(d.text
            ? ['Text processor and source SHA-256: ' + d.text.version, 'Text JSON: ' + d.text.href]
            : []),
          ...(d.pdf ? ['PDF SHA-256: ' + d.pdf.sha256] : []),
          ...(d.preview ? ['Unverified PDF preview SHA-256: ' + d.preview.sha256] : []),
          ...(privateSession ? ['Private mode saved no new revision.'] : []),
        ]
      : []),
    ...issue.details,
  ].join('\n')
}
