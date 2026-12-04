import { render, screen, fireEvent, waitFor, cleanup } from '@testing-library/react'
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
afterEach(cleanup)

const apiFetch = vi.fn()
vi.mock('@/utils/api', () => ({ apiFetch: (...a: unknown[]) => apiFetch(...a), apiFetchBlob: vi.fn() }))
const downloadJson = vi.fn()
vi.mock('@/lib/download', () => ({ downloadJson: (...a: unknown[]) => downloadJson(...a) }))

import OrganizationTab from '@/components/settings/OrganizationTab'
import IntegrationsTab from '@/components/settings/IntegrationsTab'
import SecurityTab from '@/components/settings/SecurityTab'
import MyDataExport from '@/components/settings/MyDataExport'

const policy = {
    password: { min_length: 12, require_upper: true, require_lower: true, require_digit: true, require_symbol: false, expiry_days: 0 },
    session: { timeout_minutes: 10080 },
    api_keys: { enabled: true, max_per_user: 10, max_lifetime_days: 365 },
}
const retention = { audit_days: 2555, erase_deactivated_after_days: 0, health_days: 395, reports_days: 730, uploads_days: 395 }

beforeEach(() => {
    apiFetch.mockReset(); downloadJson.mockReset()
    vi.spyOn(window, 'confirm').mockReturnValue(true)
    apiFetch.mockImplementation(async (p: string, opts?: any) => {
        const m = opts?.method || 'GET'
        if (p === '/api/v1/settings/organization' && m === 'GET') return { name: 'Acme Ltd', industry: 'Retail', address: { city: 'Leeds', country: 'UK' } }
        if (p === '/api/v1/settings/integrations') return { items: [{ id: 'smtp', name: 'SMTP', purpose: 'Reports', configured: true, env: [] }, { id: 'twilio_sms', name: 'Twilio SMS', purpose: 'Texts', configured: false, env: ['TWILIO_ACCOUNT_SID'] }], note: 'No secrets here' }
        if (p === '/api/v1/clients/crm-sync/status') return { configured: true, interval_minutes: 60, module: 'Accounts', linked_clients: 3, last_run: { time: '2026-10-01T10:00:00Z', ok: true, trigger: 'scheduled', stats: { fetched: 5, matched: 3, updated: 1 } } }
        if (p === '/api/v1/clients/crm-sync') return { fetched: 7, matched: 4, updated: 2 }
        if (p === '/api/v1/auth/security-policy') return m === 'PUT' ? JSON.parse(opts.body) : policy
        if (p === '/api/v1/auth/retention-policy') return m === 'PUT' ? JSON.parse(opts.body) : retention
        if (p === '/api/v1/auth/api-keys' && m === 'GET') return [{ id: 'k1', name: 'ci', prefix: 'baseline_abcdefgh', status: 'active', created_at: '2026-10-01T10:00:00Z' }]
        if (p === '/api/v1/auth/api-keys' && m === 'POST') return { id: 'k2', key: 'baseline_secretvalue' }
        if (p.startsWith('/api/v1/auth/login-history')) return { items: [{ time: '2026-10-01T10:00:00Z', event: 'login', status: 'success', ip_address: '10.0.0.1' }, { time: '2026-10-01T09:00:00Z', event: 'login', status: 'failure', reason: 'Bad password' }] }
        if (p === '/api/v1/users/gdpr/retention/run') return { audit_deleted: 2, users_erased: 0 }
        if (p === '/api/v1/users/me/data-export') return { profile: { email: 'me@example.com' } }
        return {}
    })
})

describe('OrganizationTab', () => {
    it('loads editable details with no hardcoded name and saves them', async () => {
        const onSave = vi.fn()
        render(<OrganizationTab onSave={onSave} onError={vi.fn()} />)
        const name = await screen.findByLabelText('Organisation name') as HTMLInputElement
        expect(name.value).toBe('Acme Ltd')
        expect(document.body.textContent).not.toMatch(/Example Client/)
        fireEvent.change(name, { target: { value: 'Acme Group' } })
        fireEvent.click(screen.getByText('Save organisation details'))
        await waitFor(() => expect(onSave).toHaveBeenCalled())
        const body = JSON.parse(apiFetch.mock.calls.find((c) => c[1]?.method === 'PUT')![1].body)
        expect(body).toMatchObject({ name: 'Acme Group', industry: 'Retail', address: { city: 'Leeds', country: 'UK' } })
    })

    it('refuses an empty name', async () => {
        const onError = vi.fn()
        render(<OrganizationTab onSave={vi.fn()} onError={onError} />)
        fireEvent.change(await screen.findByLabelText('Organisation name'), { target: { value: ' ' } })
        fireEvent.click(screen.getByText('Save organisation details'))
        expect(onError).toHaveBeenCalledWith('The organisation name cannot be empty.')
    })
})

