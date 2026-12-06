import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'

const auth: any = {
  isAuthenticated: true,
  mfaRequired: false,
  user: { id: 'u1', email: 'ada@harbour.example', name: 'Ada Mensah', role: 'PLATFORM_ADMIN', clientId: 'c1' },
  hasRole: () => true,
  logout: vi.fn(),
}
vi.mock('@/contexts/AuthContext', () => ({ useAuth: () => auth, AuthProvider: ({ children }: any) => children }))

const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } })

beforeEach(() => {
  vi.stubGlobal('fetch', vi.fn((u: string) => {
    const url = String(u)
    if (url.includes('/api/v1/audit/summary')) return Promise.resolve(json({ events_today: 1, active_users_today: 1, destructive_actions: 0, failed_logins: 0 }))
    if (url.includes('/api/v1/audit')) return Promise.resolve(json({ items: [], total: 0, pages: 1 }))
    if (url.includes('/api/v1/users')) return Promise.resolve(json({ items: [{ email: 'ada@harbour.example', full_name: 'Ada Mensah' }], total: 1, pages: 1 }))
    if (url.includes('/api/v1/clients')) return Promise.resolve(json({ items: [{ id: 'c1', name: 'Harbour Trust' }], total: 1, pages: 1 }))
    if (url.includes('/api/v1/assets')) return Promise.resolve(json({ items: [{ id: 'a1', hostname: 'aix-lab-01', tenant_id: 'c1', os_version: 'AIX 7.2', system_type: 'AIX', status: 'online' }], total: 1, pages: 1 }))
    if (url.includes('/api/v1/system-types')) return Promise.resolve(json({ items: [{ label: 'AIX', category: 'unix', versions: [{ label: 'AIX 7.2' }] }] }))
    if (url.includes('/api/v1/alerts')) return Promise.resolve(json({ items: [], total: 0, pages: 1 }))
    return Promise.resolve(json({ items: [], total: 0, pages: 1 }))
  }))
})

afterEach(() => { cleanup(); vi.unstubAllGlobals() })

function follows(earlier: HTMLElement, later: HTMLElement) {
  return Boolean(earlier.compareDocumentPosition(later) & Node.DOCUMENT_POSITION_FOLLOWING)
}

describe('inline filter rows', () => {
  it('keeps audit filters on the search row and hides Clear filters until one is active', async () => {
    const { default: Page } = await import('@/pages/Audit')
    render(<MemoryRouter><Page /></MemoryRouter>)
    expect(await screen.findByRole('button', { name: 'Export logs' })).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Filters' })).toBeNull()
    const search = screen.getByPlaceholderText('Search user, resource or IP...')
    const action = screen.getByRole('combobox', { name: 'Action' })
    expect(follows(search, action)).toBe(true)
    expect(follows(action, screen.getByRole('combobox', { name: 'Resource' }))).toBe(true)
    expect(follows(screen.getByRole('combobox', { name: 'Resource' }), screen.getByRole('combobox', { name: 'User' }))).toBe(true)
    expect(screen.getByLabelText('From date').getAttribute('placeholder')).toBe('From date')
    expect(screen.getByLabelText('To date').getAttribute('placeholder')).toBe('To date')
    expect(screen.queryByRole('button', { name: 'Clear filters' })).toBeNull()
    fireEvent.change(search, { target: { value: '10.2.0.14' } })
    fireEvent.click(screen.getByRole('button', { name: 'Clear filters' }))
    expect((search as HTMLInputElement).value).toBe('')
    expect(screen.queryByRole('button', { name: 'Clear filters' })).toBeNull()
  })

  it('puts the client filter immediately after search on Alerts, then status and system', async () => {
    const { default: Page } = await import('@/pages/Alerts')
    render(<MemoryRouter><Page /></MemoryRouter>)
    const search = await screen.findByPlaceholderText('Search alert message...')
    const client = screen.getByRole('combobox', { name: 'Filter by client' })
    const status = screen.getByRole('combobox', { name: 'Filter by status' })
    const system = screen.getByRole('combobox', { name: 'Filter by system' })
    expect(follows(search, client)).toBe(true)
    expect(follows(client, status)).toBe(true)
    expect(follows(status, system)).toBe(true)
    expect(screen.queryByRole('button', { name: 'Clear filters' })).toBeNull()
    fireEvent.click(within(screen.getByRole('group', { name: 'Severity' })).getByRole('button', { name: 'Critical' }))
    expect(screen.getByRole('button', { name: 'Clear filters' })).toBeTruthy()
    expect(follows(system, screen.getByRole('button', { name: 'Clear filters' }))).toBe(true)
  })

  it('orders asset filters as search, client, status, OS type, system type', async () => {
    const { default: Page } = await import('@/pages/Assets')
    render(<MemoryRouter><Page /></MemoryRouter>)
    const search = await screen.findByPlaceholderText('Search hostname, machine ID, client...')
    const client = screen.getByRole('combobox', { name: 'Filter by client' })
    const status = screen.getByRole('combobox', { name: 'Filter by status' })
    const os = screen.getByRole('combobox', { name: 'Filter by OS type' })
    const system = screen.getByRole('combobox', { name: 'Filter by system type' })
    expect(follows(search, client)).toBe(true)
    expect(follows(client, status)).toBe(true)
    expect(follows(status, os)).toBe(true)
    expect(follows(os, system)).toBe(true)
    expect(screen.queryByRole('button', { name: 'Clear filters' })).toBeNull()
    expect(screen.queryByRole('button', { name: 'Reset' })).toBeNull()
    fireEvent.change(search, { target: { value: 'aix' } })
    const clear = screen.getByRole('button', { name: 'Clear filters' })
    expect(follows(system, clear)).toBe(true)
    expect(clear.className).toContain('bg-transparent')
    expect(clear.className).toContain('border-0')
    expect(clear.className).not.toContain('rounded')
    fireEvent.click(clear)
    expect((search as HTMLInputElement).value).toBe('')
  })
})
