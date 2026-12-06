import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { useState } from 'react'
import { Dialog, DialogContent, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { DateTimePicker, formatPickerLabel, formatPickerValue, parsePickerValue } from '@/components/DateTimePicker'

const auth: any = {
  isAuthenticated: true,
  user: { id: 'u1', email: 'ada@harbour.example', name: 'Ada Mensah', role: 'PLATFORM_ADMIN' },
  hasRole: () => true,
  logout: vi.fn(),
}
vi.mock('@/contexts/AuthContext', () => ({ useAuth: () => auth }))
vi.mock('@/contexts/BrandingContext', () => ({ useBranding: () => ({ product_name: 'Baseline', logo_light_data_uri: '' }) }))

afterEach(() => { cleanup() })

function PickerHarness({ mode = 'datetime' as 'datetime' | 'date' }) {
  const [value, setValue] = useState(mode === 'date' ? '2026-12-05' : '2026-12-05T17:00')
  return <DateTimePicker aria-label="Starts" mode={mode} value={value} onChange={setValue} />
}

describe('date time picker', () => {
  it('keeps the datetime-local string and shows a readable label', () => {
    const parsed = parsePickerValue('2026-12-05T17:00', 'datetime')!
    expect(formatPickerValue(parsed, 'datetime')).toBe('2026-12-05T17:00')
    expect(formatPickerLabel(parsed, 'datetime')).toBe('5 Dec 2026, 17:00')
    expect(formatPickerValue(parsed, 'date')).toBe('2026-12-05')
    render(<PickerHarness />)
    const field = screen.getByLabelText('Starts') as HTMLInputElement
    expect(field.value).toBe('2026-12-05T17:00')
    expect(screen.getByText('5 Dec 2026, 17:00')).toBeTruthy()
    fireEvent.change(field, { target: { value: '2030-01-01T10:00' } })
    expect(field.value).toBe('2030-01-01T10:00')
  })

  it('leaves every day unfilled when the field is empty', () => {
    render(<DateTimePicker aria-label="Starts" mode="datetime" value="" onChange={() => {}} />)
    fireEvent.click(screen.getByLabelText('Starts'))
    expect(screen.queryAllByRole('button', { pressed: true })).toHaveLength(0)
    const today = new Date()
    const months = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December']
    const todayButton = screen.getByRole('button', { name: `${today.getDate()} ${months[today.getMonth()]} ${today.getFullYear()}` })
    expect(todayButton.className).toContain('ring-[#E7E3DC]')
    expect(todayButton.className).not.toContain('bg-[#171717]')
    fireEvent.focus(screen.getByRole('button', { name: `1 ${months[today.getMonth()]} ${today.getFullYear()}` }))
    expect(screen.getByRole('button', { name: `1 ${months[today.getMonth()]} ${today.getFullYear()}` }).className).not.toContain('bg-[#171717]')
  })

  it('commits a picked day from the panel and clears it', () => {
    render(<PickerHarness mode="date" />)
    fireEvent.click(screen.getByLabelText('Starts'))
    fireEvent.click(screen.getByRole('button', { name: '6 December 2026' }))
    fireEvent.click(screen.getByRole('button', { name: 'Done' }))
    expect((screen.getByLabelText('Starts') as HTMLInputElement).value).toBe('2026-12-06')
    fireEvent.click(screen.getByLabelText('Starts'))
    fireEvent.click(screen.getByRole('button', { name: 'Clear' }))
    expect((screen.getByLabelText('Starts') as HTMLInputElement).value).toBe('')
  })
})

describe('shared close button', () => {
  it('uses the clients modal close control, without a teal focus ring', () => {
    render(
      <Dialog open>
        <DialogContent>
          <DialogHeader><DialogTitle>Create Escalation Policy</DialogTitle></DialogHeader>
        </DialogContent>
      </Dialog>,
    )
    const close = screen.getByRole('button', { name: 'Close' })
    expect(close.className).toContain('rounded-md')
    expect(close.className).toContain('hover:bg-[#EFEBE4]')
    expect(close.className).toContain('p-1.5')
    expect(close.className).not.toContain('ring-ring')
    expect(close.className).toContain('focus-visible:ring-[3px]')
    expect(close.querySelector('svg')).toBeTruthy()
  })
})

describe('sidebar profile', () => {
  it('drops the client switcher and puts the account menu at the bottom', async () => {
    const { default: Navbar } = await import('@/components/Navbar')
    render(<MemoryRouter><Navbar collapsed={false} onToggleCollapse={() => {}} /></MemoryRouter>)
    expect(screen.queryByRole('combobox', { name: 'Client' })).toBeNull()
    expect(screen.queryByRole('button', { name: 'Settings' })).toBeNull()
    fireEvent.keyDown(screen.getByRole('button', { name: 'Account menu' }), { key: 'Enter' })
    expect(screen.getAllByText('ada@harbour.example').length).toBeGreaterThan(1)
    expect(screen.getByRole('menuitem', { name: 'Settings' })).toBeTruthy()
    expect(screen.getByRole('menuitem', { name: 'Sign out' })).toBeTruthy()
    expect(screen.getByRole('menuitem', { name: 'Profile' })).toBeTruthy()
  })

  it('pins the sidebar to the viewport and opens the account menu upward', async () => {
    const { default: Navbar } = await import('@/components/Navbar')
    const view = render(<MemoryRouter><Navbar collapsed={false} onToggleCollapse={() => {}} /></MemoryRouter>)
    const aside = view.container.querySelector('aside')
    expect(aside).toBeTruthy()
    expect(aside!.className).toContain('sticky')
    expect(aside!.className).toContain('top-0')
    expect(aside!.className).toContain('self-start')
    expect(aside!.className).toContain('sidebar-frame')
    expect(aside!.className).not.toContain('self-stretch')
    expect(aside!.className).not.toContain('min-h-screen')
    const account = screen.getByRole('button', { name: 'Account menu' })
    expect(view.container.querySelector('.sidebar-scroll')!.contains(account)).toBe(false)
    fireEvent.keyDown(account, { key: 'Enter' })
    const menu = document.querySelector('[data-slot="dropdown-menu-content"]') as HTMLElement
    expect(menu.getAttribute('data-side')).toBe('top')
    expect(menu.className).toContain('w-[var(--radix-dropdown-menu-trigger-width)]')
    view.unmount()

    const collapsed = render(<MemoryRouter><Navbar collapsed onToggleCollapse={() => {}} /></MemoryRouter>)
    const rail = collapsed.container.querySelector('aside')
    expect(rail!.className).toContain('sidebar-frame')
    expect(rail!.className).toContain('self-start')
    fireEvent.keyDown(screen.getByRole('button', { name: 'Account menu' }), { key: 'Enter' })
    const collapsedMenu = document.querySelector('[data-slot="dropdown-menu-content"]') as HTMLElement
    expect(collapsedMenu.getAttribute('data-side')).toBe('right')
  })

  it('swaps the collapsed logo for the expand icon', async () => {
    const { default: Navbar } = await import('@/components/Navbar')
    render(<MemoryRouter><Navbar collapsed onToggleCollapse={() => {}} /></MemoryRouter>)
    const expand = screen.getByRole('button', { name: 'Expand sidebar' })
    fireEvent.focus(expand)
    const tip = screen.getByRole('tooltip')
    expect(tip.textContent).toBe('Expand sidebar')
    expect(tip.className).toContain('fixed')
    expect(tip.className).toContain('z-[9999]')
    expect(screen.getByRole('button', { name: 'Account menu' })).toBeTruthy()
  })
})
