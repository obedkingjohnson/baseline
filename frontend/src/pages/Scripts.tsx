import { apiFetch, getToken } from '@/utils/api'
import { useState, useRef, useCallback, useEffect } from 'react'
import type { FC } from 'react'
import { motion } from 'framer-motion'
import {
  Plus, Download, History, FileCode, Clock, Monitor,
  Trash2, X, Upload, Tag, Loader2, AlertCircle,
  RefreshCw,
} from 'lucide-react'
import PageHeader from '@/components/PageHeader'
import AppSelect from '@/components/AppSelect'
import DataTable from '@/components/DataTable'
import StatusBadge from '@/components/StatusBadge'
import type { Column } from '@/components/DataTable'
import { useAuth } from '@/contexts/AuthContext'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'



const API_BASE = (import.meta.env.VITE_API_BASE_URL ?? '')
const MAX_SCRIPT_MB = 25

// A zip is accepted on its name or on any of the types browsers report for
// zip files (macOS: application/zip, Windows: application/x-zip-compressed).
function zipFileProblem(f: File): string | null {
  const zipTypes = ['application/zip', 'application/x-zip-compressed', 'application/x-zip']
  if (!f.name.toLowerCase().endsWith('.zip') && !zipTypes.includes(f.type)) return 'Only .zip files are accepted'
  if (f.size > MAX_SCRIPT_MB * 1024 * 1024) return `The file is larger than ${MAX_SCRIPT_MB} MB`
  return null
}

// ─── Types ───────────────────────────────────────────────────────

interface ScriptRecord {
  id: string
  name: string
  description?: string
  version: string
  system_type?: string
  system_version?: string
  client_id?: string
  is_active: boolean
  minio_path?: string
  checksum?: string
  created_at: string
  updated_at: string
}

interface Client { id: string; name: string }

interface ScriptGroup {
  name: string
  system_type: string
  client_id?: string
  client_name: string
  current: ScriptRecord
  versions: ScriptRecord[]
}

// ─── System types from BRD ───────────────────────────────────────

// System types are now fetched from GET /api/v1/system-types/ (see
// loadData below) instead of being hardcoded here. `systemTypes` state
// holds { value, label } pairs shaped identically to the old array so
// every existing .map() call below keeps working unchanged.

const easeOutExpo = [0.16, 1, 0.3, 1] as [number, number, number, number]

function getSystemTypeStyle(type: string) {
  if (type?.startsWith('AIX')) return { bg: 'bg-[#EFF6FF]', text: 'text-[#1D4ED8]', border: 'border-[#BFDBFE]' }
  if (type?.startsWith('RHEL')) return { bg: 'bg-[#FEF2F2]', text: 'text-[#B91C1C]', border: 'border-[#FECACA]' }
  if (type === 'Ubuntu') return { bg: 'bg-[#ECFDF5]', text: 'text-[#047857]', border: 'border-[#A7F3D0]' }
  if (type === 'CentOS') return { bg: 'bg-[#FEF3C7]', text: 'text-[#B45309]', border: 'border-[#FDE68A]' }
  if (type === 'Debian') return { bg: 'bg-[#F3E8FF]', text: 'text-[#7C3AED]', border: 'border-[#E9D5FF]' }
  if (type === 'SUSE') return { bg: 'bg-[#ECFDF5]', text: 'text-[#065F46]', border: 'border-[#6EE7B7]' }
  if (type?.startsWith('SAN')) return { bg: 'bg-[#CCFBF1]', text: 'text-[#0F766E]', border: 'border-[#99F6E4]' }
  return { bg: 'bg-[#F1F5F9]', text: 'text-[#475569]', border: 'border-[#CBD5E1]' }
}

function formatDate(dateStr: string): string {
  return new Date(dateStr).toLocaleDateString('en-NG', { month: 'short', day: 'numeric', year: 'numeric' })
}

function bumpVersion(version: string, type: 'patch' | 'minor' | 'major'): string {
  const v = (version || '1.0.0').replace(/^v/, '')
  const parts = v.split('.').map(Number)
  while (parts.length < 3) parts.push(0)
  if (type === 'major') { parts[0] += 1; parts[1] = 0; parts[2] = 0 }
  else if (type === 'minor') { parts[1] += 1; parts[2] = 0 }
  else { parts[2] += 1 }
  return parts.join('.')
}

