import type { Block } from './model'

// Keep section boundaries even when a heading is nested in a summary or list.
function* blocks(parent: Block): Generator<Block> {
  for (const child of parent.children) {
    if (child.kind === 'text' && !child.text.trim()) continue
    if (['group', 'list', 'item', 'summary', 'ordered_list'].includes(child.kind))
      yield* blocks(child)
    else yield child
  }
}

function wording(block: Block): string {
  if (block.kind === 'text') return block.text
  if (block.kind === 'break') return '\n'
  return block.children.map(wording).join('')
}

const heading =
  /^(?:cross references?(?: to (?:other |related |prior )?(?:patent )?applications?)?|related (?:patent )?applications?(?: data)?|priority claims?|claims? of priority)$/
const opening =
  /^(?:this (?:patent )?application|the present application|this) (?:is (?:a |an )?(?:continuation(?: in part)?|divisional|division|national (?:stage|phase)) of|claims (?:the )?(?:priority|benefit) (?:of|to|from|under))\b/

export function relatedApplications(description?: Block) {
  const excerpts: { id: string; label: string | null; text: string }[] = []
  if (!description) return excerpts
  let headed = false
  for (const block of blocks(description)) {
    const text = wording(block).trim()
    const key = text.toLowerCase().replace(/[-‐‑–—\s]+/g, ' ').replace(/[.:]$/, '')
    if (block.kind === 'heading' && !headed && !excerpts.length && heading.test(key)) {
      headed = true
      continue
    }
    if (block.kind !== 'paragraph' || !text || (!headed && !opening.test(key))) break
    if (/^(?:none|not applicable|n\/?a)$/.test(key)) break
    excerpts.push({ id: block.id, label: block.label, text })
  }
  return excerpts
}
