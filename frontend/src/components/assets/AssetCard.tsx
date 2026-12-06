import type { FC, ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { Eye, Monitor, Pencil, Trash2 } from 'lucide-react'

export interface AssetCardProps {
  hostname: string
  href: string
  status: string
  score: number | null
  grade: string
  lastSample: string
  machineId?: string
  osVersion?: string
  systemType?: string
  clientName?: string
  businessUnit?: string
  systemGroup?: string
  onView?: () => void
  onEdit?: () => void
  onDelete?: () => void
}

function statusLabel(status: string): string {
  const key = status.trim().toLowerCase().replace(/[\s-]+/g, '_')
  if (key === 'online' || key === 'healthy' || key === 'pass') return 'Online'
  if (key === 'offline') return 'Offline'
  if (key === 'maintenance' || key === 'acknowledged') return 'Acknowledged'
  if (key === 'warning' || key === 'moderate') return 'Warning'
  if (key === 'critical' || key === 'failed') return 'Critical'
  if (!key) return 'Unknown'
  return key.charAt(0).toUpperCase() + key.slice(1)
}

const Meta: FC<{ label: string; value: string }> = ({ label, value }) => (
  <p className="text-[13px] leading-5 text-[#1C1917]">
    <span className="text-[#57534E]">{label}: </span>
    {value}
  </p>
)

const Action: FC<{ label: string; onClick: () => void; children: ReactNode; tone?: 'danger' }> = ({ label, onClick, children, tone }) => (
  <button
    type="button"
    aria-label={label}
    title={label}
    onClick={(event) => { event.stopPropagation(); onClick() }}
    className={`p-1.5 ${tone === 'danger' ? 'text-[#57534E] hover:text-[#B91C1C]' : 'text-[#57534E] hover:text-[#171717]'}`}
  >
    {children}
  </button>
)

const AssetCard: FC<AssetCardProps> = ({
  hostname, href, status, score, grade, lastSample,
  machineId, osVersion, systemType, clientName, businessUnit, systemGroup,
  onView, onEdit, onDelete,
}) => (
  <article className="flex h-full flex-col rounded-lg border border-[#E7E3DC] bg-white p-4">
    <div className="flex items-start justify-between gap-3">
      <Monitor size={16} className="mt-0.5 text-[#57534E]" aria-hidden />
      <p className="text-right text-[13px] leading-5 text-[#1C1917]">
        <span className="block text-[12px] text-[#57534E]">Status</span>
        {statusLabel(status)}
      </p>
    </div>

    <h3 className="mt-3 truncate text-[15px] font-medium text-[#1C1917]">
      <Link to={href} className="hover:underline" title={hostname}>{hostname}</Link>
    </h3>
    {clientName && <p className="mt-0.5 truncate text-[13px] text-[#44403C]">{clientName}</p>}

    <div className="mt-4">
      <p className="text-[12px] text-[#57534E]">Score</p>
      <p className="mt-0.5 text-[15px] leading-5 text-[#1C1917]">
        {score !== null && <span className="tabular-nums">{score}</span>}
        {score !== null && <span className="mx-1.5 text-[#A8A29E]">·</span>}
        <span>{grade}</span>
      </p>
    </div>

    <div className="mt-3 space-y-1">
      <Meta label="Last sample" value={lastSample} />
      {machineId && <Meta label="Machine ID" value={machineId} />}
      {systemType && <Meta label="System" value={systemType} />}
      {osVersion && <Meta label="OS" value={osVersion} />}
      {businessUnit && <Meta label="Business unit" value={businessUnit} />}
      {systemGroup && <Meta label="System group" value={systemGroup} />}
    </div>

    <div className="mt-auto flex items-center gap-1 pt-4">
      {onView && <Action label={`View ${hostname}`} onClick={onView}><Eye size={15} /></Action>}
      {onEdit && <Action label={`Edit ${hostname}`} onClick={onEdit}><Pencil size={15} /></Action>}
      {onDelete && <Action label={`Delete ${hostname}`} onClick={onDelete} tone="danger"><Trash2 size={15} /></Action>}
    </div>
  </article>
)

export default AssetCard