function groupScripts(scripts: ScriptRecord[], clients: Client[]): ScriptGroup[] {
  const map = new Map<string, ScriptRecord[]>()
  for (const s of scripts) {
    if (!map.has(s.name)) map.set(s.name, [])
    map.get(s.name)!.push(s)
  }
  const groups: ScriptGroup[] = []
  map.forEach((versions, name) => {
    const sorted = [...versions].sort((a, b) => new Date(b.created_at).getTime() - new Date(a.created_at).getTime())
    const current = sorted[0]
    const clientName = clients.find((c) => c.id === current.client_id)?.name || 'All Clients'
    groups.push({ name, system_type: current.system_type || '', client_id: current.client_id, client_name: clientName, current, versions: sorted })
  })
  return groups.sort((a, b) => new Date(b.current.created_at).getTime() - new Date(a.current.created_at).getTime())
}

// ─── Stat Card ───────────────────────────────────────────────────

const StatCard: FC<{ icon: typeof FileCode; iconBg: string; iconColor: string; value: string; label: string; subtext?: string; index: number }> =
    ({ value, label, subtext, index }) => (
        <motion.div initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }}
                    transition={{ delay: index * 0.08, duration: 0.25, ease: easeOutExpo }} className="sh-card flex h-full flex-col p-4">
          <div className="text-[13px] text-[#64748B]">{label}</div>
          <div className="mt-1 text-[22px] font-semibold tabular-nums text-[#1E293B]">{value}</div>
          {subtext && <div className="text-[12px] text-[#94A3B8] mt-1">{subtext}</div>}
        </motion.div>
    )

// ─── Upload Modal ─────────────────────────────────────────────────
// mode: 'new' = brand new script, 'version' = new version of existing script

type UploadMode = 'new' | 'version'

interface UploadModalProps {
  isOpen: boolean
  onClose: () => void
  onSuccess: () => void
  clients: Client[]
  mode: UploadMode
  existingGroup?: ScriptGroup
  availableSystemTypes: { value: string; label: string }[]
  systemVersionMap: Record<string, string[]>
  restrictedClientId?: string | null
  isPlatformAdmin?: boolean
}

