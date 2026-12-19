import { ChevronDown, Quote } from 'lucide-react'
import { useRef, useState } from 'react'
import {
  citedFormats,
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
  ['compact', 'Compact format', 'Use abbreviated citations', 'Use standard citations'],
] as const

export function CopyWithCitation({
  tree,
  anchors,
  index,
  notify,
}: {
  tree: DocumentTree
  anchors: Map<string, string>
  index?: Index
  notify: (message: string) => void
}) {
  const [options, setOptions] = useState(preferences)
  const menu = useRef<HTMLDivElement>(null)
  const [open, setOpen] = useState(false)
  const [unsaved, setUnsaved] = useState(false)
  function toggle(name: keyof Preferences) {
    const next = { ...options, [name]: !options[name] }
    setOptions(next)
    try {
      savePreferences(next)
      setUnsaved(false)
    } catch {
      setUnsaved(true)
    }
  }
  async function copy() {
    const selection = getSelection()
    if (!selection?.rangeCount || selection.isCollapsed || !selection.toString().trim()) {
      notify('Select patent text to copy with a citation.')
      return
    }
    const range = selection.getRangeAt(0)
    const text = selection.toString()
    const ref = reference(range, tree, anchors, index, options.compact)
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
      const mode = await writeFormats(citedFormats(range, text, tree.edition, ref, options))
      notify(
        mode === 'rich'
          ? 'Copied with citation'
          : 'Copied with citation as plain text only. Formatting and links unavailable.',
      )
    } catch {
      notify('Could not copy with citation. Check clipboard permissions.')
    }
  }
  return (
    <div className="citedCopy" onMouseDown={(e) => e.preventDefault()}>
      <button
        type="button"
        aria-label="Copy with citation"
        title="Copy selected patent text with its citation"
        onClick={copy}
      >
        <Quote aria-hidden="true" />
        <span>Copy with citation</span>
      </button>
      <button
        type="button"
        title={open ? 'Close citation options' : 'Choose citation format and options'}
        aria-label="Citation options"
        aria-expanded={open}
        popoverTarget="citationOptions"
        onClick={(e) => {
          const rect = e.currentTarget.getBoundingClientRect()
          if (menu.current) {
            menu.current.style.left =
              Math.max(8, Math.min(innerWidth - 270, rect.right - 254)) + 'px'
            menu.current.style.top =
              Math.max(8, Math.min(innerHeight - 225, rect.bottom + 6)) + 'px'
          }
        }}
      >
        <ChevronDown />
      </button>
      <div
        id="citationOptions"
        ref={menu}
        popover="auto"
        onToggle={(e) => setOpen(e.currentTarget.matches(':popover-open'))}
        role="group"
        aria-label="Citation format"
      >
        <strong>Copy with citation</strong>
        {settings.map(([key, label, enable, disable]) => {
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
                onChange={() => toggle(key)}
              />
              {label}
            </label>
          )
        })}
        <small>
          {privateMode
            ? 'Private tab only. Links are off.'
            : unsaved
              ? 'Browser storage unavailable. Changes are temporary.'
              : 'Saved in this browser.'}
        </small>
      </div>
    </div>
  )
}
