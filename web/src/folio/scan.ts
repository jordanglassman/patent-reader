import { OPS, type PDFPageProxy } from 'pdfjs-dist/legacy/build/pdf.mjs'

const unsupported = 'Cannot verify the scan placement. Check the printed PDF.'

// Only accept the measured image wrapper. In particular, a matching page
// aspect ratio alone cannot distinguish clipping from translation or mirroring.
export async function verifyScan(page: PDFPageProxy, crop: number) {
  const [x, y, width, height] = page.view
  if (
    (crop !== 0 && crop !== 5) ||
    page.rotate ||
    page.userUnit !== 1 ||
    x ||
    y ||
    width !== (crop ? 612 : 614.4) ||
    height !== 792
  )
    throw Error(unsupported)
  const { fnArray, argsArray } = await page.getOperatorList()
  const expected = [614.4, 0, 0, 792, -crop * 0.24, 0]
  let positioned = false
  const stack: boolean[] = []
  let painted = false
  let invisible = false
  for (let i = 0; i < fnArray.length; i++) {
    const op = fnArray[i],
      args = argsArray[i]
    switch (op) {
      case OPS.save:
        stack.push(positioned)
        break
      case OPS.restore:
        if (!stack.length) throw Error(unsupported)
        positioned = stack.pop()!
        invisible = false
        break
      case OPS.transform:
        if (!painted) {
          if (positioned || expected.some((v, j) => args[j] !== v)) throw Error(unsupported)
          positioned = true
        }
        break
      case OPS.paintImageXObject:
        if (painted || !positioned || args[1] !== 2560 || args[2] !== 3300) throw Error(unsupported)
        painted = true
        break
      case OPS.setTextRenderingMode:
        if (args[0] !== 3) throw Error(unsupported)
        invisible = true
        break
      case OPS.showText:
        if (!invisible) throw Error(unsupported)
        break
      case OPS.dependency:
      case OPS.beginText:
      case OPS.endText:
      case OPS.setFont:
      case OPS.setTextMatrix:
      case OPS.moveText:
      case OPS.setHScale:
        break
      default:
        throw Error(unsupported)
    }
  }
  if (!painted || stack.length) throw Error(unsupported)
}

// The 2560 × 3300 grant search layer can put an excerpt one line early.
// Keep the independent electronic path for other layouts.
export async function checkElectronic(page: PDFPageProxy) {
  const { fnArray, argsArray } = await page.getOperatorList()
  if (
    fnArray.some(
      (op, i) =>
        op === OPS.paintImageXObject && argsArray[i][1] === 2560 && argsArray[i][2] === 3300,
    )
  )
    throw Error(unsupported)
}
