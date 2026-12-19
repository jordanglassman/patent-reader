import { useMemo } from 'react'
import { claimDependencies, type ClaimNode } from './claimDependencies'
import type { Block } from './model'

type Jump = (id: string) => void

function ClaimLink({ node, jump }: { node: ClaimNode; jump: Jump }) {
  const name = node.label ? 'Claim ' + node.label : 'Unnumbered claim'
  return (
    <button type="button" title={'Jump to ' + name.toLowerCase()} onClick={() => jump(node.id)}>
      {name}
    </button>
  )
}

function Branches({ nodes, jump }: { nodes: ClaimNode[]; jump: Jump }) {
  return (
    <ul>
      {nodes.map((node) => (
        <li key={node.id}>
          <ClaimLink node={node} jump={jump} />
          {node.note && <span>{node.note}</span>}
          {node.parents.length > 1 && (
            <span>
              References{' '}
              {node.parents.map((parent) => (
                <ClaimLink key={parent.id} node={parent} jump={jump} />
              ))}
            </span>
          )}
          {!!node.children.length && <Branches nodes={node.children} jump={jump} />}
        </li>
      ))}
    </ul>
  )
}

export function ClaimTree({ section, jump }: { section: Block; jump: Jump }) {
  const roots = useMemo(() => claimDependencies(section), [section])
  if (!roots.length) return null
  return (
    <details className="claimTree">
      <summary title="Show or hide claim dependencies and jump to a claim">
        Claim dependency tree
      </summary>
      <div className="claimBranches">
        <Branches nodes={roots} jump={jump} />
      </div>
      <small>
        Based on explicit references in the claim text. Verify dependencies in the original claims.
      </small>
    </details>
  )
}
