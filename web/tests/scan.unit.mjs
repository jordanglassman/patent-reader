import assert from 'node:assert/strict'
import test from 'node:test'
import { OPS } from 'pdfjs-dist/legacy/build/pdf.mjs'
import { verifyScan, checkElectronic } from '../src/folio/scan.ts'

// Synthetic PDF.js operations, independent of any saved patent.
function scan(crop = 5, shift = -1.2, extra = []) {
  const ops = [
    [OPS.save],
    [OPS.transform, [614.4, 0, 0, 792, shift, 0]],
    [OPS.paintImageXObject, ['scan', 2560, 3300]],
    [OPS.restore],
    ...extra,
  ]
  return {
    view: [0, 0, crop ? 612 : 614.4, 792],
    rotate: 0,
    userUnit: 1,
    getOperatorList: async () => ({
      fnArray: ops.map((o) => o[0]),
      argsArray: ops.map((o) => o[1]),
    }),
  }
}

test('scaled scans require the measured placement and a single visible image', async () => {
  await verifyScan(scan(), 5)
  await verifyScan(scan(0, 0), 0)
  for (const page of [
    scan(5, 0),
    scan(0, 0),
    { ...scan(), rotate: 90 },
    { ...scan(), userUnit: 2 },
    scan(5, -1.2, [[OPS.clip]]),
    scan(5, -1.2, [[OPS.paintImageXObject, ['second', 2560, 3300]]]),
    scan(5, -1.2, [[OPS.showText]]),
  ]) {
    await assert.rejects(verifyScan(page, 5), /scan placement/)
  }
  await assert.rejects(checkElectronic(scan()), /scan placement/)
})