const UploadModal: FC<UploadModalProps> = ({ isOpen, onClose, onSuccess, clients, mode, existingGroup, availableSystemTypes, systemVersionMap, restrictedClientId, isPlatformAdmin }) => {
  const fileInputRef = useRef<HTMLInputElement>(null)
  const [name, setName] = useState('')
  const [systemType, setSystemType] = useState('')
  const [systemVersion, setSystemVersion] = useState('')
  const [clientId, setClientId] = useState(restrictedClientId || '')
  const [description, setDescription] = useState('')
  const [versionBump, setVersionBump] = useState<'patch' | 'minor' | 'major'>('patch')
  const [file, setFile] = useState<File | null>(null)
  const [isDragging, setIsDragging] = useState(false)
  const [uploading, setUploading] = useState(false)
  const [error, setError] = useState('')
  const [submitted, setSubmitted] = useState(false)

  const baseVersion = existingGroup?.current.version || '1.0.0'
  const computedVersion = mode === 'new' ? '1.0.0' : bumpVersion(baseVersion, versionBump)

  // Reset state every time modal opens
  useEffect(() => {
    if (!isOpen) return
    setName(mode === 'version' ? (existingGroup?.name || '') : '')
    setSystemType(mode === 'version' ? (existingGroup?.system_type || '') : '')
    setSystemVersion(mode === 'version' ? (existingGroup?.current.system_version || '') : '')
    setClientId(mode === 'version' ? (existingGroup?.client_id || '') : '')
    setDescription('')
    setVersionBump('patch')
    setFile(null)
    setError('')
    setSubmitted(false)
  }, [isOpen, mode, existingGroup])

  const handleFileSelect = (e: React.ChangeEvent<HTMLInputElement>) => {
    const f = e.target.files?.[0]
    e.target.value = ''
    if (!f) return
    const problem = zipFileProblem(f)
    if (problem) {
      setError(problem)
      return
    }
    setFile(f)
    setError('')
  }

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault()
    setIsDragging(false)
    const f = e.dataTransfer.files[0]
    if (!f) return
    const problem = zipFileProblem(f)
    if (problem) {
      setError(problem)
      return
    }
    setFile(f)
    setError('')
  }

  const handleSubmit = async () => {
    setSubmitted(true)
    if (!name.trim()) return
    if (mode === 'new' && !systemType) return
    if (mode === 'new' && !clientId) return
    if (!file) return
    setUploading(true)
    setError('')
    try {
      const formData = new FormData()
      formData.append('file', file)
      const params = new URLSearchParams({ name: name.trim(), version: computedVersion, system_type: systemType })
      if (systemVersion) params.append('system_version', systemVersion)
      if (description) params.set('description', description)
      // 'all' is the All Clients assignment: the script is stored with no client
      if (clientId) params.set('client_id', clientId)
      const token = getToken()
      const res = await fetch(`${API_BASE}/api/v1/scripts/?${params}`, {
        method: 'POST',
        headers: token ? { Authorization: `Bearer ${token}` } : {},
        body: formData,
      })
      if (res.status === 401) { window.dispatchEvent(new Event('auth:expired')); throw new Error('Session expired') }
      if (!res.ok) {
        const err = await res.json().catch(() => ({}))
        const detail = typeof err.detail === 'string' ? err.detail
          : Array.isArray(err.detail) ? err.detail.map((d: { msg?: string }) => d.msg).filter(Boolean).join('; ')
          : err.message
        throw new Error(detail || (res.status === 413 ? `The file is larger than ${MAX_SCRIPT_MB} MB` : `Upload failed (${res.status})`))
      }
      onSuccess()
      onClose()
    } catch (e: any) {
      setError(e.message || 'Upload failed')
    } finally {
      setUploading(false)
    }
  }

  // field-level error flags, only show after submit attempted
  const nameInvalid = submitted && !name.trim()
  const systemTypeInvalid = submitted && mode === 'new' && !systemType
  const clientInvalid = submitted && mode === 'new' && !clientId
  const fileInvalid = submitted && !file

  const fieldBorder = (invalid: boolean) =>
      invalid ? 'border-[#EF4444] ring-1 ring-[#EF4444]' : ''

  useEffect(() => { if (isOpen && restrictedClientId && mode === 'new') setClientId(restrictedClientId) }, [isOpen, restrictedClientId, mode])

  if (!isOpen) return null

  return (
      <div className="fixed inset-0 z-[500] flex items-center justify-center p-4">
        <div className="absolute inset-0 bg-black/40 -[4px]" onClick={onClose} />
        <motion.div initial={{ scale: 0.95, opacity: 0 }} animate={{ scale: 1, opacity: 1 }}
                    exit={{ scale: 0.95, opacity: 0 }} transition={{ duration: 0.2, ease: easeOutExpo }}
                    className="relative bg-white rounded-card shadow-modal w-full max-w-[660px] max-h-[85vh] overflow-hidden z-10">

          {/* Header */}
          <div className="flex items-center justify-between px-6 py-4 border-b border-[#F1F5F9]">
            <div>
              <h2 className="text-h2 text-[#1E293B]">
                {mode === 'new' ? 'Upload New Script' : 'Upload New Version'}
              </h2>
              {mode === 'version' && existingGroup && (
                  <p className="text-body-sm text-[#64748B] mt-0.5">
                    {existingGroup.name}, current: <span className="font-mono">v{baseVersion}</span>
                    {' → '}next: <span className="text-accent">v{computedVersion}</span>
                  </p>
              )}
            </div>
            <button onClick={onClose} className="p-1.5 rounded-md text-[#94A3B8] hover:bg-[#F1F5F9]"><X size={18} /></button>
          </div>

          {/* Body */}
          <div className="overflow-y-auto max-h-[calc(85vh-130px)] p-6 space-y-4">

            {/* Script name, locked when updating */}
            <div>
              <label className="sh-label">Script Name <span className="text-[#EF4444]">*</span></label>
              <input type="text"
                     className={`sh-input w-full ${mode === 'version' ? 'bg-[#F8FAFC] text-[#64748B] cursor-not-allowed' : fieldBorder(nameInvalid)}`}
                     placeholder="e.g. AIX-CPU-Diagnostic" value={name}
                     onChange={mode === 'new' ? (e) => setName(e.target.value) : undefined}
                     readOnly={mode === 'version'} />
              {nameInvalid && <p className="text-xs text-[#EF4444] mt-1">Script name is required</p>}
            </div>

            {/* Version display, read only for new, bump selector for update */}
            {mode === 'new' ? (
                <div>
                  <label className="sh-label">Initial Version</label>
                  <Input type="text" className="w-full bg-[#F8FAFC] text-[#64748B] cursor-not-allowed" value="1.0.0" readOnly />
                </div>
            ) : (
                <div>
                  <label className="sh-label">Update Type <span className="text-[#EF4444]">*</span></label>
                  <div className="grid grid-cols-3 gap-3">
                    <button onClick={() => setVersionBump('patch')}
                            className={`p-3 rounded-lg border text-left transition-all ${versionBump === 'patch' ? 'border-accent bg-[rgba(13,148,136,0.06)]' : 'border-[#E2E8F0] hover:bg-[#F8FAFC]'}`}>
                      <div className="text-sm font-semibold text-[#1E293B]">Patch</div>
                      <div className="text-caption text-[#64748B]">Bug fixes</div>
                      <div className="text-mono text-xs text-accent mt-1">v{bumpVersion(baseVersion, 'patch')}</div>
                    </button>
                    <button onClick={() => setVersionBump('minor')}
                            className={`p-3 rounded-lg border text-left transition-all ${versionBump === 'minor' ? 'border-accent bg-[rgba(13,148,136,0.06)]' : 'border-[#E2E8F0] hover:bg-[#F8FAFC]'}`}>
                      <div className="text-sm font-semibold text-[#1E293B]">Minor</div>
                      <div className="text-caption text-[#64748B]">New features</div>
                      <div className="text-mono text-xs text-accent mt-1">v{bumpVersion(baseVersion, 'minor')}</div>
                    </button>
                    <button onClick={() => setVersionBump('major')}
                            className={`p-3 rounded-lg border text-left transition-all ${versionBump === 'major' ? 'border-accent bg-[rgba(13,148,136,0.06)]' : 'border-[#E2E8F0] hover:bg-[#F8FAFC]'}`}>
                      <div className="text-sm font-semibold text-[#1E293B]">Major</div>
                      <div className="text-caption text-[#64748B]">Breaking changes</div>
                      <div className="text-mono text-xs text-accent mt-1">v{bumpVersion(baseVersion, 'major')}</div>
                    </button>
                  </div>
                </div>
            )}

            {/* System type and version, locked when updating */}
            <div className="grid grid-cols-2 gap-4">
              <div>
                <label className="sh-label">System Type <span className="text-[#EF4444]">*</span></label>
                <AppSelect
                  className={`w-full ${mode === 'version' ? 'bg-[#F8FAFC] text-[#64748B]' : ''} ${systemTypeInvalid ? 'border-[#EF4444]' : ''}`}
                  aria-label="System type"
                  value={systemType}
                  onValueChange={(v) => { setSystemType(v); setSystemVersion('') }}
                  disabled={mode === 'version'}
                  placeholder="Select system type..."
                  options={availableSystemTypes.map((t) => ({ value: t.value, label: t.label }))}
                />
                {systemTypeInvalid && <p className="text-xs text-[#EF4444] mt-1">System type is required</p>}
              </div>
              <div>
                <label className="sh-label">System Version</label>
                {mode === 'new' ? (
                    <AppSelect
                      className="w-full"
                      aria-label="System version"
                      value={systemVersion}
                      onValueChange={setSystemVersion}
                      disabled={!systemType || (systemVersionMap[systemType]?.length ?? 0) === 0}
                      placeholder={systemType ? 'Select version (optional)...' : 'Select a system type first'}
                      options={(systemVersionMap[systemType] || []).map((v) => ({ value: v, label: v }))}
                    />
                ) : (
                    <Input
                        className="w-full bg-[#F8FAFC] text-[#64748B]"
                        value={existingGroup?.current.system_version || 'None'}
                        disabled
                    />
                )}
              </div>
            </div>

            {/* Client assignment */}
            <div>
              <label className="sh-label">Client Assignment <span className="text-[#EF4444]">*</span></label>
              <AppSelect
                className={`w-full ${mode === 'version' ? 'bg-[#F8FAFC] text-[#64748B]' : ''} ${clientInvalid ? 'border-[#EF4444]' : ''}`}
                aria-label="Client"
                value={clientId}
                onValueChange={setClientId}
                disabled={mode === 'version' || (!!restrictedClientId && !isPlatformAdmin)}
                placeholder="Select client..."
                options={[
                  ...(isPlatformAdmin ? [{ value: 'all', label: 'All Clients' }] : []),
                  ...clients.map((c) => ({ value: c.id, label: c.name })),
                ]}
              />
              {clientInvalid && <p className="text-xs text-[#EF4444] mt-1">Client assignment is required</p>}
            </div>

            {/* Description */}
            <div>
              <label className="sh-label">{mode === 'version' ? 'Release Notes' : 'Description'}</label>
              <textarea className="sh-input w-full resize-none" rows={3}
                        placeholder={mode === 'version' ? "What changed in this version?" : "Describe what this script does..."}
                        value={description} onChange={(e) => setDescription(e.target.value)} maxLength={500} />
            </div>

            {/* File drop zone */}
            <div>
              <label className="sh-label">Script File (.zip) <span className="text-[#EF4444]">*</span></label>
              <div
                  onDrop={handleDrop}
                  onDragOver={(e) => { e.preventDefault(); setIsDragging(true) }}
                  onDragLeave={() => setIsDragging(false)}
                  onClick={() => fileInputRef.current?.click()}
                  className={`border-2 border-dashed rounded-xl h-[110px] flex flex-col items-center justify-center cursor-pointer transition-all duration-200 ${
                      fileInvalid ? 'border-[#EF4444]' : isDragging ? 'border-accent bg-[rgba(13,148,136,0.04)]' : file ? 'border-[#A7F3D0] bg-[#ECFDF5]' : 'border-[#E2E8F0] hover:border-[#94A3B8]'
                  }`}
              >
                <input ref={fileInputRef} type="file" className="hidden" accept=".zip,application/zip,application/x-zip-compressed" onChange={handleFileSelect} />
                {file ? (
                    <div className="text-center">
                      <FileCode size={26} className="mx-auto mb-1 text-[#0D9488]" />
                      <p className="text-sm font-medium text-[#1E293B]">{file.name}</p>
                      <p className="text-caption text-[#64748B]">{(file.size / 1024).toFixed(1)} KB</p>
                    </div>
                ) : (
                    <>
                      <Upload size={28} className={`mb-2 ${fileInvalid ? 'text-[#EF4444]' : isDragging ? 'text-accent' : 'text-[#94A3B8]'}`} />
                      <p className={`text-sm font-medium ${fileInvalid ? 'text-[#EF4444]' : 'text-[#1E293B]'}`}>
                        {fileInvalid ? 'Please select a .zip file' : 'Drag & drop or click to browse'}
                      </p>
                      <p className="text-caption text-[#64748B]">Only .zip files, max 25MB</p>
                    </>
                )}
              </div>
              {fileInvalid && <p className="text-xs text-[#EF4444] mt-1">Script file is required</p>}
            </div>
          </div>

          {/* Footer */}
          <div className="flex items-center justify-end gap-3 px-6 py-4 border-t border-[#F1F5F9]">
            {error && (
              <p role="alert" className="mr-auto flex items-center gap-1.5 text-sm text-[#B91C1C]">
                <AlertCircle size={14} className="flex-shrink-0" /> {error}
              </p>
            )}
            <Button onClick={onClose} variant="ghost">Cancel</Button>
            <Button onClick={handleSubmit} disabled={uploading} className="flex items-center gap-2" variant="default">
              {uploading ? <><Loader2 size={14} className="animate-spin" /> Uploading...</> : `Upload${mode === 'version' ? ` v${computedVersion}` : ' Script'}`}
            </Button>
          </div>
        </motion.div>
      </div>
  )
}

