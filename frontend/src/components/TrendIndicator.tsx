import type { FC } from 'react'
import { TrendingUp, TrendingDown, Minus } from 'lucide-react'

interface TrendIndicatorProps {
  value: number
  suffix?: string
  className?: string
}

const TrendIndicator: FC<TrendIndicatorProps> = ({ value, suffix = '%', className = '' }) => {
  if (value === 0) {
    return (
      <span className={`inline-flex items-center gap-1 text-[#57534E] text-sm ${className}`}>
        <Minus size={14} />
        <span>0{suffix}</span>
      </span>
    )
  }

  const isPositive = value > 0
  const Icon = isPositive ? TrendingUp : TrendingDown
  const colorClass = isPositive ? 'text-[#10B981]' : 'text-[#EF4444]'

  return (
    <span className={`inline-flex items-center gap-1 ${colorClass} text-sm font-medium ${className}`}>
      <Icon size={14} />
      <span>{isPositive ? '+' : ''}{value}{suffix}</span>
    </span>
  )
}

export default TrendIndicator
