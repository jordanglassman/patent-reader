import { ChemicalImage } from './Chemistry'
import { plainNumerals } from './plainNumerals'
import { FamilyNavigation, OpenFamily, WoEnabled } from './FamilyNavigation'
import { documentCopy } from './documentCopy'
import { Numeral } from './Numerals'
import { CopyWithCitation } from './CopyWithCitation'
import { ClaimTree } from './ClaimTree'
import { FamilyDiagram } from './FamilyDiagram'
import { relatedApplications } from './relatedApplications'
import { privateMode } from './private'
import { FigureJump } from './figures'
import { TextColumns } from './folio/ColumnNavigation'
import type { Index } from './folio/reader'
import { useMouseCopy } from './useMouseCopy'
import { contentRange, formats, selectRange, writeFormats } from './clipboard'
import { ImageCopyNote, Reuse, ReuseContext } from './Reuse'
import { IssueBanner, Offline } from './IssueBanner'
import type { Issue } from './issues'
import { renderMath } from './math'
import { useAnchor } from './anchor'
import { ReaderLink } from './readerLink'
import { useContext, useLayoutEffect, Fragment, createElement, useEffect, useMemo, useRef, useState } from 'react'
import { ChevronDown, ExternalLink } from 'lucide-react'
import type { Block, Manifest, DocumentTree, EarlyText } from './model'

function Bibliography({ meta }: { meta: NonNullable<Manifest['metadata']> }) {
  const [expanded, setExpanded] = useState(false)
  const names = meta.inventors
  const extra = names.length - 1
  const fields = [
    ['Application no.', meta.application_number],
    ['Filing date', meta.filing_date],
    ['Publication date', meta.application_publication_date ?? (meta.proprietors ? meta.publication_date : null)],
    ...(!meta.proprietors ? [['Grant date', meta.grant_date]] : []),
  ]
  return (
    <dl className="bibliography">
      <div className="parties">
        <dt
          title={
            meta.applicant_from_filing
              ? 'Named in the source’s “Application filed by” event'
              : undefined
          }
        >
          {meta.proprietors?.length ? 'Proprietor' : 'Applicant'}{meta.applicant_from_filing && ' (filed by)'}
        </dt>
        <dd>{meta.proprietors?.join(', ') || meta.applicants?.join(', ') || 'Not listed'}</dd>
      </div>
      <div className="parties">
        <dt>{expanded ? 'Inventors' : 'Inventor'}</dt>
        <dd>
          {(expanded ? names.join(', ') : names[0]) || 'Not listed'}
          {extra > 0 && (
            <button title={expanded ? 'Show only the first inventor' : 'Show all inventors'} type="button" aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>
              {expanded ? 'Show less' : '+' + extra + ' more'}
              <ChevronDown size={14} aria-hidden="true" />
            </button>
          )}
        </dd>
      </div>
      {fields.map(([label, value]) => (
        <div key={label}>
          <dt>{label}</dt>
          <dd>{value || 'Not listed'}</dd>
        </div>
      ))}
    </dl>
  )
}

const tags: Record<string, string> = {
  heading: 'h3',
  claim_part: 'div',
  preamble: 'div',
  bold: 'b',
  italic: 'i',
  underline: 'u',
  subscript: 'sub',
  superscript: 'sup',
  preformatted: 'pre',
  table_head: 'thead',
  table_body: 'tbody',
  table_foot: 'tfoot',
  row: 'tr',
  cell: 'td',
  header_cell: 'th',
  list: 'div',
  ordered_list: 'ol',
  item: 'div',
  math: 'math',
  summary: 'div',
  drawing_description: 'div',
}
function claimName(n: Block) {
  return 'Claim ' + (n.label ?? '').replace(/\b0+(?=\d)/g, '')
}