describe('IntegrationsTab', () => {
    it('shows configured flags and runs a CRM sync', async () => {
        const onSave = vi.fn()
        render(<IntegrationsTab onSave={onSave} onError={vi.fn()} />)
        expect(await screen.findByText('Twilio SMS')).toBeTruthy()
        expect(screen.getByText('Not configured')).toBeTruthy()
        expect(screen.getByText(/5 read, 3 matched, 1 updated/)).toBeTruthy()
        fireEvent.click(screen.getByText('Sync now'))
        await waitFor(() => expect(onSave).toHaveBeenCalledWith('CRM sync finished: 7 records read, 4 matched, 2 updated'))
    })
    it('shows Manual only when the CRM interval is 0', async () => {
        const base = apiFetch.getMockImplementation()!
        apiFetch.mockImplementation(async (p: string, o?: any) => p === '/api/v1/clients/crm-sync/status'
            ? { configured: true, interval_minutes: 0, module: 'Accounts', linked_clients: 0 } : base(p, o))
        render(<IntegrationsTab onSave={vi.fn()} onError={vi.fn()} />)
        expect(await screen.findByText(/Manual only/)).toBeTruthy()
        expect(document.body.textContent).not.toMatch(/Runs every 0 minutes/)
    })
})

describe('SecurityTab', () => {
    it('lets a platform admin edit policy, retention and run retention', async () => {
        const onSave = vi.fn(); const onError = vi.fn()
        render(<SecurityTab role="PLATFORM_ADMIN" onSave={onSave} onError={onError} />)
        fireEvent.change(await screen.findByLabelText('Minimum length'), { target: { value: '14' } })
        fireEvent.change(screen.getByLabelText('Session timeout (minutes)'), { target: { value: '30' } })
        fireEvent.click(screen.getByText('Save security policy'))
        await waitFor(() => expect(onSave).toHaveBeenCalled())
        const put = JSON.parse(apiFetch.mock.calls.find((c) => c[0] === '/api/v1/auth/security-policy' && c[1]?.method === 'PUT')![1].body)
        expect(put.password.min_length).toBe(14)
        expect(put.session.timeout_minutes).toBe(30)

        fireEvent.change(screen.getByLabelText('Audit log (days)'), { target: { value: '100' } })
        fireEvent.click(screen.getByText('Save retention'))
        expect(onError).toHaveBeenCalledWith(expect.stringMatching(/365/))
        fireEvent.change(screen.getByLabelText('Audit log (days)'), { target: { value: '730' } })
        fireEvent.click(screen.getByText('Save retention'))
        await waitFor(() => expect(apiFetch).toHaveBeenCalledWith('/api/v1/auth/retention-policy', expect.objectContaining({ method: 'PUT' })))
        const ret = JSON.parse(apiFetch.mock.calls.find((c) => c[0] === '/api/v1/auth/retention-policy' && c[1]?.method === 'PUT')![1].body)
        expect(ret).toEqual({ audit_days: 730, erase_deactivated_after_days: 0, health_days: 395, reports_days: 730 })

        fireEvent.click(screen.getByText('Apply now'))
        await waitFor(() => expect(onSave).toHaveBeenCalledWith('Retention applied: 2 audit entries removed, 0 accounts erased'))
    })

    it('shows login history and manages my API keys', async () => {
        render(<SecurityTab role="OPERATOR" onSave={vi.fn()} onError={vi.fn()} />)
        expect(await screen.findByText('10.0.0.1')).toBeTruthy()
        expect(screen.getByText('Bad password')).toBeTruthy()
        expect((screen.getByLabelText('Minimum length') as HTMLInputElement).disabled).toBe(true)
        expect(screen.queryByText('Data retention')).toBeNull()
        fireEvent.change(screen.getByLabelText('Key name'), { target: { value: 'script' } })
        fireEvent.click(screen.getByText('Create key'))
        expect((await screen.findByTestId('new-api-key')).textContent).toBe('baseline_secretvalue')
        fireEvent.click(screen.getByText('Revoke'))
        await waitFor(() => expect(apiFetch).toHaveBeenCalledWith('/api/v1/auth/api-keys/k1', { method: 'DELETE' }))
    })

    it('shows retention read-only to a client admin', async () => {
        render(<SecurityTab role="CLIENT_ADMIN" onSave={vi.fn()} onError={vi.fn()} />)
        expect(((await screen.findByLabelText('Audit log (days)')) as HTMLInputElement).disabled).toBe(true)
        expect(screen.queryByText('Apply now')).toBeNull()
        expect(screen.getByText(/kept for 395 days/)).toBeTruthy()
    })
})

describe('MyDataExport', () => {
    it('downloads my data as JSON', async () => {
        render(<MyDataExport onError={vi.fn()} />)
        fireEvent.click(screen.getByText('Download'))
        await waitFor(() => expect(downloadJson).toHaveBeenCalledWith({ profile: { email: 'me@example.com' } }, 'my Baseline data.json'))
    })
})
