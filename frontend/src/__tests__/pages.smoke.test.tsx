// Every page renders for every role against an API that returns empty data,
// without throwing. Catches broken imports, undefined access on empty
// responses and role-gating crashes.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import type { ComponentType } from 'react'

const auth: any = {}
vi.mock('@/contexts/AuthContext', () => ({ useAuth: () => auth, AuthProvider: ({ children }: any) => children }))

const pages: Record<string, () => Promise<{ default: ComponentType }>> = {
  Dashboard: () => import('@/pages/Dashboard'),
  Scripts: () => import('@/pages/Scripts'),
  Systems: () => import('@/pages/Systems'),
  Upload: () => import('@/pages/Upload'),
  Analytics: () => import('@/pages/Analytics'),
  Clients: () => import('@/pages/Clients'),
  Assets: () => import('@/pages/Assets'),
  Alerts: () => import('@/pages/Alerts'),
  Operations: () => import('@/pages/Operations'),
  Reports: () => import('@/pages/Reports'),
  Users: () => import('@/pages/Users'),
  Audit: () => import('@/pages/Audit'),
  Settings: () => import('@/pages/Settings'),
  Guide: () => import('@/pages/Guide'),
  ReportBuilder: () => import('@/pages/ReportBuilder'),
}
const detail: Record<string, [string, () => Promise<{ default: ComponentType }>]> = {
  ClientDetail: ['/clients/:id', () => import('@/pages/ClientDetail')],
  AssetDetail: ['/assets/:id', () => import('@/pages/AssetDetail')],
  AnalysisResult: ['/upload/:uploadId/results', () => import('@/pages/AnalysisResult')],
}

// Endpoints that answer with a bare JSON array rather than a page object.
const ARRAY_ENDPOINTS = [/\/templates/, /\/business-units/, /\/system-groups/, /\/schedules(\?|$)/, /\/thresholds/, /maintenance-windows/, /\/oncall/]
const empty = (url: string) => new Response(
  JSON.stringify(ARRAY_ENDPOINTS.some((r) => r.test(url)) ? [] : { items: [], total: 0, pages: 1, data: [] }),
  { status: 200, headers: { 'Content-Type': 'application/json' } },
)

describe.each(['PLATFORM_ADMIN', 'CLIENT_ADMIN', 'OPERATOR', 'READ_ONLY'])('pages as %s', (role) => {
  beforeEach(() => {
    Object.assign(auth, {
      isAuthenticated: true, mfaRequired: false, onboardingStep: null, passwordMinLength: null,
      user: { id: 'u1', email: 'u@example.com', name: 'User', role, clientId: role === 'PLATFORM_ADMIN' ? undefined : 'c1' },
      hasRole: (rs: string[]) => rs.includes(role), logout: vi.fn(),
    })
    vi.stubGlobal('fetch', vi.fn((u: string) => Promise.resolve(empty(String(u)))))
    vi.spyOn(console, 'error').mockImplementation(() => {})
    vi.spyOn(console, 'warn').mockImplementation(() => {})
  })
  afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.restoreAllMocks() })

  it.each(Object.keys(pages))('%s renders', async (name) => {
    const { default: Page } = await pages[name]()
    const { container } = render(<MemoryRouter><Page /></MemoryRouter>)
    await screen.findAllByText(/./)
    expect(container.textContent?.length).toBeGreaterThan(0)
  })

  it.each(Object.keys(detail))('%s renders', async (name) => {
    const [path, load] = detail[name]
    const { default: Page } = await load()
    const url = path.replace(/:[a-zA-Z]+/, '00000000-0000-0000-0000-000000000001')
    const { container } = render(<MemoryRouter initialEntries={[url]}><Routes><Route path={path} element={<Page />} /></Routes></MemoryRouter>)
    await screen.findAllByText(/./)
    expect(container.textContent?.length).toBeGreaterThan(0)
  })
})

// BRD: Read-Only Viewers "Export data in standard formats". Export is shown to
// every role on Alerts and Health Analytics; alert settings stay hidden from Read-Only.
describe.each(['PLATFORM_ADMIN', 'OPERATOR', 'READ_ONLY'])('exports as %s', (role) => {
  beforeEach(() => {
    Object.assign(auth, {
      isAuthenticated: true, mfaRequired: false, onboardingStep: null, passwordMinLength: null,
      user: { id: 'u1', email: 'u@example.com', name: 'User', role, clientId: role === 'PLATFORM_ADMIN' ? undefined : 'c1' },
      hasRole: (rs: string[]) => rs.includes(role), logout: vi.fn(),
    })
    vi.stubGlobal('fetch', vi.fn((u: string) => Promise.resolve(empty(String(u)))))
    vi.spyOn(console, 'error').mockImplementation(() => {})
  })
  afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.restoreAllMocks() })

  it('Alerts shows Export alerts', async () => {
    const { default: Page } = await pages.Alerts()
    render(<MemoryRouter><Page /></MemoryRouter>)
    expect(await screen.findByRole('button', { name: /^Export alerts$/ })).toBeTruthy()
    expect(screen.queryByRole('button', { name: /Alert settings/ }) === null).toBe(role === 'READ_ONLY')
  })

  it('Health Analytics shows Export analytics', async () => {
    const { default: Page } = await pages.Analytics()
    render(<MemoryRouter><Page /></MemoryRouter>)
    expect(await screen.findByRole('button', { name: /^Export analytics$/ })).toBeTruthy()
  })
})
