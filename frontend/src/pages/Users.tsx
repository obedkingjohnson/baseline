import { apiFetch } from '@/utils/api'
import { useAuth } from '@/contexts/AuthContext'
import CustomRolesPanel from '@/components/CustomRolesPanel'
import UserConsentsModal from '@/components/UserConsentsModal'
import type { CustomRole } from '@/components/CustomRolesPanel'
import { downloadJson } from '@/lib/download'
import { useState, useMemo, useEffect, useCallback } from 'react'
import type { FC, ReactNode } from 'react'
import { motion, AnimatePresence } from 'framer-motion'
import {
  Users, UserCheck, Shield, UserPlus, Search,
  Pencil, KeyRound, Eye, X, Check,
  ChevronDown, Mail, Building2, Lock, Trash2,
  Loader2, Power, AlertCircle, Copy, ShieldOff, Download, UserX, FileCheck,
} from 'lucide-react'
import PageHeader from '@/components/PageHeader'
import AppSelect from '@/components/AppSelect'
import ClearFiltersLink from '@/components/ClearFiltersLink'
import RowActionsMenu from '@/components/RowActionsMenu'
import DataTable from '@/components/DataTable'
import type { Column } from '@/components/DataTable'
import { Button } from '@/components/ui/button'
import { Avatar, AvatarFallback } from '@/components/ui/avatar'
import { OverlayCloseButton } from '@/components/OverlayCloseButton'
import { Input } from '@/components/ui/input'




function timeAgo(ts: string | null | undefined): string {
  if (!ts) return 'Never'
  try {
    const diff = Date.now() - new Date(ts).getTime()
    const mins = Math.floor(diff / 60000)
    if (mins < 1) return 'just now'
    if (mins < 60) return `${mins}m ago`
    const hrs = Math.floor(mins / 60)
    if (hrs < 24) return `${hrs}h ago`
    return `${Math.floor(hrs / 24)}d ago`
  } catch { return '-' }
}

// ─── Types ───────────────────────────────────────────────────────

interface PlatformUser {
  id: string
  email: string
  full_name: string | null
  phone: string | null
  job_title: string | null
  role: string
  client_id: string | null
  mfa_enabled: boolean
  is_active: boolean
  last_login: string | null
  created_at: string
  updated_at: string
  custom_role_id?: string | null
  must_change_password?: boolean
}

interface Client {
  id: string
  name: string
}

// ─── Role mapping ─────────────────────────────────────────────────

const ROLE_DISPLAY: Record<string, string> = {
  PLATFORM_ADMIN: 'Platform Admin',
  CLIENT_ADMIN: 'Client Admin',
  OPERATOR: 'Operator',
  READ_ONLY: 'Read-Only Viewer',
  AUDITOR: 'Auditor',
}

const ROLE_BADGE_STYLES: Record<string, { bg: string; text: string }> = {
  PLATFORM_ADMIN: { bg: 'bg-[#FEF2F2]', text: 'text-[#B91C1C]' },
  CLIENT_ADMIN: { bg: 'bg-[#FEF3C7]', text: 'text-[#B45309]' },
  OPERATOR: { bg: 'bg-[#EFF6FF]', text: 'text-[#1D4ED8]' },
  READ_ONLY: { bg: 'bg-[#EFEBE4]', text: 'text-[#57534E]' },
  AUDITOR: { bg: 'bg-[#F3E8FF]', text: 'text-[#7C3AED]' },
}

const PREDEFINED_ROLES = [
  { value: 'PLATFORM_ADMIN', label: 'Platform Administrator', desc: 'Full access to all features and settings' },
  { value: 'CLIENT_ADMIN', label: 'Client Administrator', desc: 'Manage assigned clients, users, and systems' },
  { value: 'OPERATOR', label: 'Operator', desc: 'Execute health checks, manage scripts and alerts' },
  { value: 'READ_ONLY', label: 'Read-Only Viewer', desc: 'View dashboards, reports, and analytics' },
  { value: 'AUDITOR', label: 'Auditor', desc: 'Access audit logs, compliance reports, and read-only data' },
]

const FEATURES = [
  { name: 'Dashboard', perms: ['View'] },
  { name: 'Health Analytics', perms: ['View'] },
  { name: 'Alerts', perms: ['View', 'Acknowledge', 'Manage'] },
  { name: 'Scripts', perms: ['View', 'Upload', 'Edit', 'Delete'] },
  { name: 'File Upload', perms: ['View', 'Upload', 'Delete'] },
  { name: 'Clients', perms: ['View', 'Create', 'Edit', 'Delete'] },
  { name: 'Assets', perms: ['View', 'Create', 'Edit', 'Delete'] },
  { name: 'Users', perms: ['View', 'Create', 'Edit', 'Delete'] },
  { name: 'Reports', perms: ['View', 'Create', 'Export', 'Schedule'] },
  { name: 'Audit Logs', perms: ['View', 'Export'] },
  { name: 'Settings', perms: ['View Profile', 'Manage Org', 'Configure Thresholds', 'Manage Integrations'] },
  { name: 'Live', perms: ['View'] },
  { name: 'Dashboards', perms: ['View', 'Edit'] },
  { name: 'Integrations', perms: ['View', 'Manage'] },
  { name: 'Intelligence', perms: ['View'] },
]

const ROLE_PERMISSIONS: Record<string, Record<string, string[]>> = {
  PLATFORM_ADMIN: {
    'Dashboard': ['View'], 'Health Analytics': ['View'],
    'Alerts': ['View', 'Acknowledge', 'Manage'],
    'Scripts': ['View', 'Upload', 'Edit', 'Delete'],
    'File Upload': ['View', 'Upload', 'Delete'],
    'Clients': ['View', 'Create', 'Edit', 'Delete'],
    'Assets': ['View', 'Create', 'Edit', 'Delete'],
    'Users': ['View', 'Create', 'Edit', 'Delete'],
    'Reports': ['View', 'Create', 'Export', 'Schedule'],
    'Audit Logs': ['View', 'Export'],
    'Settings': ['View Profile', 'Manage Org', 'Configure Thresholds', 'Manage Integrations'],
    'Live': ['View'], 'Dashboards': ['View', 'Edit'], 'Integrations': ['View', 'Manage'], 'Intelligence': ['View'],
  },
  CLIENT_ADMIN: {
    'Dashboard': ['View'], 'Health Analytics': ['View'],
    'Alerts': ['View', 'Acknowledge', 'Manage'],
    'Scripts': ['View', 'Upload', 'Edit'],
    'File Upload': ['View', 'Upload'],
    'Clients': ['View', 'Edit'], 'Assets': ['View', 'Create', 'Edit'],
    'Users': ['View', 'Create', 'Edit'], 'Reports': ['View', 'Create', 'Export'],
    'Audit Logs': ['View'], 'Settings': ['View Profile', 'Manage Org', 'Configure Thresholds'],
    'Live': ['View'], 'Dashboards': ['View', 'Edit'], 'Integrations': ['View', 'Manage'], 'Intelligence': ['View'],
  },
  OPERATOR: {
    'Dashboard': ['View'], 'Health Analytics': ['View'],
    'Alerts': ['View', 'Acknowledge'], 'Scripts': ['View', 'Upload', 'Edit'],
    'File Upload': ['View', 'Upload'], 'Clients': ['View'],
    'Assets': ['View', 'Edit'], 'Users': ['View'],
    'Reports': ['View', 'Create'], 'Audit Logs': [], 'Settings': ['View Profile'],
    'Live': ['View'], 'Dashboards': ['View', 'Edit'], 'Integrations': ['View', 'Manage'], 'Intelligence': ['View'],
  },
  READ_ONLY: {
    'Dashboard': ['View'], 'Health Analytics': ['View'],
    'Alerts': ['View'], 'Scripts': ['View'], 'File Upload': ['View'],
    'Clients': ['View'], 'Assets': ['View'], 'Users': ['View'],
    'Reports': ['View'], 'Audit Logs': [], 'Settings': ['View Profile'],
    'Live': ['View'], 'Dashboards': ['View'], 'Integrations': ['View'], 'Intelligence': ['View'],
  },
  AUDITOR: {
    'Dashboard': ['View'], 'Health Analytics': ['View'],
    'Alerts': ['View'], 'Scripts': ['View'], 'File Upload': ['View'],
    'Clients': ['View'], 'Assets': ['View'], 'Users': ['View'],
    'Reports': ['View', 'Export'], 'Audit Logs': ['View', 'Export'],
    'Settings': ['View Profile'],
    'Live': ['View'], 'Dashboards': ['View'], 'Integrations': ['View'], 'Intelligence': ['View'],
  },
}

