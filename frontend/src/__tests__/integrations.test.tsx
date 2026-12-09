import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'

vi.mock('@/utils/api', () => ({
  apiFetch: (url: string) => {
    if (String(url).includes('clients')) return Promise.resolve({ items: [{ id: 'c1', name: 'North' }] })
    if (String(url).includes('discovery')) return Promise.resolve({ hosts: [{ id: 'h1', address: '10.0.0.5', source: 'agent', status: 'pending', services: [{ port: 22, name: 'ssh' }] }] })
    if (String(url).includes('checks')) return Promise.resolve({ checks: [] })
    return Promise.resolve({ logs: [{ time: '2026-12-09T12:00:00Z', source: 'syslog', severity: 'warning', message: 'disk nearly full' }] })
  },
}))

afterEach(cleanup)

it('shows a discovered host', async () => {
  const { default: Page } = await import('@/pages/Integrations')
  render(<Page />)
  expect(await screen.findByText('10.0.0.5')).toBeTruthy()
  expect(screen.getByRole('button', { name: 'Scan' })).toBeTruthy()
})
