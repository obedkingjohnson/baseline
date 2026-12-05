// The export dropdown on each page: labels, and that PDF goes to report-service
// with the same columns as the CSV.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'

const auth: any = {}
vi.mock('@/contexts/AuthContext', () => ({ useAuth: () => auth, AuthProvider: ({ children }: any) => children }))

const ARRAY_ENDPOINTS = [/\/templates/, /\/business-units/, /\/system-groups/, /\/thresholds/, /maintenance-windows/, /\/oncall/]
const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } })
const pdf = () => new Response(new Blob(['%PDF-1.7']), { status: 200, headers: { 'Content-Type': 'application/pdf' } })
let fetchMock: ReturnType<typeof vi.fn>

const openMenu = async (name: string) => {
  const button = await screen.findByRole('button', { name })
  // A previous export keeps the trigger disabled until its request settles.
  await waitFor(() => expect((button as HTMLButtonElement).disabled).toBe(false))
  fireEvent.keyDown(button, { key: 'Enter' })
}

beforeEach(() => {
  Object.assign(auth, {
    isAuthenticated: true, mfaRequired: false, onboardingStep: null, passwordMinLength: null,
    user: { id: 'u1', email: 'u@example.com', name: 'User', role: 'READ_ONLY', clientId: 'c1' },
    hasRole: (rs: string[]) => rs.includes('READ_ONLY'), logout: vi.fn(),
  })
  fetchMock = vi.fn((u: string) => {
    const url = String(u)
    if (url.includes('/api/v1/reports/export/pdf') || url.includes('/pdf?')) return Promise.resolve(pdf())
    if (url.includes('/api/v1/clients/')) return Promise.resolve(json({ items: [{ id: 'c1', name: 'Example Client' }], total: 1, pages: 1 }))
    if (url.includes('/api/v1/assets/') && !url.includes('/api/v1/assets/a1')) return Promise.resolve(json({ items: [{ id: 'a1', hostname: 'AIX-LAB', tenant_id: 'c1', os_version: '7.2' }], total: 1, pages: 1 }))
    return Promise.resolve(json(ARRAY_ENDPOINTS.some((r) => r.test(url)) ? [] : { items: [], total: 0, pages: 1, data: [] }))
  })
  vi.stubGlobal('fetch', fetchMock)
  ;(URL as any).createObjectURL = vi.fn(() => 'blob:x')
  ;(URL as any).revokeObjectURL = vi.fn()
  vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})
  vi.spyOn(console, 'error').mockImplementation(() => {})
})
afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.restoreAllMocks() })

const pdfCall = () => fetchMock.mock.calls.find((c) => String(c[0]).includes('/api/v1/reports/export/pdf'))

