import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { chooseSelectOption } from '@/test/select'
import { daysUntilPurge, formatPurgeDate, purgeCountdownLabel, purgeDateFromNow } from '@/utils/clientRetention'

const auth: any = {
  isAuthenticated: true,
  mfaRequired: false,
  user: { id: 'u1', email: 'ada@harbour.example', name: 'Ada Mensah', role: 'PLATFORM_ADMIN', clientId: null },
  hasRole: () => true,
  logout: vi.fn(),
}
vi.mock('@/contexts/AuthContext', () => ({ useAuth: () => auth, AuthProvider: ({ children }: any) => children }))

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })

const DAY = 24 * 60 * 60 * 1000
const inDays = (n: number) => new Date(Date.now() + n * DAY - 60_000).toISOString()

let client: any
let calls: { url: string; method: string }[]

const activeClients = [{ id: 'c1', name: 'Harbour Trust Bank', status: 'active', is_active: true }]
const deactivatedClients = [{ id: 'c9', name: 'Old Mill Retail', status: 'active', is_active: false, purge_after: inDays(12) }]

beforeEach(() => {
  auth.user.role = 'PLATFORM_ADMIN'
  calls = []
  client = {
    id: 'c1', name: 'Harbour Trust Bank', is_active: true, retention_days: 60,
    created_at: '2026-01-01T00:00:00Z', updated_at: '2026-01-01T00:00:00Z',
    deactivated_at: null, purge_after: null,
  }
  vi.stubGlobal('fetch', vi.fn((u: string, init?: RequestInit) => {
    const url = String(u)
    const method = (init?.method || 'GET').toUpperCase()
    calls.push({ url, method })
    if (url.endsWith('/api/v1/clients/c1/deactivate') && method === 'POST') {
      client = { ...client, is_active: false, deactivated_at: new Date().toISOString(), purge_after: inDays(60) }
      return Promise.resolve(json(client))
    }
    if (url.endsWith('/api/v1/clients/c1/restore') && method === 'POST') {
      client = { ...client, is_active: true, deactivated_at: null, purge_after: null }
      return Promise.resolve(json(client))
    }
    if (url.match(/\/api\/v1\/clients\/c1$/)) return Promise.resolve(json(client))
    if (url.includes('/api/v1/clients/?status=deactivated') || url.includes('/api/v1/clients?status=deactivated')) {
      return Promise.resolve(json({ items: deactivatedClients, total: 1, pages: 1 }))
    }
    if (url.includes('/api/v1/clients')) {
      if (url.includes('business-units') || url.includes('system-groups')) return Promise.resolve(json([]))
      return Promise.resolve(json({ items: activeClients, total: 1, pages: 1 }))
    }
    return Promise.resolve(json({ items: [], total: 0, pages: 1 }))
  }))
})

afterEach(() => { cleanup(); vi.unstubAllGlobals() })

describe('client retention helpers', () => {
  it('counts whole days and formats dates without em dashes', () => {
    const now = new Date('2026-12-10T12:00:00Z')
    expect(daysUntilPurge('2027-02-08T12:00:00Z', now)).toBe(60)
    expect(daysUntilPurge('2026-12-10T11:00:00Z', now)).toBe(0)
    expect(daysUntilPurge(null, now)).toBeNull()
    expect(purgeCountdownLabel('2026-12-11T12:00:00Z', now)).toBe('Deletes in 1 day')
    expect(purgeCountdownLabel('2026-12-22T12:00:00Z', now)).toBe('Deletes in 12 days')
    expect(purgeCountdownLabel('2026-12-01T12:00:00Z', now)).toBe('Deletes today')
    expect(formatPurgeDate('2027-02-08T12:00:00Z')).toBe('8 February 2027')
    expect(purgeDateFromNow(60, now).toISOString()).toBe('2027-02-08T12:00:00.000Z')
  })
})

async function renderDetail() {
  const { default: Page } = await import('@/pages/ClientDetail')
  return render(
      <MemoryRouter initialEntries={['/clients/c1']}>
        <Routes><Route path="/clients/:id" element={<Page />} /></Routes>
      </MemoryRouter>,
  )
}

