import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'

const auth: any = {}
vi.mock('@/contexts/AuthContext', () => ({ useAuth: () => auth, AuthProvider: ({ children }: any) => children }))

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), {
  status,
  headers: { 'Content-Type': 'application/json' },
})

const parsed = {
  date: '2026-10-17T08:00:00Z',
  categories: {
    cpu_processor: {
      status: 'warning',
      metrics: {
        load_average_1m: { value: 36.06, score: 50, severity: 'warning' },
        load_average_5m: { value: 41.44, score: 48, severity: 'warning' },
        wait_percent: { value: 2, score: 100, severity: 'healthy' },
        idle_percent: { value: 80, score: 100, severity: 'healthy' },
      },
    },
    disk_storage_performance: {
      status: 'warning',
      metrics: { max_disk_utilization_percent: { value: 92.4, score: 48, severity: 'warning' } },
    },
    memory: {
      status: 'healthy',
      metrics: { memory_used_percent: { value: 10, score: 100, severity: 'healthy' } },
    },
  },
  overall_score_evaluation: { low_below: 85, warning_below: 70, critical_below: 40 },
}

let inputs: { excluded_categories: string[]; excluded_checks: string[] } = { excluded_categories: [], excluded_checks: [] }
let fetchMock: ReturnType<typeof vi.fn>

beforeEach(() => {
  inputs = { excluded_categories: [], excluded_checks: [] }
  Object.assign(auth, {
    isAuthenticated: true, mfaRequired: false, onboardingStep: null, passwordMinLength: null,
    user: { id: 'u1', email: 'admin@example.com', name: 'Admin', role: 'PLATFORM_ADMIN' },
    hasRole: (roles: string[]) => roles.includes('PLATFORM_ADMIN'), logout: vi.fn(),
  })
  fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input)
    if (url.includes('/reassess')) return Promise.resolve(json({ detail: 'This asset only has a JSON archive, so there is no raw capture to reassess.' }, 409))
    if (url.includes('/api/v1/assets/a1') && init?.method === 'PUT') {
      inputs = JSON.parse(String(init.body)).assessment_inputs
      return Promise.resolve(json({
        id: 'a1', hostname: 'json-host', tenant_id: 'c1', os_version: 'AIX 7.2',
        assessment_inputs: inputs, health_score: 100, status: 'online',
      }))
    }
    if (url.includes('/api/v1/assets/a1')) {
      return Promise.resolve(json({
        id: 'a1', hostname: 'json-host', tenant_id: 'c1', os_version: 'AIX 7.2',
        assessment_inputs: inputs, health_score: inputs.excluded_categories.length ? 100 : 30, status: 'online',
      }))
    }
    if (url.includes('/api/v1/upload/?asset_id=a1')) {
      return Promise.resolve(json({ items: [{
        upload_id: 'u1', original_name: 'host-20261017T080000Z.tar.gz', file_size: 10,
        status: 'completed', created_at: '2026-10-17T09:00:00Z',
      }] }))
    }
    if (url.includes('/api/v1/analysis/by-asset/a1')) {
      return Promise.resolve(json({ items: [{
        upload_id: 'u1', status: 'completed', overall_health_score: 30, overall_status: 'critical',
        generated_at: '2026-10-17T08:00:00Z',
      }] }))
    }
    if (url.includes('/api/v1/analysis/upload/u1/analysis')) {
      return Promise.resolve(json({
        parser_used: 'json_schema_v2', overall_health_score: 30, overall_status: 'critical',
        parsed_metrics: parsed,
        raw_sections: { collection: '##### [C01] date\nstored inside the collector JSON' },
      }))
    }
    if (url.includes('/api/v1/clients/')) return Promise.resolve(json({ name: 'Example Client' }))
    if (url.includes('/api/v1/assets/')) return Promise.resolve(json({ items: [], total: 0, pages: 1 }))
    return Promise.resolve(json({ items: [], total: 0, pages: 1 }))
  })
  vi.stubGlobal('fetch', fetchMock)
  vi.spyOn(console, 'error').mockImplementation(() => {})
})

afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.restoreAllMocks() })

function metricBox(name: string): HTMLInputElement {
  const label = screen.getByText(name)
  const card = label.closest('.bg-white') as HTMLElement
  const box = card.querySelector('input[type="checkbox"]')
  if (!box) throw new Error(`No checkbox for ${name}`)
  return box as HTMLInputElement
}

describe('JSON archive exclusions', () => {
  it('recalculates the score without the raw-capture toast and shows a mixed category', async () => {
    const { default: Page } = await import('@/pages/AssetDetail')
    render(<MemoryRouter initialEntries={['/assets/a1']}><Routes><Route path="/assets/:id" element={<Page />} /></Routes></MemoryRouter>)
    const reassess = await screen.findByRole('button', { name: 'Reassess' })
    expect((reassess as HTMLButtonElement).disabled).toBe(true)

    fireEvent.mouseDown(screen.getByRole('tab', { name: /Performance/ }))
    fireEvent.click(screen.getByRole('tab', { name: /Performance/ }))
    expect(await screen.findByText("Unticked categories are left out of this asset's score.")).toBeTruthy()

    fireEvent.click(metricBox('Load Average 1m'))
    await waitFor(() => expect(metricBox('Load Average 1m').disabled).toBe(false))
    fireEvent.click(metricBox('Load Average 5m'))
    await waitFor(() => expect(metricBox('Load Average 5m').disabled).toBe(false))

    const cpu = screen.getByRole('checkbox', { name: 'CPU / Processor' }) as HTMLInputElement
    const all = screen.getByRole('checkbox', { name: 'All metrics' }) as HTMLInputElement
    expect(cpu.getAttribute('data-state')).toBe('mixed')
    expect(cpu.getAttribute('aria-checked')).toBe('mixed')
    expect(cpu.indeterminate).toBe(true)
    expect(cpu.checked).toBe(false)
    expect(all.getAttribute('data-state')).toBe('mixed')
    expect(all.indeterminate).toBe(true)

    fireEvent.click(screen.getByRole('checkbox', { name: 'Disk / Storage Performance' }))
    await waitFor(() => expect(screen.getAllByLabelText('Health score 100/100. Status: Pass.').length).toBeGreaterThan(0))
    expect(screen.queryByRole('status')).toBeNull()
    const tip = screen.getByRole('tooltip')
    expect(tip.className).toContain('hidden')
    expect(tip.className).not.toContain('bg-[#FEF2F2]')
    expect(fetchMock.mock.calls.some((call) => String(call[0]).includes('/reassess'))).toBe(false)
    const puts = fetchMock.mock.calls.filter((call) => String(call[0]).includes('/api/v1/assets/a1') && call[1]?.method === 'PUT')
    expect(puts.length).toBeGreaterThan(0)
    const last = JSON.parse(String(puts[puts.length - 1][1].body)).assessment_inputs
    expect(last.excluded_categories).toContain('disk_storage_performance')
    expect(last.excluded_checks).toEqual(expect.arrayContaining(['cpu_processor:load_average_1m', 'cpu_processor:load_average_5m']))
  })
})
