// Selection and both clipboard formats share the same boundaries in the reader.
export function contentRange(target: HTMLElement): Range {
  const range = document.createRange()
  range.selectNodeContents(target)
  if (target.id === 'claims-body') {
    const claims = target.querySelectorAll('.claim')
    if (claims.length) {
      range.setStartBefore(claims[0])
      range.setEndAfter(claims[claims.length - 1])
    }
  }
  return range
}

export function selectRange(range: Range) {
  const selection = window.getSelection()
  if (!selection) throw new Error('No browser selection')
  selection.removeAllRanges()
  selection.addRange(range)
}

// Preserve grouping in the plain representation where MathML layout carries meaning.
function linearMath(node: Element): string {
  const terms = Array.from(node.children, linearMath)
  const [base, lower, upper] = terms
  const expected: Record<string, number> = {
    mfrac: 2,
    msub: 2,
    msup: 2,
    munder: 2,
    mover: 2,
    mroot: 2,
    msubsup: 3,
    munderover: 3,
  }
  if (expected[node.localName] && terms.length !== expected[node.localName])
    return node.textContent ?? ''
  switch (node.localName) {
    case 'mfrac':
      return '(' + base + ')/(' + lower + ')'
    case 'msub':
    case 'munder':
      return base + '_(' + lower + ')'
    case 'msup':
    case 'mover':
      return base + '^(' + lower + ')'
    case 'msubsup':
    case 'munderover':
      return base + '_(' + lower + ')^(' + upper + ')'
    case 'msqrt':
      return '√(' + terms.join('') + ')'
    case 'mroot':
      return 'root(' + lower + ', ' + base + ')'
    case 'mtable':
      return terms.join('\n')
    case 'mtr':
      return terms.join('\t')
    default:
      return terms.length ? terms.join('') : (node.textContent ?? '')
  }
}

export function formats(
  range: Range,
  selectedText?: string,
  suffix?: { citation: string; quotes: boolean; inventor: boolean; href?: string },
  wholeDocument = false,
) {
  const box = document.createElement('div')
  box.append(range.cloneContents())
  // cloneContents omits the common ancestor. Keep inline formatting even
  // when the entire selection is inside a single styled text run.
  if (selectedText !== undefined) {
    const common = range.commonAncestorContainer
    let parent = common instanceof Element ? common : common.parentElement
    while (parent?.matches('b,i,u,sub,sup,span')) {
      if (!parent.matches('span') || parent.matches('.small_caps')) {
        const wrapper = document.createElement(parent.localName)
        if (parent instanceof HTMLSpanElement) wrapper.style.cssText = parent.style.cssText
        wrapper.append(...box.childNodes)
        box.append(wrapper)
      }
      parent = parent.parentElement
    }
  }
  for (const img of box.querySelectorAll('img[alt="Abstract drawing"]'))
    img.replaceWith('[Abstract drawing omitted]')
  const missingStructure = !!box.querySelector('.chemical, .missingStructure')
  for (const image of box.querySelectorAll<HTMLElement>('.chemical')) {
    const label = image.dataset.kind === 'Chemical symbol' ? 'Chemical symbol' : 'Chemical structure'
    image.replaceWith('[' + label + ' omitted — see PDF]')
  }
  if (wholeDocument) {
    for (const gap of box.querySelectorAll('.missingStructure'))
      gap.replaceWith('[Chemical structure omitted — see PDF]')
    for (const script of box.querySelectorAll('sub,sup')) {
      if (!script.closest('math')) script.replaceWith((script.localName === 'sub' ? '_(' : '^(') + script.textContent + ')')
    }
  }
  box.querySelectorAll('.reuse,button,svg,.missingStructure').forEach((n) => n.remove())
  // Generic source wrappers can contain blocks. Avoid invalid span/div nesting
  // in external editors without dropping any text or inline formatting.
  box
    .querySelectorAll('span.group,span.equation,span.label,span.figureJump,span.numeral')
    .forEach((n) => n.replaceWith(...n.childNodes))
  for (const n of box.querySelectorAll<HTMLElement>('.claim_part .claim_part'))
    n.style.marginLeft = '1.2em'
  for (const n of box.querySelectorAll<HTMLElement>('.paragraph,.claim,.preamble'))
    n.style.marginBottom = '1em'
  for (const n of box.querySelectorAll<HTMLElement>('td,th')) {
    n.style.border = '1px solid #888'
    n.style.padding = '4px'
  }
  box.querySelectorAll('[id],[class]').forEach((n) => {
    n.removeAttribute('id')
    n.removeAttribute('class')
  })
  if (suffix && selectedText !== undefined) {
    const { citation, quotes, href } = suffix
    const reference = document.createElement(href ? 'a' : 'span')
    reference.textContent = citation
    if (href) reference.setAttribute('href', href)
    // Keep quotation marks on the same line as the text when the cloned
    // selection spans multiple paragraphs or claim parts.
    const walker = document.createTreeWalker(box, NodeFilter.SHOW_TEXT)
    let first: Element | undefined
    let last: Element | undefined
    while (walker.nextNode()) {
      const node = walker.currentNode
      if (!node.textContent?.trim()) continue
      last = node.parentElement?.closest('div,p,li,pre') ?? box
      first ??= last
    }
    if (quotes) (first ?? box).prepend('“')
    const end = last ?? box
    const separator = (quotes ? '”' : '') + (suffix.inventor ? ' ' : ' (')
    const ending = suffix.inventor ? '.' : ').'
    end.append(separator, reference, ending)
    return {
      missingStructure,
      html: box.outerHTML,
      plain: (quotes ? '“' : '') + selectedText + (missingStructure ? ' [Chemical image omitted — see PDF]' : '') + separator + citation + ending,
    }
  }
  const html = box.outerHTML
  if (selectedText !== undefined && !missingStructure) return { missingStructure, html, plain: selectedText }
  for (const n of box.querySelectorAll('math')) {
    const text = document.createElement('span')
    text.style.whiteSpace = 'pre-wrap'
    text.textContent = linearMath(n)
    n.replaceWith(text)
  }
  // Let the browser resolve block breaks, inline whitespace and tabular cells.
  box.style.cssText =
    'position:fixed;left:-100000px;top:0;width:900px;pointer-events:none;opacity:0'
  box.setAttribute('aria-hidden', 'true')
  document.body.append(box)
  try {
    return { missingStructure, html, plain: box.innerText.trim() }
  } finally {
    box.remove()
  }
}

export async function writeFormats(data: ReturnType<typeof formats>) {
  const clipboard = navigator.clipboard
  if (!data.plain) throw new Error('Empty selection')
  if (clipboard?.write && typeof ClipboardItem !== 'undefined') {
    try {
      await clipboard.write([
        new ClipboardItem({
          'text/plain': new Blob([data.plain], { type: 'text/plain' }),
          'text/html': new Blob([data.html], { type: 'text/html' }),
        }),
      ])
      return 'rich'
    } catch (error) {
      if (error instanceof DOMException && error.name === 'NotAllowedError') throw error
    }
  }
  await clipboard.writeText(data.plain)
  return 'plain'
}
