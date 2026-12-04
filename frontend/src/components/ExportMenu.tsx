import { useState } from 'react'
import { ChevronDown, Download, FileSpreadsheet, FileText, Loader2 } from 'lucide-react'
import { Button } from '@/components/ui/button'
import {
    DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'

export type ExportFormat = 'csv' | 'pdf'

interface ExportMenuProps {
    /** Button text, e.g. "Export analytics". */
    label: string
    /** Runs the chosen export. A thrown error is passed to onError. */
    onExport: (format: ExportFormat) => void | Promise<void>
    onError?: (message: string) => void
    disabled?: boolean
    /** Tooltip, e.g. why the button is disabled. */
    title?: string
    /** Secondary everywhere; primary where the page's main action sits (Users page layout). */
    variant?: 'secondary' | 'primary'
}

const OPTIONS: { format: ExportFormat; label: string; icon: typeof FileText }[] = [
    { format: 'csv', label: 'CSV', icon: FileSpreadsheet },
    { format: 'pdf', label: 'PDF', icon: FileText },
]

/**
 * The one export control used by every page: a button with a download icon
 * that opens a menu the same width as the button, offering CSV or PDF.
 */
export default function ExportMenu({ label, onExport, onError, disabled, title, variant = 'secondary' }: ExportMenuProps) {
    const [busy, setBusy] = useState(false)

    const run = async (format: ExportFormat) => {
        setBusy(true)
        try {
            await onExport(format)
        } catch (e: any) {
            onError?.(e?.message || 'Export failed')
        } finally {
            setBusy(false)
        }
    }

    return (
        <DropdownMenu modal={false}>
            <DropdownMenuTrigger asChild disabled={disabled || busy}>
                <Button type="button" title={title} aria-busy={busy}
                        variant={variant === 'primary' ? 'default' : 'outline'}
                        disabled={disabled || busy}>
                    {busy ? <Loader2 size={16} className="animate-spin" /> : <Download size={16} />}
                    {label}
                    <ChevronDown size={14} className="opacity-60" />
                </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="start" sideOffset={4}
                                 className="w-[var(--radix-dropdown-menu-trigger-width)] min-w-0 bg-white border border-[#E2E8F0] rounded-lg p-1 shadow-none">
                {OPTIONS.map(({ format, label: optionLabel, icon: Icon }) => (
                    <DropdownMenuItem key={format} onSelect={() => { void run(format) }}
                                      className="cursor-pointer text-sm text-[#1E293B] rounded-md px-2.5 py-2 outline-none focus:outline-none focus:bg-[#F1F5F9] focus:text-[#1E293B]">
                        <Icon size={14} className="text-[#64748B]" />
                        {optionLabel}
                    </DropdownMenuItem>
                ))}
            </DropdownMenuContent>
        </DropdownMenu>
    )
}
