import { apiFetchBlob } from '@/utils/api'

/** Hand a blob to the browser as a download. */
export function saveBlob(blob: Blob, filename: string): void {
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = filename
    document.body.appendChild(a)
    a.click()
    a.remove()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
}

/** Fetch an authenticated file and hand it to the browser as a download. */
export async function downloadFile(path: string, filename: string): Promise<void> {
    const blob = await apiFetchBlob(path)
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = filename
    document.body.appendChild(a)
    a.click()
    a.remove()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
}

/** Save a JSON value as a .json download. */
export function downloadJson(value: unknown, filename: string): void {
    const blob = new Blob([JSON.stringify(value, null, 2)], { type: 'application/json' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = filename
    document.body.appendChild(a)
    a.click()
    a.remove()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
}

/** Quote every cell so commas, quotes and newlines cannot break the file. */
export function toCsv(headers: string[], rows: unknown[][]): string {
    const cell = (v: unknown) => `"${(v == null ? '' : String(v)).replace(/"/g, '""')}"`
    return [headers, ...rows].map((row) => row.map(cell).join(',')).join('\r\n')
}

/** Save rows as a UTF-8 CSV download (with BOM so Excel reads it correctly). */
export function downloadCsv(headers: string[], rows: unknown[][], filename: string): void {
    saveBlob(new Blob(['\uFEFF', toCsv(headers, rows)], { type: 'text/csv;charset=utf-8' }), filename)
}

export interface TablePdfRequest {
    kind: 'analytics' | 'alerts' | 'audit'
    columns: string[]
    rows: (string | number | boolean | null)[][]
    summary?: { label: string; value: string | number }[]
    /** Client scope shown in the PDF header (platform admins only; tenants always see their own client). */
    scope?: string
    /** Human-readable filters shown in the PDF header. */
    filters?: string
}

/**
 * Page export as a branded PDF, rendered by report-service from the same
 * rows the page exports as CSV (POST /api/v1/reports/export/pdf).
 */
export async function downloadTablePdf(request: TablePdfRequest, filename: string): Promise<void> {
    const blob = await apiFetchBlob('/api/v1/reports/export/pdf', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(request),
    })
    saveBlob(blob, filename)
}