// Keep literal runs and inline emphasis intact for Folio and clipboard ranges.
function referenceText(text: string, grouped = false): React.ReactNode {
  const pattern = grouped ? /\b(\d{1,3}[a-z]?)\b/gi : /\bfig(?:ure)?s?\.?\s*(\d{1,3}[a-z]?)\b/gi
  let offset = 0
  const parts: React.ReactNode[] = []
  for (const match of text.matchAll(pattern)) {
    parts.push(
      text.slice(offset, match.index),
      <FigureJump key={match.index} name={match[1]}>
        {match[0]}
      </FigureJump>,
    )
    offset = match.index + match[0].length
  }
  return offset ? [...parts, text.slice(offset)] : text
}
function descriptionText(n: Block, previous?: Block): React.ReactNode {
  const hits = plainNumerals(n.text, previous)
  if (!hits.length) return referenceText(n.text)
  const parts: React.ReactNode[] = []
  let start = 0
  for (const { offset, value } of hits) {
    parts.push(
      <Fragment key={offset}>
        {referenceText(n.text.slice(start, offset))}
        <Numeral value={value}>{value}</Numeral>
      </Fragment>,
    )
    start = offset + value.length
  }
  return [...parts, referenceText(n.text.slice(start))]
}

function render(n: Block): React.ReactNode {
  return renderBlock(n, 'plain')
}
function renderBlock(n: Block, mode: 'plain' | 'literal' | 'grouped' | 'preview' | 'description', previous?: Block): React.ReactNode {
  if (n.kind === 'illustration' && n.attributes.png)
    return <img key={n.id} alt="Abstract drawing" style={{ display: 'block', maxWidth: '100%' }}
      src={'data:image/png;base64,' + n.attributes.png} />
  const symbol = n.kind === 'unsupported' && n.attributes.id?.startsWith('CUSTOM-CHARACTER-')
  if (n.attributes.missing_structure === 'true' || symbol)
    return <ChemicalImage key={n.id} path={n.source_path} symbol={!!symbol} />
  if (n.kind === 'math') return renderMath(n)
  if (mode === 'description' && n.kind === 'text') return descriptionText(n, previous)
  if (n.kind === 'text')
    return mode === 'literal' || mode === 'preview' ? n.text : referenceText(n.text, mode === 'grouped')
  if (n.kind === 'break') return <br key={n.id} />
  // A claim cross-reference is inline even if the provider nests a block inside it.
  if (n.kind === 'claim_reference')
    return (
      <span key={n.id} id={n.id} className="claim_reference">
        {n.children.map((child) =>
          child.kind === 'claim_part' ? child.children.map(render) : render(child),
        )}
      </span>
    )
  if (n.kind === 'figure_link' && mode !== 'preview') {
    const text = headingText(n).trim()
    const single = /^fig(?:ure)?s?\.?\s*(\d{1,3}[a-z]?)$/i.exec(text)
    const group =
      /^fig(?:ure)?s?\.?\s*\d{1,3}[a-z]?(?:(?:\s*(?:,|and|or|to|through|[-–—])\s*)+\d{1,3}[a-z]?)+$/i.test(
        text,
      )
    const content = n.children.map((child) =>
      renderBlock(child, single ? 'literal' : group ? 'grouped' : 'plain'),
    )
    return (
      <span key={n.id} id={n.id} className={n.kind}>
        {single ? <FigureJump name={single[1]}>{content}</FigureJump> : content}
      </span>
    )
  }
  const innerMode = mode === 'description' && ['table', 'heading', 'superscript', 'subscript', 'preformatted', 'bold', 'figure_reference'].includes(n.kind) ? 'plain' : mode
  const children = n.children.map((child, i) => renderBlock(child, innerMode, n.children[i - 1]))
  if (mode === 'description' && n.kind === 'bold' && n.children.every(c => c.kind === 'text')) {
    const value = headingText(n).trim()
    if (/^\d{1,5}[a-z]?$/i.test(value))
      return <b key={n.id} id={n.id} className="bold"><Numeral value={value}>{children}</Numeral></b>
  }
  if (n.kind === 'small_caps') {
    // The source can already be uppercase, with full-size initials outside the tag.
    // Keep the literal characters intact for selection, copying and Folio offsets.
    const text = headingText(n)
    const style = text === text.toUpperCase() ? { fontSize: '75%' } : { fontVariant: 'small-caps' }
    return (
      <span key={n.id} id={n.id} className="small_caps" style={style}>
        {children}
      </span>
    )
  }
  if (n.kind === 'table')
    return (
      <div className="table" key={n.id}>
        <table>{children}</table>
      </div>
    )
  const a = n.attributes
  const tag = Object.hasOwn(tags, n.kind) ? tags[n.kind] : 'span'
  const spans = ['td', 'th'].includes(tag)
    ? { rowSpan: Number(a.rowspan || 1), colSpan: Number(a.colspan || 1) }
    : {}
  if (n.kind === 'claim' || n.kind === 'paragraph') {
    const name = n.kind === 'claim' ? claimName(n) : n.label ? 'paragraph ' + n.label : 'paragraph'
    return (
      <div className="copyRow" key={n.id}>
        <Reuse id={n.id} name={name} compact />
        <div className={n.kind} id={n.id}>
          {mode !== 'preview' && n.kind === 'paragraph' && n.label && <span className="label">{n.label} </span>}
          {children}
        </div>
      </div>
    )
  }
  return createElement(tag, { ...spans, key: n.id, id: n.id, className: n.kind }, children)
}

