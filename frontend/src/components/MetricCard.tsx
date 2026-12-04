import type { FC } from 'react'
import type { LucideIcon } from 'lucide-react'
import { Card } from '@/components/ui/Card'
import TrendIndicator from './TrendIndicator'

interface MetricCardProps {
  label: string
  value: string | number
  trend?: number
  trendSuffix?: string
  icon: LucideIcon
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
  icon: _Icon,
  iconBgColor: _iconBgColor = 'bg-[#CCFBF1]',
  iconColor: _iconColor = '#0D9488',
  className = '',
  hint,
}) => {
  return (
    <Card className={`flex h-full flex-col p-4 ${className}`}>
      <div className="flex items-start justify-between gap-2">
        <div className="text-[13px] text-[#64748B]">{label}</div>
        {trend !== undefined && (
          <TrendIndicator value={trend} suffix={trendSuffix} />
        )}
      </div>
      <div className="mt-1 text-[22px] font-semibold tabular-nums text-[#1E293B]">{value}</div>
      {hint && <p className="text-[12px] text-[#64748B] mt-1">{hint}</p>}
    </Card>
  )
}

export default MetricCard
