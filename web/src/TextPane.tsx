import { CopyWithCitation } from './CopyWithCitation'
import { ClaimTree } from './ClaimTree'
import { FamilyDiagram } from './FamilyDiagram'
import { relatedApplications } from './relatedApplications'
import { privateMode } from './private'
import { FigureJump } from './figures'
import { MarginGuide } from './folio/MarginGuide'
import type { Index } from './folio/reader'
import { useMouseCopy } from './useMouseCopy'
import { contentRange, formats, selectRange, writeFormats } from './clipboard'
import { Reuse, ReuseContext } from './Reuse'
import { IssueBanner } from './IssueBanner'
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
    ['Publication date', meta.application_publication_date],
    ['Grant date', meta.grant_date],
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
          Applicant{meta.applicant_from_filing && ' (filed by)'}
        </dt>
        <dd>{meta.applicants?.join(', ') || 'Not listed'}</dd>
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
function render(n: Block): React.ReactNode {
  return renderBlock(n, 'plain')
}
function renderBlock(n: Block, mode: 'plain' | 'literal' | 'grouped' | 'preview'): React.ReactNode {
  if (n.attributes.missing_structure === 'true')
    return (
      <span
        key={n.id}
        className="missingStructure"
        role="img"
        aria-label="Chemical structure missing from text. Check the published PDF."
      />
    )
  if (n.kind === 'math') return renderMath(n)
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
  const children = n.children.map((child) => renderBlock(child, mode))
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
        {mode !== 'preview' && <Reuse id={n.id} name={name} compact />}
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

function ParagraphJump({ section, jump }: { section: Block; jump: (id: string) => void }) {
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
        title="Enter a paragraph number and press Enter"
        aria-label="Paragraph number"
        placeholder="¶ No."
        inputMode="numeric"
        onFocus={(e) => e.currentTarget.select()}
        onChange={(e) => e.currentTarget.setCustomValidity('')}
        onKeyDown={(e) => {
          if (e.key === 'Enter') go()
        }}
      />
      <label className="picker" title="Jump to paragraph">
        <ChevronDown />
        <select
          title="Choose a numbered paragraph"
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
      <button title="Go to paragraph" onClick={() => go()}>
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

export function ReadingPreview({ tree, preview }: EarlyText) {
  return (
    <main>
      <div className="pane" style={{ flex: 1 }}>
        <nav className="tools tabs" aria-label="Provisional text sections">
          {tree.sections.map((s) => (
            <button key={s.id} type="button" title={'Read the provisional ' + s.kind}
              onClick={() => document.getElementById(s.id)?.scrollIntoView({ block: 'start' })}>
              {s.kind}
            </button>
          ))}
        </nav>
        <div className="scroll reading" data-early="" tabIndex={0} aria-label="Provisional text">
          <article style={{ fontSize: 16 }}>
            <div className="byline">{tree.edition} · Google Patents</div>
            <h1>{preview.title || tree.edition}</h1>
            {tree.diagnostics.length > 0 && (
              <p role="note">Source warnings detected. Check the completed text before quoting.</p>
            )}
            {tree.sections.map((s) => (
              <section key={s.id} id={s.id}>
                <h2>{s.attributes.title || s.kind}</h2>
                {s.children.map((child) => renderBlock(child, 'preview'))}
              </section>
            ))}
          </article>
        </div>
      </div>
    </main>
  )
}

// Match a visible block across the change in pane width. Avoid guessing after a text correction.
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
  tree,
  guide,
  index,
}: {
  doc: Manifest
  tree?: DocumentTree
  guide?: Index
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
  const related = useMemo(
    () => relatedApplications(tree?.sections.find((s) => s.kind === 'description')),
    [tree],
  )
  const meta = doc.metadata
  return (
    <ReuseContext.Provider value={perform}>
      <nav className="tools tabs" aria-label="Document sections">
        {sections.map((s) => (
          <Fragment key={s.id}>
            <button title={'Go to the start of the ' + s.kind} aria-current={active === s.kind} onClick={() => jump(s.id)}>
              {s.kind}
            </button>
            <JumpMenu section={s} jump={jump} />
            {s.kind === 'description' && <ParagraphJump section={s} jump={jump} />}
          </Fragment>
        ))}
        <span className="grow" />
        {tree && <CopyWithCitation inventor={meta?.inventors?.[0]} tree={tree} anchors={anchors.byId} index={index} notify={setFeedback} />}
        <button title={'Text size · ' + (size === 22 ? 'Reset to 16 px' : 'Increase to ' + (size + 2) + ' px')} onClick={() => setSize(size === 22 ? 16 : size + 2)}>
          Aa
        </button>
      </nav>
      {link?.initial.text && !anchors.byName.has(link.initial.text) && (
        <span className="previewLabel" role="alert">The linked text location is unavailable.</span>
      )}
      {issue && <IssueBanner issue={issue} dismiss={() => setIssue(undefined)} />}
      <div className="reuseStatus" role="status">
        {feedback}
      </div>
      <div
        className="scroll reading"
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
          onPointerDown={privateMode ? undefined : startSelection}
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
              {doc.edition}
            </button>
          </div>
          <h1>{meta?.title || doc.edition}</h1>
          {doc.text?.version.startsWith('local-odp-') && (
            <p>
              {doc.text.version.endsWith(':google-fallback')
                ? 'Google Patents text unavailable · Using USPTO XML text and bibliography'
                : 'Local preview · USPTO XML text and bibliography'}
            </p>
          )}
          {doc.text?.version.startsWith('redbook-') && (
            <p>Offline preview · USPTO XML text · Bibliography from saved Google Patents HTML</p>
          )}
          {meta && <Bibliography meta={meta} />}
          {related.length > 0 && (
            <details className="relatedApplications">
              <summary title="Show or hide the application family tree">Related applications</summary>
              <FamilyDiagram edition={doc.edition} excerpts={related} />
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
            </details>
          )}
          {sections.map((s) => (
            <section key={s.id} id={s.id}>
              <div className="sectionHeading">
                <h2>{s.attributes.title || s.kind}</h2>
                <Reuse id={s.id + '-body'} name={s.kind === 'claims' ? 'all claims' : s.kind} />
              </div>
              {s.kind === 'claims' && <ClaimTree section={s} jump={jump} />}
              <div id={s.id + '-body'}>{s.children.map(render)}</div>
            </section>
          ))}
          {!sections.length && <p>Structured text unavailable. Check the published PDF.</p>}
          {!privateMode && doc.html && (
            <a title="Open the source in Google Patents in a new tab" className="source" target="_blank" rel="noreferrer" href={doc.html.url}>
              Source on Google Patents <ExternalLink size={14} />
            </a>
          )}
        </article>
        {guide && <MarginGuide index={guide} />}
      </div>
    </ReuseContext.Provider>
  )
}
