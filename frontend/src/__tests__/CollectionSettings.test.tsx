import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const apiFetch = vi.fn()
vi.mock('@/utils/api', () => ({ apiFetch: (...args: unknown[]) => apiFetch(...args) }))
vi.mock('@/contexts/AuthContext', () => ({
  useAuth: () => ({ user: { id: 'u1', role: 'PLATFORM_ADMIN', email: 'a@example.com', name: 'Admin' } }),
}))

import CollectionTab from '@/components/settings/CollectionTab'
import { useCollectionRefresh } from '@/hooks/useCollectionRefresh'

const offView = {
  automation_enabled: false,
  refresh: { value: 'off', available: false, seconds: 0 },
  clients: [{
    id: 'c1', name: 'Northwind', mode: 'off', schedule_seconds: 3600, agent_seconds: 60, stale_after_seconds: 7200,
    token: null, commands: {}, assets: [
      { id: 'a1', hostname: 'aix-lab-01', mode: 'inherit', effective_mode: 'off', effective_label: 'Off', last_check_in: null, version: null, status: null },
    ],
  }],
}

const scheduledView = {
  ...offView,
  automation_enabled: true,
  refresh: { value: 'off', available: true, seconds: 0 },
  clients: [{
    ...offView.clients[0],
    mode: 'scheduled',
    commands: {
      scheduled: {
        label: 'Scheduled collector',
        install: { linux: 'curl linux-install', windows: 'powershell windows-install' },
        uninstall: { linux: 'curl linux-uninstall', windows: 'powershell windows-uninstall' },
      },
    },
    assets: [{ ...offView.clients[0].assets[0], effective_mode: 'scheduled', effective_label: 'Scheduled collector', status: 'online' }],
  }],
}

const alwaysView = {
  ...scheduledView,
  clients: [{
    ...scheduledView.clients[0],
    mode: 'always_on',
    commands: {
      always_on: {
        label: 'Always-on agent',
        install: { linux: 'curl agent-install', windows: 'powershell agent-install' },
        uninstall: { linux: 'curl agent-uninstall', windows: 'powershell agent-uninstall' },
      },
    },
  }],
}

beforeEach(() => { apiFetch.mockReset() })
afterEach(cleanup)

describe('automatic collection settings', () => {
  it('stays off with no install commands and explains auto refresh', async () => {
    apiFetch.mockResolvedValue(offView)
    render(<CollectionTab onSave={vi.fn()} onError={vi.fn()} />)
    expect(await screen.findByLabelText('Client')).toBeTruthy()
    expect((screen.getByRole('button', { name: 'Save' }) as HTMLButtonElement).disabled).toBe(false)
    expect((screen.getByRole('button', { name: 'Generate' }) as HTMLButtonElement).disabled).toBe(false)
    expect(screen.queryByTestId('commands-scheduled')).toBeNull()
    expect(screen.getByTestId('auto-refresh-note').textContent).toMatch(/once an asset uses/)
    expect(screen.getByTestId('collection-assets').textContent).toMatch(/aix-lab-01/)
    expect(screen.getByTestId('collection-assets').textContent).toMatch(/Inherit|Off/)
  })

  it('shows scheduled install commands', async () => {
    apiFetch.mockResolvedValue(scheduledView)
    render(<CollectionTab onSave={vi.fn()} onError={vi.fn()} />)
    expect((await screen.findByTestId('command-Linux install') as HTMLInputElement).value).toMatch(/curl linux-install/)
    expect((screen.getByTestId('command-Windows install') as HTMLInputElement).value).toBe('powershell windows-install')
    expect(screen.getByTestId('collection-assets').textContent).toMatch(/Scheduled collector/)
    expect(screen.getByText('Online')).toBeTruthy()
  })

  it('shows always-on install commands', async () => {
    apiFetch.mockResolvedValue(alwaysView)
    render(<CollectionTab onSave={vi.fn()} onError={vi.fn()} />)
    expect((await screen.findByTestId('command-Linux install') as HTMLInputElement).value).toMatch(/curl agent-install/)
  })

  it('shows a generated token once', async () => {
    apiFetch.mockImplementation(async (_path: string, opts?: { method?: string }) => {
      if (opts?.method === 'POST') return { ...offView, token: 'bl_enr_once' }
      return offView
    })
    render(<CollectionTab onSave={vi.fn()} onError={vi.fn()} />)
    await screen.findByTestId('enrolment-token')
    fireEvent.click(screen.getByRole('button', { name: 'Generate' }))
    await waitFor(() => expect((screen.getByTestId('enrolment-token') as HTMLInputElement).value).toBe('bl_enr_once'))
  })
})

function Probe({ reload }: { reload: () => void }) {
  useCollectionRefresh(reload)
  return null
}

it('auto refresh refetches on the saved interval', async () => {
  const interval = vi.spyOn(window, 'setInterval')
  apiFetch.mockResolvedValue({ available: true, seconds: 30, value: '30' })
  const reload = vi.fn()
  render(<Probe reload={reload} />)
  await waitFor(() => expect(interval).toHaveBeenCalled())
  const delay = interval.mock.calls.find((call) => call[1] === 30000)
  expect(delay).toBeTruthy()
  ;(delay![0] as () => void)()
  expect(reload).toHaveBeenCalled()
  interval.mockRestore()
})