function* descendants(n: Block, kind: string): Generator<Block> {
  for (const child of n.children) {
    if (child.kind === kind) yield child
    yield* descendants(child, kind)
  }
}

function headingText(n: Block): string {
  if (n.kind === 'break') return ' '
  return n.kind === 'text' ? n.text : n.children.map(headingText).join('')
}

function paragraphNumber(value: string) {
  const match = /^(?:\[(\d+)\]|(\d+))$/.exec(value.trim().replace(/^¶\s*/, ''))
  return match && (match[1] ?? match[2]).replace(/^0+(?=\d)/, '')
}

function ParagraphJump({ section, jump, pending }: { section: Block; jump: (id: string) => void; pending: boolean }) {
  const input = useRef<HTMLInputElement>(null)
  const options = useMemo(
    () =>
      Array.from(descendants(section, 'paragraph')).flatMap((n) => {
        const number = paragraphNumber(n.label ?? '')
        return number ? [{ number, label: n.label!, id: n.id }] : []
      }),
    [section],
  )
  if (!options.length) return null
  const waiting = pending ? 'Paragraph navigation is available after verification' : undefined

  function go(target?: (typeof options)[number]) {
    const field = input.current!
    if (!target) {
      const number = paragraphNumber(field.value)
      const matches = options.filter((o) => o.number === number)
      if (matches.length !== 1) {
        field.setCustomValidity(
          matches.length
            ? 'Repeated number. Choose a paragraph from the list.'
            : 'Enter a paragraph number listed for this document.',
        )
        field.reportValidity()
        return
      }
      target = matches[0]
    }
    field.setCustomValidity('')
    field.value = target.label
    jump(target.id)
  }

  return (
    <div className="paragraphJump">
      <input
        ref={input}
        disabled={pending}
        title={waiting ?? 'Enter a paragraph number and press Enter'}
        aria-label="Paragraph number"
        placeholder="¶ No."
        inputMode="numeric"
        onFocus={(e) => e.currentTarget.select()}
        onChange={(e) => e.currentTarget.setCustomValidity('')}
        onKeyDown={(e) => {
          if (e.key === 'Enter') go()
        }}
      />
      <label className="picker" title={waiting ?? 'Jump to paragraph'}>
        <ChevronDown />
        <select
          disabled={pending}
          title={waiting ?? 'Choose a numbered paragraph'}
          aria-label="Jump to paragraph"
          value=""
          onChange={(e) => go(options[e.target.selectedIndex - 1])}
        >
          <option value="" disabled>
            Jump to paragraph
          </option>
          {options.map((o) => (
            <option key={o.id} value={o.id}>
              {o.label}
            </option>
          ))}
        </select>
      </label>
      <button disabled={pending} title={waiting ?? 'Go to paragraph'} onClick={() => go()}>
        Go
      </button>
    </div>
  )
}

