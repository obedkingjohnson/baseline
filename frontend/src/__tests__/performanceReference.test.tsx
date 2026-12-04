import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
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
        load_average_1m: { value: 36.06, unit: 'load', severity: 'not_assessed' },
        load_average_5m: { value: 41.44, unit: 'load', severity: 'warning' },
        page_outs: { value: 12, unit: 'pages/s', severity: 'not_assessed' },
        logical_cpu_count: { value: 8, unit: 'count', severity: 'informational' },
      },
    },
    disk_storage_performance: {
      status: 'not_assessed',
      metrics: {
        max_disk_utilization_percent: { value: 92.4, unit: 'percent', severity: 'not_assessed', grade: 'Moderate' },
      },
    },
    memory: {
      status: 'healthy',
      metrics: { memory_used_percent: { value: 10, unit: 'percent', score: 100, severity: 'healthy' } },
    },
  },
  overall_score_evaluation: { low_below: 85, warning_below: 70, critical_below: 40 },
}

const healthChecks = [
  {
    check_name: 'load_average_1m',
    status: 'warning',
    message: 'Load Average 1m is 36.06 load and was reported warning.',
    details: { category: 'cpu_processor', metric: 'load_average_1m' },
  },
]

let inputs = {
  excluded_categories: [] as string[],
  excluded_checks: [
    'cpu_processor:load_average_1m',
    'cpu_processor:load_average_5m',
    'disk_storage_performance:max_disk_utilization_percent',
  ],
}

beforeEach(() => {
  inputs = {
    excluded_categories: [],
    excluded_checks: [
      'cpu_processor:load_average_1m',
      'cpu_processor:load_average_5m',
      'disk_storage_performance:max_disk_utilization_percent',
    ],
  }
  Object.assign(auth, {
    isAuthenticated: true, mfaRequired: false, onboardingStep: null, passwordMinLength: null,
    user: { id: 'u1', email: 'admin@example.com', name: 'Admin', role: 'PLATFORM_ADMIN' },
    hasRole: (roles: string[]) => roles.includes('PLATFORM_ADMIN'), logout: vi.fn(),
  })
  vi.stubGlobal('fetch', vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input)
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
        assessment_inputs: inputs, health_score: 100, status: 'online',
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
        upload_id: 'u1', status: 'completed', overall_health_score: 100, overall_status: 'healthy',
        generated_at: '2026-10-17T08:00:00Z',
      }] }))
    }
    if (url.includes('/api/v1/analysis/upload/u1/analysis')) {
      return Promise.resolve(json({
        parser_used: 'json_schema_v2', overall_health_score: 100, overall_status: 'healthy',
        parsed_metrics: parsed,
        health_checks: healthChecks,
      }))
    }
    if (url.includes('/api/v1/clients/')) return Promise.resolve(json({ name: 'Example Client' }))
    return Promise.resolve(json({ items: [], total: 0, pages: 1 }))
  }))
  vi.spyOn(console, 'error').mockImplementation(() => {})
})

afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.restoreAllMocks() })

function card(name: string): HTMLElement {
  const label = screen.getByText(name)
  const found = label.closest('.bg-white')
  if (!found) throw new Error(`No card for ${name}`)
  return found as HTMLElement
}

describe('Performance tab reference metrics and excluded grades', () => {
  it('keeps reference metrics visible without a score checkbox and keeps excluded grades', async () => {
    const { default: Page } = await import('@/pages/AssetDetail')
    render(<MemoryRouter initialEntries={['/assets/a1']}><Routes><Route path="/assets/:id" element={<Page />} /></Routes></MemoryRouter>)

    fireEvent.mouseDown(await screen.findByRole('tab', { name: /Performance/ }))
    fireEvent.click(screen.getByRole('tab', { name: /Performance/ }))
    expect(await screen.findByText('Page Outs')).toBeTruthy()

    const pageOuts = card('Page Outs')
    expect(pageOuts.textContent).toContain('Not assessed')
    expect(pageOuts.textContent).toContain('Not scored')
    expect(pageOuts.textContent).not.toContain('Include in score')
    expect(pageOuts.querySelector('input[type="checkbox"]')).toBeNull()

    const info = card('Logical Cpu Count')
    expect(info.textContent).toContain('Informational')
    expect(info.textContent).toContain('Not scored')
    expect(info.querySelector('input[type="checkbox"]')).toBeNull()

    for (const name of ['Load Average 1m', 'Load Average 5m', 'Max Disk Utilization Percent']) {
      const metric = card(name)
      expect(metric.textContent).toContain('Moderate')
      expect(metric.textContent).toContain('Excluded from score')
      expect(metric.textContent).not.toContain('Not assessed')
      const box = metric.querySelector('input[type="checkbox"]') as HTMLInputElement
      expect(box).toBeTruthy()
      expect(box.checked).toBe(false)
      expect(metric.textContent).toContain('Include in score')
    }

    const cpu = screen.getByRole('checkbox', { name: 'CPU / Processor' }) as HTMLInputElement
    const disk = screen.getByRole('checkbox', { name: 'Disk / Storage Performance' }) as HTMLInputElement
    const memory = screen.getByRole('checkbox', { name: 'Memory' }) as HTMLInputElement
    const all = screen.getByRole('checkbox', { name: 'All metrics' }) as HTMLInputElement
    expect(cpu.getAttribute('data-state')).toBe('unchecked')
    expect(disk.getAttribute('data-state')).toBe('unchecked')
    expect(memory.getAttribute('data-state')).toBe('checked')
    expect(all.getAttribute('data-state')).toBe('mixed')
    expect(screen.getByRole('heading', { name: 'CPU / Processor' })).toBeTruthy()
  })
})