// ─── Toast ────────────────────────────────────────────────────────

const Toast: FC<{ message: string; type?: 'success' | 'error'; onClose: () => void }> = ({ message, type = 'success', onClose }) => (
    <motion.div initial={{ x: 100, opacity: 0 }} animate={{ x: 0, opacity: 1 }} exit={{ x: 100, opacity: 0 }}
                className={`fixed top-4 right-4 z-[8000] px-4 py-3 rounded-lg shadow-lg flex items-center gap-2 ${type === 'success' ? 'bg-[#ECFDF5] text-[#047857]' : 'bg-[#FEF2F2] text-[#B91C1C]'}`}>
      {type === 'success' ? <Check size={16} /> : <AlertCircle size={16} />}
      <span className="text-sm font-medium">{message}</span>
      <button onClick={onClose} className="ml-2 hover:opacity-70"><X size={14} /></button>
    </motion.div>
)

// ─── Modal Wrapper ────────────────────────────────────────────────

const Modal: FC<{ open: boolean; onClose: () => void; title: string; children: ReactNode; maxWidth?: string }> = ({ open, onClose, title, children, maxWidth = '560px' }) => {
  if (!open) return null
  return (
      <div className="fixed z-[510] flex items-center justify-center p-4" style={{ top: 0, left: 0, right: 0, bottom: 0 }}>
        <div className="fixed bg-black/50 " style={{ top: 0, left: 0, right: 0, bottom: 0 }} onClick={onClose} />
        <motion.div initial={{ scale: 0.95, opacity: 0 }} animate={{ scale: 1, opacity: 1 }} transition={{ duration: 0.2 }}
                    style={{ maxWidth, width: '100%' }}
                    className="relative bg-white rounded-card shadow-modal overflow-hidden max-h-[85vh] flex flex-col z-10">
          <div className="flex items-center justify-between px-6 py-4 border-b border-[#EFEBE4]">
            <h2 className="text-h2 text-[#1C1917]">{title}</h2>
            <OverlayCloseButton onClick={onClose} />
          </div>
          <div className="overflow-y-auto flex-1 p-6">{children}</div>
        </motion.div>
      </div>
  )
}

// ─── Confirm Modal ────────────────────────────────────────────────

const ConfirmModal: FC<{
  open: boolean; title: string; message: string; confirmLabel: string
  confirmClass?: string; icon?: ReactNode
  onConfirm: () => void; onCancel: () => void; loading?: boolean
}> = ({ open, title, message, confirmLabel, confirmClass, icon, onConfirm, onCancel, loading }) => {
  if (!open) return null
  return (
      <div className="fixed z-[520] flex items-center justify-center p-4" style={{ top: 0, left: 0, right: 0, bottom: 0 }}>
        <div className="fixed bg-black/50 " style={{ top: 0, left: 0, right: 0, bottom: 0 }} onClick={onCancel} />
        <motion.div initial={{ scale: 0.95, opacity: 0 }} animate={{ scale: 1, opacity: 1 }}
                    className="relative bg-white rounded-card shadow-modal w-full max-w-[420px] z-10 p-6">
          <div className="flex items-center gap-3 mb-4">
            {icon}
            <h2 className="text-h2 text-[#1C1917]">{title}</h2>
          </div>
          <p className="text-body text-[#57534E] mb-6">{message}</p>
          <div className="flex items-center justify-end gap-3">
            <Button onClick={onCancel} variant="ghost">Cancel</Button>
            <button onClick={onConfirm} disabled={loading}
                    className={`flex items-center gap-2 px-4 py-2 rounded-button text-sm font-medium text-white transition-colors disabled:opacity-40 ${confirmClass || 'bg-[#171717] hover:bg-[#292524]'}`}>
              {loading && <Loader2 size={14} className="animate-spin" />}
              {confirmLabel}
            </button>
          </div>
        </motion.div>
      </div>
  )
}

// ─── Delete Modal ─────────────────────────────────────────────────

const DeleteModal: FC<{ user: PlatformUser | null; onConfirm: () => void; onCancel: () => void; loading: boolean }> = ({ user, onConfirm, onCancel, loading }) => {
  const [nameInput, setNameInput] = useState('')
  const [confirmInput, setConfirmInput] = useState('')
  useEffect(() => { if (!user) { setNameInput(''); setConfirmInput('') } }, [user])
  if (!user) return null
  const displayName = user.full_name || user.email
  const canConfirm = nameInput === displayName && confirmInput === 'delete'
  return (
      <div className="fixed z-[520] flex items-center justify-center p-4" style={{ top: 0, left: 0, right: 0, bottom: 0 }}>
        <div className="fixed bg-black/50 " style={{ top: 0, left: 0, right: 0, bottom: 0 }} onClick={onCancel} />
        <motion.div initial={{ scale: 0.95, opacity: 0 }} animate={{ scale: 1, opacity: 1 }}
                    className="relative bg-white rounded-card shadow-modal w-full max-w-[480px] z-10 p-6">
          <div className="flex items-center gap-3 mb-4">
            <div className="w-10 h-10 rounded-lg bg-[#FEF2F2] flex items-center justify-center flex-shrink-0">
              <Trash2 size={18} className="text-[#EF4444]" />
            </div>
            <h2 className="text-h2 text-[#1C1917]">Delete User</h2>
          </div>
          <p className="text-body text-[#57534E] mb-5">
            This will permanently deactivate <strong>{displayName}</strong> and revoke all their access. This cannot be undone.
          </p>
          <div className="space-y-3 p-4 bg-[#FEF2F2] border border-[#FECACA] rounded-lg mb-5">
            <div>
              <label className="text-xs font-medium text-[#B91C1C] mb-1 block">
                Type <strong>{displayName}</strong> to confirm
              </label>
              <Input type="text" className="w-full" placeholder={displayName}
                     value={nameInput} onChange={(e) => setNameInput(e.target.value)} />
            </div>
            <div>
              <label className="text-xs font-medium text-[#B91C1C] mb-1 block">
                Type <strong>delete</strong> to confirm
              </label>
              <Input type="text" className="w-full" placeholder="delete"
                     value={confirmInput} onChange={(e) => setConfirmInput(e.target.value)} />
            </div>
          </div>
          <div className="flex items-center justify-end gap-3">
            <Button onClick={onCancel} variant="ghost">Cancel</Button>
            <button onClick={onConfirm} disabled={!canConfirm || loading}
                    className="flex items-center gap-2 px-4 py-2 rounded-button text-sm font-medium text-white bg-[#EF4444] hover:bg-[#DC2626] disabled:opacity-40 disabled:cursor-not-allowed transition-colors">
              {loading ? <Loader2 size={14} className="animate-spin" /> : <Trash2 size={14} />}
              Delete User
            </button>
          </div>
        </motion.div>
      </div>
  )
}

