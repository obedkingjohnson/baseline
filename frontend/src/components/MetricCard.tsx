import type { FC } from 'react'
import type { LucideIcon } from 'lucide-react'
import TrendIndicator from './TrendIndicator'

interface MetricCardProps {
  label: string
  value: string | number
  trend?: number
  trendSuffix?: string
  icon?: LucideIcon
  iconBgColor?: string
  iconColor?: string
  className?: string
  hint?: string
}

const MetricCard: FC<MetricCardProps> = ({
  label,
  value,
  trend,
  trendSuffix,
  className = '',
  hint,
}) => {
  return (
    <div className={`flex h-full min-h-[128px] flex-col border-t border-[#E7E5E4] pt-4 ${className}`}>
      <div className="flex items-start justify-between gap-2">
        <div className="text-sm text-[#44403C]">{label}</div>
        {trend !== undefined && (
          <TrendIndicator value={trend} suffix={trendSuffix} />
        )}
      </div>
      <div className="mt-3 text-[32px] font-semibold leading-none tracking-tight tabular-nums text-[#171717]">{value}</div>
      {hint && <p className="mt-auto pt-3 text-sm text-[#44403C]">{hint}</p>}
    </div>
  )
}

export default MetricCard
