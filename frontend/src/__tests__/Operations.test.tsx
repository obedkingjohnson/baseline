import { render, screen, fireEvent, waitFor, cleanup } from '@testing-library/react'
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
afterEach(cleanup)

const auth: any = { user: { role: 'CLIENT_ADMIN', clientId: 'c1' } }
vi.mock('@/contexts/AuthContext', () => ({ useAuth: () => auth }))
const apiFetch = vi.fn()
vi.mock('@/utils/api', () => ({
    apiFetch: (...a: unknown[]) => apiFetch(...a),
    apiFetchAll: async (p: string) => (p.includes('clients') ? [{ id: 'c1', name: 'Acme' }] : [{ id: 'a1', hostname: 'web-01', client_id: 'c1' }]),
}))

import Operations, { isoToLocal, localToIso } from '@/pages/Operations'

const future = new Date(Date.now() + 3600e3).toISOString()
beforeEach(() => {
    apiFetch.mockReset()
    apiFetch.mockImplementation(async (p: string) => {
        if (p.startsWith('/api/v1/alerts/maintenance-windows?')) return [{ id: 'w1', client_id: 'c1', asset_id: 'a1', name: 'Patch night', starts_at: future, ends_at: future, active: true }]
        if (p === '/api/v1/alerts/oncall') return [{ id: 's1', client_id: 'c1', name: 'Infra', members: [{ name: 'Ada' }, { name: 'Ben' }], rotation_hours: 24, starts_at: future, is_active: true, current: { primary: { name: 'Ada' }, backup: { name: 'Ben' }, shift_ends_at: future } }]
        if (p === '/api/v1/alerts/groups') return { items: [{ client_id: 'c1', asset_id: 'a1', category_key: 'disk', count: 3, severity: 'critical', first_seen: future, last_seen: future }] }
        return {}
    })
})