function JumpMenu({ section, jump }: { section: Block; jump: (id: string) => void }) {
  const claims = section.kind === 'claims'
  if (!claims && section.kind !== 'description') return null
  const label = claims ? 'Jump to claim' : 'Jump to description subsection'
  const options = Array.from(descendants(section, claims ? 'claim' : 'heading'), (n) => ({
    id: n.id,
    name: claims ? claimName(n) : headingText(n).trim().replace(/\s+/g, ' '),
  })).filter((option) => option.name)
  if (!options.length) return null
  return (
    <label className="picker" title={label}>
      <ChevronDown size={15} />
      <select title={label} aria-label={label} value="" onChange={(e) => jump(e.target.value)}>
        <option value="" disabled>
          {label}
        </option>
        {options.map(({ id, name }) => (
          <option key={id} value={id}>
            {name}
          </option>
        ))}
      </select>
    </label>
  )
}

// Match the visible block across verification, including text corrections.
export function readingPosition() {
  const pane = document.querySelector<HTMLElement>('[data-early]')
  if (!pane?.scrollTop) return
  const top = pane.getBoundingClientRect().top
  for (const item of pane.querySelectorAll<HTMLElement>('.paragraph,.claim,h3[id],.table[id]')) {
    const box = item.getBoundingClientRect()
    if (box.bottom > top && box.height)
      return { id: item.id, text: item.textContent, fraction: (top - box.top) / box.height }
  }
}

