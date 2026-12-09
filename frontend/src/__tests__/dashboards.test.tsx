import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, expect, it, vi } from 'vitest'

const apiFetch = vi.fn()
vi.mock('@/utils/api', () => ({ apiFetch: (...args: unknown[]) => apiFetch(...args) }))

afterEach(cleanup)

it('lists templates and saved dashboards', async () => {
  apiFetch.mockImplementation((url: string) => {
    if (String(url).includes('templates')) {
      return Promise.resolve({ templates: [
        { key: 'fleet', name: 'Fleet', description: 'Estate' },
        { key: 'linux', name: 'Linux host', description: 'Linux' },
        { key: 'windows', name: 'Windows host', description: 'Windows' },
        { key: 'aix', name: 'AIX/VIOS host', description: 'AIX' },
      ] })
    }
    return Promise.resolve({ dashboards: [{ id: 'd1', name: 'Estate', shared: true, document: { panels: [] } }] })
  })
  const { default: Page } = await import('@/pages/Dashboards')
  render(<MemoryRouter><Page /></MemoryRouter>)
  expect(await screen.findByText('Estate')).toBeTruthy()
  expect(screen.getByRole('button', { name: 'Linux host' })).toBeTruthy()
  expect(screen.getByRole('button', { name: 'Windows host' })).toBeTruthy()
  expect(screen.getByRole('button', { name: 'AIX/VIOS host' })).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Fleet' }))
})
