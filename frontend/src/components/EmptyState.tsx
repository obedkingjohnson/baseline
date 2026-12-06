import type { FC, ReactNode } from 'react'
import { Inbox } from 'lucide-react'
import { Button } from '@/components/ui/button'

interface EmptyStateProps {
  icon?: string
  title: string
  message?: string
  action?: { label: string; onClick: () => void; icon?: ReactNode }
  className?: string
}

const EmptyState: FC<EmptyStateProps> = ({ title, message, action, className = '' }) => {
  return (
    <div className={`flex flex-col items-start justify-center py-16 px-1 text-left ${className}`}>
      <div className="mb-4 flex h-9 w-9 items-center justify-center rounded-[6px] border border-[#E6E1D6] text-[#57534E]">
        <Inbox size={16} aria-hidden />
      </div>
      <p className="text-[22px] font-normal leading-tight tracking-tight text-[#171717] text-balance">{title}</p>
      {message && message !== title && (
        <p className="mt-2 max-w-md text-[14px] leading-6 text-[#44403C]">{message}</p>
      )}
      {action && (
        <Button onClick={action.onClick} className="mt-3">
          {action.icon}
          {action.label}
        </Button>
      )}
    </div>
  )
}

export default EmptyState
