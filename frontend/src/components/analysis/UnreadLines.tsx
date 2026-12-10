import type { FC } from 'react'
import { ChevronRight } from 'lucide-react'

export interface UnreadBlock {
    start: number
    end: number
    count: number
    text: string
    command?: string | null
    reason?: string | null
    truncated?: boolean
}

export interface UnreadSummary {
    total_lines: number
    unread_lines: number
    blocks: UnreadBlock[]
}

const number = (value: number) => Number(value || 0).toLocaleString('en-GB')

export function unreadHeadline(summary: UnreadSummary): string {
    return `${number(summary.unread_lines)} of ${number(summary.total_lines)} lines not read`
}

export function blockTitle(block: UnreadBlock): string {
    const range = block.start === block.end ? `Line ${number(block.start)}` : `Lines ${number(block.start)} to ${number(block.end)}`
    return `${range} (${number(block.count)} ${block.count === 1 ? 'line' : 'lines'})`
}

/** Raw lines that did not feed any graded check, shown after Raw Command Output. */
const UnreadLines: FC<{ summary: UnreadSummary }> = ({ summary }) => {
    const blocks = summary.blocks || []
    return (
        <div>
            <h2 className="text-h2 text-[#1C1917] mb-1">Unread Lines</h2>
            <p className="text-sm text-[#57534E] mb-3">
                {unreadHeadline(summary)}. These lines did not feed any graded check.
            </p>
            <div className="sh-card p-5 space-y-2">
                {blocks.length === 0 && (
                    <p className="text-sm text-[#57534E]">Every line in this file was read.</p>
                )}
                {blocks.map((block) => (
                    <details key={`${block.start}-${block.end}`} className="group">
                        <summary className="cursor-pointer text-sm text-[#171717] hover:underline font-medium list-none flex items-center gap-1">
                            <ChevronRight size={14} className="group-open:rotate-90 transition-transform" />
                            <span>{blockTitle(block)}</span>
                            {block.command && <span className="text-caption text-[#57534E] font-normal truncate">{block.command}</span>}
                        </summary>
                        {block.reason && <p className="mt-1 ml-5 text-caption text-[#57534E]">{block.reason}</p>}
                        <pre className="mt-2 text-xs text-[#1C1917] bg-[#EFEBE4] rounded-md p-3 max-h-64 overflow-auto whitespace-pre-wrap">{block.text}</pre>
                        {block.truncated && <p className="mt-1 ml-5 text-caption text-[#6B6560]">Shortened. The full block is in Raw Command Output.</p>}
                    </details>
                ))}
            </div>
        </div>
    )
}

export default UnreadLines
