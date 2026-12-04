import { isIdleExpired } from '@/utils/session'

const API_BASE = (import.meta.env.VITE_API_BASE_URL ?? '')

export function getToken(): string {
    return localStorage.getItem('baseline_token') || ''
}

let refreshInFlight: Promise<boolean> | null = null

/**
 * Get a new access token. The refresh token lives in an httpOnly cookie
 * (scoped to /api/v1/auth) that JavaScript cannot read; the browser sends
 * it, and X-Requested-With is the CSRF guard the server requires. Refresh
 * tokens are single use on the server, so concurrent 401s share one request.
 */
export function refreshSession(): Promise<boolean> {
    // An idle session is over: never renew it just because a page polled.
    if (isIdleExpired()) return Promise.resolve(false)
    if (refreshInFlight) return refreshInFlight
    // Tokens from before the cookie switch are no longer used.
    localStorage.removeItem('baseline_refresh_token')
    refreshInFlight = fetch(`${API_BASE}/api/v1/auth/refresh`, {
        method: 'POST',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json', 'X-Requested-With': 'XMLHttpRequest' },
    })
        .then(async (res) => {
            if (!res.ok) return false
            const data = await res.json()
            localStorage.setItem('baseline_token', data.access_token)
            return true
        })
        .catch(() => false)
        .finally(() => {
            refreshInFlight = null
        })
    return refreshInFlight
}

export async function apiFetch(path: string, options: RequestInit = {}, retried = false): Promise<any> {
    const token = getToken()
    const controller = new AbortController()
    const timeout = window.setTimeout(() => controller.abort(), 30000)
    let res: Response
    try {
        res = await fetch(`${API_BASE}${path}`, {
        ...options,
        signal: options.signal || controller.signal,
        headers: {
            'Content-Type': 'application/json',
            ...(token ? { Authorization: `Bearer ${token}` } : {}),
            ...(options.headers || {}),
        },
        })
    } catch (err: any) {
        if (err?.name === 'AbortError') throw new Error('Request timed out. Please try again.')
        throw err
    } finally {
        window.clearTimeout(timeout)
    }
    if (res.status === 204) return null
    if (res.status === 401) {
        const err = await res.clone().json().catch(() => ({}))
        const detail = String(err?.detail || '')
        // A wrong password or authenticator code is not an expired session.
        if (/password|mfa|totp|authenticator code/i.test(detail)) {
            throw new Error(detail)
        }
        if (!retried && (await refreshSession())) {
            return apiFetch(path, options, true)
        }
        window.dispatchEvent(new Event('auth:expired'))
        throw new Error(detail || 'Session expired. Please log in again.')
    }
    if (!res.ok) {
        const err = await res.json().catch(() => ({}))
        const detail = err.detail || ''
        if (res.status === 429 || res.status === 503) {
            throw new Error(detail || 'Too many requests from this network. Wait a minute and try again.')
        }
        throw new Error(detail || `Request failed: ${res.status}`)
    }
    return res.json()
}

/** Follow paginated list responses until every item has been collected. */
export async function apiFetchAll(path: string): Promise<any[]> {
    const items: any[] = []
    let page = 1
    let pages = 1
    while (page <= pages && page <= 100) {
        const separator = path.includes('?') ? '&' : '?'
        const data = await apiFetch(`${path}${separator}page=${page}&page_size=500`)
        if (Array.isArray(data)) return data
        const batch = data?.items || []
        items.push(...batch)
        pages = Number(data?.pages || 1)
        if (!batch.length) break
        page += 1
    }
    return items
}

// Same auth/error handling as apiFetch, but for binary responses (e.g. PDF
// streaming) where the body isn't JSON. A plain <iframe src> or <a href>
// pointing at an API path can't send the Authorization header Kong
// requires, the caller must fetch the bytes here, then wrap the
// resulting Blob in URL.createObjectURL() to get something an iframe/
// anchor can actually use.
export async function apiFetchBlob(path: string, options: RequestInit = {}, retried = false): Promise<Blob> {
    const token = getToken()
    const res = await fetch(`${API_BASE}${path}`, {
        ...options,
        headers: {
            ...(token ? { Authorization: `Bearer ${token}` } : {}),
            ...(options.headers || {}),
        },
    })
    if (res.status === 401) {
        const err = await res.clone().json().catch(() => ({}))
        const detail = String(err?.detail || '')
        if (/password|mfa|totp|authenticator code/i.test(detail)) {
            throw new Error(detail)
        }
        if (!retried && (await refreshSession())) {
            return apiFetchBlob(path, options, true)
        }
        window.dispatchEvent(new Event('auth:expired'))
        throw new Error(detail || 'Session expired. Please log in again.')
    }
    if (!res.ok) {
        const err = await res.json().catch(() => ({}))
        const detail = err.detail || ''
        if (res.status === 429 || res.status === 503) {
            throw new Error(detail || 'Too many requests from this network. Wait a minute and try again.')
        }
        throw new Error(detail || `Request failed: ${res.status}`)
    }
    return res.blob()
}