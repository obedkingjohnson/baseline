import type { ButtonHTMLAttributes } from 'react'
import { X } from 'lucide-react'
import { cn } from '@/lib/utils'

/**
 * The close control from the Clients "Add New Client" modal:
 * a small square, app radius, thin X, warm-grey hover.
 * Keyboard focus uses the same stone ring as native checkboxes.
 * Mouse focus does not draw a ring.
 */
export function OverlayCloseButton({
  className,
  type = 'button',
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement>) {
  return (
    <button
      type={type}
      aria-label="Close"
      className={cn(
        'inline-flex shrink-0 items-center justify-center p-1.5 rounded-md text-[#6B6560] hover:bg-[#EFEBE4] outline-none transition-colors focus-visible:ring-[3px] focus-visible:ring-[rgba(23,23,23,0.16)]',
        className,
      )}
      {...props}
    >
      <X size={18} strokeWidth={1.5} />
    </button>
  )
}
