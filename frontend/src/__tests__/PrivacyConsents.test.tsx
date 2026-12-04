import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import PrivacyConsents from '@/components/PrivacyConsents'

const ok = (b: unknown, s = 200) => new Response(JSON.stringify(b), { status: s, headers: { 'Content-Type': 'application/json' } })
let state: any
const calls: any[] = []

describe('PrivacyConsents', () => {
  beforeEach(() => {
    calls.length = 0
    state = {
      items: [
        { purpose: 'alert_email', title: 'Alert emails', basis: 'legitimate_interest', description: 'd', granted: true, explicit: false, updated_at: null },
        { purpose: 'marketing_email', title: 'Product news', basis: 'consent', description: 'd', granted: false, explicit: false, updated_at: null },
      ],
      history: [],
    }
    vi.stubGlobal('fetch', vi.fn((url: string, init?: RequestInit) => {
      calls.push({ url, init })
      const m = init?.method || 'GET'
      if (m === 'DELETE') {
        state.items[0] = { ...state.items[0], granted: false, updated_at: '2026-10-13T20:00:00Z' }
        state.history.unshift({ purpose: 'alert_email', granted: false, source: 'web', time: '2026-10-13T20:00:00Z' })
        return Promise.resolve(ok({}))
      }
      if (m === 'POST') {
        state.items[1] = { ...state.items[1], granted: true }
        state.history.unshift({ purpose: 'marketing_email', granted: true, source: 'admin', time: '2026-10-13T20:01:00Z' })
        return Promise.resolve(ok({}, 201))
      }
      return Promise.resolve(ok(state))
    }))
  })
  afterEach(() => { cleanup(); vi.unstubAllGlobals() })

  it('shows choices, withdraws and grants, and lists the history', async () => {
    render(<PrivacyConsents />)
    const email = await screen.findByRole('switch', { name: 'Alert emails' })
    expect(email.getAttribute('aria-checked')).toBe('true')
    expect(screen.getByText('Only with your consent')).toBeTruthy()
    fireEvent.click(email)
    await waitFor(() => expect(screen.getByRole('switch', { name: 'Alert emails' }).getAttribute('aria-checked')).toBe('false'))
    expect(calls.some((c) => c.init?.method === 'DELETE' && c.url.endsWith('/consents/alert_email'))).toBe(true)
    fireEvent.click(screen.getByRole('switch', { name: 'Product news' }))
    await waitFor(() => expect(screen.getByRole('switch', { name: 'Product news' }).getAttribute('aria-checked')).toBe('true'))
    const post = calls.find((c) => c.init?.method === 'POST')
    expect(JSON.parse(post.init.body)).toEqual({ purpose: 'marketing_email', granted: true })
    expect(screen.getByText('History of your choices (2)')).toBeTruthy()
    expect(screen.getByText(/Product news allowed \(recorded by an administrator\)/)).toBeTruthy()
    expect(screen.getByText(/Alert emails withdrawn/)).toBeTruthy()
  })

  it('reports load and save errors', async () => {
    const onError = vi.fn()
    vi.stubGlobal('fetch', vi.fn(() => Promise.resolve(ok({ detail: 'down' }, 500))))
    render(<PrivacyConsents onError={onError} />)
    await waitFor(() => expect(onError).toHaveBeenCalledWith('down'))
    cleanup()
    let n = 0
    vi.stubGlobal('fetch', vi.fn(() => Promise.resolve(n++ === 0 ? ok(state) : ok({ detail: 'nope' }, 422))))
    const onError2 = vi.fn()
    render(<PrivacyConsents onError={onError2} />)
    fireEvent.click(await screen.findByRole('switch', { name: 'Alert emails' }))
    await waitFor(() => expect(onError2).toHaveBeenCalledWith('nope'))
  })
})
