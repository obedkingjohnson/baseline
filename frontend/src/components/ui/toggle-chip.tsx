import type { FC, ReactNode } from 'react'
import { cn } from '@/lib/utils'

interface ToggleChipProps {
  pressed: boolean
  onPressedChange: (pressed: boolean) => void
  children: ReactNode
  className?: string
  size?: 'sm' | 'md'
}

/**
 * Borderless grade and option chips. Selected keeps the soft green fill.
 * Unselected uses a light neutral fill so the control still reads as a toggle.
 */
const ToggleChip: FC<ToggleChipProps> = ({ pressed, onPressedChange, children, className, size = 'sm' }) => (
  <button
    type="button"
    aria-pressed={pressed}
    onClick={() => onPressedChange(!pressed)}
    className={cn(
      'inline-flex items-center justify-center rounded-md border-0 font-medium text-[#57534E]',
      'focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#171717]',
      size === 'md' ? 'px-3 py-2 text-sm' : 'px-2 py-1 text-xs',
      pressed ? 'bg-[#ECFDF5] text-[#047857]' : 'bg-[#EFEBE4] text-[#57534E]',
      className,
    )}
  >
    {children}
  </button>
)

export default ToggleChip
