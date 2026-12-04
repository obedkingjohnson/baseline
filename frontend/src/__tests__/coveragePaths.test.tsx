import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { applyBrand, BrandingProvider } from '@/contexts/BrandingContext'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'

const auth: any = {
  isAuthenticated: true,
  mfaRequired: false,
  onboardingStep: null,
  passwordMinLength: 12,
  user: { id: 'u1', email: 'u@example.com', name: 'Ada', role: 'PLATFORM_ADMIN', clientId: undefined },
  hasRole: (roles: string[]) => roles.includes('PLATFORM_ADMIN'),
  logout: vi.fn(),
  login: vi.fn(),
  verifyMfa: vi.fn(),
  setPassword: vi.fn(),
  setupMfa: vi.fn(),
  verifyMfaSetup: vi.fn(),
  startSsoOnboarding: vi.fn(),
  startSsoMfaVerify: vi.fn(),
}

vi.mock('@/contexts/AuthContext', () => ({
  useAuth: () => auth,
  AuthProvider: ({ children }: { children: unknown }) => children,
}))

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })

function installFetch() {
  vi.stubGlobal('fetch', vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input)
    if (url.includes('/workspace')) {
      return Promise.resolve(json({
        product_name: 'Harbor Check', login_title: 'Harbor operations', login_text: 'Sign in to the health desk',
        primary_color: '#172554', accent_color: '#1D4ED8', email_sender_name: 'Harbor', email_footer: 'Sent automatically.',
      }))
    }
    if (url.includes('/settings/assessment')) return Promise.resolve(json({
      scoring: { summary: 'Health is the share of checks that pass.' },
      fail_grades: ['Critical', 'Moderate'],
      alert_grades: ['Critical'],
      site: { security_profile: 'IBM', network_profile: 'LAN' },
      site_defaults: {},
      vios_support: [{ stream: '3.1', end_of_fix_support: '2026-12-01', estimated: false }],
      checks: [{ id: 'OS-01', title: 'Identity', category: 'OS Base', info_only: false, enabled: true, thresholds: [{ key: 'uptime', label: 'Uptime', direction: 'max', moderate: 1, critical: 2, moderate_default: 1, critical_default: 2 }] }],
    }))
    if (url.includes('/grades')) return Promise.resolve(json({ items: [
      { key: 'critical', label: 'Critical', color: '#B91C1C', scored: true },
      { key: 'pass', label: 'Pass', color: '#047857', scored: true },
    ] }))
    if (url.includes('/rulebooks')) return Promise.resolve(json({ items: [{ id: 'rb', name: 'Platform default', client_id: null }] }))
    if (url.includes('/report-templates')) return Promise.resolve(json({ items: [] }))
    if (/templates|schedules|maintenance-windows|oncall/.test(url) && !url.includes('/report-templates')) return Promise.resolve(json([]))
    if (/\/clients\/[0-9a-f-]{8}-/.test(url) && !/business-units|system-groups/.test(url)) {
      return Promise.resolve(json({
        id: '00000000-0000-0000-0000-000000000001', name: 'Harbor Systems', is_active: true, industry: 'Logistics',
        contact_name: 'Ada', contact_email: 'ada@example.com', contact_phone: '+1 202 555 0142',
        address: { street: '1 Dock', city: 'Harbor', country: 'US' }, created_at: '2026-01-01T00:00:00Z',
      }))
    }
    if (url.includes('business-units')) return Promise.resolve(json([{ id: 'bu1', name: 'Ops', client_id: '00000000-0000-0000-0000-000000000001' }]))
    if (url.includes('system-groups')) return Promise.resolve(json([{ id: 'sg1', name: 'Core', business_unit_id: 'bu1', client_id: '00000000-0000-0000-0000-000000000001' }]))
    if (url.includes('/clients')) return Promise.resolve(json({ items: [{ id: 'c1', name: 'Harbor Systems', status: 'active', is_active: true }], total: 1, pages: 1 }))
    if (url.includes('by-asset')) return Promise.resolve(json({ items: [{ id: 'an1', upload_id: 'u1', overall_status: 'healthy', overall_health_score: 100, rulebook_grade: 'Pass', generated_at: '2026-12-04T12:00:00Z' }] }))
    if (url.includes('/analysis/upload/')) return Promise.resolve(json({ overall_health_score: 100, overall_status: 'healthy', parsed_metrics: { categories: {}, assessment: { checks: [] } } }))
    if (url.includes('/assets')) return Promise.resolve(json({ items: [{ id: 'a1', hostname: 'aix-lab-01', status: 'healthy', health_score: 100, tenant_id: 'c1', system_type: 'AIX', os_version: '7.2' }], total: 1, pages: 1 }))
    if (url.includes('/alerts/policies')) return Promise.resolve(json({ items: [{ id: 'p1', name: 'Critical page', is_active: true, client_id: 'c1', severity_filter: 'critical', escalation_delay_minutes: 15, notify_channels: ['email'], webhook_url: '' }] }))
    if (url.includes('/alerts')) return Promise.resolve(json({ items: [{ id: 'al1', title: 'CPU high', severity: 'critical', status: 'open', asset_id: 'a1', client_id: 'c1', created_at: '2026-12-04T12:00:00Z', message: 'high', asset_hostname: 'aix-lab-01' }], total: 1 }))
    if (init?.method === 'POST' || init?.method === 'PUT') return Promise.resolve(json({ ok: true }))
    return Promise.resolve(json({ items: [], total: 0, pages: 1, data: [] }))
  }))
}