// ─── Temp Password Modal ──────────────────────────────────────────

const TempPasswordModal: FC<{ password: string | null; onClose: () => void }> = ({ password, onClose }) => {
  const [copied, setCopied] = useState(false)
  if (!password) return null
  const copy = () => {
    navigator.clipboard.writeText(password)
    setCopied(true)
    setTimeout(() => setCopied(false), 2000)
  }
  return (
      <div className="fixed z-[520] flex items-center justify-center p-4" style={{ top: 0, left: 0, right: 0, bottom: 0 }}>
        <div className="fixed bg-black/50 " style={{ top: 0, left: 0, right: 0, bottom: 0 }} />
        <motion.div initial={{ scale: 0.95, opacity: 0 }} animate={{ scale: 1, opacity: 1 }}
                    className="relative bg-white rounded-card shadow-modal w-full max-w-[420px] z-10 p-6">
          <div className="flex items-center gap-3 mb-4">
            <div className="w-10 h-10 rounded-lg bg-[#EFF6FF] flex items-center justify-center flex-shrink-0">
              <KeyRound size={18} className="text-[#1D4ED8]" />
            </div>
            <h2 className="text-h2 text-[#1C1917]">Temporary Password</h2>
          </div>
          <p className="text-body text-[#57534E] mb-4">
            Share this temporary password with the user. They must change it on next login.
          </p>
          <div className="flex items-center gap-2 bg-[#F7F5F2] border border-[#E7E3DC] rounded-lg p-3 mb-5">
            <span className="text-[#1C1917] font-semibold flex-1 select-all">{password}</span>
            <button onClick={copy} className="p-1.5 rounded-md text-[#57534E] hover:bg-[#EFEBE4]">
              {copied ? <Check size={16} className="text-emerald-600" /> : <Copy size={16} />}
            </button>
          </div>
          <div className="flex justify-end">
            <Button onClick={onClose} variant="default">Done</Button>
          </div>
        </motion.div>
      </div>
  )
}

// ─── Role Badge ───────────────────────────────────────────────────

const RoleBadge: FC<{ role: string; onClick?: () => void }> = ({ role, onClick }) => {
  const styles = ROLE_BADGE_STYLES[role] || ROLE_BADGE_STYLES['READ_ONLY']
  return (
      <button onClick={onClick}
              className={`inline-flex items-center font-medium rounded-md px-2 py-0.5 text-xs ${styles.bg} ${styles.text} ${onClick ? 'cursor-pointer' : 'cursor-default'}`}>
        {ROLE_DISPLAY[role] || role}
      </button>
  )
}

// ─── Stat Card ────────────────────────────────────────────────────

const StatCard: FC<{ icon: typeof Users; label: string; value: number; subtext: string; iconBg: string; iconColor: string }> =
    ({ label, value, subtext }) => (
        <div className="sh-card flex h-full flex-col p-4">
          <span className="text-[13px] text-[#57534E]">{label}</span>
          <div className="mt-1 text-[22px] font-semibold tabular-nums text-[#1C1917]">{value}</div>
          <span className="text-[12px] text-[#57534E] mt-1 block">{subtext}</span>
        </div>
    )

// ─── Permission Matrix Modal ──────────────────────────────────────

const PermissionMatrixModal: FC<{ role: string; open: boolean; onClose: () => void }> = ({ role, open, onClose }) => {
  const perms = ROLE_PERMISSIONS[role] || {}
  const allPerms = ['View', 'Create', 'Upload', 'Edit', 'Delete', 'Acknowledge', 'Manage', 'Export', 'Schedule', 'View Profile', 'Manage Org', 'Configure Thresholds', 'Manage Integrations']
  const permColors: Record<string, string> = {
    'View': '#3B82F6', 'Create': '#10B981', 'Upload': '#10B981', 'Edit': '#F59E0B',
    'Delete': '#EF4444', 'Acknowledge': '#8B5CF6', 'Manage': '#8B5CF6',
    'Export': '#171717', 'Schedule': '#F59E0B', 'View Profile': '#3B82F6',
    'Manage Org': '#F59E0B', 'Configure Thresholds': '#10B981', 'Manage Integrations': '#8B5CF6',
  }
  return (
      <Modal open={open} onClose={onClose} title={`Permission Matrix, ${ROLE_DISPLAY[role] || role}`} maxWidth="900px">
        <div className="space-y-4">
          <p className="text-sm text-[#57534E]">Permissions granted to the <strong>{ROLE_DISPLAY[role] || role}</strong> role.</p>
          <div className="overflow-x-auto">
            <table className="sh-table">
              <thead>
              <tr>
                <th>Feature</th>
                {allPerms.map((p) => <th key={p} className="text-center">{p}</th>)}
              </tr>
              </thead>
              <tbody>
              {FEATURES.map((feature) => (
                  <tr key={feature.name}>
                    <td className="font-medium text-[#1C1917]">{feature.name}</td>
                    {allPerms.map((perm) => {
                      const hasPerm = perms[feature.name]?.includes(perm) ?? false
                      const color = permColors[perm] || '#171717'
                      return (
                          <td key={perm} className="text-center">
                            {hasPerm ? (
                                <div className="inline-flex items-center justify-center w-6 h-6 rounded-lg" style={{ backgroundColor: color + '20' }}>
                                  <Check size={14} style={{ color }} />
                                </div>
                            ) : <span className="text-[#CBD5E1]">-</span>}
                          </td>
                      )
                    })}
                  </tr>
              ))}
              </tbody>
            </table>
          </div>
        </div>
      </Modal>
  )
}

// ─── User Detail Modal ────────────────────────────────────────────

