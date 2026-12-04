import { describe, expect, it } from 'vitest'
import { presentUploadPreview } from '@/utils/uploadPreview'

const diagnostic = {
  schema_version: '1.0',
  machine: { hostname: 'aix-lab-01', id: 'adc' },
  summary: { overall_status: 'healthy' },
}

describe('presentUploadPreview', () => {
  it('pretty-prints extracted archive JSON the same way as a bare payload', () => {
    const pretty = JSON.stringify(diagnostic, null, 2)
    expect(presentUploadPreview({ format: 'json', content: diagnostic })).toBe(pretty)
    expect(presentUploadPreview(diagnostic)).toBe(pretty)
  })

  it('pretty-prints a raw JSON upload', () => {
    const raw = { schema_version: '1.0', machine: { hostname: 'json-host' } }
    expect(presentUploadPreview({ format: 'json', content: raw })).toBe(JSON.stringify(raw, null, 2))
  })

  it('returns raw command text unchanged, including a multi-megabyte capture', () => {
    const snap = '##### [C01] uname -a\nAIX aix-lab-01 1 7 00AABBCCDDEE\n'
    expect(presentUploadPreview({ format: 'text', content: snap })).toBe(snap)
    const large = snap.repeat(Math.ceil((600 * 1024) / snap.length))
    expect(large.length).toBeGreaterThanOrEqual(600 * 1024)
    expect(presentUploadPreview({ format: 'text', content: large })).toBe(large)
  })

  it('does not JSON-encode text, so newlines stay real newlines', () => {
    const text = '##### [C01] oslevel\n7200-05-03-2148\n'
    const shown = presentUploadPreview({ format: 'text', content: text })
    expect(shown).not.toContain('\\n')
    expect(shown.startsWith('"')).toBe(false)
    expect(shown).toBe(text)
  })
})