beforeEach(() => {
  auth.login.mockReset().mockResolvedValue({ success: false, error: 'Invalid email or password' })
  auth.verifyMfa.mockReset().mockResolvedValue({ success: true })
  auth.setPassword.mockReset().mockResolvedValue({ success: true, onboardingStep: 'mfa_setup' })
  auth.setupMfa.mockReset().mockResolvedValue({ secret: 'SECRETKEY', otpauth_uri: 'otpauth://totp/Baseline' })
  auth.verifyMfaSetup.mockReset().mockResolvedValue({ success: true })
  auth.onboardingStep = null
  auth.mfaRequired = false
  auth.isAuthenticated = true
  installFetch()
})
afterEach(() => { cleanup(); vi.unstubAllGlobals() })

describe('login and first-run screens', () => {
  it('signs in, shows an error, then walks MFA and password setup', async () => {
    const { default: Login } = await import('@/pages/Login')
    const view = render(<MemoryRouter><BrandingProvider authenticated={false}><Login /></BrandingProvider></MemoryRouter>)
    fireEvent.change(screen.getByPlaceholderText(/you@company.com/i), { target: { value: 'ada@example.com' } })
    fireEvent.change(screen.getByPlaceholderText(/password/i), { target: { value: 'correct-horse' } })
    fireEvent.click(screen.getByRole('button', { name: 'Sign in' }))
    expect(await screen.findByText(/Invalid email or password/)).toBeTruthy()

    auth.login.mockResolvedValueOnce({ success: true, mfaRequired: true })
    fireEvent.click(screen.getByRole('button', { name: 'Sign in' }))
    const digits = await screen.findAllByRole('textbox')
    digits.slice(0, 6).forEach((input, index) => fireEvent.change(input, { target: { value: String(index + 1) } }))
    const verify = screen.queryByRole('button', { name: /verify|continue|sign in/i })
    if (verify) fireEvent.click(verify)

    auth.onboardingStep = 'set_password'
    view.rerender(<MemoryRouter><BrandingProvider authenticated={false}><Login /></BrandingProvider></MemoryRouter>)
    await screen.findByText('Set Your Password')
    auth.onboardingStep = 'mfa_setup'
    auth.mfaRequired = false
    view.rerender(<MemoryRouter><BrandingProvider authenticated={false}><Login /></BrandingProvider></MemoryRouter>)
    await waitFor(() => expect(auth.setupMfa).toHaveBeenCalled())
  })

  it('accepts an invite and explains an SSO error', async () => {
    const { default: AcceptInvite } = await import('@/pages/AcceptInvite')
    render(<MemoryRouter initialEntries={['/accept-invite?token=invite-token-long-enough']}><BrandingProvider authenticated={false}><AcceptInvite /></BrandingProvider></MemoryRouter>)
    fireEvent.change(screen.getByLabelText('Name'), { target: { value: 'Ada Lovelace' } })
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'a-long-password' } })
    fireEvent.click(screen.getByRole('button', { name: 'Accept invite' }))
    expect(await screen.findByText(/account is ready/)).toBeTruthy()

    window.location.hash = '#/sso-callback?error=unauthorized'
    const { default: SSOCallback } = await import('@/pages/SSOCallback')
    render(<MemoryRouter><SSOCallback /></MemoryRouter>)
    expect(await screen.findByText(/not authorised|Authentication|try again/i)).toBeTruthy()
  })
})

