import { render, screen, fireEvent, waitFor, cleanup } from '@testing-library/react'
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
afterEach(cleanup)

const apiFetch = vi.fn()
vi.mock('@/utils/api', () => ({ apiFetch: (...a: unknown[]) => apiFetch(...a) }))
vi.mock('@/components/MfaQrCode', () => ({ default: ({ uri }: { uri: string }) => <div data-testid="qr">{uri}</div> }))

import MfaPanel from '@/components/settings/MfaPanel'

beforeEach(() => {
    apiFetch.mockReset()
    apiFetch.mockImplementation(async (p: string) => {
        if (p === '/api/v1/auth/mfa/setup') return { secret: 'ABCDEF', qr_uri: 'otpauth://totp/x?secret=ABCDEF' }
        return null
    })
})

describe('MfaPanel', () => {
    it('sets up MFA with a local QR code and confirms the first code', async () => {
        const onChange = vi.fn(); const onSave = vi.fn()
        render(<MfaPanel enabled={false} onChange={onChange} onSave={onSave} onError={vi.fn()} />)
        fireEvent.click(screen.getByText('Set up MFA'))
        expect(await screen.findByTestId('qr')).toBeTruthy()
        expect(screen.getByText('ABCDEF')).toBeTruthy()
        const turnOn = screen.getByText('Turn on MFA') as HTMLButtonElement
        expect(turnOn.disabled).toBe(true)
        fireEvent.change(screen.getByLabelText('Code from the app'), { target: { value: '123456' } })
        fireEvent.click(turnOn)
        await waitFor(() => expect(onChange).toHaveBeenCalledWith(true))
        expect(apiFetch).toHaveBeenCalledWith('/api/v1/auth/mfa/verify-setup', { method: 'POST', body: JSON.stringify({ totp_code: '123456' }) })
        expect(onSave).toHaveBeenCalled()
    })

    it('needs the password and a current code to turn MFA off', async () => {
        const onChange = vi.fn()
        render(<MfaPanel enabled onChange={onChange} onSave={vi.fn()} onError={vi.fn()} />)
        expect(screen.getByText(/MFA is active/)).toBeTruthy()
        fireEvent.click(screen.getByText('Turn off MFA'))
        const confirm = screen.getByText('Confirm turn off') as HTMLButtonElement
        fireEvent.change(screen.getByLabelText('Current password'), { target: { value: 'pw-123456789' } })
        expect(confirm.disabled).toBe(true)
        fireEvent.change(screen.getByLabelText('Current MFA code'), { target: { value: '654321' } })
        fireEvent.click(confirm)
        await waitFor(() => expect(onChange).toHaveBeenCalledWith(false))
        expect(apiFetch).toHaveBeenCalledWith('/api/v1/auth/mfa/disable', { method: 'POST', body: JSON.stringify({ password: 'pw-123456789', totp_code: '654321' }) })
    })

    it('reports a wrong code and stays off', async () => {
        apiFetch.mockImplementation(async (p: string) => {
            if (p === '/api/v1/auth/mfa/setup') return { secret: 'S', qr_uri: 'otpauth://x' }
            throw new Error('Invalid TOTP code. Please try again.')
        })
        const onChange = vi.fn(); const onError = vi.fn()
        render(<MfaPanel enabled={false} onChange={onChange} onSave={vi.fn()} onError={onError} />)
        fireEvent.click(screen.getByText('Set up MFA'))
        fireEvent.change(await screen.findByLabelText('Code from the app'), { target: { value: '000000' } })
        fireEvent.click(screen.getByText('Turn on MFA'))
        await waitFor(() => expect(onError).toHaveBeenCalledWith('Invalid TOTP code. Please try again.'))
        expect(onChange).not.toHaveBeenCalled()
    })
})
