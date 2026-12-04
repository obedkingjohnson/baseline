import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, render, renderHook } from '@testing-library/react'
import type { ReactNode } from 'react'
import { AuthProvider, useAuth } from '@/contexts/AuthContext'

const res = (status: number, body: unknown) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
const ME = { id: 'u1', email: 'a@b.c', full_name: 'Ada', role: 'client_admin', client_id: 'c1' }
const wrapper = ({ children }: { children: ReactNode }) => <AuthProvider>{children}</AuthProvider>
type Route = (url: string, init?: RequestInit) => Response
let route: Route
const calls: { url: string; init?: RequestInit }[] = []

describe('AuthContext', () => {
  beforeEach(() => {
    localStorage.clear(); calls.length = 0
    vi.stubGlobal('fetch', vi.fn((url: string, init?: RequestInit) => { calls.push({ url, init }); return Promise.resolve(route(url, init)) }))
  })
  afterEach(() => { cleanup(); vi.unstubAllGlobals() })

  it('login without MFA loads the profile and never stores a refresh token', async () => {
    route = (u) => u.endsWith('/login') ? res(200, { access_token: 'A', refresh_token: null }) : res(200, ME)
    const { result } = renderHook(() => useAuth(), { wrapper })
    let r: any
    await act(async () => { r = await result.current.login('a@b.c', 'pw') })
    expect(r).toEqual({ success: true, mfaRequired: false })
    expect(result.current.isAuthenticated).toBe(true)
    expect(result.current.user).toMatchObject({ name: 'Ada', role: 'CLIENT_ADMIN', clientId: 'c1' })
    expect(result.current.hasRole(['CLIENT_ADMIN'])).toBe(true)
    expect(result.current.hasRole(['PLATFORM_ADMIN'])).toBe(false)
    expect(localStorage.getItem('baseline_token')).toBe('A')
    expect(localStorage.getItem('baseline_refresh_token')).toBeNull()
    expect(calls[0].init?.credentials).toBe('include')
  })

  it('login errors and profile failures', async () => {
    const { result } = renderHook(() => useAuth(), { wrapper })
    route = () => res(401, { detail: 'Bad password' })
    await act(async () => { expect(await result.current.login('a', 'b')).toEqual({ success: false, error: 'Bad password' }) })
    route = () => res(401, {})
    await act(async () => { expect((await result.current.login('a', 'b')).error).toBe('Invalid email or password') })
    route = (u) => u.endsWith('/login') ? res(200, { access_token: 'A' }) : res(500, {})
    await act(async () => { expect((await result.current.login('a', 'b')).error).toMatch(/could not load your profile/) })
    vi.stubGlobal('fetch', vi.fn(() => Promise.reject(new Error('offline'))))
    await act(async () => { expect((await result.current.login('a', 'b')).error).toMatch(/Unable to connect/) })
    vi.stubGlobal('fetch', vi.fn(() => Promise.resolve(new Response('<html>503</html>', { status: 503, headers: { 'Content-Type': 'text/html' } }))))
    await act(async () => { expect((await result.current.login('a', 'b')).error).toMatch(/Too many requests/) })
  })

  it('MFA flow', async () => {
    const { result } = renderHook(() => useAuth(), { wrapper })
    await act(async () => { expect((await result.current.verifyMfa('1')).error).toMatch(/expired/) })
    route = () => res(200, { mfa_required: true, temp_token: 'T' })
    await act(async () => { expect(await result.current.login('a', 'b')).toEqual({ success: true, mfaRequired: true }) })
    expect(result.current.mfaRequired).toBe(true)
    expect(result.current.isAuthenticated).toBe(false)
    route = () => res(401, { detail: 'Wrong code' })
    await act(async () => { expect(await result.current.verifyMfa('000000')).toEqual({ success: false, error: 'Wrong code' }) })
    route = (u) => u.endsWith('/mfa') ? res(200, { access_token: 'B' }) : res(500, {})
    await act(async () => { expect((await result.current.verifyMfa('1')).error).toMatch(/could not load/) })
    route = (u) => u.endsWith('/mfa') ? res(200, { access_token: 'B' }) : res(200, ME)
    await act(async () => { expect(await result.current.verifyMfa('123456')).toEqual({ success: true }) })
    expect(result.current.isAuthenticated).toBe(true)
    const mfaCall = calls.find((c) => c.url.endsWith('/mfa'))!
    expect(JSON.parse(String(mfaCall.init!.body))).toEqual({ temp_token: 'T', totp_code: '000000' })
  })

  it('forced onboarding: set password, MFA setup and verify', async () => {
    const { result } = renderHook(() => useAuth(), { wrapper })
    route = () => res(200, { onboarding_required: true, onboarding_token: 'O', next_step: 'set_password' })
    await act(async () => { expect(await result.current.login('a', 'b')).toEqual({ success: true, onboardingStep: 'set_password' }) })
    expect(result.current.onboardingStep).toBe('set_password')
    route = () => res(200, { onboarding_required: true, next_step: 'mfa_setup', onboarding_token: 'O2' })
    await act(async () => { expect(await result.current.setPassword('Long-password-1!')).toMatchObject({ success: true }) })
    route = () => res(200, { secret: 'S', qr_uri: 'otpauth://x' })
    await act(async () => { expect(await result.current.setupMfa()).toMatchObject({ success: true, secret: 'S' }) })
    route = (u) => u.endsWith('/mfa-verify') ? res(200, { access_token: 'C' }) : res(200, ME)
    await act(async () => { expect(await result.current.verifyMfaSetup('123456')).toMatchObject({ success: true }) })
    expect(result.current.isAuthenticated).toBe(true)
    expect(localStorage.getItem('baseline_token')).toBe('C')
  })

  it('set password with MFA already enrolled goes to the MFA challenge, never a session', async () => {
    const { result } = renderHook(() => useAuth(), { wrapper })
    route = () => res(200, { onboarding_required: true, onboarding_token: 'O', next_step: 'set_password', password_policy: { min_length: 14 } })
    await act(async () => { await result.current.login('a', 'b') })
    expect(result.current.passwordMinLength).toBe(14)
    route = () => res(200, { onboarding_required: false, mfa_required: true, temp_token: 'T' })
    await act(async () => { expect(await result.current.setPassword('Long-password-1!')).toEqual({ success: true, mfaRequired: true }) })
    expect(result.current.isAuthenticated).toBe(false)
    expect(result.current.mfaRequired).toBe(true)
    expect(result.current.onboardingStep).toBeNull()
    expect(localStorage.getItem('baseline_token')).toBeNull()
    route = (u) => u.endsWith('/mfa') ? res(200, { access_token: 'A' }) : res(200, ME)
    await act(async () => { expect(await result.current.verifyMfa('000000')).toMatchObject({ success: true }) })
    expect(result.current.isAuthenticated).toBe(true)
    const mfaCall = calls.find((c) => c.url.endsWith('/mfa'))!
    expect(JSON.parse(String(mfaCall.init!.body))).toEqual({ temp_token: 'T', totp_code: '000000' })
  })

  it('SSO handoffs, logout revokes server-side and clears state, auth:expired logs out', async () => {
    route = (u) => u.endsWith('/login') ? res(200, { access_token: 'A' }) : res(200, ME)
    const { result } = renderHook(() => useAuth(), { wrapper })
    await act(async () => { await result.current.login('a', 'b') })
    act(() => result.current.logout())
    const out = calls.find((c) => c.url.endsWith('/logout'))!
    expect((out.init!.headers as any)['X-Requested-With']).toBe('XMLHttpRequest')
    expect(out.init!.credentials).toBe('include')
    expect(out.init!.body).toBeUndefined()
    expect(result.current.isAuthenticated).toBe(false)
    expect(localStorage.getItem('baseline_token')).toBeNull()

    act(() => result.current.startSsoOnboarding('O', 'mfa_setup'))
    expect(result.current.onboardingStep).toBe('mfa_setup')
    act(() => result.current.startSsoMfaVerify('T'))
    expect(result.current.mfaRequired).toBe(true)

    await act(async () => { await result.current.login('a', 'b') })
    expect(result.current.isAuthenticated).toBe(true)
    act(() => { window.dispatchEvent(new Event('auth:expired')) })
    expect(result.current.isAuthenticated).toBe(false)
  })

  it('restores a saved session and throws outside the provider', () => {
    localStorage.setItem('baseline_auth', JSON.stringify({ isAuthenticated: true, mfaVerified: true, user: { id: 'u', role: 'OPERATOR' } }))
    const { result } = renderHook(() => useAuth(), { wrapper })
    expect(result.current.isAuthenticated).toBe(true)
    localStorage.setItem('baseline_auth', '{broken')
    const { result: r2 } = renderHook(() => useAuth(), { wrapper })
    expect(r2.current.isAuthenticated).toBe(false)
    const Boom = () => { useAuth(); return null }
    vi.spyOn(console, 'error').mockImplementation(() => {})
    expect(() => render(<Boom />)).toThrow(/within an AuthProvider/)
  })
})
