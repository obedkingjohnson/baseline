import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'

const auth = { user: { role: 'PLATFORM_ADMIN' } }
vi.mock('@/contexts/AuthContext', () => ({ useAuth: () => auth, AuthProvider: ({ children }: { children: unknown }) => children }))

const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } })

const parsed = {
  date: '2026-08-23T09:00:00Z',
  categories: {
    cpu_processor: {
      status: 'warning',
      metrics: {
        wait_percent: { value: 7, unit: 'percent', severity: 'moderate' },
        load_average_1m: { value: 36.06, unit: 'load', severity: 'moderate' },
        load_average_5m: { value: 41.44, unit: 'load', severity: 'warning' },
        load_average_15m: { value: 47.83, unit: 'load', severity: 'warning' },
        idle_percent: { value: 80, unit: 'percent', score: 100, severity: 'healthy' },
      },
    },
    disk_storage_performance: {
      status: 'warning',
      metrics: { max_disk_utilization_percent: { value: 92.4, unit: 'percent', severity: 'moderate' } },
    },
  },
  overall_score_evaluation: { low_below: 85, warning_below: 50, critical_below: 40 },
}

let excluded: string[] = []

function assetBody() {
  return {
    id: 'a1', hostname: 'AIX-LAB', tenant_id: 'c1', os_version: 'AIX 7.2', system_type: 'aix',
    status: 'online', health_score: 100,
    assessment_inputs: { excluded_categories: [], excluded_checks: excluded },
  }
}

describe('asset score, file score and grade stay apart', () => {
  beforeEach(() => {
    excluded = []
    auth.user = { role: 'PLATFORM_ADMIN' }
    vi.stubGlobal('fetch', vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      if (url.includes('/api/v1/assets/a1') && init?.method === 'PUT') {
        excluded = JSON.parse(String(init.body)).assessment_inputs.excluded_checks
        return Promise.resolve(json({ ...assetBody(), health_score: excluded.length >= 5 ? 100 : 69, status: 'online' }))
      }
      if (url.includes('/api/v1/assets/?') || url.includes('/api/v1/assets?')) {
        return Promise.resolve(json({ items: [assetBody()], total: 1, pages: 1 }))
      }
      if (url.includes('/api/v1/assets/a1')) return Promise.resolve(json(assetBody()))
      if (url.includes('/api/v1/clients')) return Promise.resolve(json({ items: [{ id: 'c1', name: 'Example Client' }], pages: 1, name: 'Example Client' }))
      if (url.includes('/system-groups')) return Promise.resolve(json([]))
      if (url.includes('/system-types')) return Promise.resolve(json({ items: [] }))
      if (url.includes('/api/v1/upload/?asset_id=a1')) {
        return Promise.resolve(json({ items: [{
          upload_id: 'u1', original_name: 'adc-rac-awafc1-20260823T090000Z.tar.gz', file_size: 10,
          status: 'completed', created_at: '2026-08-23T09:05:00Z',
        }] }))
      }
      if (url.includes('/api/v1/analysis/by-asset/a1')) {
        return Promise.resolve(json({ items: [{
          upload_id: 'u1', status: 'completed', overall_health_score: 100, overall_status: 'healthy',
          generated_at: '2026-08-23T09:00:00Z', completed_at: '2026-08-23T09:06:00Z', scoring: parsed,
        }] }))
      }
      if (url.includes('/api/v1/analysis/upload/u1/analysis')) {
        return Promise.resolve(json({
          parser_used: 'json_schema_v2.0', overall_health_score: 100, overall_status: 'healthy',
          parsed_metrics: parsed, health_checks: [
            { check_name: 'wait_percent', status: 'warning', message: 'Wait Percent is 7 percent' },
            { check_name: 'load_average_1m', status: 'warning', message: 'Load Average 1m is 36.06' },
          ],
        }))
      }
      return Promise.resolve(json({ items: [] }))
    }))
  })

  afterEach(() => { cleanup(); vi.unstubAllGlobals() })

  it('shows the same non-100 grade on the header and latest evaluation, and keeps it after the file column was flattened', async () => {
    const { default: Page } = await import('@/pages/AssetDetail')
    render(<MemoryRouter initialEntries={['/assets/a1']}><Routes><Route path="/assets/:id" element={<Page />} /></Routes></MemoryRouter>)

    expect(await screen.findByLabelText('Health score 69/100. Status: Low.')).toBeTruthy()
    expect(screen.queryByText('Not assessed')).toBeNull()
    expect(screen.queryByText('First upload, no history yet')).toBeNull()
    expect(screen.getByText('Score from the latest upload')).toBeTruthy()

    const openTab = (name: RegExp) => {
      const tab = screen.getByRole('tab', { name })
      fireEvent.mouseDown(tab)
      fireEvent.click(tab)
    }
    openTab(/Performance/)
    expect(await screen.findByRole('heading', { name: 'Latest Evaluation' })).toBeTruthy()
    expect(screen.getAllByLabelText('Health score 69/100. Status: Low.').length).toBeGreaterThanOrEqual(2)
    expect(screen.queryByText('Not assessed')).toBeNull()

    openTab(/Uploaded Files/)
    expect(screen.getAllByLabelText('Health score 69/100. Status: Low.').length).toBeGreaterThanOrEqual(2)

    openTab(/Performance/)
    for (const name of ['Wait Percent', 'Load Average 1m', 'Load Average 5m', 'Load Average 15m', 'Max Disk Utilization Percent']) {
      const label = screen.getByText(name)
      const box = label.closest('.bg-white')?.querySelector('input[type="checkbox"]') as HTMLInputElement
      fireEvent.click(box)
      await waitFor(() => expect(box.disabled).toBe(false))
    }

    await waitFor(() => expect(screen.getAllByLabelText('Health score 100/100. Status: Pass.').length).toBeGreaterThan(0))
    openTab(/Uploaded Files/)
    expect(screen.getAllByLabelText('Health score 69/100. Status: Low.').length).toBeGreaterThan(0)
    expect(screen.queryByLabelText('Health score 49/100. Status: Low.')).toBeNull()
  })

  it('shows the asset score on the inventory card, not the flattened file column', async () => {
    const { default: Page } = await import('@/pages/Assets')
    render(<MemoryRouter><Page /></MemoryRouter>)
    expect(await screen.findByLabelText('Health score 69/100. Status: Low.')).toBeTruthy()
    expect(screen.getByText('AIX-LAB')).toBeTruthy()
    expect(screen.queryByLabelText('Health score 100/100. Status: Pass.')).toBeNull()
    expect(screen.queryByText('Not assessed')).toBeNull()
  })
})
