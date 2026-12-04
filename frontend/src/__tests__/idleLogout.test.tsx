import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, renderHook, waitFor } from '@testing-library/react'
import type { ReactNode } from 'react'
import { AuthProvider, useAuth } from '@/contexts/AuthContext'

const wrapper = ({ children }: { children: ReactNode }) => <AuthProvider>{children}</AuthProvider>
const signedIn = () => localStorage.setItem('baseline_auth', JSON.stringify({
  isAuthenticated: true, mfaVerified: true, mfaRequired: false, user: { id: 'u1', email: 'a@b.c', name: 'A', role: 'OPERATOR' } }))

describe('idle logout', () => {
  afterEach(() => { cleanup(); vi.unstubAllGlobals(); localStorage.clear() })

  it('signs out a session idle for longer than the timeout and revokes it', async () => {
    const fetchMock = vi.fn(() => Promise.resolve(new Response(null, { status: 204 })))
    vi.stubGlobal('fetch', fetchMock)
    signedIn()
    localStorage.setItem('baseline_token', 'A')
    localStorage.setItem('baseline_session_timeout_min', '240')
    localStorage.setItem('baseline_last_activity', String(Date.now() - 4 * 3600_000 - 1000))
    const { result } = renderHook(() => useAuth(), { wrapper })
    await waitFor(() => expect(result.current.isAuthenticated).toBe(false))
    expect(String((fetchMock.mock.calls[0] as unknown[])[0])).toContain('/api/v1/auth/logout')
    expect(localStorage.getItem('baseline_token')).toBeNull()
  })

  it('keeps an active session', async () => {
    vi.stubGlobal('fetch', vi.fn())
    signedIn()
    localStorage.setItem('baseline_last_activity', String(Date.now() - 60_000))
    const { result } = renderHook(() => useAuth(), { wrapper })
    await new Promise((r) => setTimeout(r, 20))
    expect(result.current.isAuthenticated).toBe(true)
  })
})
