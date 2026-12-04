import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { apiFetch, refreshSession } from '@/utils/api'

const json = (status: number, body: unknown) =>
  new Response(status === 204 ? null : JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })

describe('api client', () => {
  let fetchMock: ReturnType<typeof vi.fn>
  beforeEach(() => {
    localStorage.clear()
    fetchMock = vi.fn()
    vi.stubGlobal('fetch', fetchMock)
  })
  afterEach(() => vi.unstubAllGlobals())

  it('sends the bearer token', async () => {
    localStorage.setItem('baseline_token', 'access-1')
    fetchMock.mockResolvedValueOnce(json(200, { ok: true }))
    await expect(apiFetch('/api/v1/x')).resolves.toEqual({ ok: true })
    expect(fetchMock.mock.calls[0][1].headers.Authorization).toBe('Bearer access-1')
  })

  it('returns null on 204', async () => {
    fetchMock.mockResolvedValueOnce(json(204, null))
    await expect(apiFetch('/api/v1/x')).resolves.toBeNull()
  })

  it('surfaces the server error detail', async () => {
    fetchMock.mockResolvedValueOnce(json(400, { detail: 'Bad thing' }))
    await expect(apiFetch('/api/v1/x')).rejects.toThrow('Bad thing')
  })

  it('refreshes once on 401 and retries the request', async () => {
    localStorage.setItem('baseline_token', 'old')
    localStorage.setItem('baseline_refresh_token', 'r1')
    fetchMock
      .mockResolvedValueOnce(json(401, {}))
      .mockResolvedValueOnce(json(200, { access_token: 'new', refresh_token: 'r2' }))
      .mockResolvedValueOnce(json(200, { data: 1 }))
    await expect(apiFetch('/api/v1/x')).resolves.toEqual({ data: 1 })
    expect(localStorage.getItem('baseline_token')).toBe('new')
    expect(localStorage.getItem('baseline_refresh_token')).toBeNull()
    const refreshCall = fetchMock.mock.calls[1][1]
    expect(refreshCall.credentials).toBe('include')
    expect(refreshCall.headers['X-Requested-With']).toBe('XMLHttpRequest')
    expect(refreshCall.body).toBeUndefined()
    expect(fetchMock.mock.calls[2][1].headers.Authorization).toBe('Bearer new')
  })

  it('emits auth:expired when refresh fails', async () => {
    localStorage.setItem('baseline_refresh_token', 'r1')
    const handler = vi.fn()
    window.addEventListener('auth:expired', handler)
    fetchMock.mockResolvedValueOnce(json(401, {})).mockResolvedValueOnce(json(401, {}))
    await expect(apiFetch('/api/v1/x')).rejects.toThrow(/Session expired/)
    expect(handler).toHaveBeenCalledOnce()
    window.removeEventListener('auth:expired', handler)
  })

  it('does not sign the user out when a password or code is rejected', async () => {
    const handler = vi.fn()
    window.addEventListener('auth:expired', handler)
    fetchMock.mockResolvedValueOnce(json(401, { detail: 'Password confirmation failed.' }))
    await expect(apiFetch('/api/v1/auth/mfa/disable')).rejects.toThrow(/Password confirmation failed/)
    expect(handler).not.toHaveBeenCalled()
    expect(fetchMock).toHaveBeenCalledTimes(1)
    window.removeEventListener('auth:expired', handler)
  })

  it('shares one refresh request between concurrent callers (refresh tokens are single use)', async () => {
    localStorage.setItem('baseline_refresh_token', 'r1')
    let resolve!: (r: Response) => void
    fetchMock.mockReturnValueOnce(new Promise<Response>((r) => (resolve = r)))
    const a = refreshSession()
    const b = refreshSession()
    resolve(json(200, { access_token: 'n', refresh_token: 'r2' }))
    await expect(Promise.all([a, b])).resolves.toEqual([true, true])
    expect(fetchMock).toHaveBeenCalledTimes(1)
  })

  it('relies on the httpOnly cookie, so it asks the server even with nothing stored', async () => {
    fetchMock.mockResolvedValueOnce(json(401, {}))
    await expect(refreshSession()).resolves.toBe(false)
    expect(fetchMock).toHaveBeenCalledOnce()
  })
})

describe('api helpers', () => {
  let fetchMock: ReturnType<typeof vi.fn>
  beforeEach(() => { localStorage.clear(); fetchMock = vi.fn(); vi.stubGlobal('fetch', fetchMock) })
  afterEach(() => vi.unstubAllGlobals())

  it('apiFetchAll follows pages and accepts plain arrays', async () => {
    const { apiFetchAll } = await import('@/utils/api')
    fetchMock
      .mockResolvedValueOnce(json(200, { items: [1, 2], pages: 2 }))
      .mockResolvedValueOnce(json(200, { items: [3], pages: 2 }))
    await expect(apiFetchAll('/x?a=1')).resolves.toEqual([1, 2, 3])
    expect(fetchMock.mock.calls[0][0]).toContain('/x?a=1&page=1&page_size=500')
    fetchMock.mockResolvedValueOnce(json(200, [9]))
    await expect(apiFetchAll('/y')).resolves.toEqual([9])
    fetchMock.mockResolvedValueOnce(json(200, { items: [], pages: 5 }))
    await expect(apiFetchAll('/z')).resolves.toEqual([])
  })

  it('apiFetchBlob returns bytes, refreshes on 401 and surfaces errors', async () => {
    const { apiFetchBlob } = await import('@/utils/api')
    localStorage.setItem('baseline_token', 't')
    fetchMock.mockResolvedValueOnce(new Response('PDF', { status: 200 }))
    expect((await apiFetchBlob('/f')).size).toBe(3)
    expect(fetchMock.mock.calls[0][1].headers.Authorization).toBe('Bearer t')
    fetchMock
      .mockResolvedValueOnce(new Response('', { status: 401 }))
      .mockResolvedValueOnce(json(200, { access_token: 'n' }))
      .mockResolvedValueOnce(new Response('OK', { status: 200 }))
    expect((await apiFetchBlob('/f')).size).toBe(2)
    fetchMock.mockResolvedValueOnce(new Response('', { status: 401 })).mockResolvedValueOnce(json(401, {}))
    await expect(apiFetchBlob('/f')).rejects.toThrow(/Session expired/)
    fetchMock.mockResolvedValueOnce(json(404, { detail: 'Gone' }))
    await expect(apiFetchBlob('/f')).rejects.toThrow('Gone')
    fetchMock.mockResolvedValueOnce(new Response('x', { status: 500 }))
    await expect(apiFetchBlob('/f')).rejects.toThrow('Request failed: 500')
  })

  it('apiFetch turns an abort into a timeout message', async () => {
    const { apiFetch } = await import('@/utils/api')
    fetchMock.mockRejectedValueOnce(Object.assign(new Error('x'), { name: 'AbortError' }))
    await expect(apiFetch('/slow')).rejects.toThrow(/timed out/)
    fetchMock.mockRejectedValueOnce(new Error('net'))
    await expect(apiFetch('/down')).rejects.toThrow('net')
  })
})