describe('client detail retention actions', () => {
  it('deactivates only after both confirmations and highlights each invalid field', async () => {
    await renderDetail()
    fireEvent.click(await screen.findByRole('button', { name: /Deactivate client/ }))
    const dialogText = document.body.textContent || ''
    expect(dialogText).toContain('60 day retention period')
    expect(dialogText).toContain('What stops immediately')
    expect(dialogText).toContain('You can restore it until')
    expect(dialogText).toContain('all of its data is permanently deleted')
    expect(dialogText).not.toContain('\u2014')

    const confirmButtons = screen.getAllByRole('button', { name: /Deactivate client/ })
    const confirm = confirmButtons[confirmButtons.length - 1]
    fireEvent.click(confirm)
    const nameInput = screen.getByLabelText('Type Harbour Trust Bank to confirm')
    const wordInput = screen.getByLabelText('Type delete to confirm')
    expect(nameInput.getAttribute('aria-invalid')).toBe('true')
    expect(wordInput.getAttribute('aria-invalid')).toBe('true')
    expect(calls.some((c) => c.url.endsWith('/deactivate'))).toBe(false)

    fireEvent.change(nameInput, { target: { value: 'Harbour Trust Bank' } })
    fireEvent.click(confirm)
    expect(nameInput.getAttribute('aria-invalid')).toBeNull()
    expect(wordInput.getAttribute('aria-invalid')).toBe('true')

    fireEvent.change(wordInput, { target: { value: 'delete' } })
    fireEvent.click(confirm)
    await waitFor(() => expect(calls.some((c) => c.url.endsWith('/c1/deactivate') && c.method === 'POST')).toBe(true))
    expect(await screen.findByRole('status')).toBeTruthy()
    expect(screen.getByRole('status').textContent).toContain('permanently deleted on')
    expect(screen.getAllByText(/Deletes in 60 days/).length).toBeGreaterThan(0)
  })

  it('shows the notice with a restore action on a deactivated client and restores it', async () => {
    client = { ...client, is_active: false, deactivated_at: new Date().toISOString(), purge_after: inDays(12) }
    await renderDetail()
    const notice = await screen.findByRole('status')
    expect(notice.textContent).toContain('in 12 days')
    expect(notice.textContent).toContain('read-only')
    expect(screen.queryByRole('button', { name: /Deactivate client/ })).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: /Restore client/ }))
    await waitFor(() => expect(calls.some((c) => c.url.endsWith('/c1/restore') && c.method === 'POST')).toBe(true))
    await waitFor(() => expect(screen.queryByRole('status')).toBeNull())
  })

  it('keeps deactivate and restore away from other roles', async () => {
    auth.user.role = 'CLIENT_ADMIN'
    await renderDetail()
    await screen.findByRole('heading', { name: 'Harbour Trust Bank' })
    expect(screen.queryByRole('button', { name: /Deactivate client/ })).toBeNull()
  })
})

describe('clients list deactivated filter', () => {
  it('lists deactivated clients only under the Deactivated filter with a countdown badge', async () => {
    const { default: Page } = await import('@/pages/Clients')
    render(<MemoryRouter><Page /></MemoryRouter>)
    expect(await screen.findByRole('link', { name: 'Harbour Trust Bank' })).toBeTruthy()
    expect(screen.queryByText('Old Mill Retail')).toBeNull()
    expect(screen.queryByRole('button', { name: 'Clear filters' })).toBeNull()
    await chooseSelectOption('Filter by status', 'Deactivated')
    expect(await screen.findByRole('link', { name: 'Old Mill Retail' })).toBeTruthy()
    expect(screen.getByText('Deletes in 12 days')).toBeTruthy()
    expect(screen.queryByRole('link', { name: 'Harbour Trust Bank' })).toBeNull()
    expect(screen.queryByRole('button', { name: 'Edit Old Mill Retail' })).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Clear filters' }))
    expect(await screen.findByRole('link', { name: 'Harbour Trust Bank' })).toBeTruthy()
  })
})
