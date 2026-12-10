// Health Checks grouping control and the Unread Lines section on the results page.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import AnalysisResult from '@/pages/AnalysisResult'
import { blockTitle, unreadHeadline } from '@/components/analysis/UnreadLines'

vi.mock('@/contexts/AuthContext', () => ({ useAuth: () => ({ isAuthenticated: true, user: { role: 'PLATFORM_ADMIN' }, hasRole: () => true }) }))

const analysis = {
    status: 'completed',
    overall_health_score: 82,
    overall_status: 'warning',
    os_type: 'AIX',
    parser_used: 'rulebook_v4.1',
    completed_at: '2026-12-09T10:00:00Z',
    raw_sections: { collection: '##### [C01] date\nThu Dec  3 17:17:44 CST 2026\n' },
    parsed_metrics: {
        hostname: 'localhost',
        assessment: {
            score_model: 'collected_equal_weight',
            host_grade: 'Critical',
            input_kind: 'raw_command_output',
            checks: [
                { check_id: 'OS-08', title: 'Error log', category: 'OS Base', grade: 'Critical', collected: true, enabled: true, issues: [{ grade: 'Critical', object: 'sysplanar0', attribute: 'error', value: 'BFE4C025 PERM hardware: UNDETERMINED ERROR', interpretation: 'Permanent hardware failure.' }] },
                { check_id: 'CPU-11', title: 'Scheduler tunables (schedo)', category: 'CPU', grade: 'Pass', collected: true, enabled: true, issues: [] },
                { check_id: 'DSK-16', title: 'LVM physical buffers per VG', category: 'Disk I/O', grade: 'Low', collected: true, enabled: true, issues: [] },
                { check_id: 'OS-10', title: 'Filesystem space and inodes', category: 'OS Base', grade: 'Low', collected: true, enabled: true, issues: [] },
                { check_id: 'VIO-01', title: 'VIOS level', category: 'VIOS', grade: 'Not collected', collected: false, enabled: true, issues: [] },
            ],
            unread: {
                total_lines: 4120,
                unread_lines: 312,
                blocks: [
                    { start: 6582, end: 6601, count: 20, command: '[C75] PowerPath not installed', reason: 'No rulebook check reads this command.', text: '##### [C75] PowerPath not installed\nlslpp: 0504-132', truncated: false },
                    { start: 103, end: 103, count: 1, command: '[C06] lppchk -v', reason: 'The checks that read this command could not grade this output.', text: '##### [C06] lppchk -v', truncated: true },
                ],
            },
        },
    },
}

const respond = (body: unknown) => Promise.resolve(new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } }))

function renderPage() {
    return render(
        <MemoryRouter initialEntries={['/upload/u1/results']}>
            <Routes><Route path="/upload/:uploadId/results" element={<AnalysisResult />} /></Routes>
        </MemoryRouter>,
    )
}

describe('AnalysisResult grouping and unread lines', () => {
    beforeEach(() => {
        window.localStorage.clear()
        vi.stubGlobal('fetch', vi.fn((url: string) => respond(String(url).includes('/analysis') ? analysis : { original_name: 'output.txt' })))
    })
    afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.restoreAllMocks() })

    it('defaults to by severity with no group headings', async () => {
        renderPage()
        expect((await screen.findByRole('radio', { name: 'By severity' })).getAttribute('data-state')).toBe('on')
        expect(screen.queryByRole('heading', { name: /OS Base/ })).toBeNull()
        const titles = screen.getAllByText(/^(OS-08|CPU-11|DSK-16|OS-10) /).map((node) => node.textContent?.split(' ')[0])
        expect(titles).toEqual(['OS-08', 'DSK-16', 'OS-10', 'CPU-11'])
    })

    it('groups by category under headings and remembers the choice', async () => {
        renderPage()
        fireEvent.click(await screen.findByRole('radio', { name: 'By category' }))
        const headings = screen.getAllByRole('heading', { level: 3 }).map((h) => h.textContent)
        expect(headings.slice(0, 3)).toEqual(['OS Base · 2 checks', 'CPU · 1 check', 'Disk I/O · 1 check'])
        expect(window.localStorage.getItem('shp.analysis.checkGrouping')).toBe('category')
        // Clicking the active item does not clear the choice.
        fireEvent.click(screen.getByRole('radio', { name: 'By category' }))
        expect(screen.getByRole('radio', { name: 'By category' }).getAttribute('data-state')).toBe('on')
    })

    it('shows the unread lines with totals, ranges and content', async () => {
        renderPage()
        const heading = await screen.findByRole('heading', { name: 'Unread Lines' })
        const section = heading.parentElement as HTMLElement
        expect(within(section).getByText(/312 of 4,120 lines not read/)).toBeTruthy()
        expect(within(section).getByText('Lines 6,582 to 6,601 (20 lines)')).toBeTruthy()
        expect(within(section).getByText('Line 103 (1 line)')).toBeTruthy()
        expect(within(section).getByText(/Shortened/)).toBeTruthy()
        expect(within(section).getByText('No rulebook check reads this command.')).toBeTruthy()
    })

    it('formats headline and block titles', () => {
        expect(unreadHeadline({ total_lines: 6809, unread_lines: 0, blocks: [] })).toBe('0 of 6,809 lines not read')
        expect(blockTitle({ start: 1, end: 3, count: 3, text: '' })).toBe('Lines 1 to 3 (3 lines)')
    })
})
