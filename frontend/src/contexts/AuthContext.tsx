import { createContext, useContext, useState, useCallback, useEffect } from 'react'
import type { ReactNode } from 'react'
import { clearSessionActivity, isIdleExpired, markActivity, setSessionTimeoutMinutes } from '@/utils/session'

async function readJson(response: Response): Promise<any> {
  const text = await response.text()
  if (!text) return {}
  try { return JSON.parse(text) } catch { return {} }
}

function failureMessage(response: Response, data: any, fallback: string): string {
  if (response.status === 429 || response.status === 503) {
    return data?.detail || 'Too many requests from this network. Wait a minute and try again.'
  }
  if (response.status >= 500) {
    return data?.detail || 'The server is unavailable. Please try again shortly.'
  }
  return data?.detail || fallback
}

export type UserRole = 'PLATFORM_ADMIN' | 'CLIENT_ADMIN' | 'OPERATOR' | 'READ_ONLY' | 'AUDITOR'

export interface User {
  id: string
  email: string
  name: string
  role: UserRole
  avatar?: string
  clientId?: string
}

interface AuthState {
  isAuthenticated: boolean
  user: User | null
  mfaRequired: boolean
  mfaVerified: boolean
}

interface AuthContextType {
  isAuthenticated: boolean
  user: User | null
  mfaRequired: boolean
  onboardingStep: 'set_password' | 'mfa_setup' | null
  /** Minimum password length from the live password policy, when known. */
  passwordMinLength: number | null
  login: (email: string, password: string) => Promise<{ success: boolean; mfaRequired?: boolean; onboardingStep?: 'set_password' | 'mfa_setup'; error?: string }>
  verifyMfa: (code: string) => Promise<{ success: boolean; error?: string }>
  setPassword: (newPassword: string) => Promise<{ success: boolean; onboardingStep?: 'mfa_setup'; mfaRequired?: boolean; error?: string }>
  setupMfa: () => Promise<{ success: boolean; secret?: string; qrUri?: string; error?: string }>
  verifyMfaSetup: (code: string) => Promise<{ success: boolean; error?: string }>
  startSsoOnboarding: (onboardingToken: string, nextStep: 'set_password' | 'mfa_setup') => void
  startSsoMfaVerify: (tempToken: string) => void
  logout: () => void
  hasRole: (roles: UserRole[]) => boolean
}

const AuthContext = createContext<AuthContextType | null>(null)

const API_BASE = (import.meta.env.VITE_API_BASE_URL ?? '')
const STORAGE_KEY = 'baseline_auth'

function loadAuthState(): AuthState {
  try {
    const stored = localStorage.getItem(STORAGE_KEY)
    if (stored) {
      const parsed = JSON.parse(stored)
      return {
        isAuthenticated: parsed.isAuthenticated ?? false,
        user: parsed.user ?? null,
        mfaRequired: parsed.mfaRequired ?? false,
        mfaVerified: parsed.mfaVerified ?? false,
      }
    }
  } catch { /* empty */ }
  return {
    isAuthenticated: false,
    user: null,
    mfaRequired: false,
    mfaVerified: false,
  }
}

function saveAuthState(state: AuthState) {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(state))
}

