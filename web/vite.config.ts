import { cpSync } from 'node:fs'
import { defineConfig } from 'vite'

let output = 'dist'
export default defineConfig({
  plugins: [
    {
      name: 'local-pdf-decoders',
      configResolved(config) {
        output = config.build.outDir
      },
      closeBundle() {
        cpSync('node_modules/pdfjs-dist/wasm', output + '/wasm', { recursive: true })
      },
    },
  ],
})