// ─── Version History Modal ────────────────────────────────────────

const VersionHistoryModal: FC<{
  group: ScriptGroup | null; isOpen: boolean; onClose: () => void
  onUploadVersion: (g: ScriptGroup) => void; onDownload: (s: ScriptRecord) => void
}> = ({ group, isOpen, onClose, onUploadVersion, onDownload }) => {
  if (!group || !isOpen) return null
  return (
      <div className="fixed inset-0 z-[500] flex items-center justify-center p-4">
        <div className="absolute inset-0 bg-black/40 -[4px]" onClick={onClose} />
        <motion.div initial={{ scale: 0.95, opacity: 0 }} animate={{ scale: 1, opacity: 1 }}
                    transition={{ duration: 0.2, ease: easeOutExpo }}
                    className="relative bg-white rounded-card shadow-modal w-full max-w-[560px] max-h-[80vh] overflow-hidden z-10">
          <div className="flex items-center justify-between px-6 py-4 border-b border-[#F1F5F9]">
            <div>
              <h2 className="text-h2 text-[#1E293B]">Version History</h2>
              <p className="text-body-sm text-[#64748B] mt-0.5">{group.name}, {group.versions.length} version{group.versions.length !== 1 ? 's' : ''}</p>
            </div>
            <button onClick={onClose} className="p-1.5 rounded-md text-[#94A3B8] hover:bg-[#F1F5F9]"><X size={18} /></button>
          </div>
          <div className="overflow-y-auto max-h-[calc(80vh-145px)] p-6">
            <div className="relative">
              <div className="absolute left-[18px] top-2 bottom-2 w-px bg-[#E2E8F0]" />
              <div className="space-y-5">
                {group.versions.map((v, i) => (
                    <div key={v.id} className="relative flex items-start gap-4 pl-1">
                      <div className="w-9 h-9 rounded-full bg-[#ECFDF5] border-2 border-white flex items-center justify-center flex-shrink-0 relative z-10">
                        <Tag size={14} className="text-[#0D9488]" />
                      </div>
                      <div className="flex-1 min-w-0 pt-0.5">
                        <div className="flex items-center justify-between">
                          <div className="flex items-center gap-2">
                            <span className="text-sm font-semibold text-[#1E293B]">v{v.version}</span>
                            {i === 0 && <span className="text-[10px] font-semibold  bg-[#ECFDF5] text-[#0F766E] px-2 py-0.5 rounded-full">Latest</span>}
                          </div>
                          <button onClick={() => onDownload(v)} title="Download this version"
                                  className="p-1.5 rounded-md text-[#64748B] hover:bg-[#F1F5F9] hover:text-[#0D9488] transition-colors">
                            <Download size={14} />
                          </button>
                        </div>
                        {v.description && <p className="text-body-sm text-[#64748B] mt-1">{v.description}</p>}
                        <div className="flex items-center gap-3 mt-1 text-caption text-[#94A3B8]">
                          <span>{formatDate(v.created_at)}</span>
                          {v.checksum && <span className="font-mono">MD5: {v.checksum.slice(0, 8)}...</span>}
                        </div>
                      </div>
                    </div>
                ))}
              </div>
            </div>
          </div>
          <div className="flex items-center justify-between px-6 py-4 border-t border-[#F1F5F9]">
            <Button onClick={() => { onClose(); onUploadVersion(group) }} className="text-sm flex items-center gap-2" variant="default">
              <Upload size={14} /> Upload New Version
            </Button>
            <Button onClick={onClose} variant="ghost">Close</Button>
          </div>
        </motion.div>
      </div>
  )
}

