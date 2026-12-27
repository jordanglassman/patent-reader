export type Coordinate = { col: number; line: number }
export type Line = Coordinate & {
  page: number
  reason?: string
  between?: boolean
  status: 'mapped' | 'approximate' | 'blank' | 'unresolved'
  x: number
  y: number
  w: number
  h: number
}
export type GrantNotice = {
  page: number
  endPage?: number
  kind: 'correction' | 'disclaimer' | 'post_grant_review'
  evidence: 'header' | 'reviewed'
}
export type LineMap = {
  notices?: GrantNotice[]
  ranges: (Coordinate & { page: number; start: number; end: number })[]
  lines: Line[]
  headers?: { page: number; left: number; right: number }[]
  unknownPages?: number[]
}
export const unavailable: string
export class CitationInputError extends Error {}
export function parse(query: string): [Coordinate, Coordinate]
export function format(a: Coordinate, b: Coordinate): string
export function cite(text: string, map: LineMap, start: number, end: number): string
export function locate(
  text: string,
  map: LineMap,
  query: string,
): { start: number; end: number; approximate: boolean; bounds: string }
export function verifyMap(text: string, map: LineMap, pages: { width: number; height: number }[]): void
export function navigable(line: Line): boolean