describe('Operations page', () => {
    it('lists windows and validates then creates a new one', async () => {
        render(<Operations />)
        expect(await screen.findByText('Patch night')).toBeTruthy()
        expect(screen.getByText('Acme / web-01')).toBeTruthy()
        fireEvent.click(screen.getByText('Add window'))
        expect(screen.getByRole('alert').textContent).toMatch(/required/)
        fireEvent.change(screen.getByLabelText('Name'), { target: { value: 'DB upgrade' } })
        fireEvent.change(screen.getByLabelText('Starts'), { target: { value: '2030-01-01T10:00' } })
        fireEvent.change(screen.getByLabelText('Ends'), { target: { value: '2030-01-01T09:00' } })
        fireEvent.click(screen.getByText('Add window'))
        expect(screen.getByRole('alert').textContent).toMatch(/after the start/)
        fireEvent.change(screen.getByLabelText('Ends'), { target: { value: '2030-01-01T12:00' } })
        fireEvent.click(screen.getByText('Add window'))
        await waitFor(() => expect(apiFetch).toHaveBeenCalledWith('/api/v1/alerts/maintenance-windows', expect.objectContaining({ method: 'POST' })))
        const body = JSON.parse(apiFetch.mock.calls.find((c) => c[1]?.method === 'POST')![1].body)
        expect(body).toMatchObject({ client_id: 'c1', name: 'DB upgrade', asset_id: null })
        expect(body.starts_at).toBe(localToIso('2030-01-01T10:00'))
    })

    it('edits a window in the form and saves it with PUT', async () => {
        render(<Operations />)
        fireEvent.click(await screen.findByRole('button', { name: 'Edit Patch night' }))
        expect(screen.getByText('Edit window')).toBeTruthy()
        expect((screen.getByLabelText('Name') as HTMLInputElement).value).toBe('Patch night')
        expect((screen.getByLabelText('Starts') as HTMLInputElement).value).toBe(isoToLocal(future))
        expect(screen.queryByText('Add window')).toBeNull()
        fireEvent.change(screen.getByLabelText('Name'), { target: { value: 'Patch night v2' } })
        fireEvent.change(screen.getByLabelText('Reason'), { target: { value: 'Kernel update' } })
        fireEvent.change(screen.getByLabelText('Ends'), { target: { value: '2030-01-01T12:00' } })
        fireEvent.change(screen.getByLabelText('Starts'), { target: { value: '2030-01-01T10:00' } })
        fireEvent.click(screen.getByText('Save changes'))
        await waitFor(() => expect(apiFetch).toHaveBeenCalledWith('/api/v1/alerts/maintenance-windows/w1', expect.objectContaining({ method: 'PUT' })))
        const body = JSON.parse(apiFetch.mock.calls.find((c) => c[1]?.method === 'PUT')![1].body)
        expect(body).toEqual({ client_id: 'c1', asset_id: 'a1', name: 'Patch night v2', reason: 'Kernel update',
            starts_at: localToIso('2030-01-01T10:00'), ends_at: localToIso('2030-01-01T12:00') })
        await waitFor(() => expect(screen.getByText('Add window')).toBeTruthy())
        expect(apiFetch.mock.calls.some((c) => c[1]?.method === 'POST')).toBe(false)
    })

    it('cancel leaves edit mode without saving', async () => {
        render(<Operations />)
        fireEvent.click(await screen.findByRole('button', { name: 'Edit Patch night' }))
        fireEvent.click(screen.getByText('Cancel'))
        expect(screen.getByText('New window')).toBeTruthy()
        expect((screen.getByLabelText('Name') as HTMLInputElement).value).toBe('')
        expect(apiFetch.mock.calls.some((c) => c[1]?.method === 'PUT')).toBe(false)
    })

    it('asks for confirmation in the modal before deleting a window', async () => {
        const confirmSpy = vi.spyOn(window, 'confirm')
        render(<Operations />)
        fireEvent.click(await screen.findByRole('button', { name: 'Delete Patch night' }))
        const dialog = screen.getByRole('dialog', { name: 'Delete maintenance window' })
        expect(dialog.textContent).toMatch(/Patch night/)
        expect(confirmSpy).not.toHaveBeenCalled()
        fireEvent.click(screen.getByText('Cancel'))
        expect(screen.queryByRole('dialog')).toBeNull()
        expect(apiFetch.mock.calls.some((c) => c[1]?.method === 'DELETE')).toBe(false)
        fireEvent.click(screen.getByRole('button', { name: 'Delete Patch night' }))
        fireEvent.click(screen.getByText('Delete window'))
        await waitFor(() => expect(apiFetch).toHaveBeenCalledWith('/api/v1/alerts/maintenance-windows/w1', { method: 'DELETE' }))
        await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
        confirmSpy.mockRestore()
    })

    it('shows who is on call and creates a rotation from lines', async () => {
        render(<Operations />)
        fireEvent.click(await screen.findByRole('tab', { name: /On-call/ }))
        expect(screen.getByText('Ada')).toBeTruthy()
        fireEvent.change(screen.getByLabelText('Name'), { target: { value: 'Night' } })
        fireEvent.change(screen.getByLabelText('First shift starts'), { target: { value: '2030-01-01T10:00' } })
        fireEvent.change(screen.getByLabelText('People, in order'), { target: { value: 'Ada, ada@example.com, +447700900123\nBen' } })
        fireEvent.click(screen.getByText('Add rotation'))
        await waitFor(() => expect(apiFetch).toHaveBeenCalledWith('/api/v1/alerts/oncall', expect.objectContaining({ method: 'POST' })))
        const body = JSON.parse(apiFetch.mock.calls.find((c) => c[0] === '/api/v1/alerts/oncall' && c[1]?.method === 'POST')![1].body)
        expect(body.members).toEqual([{ name: 'Ada', email: 'ada@example.com', phone: '+447700900123' }, { name: 'Ben', email: null, phone: null }])
        fireEvent.click(screen.getByText('Pause'))
        await waitFor(() => expect(apiFetch).toHaveBeenCalledWith('/api/v1/alerts/oncall/s1', expect.objectContaining({ method: 'PUT' })))
    })

    it('shows alert groups', async () => {
        render(<Operations />)
        fireEvent.click(await screen.findByRole('tab', { name: /Alert groups/ }))
        expect(screen.getByText('disk')).toBeTruthy()
        expect(screen.getByText('critical')).toBeTruthy()
    })

    it('hides forms for read-only users', async () => {
        auth.user = { role: 'READ_ONLY', clientId: 'c1' }
        render(<Operations />)
        await screen.findByText('Patch night')
        expect(screen.queryByText('Add window')).toBeNull()
        expect(screen.queryByRole('button', { name: 'Edit Patch night' })).toBeNull()
        expect(screen.queryByRole('button', { name: 'Delete Patch night' })).toBeNull()
        auth.user = { role: 'CLIENT_ADMIN', clientId: 'c1' }
    })
})
