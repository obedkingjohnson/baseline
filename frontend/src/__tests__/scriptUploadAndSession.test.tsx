import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { MemoryRouter } from 'react-router-dom'

const auth: any = { user: { id: 'me', role: 'PLATFORM_ADMIN' } }
vi.mock('@/contexts/AuthContext', () => ({ useAuth: () => auth }))
const apiFetch = vi.fn()
vi.mock('@/utils/api', () => ({ apiFetch: (...a: unknown[]) => apiFetch(...a), getToken: () => 'tok' }))

import Scripts from '@/pages/Scripts'
import RowActionsMenu from '@/components/RowActionsMenu'
import { isIdleExpired, markActivity, sessionTimeoutMs, setSessionTimeoutMinutes } from '@/utils/session'

afterEach(() => { cleanup(); vi.unstubAllGlobals() })

describe('Upload New Script', () => {
  let fetchMock: ReturnType<typeof vi.fn>
  beforeEach(() => {
    apiFetch.mockReset()
    apiFetch.mockImplementation(async (p: string) => {
      if (p.startsWith('/api/v1/clients/')) return { items: [{ id: 'c1', name: 'Example Client' }] }
      if (p.startsWith('/api/v1/system-types/')) return { items: [{ code: 'AIX', label: 'AIX', versions: [] }] }
      return { items: [] }
    })
    fetchMock = vi.fn()
    vi.stubGlobal('fetch', fetchMock)
  })

  const openModal = async () => {
    render(<MemoryRouter><Scripts /></MemoryRouter>)
    fireEvent.click((await screen.findAllByText('Upload Script'))[0])
    await screen.findByText('Upload New Script')
  }

  const pick = async (label: string, name: string) => {
    const trigger = screen.getByLabelText(label)
    fireEvent.pointerDown(trigger, { button: 0, ctrlId: 1 })
    fireEvent.keyDown(trigger, { key: 'ArrowDown' })
    const listbox = await screen.findByRole('listbox')
    // AppSelect keeps a hidden, disabled placeholder row; real options follow it.
    const options = within(listbox).getAllByRole('option').filter((o) => !o.hasAttribute('data-disabled'))
    fireEvent.click(within(listbox).getByRole('option', { name }))
    return options.map((o) => o.textContent)
  }

  // The page header also has an "Upload Script" button; the modal's is the last one.
  const submit = () => screen.getAllByRole('button', { name: 'Upload Script' }).at(-1)!

  const zip = (name = 'aix-script.zip', type = 'application/zip') =>
    new File([new Uint8Array([0x50, 0x4b, 0x03, 0x04])], name, { type })

  it('offers All Clients first and sends client_id=all with the zip', async () => {
    fetchMock.mockResolvedValue(new Response(JSON.stringify({ id: 's1' }), { status: 201 }))
    await openModal()
    fireEvent.change(screen.getByPlaceholderText('e.g. AIX-CPU-Diagnostic'), { target: { value: 'aix-script' } })
    await pick('System type', 'AIX')
    const options = await pick('Client', 'All Clients')
    expect(options[0]).toBe('All Clients')
    const input = document.querySelector('input[type=file]') as HTMLInputElement
    fireEvent.change(input, { target: { files: [zip('AIX-SCRIPT.ZIP', 'application/x-zip-compressed')] } })
    fireEvent.click(submit())
    await waitFor(() => expect(fetchMock).toHaveBeenCalled())
    const [url, init] = fetchMock.mock.calls[0]
    expect(String(url)).toContain('client_id=all')
    expect((init.body as FormData).get('file')).toBeInstanceOf(File)
  })

  it('shows the server reason when the upload is refused', async () => {
    fetchMock.mockResolvedValue(new Response(JSON.stringify({ detail: 'The file is not a valid .zip archive.' }), { status: 422 }))
    await openModal()
    fireEvent.change(screen.getByPlaceholderText('e.g. AIX-CPU-Diagnostic'), { target: { value: 'x' } })
    await pick('System type', 'AIX')
    await pick('Client', 'Example Client')
    const input = document.querySelector('input[type=file]') as HTMLInputElement
    fireEvent.change(input, { target: { files: [zip()] } })
    fireEvent.click(submit())
    expect((await screen.findByRole('alert')).textContent).toContain('not a valid .zip archive')
  })

  it('refuses files over 25 MB before uploading', async () => {
    await openModal()
    const big = zip()
    Object.defineProperty(big, 'size', { value: 26 * 1024 * 1024 })
    fireEvent.change(document.querySelector('input[type=file]') as HTMLInputElement, { target: { files: [big] } })
    expect((await screen.findByRole('alert')).textContent).toContain('larger than 25 MB')
    expect(fetchMock).not.toHaveBeenCalled()
  })
})

describe('RowActionsMenu placement', () => {
  const anchorAt = (rect: Partial<DOMRect>) => {
    const a = document.createElement('button')
    document.body.appendChild(a)
    a.getBoundingClientRect = () => ({ top: 0, bottom: 0, left: 0, right: 0, width: 24, height: 24, x: 0, y: 0, toJSON: () => ({}), ...rect }) as DOMRect
    return a
  }
  beforeEach(() => {
    vi.spyOn(HTMLElement.prototype, 'offsetWidth', 'get').mockReturnValue(208)
    vi.spyOn(HTMLElement.prototype, 'offsetHeight', 'get').mockReturnValue(300)
    Object.assign(window, { innerWidth: 1024, innerHeight: 900 })
  })
  afterEach(() => vi.restoreAllMocks())

  it('lines up with the right edge of the trigger and opens leftward', () => {
    render(<RowActionsMenu anchor={anchorAt({ top: 480, bottom: 504, left: 890, right: 914 })}><span>View Details</span></RowActionsMenu>)
    const menu = screen.getByTestId('row-actions-menu')
    expect(menu.style.left).toBe(`${914 - 208}px`)
    expect(menu.style.top).toBe(`${504 + 4}px`)
  })

  it('flips above the trigger near the bottom of the viewport', () => {
    render(<RowActionsMenu anchor={anchorAt({ top: 820, bottom: 844, left: 890, right: 914 })}><span>x</span></RowActionsMenu>)
    expect(screen.getByTestId('row-actions-menu').style.top).toBe(`${820 - 4 - 300}px`)
  })

  it('never leaves the viewport on the right', () => {
    render(<RowActionsMenu anchor={anchorAt({ top: 100, bottom: 124, left: 1010, right: 1034 })}><span>x</span></RowActionsMenu>)
    expect(screen.getByTestId('row-actions-menu').style.left).toBe(`${1024 - 208 - 8}px`)
  })
})

describe('idle session timeout', () => {
  beforeEach(() => localStorage.clear())

  it('defaults to 4 hours and follows the server setting', () => {
    expect(sessionTimeoutMs()).toBe(240 * 60_000)
    setSessionTimeoutMinutes(30)
    expect(sessionTimeoutMs()).toBe(30 * 60_000)
  })

  it('expires after the timeout without activity', () => {
    act(() => markActivity(true))
    const now = Date.now()
    expect(isIdleExpired(now + 239 * 60_000)).toBe(false)
    expect(isIdleExpired(now + 240 * 60_000)).toBe(true)
  })
})