describe('page exports', () => {
  it('Health Analytics: Export analytics offers CSV and PDF, PDF posts the table to report-service', async () => {
    const { default: Page } = await import('@/pages/Analytics')
    render(<MemoryRouter><Page /></MemoryRouter>)
    await screen.findByText('AIX-LAB')
    expect(screen.queryByRole('button', { name: /Export CSV/ })).toBeNull()
    await openMenu('Export analytics')
    expect(screen.getAllByRole('menuitem').map((i) => i.textContent)).toEqual(['CSV', 'PDF'])
    fireEvent.click(screen.getByRole('menuitem', { name: 'PDF' }))
    await waitFor(() => expect(pdfCall()).toBeTruthy())
    const [, init] = pdfCall()!
    expect(init.method).toBe('POST')
    const body = JSON.parse(init.body)
    expect(body.kind).toBe('analytics')
    expect(body.columns.slice(0, 4)).toEqual(['Client', 'Asset', 'System Type', 'CPU'])
    expect(body.columns).toHaveLength(23)
    expect(body.columns.slice(-2)).toEqual(['Moderate, low and critical metrics', 'Findings'])
    expect(body.rows).toEqual([expect.arrayContaining(['Example Client', 'AIX-LAB', '7.2'])])
  })

  it('Health Analytics: CSV still downloads in the browser without calling the server', async () => {
    const { default: Page } = await import('@/pages/Analytics')
    render(<MemoryRouter><Page /></MemoryRouter>)
    await screen.findByText('AIX-LAB')
    await openMenu('Export analytics')
    fireEvent.click(screen.getByRole('menuitem', { name: 'CSV' }))
    await waitFor(() => expect(URL.createObjectURL).toHaveBeenCalled())
    expect(pdfCall()).toBeUndefined()
  })

  it('Alerts: Export alerts dropdown, Alert settings hidden from Read-Only', async () => {
    const { default: Page } = await import('@/pages/Alerts')
    render(<MemoryRouter><Page /></MemoryRouter>)
    await screen.findByRole('button', { name: 'Export alerts' })
    await openMenu('Export alerts')
    expect(screen.getAllByRole('menuitem').map((i) => i.textContent)).toEqual(['CSV', 'PDF'])
    expect(screen.queryByRole('button', { name: /^Export$/ })).toBeNull()
  })

  it('Audit Logs: Export logs replaces Export page', async () => {
    const { default: Page } = await import('@/pages/Audit')
    render(<MemoryRouter><Page /></MemoryRouter>)
    expect(await screen.findByRole('button', { name: 'Export logs' })).toBeTruthy()
    expect(screen.queryByText(/Export page/)).toBeNull()
  })

  it('Asset detail: Refresh then Export performance in the header, no Export PDF button', async () => {
    const { default: Page } = await import('@/pages/AssetDetail')
    render(<MemoryRouter initialEntries={['/assets/a1']}><Routes><Route path="/assets/:id" element={<Page />} /></Routes></MemoryRouter>)
    const exportBtn = await screen.findByRole('button', { name: 'Export performance' })
    const refresh = screen.getByRole('button', { name: 'Refresh' })
    expect(refresh.getAttribute('data-variant')).toBe('outline')
    expect(exportBtn.getAttribute('data-variant')).toBe('default')
    expect(refresh.compareDocumentPosition(exportBtn) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect((exportBtn as HTMLButtonElement).disabled).toBe(true) // no analysed file in this fixture
    expect(screen.queryByText('Export PDF')).toBeNull()
  })

  it('Asset detail: Export performance follows the Performance tab selection (PDF and CSV)', async () => {
    const parsed = { date: '2026-10-17T08:00:00Z', categories: {
      cpu_processor: { status: 'healthy', metrics: { utilization_percent: { value: 20, unit: '%', severity: 'healthy', threshold_warning: 80, threshold_critical: 90 } } },
      memory: { status: 'warning', metrics: { memory_used_percent: { value: 91, unit: '%', severity: 'warning' } } },
    } }
    const base = fetchMock.getMockImplementation()!
    fetchMock.mockImplementation((u: string) => {
      const url = String(u)
      if (url.includes('/api/v1/assets/a1')) return Promise.resolve(json({ id: 'a1', hostname: 'AIX-LAB', tenant_id: 'c1', os_version: '7.2' }))
      if (url.includes('/api/v1/upload/?asset_id=a1')) return Promise.resolve(json({ items: [{ upload_id: 'u1', original_name: 'bd.tar.gz', file_size: 1, status: 'completed', created_at: '2026-10-17T09:00:00Z' }] }))
      if (url.includes('/api/v1/analysis/by-asset/a1')) return Promise.resolve(json({ items: [{ upload_id: 'u1', status: 'completed', overall_health_score: 46, overall_status: 'warning', generated_at: '2026-10-17T08:00:00Z' }] }))
      if (url.includes('/api/v1/analysis/upload/u1/analysis')) return Promise.resolve(json({ overall_health_score: 46, overall_status: 'warning', parsed_metrics: parsed }))
      return base(u)
    })
    let csvText = ''
    ;(URL as any).createObjectURL = vi.fn((b: Blob) => { if (b.type.startsWith('text/csv')) { const r = new FileReader(); r.onload = () => { csvText = String(r.result) }; r.readAsText(b) } return 'blob:x' })
    const { default: Page } = await import('@/pages/AssetDetail')
    render(<MemoryRouter initialEntries={['/assets/a1']}><Routes><Route path="/assets/:id" element={<Page />} /></Routes></MemoryRouter>)
    const exportBtn = await screen.findByRole('button', { name: 'Export performance' })
    await waitFor(() => expect((exportBtn as HTMLButtonElement).disabled).toBe(false))

    // Untouched selection exports every category.
    await openMenu('Export performance')
    fireEvent.click(screen.getByRole('menuitem', { name: 'PDF' }))
    await waitFor(() => expect(fetchMock.mock.calls.some((c) => String(c[0]).includes('/api/v1/reports/performance/a1/pdf?categories=cpu_processor%2Cmemory&upload_id=u1'))).toBe(true))

    // Category ticks now change the asset score, not the export. A read-only user cannot untick them.
    fireEvent.mouseDown(screen.getByRole('tab', { name: /Performance/ }))
    fireEvent.click(screen.getByRole('tab', { name: /Performance/ }))
    expect(await screen.findByText("Unticked categories are left out of this asset's score.")).toBeTruthy()
    expect((await screen.findByRole('checkbox', { name: 'Memory' }) as HTMLInputElement).disabled).toBe(true)
    await openMenu('Export performance')
    fireEvent.click(screen.getByRole('menuitem', { name: 'CSV' }))
    await waitFor(() => expect(csvText).toContain('Utilization Percent'))
    expect(csvText.split('\r\n')[0]).toBe('"Asset","Output File Generated","Category","Metric","Value","Unit","Status","Score","Warning Threshold","Critical Threshold"')
    expect(csvText).toContain('"AIX-LAB","2026-10-17T08:00:00Z","CPU / Processor","Utilization Percent","20","%","Pass","","80","90"')
  })

  it('Assets: Add Asset is primary and comes after the layout selectors', async () => {
    auth.user = { ...auth.user, role: 'CLIENT_ADMIN' }
    const { default: Page } = await import('@/pages/Assets')
    const { container } = render(<MemoryRouter><Page /></MemoryRouter>)
    const add = await screen.findByRole('button', { name: /Add Asset/ })
    expect(add.getAttribute('data-variant')).toBe('default')
    const header = add.parentElement!
    expect(header.lastElementChild).toBe(add)
    expect(header.firstElementChild!.querySelectorAll('button')).toHaveLength(2)
    expect(container).toBeTruthy()
  })

  it('Dashboard: refresh split button keeps the 30s default and can turn auto off', async () => {
    localStorage.removeItem('baseline_overview_refresh_seconds')
    auth.user = { ...auth.user, role: 'PLATFORM_ADMIN', clientId: undefined }
    const { default: Page } = await import('@/pages/Dashboard')
    render(<MemoryRouter><Page /></MemoryRouter>)
    const refresh = await screen.findByRole('button', { name: 'Refresh' })
    expect(refresh.getAttribute('data-variant')).toBe('outline')
    expect(refresh.textContent).toMatch(/Refresh\s*·\s*30s/)
    expect(screen.getByText(/Updated/)).toBeTruthy()
    fireEvent.keyDown(screen.getByRole('button', { name: 'Refresh interval' }), { key: 'Enter' })
    fireEvent.click(await screen.findByRole('menuitemradio', { name: 'Off' }))
    expect(screen.getByRole('button', { name: 'Refresh' }).textContent).toBe('Refresh')
    expect(localStorage.getItem('baseline_overview_refresh_seconds')).toBe('0')
    localStorage.removeItem('baseline_overview_refresh_seconds')
  })
})
