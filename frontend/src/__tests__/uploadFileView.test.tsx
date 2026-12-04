import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'

const auth = { user: { role: 'PLATFORM_ADMIN' } }
vi.mock('@/contexts/AuthContext', () => ({ useAuth: () => auth, AuthProvider: ({ children }: { children: unknown }) => children }))

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })

const archive = { schema_version: '1.0', machine: { hostname: 'archive-host', id: 'adc' }, findings: [] }
const rawJson = { schema_version: '1.0', machine: { hostname: 'json-host' } }
const snap = '##### [C01] uname -a\nAIX aix-lab-01 1 7 00AABBCCDDEE\n##### [C13] oslevel -s\n7200-05-03-2148\n'

const files = [
  { upload_id: 'raw', original_name: 'aix-snapit.aix-lab-01_22-04-2025 copy', file_size: 616 * 1024, status: 'pending', created_at: '2026-04-22T03:00:00Z' },
  { upload_id: 'json', original_name: 'appendix-a.json', file_size: 1200, status: 'pending', created_at: '2026-04-22T02:00:00Z' },
  { upload_id: 'tar', original_name: 'aix-lab-01-20250422T120000Z.tar.gz', file_size: 4096, status: 'completed', created_at: '2026-04-22T01:00:00Z' },
]

function viewNamed(name: string) {
  const label = screen.getByText(name)
  const row = label.closest('.sh-card') as HTMLElement
  const button = row.querySelector('button[title="View file"]') as HTMLButtonElement
  fireEvent.click(button)
}

describe('Uploaded Files view', () => {
  beforeEach(() => {
    auth.user = { role: 'PLATFORM_ADMIN' }
    vi.stubGlobal('fetch', vi.fn((input: RequestInfo | URL) => {
      const url = String(input)
      if (url.includes('/upload/raw/preview')) return Promise.resolve(json({ format: 'text', content: snap }))
      if (url.includes('/upload/json/preview')) return Promise.resolve(json({ format: 'json', content: rawJson }))
      if (url.includes('/upload/tar/preview')) return Promise.resolve(json({ format: 'json', content: archive }))
      if (url.includes('/api/v1/assets/a1')) {
        return Promise.resolve(json({
          id: 'a1', hostname: 'aix-lab-01', tenant_id: 'c1', status: 'online',
          os_version: 'AIX 7.2', system_type: 'aix',
        }))
      }
      if (url.includes('/api/v1/assets/')) return Promise.resolve(json({ items: [] }))
      if (url.includes('/api/v1/clients')) return Promise.resolve(json({ id: 'c1', name: 'Example Client' }))
      if (url.includes('/system-groups')) return Promise.resolve(json([]))
      if (url.includes('/api/v1/upload/')) return Promise.resolve(json({ items: files }))
      if (url.includes('/analysis')) return Promise.resolve(json({ items: [] }))
      if (url.includes('/alerts')) return Promise.resolve(json({ items: [] }))
      return Promise.resolve(json({ items: [] }))
    }))
  })

  afterEach(() => { cleanup(); vi.unstubAllGlobals() })

  it('shows archive JSON, raw JSON, and extensionless command text in the view modal', async () => {
    const { default: Page } = await import('@/pages/AssetDetail')
    render(<MemoryRouter initialEntries={['/assets/a1']}><Routes><Route path="/assets/:id" element={<Page />} /></Routes></MemoryRouter>)

    const openTab = (name: RegExp) => {
      const tab = screen.getByRole('tab', { name })
      fireEvent.mouseDown(tab)
      fireEvent.click(tab)
    }
    expect(await screen.findByRole('heading', { name: 'aix-lab-01' })).toBeTruthy()
    openTab(/Uploaded Files/)
    expect(await screen.findByText('aix-snapit.aix-lab-01_22-04-2025 copy')).toBeTruthy()

    viewNamed('aix-lab-01-20250422T120000Z.tar.gz')
    const archiveView = await screen.findByTestId('upload-file-preview')
    await waitFor(() => expect(archiveView.textContent).toContain('"hostname": "archive-host"'))
    expect(archiveView.textContent).toBe(JSON.stringify(archive, null, 2))
    expect(archiveView.textContent).not.toContain('"format"')
    expect(archiveView.className).toContain('font-mono')
    expect(archiveView.className).not.toMatch(/\bborder\b/)
    expect(archiveView.parentElement?.className || '').not.toMatch(/\bborder\b/)

    viewNamed('appendix-a.json')
    await waitFor(() => expect(screen.getByTestId('upload-file-preview').textContent).toContain('"hostname": "json-host"'))
    expect(screen.getByTestId('upload-file-preview').textContent).toBe(JSON.stringify(rawJson, null, 2))

    viewNamed('aix-snapit.aix-lab-01_22-04-2025 copy')
    const rawView = await screen.findByTestId('upload-file-preview')
    await waitFor(() => expect(rawView.textContent).toContain('##### [C01] uname -a'))
    expect(rawView.textContent).toBe(snap)
    expect(rawView.textContent).not.toContain('\\n')
    expect(screen.getByRole('heading', { name: 'aix-snapit.aix-lab-01_22-04-2025 copy' })).toBeTruthy()
    expect(rawView.className).toContain('whitespace-pre-wrap')
    expect(rawView.parentElement?.className).toContain('overflow-auto')
  })
})
