import { ChevronDown, Quote } from 'lucide-react'
import { ImageCopyNote } from './Reuse'
import { useContext, useEffect, useRef, useState } from 'react'
import {
  citedFormats,
  customName,
  saveName,
  surname,
  type CitationStyle,
  preferences,
  reference,
  savePreferences,
  type Preferences,
} from './citedCopy'
import { writeFormats } from './clipboard'
import type { Index } from './folio/reader'
import type { DocumentTree } from './model'
import { privateMode } from './private'

const settings = [
  ['quotes', 'Quotation marks', 'Add quotation marks', 'Omit quotation marks'],
  ['kind', 'Kind code', 'Include the kind code, such as B2 or A1', 'Omit the kind code'],
  [
    'links',
    'Hyperlink citation',
    'Link the citation to the passage in rich text',
    'Copy without a hyperlink',
  ],
  ['symbol', 'Paragraph symbol (¶)', 'Add ¶ to paragraph references', 'Omit the paragraph symbol'],
  [
    'number',
    'Document number',
    'Include the publication or patent number',
    'Omit the optional document number',
  ],
] as const

export function CopyWithCitation({
  pending,
  inventor,
  tree,
  anchors,
  index,
  notify,
}: {
  pending: boolean
  inventor?: string
  tree: DocumentTree
  anchors: Map<string, string>
  index?: Index
  notify: (message: string) => void
}) {
  const [options, setOptions] = useState(preferences)
  const auto = surname(inventor)
  const [custom, setCustom] = useState(() => customName(tree.edition))
  useEffect(() => {
    if (privateMode) return
    function sync(event: StorageEvent) {
      if (event.key === null || event.key === 'citationName.v1.' + tree.edition)
        setCustom(customName(tree.edition))
    }
    window.addEventListener('storage', sync)
    return () => window.removeEventListener('storage', sync)
  }, [tree.edition])
  const [nameError, setNameError] = useState(false)
  const savedRange = useRef<Range | null>(null)
  function rememberSelection() {
    const current = getSelection()
    if (!current?.rangeCount || current.isCollapsed) return
    const range = current.getRangeAt(0)
    if (document.querySelector('article')?.contains(range.commonAncestorContainer))
      savedRange.current = range.cloneRange()
  }
  function restoreSelection() {
    const range = savedRange.current
    savedRange.current = null
    if (range && !range.collapsed && range.commonAncestorContainer.isConnected) {
      const active = document.activeElement
      if (active instanceof HTMLElement && menu.current?.contains(active)) active.blur()
      getSelection()?.removeAllRanges()
      getSelection()?.addRange(range)
    }
  }
  function changeName(value: string) {
    setCustom(value)
    try {
      saveName(tree.edition, value)
      setNameError(false)
    } catch {
      setNameError(true)
    }
  }
  const menu = useRef<HTMLDivElement>(null)
  const imageNote = useContext(ImageCopyNote)
  const [open, setOpen] = useState(false)
  const [unsaved, setUnsaved] = useState(false)
  function update(next: Preferences) {
    setOptions(next)
    try {
      savePreferences(next)
      setUnsaved(false)
    } catch {
      setUnsaved(true)
    }
  }
  async function copy() {
    restoreSelection()
    const selection = getSelection()
    if (!selection?.rangeCount || selection.isCollapsed || !selection.toString().trim()) {
      notify('Select patent text to copy with a citation.')
      return
    }
    const range = selection.getRangeAt(0)
    const text = selection.toString()
    const ref = reference(range, tree, anchors, index, options.style === 'compact')
    if (!ref) {
      notify('No reliable citation for this selection. Check the PDF or use ordinary Copy.')
      return
    }
    if (
      ref.approximate &&
      !window.confirm(
        'Approximate citation ' +
          ref.label +
          ' (±1 line). Copy with the ≈ qualifier and no hyperlink?',
      )
    )
      return
    try {
      const data = citedFormats(range, text, tree.edition, ref, options, custom.trim() || auto)
      const mode = await writeFormats(data)
      const message = mode === 'rich'
        ? 'Copied with citation'
        : 'Copied with citation as plain text only. Formatting and links unavailable.'
      notify(data.missingStructure ? message + ' Chemical structure omitted. Check the PDF.' : message)
    } catch {
      notify('Could not copy with citation. Check clipboard permissions.')
    }
  }
  return (
    <div
      className="citedCopy"
      onMouseDown={(e) => {
        if ((e.target as Element).closest('select,input[type=text]')) rememberSelection()
        else e.preventDefault()
      }}
    >
      <button
        type="button"
        aria-label="Copy with citation"
        disabled={pending}
        title={pending ? 'Copy with citation after verification' : 'Copy selected patent text with its citation.' + imageNote}
        onClick={copy}
      >
        <Quote aria-hidden="true" />
        <span>Copy with citation</span>
      </button>
      <button
        type="button"
        disabled={pending}
        title={pending ? 'Citation options are available after verification' : open ? 'Close citation options' : 'Choose citation format and options'}
        aria-label="Citation options"
        aria-expanded={open}
        popoverTarget="citationOptions"
        onClick={(e) => {
          if (!open) rememberSelection()
          const rect = e.currentTarget.getBoundingClientRect()
          if (menu.current) {
            menu.current.style.left =
              Math.max(8, Math.min(innerWidth - 270, rect.right - 254)) + 'px'
            menu.current.style.top =
              Math.max(8, Math.min(innerHeight - 410, rect.bottom + 6)) + 'px'
          }
        }}
      >
        <ChevronDown />
      </button>
      <div
        id="citationOptions"
        ref={menu}
        popover="auto"
        onToggle={(e) => {
          const visible = e.currentTarget.matches(':popover-open')
          setOpen(visible)
          if (visible) rememberSelection()
          else restoreSelection()
        }}
        role="group"
        aria-label="Citation format"
      >
        <strong>Copy with citation</strong>
        <label className="citationField">
          Format
          <select
            title="Choose first inventor, standard or compact citations"
            value={options.style}
            onChange={(e) => update({ ...options, style: e.target.value as CitationStyle })}
          >
            <option value="inventor">First inventor</option>
            <option value="standard">Standard</option>
            <option value="compact">Compact</option>
          </select>
        </label>
        {options.style === 'inventor' && (
          <>
            <label className="citationField">
              Custom citation name
              <input
                type="text"
                autoComplete="off"
                spellCheck={false}
                maxLength={80}
                title="Override this edition’s name. Clear to use the automatic citation."
                placeholder={auto || 'Use document number'}
                value={custom}
                onChange={(e) => changeName(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') menu.current?.hidePopover()
                }}
              />
            </label>
            <small>
              {auto
                ? 'Automatic name: ' + auto
                : 'No clear surname. Defaulting to document number.'}
            </small>
          </>
        )}
        {settings.map(([key, label, enable, disable]) => {
          if (options.style !== 'inventor' && (key === 'symbol' || key === 'number')) return null
          const disabled = privateMode && key === 'links'
          const title = disabled
            ? 'Hyperlinks are unavailable in private tabs'
            : options[key]
              ? disable
              : enable
          return (
            <label key={key} title={title}>
              <input
                type="checkbox"
                title={title}
                checked={!disabled && options[key]}
                disabled={disabled}
                onChange={() => update({ ...options, [key]: !options[key] })}
              />
              {label}
            </label>
          )
        })}
        <small>
          {privateMode
            ? 'Private tab only. Links are off.'
            : unsaved || nameError
              ? 'Browser storage unavailable. Changes are temporary.'
              : 'Saved in this browser.'}
        </small>
      </div>
    </div>
  )
}
