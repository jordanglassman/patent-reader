import { formats } from './clipboard'
import type { DocumentTree, Manifest } from './model'

// Use the complete bibliography, regardless of which fields are expanded in the reader.
function frontMatter({ edition, metadata: m }: Manifest) {
  const lines = ['# ' + edition + (m?.title ? ' — ' + m.title : '')]
  if (!m) return lines[0] + '\n\n[Bibliographic details unavailable]'
  const fields: [string, string | null | undefined][] = [
    ['Application number', m.application_number],
    ['Filing date', m.filing_date],
    ['Application publication date', m.application_publication_date],
    ['Grant date', m.grant_date],
    ['Proprietors at publication', m.proprietors?.join('; ')],
    ['Inventors', m.inventors.join('; ')],
    [m.applicant_from_filing ? 'Applicants at filing' : 'Applicants', m.applicants?.join('; ')],
  ]
  if (m.publication_date && ![m.grant_date, m.application_publication_date].includes(m.publication_date))
    fields.splice(2, 0, ['Publication date', m.publication_date])
  for (const [label, value] of fields) if (value) lines.push(label + ': ' + value)
  return lines.join('\n')
}

export function documentCopy(doc: Manifest, tree: DocumentTree) {
  const blocks = [frontMatter(doc)]
  const notes: string[] = []
  if (doc.edition.startsWith('WO')) {
    notes.push('International publication via Google Patents. Verify text against the original PDF.')
    if (doc.metadata?.wo_source === 'WIPO-OCR') notes.push('Source text is OCR-derived.')
    if (doc.metadata?.wo_translation) notes.push('Machine translated from ' + doc.metadata.wo_translation + '.')
  }
  if (doc.edition.startsWith('EP')) {
    const language = ({ en: 'English', de: 'German', fr: 'French' })[doc.metadata?.epo_language ?? 'en']
    notes.push('EPO ' + language + ' text only. Printed citations unavailable.')
    if (doc.metadata?.related_wo) notes.push('Related publication ' + doc.metadata.related_wo + ' is not included.')
  }
  const codes = [...(doc.text?.warnings ?? []), ...tree.diagnostics.map(d => d.code)]
  if (codes.includes('chemical_image_reference'))
    notes.push('Chemical images are omitted from copied text. Check the PDF for structures and symbols.')
  if (codes.some(code => code !== 'chemical_image_reference') || (!codes.length && doc.status.text === 'review'))
    notes.push('The reader flagged possible text or formatting issues. Verify against the PDF.')
  for (const kind of ['abstract', 'description', 'claims']) {
    if (!tree.sections.some((s) => s.kind === kind)) notes.push('No ' + kind + ' in the available text.')
  }
  for (const section of tree.sections) {
    // Exclude jump menus, derived diagrams and claim trees. Include the original claim preamble.
    const body = document.getElementById(section.id + '-body')
    if (!body) throw new Error('Document section unavailable')
    const range = document.createRange()
    range.selectNodeContents(body)
    const title = section.attributes.title || section.kind
    const text = formats(range, undefined, undefined, true).plain
    blocks.push('## ' + title + '\n\n' + (text || '[Text unavailable]'))
  }
  if (notes.length) blocks.splice(1, 0, '[Reader note: ' + notes.join(' ') + ']')
  return blocks.join('\n\n')
}
