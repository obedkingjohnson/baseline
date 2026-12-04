import type { FC } from 'react'
import { Badge } from '@/components/ui/Badge'
import { cn } from '@/lib/utils'
type Severity = 'critical' | 'high' | 'warning' | 'medium' | 'low' | 'info' | 'informational' | 'passed' | 'healthy'

interface StatusBadgeProps {
  severity: Severity | string
  size?: 'sm' | 'lg'
  className?: string
}

const severityConfig: Record<string, { bg: string; text: string; border: string; label: string }> = {
  high: {
    bg: 'bg-[#FEF3C7]',
    text: 'text-[#92400E]',
    border: 'border-[#FDE68A]',
    label: 'Moderate',
  },
  failed: {
    bg: 'bg-[#FEF2F2]',
    text: 'text-[#B91C1C]',
    border: 'border-[#FECACA]',
    label: 'Critical',
  },
  not_assessed: {
    bg: 'bg-[#EFEBE4]',
    text: 'text-[#57534E]',
    border: 'border-[#E7E3DC]',
    label: 'Not assessed',
  },
  notassessed: {
    bg: 'bg-[#EFEBE4]',
    text: 'text-[#57534E]',
    border: 'border-[#E7E3DC]',
    label: 'Not assessed',
  },
  unknown: {
    bg: 'bg-[#EFEBE4]',
    text: 'text-[#57534E]',
    border: 'border-[#E7E3DC]',
    label: 'Not assessed',
  },
  maintenance: {
    bg: 'bg-[#EFEBE4]',
    text: 'text-[#57534E]',
    border: 'border-[#E7E3DC]',
    label: 'Maintenance',
  },
  critical: {
    bg: 'bg-[#FEF2F2]',
    text: 'text-[#B91C1C]',
    border: 'border-[#FECACA]',
    label: 'Critical',
  },
  warning: {
    bg: 'bg-[#FEF3C7]',
    text: 'text-[#92400E]',
    border: 'border-[#FDE68A]',
    label: 'Moderate',
  },
  passed: {
    bg: 'bg-[#ECFDF5]',
    text: 'text-[#047857]',
    border: 'border-[#A7F3D0]',
    label: 'Passed',
  },
  success: {
    bg: 'bg-[#ECFDF5]',
    text: 'text-[#047857]',
    border: 'border-[#A7F3D0]',
    label: 'Pass',
  },
  info: {
    bg: 'bg-[#EFF6FF]',
    text: 'text-[#1D4ED8]',
    border: 'border-[#BFDBFE]',
    label: 'Informational',
  },
  information: {
    bg: 'bg-[#EFF6FF]',
    text: 'text-[#1D4ED8]',
    border: 'border-[#BFDBFE]',
    label: 'Informational',
  },
  informational: {
    bg: 'bg-[#EFF6FF]',
    text: 'text-[#1D4ED8]',
    border: 'border-[#BFDBFE]',
    label: 'Informational',
  },
  open: {
    bg: 'bg-[#FEF2F2]',
    text: 'text-[#B91C1C]',
    border: 'border-[#FECACA]',
    label: 'Open',
  },
  acknowledged: {
    bg: 'bg-[#FEF3C7]',
    text: 'text-[#B45309]',
    border: 'border-[#FDE68A]',
    label: 'Acknowledged',
  },
  resolved: {
    bg: 'bg-[#ECFDF5]',
    text: 'text-[#047857]',
    border: 'border-[#A7F3D0]',
    label: 'Resolved',
  },
  escalated: {
    bg: 'bg-[#E4EAF1]',
    text: 'text-[#3D5278]',
    border: 'border-[#D3DCE6]',
    label: 'Escalated',
  },
  superseded: {
    bg: 'bg-[#EFEBE4]',
    text: 'text-[#44403C]',
    border: 'border-[#CBD5E1]',
    label: 'Superseded',
  },
  offline: {
    bg: 'bg-[#F3F4F6]',
    text: 'text-[#6B7280]',
    border: 'border-[#D1D5DB]',
    label: 'Offline',
  },
  healthy: {
    bg: 'bg-[#ECFDF5]',
    text: 'text-[#047857]',
    border: 'border-[#A7F3D0]',
    label: 'Pass',
  },
  online: {
    bg: 'bg-[#ECFDF5]',
    text: 'text-[#047857]',
    border: 'border-[#A7F3D0]',
    label: 'Pass',
  },
  pass: {
    bg: 'bg-[#ECFDF5]',
    text: 'text-[#047857]',
    border: 'border-[#A7F3D0]',
    label: 'Pass',
  },
  low: {
    bg: 'bg-[#EFF6FF]',
    text: 'text-[#1D4ED8]',
    border: 'border-[#BFDBFE]',
    label: 'Low',
  },
  moderate: {
    bg: 'bg-[#FEF3C7]',
    text: 'text-[#92400E]',
    border: 'border-[#FDE68A]',
    label: 'Moderate',
  },
  active: {
    bg: 'bg-[#ECFDF5]',
    text: 'text-[#047857]',
    border: 'border-[#A7F3D0]',
    label: 'Active',
  },
  inactive: {
    bg: 'bg-[#F3F4F6]',
    text: 'text-[#6B7280]',
    border: 'border-[#D1D5DB]',
    label: 'Inactive',
  },
  pending: {
    bg: 'bg-[#FEF3C7]',
    text: 'text-[#B45309]',
    border: 'border-[#FDE68A]',
    label: 'Pending',
  },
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
