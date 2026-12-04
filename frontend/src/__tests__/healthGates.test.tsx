import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { matchingHealthScore } from '@/utils/healthSeverity'
import { resolvePlatformLabel } from '@/utils/platformLabel'

const auth: { user: { role: string } } = { user: { role: 'PLATFORM_ADMIN' } }
vi.mock('@/contexts/AuthContext', () => ({ useAuth: () => auth, AuthProvider: ({ children }: { children: unknown }) => children }))

const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } })

describe('platform label', () => {
  it('uses the system group when the OS version is only a number', () => {
    expect(resolvePlatformLabel('7.2', 'AIX', 'Linux', 'linux')).toBe('AIX')
    expect(resolvePlatformLabel('3.1', 'VIOS', 'linux')).toBe('VIOS')
    expect(resolvePlatformLabel('Ubuntu 22.04', 'Linux', 'linux')).toBe('UBUNTU')
    expect(resolvePlatformLabel('Linux', 'Production', 'linux')).toBe('LINUX')
  })
})

describe('saved threshold overrides stay in sync', () => {
  it('re-grades 69 to Low on the asset header, uploaded file and assets list without clamping to 49', () => {
    const gates = { overall_score_evaluation: { low_below: 85, warning_below: 50, critical_below: 40 } }
    const header = matchingHealthScore(69, 'low', gates)
    const uploaded = matchingHealthScore(69, 'low', gates)
    const assetsList = matchingHealthScore(69, 'low')
    expect(header).toEqual({ score: 69, severity: 'low' })
    expect(uploaded).toEqual(header)
    expect(assetsList.score).toBe(header.score)
    expect(assetsList.severity).toBe('low')
    expect(header.score).not.toBe(49)
  })
})

describe('Thresholds tab', () => {
  let saved = false
  let fetchMock: ReturnType<typeof vi.fn>

  beforeEach(() => {
    saved = false
    auth.user = { role: 'PLATFORM_ADMIN' }
    fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      const method = init?.method || 'GET'
      if (method === 'PUT' && url.includes('/thresholds/assets/')) {
        saved = true
        return Promise.resolve(json({ source: 'asset_override', overall_low_score: 85, overall_warning_score: 50, overall_critical_score: 40, categories: [] }))
      }
      if (url.includes('/api/v1/assets/a1')) {
        return Promise.resolve(json({
          id: 'a1', hostname: 'AIX-LAB', tenant_id: 'c1', os_version: '7.2', system_type: 'linux',
          system_group_id: 'sg1', status: saved ? 'online' : 'warning', health_score: 69,
        }))
      }
      if (url.includes('/system-groups')) return Promise.resolve(json([{ id: 'sg1', name: 'AIX', business_unit_id: 'bu1' }]))
      if (url.includes('/business-units')) return Promise.resolve(json([{ id: 'bu1', name: 'Lab' }]))
      if (url.includes('/api/v1/clients/c1')) return Promise.resolve(json({ id: 'c1', name: 'Example Client' }))
      if (url.includes('/api/v1/upload/?asset_id=a1')) {
        return Promise.resolve(json({ items: [{ upload_id: 'u1', original_name: 'bd.tar.gz', file_size: 10, status: 'completed', created_at: '2026-10-17T09:00:00Z' }] }))
      }
      const status = saved ? 'low' : 'warning'
      const parsed = {
        date: '2026-10-17T08:00:00Z',
        overall_score_evaluation: { low_below: 85, warning_below: saved ? 50 : 70, critical_below: 40 },
        categories: { cpu_processor: { status, metrics: { wait_percent: { value: 20, score: 69, severity: 'warning', unit: '%' } } } },
      }
      if (url.includes('/api/v1/analysis/by-asset/a1')) {
        return Promise.resolve(json({ items: [{ upload_id: 'u1', status: 'completed', overall_health_score: 69, overall_status: status, generated_at: '2026-10-17T08:00:00Z' }] }))
      }
      if (url.includes('/api/v1/analysis/upload/u1/analysis')) {
        return Promise.resolve(json({ overall_health_score: 69, overall_status: status, os_type: 'Linux', parsed_metrics: parsed }))
      }
      if (url.includes('/thresholds/assets/')) {
        return Promise.resolve(json({ source: 'asset_override', overall_low_score: 85, overall_warning_score: saved ? 50 : 70, overall_critical_score: 40, categories: [] }))
      }
      return Promise.resolve(json({ items: [] }))
    })
    vi.stubGlobal('fetch', fetchMock)
  })

  afterEach(() => { cleanup(); vi.unstubAllGlobals() })

  it('shows AIX for an AIX system group and keeps the header and uploaded file on 69 Low after save', async () => {
    const { default: Page } = await import('@/pages/AssetDetail')
    render(<MemoryRouter initialEntries={['/assets/a1']}><Routes><Route path="/assets/:id" element={<Page />} /></Routes></MemoryRouter>)

    expect(await screen.findByLabelText('Health score 69/100. Status: Moderate.')).toBeTruthy()
    const openTab = (name: RegExp) => {
      const tab = screen.getByRole('tab', { name })
      fireEvent.mouseDown(tab)
      fireEvent.click(tab)
    }
    openTab(/Uploaded Files/)
    await waitFor(() => expect(screen.getAllByLabelText('Health score 69/100. Status: Moderate.').length).toBeGreaterThanOrEqual(2))

    openTab(/Thresholds/)
    expect(await screen.findByText(/AIX metrics are populated from this asset's latest analysis/)).toBeTruthy()
    expect(screen.queryByText(/LINUX metrics are populated/)).toBeNull()
    expect(fetchMock.mock.calls.some((call) => String(call[0]).includes('system_type=AIX'))).toBe(true)

    fireEvent.change(screen.getByRole('spinbutton', { name: 'Moderate below' }), { target: { value: '50' } })
    fireEvent.click(screen.getByRole('button', { name: /Save Overrides/ }))

    await waitFor(() => expect(screen.getAllByLabelText('Health score 69/100. Status: Low.').length).toBeGreaterThanOrEqual(1))
    openTab(/Uploaded Files/)
    const labels = screen.getAllByLabelText('Health score 69/100. Status: Low.')
    expect(labels.length).toBeGreaterThanOrEqual(2)
    expect(screen.queryByLabelText(/Health score 49/)).toBeNull()
  })
})