// ─── Delete Confirm ───────────────────────────────────────────────

const ConfirmDeleteDialog: FC<{ isOpen: boolean; scriptName: string; onConfirm: () => void; onCancel: () => void }> =
    ({ isOpen, scriptName, onConfirm, onCancel }) => {
      if (!isOpen) return null
      return (
          <div className="fixed inset-0 z-[500] flex items-center justify-center p-4">
            <div className="absolute inset-0 bg-black/40 -[4px]" onClick={onCancel} />
            <motion.div initial={{ scale: 0.95, opacity: 0 }} animate={{ scale: 1, opacity: 1 }}
                        transition={{ duration: 0.2, ease: easeOutExpo }}
                        className="relative bg-white rounded-card shadow-modal w-full max-w-[400px] p-6 z-10">
              <h3 className="text-h3 text-[#1E293B] mb-2">Deprecate Script</h3>
              <p className="text-body text-[#64748B] mb-6">
                Are you sure you want to deprecate <strong className="text-[#1E293B]">{scriptName}</strong>? It will be marked inactive but history is preserved.
              </p>
              <div className="flex items-center justify-end gap-3">
                <Button onClick={onCancel} variant="ghost">Cancel</Button>
                <button onClick={onConfirm} className="bg-[#EF4444] text-white rounded-button px-4 py-2 text-sm font-medium hover:bg-[#DC2626] transition-colors">Deprecate</button>
              </div>
            </motion.div>
          </div>
      )
    }

