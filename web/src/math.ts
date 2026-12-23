import { createElement as h, type ReactNode } from 'react'
import type { Block } from './model'

const native = new Set(
  'mi mo mn mtext mrow msub msup msubsup mfrac mtr mtd mtable mspace msqrt mroot mover munder munderover mstyle mpadded'.split(
    ' ',
  ),
)

// Provider figure links can wrap part of an identifier, or even several operands.
// Keep these wrappers in the audit tree but never count them as math operands.
function unwrap(nodes: Block[]): Block[] {
  return nodes.flatMap((n) => (n.kind === 'figure_reference' ? unwrap(n.children) : [n]))
}

function emptyPadding(n: Block): boolean {
  if (n.kind === 'text') return !n.text.trim()
  return ['mtext', 'mi', 'mrow'].includes(n.attributes.operator) && n.children.every(emptyPadding)
}

function expression(n: Block, align = 'center'): ReactNode {
  if (n.kind === 'text') return n.text
  const a = n.attributes
  const op = n.kind === 'math' ? 'math' : a.operator
  const key = n.id
  const nodes = unwrap(n.children)
  const token = ['mi', 'mn', 'mo', 'mtext'].includes(op)
  const args = token ? nodes : nodes.filter((child) => child.kind !== 'text' || child.text.trim())
  // Scanned-publication HTML sometimes has a third, empty operand after
  // a complete fraction or script. Preserve empty bases in the first slot.
  if (['mfrac', 'msub', 'msup'].includes(op) && args.length === 3 && emptyPadding(args[2])) args.pop()
  const alignment = args[0]?.attributes.operator === 'maligngroup' ? 'left' : (a.columnalign ?? align)
  const children = args.map((child) => expression(child, alignment))
  if (op === 'math') return h('math', { key, id: key }, ...children)
  if (op === 'mfenced') {
    // Expand legacy fences explicitly. An empty attribute is an intentional open side.
    const separators = Array.from((a.separators ?? ',').replace(/\s/g, ''))
    const parts: ReactNode[] = []
    if (a.open !== '') parts.push(h('mo', { fence: 'true' }, a.open ?? '('))
    children.forEach((child, i) => {
      if (i && separators.length)
        parts.push(h('mo', { separator: 'true' }, separators[Math.min(i - 1, separators.length - 1)]))
      parts.push(child)
    })
    if (a.close !== '') parts.push(h('mo', { fence: 'true' }, a.close ?? ')'))
    return h('mrow', { key }, ...parts)
  }
  // A leading group sets the containing cell's alignment. In a trailing
  // subscript an empty mark occupies the base without adding a glyph.
  if (op === 'maligngroup' && emptyMarker(n)) return null
  if (op === 'malignmark' && emptyMarker(n)) return h('mrow', { key })
  if (op === 'msub' && args.length === 1) return h('mrow', { key }, ...children)
  if (op === 'msup' && args.length === 1) children.unshift(h('mrow'))
  const props: Record<string, unknown> = { key }
  if (op === 'mspace') {
    props.width = a.width
    props.height = a.height
  }
  if (op === 'mstyle') {
    props.displaystyle = a.displaystyle
    props.mathsize = a.mathsize
    props.mathvariant = a.mathvariant
    if (a.mathvariant === 'bold') props.style = { fontWeight: 'bold' }
  }
  if (op === 'mi' && a.mathvariant === 'normal') props.mathvariant = 'normal'
  if (op === 'mo') props.stretchy = a.stretchy
  if (op === 'mtd') props.style = { textAlign: alignment }
  if (op === 'mtable') {
    props.equalcolumns = a.equalcolumns
    props.equalrows = a.equalrows
  }
  return h(native.has(op) ? op : 'mrow', props, ...children)
}

function emptyMarker(n: Block) {
  return n.children.every((child) => child.kind === 'text' && !child.text.trim())
}

export function renderMath(n: Block) {
  return h('span', { className: 'equation', key: n.id }, expression(n))
}
