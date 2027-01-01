import { createContext, useContext, useEffect, useState } from 'react'
import { formattedNumber } from './EditionTools'
import { read, type Manifest } from './model'
import { privateMode } from './private'

export const WoEnabled = createContext(false)
export const OpenFamily = createContext<((edition: string) => void) | null>(null)

const groups = {
  edition: 'Same application',
  parent: 'Parent applications',
  child: 'Child applications',
  family: 'Other family members',
}
type Member = {
  group: keyof typeof groups
  application: string
  edition: string
  relation: string
}
type Family = { edition: string; revision: string; links: Member[]; incomplete: boolean; parentConflict?: boolean }

function valid(item: Member) {
  return (
    Object.hasOwn(groups, item.group) &&
    typeof item.edition === 'string' &&
    /^US(?:\d{11}A[19]|\d{1,8}(?:A|B[12]))$/.test(item.edition) &&
    typeof item.application === 'string' &&
    /^US\d{2}\/\d{3},\d{3}$/.test(item.application) &&
    (item.group === 'parent' || item.group === 'child'
      ? ['Continuation', 'Continuation-in-part', 'Divisional'].includes(item.relation)
      : item.relation === '')
  )
}

function EditionLink({ edition }: { edition: string }) {
  const open = useContext(OpenFamily)
  const label = formattedNumber(edition) ?? edition
  if (!open) return <span>{label}</span>
  if (privateMode)
    return (
      <button
        type="button"
        title={'Open ' + label + ' in this private session'}
        onClick={() => open(edition)}
      >
        {label}
      </button>
    )
  return (
    <a
      href={'/#' + edition}
      title={'Open ' + label + ' in Cited References'}
      onClick={(e) => {
        if (e.altKey || e.ctrlKey || e.metaKey || e.shiftKey || e.button !== 0) return
        e.preventDefault()
        open(edition)
      }}
    >
      {label}
    </a>
  )
}

export function FamilyNavigation({ doc }: { doc: Manifest }) {
  const [data, setData] = useState<Family | null>()
  const { edition, revision } = doc
  useEffect(() => {
    const controller = new AbortController()
    const base = privateMode ? '/v1/private' : '/v1'
    read<Family>(base + '/documents/' + edition + '/' + revision + '/family', undefined, controller.signal)
      .then((result) => {
        if (
          result.edition !== edition ||
          result.revision !== revision ||
          typeof result.incomplete !== 'boolean' ||
          (result.parentConflict !== undefined && typeof result.parentConflict !== 'boolean') ||
          !Array.isArray(result.links) ||
          !result.links.every((item) => valid(item) && item.edition !== edition)
        )
          throw Error()
        if (!controller.signal.aborted) setData(result)
      })
      .catch(() => {
        if (!controller.signal.aborted) setData(null)
      })
    return () => controller.abort()
  }, [edition, revision])
  if (!data)
    return (
      <div role="status">
        {data === null ? 'Family links unavailable for this version.' : 'Reading family links…'}
      </div>
    )
  return (
    <nav className="familyNavigation" aria-label="Patent family">
      {(Object.keys(groups) as (keyof typeof groups)[]).map((group) => {
        const rows = data.links.filter((item) => item.group === group)
        if (!rows.length) return null
        return (
          <div key={group}>
            <strong>{groups[group]}</strong>
            {rows.map((item) => (
              <div className="familyRow" key={item.edition}>
                <EditionLink edition={item.edition} />
                <span>{item.application.slice(2)}</span>
                {item.relation && (
                  <span>
                    {item.relation}
                    {group === 'parent' ? ' parent' : ' child'}
                  </span>
                )}
              </div>
            ))}
          </div>
        )
      })}
      <small>
        {data.parentConflict ? (
          <span role="status">
            The parent table disagrees with the specification.{' '}
            {data.links.some((item) => item.group === 'parent')
              ? 'The parent link follows the specification and matching family and priority records.'
              : 'The disputed parent link is omitted.'}
          </span>
        ) : (
          <>
            {data.links.length
              ? 'US publications listed by Google Patents. Verify relationships in the source.'
              : 'No linked US publications found in this record.'}
            {data.incomplete && ' Some entries were unsupported or unclear.'}
          </>
        )}
      </small>
    </nav>
  )
}
