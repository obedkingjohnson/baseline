import type { FC } from 'react'
import { Badge } from '@/components/ui/Badge'
import { cn } from '@/lib/utils'
type Severity = 'critical' | 'high' | 'warning' | 'medium' | 'low' | 'info' | 'informational' | 'passed' | 'healthy'

interface StatusBadgeProps {
  severity: Severity | string
  size?: 'sm' | 'lg'
  className?: string
}

const MUTED = {
  critical: { bg: 'bg-[#F3E4E1]', text: 'text-[#7A534E]', border: 'border-[#E7D4D0]' },
  moderate: { bg: 'bg-[#F4EBD7]', text: 'text-[#7A6848]', border: 'border-[#E6D7BE]' },
  low: { bg: 'bg-[#E4EAF1]', text: 'text-[#3D5278]', border: 'border-[#D3DCE6]' },
  pass: { bg: 'bg-[#E3F0E6]', text: 'text-[#1F6B45]', border: 'border-[#D3E4D8]' },
  ink: { bg: 'bg-[#F6F4EF]', text: 'text-[#44403C]', border: 'border-[#E6E1D6]' },
  slate: { bg: 'bg-[#E4EAF1]', text: 'text-[#3D5278]', border: 'border-[#D3DCE6]' },
  stone: { bg: 'bg-[#EFEBE4]', text: 'text-[#57534E]', border: 'border-[#E7E3DC]' },
}

const severityConfig: Record<string, { bg: string; text: string; border: string; label: string }> = {
  high: { ...MUTED.moderate, label: 'Moderate' },
  failed: { ...MUTED.critical, label: 'Critical' },
  not_assessed: { ...MUTED.stone, label: 'Not assessed' },
  notassessed: { ...MUTED.stone, label: 'Not assessed' },
  unknown: { ...MUTED.stone, label: 'Not assessed' },
  maintenance: { ...MUTED.stone, label: 'Maintenance' },
  critical: { ...MUTED.critical, label: 'Critical' },
  warning: { ...MUTED.moderate, label: 'Moderate' },
  passed: { ...MUTED.pass, label: 'Passed' },
  success: { ...MUTED.pass, label: 'Pass' },
  info: { ...MUTED.ink, label: 'Informational' },
  information: { ...MUTED.ink, label: 'Informational' },
  informational: { ...MUTED.ink, label: 'Informational' },
  open: { ...MUTED.ink, label: 'Open' },
  acknowledged: { ...MUTED.ink, label: 'Acknowledged' },
  resolved: { ...MUTED.ink, label: 'Resolved' },
  escalated: { ...MUTED.slate, label: 'Escalated' },
  superseded: { ...MUTED.stone, label: 'Superseded' },
  offline: { ...MUTED.stone, label: 'Offline' },
  healthy: { ...MUTED.pass, label: 'Pass' },
  online: { ...MUTED.pass, label: 'Pass' },
  pass: { ...MUTED.pass, label: 'Pass' },
  low: { ...MUTED.low, label: 'Low' },
  moderate: { ...MUTED.moderate, label: 'Moderate' },
  active: { ...MUTED.pass, label: 'Active' },
  inactive: { ...MUTED.stone, label: 'Inactive' },
  pending: { ...MUTED.ink, label: 'Pending' },
}

const StatusBadge: FC<StatusBadgeProps> = ({ severity, size = 'sm', className = '' }) => {
  const key = String(severity || '').toLowerCase().replace(/[\s-]+/g, '_')
  const config = severityConfig[key] || severityConfig[key.replace(/_/g, '')] || severityConfig.info
  const sizeClasses = size === 'lg'
    ? 'px-3 py-1 text-[13px]'
    : 'px-2 py-0.5 text-xs'

  return (
    <Badge
      variant="outline"
      className={cn('font-medium', sizeClasses, config.bg, config.text, config.border, className)}
    >
      {config.label}
    </Badge>
  )
}

export default StatusBadge
