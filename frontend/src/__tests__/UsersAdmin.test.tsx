import { chooseSelectOption } from '@/test/select'
import { render, screen, fireEvent, waitFor, cleanup, within } from '@testing-library/react'
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { MemoryRouter } from 'react-router-dom'
afterEach(cleanup)

const auth: any = { user: { id: 'me', role: 'CLIENT_ADMIN', clientId: 'c1' } }
vi.mock('@/contexts/AuthContext', () => ({ useAuth: () => auth }))
const apiFetch = vi.fn()
vi.mock('@/utils/api', () => ({ apiFetch: (...a: unknown[]) => apiFetch(...a), apiFetchBlob: vi.fn() }))
const downloadJson = vi.fn()
vi.mock('@/lib/download', () => ({ downloadJson: (...a: unknown[]) => downloadJson(...a) }))

import Users from '@/pages/Users'
import CustomRolesPanel from '@/components/CustomRolesPanel'

const ada = { id: 'u1', email: 'ada@example.com', full_name: 'Ada Lovelace', phone: null, job_title: null, role: 'OPERATOR', client_id: 'c1', mfa_enabled: true, is_active: true, last_login: null, created_at: '', updated_at: '', custom_role_id: null }
let roles: any[]
beforeEach(() => {
    roles = [{ id: 'r1', name: 'Alerts only', permissions: ['alerts:read'], client_id: 'c1' }]
    apiFetch.mockReset(); downloadJson.mockReset()
    apiFetch.mockImplementation(async (p: string, opts?: any) => {
        if (p.startsWith('/api/v1/users/?')) return { items: [ada], total: 1 }
        if (p.startsWith('/api/v1/clients/')) return { items: [{ id: 'c1', name: 'Acme' }] }
        if (p === '/api/v1/users/custom-roles' && !opts) return roles
        if (p === '/api/v1/users/custom-roles/permissions') return { resources: ['alerts', 'reports'], operations: ['read', 'write', 'delete'] }
        if (p === '/api/v1/users/u1/data-export') return { user: { email: 'ada@example.com' } }
        if (p === '/api/v1/users/u1/consents' && !opts) return { items: [{ purpose: 'marketing', title: 'Product news', basis: 'consent', granted: true, updated_at: null }, { purpose: 'analytics', title: 'Usage analytics', basis: 'consent', granted: false, updated_at: null }], history: [{ purpose: 'marketing', granted: true, source: 'web', time: '2026-10-01T10:00:00Z' }] }
        return {}
    })
    vi.spyOn(window, 'confirm').mockReturnValue(true)
})

const openMenu = async () => {
    await screen.findAllByText('Ada Lovelace')
    const row = screen.getAllByText('Ada Lovelace')[0].closest('tr')!
    const buttons = within(row).getAllByRole('button')
    fireEvent.click(buttons[buttons.length - 1])
}

