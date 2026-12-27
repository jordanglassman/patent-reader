import { test, expect } from '@playwright/test'
import { documentIssue } from '../src/issues'
import type { Manifest } from '../src/model'

test('synthetic interrupted PDF and supported chemistry report separate issues', () => {
  const doc: Manifest = {
    edition: 'US1234567B2', revision: 'synthetic', complete: false,
    status: { text: 'review', pdf: 'missing', drawings: 'missing' },
    errors: { pdf: 'RemoteProtocolError' },
  }
  const tree = {
    edition: doc.edition, schema: 1, sections: [],
    diagnostics: [{ code: 'chemical_image_reference', location: '/chemistry/div/a/img' }],
  }
  const issue = documentIssue(doc, tree)!
  expect(issue.stage).toBe('Document retrieval and validation')
  expect(issue.messages.join(' ')).not.toContain('omitted from copied text')
  expect(issue.messages.join(' ')).toContain('interrupted the download')
  expect(issue.messages.join(' ')).not.toContain('cannot display')
  expect(documentIssue({ ...doc, status: {text:'review', pdf:'ready'}, errors:{} }, tree)).toBeUndefined()
  tree.diagnostics.push({ code: 'unsupported_element', location: '/chemistry/unknown' })
  expect(documentIssue(doc, tree)!.messages.join(' ')).toContain('cannot display')
})
