import { render, screen, fireEvent, waitFor, cleanup } from '@testing-library/react'
import { describe, it, expect, vi, afterEach } from 'vitest'
import ExportMenu from '@/components/ExportMenu'
afterEach(cleanup)

// jsdom has no PointerEvent, so open the Radix menu from the keyboard.
const open = (name: string) => {
    const trigger = screen.getByRole('button', { name })
    fireEvent.keyDown(trigger, { key: 'Enter' })
    return trigger
}

describe('ExportMenu', () => {
    it('shows the label and offers CSV and PDF in a menu as wide as the button', async () => {
        render(<ExportMenu label="Export analytics" onExport={vi.fn()} />)
        const trigger = open('Export analytics')
        expect(trigger.getAttribute('data-variant')).toBe('outline')
        const menu = await screen.findByRole('menu')
        expect(menu.className).toContain('w-[var(--radix-dropdown-menu-trigger-width)]')
        expect(screen.getAllByRole('menuitem').map((i) => i.textContent)).toEqual(['CSV', 'PDF'])
    })

    it('runs the chosen format', async () => {
        const onExport = vi.fn()
        render(<ExportMenu label="Export alerts" onExport={onExport} />)
        open('Export alerts')
        fireEvent.click(await screen.findByRole('menuitem', { name: 'PDF' }))
        await waitFor(() => expect(onExport).toHaveBeenCalledWith('pdf'))
        open('Export alerts')
        fireEvent.click(await screen.findByRole('menuitem', { name: 'CSV' }))
        await waitFor(() => expect(onExport).toHaveBeenLastCalledWith('csv'))
        expect(onExport).toHaveBeenCalledTimes(2)
    })

    it('reports a failed export', async () => {
        const onError = vi.fn()
        render(<ExportMenu label="Export logs" onExport={() => Promise.reject(new Error('Request failed: 500'))} onError={onError} />)
        open('Export logs')
        fireEvent.click(await screen.findByRole('menuitem', { name: 'PDF' }))
        await waitFor(() => expect(onError).toHaveBeenCalledWith('Request failed: 500'))
    })

    it('can be disabled and use the primary style', () => {
        render(<ExportMenu label="Export performance" variant="primary" disabled title="Nothing to export" onExport={vi.fn()} />)
        const trigger = open('Export performance') as HTMLButtonElement
        expect(trigger.disabled).toBe(true)
        expect(trigger.getAttribute('data-variant')).toBe('default')
        expect(trigger.title).toBe('Nothing to export')
        expect(screen.queryByRole('menu')).toBeNull()
    })
})
