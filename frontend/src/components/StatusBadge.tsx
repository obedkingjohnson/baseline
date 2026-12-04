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
    bg: 'bg-[#F1F5F9]',
    text: 'text-[#64748B]',
    border: 'border-[#E2E8F0]',
    label: 'Not assessed',
  },
  notassessed: {
    bg: 'bg-[#F1F5F9]',
    text: 'text-[#64748B]',
    border: 'border-[#E2E8F0]',
    label: 'Not assessed',
  },
  unknown: {
    bg: 'bg-[#F1F5F9]',
    text: 'text-[#64748B]',
    border: 'border-[#E2E8F0]',
    label: 'Not assessed',
  },
  maintenance: {
    bg: 'bg-[#F1F5F9]',
    text: 'text-[#64748B]',
    border: 'border-[#E2E8F0]',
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
    bg: 'bg-[#F3E8FF]',
    text: 'text-[#7E22CE]',
    border: 'border-[#D8B4FE]',
    label: 'Escalated',
  },
  superseded: {
    bg: 'bg-[#F1F5F9]',
    text: 'text-[#475569]',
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
