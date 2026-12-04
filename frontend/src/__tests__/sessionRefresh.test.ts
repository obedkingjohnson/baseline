import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { apiFetch, refreshSession } from '@/utils/api'

describe('refresh respects the idle timeout', () => {
  let fetchMock: ReturnType<typeof vi.fn>
  beforeEach(() => { localStorage.clear(); fetchMock = vi.fn(); vi.stubGlobal('fetch', fetchMock) })
  afterEach(() => vi.unstubAllGlobals())

  it('does not renew an idle session, and signs out on the next 401', async () => {
    localStorage.setItem('baseline_session_timeout_min', '240')
    localStorage.setItem('baseline_last_activity', String(Date.now() - 241 * 60_000))
    await expect(refreshSession()).resolves.toBe(false)
    expect(fetchMock).not.toHaveBeenCalled()
    const expired = vi.fn()
    window.addEventListener('auth:expired', expired)
    fetchMock.mockResolvedValueOnce(new Response('{}', { status: 401 }))
    await expect(apiFetch('/api/v1/x')).rejects.toThrow('Session expired')
    expect(expired).toHaveBeenCalled()
    expect(fetchMock).toHaveBeenCalledTimes(1)
  })

  it('renews an active session', async () => {
    localStorage.setItem('baseline_last_activity', String(Date.now()))
    fetchMock.mockResolvedValueOnce(new Response(JSON.stringify({ access_token: 'new' }), { status: 200 }))
    await expect(refreshSession()).resolves.toBe(true)
    expect(localStorage.getItem('baseline_token')).toBe('new')
  })
})
