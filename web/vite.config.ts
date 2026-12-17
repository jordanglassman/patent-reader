import { cpSync } from 'node:fs'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [
    {
      name: 'local-pdf-decoders',
      closeBundle() {
        cpSync('node_modules/pdfjs-dist/wasm', 'dist/wasm', { recursive: true })
      },
    },
  ],
})
