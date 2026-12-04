import type { FC } from 'react'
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
    <div className={`flex flex-col items-start justify-center py-12 ${className}`}>
      <span className="mb-3 inline-block h-1.5 w-1.5 rounded-full bg-[#1C1917]" aria-hidden />
      <p className="font-serif text-[22px] leading-tight text-[#1C1917]">{title}</p>
      {message && message !== title && (
        <p className="mt-2 max-w-sm text-sm text-[#44403C]">{message}</p>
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
