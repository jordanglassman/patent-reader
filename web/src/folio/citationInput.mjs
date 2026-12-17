// Parse a single continuous reference. Consume the entire input so a second
// citation, claim number or stray digit cannot silently change the selection.
const syntax = 'Enter one range, such as 3:45–47 or 4:12–5:7.'
export class CitationInputError extends Error {}

function normalize(input) {
  if (typeof input !== 'string' || input.length > 512) throw new CitationInputError(syntax)
  let s = input
    .toLowerCase()
    .replace(/[\u00ad\u2010-\u2015\u2212\ufe63\uff0d]/g, '-')
    .replace(/[：∶]/g, ':')
    .replace(/\s+/g, ' ')
    .trim()
    .replace(/^≈\s*/, '')
    .replace(/[.,;]+$/, '')
    .trim()
  // Common parenthetical references, including “see (col. 3, ll. 1–4).”
  for (let i = 0; i < 3; i++) {
    s = s
      .replace(/^(?:see(?:,? +e\.?g\.?,?)?|at|from) +/, '')
      .replace(/^(?:\((.+)\)|\[(.+)\])$/, '$1$2')
      .trim()
  }
  return s
    .replace(/\b(?:columns?|cols?|c)\.?/g, 'C')
    .replace(/(?:lines?|lns?|ll|l\.l|l)\.?/g, 'L')
    .replace(/([CL])\s*(?:no\.?|#|:)\s*/g, '$1')
    .replace(/^(C\s*\d+),?\s*\((L[^()]*)\)$/, '$1 $2')
    .replace(/(C\s*\d+),? +at +(?=L|\d)/g, '$1 ')
    .replace(/-+>|→|[~～]|--|,? *(?:up +to|through|thru|to)/g, '-')
    .replace(/\s*([CL:,/;-])\s*/g, '$1')
}

// C and L stand for explicit column and line labels. Without either label,
// require a recognizable separator between the two numbers.
function endpoint(s) {
  const pair = /^(?:C(\d+)(?:[:,;/]?L|[:,;/]| )(\d+)|(\d+)(?:[:,;/]?L|[:/])(\d+))$/.exec(s)
  if (pair) return { col: Number(pair[1] ?? pair[3]), line: Number(pair[2] ?? pair[4]) }
  const reversed = /^L(\d+)(?: ?(?:of|in|at) ?|,)?C(\d+)$/.exec(s)
  if (reversed) return { col: +reversed[2], line: +reversed[1] }
}

export function parse(input) {
  const s = normalize(input)
  const suffix = /^L(\d+)-L?(\d+)(?: ?(?:of|in|at) ?|,)?C(\d+)$/.exec(s)
  const parts = s.split('-')
  let a, b
  if (suffix) {
    a = { col: +suffix[3], line: +suffix[1] }
    b = { col: a.col, line: +suffix[2] }
  } else if (parts.length <= 2) {
    a = endpoint(parts[0])
    if (a && parts.length === 1) b = { ...a }
    else if (a) {
      const line = /^L?(\d+)$/.exec(parts[1])
      b = line ? { col: a.col, line: +line[1] } : endpoint(parts[1])
    }
  }
  if (!a || !b) throw new CitationInputError(syntax)
  if ([a.col, a.line, b.col, b.line].some((n) => !Number.isSafeInteger(n) || n < 1))
    throw new CitationInputError('Use positive whole numbers for columns and lines.')
  if (a.col > b.col || (a.col === b.col && a.line > b.line))
    throw new CitationInputError('The end of the range comes before its start. Check both endpoints.')
  return [a, b]
}
