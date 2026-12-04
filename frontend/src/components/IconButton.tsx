import type { ButtonHTMLAttributes, ReactNode } from 'react'
import { cn } from '@/lib/utils'

/** Square icon action shared by every page. Hover turns the glyph to ink, not the accent. */
export function IconButton({ className, children, ...props }: ButtonHTMLAttributes<HTMLButtonElement> & { children: ReactNode }) {
  return (
    <button
      type="button"
      className={cn(
        'inline-flex h-8 w-8 items-center justify-center rounded-[8px] border border-border bg-background text-[#57534E] hover:text-[#171717] hover:bg-[#F5F5F4]',
        className,
      )}
      {...props}
    >
      {children}
    </button>
  )
}
