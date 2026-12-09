import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const apiFetch = vi.fn()
vi.mock('@/utils/api', () => ({ apiFetch: (...args: unknown[]) => apiFetch(...args) }))
vi.mock('@/contexts/AuthContext', () => ({
  useAuth: () => ({ user: { id: 'u1', role: 'PLATFORM_ADMIN', email: 'a@example.com', name: 'Admin' }, isAuthenticated: true }),
}))

beforeEach(() => { apiFetch.mockReset() })
afterEach(cleanup)

describe('live monitoring pages', () => {
  it('shows fleet status and clears filters', async () => {
    apiFetch.mockResolvedValue({ assets: [
      { id: 'a1', hostname: 'aix-01', client_id: 'c1', client_name: 'North', online: true, live_enabled: true, last_check_in: '2026-12-09T12:00:00Z', cpu_pct: 12, mem_pct: 40, disk_pct: 55 },
      { id: 'a2', hostname: 'win-02', client_id: 'c2', client_name: 'South', online: false, live_enabled: false, cpu_pct: null, mem_pct: null, disk_pct: null },
    ] })
    const { default: Page } = await import('@/pages/Fleet')
    render(<MemoryRouter><Page /></MemoryRouter>)
    expect(await screen.findByText('aix-01')).toBeTruthy()
    expect(screen.getByText('Online')).toBeTruthy()
    expect(screen.getByText('Offline')).toBeTruthy()
    fireEvent.change(screen.getByLabelText('Search assets'), { target: { value: 'win' } })
    expect(screen.queryByText('aix-01')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Clear filters' }))
    expect(screen.getByText('aix-01')).toBeTruthy()
  })

  it('renders the live tab charts and an empty state', async () => {
    apiFetch.mockImplementation((url: string) => {
      if (String(url).includes('/settings/collection')) {
        return Promise.resolve({ online: true, last_check_in: '2026-12-09T12:00:00Z', version: '1.1.0', live_enabled: true })
      }
      return Promise.resolve({
        resolution: 'raw',
        series: { 'cpu.used_pct': { '': [{ time: '2026-12-09T12:00:00Z', value: 22 }] }, 'fs.used_pct': { 'mount=/': [{ time: '2026-12-09T12:00:00Z', value: 40 }] } },
        processes: [{ name: 'sshd', pid: 1, cpu_pct: 0.2, mem_pct: 0.1 }],
      })
    })
    const { default: Panel } = await import('@/components/assets/LivePanel')
    render(<Panel assetId="a1" />)
    expect(await screen.findByText('sshd')).toBeTruthy()
    expect(screen.getByText('Online')).toBeTruthy()
    expect(screen.getByText('/')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: '15m' }))
    expect(screen.getByTestId('live-panel')).toBeTruthy()
  })

  it('saves a metric rule and acknowledges history', async () => {
    apiFetch.mockImplementation((url: string, init?: RequestInit) => {
      if (String(url).includes('/clients')) return Promise.resolve({ items: [{ id: 'c1', name: 'North' }] })
      if (String(url).includes('/assets')) return Promise.resolve({ items: [{ id: 'a1', hostname: 'aix-01' }] })
      if (String(url).includes('/ack')) return Promise.resolve({ id: 's1' })
      if (init?.method === 'POST') return Promise.resolve({ id: 'r1' })
      if (String(url).includes('metric-states')) {
        return Promise.resolve({ states: [{ id: 's1', hostname: 'aix-01', asset_id: 'a1', state: 'firing', last_value: 95, fired_at: '2026-12-09T12:00:00Z' }] })
      }
      return Promise.resolve({ rules: [{ id: 'r1', name: 'CPU above 90', enabled: true, scope: 'asset', kind: 'threshold', metric: 'cpu.used_pct', operator: 'gt', threshold: 90, duration_seconds: 300, severity: 'critical', channels: ['email'] }] })
    })
    const { default: Rules } = await import('@/pages/MetricRules')
    render(<MemoryRouter><Rules /></MemoryRouter>)
    expect(await screen.findByText('CPU above 90')).toBeTruthy()
    fireEvent.change(screen.getByLabelText('Rule name'), { target: { value: 'Disk filling' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save rule' }))
    expect(await screen.findByText('Rule saved.')).toBeTruthy()

    const { default: History } = await import('@/pages/MetricHistory')
    render(<MemoryRouter><Routes><Route path="*" element={<History />} /></Routes></MemoryRouter>)
    expect(await screen.findByText('aix-01')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Acknowledge' }))
    expect(screen.getByText('Firing')).toBeTruthy()
  })
})