import { useState } from 'react'
import AppSelect from '@/components/AppSelect'
import { FileSpreadsheet, FileJson, FileText, Loader2 } from 'lucide-react'
import { downloadFile } from '@/lib/download'
import { Button } from '@/components/ui/button'

const SECTIONS = [
    { id: 'assets', label: 'Assets' },
    { id: 'alerts', label: 'Alerts' },
    { id: 'findings', label: 'Findings' },
    { id: 'categories', label: 'Categories' },
] as const

/**
 * Data exports for a generated report: Excel (every section as a sheet),
 * CSV (one section) and JSON (everything). Served by
 * GET /api/v1/reports/{id}/export.
 */
export default function ReportExportMenu({ reportId, baseName }: { reportId: string; baseName: string }) {
    const [section, setSection] = useState<string>('assets')
    const [busy, setBusy] = useState<string | null>(null)
    const [error, setError] = useState('')

    const run = async (format: 'xlsx' | 'csv' | 'json') => {
        setBusy(format)
        setError('')
        try {
            const qs = new URLSearchParams({ format, section })
            const suffix = format === 'csv' ? `_${section}` : ''
            await downloadFile(`/api/v1/reports/${reportId}/export?${qs}`, `${baseName}${suffix}.${format}`)
        } catch (e: any) {
            setError(e?.message || 'Export failed')
        } finally {
            setBusy(null)
        }
    }

    return (
        <div className="flex flex-wrap items-center gap-2" aria-label="Export report data">
            <Button type="button" variant="outline" disabled={!!busy} onClick={() => run('xlsx')}>
                {busy === 'xlsx' ? <Loader2 size={14} className="animate-spin" /> : <FileSpreadsheet size={14} />} Excel
            </Button>
            <AppSelect size="sm" aria-label="CSV section" value={section} onValueChange={setSection}
                options={SECTIONS.map((s) => ({ value: s.id, label: s.label }))} />
            <Button type="button" variant="outline" disabled={!!busy} onClick={() => run('csv')}>
                {busy === 'csv' ? <Loader2 size={14} className="animate-spin" /> : <FileText size={14} />} CSV
            </Button>
            <Button type="button" variant="outline" disabled={!!busy} onClick={() => run('json')}>
                {busy === 'json' ? <Loader2 size={14} className="animate-spin" /> : <FileJson size={14} />} JSON
            </Button>
            {error && <span role="alert" className="text-xs text-[#DC2626]">{error}</span>}
        </div>
    )
}
