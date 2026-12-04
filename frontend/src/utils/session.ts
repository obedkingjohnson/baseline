/**
 * Idle session timeout (Settings > Security > Session timeout, default 4 hours).
 *
 * The last user activity is kept in localStorage so every open tab shares it.
 * When nobody has used the app for the timeout, the session ends: the
 * AuthProvider signs out, and refreshSession() refuses to renew the tokens,
 * so background polling alone can never keep a session alive. The server
 * enforces the same limit on the refresh token.
 */
export const DEFAULT_SESSION_TIMEOUT_MINUTES = 240

const ACTIVITY_KEY = 'baseline_last_activity'
const TIMEOUT_KEY = 'baseline_session_timeout_min'
const WRITE_EVERY_MS = 15_000

export function setSessionTimeoutMinutes(minutes: unknown): void {
  const n = Number(minutes)
  if (Number.isFinite(n) && n >= 1) localStorage.setItem(TIMEOUT_KEY, String(Math.round(n)))
}

export function sessionTimeoutMs(): number {
  const n = Number(localStorage.getItem(TIMEOUT_KEY))
  return (Number.isFinite(n) && n >= 1 ? n : DEFAULT_SESSION_TIMEOUT_MINUTES) * 60_000
}

export function lastActivity(): number {
  const n = Number(localStorage.getItem(ACTIVITY_KEY))
  return Number.isFinite(n) ? n : 0
}

/** Record user activity (throttled: at most one write every 15 seconds). */
export function markActivity(force = false): void {
  const now = Date.now()
  if (force || now - lastActivity() >= WRITE_EVERY_MS) localStorage.setItem(ACTIVITY_KEY, String(now))
}

/** True when no activity has been recorded within the session timeout. */
export function isIdleExpired(now = Date.now()): boolean {
  const last = lastActivity()
  return last > 0 && now - last >= sessionTimeoutMs()
}

export function clearSessionActivity(): void {
  localStorage.removeItem(ACTIVITY_KEY)
  localStorage.removeItem(TIMEOUT_KEY)
}