// Fetch the real user object from /auth/me using a freshly-issued access token.
// The login/mfa endpoints only return tokens, the user's identity/role always
// comes from this endpoint, decoded from the JWT server-side.
async function fetchCurrentUser(accessToken: string): Promise<User | null> {
  try {
    const res = await fetch(`${API_BASE}/api/v1/auth/me`, {
      headers: { Authorization: `Bearer ${accessToken}` },
    })
    if (!res.ok) return null
    const data = await res.json()
    // A new session starts now; the idle timeout counts from here.
    setSessionTimeoutMinutes(data.session_timeout_minutes)
    markActivity(true)
    return {
      id: data.id,
      email: data.email,
      name: data.full_name || data.email, // full_name may still be empty for older accounts that never set one
      role: (data.role || 'READ_ONLY').toUpperCase() as UserRole,
      clientId: data.client_id || undefined,
    }
  } catch {
    return null
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [auth, setAuth] = useState<AuthState>(loadAuthState)
  // Holds the temp_token returned by /auth/login when MFA is required,
  // used only to complete the /auth/mfa step.
  const [tempToken, setTempToken] = useState<string | null>(null)
  // Holds the onboarding_token used across the forced set-password /
  // MFA-setup steps for an account that hasn't completed onboarding yet.
  // Distinct from tempToken, carries no assumption that MFA is already
  // enabled, since onboarding may still need to set it up.
  const [onboardingToken, setOnboardingToken] = useState<string | null>(null)
  const [onboardingStep, setOnboardingStep] = useState<'set_password' | 'mfa_setup' | null>(null)
  const [passwordMinLength, setPasswordMinLength] = useState<number | null>(null)

  useEffect(() => {
    saveAuthState(auth)
  }, [auth])

  const login = useCallback(async (
      email: string,
      password: string
  ): Promise<{ success: boolean; mfaRequired?: boolean; onboardingStep?: 'set_password' | 'mfa_setup'; error?: string }> => {
    try {
      const response = await fetch(`${API_BASE}/api/v1/auth/login`, {
        method: 'POST',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email, password }),
      })

      const data = await readJson(response)

      if (!response.ok) {
        return { success: false, error: failureMessage(response, data, 'Invalid email or password') }
      }

      // Forced onboarding, account hasn't set a password and/or set up
      // MFA yet. No real session exists until both steps are complete.
      if (data.onboarding_required) {
        setOnboardingToken(data.onboarding_token)
        setOnboardingStep(data.next_step)
        if (data.password_policy?.min_length) setPasswordMinLength(Number(data.password_policy.min_length))
        return { success: true, onboardingStep: data.next_step }
      }

      // MFA required, backend gives us a short-lived temp_token, no tokens yet
      if (data.mfa_required) {
        setTempToken(data.temp_token)
        setAuth((prev) => ({ ...prev, mfaRequired: true }))
        return { success: true, mfaRequired: true }
      }

      // No MFA, backend already gave us the real access/refresh tokens
      localStorage.setItem('baseline_token', data.access_token)
      // The refresh token arrives as an httpOnly cookie, never readable here.

      const user = await fetchCurrentUser(data.access_token)
      if (!user) {
        return { success: false, error: 'Logged in, but could not load your profile. Please try again.' }
      }

      setAuth({ isAuthenticated: true, user, mfaRequired: false, mfaVerified: true })
      return { success: true, mfaRequired: false }
    } catch {
      return { success: false, error: 'Unable to connect to server. Please try again.' }
    }
  }, [])

  const verifyMfa = useCallback(async (
      code: string
  ): Promise<{ success: boolean; error?: string }> => {
    if (!tempToken) {
      return { success: false, error: 'Your session expired before MFA could be verified. Please log in again.' }
    }
    try {
      const response = await fetch(`${API_BASE}/api/v1/auth/mfa`, {
        method: 'POST',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          temp_token: tempToken,
          totp_code: code,
        }),
      })

      const data = await readJson(response)

      if (!response.ok) {
        return { success: false, error: failureMessage(response, data, 'Invalid verification code') }
      }

      localStorage.setItem('baseline_token', data.access_token)
      // The refresh token arrives as an httpOnly cookie, never readable here.

      const user = await fetchCurrentUser(data.access_token)
      if (!user) {
        return { success: false, error: 'Verified, but could not load your profile. Please try again.' }
      }

      setAuth({ isAuthenticated: true, user, mfaRequired: false, mfaVerified: true })
      setTempToken(null)

      return { success: true }
    } catch {
      return { success: false, error: 'Unable to connect to server. Please try again.' }
    }
  }, [tempToken])

  const startSsoOnboarding = useCallback((token: string, nextStep: 'set_password' | 'mfa_setup') => {
    // Explicitly reset, a previous, possibly stale session in state
    // shouldn't leak "isAuthenticated: true" into this fresh onboarding
    // handoff. Was previously untouched here, which could leave the app
    // thinking a user was still logged in from before.
    setAuth({ isAuthenticated: false, user: null, mfaRequired: false, mfaVerified: false })
    setOnboardingToken(token)
    setOnboardingStep(nextStep)
  }, [])

  const startSsoMfaVerify = useCallback((token: string) => {
    // Same fix as startSsoOnboarding above, explicitly clear rather
    // than spread previous state. Previously this only set
    // mfaRequired: true while spreading ...prev, which could leave a
    // stale isAuthenticated: true in place, making the app briefly try
    // to render the dashboard before something else caught the invalid
    // session and bounced back to login.
    setAuth({ isAuthenticated: false, user: null, mfaRequired: true, mfaVerified: false })
    setTempToken(token)
  }, [])

  const setPassword = useCallback(async (
      newPassword: string
  ): Promise<{ success: boolean; onboardingStep?: 'mfa_setup'; mfaRequired?: boolean; error?: string }> => {
    if (!onboardingToken) {
      return { success: false, error: 'Your session expired. Please log in again.' }
    }
    try {
      const response = await fetch(`${API_BASE}/api/v1/auth/onboarding/set-password`, {
        method: 'POST',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ onboarding_token: onboardingToken, new_password: newPassword }),
      })
      const data = await readJson(response)

      if (!response.ok) {
        return { success: false, error: failureMessage(response, data, 'Failed to set password') }
      }

      if (data.onboarding_required) {
        setOnboardingToken(data.onboarding_token)
        setOnboardingStep(data.next_step)
        if (data.password_policy?.min_length) setPasswordMinLength(Number(data.password_policy.min_length))
        return { success: true, onboardingStep: data.next_step }
      }

      // MFA is already enrolled (admin reset or expired password): the new
      // password alone never opens a session, so go to the MFA challenge.
      if (data.mfa_required && data.temp_token) {
        setOnboardingToken(null)
        setOnboardingStep(null)
        setTempToken(data.temp_token)
        setAuth({ isAuthenticated: false, user: null, mfaRequired: true, mfaVerified: false })
        return { success: true, mfaRequired: true }
      }
      return { success: false, error: 'Unexpected response from the server. Please log in again.' }
    } catch {
      return { success: false, error: 'Unable to connect to server. Please try again.' }
    }
  }, [onboardingToken])

  const setupMfa = useCallback(async (): Promise<{ success: boolean; secret?: string; qrUri?: string; error?: string }> => {
    if (!onboardingToken) {
      return { success: false, error: 'Your session expired. Please log in again.' }
    }
    try {
      const response = await fetch(`${API_BASE}/api/v1/auth/onboarding/mfa-setup`, {
        method: 'POST',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ onboarding_token: onboardingToken }),
      })
      const data = await readJson(response)
      if (!response.ok) {
        return { success: false, error: failureMessage(response, data, 'Failed to start MFA setup') }
      }
      return { success: true, secret: data.secret, qrUri: data.qr_uri }
    } catch {
      return { success: false, error: 'Unable to connect to server. Please try again.' }
    }
  }, [onboardingToken])

  const verifyMfaSetup = useCallback(async (
      code: string
  ): Promise<{ success: boolean; error?: string }> => {
    if (!onboardingToken) {
      return { success: false, error: 'Your session expired. Please log in again.' }
    }
    try {
      const response = await fetch(`${API_BASE}/api/v1/auth/onboarding/mfa-verify`, {
        method: 'POST',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ onboarding_token: onboardingToken, totp_code: code }),
      })
      const data = await readJson(response)
      if (!response.ok) {
        return { success: false, error: failureMessage(response, data, 'Invalid verification code') }
      }

      localStorage.setItem('baseline_token', data.access_token)
      // The refresh token arrives as an httpOnly cookie, never readable here.
      const user = await fetchCurrentUser(data.access_token)
      if (!user) return { success: false, error: 'Verified, but could not load your profile. Please try again.' }

      setAuth({ isAuthenticated: true, user, mfaRequired: false, mfaVerified: true })
      setOnboardingToken(null)
      setOnboardingStep(null)
      return { success: true }
    } catch {
      return { success: false, error: 'Unable to connect to server. Please try again.' }
    }
  }, [onboardingToken])

  const logout = useCallback(() => {
    // Optionally call backend logout endpoint to invalidate token
    // Revoke both tokens server-side (access token denylisted, refresh
    // token marked used) before clearing local state.
    const accessToken = localStorage.getItem('baseline_token')
    if (accessToken) {
      fetch(`${API_BASE}/api/v1/auth/logout`, {
        method: 'POST',
        credentials: 'include',
        headers: {
          'Content-Type': 'application/json',
          'Authorization': `Bearer ${accessToken}`,
          'X-Requested-With': 'XMLHttpRequest',
        },
      }).catch(() => { /* silent fail on logout */ })
    }

    setAuth({
      isAuthenticated: false,
      user: null,
      mfaRequired: false,
      mfaVerified: false,
    })
    setTempToken(null)
    setOnboardingToken(null)
    setOnboardingStep(null)
    localStorage.removeItem(STORAGE_KEY)
    localStorage.removeItem('baseline_token')
    localStorage.removeItem('baseline_refresh_token')
    clearSessionActivity()
  }, [])

  // Idle timeout: sign out after the session timeout without user activity
  // (shared by every tab). Checked on load, every 30 seconds, and when the
  // tab becomes visible again (a sleeping laptop runs no timers).
  const signedIn = auth.isAuthenticated && auth.mfaVerified
  useEffect(() => {
    if (!signedIn) return
    const check = () => { if (isIdleExpired()) logout() }
    const first = window.setTimeout(check, 0)
    const onActivity = () => markActivity()
    const onVisible = () => { if (document.visibilityState === 'visible') check() }
    const events = ['pointerdown', 'keydown', 'wheel', 'touchstart', 'mousemove', 'scroll'] as const
    events.forEach((ev) => window.addEventListener(ev, onActivity, { passive: true, capture: true }))
    document.addEventListener('visibilitychange', onVisible)
    const timer = window.setInterval(check, 30_000)
    return () => {
      events.forEach((ev) => window.removeEventListener(ev, onActivity, { capture: true }))
      document.removeEventListener('visibilitychange', onVisible)
      window.clearTimeout(first)
      window.clearInterval(timer)
    }
  }, [signedIn, logout])

  // Auto-logout when token expires
  useEffect(() => {
    const handler = () => logout()
    window.addEventListener('auth:expired', handler)
    return () => window.removeEventListener('auth:expired', handler)
  }, [logout])

  const hasRole = useCallback((roles: UserRole[]): boolean => {
    if (!auth.user) return false
    return roles.includes(auth.user.role)
  }, [auth.user])

  return (
      <AuthContext.Provider
          value={{
            isAuthenticated: auth.isAuthenticated && auth.mfaVerified,
            user: auth.user,
            mfaRequired: auth.mfaRequired,
            onboardingStep,
            passwordMinLength,
            login,
            verifyMfa,
            setPassword,
            setupMfa,
            verifyMfaSetup,
            startSsoOnboarding,
            startSsoMfaVerify,
            logout,
            hasRole,
          }}
      >
        {children}
      </AuthContext.Provider>
  )
}

export function useAuth() {
  const context = useContext(AuthContext)
  if (!context) {
    throw new Error('useAuth must be used within an AuthProvider')
  }
  return context
}