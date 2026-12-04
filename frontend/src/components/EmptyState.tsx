import type { FC } from 'react'
import { Inbox } from 'lucide-react'
import { Button } from '@/components/ui/button'

interface EmptyStateProps {
  icon: string
  title: string
  message?: string
  action?: { label: string; onClick: () => void }
  className?: string
}

const EmptyState: FC<EmptyStateProps> = ({ title, message, action, className = '' }) => {
  return (
    <div className={`flex flex-col items-center justify-center py-10 px-4 ${className}`}>
      <Inbox size={16} className="mb-2 text-[#94A3B8]" aria-hidden />
      <p className="text-[13px] font-medium text-[#1E293B] text-center">{title}</p>
      {message && message !== title && (
        <p className="mt-1 text-[13px] text-[#64748B] text-center">{message}</p>
      )}
      {action && (
        <Button onClick={action.onClick} className="mt-3">
          {action.label}
        </Button>
      )}
    </div>
  )
}

export default EmptyState
