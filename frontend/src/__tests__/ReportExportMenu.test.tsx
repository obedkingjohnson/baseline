import { chooseSelectOption } from '@/test/select'
import { render, screen, fireEvent, waitFor, cleanup } from '@testing-library/react'
import { describe, it, expect, vi, afterEach } from 'vitest'
afterEach(cleanup)

const downloadFile = vi.fn()
vi.mock('@/lib/download', () => ({ downloadFile: (...a: unknown[]) => downloadFile(...a) }))
import ReportExportMenu from '@/components/ReportExportMenu'

describe('ReportExportMenu', () => {
    it('downloads Excel, a chosen CSV section and JSON', async () => {
        downloadFile.mockResolvedValue(undefined)
        render(<ReportExportMenu reportId="r1" baseName="Monthly" />)
        fireEvent.click(screen.getByText('Excel'))
        await waitFor(() => expect(downloadFile).toHaveBeenCalledWith('/api/v1/reports/r1/export?format=xlsx&section=assets', 'Monthly.xlsx'))
        await chooseSelectOption('CSV section', 'Alerts')
        fireEvent.click(screen.getByText('CSV'))
        await waitFor(() => expect(downloadFile).toHaveBeenCalledWith('/api/v1/reports/r1/export?format=csv&section=alerts', 'Monthly_alerts.csv'))
        fireEvent.click(screen.getByText('JSON'))
        await waitFor(() => expect(downloadFile).toHaveBeenLastCalledWith(expect.stringContaining('format=json'), 'Monthly.json'))
    })

    it('shows an error when the export fails', async () => {
        downloadFile.mockRejectedValue(new Error('Report not ready'))
        render(<ReportExportMenu reportId="r1" baseName="Monthly" />)
        fireEvent.click(screen.getByText('JSON'))
        expect((await screen.findByRole('alert')).textContent).toBe('Report not ready')
    })
})
