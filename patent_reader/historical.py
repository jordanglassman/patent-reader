"""Evidence from a visual review of all three pages of the 1935 wheel grant."""
from .model import Document, Node

EDITION = 'US2000000A'
DATE = '1935-04-30'
PDF = '015113d4609300c975ae9867a3a6cf59255ab826b4e1cbfe84127286bff42f2f'
# Original retrieval and reported revision. Their description trees agree.
HTML = {
    '3c1ad5609802e64b9ff64151095038ca870eb81fc1d5d9a205f6a490807551eb',
    '083fd83de4b5939f9c772825a4b3c43deb5188286c827f8f791e8dd78af3a8eb',
}


def reviewed_pair(edition: str, source: str, pdf: str | None) -> bool:
    return edition == EDITION and source in HTML and pdf == PDF


def split_reviewed_claims(doc: Document, pdf: str | None) -> None:
    """Use reviewed source boundaries only. Never transcribe the missing passage."""
    if not reviewed_pair(doc.edition, doc.source_sha256 or '', pdf):
        return
    if len(doc.sections) != 1 or doc.sections[0].kind != 'description':
        return
    description = doc.sections[0]
    if len(description.children) != 1:
        return
    group = description.children[0]
    parts = group.children
    if len(parts) != 45 or any(p.kind != 'paragraph' for p in parts[33::2]):
        return
    if (parts[33].content().strip() != 'What I claim is:' or
            parts[43].content().strip() != 'JOSEPH LEDWINKA.' or
            any(not parts[index].content().strip().startswith(f'{n}. ')
                for n, index in enumerate((35, 37, 41), 1))):
        return
    # Printed page 2 (PDF page 3), right column. The second claim spans
    # two HTML paragraphs. Preserve all literal runs including whitespace.
    group.children = parts[:33]
    parts[33].kind = 'preamble'
    claims = Node('claims', 'claims', parts[33].source_path,
                  attributes={'title': 'Claims', 'declared_count': '3', 'pdf_page': '3'},
                  children=parts[33:35])
    for n, (start, end) in enumerate(((35, 36), (37, 40), (41, 42)), 1):
        children = parts[start:end]
        for child in children:
            if child.kind == 'paragraph':
                child.kind = 'claim_part'
        claim = Node('claim', f'claims.{n}', parts[start].source_path, label=str(n),
                     attributes={'label_source': 'reviewed_pdf', 'pdf_page': '3'},
                     children=children)
        claims.children.extend([claim, parts[end]])
    parts[43].kind = 'signature'
    claims.children.extend(parts[43:])
    doc.sections.append(claims)
    # The scan has no separate abstract. Claim 2 is genuinely incomplete
    # in both structured snapshots, and other paragraphs have transcription errors.
    doc.diagnostics = [d for d in doc.diagnostics if not (
        d.code == 'missing_section' and d.location in ('abstract', 'claims'))]
    doc.warn('incomplete_claim', parts[37].source_path)
    doc.warn('historical_transcription', description.source_path)
