import { useMemo } from 'react'
import { formattedNumber } from './EditionTools'
import { familyTree, type Filing } from './familyTree'

function Parents({ nodes }: { nodes: Filing[] }) {
  return (
    <ul>
      {nodes.map((node, i) => (
        <li key={i}>
          <span>{node.relation}</span> <b>{node.number}</b>
          {node.provisional && ' (provisional)'}
          {node.date && <small>Filed {node.date}</small>}
          {!!node.parents.length && <Parents nodes={node.parents} />}
        </li>
      ))}
    </ul>
  )
}

export function FamilyDiagram({
  edition,
  excerpts,
}: {
  edition: string
  excerpts: { text: string }[]
}) {
  const { root, partial } = useMemo(() => familyTree(excerpts), [excerpts])
  return (
    <div className="familyDiagram" role="group" aria-label="Family tree">
      {root.length > 0 && (
        <>
          <b>{formattedNumber(edition) ?? edition}</b>
          <Parents nodes={root} />
        </>
      )}
      <small>
        {!root.length
          ? 'No clear family tree could be extracted. See the original wording below.'
          : partial
            ? 'Partial tree. Check the original wording below for other relationships.'
            : 'Based on the description. Check the original wording for details.'}
      </small>
    </div>
  )
}