const UserDetailModal: FC<{ user: PlatformUser | null; open: boolean; onClose: () => void; clients: Client[] }> = ({ user, open, onClose, clients }) => {
  if (!user || !open) return null
  const userPerms = ROLE_PERMISSIONS[user.role] || {}
  const clientName = user.client_id ? (clients.find((c) => c.id === user.client_id)?.name || user.client_id) : 'All Clients'
  return (
      <Modal open={open} onClose={onClose} title={user.full_name || user.email} maxWidth="600px">
        <div className="space-y-5">
          <div className="flex items-start gap-4">
            <Avatar size="md" className="bg-[#171717] text-lg font-semibold text-white">
              <AvatarFallback className="bg-[#171717] text-lg font-semibold text-white">
                {(user.full_name || user.email).split(' ').map((n) => n[0]).join('').slice(0, 2).toUpperCase()}
              </AvatarFallback>
            </Avatar>
            <div className="flex-1">
              <div className="flex items-center gap-2 mb-1 flex-wrap">
                <h3 className="text-h3 text-[#1C1917]">{user.full_name || '-'}</h3>
                <span className={`inline-block px-2 py-0.5 text-caption rounded-md font-medium ${user.is_active ? 'bg-[#ECFDF5] text-[#047857]' : 'bg-[#EFEBE4] text-[#57534E]'}`}>
                {user.is_active ? 'Active' : 'Deactivated'}
              </span>
              </div>
              <div className="text-sm text-[#171717] mb-1">{user.email}</div>
              <RoleBadge role={user.role} />
            </div>
          </div>
          <div className="grid grid-cols-2 gap-3 text-sm">
            {[
              { label: 'Phone', value: user.phone || '-' },
              { label: 'Job Title', value: user.job_title || '-' },
              { label: 'Client', value: clientName },
              { label: 'MFA Status', value: user.mfa_enabled ? 'Enabled' : 'Not enrolled', color: user.mfa_enabled ? 'text-emerald-600' : 'text-amber-600' },
              { label: 'Last Login', value: timeAgo(user.last_login) },
              { label: 'Member Since', value: new Date(user.created_at).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' }) },
            ].map(({ label, value, color }) => (
                <div key={label} className="bg-[#F7F5F2] rounded-lg p-3">
                  <div className="text-caption text-[#57534E] mb-0.5">{label}</div>
                  <div className={`font-medium text-[#1C1917] text-sm ${color || ''}`}>{value}</div>
                </div>
            ))}
          </div>
          <div>
            <h4 className="text-sm font-semibold text-[#1C1917] mb-3">Permissions</h4>
            <div className="space-y-2">
              {FEATURES.filter((f) => (userPerms[f.name]?.length ?? 0) > 0).map((feature) => (
                  <div key={feature.name} className="flex items-start gap-2 text-sm">
                    <Check size={14} className="text-[#10B981] flex-shrink-0 mt-0.5" />
                    <span className="text-[#1C1917] font-medium">{feature.name}:</span>
                    <span className="text-[#57534E]">{userPerms[feature.name]?.join(', ')}</span>
                  </div>
              ))}
            </div>
          </div>
        </div>
      </Modal>
  )
}

// ─── User Form ────────────────────────────────────────────────────

interface UserFormData {
  email: string
  password: string
  full_name: string
  phone: string
  job_title: string
  role: string
  client_id: string
  mfa_enabled: boolean
  is_active: boolean
  custom_role_id?: string
}

const emptyForm: UserFormData = {
  email: '', password: '', full_name: '', phone: '', job_title: '',
  role: '', client_id: '', mfa_enabled: true, is_active: true, custom_role_id: '',
}

const UserForm: FC<{ data: UserFormData; onChange: (d: UserFormData) => void; isEdit?: boolean; clients: Client[]; actorRole?: string; customRoles?: CustomRole[]; sendInvite?: boolean; onSendInvite?: (value: boolean) => void }> = ({ data, onChange, isEdit, clients, actorRole, customRoles = [], sendInvite = false, onSendInvite }) => {
  const actorIsClientAdmin = actorRole === 'CLIENT_ADMIN'
  const isAllClientsRole = !actorIsClientAdmin && (data.role === 'PLATFORM_ADMIN' || data.role === 'AUDITOR')
  const roleChoices = actorIsClientAdmin ? PREDEFINED_ROLES.filter((r) => r.value !== 'PLATFORM_ADMIN') : PREDEFINED_ROLES
  const roleChoicesForClient = customRoles.filter((r) => !r.client_id || !data.client_id || r.client_id === data.client_id)
  return (
      <div className="space-y-5">
        <div>
          <h3 className="text-sm font-semibold text-[#1C1917] mb-3">Basic Information</h3>
          <div className="space-y-3">
            <div>
              <label className="sh-label">Full Name</label>
              <Input className="w-full" value={data.full_name}
                     onChange={(e) => onChange({ ...data, full_name: e.target.value })} placeholder="Enter full name" />
            </div>
            <div>
              <label className="sh-label">Email Address <span className="text-[#EF4444]">*</span></label>
              <Input className="w-full" type="email" value={data.email}
                     onChange={(e) => onChange({ ...data, email: e.target.value })} placeholder="user@company.com"
                     disabled={isEdit} />
            </div>
            {!isEdit && onSendInvite && (
                <div className="flex items-center justify-between gap-3">
                  <div>
                    <div className="text-sm font-medium text-[#1C1917]">Send invite email</div>
                    <div className="text-[11px] leading-4 text-[#57534E]">Email a link to set their own password.</div>
                  </div>
                  <button type="button" aria-pressed={sendInvite} aria-label="Send invite email"
                          onClick={() => onSendInvite(!sendInvite)}
                          className={`relative w-11 h-6 shrink-0 rounded-full transition-colors duration-200 focus:outline-none ${sendInvite ? 'bg-accent' : 'bg-[#CBD5E1]'}`}>
                    <span className={`absolute top-[2px] w-5 h-5 rounded-full bg-white shadow transition-all duration-200 ${sendInvite ? 'left-[22px]' : 'left-[2px]'}`} />
                  </button>
                </div>
            )}
            {!isEdit && !sendInvite && (
                <div>
                  <label className="sh-label">Password <span className="text-[#EF4444]">*</span></label>
                  <Input className="w-full" type="password" value={data.password}
                         onChange={(e) => onChange({ ...data, password: e.target.value })} placeholder="Temporary password, changed at first sign-in" />
                  <p className="text-[11px] leading-4 text-[#57534E] mt-1">It must meet the password policy in Settings.</p>
                </div>
            )}
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="sh-label">Phone Number</label>
                <Input className="w-full" value={data.phone}
                       onChange={(e) => onChange({ ...data, phone: e.target.value })} placeholder="+1 202 555 0142" />
              </div>
              <div>
                <label className="sh-label">Job Title</label>
                <Input className="w-full" value={data.job_title}
                       onChange={(e) => onChange({ ...data, job_title: e.target.value })} placeholder="e.g. DevOps Engineer" />
              </div>
            </div>
          </div>
        </div>

        <div className="border-t border-[#EFEBE4] pt-5">
          <h3 className="text-sm font-semibold text-[#1C1917] mb-3">Role Assignment</h3>
          <div className="space-y-2">
            {roleChoices.map((r) => (
                <button key={r.value} type="button"
                        onClick={() => onChange({ ...data, role: r.value, client_id: actorIsClientAdmin ? data.client_id : '' })}
                        className={`w-full text-left p-3 rounded-lg border transition-all ${data.role === r.value ? 'border-accent bg-[rgba(156,66,33,0.06)]' : 'border-[#E7E3DC] hover:bg-[#F7F5F2]'}`}>
                  <div className="flex items-center gap-3">
                    <div className={`w-4 h-4 rounded-full border-2 flex items-center justify-center flex-shrink-0 ${data.role === r.value ? 'border-accent' : 'border-[#CBD5E1]'}`}>
                      {data.role === r.value && <div className="w-2 h-2 rounded-full bg-accent" />}
                    </div>
                    <div>
                      <div className="text-sm font-medium text-[#1C1917]">{r.label}</div>
                      <div className="text-xs text-[#57534E]">{r.desc}</div>
                    </div>
                  </div>
                </button>
            ))}
          </div>
        </div>

        {data.role && !isAllClientsRole && !actorIsClientAdmin && (
            <div className="border-t border-[#EFEBE4] pt-4">
              <h3 className="text-sm font-semibold text-[#1C1917] mb-3">Client Assignment</h3>
              <AppSelect className="w-full" aria-label="Client" value={data.client_id}
                onValueChange={(v) => onChange({ ...data, client_id: v })}
                placeholder="Select a client"
                options={clients.map((c) => ({ value: c.id, label: c.name }))} />
            </div>
        )}

        {data.role && isAllClientsRole && (
            <div className="border-t border-[#EFEBE4] pt-4">
              <div className="text-sm text-[#57534E] bg-[#F7F5F2] rounded-lg p-3 border border-[#E7E3DC]">
                <Building2 size={14} className="inline mr-1" /> Access to all clients (auto-assigned for this role)
              </div>
            </div>
        )}

        {data.role && data.role !== 'PLATFORM_ADMIN' && roleChoicesForClient.length > 0 && (
            <div className="border-t border-[#EFEBE4] pt-4">
              <label htmlFor="uf-custom-role" className="text-sm font-semibold text-[#1C1917] mb-2 block">Custom role</label>
              <AppSelect id="uf-custom-role" className="w-full" aria-label="Custom role" value={data.custom_role_id || ''}
                onValueChange={(v) => onChange({ ...data, custom_role_id: v })}
                options={[
                  { value: '', label: `None (full ${ROLE_DISPLAY[data.role] || data.role} permissions)` },
                  ...roleChoicesForClient.map((r) => ({ value: r.id, label: r.name })),
                ]} />
            </div>
        )}

        <div className="border-t border-[#EFEBE4] pt-5">
          <h3 className="text-sm font-semibold text-[#1C1917] mb-3">Security</h3>
          <div className="space-y-3">
            <div className="flex items-center justify-between">
              <div>
                <div className="text-sm font-medium text-[#1C1917]">Microsoft Authenticator MFA</div>
                <div className="text-[11px] leading-4 text-[#57534E]">User must enrol via Microsoft Authenticator on first login</div>
              </div>
              <button type="button"
                      onClick={() => onChange({ ...data, mfa_enabled: !data.mfa_enabled })}
                      className={`relative w-11 h-6 rounded-full transition-colors duration-200 focus:outline-none ${data.mfa_enabled ? 'bg-accent' : 'bg-[#CBD5E1]'}`}>
                <span className={`absolute top-[2px] w-5 h-5 rounded-full bg-white shadow transition-all duration-200 ${data.mfa_enabled ? 'left-[22px]' : 'left-[2px]'}`} />
              </button>
            </div>
            {isEdit && (
                <div className="flex items-center justify-between">
                  <div>
                    <div className="text-sm font-medium text-[#1C1917]">Account Status</div>
                    <div className="text-xs text-[#57534E]">Enable or disable this account</div>
                  </div>
                  <AppSelect aria-label="Account status" value={data.is_active ? 'active' : 'inactive'}
                    onValueChange={(v) => onChange({ ...data, is_active: v === 'active' })}
                    options={[
                      { value: 'active', label: 'Active' },
                      { value: 'inactive', label: 'Deactivated' },
                    ]} />
                </div>
            )}
          </div>
        </div>
      </div>
  )
}

// ─── Main Page ────────────────────────────────────────────────────

const UsersPage: FC = () => {
  const { user: me } = useAuth()
  const actorRole = me?.role
  const [view, setView] = useState<'users' | 'roles'>('users')
  const [sendInvite, setSendInvite] = useState(false)
  const [customRoles, setCustomRoles] = useState<CustomRole[]>([])
  const [mfaResetTarget, setMfaResetTarget] = useState<PlatformUser | null>(null)
  const [eraseTarget, setEraseTarget] = useState<PlatformUser | null>(null)
  const [consentTarget, setConsentTarget] = useState<PlatformUser | null>(null)
  const [users, setUsers] = useState<PlatformUser[]>([])
  const [clients, setClients] = useState<Client[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [searchQuery, setSearchQuery] = useState('')
  const [statusFilter, setStatusFilter] = useState('all')
  const [showAddModal, setShowAddModal] = useState(false)
  const [showEditModal, setShowEditModal] = useState(false)
  const [editingUser, setEditingUser] = useState<PlatformUser | null>(null)
  const [showPermissionMatrix, setShowPermissionMatrix] = useState<string | null>(null)
  const [detailUser, setDetailUser] = useState<PlatformUser | null>(null)
  const [showDetail, setShowDetail] = useState(false)
  const [toast, setToast] = useState<{ message: string; type: 'success' | 'error' } | null>(null)
  const [formData, setFormData] = useState<UserFormData>(emptyForm)
  const [dropdownOpen, setDropdownOpen] = useState<string | null>(null)
  const [dropdownAnchor, setDropdownAnchor] = useState<HTMLElement | null>(null)

  useEffect(() => {
    const handler = () => setDropdownOpen(null)
    document.addEventListener('click', handler)
    return () => document.removeEventListener('click', handler)
  }, [])
  const [formLoading, setFormLoading] = useState(false)
  const [tempPassword, setTempPassword] = useState<string | null>(null)

  // Confirm modals
  const [deactivateTarget, setDeactivateTarget] = useState<PlatformUser | null>(null)
  const [activateTarget, setActivateTarget] = useState<PlatformUser | null>(null)
  const [resetPasswordTarget, setResetPasswordTarget] = useState<PlatformUser | null>(null)
  const [deleteTarget, setDeleteTarget] = useState<PlatformUser | null>(null)
  const [actionLoading, setActionLoading] = useState(false)

  const showToast = (message: string, type: 'success' | 'error' = 'success') => {
    setToast({ message, type })
    setTimeout(() => setToast(null), 4000)
  }

  const loadUsers = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const [usersData, clientsData, rolesData] = await Promise.all([
        apiFetch('/api/v1/users/?page_size=500'),
        apiFetch('/api/v1/clients/').catch(() => ({ items: [] })),
        apiFetch('/api/v1/users/custom-roles').catch(() => []),
      ])
      setCustomRoles(Array.isArray(rolesData) ? rolesData : [])
      setClients(clientsData.items || [])
      // Apply client-side status filter
      let items: PlatformUser[] = usersData.items || []
      if (statusFilter === 'active') items = items.filter((u) => u.is_active)
      if (statusFilter === 'inactive') items = items.filter((u) => !u.is_active)
      setUsers(items)
    } catch (e: any) {
      setError(e.message || 'Failed to load users')
    } finally {
      setLoading(false)
    }
  }, [statusFilter])

  useEffect(() => { loadUsers() }, [loadUsers])

  const filteredUsers = useMemo(() => {
    if (!searchQuery.trim()) return users
    const q = searchQuery.toLowerCase()
    return users.filter((u) =>
        (u.full_name || '').toLowerCase().includes(q) || u.email.toLowerCase().includes(q)
    )
  }, [users, searchQuery])

  const stats = useMemo(() => ({
    total: users.length,
    active: users.filter((u) => u.is_active).length,
    inactive: users.filter((u) => !u.is_active).length,
    mfaEnabled: users.filter((u) => u.mfa_enabled).length,
  }), [users])

  const closeAdd = () => { setShowAddModal(false); setFormData(emptyForm); setSendInvite(false) }

  const handleAdd = async () => {
    if (!formData.email || !formData.role || (!sendInvite && !formData.password)) return
    setFormLoading(true)
    try {
      if (sendInvite) {
        const result = await apiFetch('/api/v1/users/invites', {
          method: 'POST',
          body: JSON.stringify({ email: formData.email, role: formData.role }),
        })
        closeAdd()
        if (result?.accept_url) window.alert(`Invite link: ${result.accept_url}`)
        else showToast('Invite sent')
        return
      }
      const created = await apiFetch('/api/v1/users/', {
        method: 'POST',
        body: JSON.stringify({
          email: formData.email,
          password: formData.password,
          full_name: formData.full_name || undefined,
          phone: formData.phone || undefined,
          job_title: formData.job_title || undefined,
          role: formData.role,
          client_id: formData.client_id || undefined,
        }),
      })
      if (formData.custom_role_id && created?.id) await assignCustomRole(created.id, formData.custom_role_id)
      const addedName = formData.full_name || formData.email
      closeAdd()
      showToast(`${addedName} added. They will be asked to change the password at first sign-in.`)
      await loadUsers()
    } catch (e: any) {
      showToast(e.message || 'Failed to create user', 'error')
    } finally {
      setFormLoading(false)
    }
  }

  const assignCustomRole = (userId: string, roleId: string | null) =>
      apiFetch(`/api/v1/users/${userId}/custom-role`, { method: 'PUT', body: JSON.stringify({ custom_role_id: roleId || null }) })

  const handleResetMfa = async () => {
    if (!mfaResetTarget) return
    setActionLoading(true)
    try {
      await apiFetch(`/api/v1/users/${mfaResetTarget.id}/reset-mfa`, { method: 'POST' })
      showToast(`MFA reset. ${mfaResetTarget.full_name || mfaResetTarget.email} will enrol again at next sign-in.`)
      setMfaResetTarget(null)
      await loadUsers()
    } catch (e: any) {
      showToast(e.message || 'Failed to reset MFA', 'error')
    } finally {
      setActionLoading(false)
    }
  }

  const handleExport = async (u: PlatformUser) => {
    try {
      const data = await apiFetch(`/api/v1/users/${u.id}/data-export`)
      downloadJson(data, `personal data ${u.email}.json`)
      showToast('Personal data export downloaded')
    } catch (e: any) {
      showToast(e.message || 'Export failed', 'error')
    }
  }

  const handleErase = async () => {
    if (!eraseTarget) return
    setActionLoading(true)
    try {
      await apiFetch(`/api/v1/users/${eraseTarget.id}/erase`, { method: 'POST' })
      showToast('Personal data erased and the account anonymised')
      setEraseTarget(null)
      await loadUsers()
    } catch (e: any) {
      showToast(e.message || 'Erasure failed', 'error')
    } finally {
      setActionLoading(false)
    }
  }

  const handleEdit = async () => {
    if (!editingUser) return
    setFormLoading(true)
    try {
      await apiFetch(`/api/v1/users/${editingUser.id}`, {
        method: 'PUT',
        body: JSON.stringify({
          full_name: formData.full_name || undefined,
          phone: formData.phone || undefined,
          job_title: formData.job_title || undefined,
          role: formData.role || undefined,
          client_id: formData.client_id || undefined,
          is_active: formData.is_active,
        }),
      })
      if ((formData.custom_role_id || '') !== (editingUser.custom_role_id || '')) {
        await assignCustomRole(editingUser.id, formData.custom_role_id || null)
      }
      setShowEditModal(false)
      setEditingUser(null)
      showToast('User updated successfully')
      await loadUsers()
    } catch (e: any) {
      showToast(e.message || 'Failed to update user', 'error')
    } finally {
      setFormLoading(false)
    }
  }

  const handleDeactivate = async () => {
    if (!deactivateTarget) return
    setActionLoading(true)
    try {
      await apiFetch(`/api/v1/users/${deactivateTarget.id}`, {
        method: 'PUT',
        body: JSON.stringify({ is_active: false }),
      })
      showToast(`${deactivateTarget.full_name || deactivateTarget.email} has been deactivated`)
      setDeactivateTarget(null)
      await loadUsers()
    } catch (e: any) {
      showToast(e.message || 'Failed to deactivate user', 'error')
    } finally {
      setActionLoading(false)
    }
  }

  const handleActivate = async () => {
    if (!activateTarget) return
    setActionLoading(true)
    try {
      await apiFetch(`/api/v1/users/${activateTarget.id}`, {
        method: 'PUT',
        body: JSON.stringify({ is_active: true }),
      })
      showToast(`${activateTarget.full_name || activateTarget.email} has been reactivated`)
      setActivateTarget(null)
      await loadUsers()
    } catch (e: any) {
      showToast(e.message || 'Failed to activate user', 'error')
    } finally {
      setActionLoading(false)
    }
  }

  const handleResetPassword = async () => {
    if (!resetPasswordTarget) return
    setActionLoading(true)
    try {
      const result = await apiFetch(`/api/v1/users/${resetPasswordTarget.id}/reset-password`, { method: 'POST' })
      setResetPasswordTarget(null)
      setTempPassword(result.temporary_password)
    } catch (e: any) {
      showToast(e.message || 'Failed to reset password', 'error')
    } finally {
      setActionLoading(false)
    }
  }

  const handleDelete = async () => {
    if (!deleteTarget) return
    setActionLoading(true)
    try {
      await apiFetch(`/api/v1/users/${deleteTarget.id}`, { method: 'DELETE' })
      showToast(`${deleteTarget.full_name || deleteTarget.email} has been deleted`)
      setDeleteTarget(null)
      await loadUsers()
    } catch (e: any) {
      showToast(e.message || 'Failed to delete user', 'error')
    } finally {
      setActionLoading(false)
    }
  }

  const openEdit = (user: PlatformUser) => {
    setEditingUser(user)
    setFormData({
      email: user.email, password: '',
      full_name: user.full_name || '', phone: user.phone || '',
      job_title: user.job_title || '', role: user.role,
      client_id: user.client_id || '',
      mfa_enabled: user.mfa_enabled, is_active: user.is_active,
      custom_role_id: user.custom_role_id || '',
    })
    setShowEditModal(true)
  }

  const columns: Column<PlatformUser>[] = [
    {
      key: 'email', header: 'User', sortable: true, width: '240px',
      render: (u) => (
          <div className="flex items-center gap-3">
            <Avatar size="sm" className="bg-[#171717] text-xs font-semibold text-white">
              <AvatarFallback className="bg-[#171717] text-xs font-semibold text-white">
                {(u.full_name || u.email).split(' ').map((n) => n[0]).join('').slice(0, 2).toUpperCase()}
              </AvatarFallback>
            </Avatar>
            <div>
              <div className="text-sm font-medium text-[#1C1917]">{u.full_name || '-'}</div>
              <div className="text-xs text-[#57534E]">{u.email}</div>
            </div>
          </div>
      ),
    },
    {
      key: 'role', header: 'Role', sortable: true, width: '160px',
      render: (u) => <RoleBadge role={u.role} onClick={() => setShowPermissionMatrix(u.role)} />,
    },
    {
      key: 'client_id', header: 'Client', sortable: false, width: '160px',
      render: (u) => {
        const name = u.client_id ? (clients.find((c) => c.id === u.client_id)?.name || '-') : 'All Clients'
        return <span className="text-sm text-[#57534E]">{name}</span>
      },
    },
    {
      key: 'is_active', header: 'Status', sortable: true, width: '120px',
      render: (u) => (
          <span className={`inline-block px-2 py-0.5 text-caption rounded-md font-medium ${u.is_active ? 'bg-[#ECFDF5] text-[#047857]' : 'bg-[#EFEBE4] text-[#57534E]'}`}>
          {u.is_active ? 'Active' : 'Deactivated'}
        </span>
      ),
    },
    {
      key: 'last_login', header: 'Last Login', sortable: true, width: '130px',
      render: (u) => <span className="text-sm text-[#57534E]">{timeAgo(u.last_login)}</span>,
    },
    {
      key: 'mfa_enabled', header: 'MFA', sortable: true, width: '90px',
      render: (u) => (
          <span className={`inline-flex items-center gap-1 text-xs font-medium ${u.mfa_enabled ? 'text-[#047857]' : 'text-[#991B1B]'}`}>
          {u.mfa_enabled ? <Check size={12} /> : <X size={12} />}
            {u.mfa_enabled ? 'Enabled' : 'Disabled'}
        </span>
      ),
    },
    {
      key: 'id', header: 'Actions', sortable: false, width: '120px',
      render: (u) => (
          <div className="flex items-center gap-1 relative">
            <button onClick={(e) => { e.stopPropagation(); openEdit(u) }}
                    className="p-1.5 rounded-md text-[#57534E] hover:bg-[#EFEBE4] hover:text-[#1C1917]" title="Edit">
              <Pencil size={14} />
            </button>
            <button onClick={(e) => { e.stopPropagation(); setResetPasswordTarget(u); setShowDetail(false) }}
                    className="p-1.5 rounded-md text-[#57534E] hover:bg-[#EFEBE4] hover:text-[#1C1917]" title="Reset Password">
              <KeyRound size={14} />
            </button>
            <div className="relative">
              <button onClick={(e) => { e.stopPropagation(); setDropdownAnchor(e.currentTarget); setDropdownOpen(dropdownOpen === u.id ? null : u.id) }}
                      aria-label="More actions" aria-haspopup="menu" aria-expanded={dropdownOpen === u.id}
                      className="p-1.5 rounded-md text-[#57534E] hover:bg-[#EFEBE4] hover:text-[#1C1917]">
                <ChevronDown size={14} />
              </button>
              <AnimatePresence>
                {dropdownOpen === u.id && dropdownAnchor && (
                    <RowActionsMenu anchor={dropdownAnchor}>
                      <button onClick={(e) => { e.stopPropagation(); setDetailUser(u); setShowDetail(true); setDropdownOpen(null) }}
                              className="flex items-center gap-2 w-full px-3 py-2 text-sm text-[#1C1917] hover:bg-[#F7F5F2]">
                        <Eye size={14} /> View Details
                      </button>
                      {u.is_active && (
                          <button onClick={(e) => { e.stopPropagation(); setDeactivateTarget(u); setDropdownOpen(null) }}
                                  className="flex items-center gap-2 w-full px-3 py-2 text-sm text-[#92400E] hover:bg-[#FEF3C7]">
                            <Lock size={14} /> Deactivate
                          </button>
                      )}
                      {!u.is_active && (
                          <button onClick={(e) => { e.stopPropagation(); setActivateTarget(u); setDropdownOpen(null) }}
                                  className="flex items-center gap-2 w-full px-3 py-2 text-sm text-[#047857] hover:bg-[#ECFDF5]">
                            <Power size={14} /> Reactivate
                          </button>
                      )}
                      {u.mfa_enabled && u.id !== me?.id && (
                          <button onClick={(e) => { e.stopPropagation(); setMfaResetTarget(u); setDropdownOpen(null) }}
                                  className="flex items-center gap-2 w-full px-3 py-2 text-sm text-[#1C1917] hover:bg-[#F7F5F2]">
                            <ShieldOff size={14} /> Reset MFA
                          </button>
                      )}
                      <button onClick={(e) => { e.stopPropagation(); handleExport(u); setDropdownOpen(null) }}
                              className="flex items-center gap-2 w-full px-3 py-2 text-sm text-[#1C1917] hover:bg-[#F7F5F2]">
                        <Download size={14} /> Export personal data
                      </button>
                      <button onClick={(e) => { e.stopPropagation(); setConsentTarget(u); setDropdownOpen(null) }}
                              className="flex items-center gap-2 w-full px-3 py-2 text-sm text-[#1C1917] hover:bg-[#F7F5F2]">
                        <FileCheck size={14} /> Privacy choices
                      </button>
                      <div className="border-t border-[#EFEBE4]" />
                      {u.id !== me?.id && (
                          <button onClick={(e) => { e.stopPropagation(); setEraseTarget(u); setDropdownOpen(null) }}
                                  className="flex items-center gap-2 w-full px-3 py-2 text-sm text-[#B91C1C] hover:bg-[#FEF2F2]">
                            <UserX size={14} /> Erase personal data
                          </button>
                      )}
                      <button onClick={(e) => { e.stopPropagation(); setDeleteTarget(u); setDropdownOpen(null) }}
                              className="flex items-center gap-2 w-full px-3 py-2 text-sm text-[#B91C1C] hover:bg-[#FEF2F2]">
                        <Trash2 size={14} /> Delete Account
                      </button>
                    </RowActionsMenu>
                )}
              </AnimatePresence>
            </div>
          </div>
      ),
    },
  ]

  return (
      <div>
        <AnimatePresence>
          {toast && <Toast message={toast.message} type={toast.type} onClose={() => setToast(null)} />}
        </AnimatePresence>

        {showPermissionMatrix && (
            <PermissionMatrixModal role={showPermissionMatrix} open={!!showPermissionMatrix} onClose={() => setShowPermissionMatrix(null)} />
        )}

        <UserDetailModal user={detailUser} open={showDetail} onClose={() => setShowDetail(false)} clients={clients} />

        <ConfirmModal open={!!deactivateTarget} title="Deactivate Account"
                      message={`This will immediately revoke ${deactivateTarget?.full_name || deactivateTarget?.email}'s access to Baseline. They cannot log in until reactivated.`}
                      confirmLabel="Deactivate" confirmClass="bg-[#F59E0B] hover:bg-[#D97706]"
                      icon={<div className="w-10 h-10 rounded-lg bg-[#FEF3C7] flex items-center justify-center flex-shrink-0"><Lock size={18} className="text-[#B45309]" /></div>}
                      onConfirm={handleDeactivate} onCancel={() => setDeactivateTarget(null)} loading={actionLoading} />

        <ConfirmModal open={!!activateTarget} title="Reactivate Account"
                      message={`This will restore ${activateTarget?.full_name || activateTarget?.email}'s access to Baseline. They will be able to log in immediately.`}
                      confirmLabel="Reactivate"
                      icon={<div className="w-10 h-10 rounded-lg bg-[#ECFDF5] flex items-center justify-center flex-shrink-0"><Power size={18} className="text-[#047857]" /></div>}
                      onConfirm={handleActivate} onCancel={() => setActivateTarget(null)} loading={actionLoading} />

        <ConfirmModal open={!!resetPasswordTarget} title="Reset Password"
                      message={`A temporary password will be generated for ${resetPasswordTarget?.full_name || resetPasswordTarget?.email}. Share it with them securely. They must change it on next login.`}
                      confirmLabel="Generate Password"
                      icon={<div className="w-10 h-10 rounded-lg bg-[#EFF6FF] flex items-center justify-center flex-shrink-0"><KeyRound size={18} className="text-[#1D4ED8]" /></div>}
                      onConfirm={handleResetPassword} onCancel={() => setResetPasswordTarget(null)} loading={actionLoading} />

        <ConfirmModal open={!!mfaResetTarget} title="Reset MFA"
                      message={`This removes ${mfaResetTarget?.full_name || mfaResetTarget?.email}'s authenticator and signs them out everywhere. They set up MFA again at their next sign-in.`}
                      confirmLabel="Reset MFA"
                      icon={<div className="w-10 h-10 rounded-lg bg-[#EFF6FF] flex items-center justify-center flex-shrink-0"><ShieldOff size={18} className="text-[#1D4ED8]" /></div>}
                      onConfirm={handleResetMfa} onCancel={() => setMfaResetTarget(null)} loading={actionLoading} />

        <ConfirmModal open={!!eraseTarget} title="Erase personal data"
                      message={`This permanently anonymises ${eraseTarget?.full_name || eraseTarget?.email} (name, email, phone, sign-in details) and deactivates the account. Audit records keep only an anonymous reference. This cannot be undone.`}
                      confirmLabel="Erase permanently"
                      confirmClass="bg-[#DC2626] hover:bg-[#B91C1C] text-white"
                      icon={<div className="w-10 h-10 rounded-lg bg-[#FEF2F2] flex items-center justify-center flex-shrink-0"><UserX size={18} className="text-[#B91C1C]" /></div>}
                      onConfirm={handleErase} onCancel={() => setEraseTarget(null)} loading={actionLoading} />

        <UserConsentsModal user={consentTarget} onClose={() => setConsentTarget(null)}
                           onSaved={(m) => showToast(m)} onError={(m) => showToast(m, 'error')} />

        <DeleteModal user={deleteTarget} onConfirm={handleDelete} onCancel={() => setDeleteTarget(null)} loading={actionLoading} />
        <TempPasswordModal password={tempPassword} onClose={() => setTempPassword(null)} />

        {/* Add Modal */}
        <Modal open={showAddModal} onClose={closeAdd} title="Add New User">
          <UserForm data={formData} onChange={setFormData} clients={clients} actorRole={actorRole} customRoles={customRoles} sendInvite={sendInvite} onSendInvite={setSendInvite} />
          <div className="flex items-center justify-end gap-2 mt-6 pt-4 border-t border-[#EFEBE4]">
            <Button onClick={closeAdd} variant="ghost">Cancel</Button>
            <Button onClick={handleAdd} disabled={!formData.email || !formData.role || (!sendInvite && !formData.password) || formLoading}
                    className="flex items-center gap-2" variant="default">
              {formLoading && <Loader2 size={14} className="animate-spin" />}
              {sendInvite ? 'Send invite' : 'Add User'}
            </Button>
          </div>
        </Modal>

        {/* Edit Modal */}
        <Modal open={showEditModal} onClose={() => { setShowEditModal(false); setEditingUser(null) }} title="Edit User">
          {editingUser && <UserForm data={formData} onChange={setFormData} isEdit clients={clients} actorRole={actorRole} customRoles={customRoles} />}
          <div className="flex items-center justify-end gap-2 mt-6 pt-4 border-t border-[#EFEBE4]">
            <Button onClick={() => { setShowEditModal(false); setEditingUser(null) }} variant="ghost">Cancel</Button>
            <Button onClick={handleEdit} disabled={formLoading} className="flex items-center gap-2" variant="default">
              {formLoading && <Loader2 size={14} className="animate-spin" />}
              Save Changes
            </Button>
          </div>
        </Modal>

        <PageHeader title="Members"
                    subtitle={actorRole === 'CLIENT_ADMIN' ? 'Manage the users in your organisation and their access' : 'Manage platform users and their access levels'}
                    actions={
                      <Button onClick={() => setShowAddModal(true)} className="flex items-center gap-2" variant="default">
                        <UserPlus size={16} /> Add User
                      </Button>
                    }
        />

        <div className="flex gap-2 border-b border-[#E7E3DC] mb-6" role="tablist">
          {([['users', 'Users'], ['roles', 'Custom roles']] as const).map(([key, label]) => (
              <button key={key} role="tab" aria-selected={view === key} onClick={() => setView(key)}
                      className={`px-4 py-2 text-sm border-b-2 -mb-px ${view === key ? 'border-[#171717] text-[#171717] font-medium' : 'border-transparent text-[#57534E]'}`}>
                {label}
              </button>
          ))}
        </div>

        {view === 'roles' ? <CustomRolesPanel clientName={(id) => clients.find((c) => c.id === id)?.name || 'Client role'} /> : (<>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-5 mb-6">
          <StatCard icon={Users} label="Total Users" value={stats.total} subtext="across all roles" iconBg="bg-[#F4F4F5]" iconColor="text-[#292524]" />
          <StatCard icon={UserCheck} label="Active Users" value={stats.active} subtext={`${stats.inactive} deactivated`} iconBg="bg-[#ECFDF5]" iconColor="text-[#047857]" />
          <StatCard icon={Mail} label="Deactivated" value={stats.inactive} subtext="cannot log in" iconBg="bg-[#EFEBE4]" iconColor="text-[#57534E]" />
          <StatCard icon={Shield} label="MFA Enrolled" value={stats.mfaEnabled} subtext={`${stats.total - stats.mfaEnabled} not enrolled`} iconBg="bg-[#EFF6FF]" iconColor="text-[#1D4ED8]" />
        </div>

        {error && (
            <div className="mb-4 flex items-center gap-2 rounded-lg bg-[#FEF2F2] p-3 text-sm text-[#B91C1C]">
              <AlertCircle size={16} /> {error}
            </div>
        )}

        <DataTable
            columns={columns}
            data={filteredUsers}
            keyExtractor={(r) => r.id}
            pageSize={10}
            isLoading={loading}
            onRowClick={(u) => { setDetailUser(u); setShowDetail(true) }}
            emptyTitle="No users found"
            emptyMessage={searchQuery ? 'Try adjusting your search' : 'Add your first user to get started'}
            toolbar={
              <div className="flex w-full flex-wrap items-center gap-2">
                <h2 className="mr-2 text-h2 text-[#1C1917]">Users</h2>
                <div className="relative w-full max-w-full shrink-0 sm:w-64">
                  <Search size={16} className="absolute left-3 top-1/2 -translate-y-1/2 text-[#6B6560]" />
                  <Input className="h-8 w-full rounded-lg pl-9" placeholder="Search by name or email..."
                         value={searchQuery} onChange={(e) => setSearchQuery(e.target.value)} />
                </div>
                <AppSelect aria-label="Filter by status" value={statusFilter} onValueChange={setStatusFilter}
                  options={[
                    { value: 'all', label: 'All Status' },
                    { value: 'active', label: 'Active' },
                    { value: 'inactive', label: 'Deactivated' },
                  ]} />
                {(statusFilter !== 'all' || searchQuery.length > 0) && (
                  <ClearFiltersLink onClick={() => { setStatusFilter('all'); setSearchQuery('') }} />
                )}
              </div>
            }
        />
        </>)}
      </div>
  )
}

export default UsersPage