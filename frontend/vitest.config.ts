import { defineConfig } from 'vitest/config'
import path from 'path'

export default defineConfig({
  resolve: { alias: { '@': path.resolve(__dirname, './src') } },
  test: {
    environment: 'jsdom',
    setupFiles: ['./src/test/setup.ts'],
    include: ['src/**/*.test.ts', 'src/**/*.test.tsx'],
    coverage: {
      provider: 'v8',
      include: ['src/**'],
      exclude: ['src/test/**', 'src/**/__tests__/**', 'src/**/*.d.ts'],
      // Floor, raised as coverage grows (about 2% before phase 3, 39% after phase 4).
      thresholds: { lines: 35, statements: 35 },
    },
  },
})