// ─── Main Page ────────────────────────────────────────────────────

const Scripts: FC = () => {
  const { user } = useAuth()
  const isPlatformAdmin = user?.role === 'PLATFORM_ADMIN'
  const restrictedClientId = isPlatformAdmin ? null : (user?.clientId || null)
  const [scripts, setScripts] = useState<ScriptRecord[]>([])
  const [clients, setClients] = useState<Client[]>([])
  const [availableSystemTypes, setAvailableSystemTypes] = useState<{ value: string; label: string }[]>([])
  const [systemVersionMap, setSystemVersionMap] = useState<Record<string, string[]>>({})
  const [loading, setLoading] = useState(true)
  const [pageError, setPageError] = useState('')
  const [filter, setFilter] = useState('All')

  // Modal state
  const [uploadMode, setUploadMode] = useState<UploadMode>('new')
  const [uploadOpen, setUploadOpen] = useState(false)
  const [versionTarget, setVersionTarget] = useState<ScriptGroup | null>(null)
  const [historyGroup, setHistoryGroup] = useState<ScriptGroup | null>(null)
  const [historyOpen, setHistoryOpen] = useState(false)
  const [deleteTarget, setDeleteTarget] = useState<ScriptGroup | null>(null)

  const loadData = useCallback(async () => {
    setLoading(true)
    setPageError('')
    try {
      const [sd, cd, td] = await Promise.all([
        apiFetch('/api/v1/scripts/'),
        apiFetch('/api/v1/clients/').catch(() => ({ items: [] })),
        apiFetch('/api/v1/system-types/').catch(() => ({ items: [] })),
      ])
      setScripts(sd.items || sd || [])
      setClients(cd.items || cd || [])
      const types = td.items || td || []
      setAvailableSystemTypes(types.map((t: { code: string; label: string }) => ({ value: t.code, label: t.label })))
      const versionMap: Record<string, string[]> = {}
      for (const t of types) {
        versionMap[t.code] = (t.versions || []).map((v: { label: string }) => v.label)
      }
      setSystemVersionMap(versionMap)
    } catch (e: any) {
      setPageError(e.message || 'Failed to load scripts')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => { loadData() }, [loadData])

  const groups = groupScripts(scripts, clients)
  const filteredGroups = filter === 'All' ? groups : groups.filter((g) => g.system_type === filter)

  const openNewUpload = () => {
    setVersionTarget(null)
    setUploadMode('new')
    setUploadOpen(true)
  }

  const openVersionUpload = (group: ScriptGroup) => {
    setVersionTarget(group)
    setUploadMode('version')
    setUploadOpen(true)
  }

  const handleDownload = async (script: ScriptRecord) => {
    try {
      const token = getToken()
      const res = await fetch(`${(import.meta.env.VITE_API_BASE_URL ?? '')}/api/v1/scripts/${script.id}/download`, {
        headers: token ? { Authorization: `Bearer ${token}` } : {},
      })
      if (!res.ok) throw new Error(`Download failed: ${res.status}`)
      const blob = await res.blob()
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = script.name || 'script'
      a.click()
      URL.revokeObjectURL(url)
    } catch (e: any) { alert(`Download failed: ${e.message}`) }
  }

  const handleDeprecate = async () => {
    if (!deleteTarget) return
    try {
      await apiFetch(`/api/v1/scripts/${deleteTarget.current.id}`, { method: 'DELETE' })
      await loadData()
      setDeleteTarget(null)
    } catch (e: any) { alert(`Failed: ${e.message}`) }
  }

  const systemTypes = [...new Set(groups.map((g) => g.system_type).filter(Boolean))]
  const activeCount = groups.filter((g) => g.current.is_active).length

  const columns: Column<ScriptGroup>[] = [
    {
      key: 'name', header: 'Script Name', sortable: true,
      render: (row) => (
          <div className="flex items-center gap-2">
            <FileCode size={16} className="text-[#0D9488] flex-shrink-0" />
            <div>
              <div className="text-sm font-medium text-[#1E293B]">{row.name}</div>
              {row.current.description && <div className="text-caption text-[#94A3B8] truncate max-w-[200px]">{row.current.description}</div>}
            </div>
          </div>
      ),
    },
    {
      key: 'system_type', header: 'System Type', sortable: true, width: '180px',
      render: (row) => {
        const s = getSystemTypeStyle(row.system_type)
        return <span className={`inline-flex items-center px-2 py-0.5 text-xs font-medium border rounded-md ${s.bg} ${s.text} ${s.border}`}>{row.system_type || '-'}</span>
      },
    },
    {
      key: 'client_name', header: 'Client', sortable: true, width: '140px',
      render: (row) => <span className="text-sm text-[#1E293B]">{row.client_name}</span>,
    },
    {
      key: 'version', header: 'Version', sortable: true, width: '120px',
      render: (row) => (
          <div>
            <span className="text-mono text-[#0D9488] font-medium">v{row.current.version}</span>
            <div className="text-caption text-[#94A3B8]">{row.versions.length} version{row.versions.length !== 1 ? 's' : ''}</div>
          </div>
      ),
    },
    {
      key: 'created_at', header: 'Last Updated', sortable: true, width: '130px',
      render: (row) => <span className="text-caption text-[#64748B]">{formatDate(row.current.created_at)}</span>,
    },
    {
      key: 'is_active', header: 'Status', sortable: true, width: '100px',
      render: (row) => <StatusBadge severity={row.current.is_active ? 'active' : 'offline'} />,
    },
    {
      key: 'actions', header: 'Actions', sortable: false, width: '140px',
      render: (row) => (
          <div className="flex items-center gap-1">
            <button title="Version history" className="p-1.5 rounded-md text-[#64748B] hover:bg-[#F1F5F9] hover:text-[#0D9488] transition-colors"
                    onClick={(e) => { e.stopPropagation(); setHistoryGroup(row); setHistoryOpen(true) }}>
              <History size={15} />
            </button>
            <button title="Upload new version" className="p-1.5 rounded-md text-[#64748B] hover:bg-[#F1F5F9] hover:text-[#3B82F6] transition-colors"
                    onClick={(e) => { e.stopPropagation(); openVersionUpload(row) }}>
              <Upload size={15} />
            </button>
            <button title="Download latest" className="p-1.5 rounded-md text-[#64748B] hover:bg-[#F1F5F9] hover:text-[#1E293B] transition-colors"
                    onClick={(e) => { e.stopPropagation(); handleDownload(row.current) }}>
              <Download size={15} />
            </button>
            <button title="Deprecate" className="p-1.5 rounded-md text-[#64748B] hover:bg-[#FEF2F2] hover:text-[#EF4444] transition-colors"
                    onClick={(e) => { e.stopPropagation(); setDeleteTarget(row) }}>
              <Trash2 size={15} />
            </button>
          </div>
      ),
    },
  ]

  return (
      <div>
        <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ duration: 0.3, ease: easeOutExpo }}>
          <PageHeader
              title="Script Repository"
              subtitle="Manage diagnostic scripts by system type and client"
              actions={
                <>
                  <AppSelect
                    aria-label="Filter by system type"
                    value={filter}
                    onValueChange={setFilter}
                    options={[
                      { value: 'All', label: 'All System Types' },
                      ...availableSystemTypes.map((t) => ({ value: t.value, label: t.label })),
                    ]}
                  />
                  <Button onClick={openNewUpload} className="flex items-center gap-2" variant="default">
                    <Plus size={16} /> Upload Script
                  </Button>
                </>
              }
          />
        </motion.div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-6 mb-6">
          <StatCard index={0} icon={FileCode} iconBg="bg-[#ECFDF5]" iconColor="text-[#0D9488]"
                    value={String(groups.length)} label="Total Scripts" subtext={systemTypes.slice(0, 3).join(' · ') || 'No scripts yet'} />
          <StatCard index={1} icon={Clock} iconBg="bg-[#CCFBF1]" iconColor="text-[#0D9488]"
                    value={String(activeCount)} label="Active Scripts"
                    subtext={groups.length > 0 ? `${((activeCount / groups.length) * 100).toFixed(0)}% of all scripts` : '-'} />
          <StatCard index={2} icon={Monitor} iconBg="bg-[#EFF6FF]" iconColor="text-[#3B82F6]"
                    value={String(systemTypes.length)} label="System Types Covered"
                    subtext={`${groups.filter((g) => !g.current.is_active).length} deprecated`} />
        </div>

        {pageError && (
            <div className="flex items-center gap-2 bg-[#FEF2F2] border border-[#FECACA] text-[#B91C1C] rounded-lg p-3 text-sm mb-4">
              <AlertCircle size={16} />{pageError}
            </div>
        )}

        <motion.div initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.2, duration: 0.25, ease: easeOutExpo }}>
          <DataTable
              columns={columns}
              data={filteredGroups}
              keyExtractor={(row) => row.name}
              pageSize={10}
              isLoading={loading}
              emptyTitle="No scripts found"
              emptyMessage="Upload your first diagnostic script to get started"
              emptyAction={{ label: 'Upload Script', onClick: openNewUpload }}
              toolbar={
                <>
                  <h2 className="text-h2 text-[#1E293B]">Script History</h2>
                  <button onClick={loadData} className="rounded-md p-1.5 text-[#64748B] hover:bg-[#F1F5F9]">
                    <RefreshCw size={15} />
                  </button>
                </>
              }
          />
        </motion.div>

        {/* Modals, rendered outside DataTable to avoid z-index issues */}
        <UploadModal
            isOpen={uploadOpen}
            onClose={() => setUploadOpen(false)}
            onSuccess={() => { loadData(); setUploadOpen(false) }}
            clients={clients}
            mode={uploadMode}
            existingGroup={versionTarget || undefined}
            availableSystemTypes={availableSystemTypes}
            systemVersionMap={systemVersionMap}
            restrictedClientId={restrictedClientId}
            isPlatformAdmin={isPlatformAdmin}
        />

        <VersionHistoryModal
            group={historyGroup}
            isOpen={historyOpen}
            onClose={() => { setHistoryOpen(false); setHistoryGroup(null) }}
            onUploadVersion={(g) => { setHistoryOpen(false); setHistoryGroup(null); openVersionUpload(g) }}
            onDownload={handleDownload}
        />

        <ConfirmDeleteDialog
            isOpen={!!deleteTarget}
            scriptName={deleteTarget?.name ?? ''}
            onConfirm={handleDeprecate}
            onCancel={() => setDeleteTarget(null)}
        />
      </div>
  )
}

export default Scripts