export function TextPane({
  doc,
  early,
  tree,
  index,
}: {
  doc?: Manifest
  early?: EarlyText
  tree?: DocumentTree
  index?: Index
}) {
  const { root: pane, remember } = useAnchor('h1,h2,h3,.paragraph,.claim,.table')
  const sections = tree?.sections ?? []
  const [active, setActive] = useState(sections[0]?.kind)
  const [size, setSize] = useState(16)
  const link = useContext(ReaderLink)
  const anchors = useMemo(() => {
    const byId = new Map<string, string>()
    const byName = new Map<string, string>()
    function add(id: string, name: string) {
      if (byName.has(name)) name = 'block-' + byId.size
      byId.set(id, name)
      byName.set(name, id)
    }
    for (const section of sections) {
      add(section.id, section.kind)
      const claims = section.kind === 'claims'
      let ordinal = 0
      for (const block of descendants(section, claims ? 'claim' : 'paragraph')) {
        ordinal++
        const number = paragraphNumber(block.label ?? '')
        add(block.id, number ? (claims ? 'claim-' : 'paragraph-') + number : section.kind + '-' + ordinal)
      }
    }
    return { byId, byName }
  }, [tree])
  const jumped = useRef<number | undefined>(undefined)
  function jump(id: string) {
    const target = document.getElementById(id)
    if (target && pane.current)
      pane.current.scrollTop +=
        target.getBoundingClientRect().top - pane.current.getBoundingClientRect().top - 14
    remember()
    const name = anchors.byId.get(id)
    jumped.current = name ? pane.current?.scrollTop : undefined
    if (name) link?.moveText(name)
  }
  useLayoutEffect(() => {
    const id = anchors.byName.get(link?.initial.text ?? '')
    if (id) jump(id)
    else link?.update({ text: '' })
  }, [link, anchors])
  const [feedback, setFeedback] = useState('')
  const [issue, setIssue] = useState<Issue>()
  const attempt = useRef(0)
  const selectedRange = useRef<Range | null>(null)
  function select(range: Range) {
    selectRange(range)
    selectedRange.current = range.cloneRange()
  }
  useEffect(() => {
    if (!feedback) return
    const timer = setTimeout(() => setFeedback(''), 2800)
    return () => clearTimeout(timer)
  }, [feedback])
  useEffect(
    () => () => {
      attempt.current++
    },
    [],
  )
  const [manual, setManual] = useState('')
  const imageNote = tree?.diagnostics.some(d => d.code === 'chemical_image_reference') ||
    doc?.text?.warnings.includes('chemical_image_reference')
    ? ' Chemical images are omitted from copied text. Check the PDF for structures and symbols.'
    : ''
  async function copyAll() {
    if (early || !doc || !tree) return
    const token = ++attempt.current
    setFeedback('')
    setIssue(undefined)
    setManual('')
    let text = ''
    try {
      text = documentCopy(doc, tree)
      await navigator.clipboard.writeText(text)
      if (token === attempt.current) setFeedback('Copied all available text' + (imageNote ? '.' + imageNote : ''))
    } catch {
      if (token !== attempt.current) return
      if (text) setManual(text)
      else setFeedback('Could not prepare all sections. Try copying each section separately.')
    }
  }
  function perform(id: string, name: string) {
    const target = document.getElementById(id)
    if (target) void copyRange(contentRange(target), id, name)
  }
  const startSelection = useMouseCopy((range, text) => {
    const start = range.startContainer
    const element = start instanceof Element ? start : start.parentElement
    const id = element?.closest('section')?.id ?? 'article'
    void copyRange(range, id, 'selection', text)
  })
  async function copyRange(range: Range, id: string, name: string, selectedText?: string) {
    const token = ++attempt.current
    const action =
      selectedText === undefined
        ? 'Click Copy for ' + name + '.'
        : 'Select text with the mouse in ' + id + ' and release.'
    setFeedback('')
    setIssue(undefined)
    try {
      const data = formats(range, selectedText)
      const result = await writeFormats(data)
      if (token !== attempt.current) return
      const warning = data.missingStructure ? ' Chemical structure omitted. Check the PDF.' : ''
      if (result === 'rich') setFeedback('Copied ' + name + warning)
      else
        setIssue({
          doc,
          stage: 'Copy plain text',
          action,
          expected: 'Write both rich and plain text.',
          messages: ['Copied ' + name + ' as plain text only. Formatting was unavailable.' + warning],
          details: ['Target ' + id, 'HTML clipboard format unavailable'],
        })
    } catch (e) {
      if (token !== attempt.current || !range.startContainer.isConnected) return
      if (selectedText === undefined) select(range)
      setIssue({
        doc,
        stage: 'Clipboard',
        action,
        expected: 'Copy the requested content in HTML and plain text.',
        messages: [
          'Could not copy ' +
            name +
            '. The text is selected. Press ⌘C or Ctrl+C to copy it manually.',
        ],
        details: ['Target ' + id, e instanceof Error ? e.name : 'Clipboard unavailable'],
      })
    }
  }
  const [familyOpen, setFamilyOpen] = useState(false)
  const related = useMemo(
    () => tree && /^(EP|WO)/.test(tree.edition) ? [] : relatedApplications(tree?.sections.find((s) => s.kind === 'description')),
    [tree],
  )
  const openRelated = useContext(OpenFamily)
  const woEnabled = useContext(WoEnabled)
  const offline = useContext(Offline)
  const language = ({ en: 'English', de: 'German', fr: 'French' })[doc?.metadata?.epo_language ?? 'en']
  const meta = early?.preview.metadata ?? doc?.metadata
  const edition = early?.tree.edition ?? doc!.edition
  return (
    <ImageCopyNote.Provider value={imageNote}>
    <ReuseContext.Provider value={early ? null : perform}>
      <nav className="tools tabs" aria-label="Document sections">
        {sections.map((s) => (
          <Fragment key={s.id}>
            <button title={'Go to the start of the ' + s.kind} aria-current={active === s.kind} onClick={() => jump(s.id)}>
              {s.kind}
            </button>
            <JumpMenu section={s} jump={jump} />
            {s.kind === 'description' && <ParagraphJump pending={!!early} section={s} jump={jump} />}
          </Fragment>
        ))}
        <span className="grow" />
        {index && <TextColumns index={index} pane={pane} />}
        {!!sections.length && (
          <button type="button" className="copyAll" disabled={!!early}
              title={early ? 'Copy all text after verification' : 'Copy front matter and all available sections as plain text for pasting into an LLM.' + imageNote}
              onClick={copyAll}>
            Copy all
          </button>
        )}
        {tree && edition.startsWith('US') && <CopyWithCitation pending={!!early} inventor={meta?.inventors?.[0]} tree={tree} anchors={anchors.byId} index={index} notify={setFeedback} />}
        <button title={'Text size · ' + (size === 22 ? 'Reset to 16 px' : 'Increase to ' + (size + 2) + ' px')} onClick={() => setSize(size === 22 ? 16 : size + 2)}>
          Aa
        </button>
      </nav>
      {link?.initial.text && !anchors.byName.has(link.initial.text) && (
        <span className="previewLabel" role="alert">The linked text location is unavailable.</span>
      )}
      {issue && <IssueBanner issue={issue} dismiss={() => setIssue(undefined)} />}
      {manual && (
        <div className="manualDocument" role="group" aria-label="Manual document copy">
          Clipboard unavailable. Press ⌘C or Ctrl+C to copy the selected text.
          <button type="button" title="Close manual document copy" onClick={() => setManual('')}>Close</button>
          <textarea readOnly aria-label="All document text" title="Select and copy the complete plain text"
            autoFocus onFocus={e => e.currentTarget.select()} value={manual} />
        </div>
      )}
      <div className="reuseStatus" role="status">
        {feedback}
      </div>
      <div
        className="scroll reading"
        data-early={early ? '' : undefined}
        aria-label={early ? 'Unverified text' : 'Document text'}
        tabIndex={0}
        ref={pane}
        onScroll={(e) => {
          const item = remember()
          if (link && e.currentTarget.scrollTop !== jumped.current) {
            jumped.current = undefined
            const id = item?.closest('.claim')?.id || item?.id
            const section = item?.closest('section')?.id
            link.moveText(anchors.byId.get(id || '') ?? anchors.byId.get(section || '') ?? '', e.currentTarget.scrollTop)
          }
          const top = e.currentTarget.getBoundingClientRect().top + 36
          const at = sections.filter(
            (s) => (document.getElementById(s.id)?.getBoundingClientRect().top ?? Infinity) <= top,
          )
          setActive(at.at(-1)?.kind ?? sections[0]?.kind)
        }}
      >
        <article
          onPointerDown={privateMode || early ? undefined : startSelection}
          style={{ fontSize: size }}
          onCopy={(event) => {
            const selection = window.getSelection()
            if (!selection?.rangeCount || selection.isCollapsed) return
            const range = selection.getRangeAt(0)
            if (!event.currentTarget.contains(range.commonAncestorContainer)) return
            // Preserve the browser's normal behavior for arbitrary partial selections.
            const chosen = selectedRange.current
            if (
              !chosen ||
              range.compareBoundaryPoints(Range.START_TO_START, chosen) !== 0 ||
              range.compareBoundaryPoints(Range.END_TO_END, chosen) !== 0
            )
              return
            const data = formats(range)
            if (!data.plain) return
            event.clipboardData.setData('text/plain', data.plain)
            event.clipboardData.setData('text/html', data.html)
            event.preventDefault()
          }}
        >
          <div className="byline">
            <button title="Return to the top of the document"
              onClick={() => {
                pane.current!.scrollTop = 0
              }}
            >
              {edition}
            </button>
            {early && (
              <span className="verification" role="status" title="Wait for verification before citing this text">
                {tree?.diagnostics.some(d => d.code !== 'chemical_image_reference') ? 'Source warnings · ' : ''}Wait before citing
              </span>
            )}
          </div>
          <h1>{meta?.title || early?.preview.title || edition}</h1>
          {doc?.text?.version.startsWith('local-odp-') && (
            <p>
              {doc.text.version.endsWith(':google-fallback')
                ? 'Google Patents text unavailable · Using USPTO XML text and bibliography'
                : 'Local preview · USPTO XML text and bibliography'}
            </p>
          )}
          {doc?.text?.version.startsWith('redbook-') && (
            <p>Offline preview · USPTO XML text · Bibliography from saved Google Patents HTML</p>
          )}
          {edition.startsWith('WO') && <p>International publication · Google Patents · {meta?.wo_source}
            {meta?.wo_translation && ' · Machine translated from ' + meta.wo_translation} · Printed citations unavailable</p>}
          {edition.startsWith('EP') && <>
            <p>European Patent Office · {offline ? 'Offline preview' : 'Local reader'}
              {tree ? ' · ' + language + ' text · Printed citations unavailable'
                : meta?.epo_bibliography_only || (offline && !doc?.text) ? ' · Bibliographic record only · No saved text, drawings or PDF' : ' · Structured text unavailable'}</p>
            {doc?.status.drawings === 'confirmed_absent' && <p>No drawing sheets in this edition.</p>}
            {meta?.related_wo && <p>Related international publication · {woEnabled && /^WO\d{10}$/.test(meta.related_wo)
              ? <button type="button" className="woLink" disabled={!openRelated}
                  title={openRelated ? 'Check the PCT application and publication date, then open ' + meta.related_wo : 'Wait for the current publication to finish opening'}
                  onClick={() => openRelated?.(meta.related_wo!)}>Open {meta.related_wo}</button>
              : <><strong>{meta.related_wo}</strong> · {offline ? 'Not available offline' : 'WO retrieval unavailable'}</>}</p>}
          </>}
          {meta && <Bibliography meta={meta} />}
          {edition.startsWith('US') && (related.length > 0 || doc?.html || early) && (
            <details className="relatedApplications" onToggle={e => setFamilyOpen(e.currentTarget.open)}>
              <summary title="Show or hide family publications and application relationships">Related applications</summary>
              {familyOpen && doc?.html && <FamilyNavigation key={doc.revision} doc={doc} />}
              {early && <p>Family links are available after verification.</p>}
              {related.length > 0 && <>
                <FamilyDiagram edition={edition} excerpts={related} />
                <details>
                  <summary title="Show or hide the original cross-reference wording">Original {related.length === 1 ? 'paragraph' : 'paragraphs'}</summary>
                  {related.map(({ id, label, text }) => (
                    <p key={id}>
                      {label && <strong>{label} </strong>}
                      {text}
                    </p>
                  ))}
                </details>
                <button title="Jump to the original cross-reference" type="button" onClick={() => jump(related[0].id)}>
                  View in description
                </button>
              </>}
            </details>
          )}
          {sections.map((s) => (
            <section key={s.id} id={s.id}>
              <div className="sectionHeading">
                <h2>{s.attributes.title || s.kind}</h2>
                <Reuse id={s.id + '-body'} name={s.kind === 'claims' ? 'all claims' : s.kind} />
              </div>
              {s.kind === 'claims' && <ClaimTree section={s} jump={jump} />}
              <div id={s.id + '-body'}>{s.children.map(child => renderBlock(child, early ? 'preview' : s.kind === 'description' ? 'description' : 'plain'))}</div>
            </section>
          ))}
          {!sections.length && !edition.startsWith('EP') && <p>Structured text unavailable. Check the published PDF.</p>}
          {!privateMode && doc?.html && (
            <a title="Open the source in Google Patents in a new tab" className="source" target="_blank" rel="noreferrer" href={doc.html.url}>
              Source on Google Patents <ExternalLink size={14} />
            </a>
          )}
        </article>
      </div>
    </ReuseContext.Provider>
    </ImageCopyNote.Provider>
  )
}