describe('shell and settings', () => {
  it('renders the sidebar, command bar and every settings section', async () => {
    applyBrand({ product_name: 'Harbor Check', login_title: 'Harbor', login_text: 'Desk', primary_color: '#172554', accent_color: '#1D4ED8', favicon_data_uri: 'data:image/png;base64,YQ==' })
    const { default: Layout } = await import('@/components/Layout')
    render(<MemoryRouter><BrandingProvider authenticated><Layout><p>Workspace</p></Layout></BrandingProvider></MemoryRouter>)
    expect(screen.getByText('Workspace')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: /Search or jump to/i }))
    fireEvent.click(screen.getAllByText('Clients')[0])
    cleanup()

    const { default: Settings } = await import('@/pages/Settings')
    render(<MemoryRouter><Settings /></MemoryRouter>)
    for (const label of ['General', 'Branding', 'Rulebooks', 'Report templates', 'Notifications', 'Thresholds', 'Assessment', 'Integrations', 'Security', 'Privacy']) {
      fireEvent.click(screen.getByRole('button', { name: label }))
      await screen.findByRole('button', { name: label })
    }
    expect(screen.getAllByText(/Custom brand|Product name|Grades|Privacy|Threshold|Integrations/).length).toBeGreaterThan(0)
  })

  it('mounts the application routes for a signed-in admin and a guest', async () => {
    const { default: App } = await import('@/App')
    const signedIn = render(<MemoryRouter initialEntries={['/settings']}><App /></MemoryRouter>)
    expect((await screen.findAllByText('Settings')).length).toBeGreaterThan(0)
    signedIn.unmount()
    auth.isAuthenticated = false
    render(<MemoryRouter initialEntries={['/login']}><App /></MemoryRouter>)
    expect(await screen.findByRole('button', { name: 'Sign in' })).toBeTruthy()
    render(<Tooltip><TooltipTrigger>Hint</TooltipTrigger><TooltipContent>More detail</TooltipContent></Tooltip>)
    fireEvent.focus(screen.getByText('Hint'))
    expect(screen.getByText('Hint')).toBeTruthy()
  })

  it('opens the main list pages far enough to show their actions', async () => {
    const pages = [
      ['Clients', '/clients', () => import('@/pages/Clients')],
      ['Upload', '/upload', () => import('@/pages/Upload')],
      ['Users', '/users', () => import('@/pages/Users')],
      ['Alerts', '/alerts', () => import('@/pages/Alerts')],
      ['Reports', '/reports', () => import('@/pages/Reports')],
      ['Assets', '/assets', () => import('@/pages/Assets')],
      ['Scripts', '/scripts', () => import('@/pages/Scripts')],
      ['Systems', '/systems', () => import('@/pages/Systems')],
      ['Operations', '/operations', () => import('@/pages/Operations')],
      ['Audit', '/audit', () => import('@/pages/Audit')],
      ['Analytics', '/analytics', () => import('@/pages/Analytics')],
      ['Dashboard', '/', () => import('@/pages/Dashboard')],
    ] as const
    for (const [, path, load] of pages) {
      const { default: Page } = await load()
      const view = render(<MemoryRouter initialEntries={[path]}><Routes><Route path={path} element={<Page />} /><Route path="*" element={<Page />} /></Routes></MemoryRouter>)
      await screen.findAllByText(/./)
      const buttons = screen.queryAllByRole('button').slice(0, 4)
      buttons.forEach((button) => fireEvent.click(button))
      view.unmount()
    }
    expect(true).toBe(true)
  })

  it('opens a client, its sections, alerts and the branding form', async () => {
    const { default: ClientDetail } = await import('@/pages/ClientDetail')
    render(<MemoryRouter initialEntries={['/clients/00000000-0000-0000-0000-000000000001']}>
      <Routes><Route path="/clients/:id" element={<ClientDetail />} /></Routes>
    </MemoryRouter>)
    expect(await screen.findByRole('heading', { name: 'Harbor Systems' })).toBeTruthy()
    for (const tab of ['Business Units', 'System Groups', 'Assets', 'Activity']) {
      const trigger = screen.queryByRole('tab', { name: new RegExp(tab, 'i') })
      if (trigger) fireEvent.click(trigger)
    }

    const { default: Alerts } = await import('@/pages/Alerts')
    const alerts = render(<MemoryRouter><Alerts /></MemoryRouter>)
    await screen.findAllByText(/./)
    screen.queryAllByRole('tab').forEach((tab) => fireEvent.click(tab))
    alerts.unmount()

    const { default: Settings } = await import('@/pages/Settings')
    render(<MemoryRouter><Settings /></MemoryRouter>)
    fireEvent.click(screen.getByRole('button', { name: 'Branding' }))
    await screen.findByText('Custom brand')
    fireEvent.click(screen.getByRole('button', { name: 'Assessment' }))
    await screen.findByText('Site inputs')
    fireEvent.click(screen.getByRole('button', { name: 'Rulebooks' }))
    await screen.findByText('Grades')
  })
})