describe('Users page for a client admin', () => {
    it('sends an email invite from Add User and has no inline invite row', async () => {
        const alertSpy = vi.spyOn(window, 'alert').mockImplementation(() => {})
        apiFetch.mockImplementation(async (p: string, opts?: any) => {
            if (p === '/api/v1/users/invites') return { accept_url: 'https://baseline.example/accept-invite?token=abc' }
            if (p.startsWith('/api/v1/users/?')) return { items: [ada], total: 1 }
            if (p.startsWith('/api/v1/clients/')) return { items: [{ id: 'c1', name: 'Acme' }] }
            if (p === '/api/v1/users/custom-roles' && !opts) return roles
            return {}
        })
        render(<MemoryRouter><Users /></MemoryRouter>)
        await screen.findAllByText('Ada Lovelace')
        expect(screen.queryByRole('button', { name: 'Invite' })).toBeNull()
        expect(screen.queryByLabelText('Invite role')).toBeNull()
        expect(screen.queryByRole('button', { name: 'Refresh' })).toBeNull()
        fireEvent.click(screen.getByRole('button', { name: 'Add User' }))
        expect(screen.getByPlaceholderText('Temporary password, changed at first sign-in')).toBeTruthy()
        expect(screen.getByText('It must meet the password policy in Settings.')).toBeTruthy()
        fireEvent.click(screen.getByRole('button', { name: 'Send invite email' }))
        expect(screen.queryByPlaceholderText('Temporary password, changed at first sign-in')).toBeNull()
        expect(screen.queryByText('It must meet the password policy in Settings.')).toBeNull()
        expect(screen.getByText('Email a link to set their own password.')).toBeTruthy()
        fireEvent.change(screen.getByPlaceholderText('user@company.com'), { target: { value: 'new@example.com' } })
        fireEvent.click(screen.getByText(/Execute health checks/))
        fireEvent.click(screen.getByRole('button', { name: 'Send invite' }))
        await waitFor(() => expect(apiFetch).toHaveBeenCalledWith('/api/v1/users/invites', {
            method: 'POST', body: JSON.stringify({ email: 'new@example.com', role: 'OPERATOR' }),
        }))
        expect(alertSpy).toHaveBeenCalledWith('Invite link: https://baseline.example/accept-invite?token=abc')
        alertSpy.mockRestore()
    })

    it('does not offer the platform admin role or a client picker', async () => {
        render(<MemoryRouter><Users /></MemoryRouter>)
        await screen.findAllByText('Ada Lovelace')
        fireEvent.click(screen.getByText('Add User'))
        expect(screen.getByText('It must meet the password policy in Settings.')).toBeTruthy()
        expect(screen.queryByText(/choose their own password/)).toBeNull()
        expect(screen.getByPlaceholderText('Temporary password, changed at first sign-in')).toBeTruthy()
        expect(screen.queryByText('Platform Administrator')).toBeNull()
        fireEvent.click(screen.getByText(/Execute health checks/))
        expect(screen.queryByText('Client Assignment')).toBeNull()
        expect(screen.getByLabelText('Custom role')).toBeTruthy()
    })

    it('records a consent withdrawal for another user and offers no grant', async () => {
        render(<MemoryRouter><Users /></MemoryRouter>)
        await openMenu()
        fireEvent.click(await screen.findByText('Privacy choices'))
        expect(await screen.findByText('Product news')).toBeTruthy()
        expect(screen.getAllByText('Record withdrawal')).toHaveLength(1)
        const dialog = screen.getByRole('dialog', { name: 'Privacy choices' })
        expect(within(dialog).queryByRole('button', { name: /give|grant/i })).toBeNull()
        fireEvent.click(screen.getByText('Record withdrawal'))
        await waitFor(() => expect(apiFetch).toHaveBeenCalledWith('/api/v1/users/u1/consents',
            { method: 'POST', body: JSON.stringify({ purpose: 'marketing', granted: false }) }))
    })

    it('resets MFA after confirmation', async () => {
        render(<MemoryRouter><Users /></MemoryRouter>)
        await openMenu()
        fireEvent.click(await screen.findByText('Reset MFA'))
        fireEvent.click(screen.getAllByRole('button', { name: 'Reset MFA' }).find((b) => b.className.includes('rounded-button'))!)
        await waitFor(() => expect(apiFetch).toHaveBeenCalledWith('/api/v1/users/u1/reset-mfa', { method: 'POST' }))
    })

    it('exports and erases personal data', async () => {
        render(<MemoryRouter><Users /></MemoryRouter>)
        await openMenu()
        fireEvent.click(await screen.findByText('Export personal data'))
        await waitFor(() => expect(downloadJson).toHaveBeenCalledWith({ user: { email: 'ada@example.com' } }, 'personal data ada@example.com.json'))
        await waitFor(() => expect(screen.queryByText('Export personal data')).toBeNull())
        await openMenu()
        fireEvent.click(await screen.findByText('Erase personal data', {}, { timeout: 5000 }))
        fireEvent.click(await screen.findByRole('button', { name: 'Erase permanently' }, { timeout: 5000 }))
        await waitFor(() => expect(apiFetch).toHaveBeenCalledWith('/api/v1/users/u1/erase', { method: 'POST' }))
    }, 15000)

    it('assigns a custom role when editing', async () => {
        render(<MemoryRouter><Users /></MemoryRouter>)
        await screen.findAllByText('Ada Lovelace')
        const row = screen.getAllByText('Ada Lovelace')[0].closest('tr')!
        fireEvent.click(within(row).getByTitle('Edit'))
        await screen.findByLabelText('Custom role')
        await chooseSelectOption('Custom role', 'Alerts only')
        fireEvent.click(screen.getByText('Save Changes'))
        await waitFor(() => expect(apiFetch).toHaveBeenCalledWith('/api/v1/users/u1/custom-role', { method: 'PUT', body: JSON.stringify({ custom_role_id: 'r1' }) }))
    })
})

describe('CustomRolesPanel', () => {
    it('validates and creates a role from ticked permissions', async () => {
        render(<CustomRolesPanel />)
        expect(await screen.findByText('Alerts only')).toBeTruthy()
        fireEvent.click(screen.getByText('Create role'))
        expect(screen.getByRole('alert').textContent).toMatch(/name/)
        fireEvent.change(screen.getByLabelText('Name'), { target: { value: 'Reporter' } })
        fireEvent.click(screen.getByText('Create role'))
        expect(screen.getByRole('alert').textContent).toMatch(/at least one/)
        fireEvent.click(screen.getByLabelText('reports:read'))
        fireEvent.click(screen.getByText('Create role'))
        await waitFor(() => expect(apiFetch).toHaveBeenCalledWith('/api/v1/users/custom-roles', { method: 'POST', body: JSON.stringify({ name: 'Reporter', description: null, permissions: ['reports:read'] }) }))
    })

    it('edits and deletes a role', async () => {
        render(<CustomRolesPanel />)
        fireEvent.click(await screen.findByLabelText('Edit Alerts only'))
        expect((screen.getByLabelText('alerts:read') as HTMLInputElement).checked).toBe(true)
        fireEvent.click(screen.getByText('Save role'))
        await waitFor(() => expect(apiFetch).toHaveBeenCalledWith('/api/v1/users/custom-roles/r1', expect.objectContaining({ method: 'PUT' })))
        fireEvent.click(screen.getByLabelText('Delete Alerts only'))
        await waitFor(() => expect(apiFetch).toHaveBeenCalledWith('/api/v1/users/custom-roles/r1', { method: 'DELETE' }))
    })
})
