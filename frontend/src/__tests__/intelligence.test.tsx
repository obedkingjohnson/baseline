import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'

vi.mock('@/utils/api', () => ({
  apiFetch: (url: string) => {
    if (String(url).includes('intelligence')) {
      return Promise.resolve({
        anomalies: [{ time: '2026-12-09T12:00:00Z', value: 90 }],
        forecast_days: 12,
        explanation: { source: 'rules', text: 'CPU is outside its usual hour.' },
      })
    }
    if (String(url).includes('assets')) return Promise.resolve({ items: [{ id: 'a1', hostname: 'aix-01' }] })
    return Promise.resolve({
      anomalies: [{ time: '2026-12-09T12:00:00Z', value: 90 }],
      forecast_days: 12,
      explanation: { source: 'rules', text: 'CPU is outside its usual hour.' },
    })
  },
}))

afterEach(cleanup)

it('shows the rule explanation and the disk forecast', async () => {
  const { default: Page } = await import('@/pages/Intelligence')
  render(<Page />)
  expect(await screen.findByText(/CPU is outside its usual hour/)).toBeTruthy()
  expect(screen.getByText(/12 days/)).toBeTruthy()
})
