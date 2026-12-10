import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom'

const auth: any = {
  isAuthenticated: true,
  mfaRequired: false,
  user: { id: 'u1', email: 'ada@harbour.example', name: 'Ada Mensah', role: 'PLATFORM_ADMIN', clientId: 'c1' },
  hasRole: () => true,
  logout: vi.fn(),
}
vi.mock('@/contexts/AuthContext', () => ({ useAuth: () => auth, AuthProvider: ({ children }: any) => children }))

const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } })

const clients = [
  { id: 'c1', name: 'Loveworld Nottingham', industry: 'Other', contact_name: 'Sarah Adeyemi', contact_email: 'sarah@loveworld.example', contact_phone: '+44 115 496 0123', status: 'active' },
  { id: 'c2', name: 'Harbour Trust Bank', industry: 'Banking & Finance', contact_name: 'James Okafor', contact_email: 'james@harbour.example', contact_phone: '+44 20 7946 0102', status: 'active' },
]
const assets = [
  { id: 'a1', tenant_id: 'c1', status: 'offline' },
  { id: 'a2', tenant_id: 'c2', status: 'online' },
  { id: 'a3', tenant_id: 'c2', status: 'online' },
]
const analyses: Record<string, any[]> = {
  a1: [],
  a2: [{ overall_health_score: 78, overall_status: 'low', generated_at: '2026-12-09T10:00:00Z' }],
  a3: [{ overall_health_score: 90, overall_status: 'pass', generated_at: '2026-12-09T11:00:00Z' }],
}

beforeEach(() => {
  auth.user.role = 'PLATFORM_ADMIN'
  vi.stubGlobal('fetch', vi.fn((u: string) => {
    const url = String(u)
    if (url.includes('/api/v1/clients')) return Promise.resolve(json({ items: clients, total: 2, pages: 1 }))
    if (url.includes('/api/v1/assets')) return Promise.resolve(json({ items: assets, total: 3, pages: 1 }))
    const m = url.match(/\/api\/v1\/analysis\/by-asset\/([^/?]+)/)
    if (m) return Promise.resolve(json({ items: analyses[m[1]] || [] }))
    return Promise.resolve(json({ items: [], total: 0, pages: 1 }))
  }))
})

afterEach(() => { cleanup(); vi.unstubAllGlobals() })

function LocationProbe() {
  const loc = useLocation()
  return <div data-testid="location">{loc.pathname}</div>
}

async function renderPage() {
  const { default: Page } = await import('@/pages/Clients')
  return render(
      <MemoryRouter initialEntries={['/clients']}>
        <Routes>
          <Route path="/clients" element={<Page />} />
          <Route path="/clients/:id" element={<LocationProbe />} />
        </Routes>
      </MemoryRouter>,
  )
}

describe('clients directory', () => {
  it('lists clients in one divided directory with correct plurals and a quiet no-score placeholder', async () => {
    await renderPage()
    expect(await screen.findByRole('link', { name: 'Loveworld Nottingham' })).toBeTruthy()
    const list = screen.getByRole('list')
    const rows = within(list).getAllByRole('listitem')
    expect(rows).toHaveLength(2)
    const loveworld = rows.find((r) => r.textContent?.includes('Loveworld Nottingham'))!
    const harbour = rows.find((r) => r.textContent?.includes('Harbour Trust Bank'))!
    expect(loveworld.textContent).toContain('1 asset')
    expect(loveworld.textContent).not.toContain('1 assets')
    expect(harbour.textContent).toContain('2 assets')
    expect(loveworld.textContent).toContain('No score')
    expect(harbour.textContent).toContain('78')
    expect(harbour.textContent).toContain('Low')
    // No health rings in the directory.
    expect(screen.queryByLabelText(/Health score/)).toBeNull()
    expect(list.querySelector('.rounded-full')).toBeNull()
    expect(screen.queryByText('View Details')).toBeNull()
  })

  it('keeps view, manage and edit actions on each row', async () => {
    await renderPage()
    await screen.findByRole('link', { name: 'Loveworld Nottingham' })
    fireEvent.click(screen.getByRole('button', { name: 'Manage Loveworld Nottingham' }))
    expect(await screen.findByRole('button', { name: 'Edit Client' })).toBeTruthy()
    fireEvent.click(screen.getAllByRole('button', { name: 'Close' })[0])
    fireEvent.click(screen.getByRole('button', { name: 'Edit Harbour Trust Bank' }))
    expect(await screen.findByRole('heading', { name: 'Edit Client' })).toBeTruthy()
  })

  it('opens the client page from the row view action', async () => {
    await renderPage()
    await screen.findByRole('link', { name: 'Loveworld Nottingham' })
    fireEvent.click(screen.getByRole('button', { name: 'View Loveworld Nottingham' }))
    expect((await screen.findByTestId('location')).textContent).toBe('/clients/c1')
  })

  it('hides edit for roles that cannot manage clients', async () => {
    auth.user.role = 'OPERATOR'
    await renderPage()
    await screen.findByRole('link', { name: 'Loveworld Nottingham' })
    expect(screen.queryByRole('button', { name: /^Edit / })).toBeNull()
    expect(screen.getByRole('button', { name: 'Manage Loveworld Nottingham' })).toBeTruthy()
  })
})
