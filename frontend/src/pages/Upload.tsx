import { apiFetch, apiFetchAll, getToken } from '@/utils/api'
import { identifyCapture } from '@/utils/captureIdentity'
import { presentUploadPreview } from '@/utils/uploadPreview'
import type { CaptureIdentity } from '@/utils/captureIdentity'
import AppSelect from '@/components/AppSelect'
import { healthGradeLabel, healthSeverityTextClass } from '@/utils/healthSeverity'
import { useState, useRef, useCallback, useEffect } from 'react'
import type { FC } from 'react'
import { useNavigate } from 'react-router-dom'
import { motion, AnimatePresence } from 'framer-motion'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import {
    CloudUpload, FileText, CheckCircle, X, Trash2,
    AlertTriangle, Download, Eye, RefreshCw,
    Loader2, Plus, Server, CheckCircle2, XCircle, Activity,
} from 'lucide-react'

const API_BASE = (import.meta.env.VITE_API_BASE_URL ?? '')

function formatFileSize(bytes: number): string {
    if (!bytes || bytes <= 0) return '-'
    if (bytes >= 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
    if (bytes >= 1024) return `${(bytes / 1024).toFixed(0)} KB`
    return `${bytes} B`
}

function timeAgo(d: string): string {
    const diff = Date.now() - new Date(d).getTime()
    const mins = Math.floor(diff / 60000)
    if (mins < 1) return 'just now'
    if (mins < 60) return `${mins}m ago`
    const hrs = Math.floor(mins / 60)
    if (hrs < 24) return `${hrs}h ago`
    return `${Math.floor(hrs / 24)}d ago`
}

type ParsedOutput = CaptureIdentity & { os_type?: string }

async function readCaptureText(file: File): Promise<string> {
    const magic = new Uint8Array(await file.slice(0, 2).arrayBuffer())
    if (magic[0] === 0x1f && magic[1] === 0x8b) return ''
    return file.slice(0, 2 * 1024 * 1024).text()
}

// ─── Types ───────────────────────────────────────────────────────────

interface Asset {
    id: string; hostname: string; machine_id?: string; system_group_id?: string
    os_version?: string; system_group_name?: string; business_unit_name?: string
    client_name?: string; client_id?: string; tenant_id?: string
}

interface UploadRecord {
    upload_id: string
    original_name: string
    file_size: number
    status: string
    client_id?: string
    asset_id?: string
    created_at: string
    processed_at?: string
    asset_hostname?: string
    client_name?: string
}

// ─── Asset Match Modal ──────────────────────────────────────────────

interface AssetMatchModalProps {
    isOpen: boolean
    parsed: ParsedOutput
    matchedAsset: Asset | null
    noMatch: boolean
    assets: Asset[]
    pickedId: string
    assetsLoading: boolean
    onPick: (id: string) => void
    onConfirm: (asset: Asset) => void
    onReject: () => void
    onCancel: () => void
}

function assetOptionLabel(asset: Asset): string {
    return asset.machine_id ? `${asset.hostname} · ${asset.machine_id}` : asset.hostname
}

const AssetMatchModal: FC<AssetMatchModalProps> = ({
                                                       isOpen, parsed, matchedAsset, noMatch, assets, pickedId, assetsLoading, onPick, onConfirm, onReject, onCancel
                                                   }) => {
    if (!isOpen) return null
    const picked = assets.find((asset) => asset.id === pickedId)
    const sourceLabel = parsed.source === 'contents' || parsed.source === 'contents+filename'
        ? 'Read from the command output'
        : parsed.source === 'filename' ? 'Read from the file name' : ''

    return (
        <div className="fixed z-[520] flex items-center justify-center" style={{ top: 0, left: 0, right: 0, bottom: 0 }}>
            <div className="fixed bg-black/50 " style={{ top: 0, left: 0, right: 0, bottom: 0 }} />
            <motion.div initial={{ scale: 0.95, opacity: 0 }} animate={{ scale: 1, opacity: 1 }}
                        className="relative bg-white rounded-card shadow-modal w-full max-w-[520px] z-10 mx-4 overflow-visible">

                <div className="px-6 py-5 border-b border-[#EFEBE4]">
                    <h2 className="text-h2 text-[#1C1917]">Asset Detection</h2>
                    <p className="text-body-sm text-[#57534E] mt-1">We parsed the output file and found the following system info</p>
                </div>

                <div className="p-6 space-y-4 overflow-visible">
                    {(parsed.date || parsed.uname || parsed.hostname || parsed.machine_id) && <div className="bg-[#F7F5F2] rounded-lg p-4 space-y-2">
                        <p className="text-xs font-semibold text-[#57534E]  mb-2">Detected from file{sourceLabel ? ` · ${sourceLabel}` : ''}</p>
                        {parsed.date && (
                            <div className="flex items-center gap-2">
                                <span className="text-caption text-[#6B6560] w-24">Date</span>
                                <span className="text-body-sm text-[#1C1917]">{parsed.date}</span>
                            </div>
                        )}
                        {parsed.uname && (
                            <div className="flex items-center gap-2">
                                <span className="text-caption text-[#6B6560] w-24">uname -a</span>
                                <span className="text-body-sm text-[#1C1917] truncate">{parsed.uname}</span>
                            </div>
                        )}
                        {parsed.hostname && (
                            <div className="flex items-center gap-2">
                                <span className="text-caption text-[#6B6560] w-24">Hostname</span>
                                <span className="text-body-sm text-[#1C1917]">{parsed.hostname}</span>
                            </div>
                        )}
                        {parsed.machine_id && (
                            <div className="flex items-center gap-2">
                                <span className="text-caption text-[#6B6560] w-24">Machine ID</span>
                                <span className="text-body-sm text-[#1C1917] font-semibold">{parsed.machine_id}</span>
                            </div>
                        )}
                    </div>}

                    {matchedAsset && (
                        <div className="border border-[#A7F3D0] bg-[#ECFDF5] rounded-lg p-4">
                            <div className="flex items-center gap-2 mb-3">
                                <CheckCircle2 size={18} className="text-[#047857]" />
                                <p className="text-sm font-semibold text-[#047857]">Asset found in your inventory</p>
                            </div>
                            <div className="space-y-1.5">
                                <div className="flex items-center gap-2">
                                    <span className="text-caption text-[#57534E] w-28">Asset</span>
                                    <span className="text-body-sm text-[#1C1917] font-semibold">{matchedAsset.hostname}</span>
                                </div>
                                <div className="flex items-center gap-2">
                                    <span className="text-caption text-[#57534E] w-28">Machine ID</span>
                                    <span className="text-body-sm text-[#1C1917]">{matchedAsset.machine_id}</span>
                                </div>
                                {matchedAsset.system_group_name && (
                                    <div className="flex items-center gap-2">
                                        <span className="text-caption text-[#57534E] w-28">System Group</span>
                                        <span className="text-body-sm text-[#1C1917]">{matchedAsset.system_group_name}</span>
                                    </div>
                                )}
                                {matchedAsset.business_unit_name && (
                                    <div className="flex items-center gap-2">
                                        <span className="text-caption text-[#57534E] w-28">Business Unit</span>
                                        <span className="text-body-sm text-[#1C1917]">{matchedAsset.business_unit_name}</span>
                                    </div>
                                )}
                                {matchedAsset.client_name && (
                                    <div className="flex items-center gap-2">
                                        <span className="text-caption text-[#57534E] w-28">Client</span>
                                        <span className="text-body-sm text-[#1C1917]">{matchedAsset.client_name}</span>
                                    </div>
                                )}
                            </div>
                            <p className="text-body-sm text-[#047857] mt-3 font-medium">Is this the correct asset for this upload?</p>
                        </div>
                    )}

                    {!matchedAsset && (
                        <div className="border border-[#E7E3DC] rounded-lg p-4 space-y-3">
                            <p className="text-sm font-semibold text-[#1C1917]">Choose the asset</p>
                            <p className="text-body-sm text-[#57534E]">
                                {noMatch
                                    ? 'That asset is not the one this file belongs to. Choose the right one.'
                                    : parsed.machine_id || parsed.hostname
                                    ? <>Nothing in the inventory matches {parsed.hostname ? <span className="text-[#1C1917]">{parsed.hostname}</span> : null}{parsed.hostname && parsed.machine_id ? ' / ' : null}{parsed.machine_id ? <span className="text-[#1C1917]">{parsed.machine_id}</span> : null}. Choose the asset this capture belongs to.</>
                                    : <>The output has no hostname or machine ID, and the file name is not <span className="font-mono">machine-id-YYYYMMDDTHHMMSSZ</span>. Choose the asset this capture belongs to.</>}
                            </p>
                            <AppSelect
                                className="w-full"
                                triggerClassName="!w-full"
                                aria-label="Asset for this upload"
                                placeholder={assetsLoading ? 'Loading assets…' : 'Select an asset'}
                                disabled={assetsLoading || assets.length === 0}
                                value={pickedId}
                                onValueChange={onPick}
                                emptyText="No assets yet"
                                avoidCollisions={false}
                                align="start"
                                contentClassName="!z-[10000]"
                                itemClassName="!px-3"
                                options={assets.map((asset) => ({ value: asset.id, label: assetOptionLabel(asset) }))}
                            />
                        </div>
                    )}
                </div>

                <div className="flex items-center justify-end gap-3 px-6 py-4 border-t border-[#EFEBE4]">
                    <Button onClick={onCancel} variant="ghost">Cancel</Button>
                    {matchedAsset && (
                        <>
                            <button onClick={onReject}
                                    className="px-4 py-2 rounded-button text-sm font-medium text-[#EF4444] border border-[#FECACA] hover:bg-[#FEF2F2] transition-colors">
                                Wrong Asset
                            </button>
                            <Button onClick={() => onConfirm(matchedAsset)}
                                    className="text-sm flex items-center gap-2" variant="default">
                                <CheckCircle size={14} /> Confirm & Upload
                            </Button>
                        </>
                    )}
                    {!matchedAsset && (
                        <Button onClick={() => picked && onConfirm(picked)} disabled={!picked}
                                className="text-sm flex items-center gap-2 disabled:opacity-40" variant="default">
                            <CheckCircle size={14} /> Confirm & Upload
                        </Button>
                    )}
                </div>
            </motion.div>
        </div>
    )
}

// ─── Upload Modal ───────────────────────────────────────────────────────────

interface PendingUpload {
    file: File
    parsed: ParsedOutput
    client_id: string
    business_unit_id: string
    system_group_id: string
    asset_id: string
    input_kind: 'auto' | 'archive' | 'raw'
}

interface UploadModalProps {
    isOpen: boolean
    onClose: () => void
    onProceed: (pending: PendingUpload) => void
}

const UploadModal: FC<UploadModalProps> = ({ isOpen, onClose, onProceed }) => {
    const fileRef = useRef<HTMLInputElement>(null)
    const [file, setFile] = useState<File | null>(null)
    const [isDragging, setIsDragging] = useState(false)
    const [submitted, setSubmitted] = useState(false)
    const [parsing, setParsing] = useState(false)
    const [fileTypeError, setFileTypeError] = useState('')
    const [inputKind, setInputKind] = useState<'auto' | 'archive' | 'raw'>('auto')

    useEffect(() => {
        if (!isOpen) { setFile(null); setSubmitted(false); setParsing(false); setFileTypeError('') }
    }, [isOpen])

    // Accepts .tar.gz (and .tgz as the common shorthand for the same
    // format), matches the machine-name-YYYYMMDDTHHMMSSZ.tar.gz upload
    // convention the backend now expects.
    const isValidFileType = (f: File) => {
        const name = f.name.toLowerCase()
        if (inputKind === 'raw') return !name.endsWith('.tar.gz') && !name.endsWith('.tgz')
        if (inputKind === 'archive') return name.endsWith('.tar.gz') || name.endsWith('.tgz')
        return true
    }

    const handleFile = (f: File) => {
        if (!isValidFileType(f)) {
            setFileTypeError(inputKind === 'raw' ? 'Choose the raw command output, not a .tar.gz archive' : 'Only .tar.gz files are accepted for a collector archive')
            setFile(null)
            return
        }
        setFileTypeError('')
        setFile(f)
    }

    const handleDrop = (e: React.DragEvent) => {
        e.preventDefault(); setIsDragging(false)
        const f = e.dataTransfer.files[0]
        if (f) handleFile(f)
    }

    const handleSubmit = async () => {
        setSubmitted(true)
        if (!file) return
        setParsing(true)
        const text = inputKind === 'archive' ? '' : await readCaptureText(file)
        const parsed = identifyCapture(file.name, text)
        setParsing(false)
        onProceed({ file, parsed, client_id: '', business_unit_id: '', system_group_id: '', asset_id: '', input_kind: inputKind })
        onClose()
    }

    const fileInvalid = (submitted && !file) || !!fileTypeError

    if (!isOpen) return null

    return (
        <div className="fixed z-[500] flex items-center justify-center" style={{ top: 0, left: 0, right: 0, bottom: 0 }}>
            <div className="fixed bg-black/50 " style={{ top: 0, left: 0, right: 0, bottom: 0 }} onClick={onClose} />
            <motion.div initial={{ scale: 0.95, opacity: 0 }} animate={{ scale: 1, opacity: 1 }}
                        transition={{ duration: 0.2, ease: 'easeOut' }}
                        className="relative bg-white rounded-card shadow-modal w-full max-w-[480px] overflow-hidden z-10 mx-4">

                <div className="flex items-center justify-between px-6 py-4 border-b border-[#EFEBE4]">
                    <div>
                        <h2 className="text-h2 text-[#1C1917]">Upload Diagnostic Output</h2>
                        <p className="text-caption text-[#57534E] mt-0.5">We will automatically detect the asset from the file</p>
                    </div>
                    <button onClick={onClose} className="p-1.5 rounded-md text-[#6B6560] hover:bg-[#EFEBE4]"><X size={18} /></button>
                </div>

                <div className="p-6">
                    <div className="mb-4">
                        <label className="sh-label">File type</label>
                        <AppSelect className="w-full" triggerClassName="!w-full" aria-label="Upload file type" value={inputKind} onValueChange={(v) => setInputKind(v as 'auto' | 'archive' | 'raw')} options={[
                            { value: 'auto', label: 'Auto-detect' },
                            { value: 'archive', label: 'Collector archive (.tar.gz)' },
                            { value: 'raw', label: 'Raw command output' },
                        ]} />
                    </div>
                    <div
                        onDrop={handleDrop}
                        onDragOver={(e) => { e.preventDefault(); setIsDragging(true) }}
                        onDragLeave={() => setIsDragging(false)}
                        onClick={() => fileRef.current?.click()}
                        className={`border-2 border-dashed rounded-xl h-[160px] flex flex-col items-center justify-center cursor-pointer transition-all ${
                            fileInvalid ? 'border-[#EF4444]' :
                                isDragging ? 'border-accent bg-[rgba(156,66,33,0.04)]' :
                                    file ? 'border-[#A7F3D0] bg-[#ECFDF5]' : 'border-[#E7E3DC] hover:border-[#6B6560]'
                        }`}>
                        <input ref={fileRef} type="file" className="hidden" accept={inputKind === 'archive' ? '.tar.gz,.tgz,application/gzip' : undefined}
                               onChange={(e) => { const f = e.target.files?.[0]; if (f) handleFile(f) }} />
                        {file ? (
                            <div className="text-center">
                                <FileText size={32} className="mx-auto mb-2 text-[#9C4221]" />
                                <p className="text-sm font-medium text-[#1C1917]">{file.name || 'output file'}</p>
                                <p className="text-caption text-[#57534E]">{formatFileSize(file.size)}</p>
                                <p className="text-caption text-[#9C4221] mt-1">Ready to upload</p>
                            </div>
                        ) : (
                            <>
                                <CloudUpload size={36} className={`mb-3 ${fileInvalid ? 'text-[#EF4444]' : isDragging ? 'text-accent' : 'text-[#6B6560]'}`} />
                                <p className={`text-sm font-medium ${fileInvalid ? 'text-[#EF4444]' : 'text-[#1C1917]'}`}>
                                    {fileTypeError || (submitted && !file ? 'Please select a file' : 'Drag & drop or click to browse')}
                                </p>
                                <p className="text-caption text-[#57534E] mt-1 text-center px-6">A collector .tar.gz, or raw command output under any file name. Up to 500 MB.</p>
                            </>
                        )}
                    </div>
                    {file && (
                        <p className="text-caption text-[#57534E] mt-3 text-center">
                            {inputKind === 'archive'
                                ? <>A collector archive is matched from its file name (<span className="font-mono">machine-id-YYYYMMDDTHHMMSSZ.tar.gz</span>).</>
                                : <>A raw capture is matched from the hostname and machine ID in the output (uname, hostname, or lsattr), and from the collection time when the output includes one. The <span className="font-mono">machine-id-YYYYMMDDTHHMMSSZ</span> file name is used only when the output has neither. Otherwise you choose the asset.</>}
                        </p>
                    )}
                </div>

                <div className="flex items-center justify-end gap-3 px-6 py-4 border-t border-[#EFEBE4]">
                    <Button onClick={onClose} variant="ghost">Cancel</Button>
                    <Button onClick={handleSubmit} disabled={parsing || !file} className="flex items-center gap-2" variant="default">
                        {parsing ? <><Loader2 size={14} className="animate-spin" /> Reading file...</> : <>Next &rarr;</>}
                    </Button>
                </div>
            </motion.div>
        </div>
    )
}

// ─── Queue Item ───────────────────────────────────────────────────────────

interface QueueItemData {
    id: string
    file: File
    status: 'uploading' | 'done' | 'error'
    progress: number
    error?: string
    asset_id?: string
    client_id?: string
}

const QueueItem: FC<{ item: QueueItemData; onRemove: (id: string) => void }> = ({ item, onRemove }) => (
    <motion.div layout initial={{ opacity: 0, y: -8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -8 }}
                className="flex items-center gap-4 px-5 py-3 border-b border-[#EFEBE4] last:border-b-0">
        <div className="w-9 h-9 rounded-full bg-[#E0F2FE] flex items-center justify-center flex-shrink-0">
            <FileText size={16} className="text-[#0284C7]" />
        </div>
        <div className="flex-1 min-w-0">
            <div className="flex items-center gap-2">
                <span className="text-sm font-medium text-[#1C1917] truncate">{item.file.name || 'output file'}</span>
                <span className="text-caption text-[#6B6560]">{formatFileSize(item.file.size)}</span>
            </div>
            <div className="mt-1.5 w-full h-1.5 bg-[#EFEBE4] rounded-full overflow-hidden">
                <motion.div
                    className={`h-full rounded-full ${item.status === 'error' ? 'bg-[#EF4444]' : item.status === 'done' ? 'bg-emerald-500' : 'bg-accent'}`}
                    initial={{ width: 0 }} animate={{ width: `${item.progress}%` }} transition={{ duration: 0.3 }} />
            </div>
            {item.error && <p className="text-xs text-[#EF4444] mt-1">{item.error}</p>}
            {item.asset_id && <p className="text-caption text-[#9C4221] mt-0.5">Anchored to asset</p>}
            {!item.asset_id && !item.client_id && <p className="text-caption text-[#6B6560] mt-0.5">Unanchored upload</p>}
        </div>
        <div className="flex items-center gap-1 flex-shrink-0">
            {item.status === 'done' && <CheckCircle size={18} className="text-emerald-500" />}
            {item.status === 'error' && <AlertTriangle size={16} className="text-[#EF4444]" />}
            {item.status === 'uploading' && <Loader2 size={16} className="animate-spin text-accent" />}
            <button onClick={() => onRemove(item.id)} className="p-1.5 rounded-md text-[#6B6560] hover:bg-[#FEF2F2] hover:text-[#EF4444]">
                <Trash2 size={14} />
            </button>
        </div>
    </motion.div>
)

// ─── Analysis Modal ──────────────────────────────────────────────────────

type ModalState = 'analyzing' | 'completed' | 'failed'

interface AnalysisModalProps {
    isOpen: boolean
    uploadId: string
    fileName: string
    onClose: () => void
    onComplete: (result: { status: string; overall_health_score: number; overall_status: string }) => void
}

const AnalysisModal: FC<AnalysisModalProps> = ({ isOpen, uploadId, fileName, onClose, onComplete }) => {
    const navigate = useNavigate()
    const [state, setState] = useState<ModalState>('analyzing')
    const [error, setError] = useState('')
    const [result, setResult] = useState<any>(null)
    const [dots, setDots] = useState('')

    useEffect(() => {
        if (state !== 'analyzing') return
        const interval = setInterval(() => {
            setDots((prev) => (prev.length >= 3 ? '' : prev + '.'))
        }, 500)
        return () => clearInterval(interval)
    }, [state])

    useEffect(() => {
        if (!isOpen || !uploadId) return
        setState('analyzing')
        setError('')
        setResult(null)

        apiFetch(`/api/v1/analysis/upload/${uploadId}/analyze`, { method: 'POST' })
            .then((data) => {
                if (data.status === 'completed') {
                    setResult(data)
                    setState('completed')
                    onComplete({ status: data.status, overall_health_score: data.overall_health_score, overall_status: data.overall_status })
                } else {
                    setError(data.error || 'Analysis failed for an unknown reason')
                    setState('failed')
                    onComplete({ status: 'failed', overall_health_score: 0, overall_status: 'failed' })
                }
            })
            .catch((e) => {
                setError(e.message || 'Network error during analysis')
                setState('failed')
                onComplete({ status: 'failed', overall_health_score: 0, overall_status: 'failed' })
            })
    }, [isOpen, uploadId])

    const handleTryAgain = () => {
        setState('analyzing')
        setError('')
        apiFetch(`/api/v1/analysis/upload/${uploadId}/reanalyze`, { method: 'POST' })
            .then((data) => {
                if (data.status === 'completed') {
                    setResult(data)
                    setState('completed')
                    onComplete({ status: data.status, overall_health_score: data.overall_health_score, overall_status: data.overall_status })
                } else {
                    setError(data.error || 'Analysis failed')
                    setState('failed')
                    onComplete({ status: 'failed', overall_health_score: 0, overall_status: 'failed' })
                }
            })
            .catch((e) => {
                setError(e.message || 'Network error')
                setState('failed')
                onComplete({ status: 'failed', overall_health_score: 0, overall_status: 'failed' })
            })
    }

    if (!isOpen) return null

    return (
        <div className="fixed z-[530] flex items-center justify-center p-4" style={{ top: 0, left: 0, right: 0, bottom: 0 }}>
            <motion.div className="fixed bg-black/40 " style={{ top: 0, left: 0, right: 0, bottom: 0 }} initial={{ opacity: 0 }} animate={{ opacity: 1 }}
                        onClick={state !== 'analyzing' ? onClose : undefined} />
            <motion.div className="relative bg-white rounded-xl shadow-2xl w-full max-w-md overflow-hidden"
                        initial={{ scale: 0.9, opacity: 0, y: 20 }} animate={{ scale: 1, opacity: 1, y: 0 }}
                        transition={{ type: 'spring', damping: 25, stiffness: 300 }}>
                {state !== 'analyzing' && (
                    <button onClick={onClose}
                            className="absolute top-3 right-3 p-1.5 rounded-lg text-[#6B6560] hover:text-[#1C1917] hover:bg-[#EFEBE4] z-10"><X size={18} /></button>
                )}

                {/* ANALYZING */}
                {state === 'analyzing' && (
                    <div className="p-8 text-center">
                        <motion.div className="w-20 h-20 mx-auto mb-5 rounded-full bg-[#E0F2FE] flex items-center justify-center"
                                    animate={{ rotate: 360 }} transition={{ duration: 2, repeat: Infinity, ease: 'linear' }}>
                            <Activity size={36} className="text-[#0284C7]" />
                        </motion.div>
                        <h3 className="text-h2 text-[#1C1917] mb-2">Analysing{dots}</h3>
                        <p className="text-body text-[#57534E] mb-1">Parsing diagnostic output for</p>
                        <p className="text-body-sm text-[#9C4221] bg-[#FBF6F2] rounded-md px-3 py-1 inline-block max-w-full truncate">{fileName}</p>
                        <div className="mt-6 flex items-center justify-center gap-2 text-caption text-[#6B6560]">
                            <Loader2 size={14} className="animate-spin text-[#9C4221]" /> Extracting metrics
                        </div>
                        <div className="mt-4 h-1.5 bg-[#EFEBE4] rounded-full overflow-hidden">
                            <motion.div className="h-full bg-gradient-to-r from-[#9C4221] to-[#B85A32] rounded-full"
                                        initial={{ width: '0%' }} animate={{ width: ['0%', '60%', '80%', '95%'] }}
                                        transition={{ duration: 8, times: [0, 0.3, 0.6, 1], ease: 'easeInOut' }} />
                        </div>
                    </div>
                )}

                {/* COMPLETED */}
                {state === 'completed' && (
                    <div className="p-8 text-center">
                        <motion.div className="w-20 h-20 mx-auto mb-5 rounded-full bg-[#DCFCE7] flex items-center justify-center"
                                    initial={{ scale: 0 }} animate={{ scale: 1 }} transition={{ type: 'spring', damping: 12 }}>
                            <CheckCircle2 size={40} className="text-[#16A34A]" />
                        </motion.div>
                        <h3 className="text-h2 text-[#1C1917] mb-2">Analysis Complete</h3>
                        <p className="text-body text-[#57534E] mb-4">Successfully parsed diagnostic output</p>
                        {result && (
                            <div className="bg-[#F7F5F2] rounded-lg p-4 mb-5">
                                <div className="flex items-center justify-center gap-4">
                                    <div className="text-center">
                                        <div className={`text-3xl font-bold ${healthSeverityTextClass(result.overall_status)}`}>
                                            {result.overall_health_score}
                                        </div>
                                        <div className="text-caption text-[#57534E] mt-0.5">Health Score</div>
                                    </div>
                                    <div className="w-px h-10 bg-[#E7E3DC]" />
                                    <div className="text-center">
                                        <div className={`text-lg font-semibold capitalize ${healthSeverityTextClass(result.overall_status)}`}>
                                            {healthGradeLabel(result.overall_status)}
                                        </div>
                                        <div className="text-caption text-[#57534E] mt-0.5">Health Status</div>
                                    </div>
                                </div>
                            </div>
                        )}
                        <div className="flex flex-col gap-2">
                            <button onClick={() => { onClose(); navigate(`/upload/${uploadId}/results`) }}
                                    className="w-full py-2.5 px-4 rounded-button bg-[#9C4221] text-white font-medium text-sm flex items-center justify-center gap-2 hover:bg-[#7C341A]">
                                View Results
                            </button>
                            <button onClick={onClose}
                                    className="w-full py-2.5 px-4 rounded-button border border-[#E7E3DC] text-[#57534E] font-medium text-sm hover:bg-[#F7F5F2]">
                                Close
                            </button>
                        </div>
                    </div>
                )}

                {/* FAILED */}
                {state === 'failed' && (
                    <div className="p-8 text-center">
                        <motion.div className="w-20 h-20 mx-auto mb-5 rounded-full bg-[#FEF2F2] flex items-center justify-center"
                                    initial={{ scale: 0 }} animate={{ scale: 1 }} transition={{ type: 'spring', damping: 12 }}>
                            <XCircle size={40} className="text-[#DC2626]" />
                        </motion.div>
                        <h3 className="text-h2 text-[#1C1917] mb-2">Analysis Failed</h3>
                        <p className="text-body text-[#57534E] mb-3">Could not parse the diagnostic output</p>
                        {error && (
                            <div className="bg-[#FEF2F2] border border-[#FECACA] rounded-lg p-3 mb-5 text-left">
                                <p className="text-sm text-[#B91C1C]">{error}</p>
                            </div>
                        )}
                        <div className="flex flex-col gap-2">
                            <button onClick={handleTryAgain}
                                    className="w-full py-2.5 px-4 rounded-button bg-[#9C4221] text-white font-medium text-sm flex items-center justify-center gap-2 hover:bg-[#7C341A]">
                                <RefreshCw size={16} /> Try Again
                            </button>
                            <button onClick={onClose}
                                    className="w-full py-2.5 px-4 rounded-button border border-[#E7E3DC] text-[#57534E] font-medium text-sm hover:bg-[#F7F5F2]">
                                Cancel
                            </button>
                        </div>
                    </div>
                )}
            </motion.div>
        </div>
    )
}

// ─── Main Page ───────────────────────────────────────────────────────────

const Upload: FC = () => {
    const navigate = useNavigate()
    const [showModal, setShowModal] = useState(false)
    const [queue, setQueue] = useState<QueueItemData[]>([])
    const [history, setHistory] = useState<UploadRecord[]>([])
    const [historyLoading, setHistoryLoading] = useState(true)
    const [viewContent, setViewContent] = useState<{ name: string; content: string } | null>(null)
    const [deleteTarget, setDeleteTarget] = useState<UploadRecord | null>(null)
    const [deleteLoading, setDeleteLoading] = useState(false)
    const [deleteNameInput, setDeleteNameInput] = useState('')
    const [deleteConfirmInput, setDeleteConfirmInput] = useState('')

    // Asset match flow
    const [pendingUpload, setPendingUpload] = useState<PendingUpload | null>(null)
    const [matchedAsset, setMatchedAsset] = useState<Asset | null>(null)
    const [noMatch, setNoMatch] = useState(false)
    const [showMatchModal, setShowMatchModal] = useState(false)
    const [matching, setMatching] = useState(false)
    const [inventory, setInventory] = useState<Asset[]>([])
    const [pickedAssetId, setPickedAssetId] = useState('')
    const [inventoryLoading, setInventoryLoading] = useState(false)
    const [assignTarget, setAssignTarget] = useState<UploadRecord | null>(null)
    const [assignAssetId, setAssignAssetId] = useState('')
    const [assigning, setAssigning] = useState(false)

    // Analysis modal
    const [analysisModal, setAnalysisModal] = useState<{ open: boolean; uploadId: string; fileName: string } | null>(null)


    useEffect(() => { loadHistory() }, [])

    const loadHistory = async () => {
        setHistoryLoading(true)
        try {
            const token = getToken()
            const res = await fetch(`${API_BASE}/api/v1/upload/?page_size=50`, {
                headers: {
                    'Content-Type': 'application/json',
                    'Content-Length': '0',
                    ...(token ? { Authorization: `Bearer ${token}` } : {}),
                },
            })
            const data = await res.json()
            const items: UploadRecord[] = data.items || []
            const enriched = await Promise.all(items.map(async (record) => {
                if (record.asset_id) {
                    try {
                        const asset = await apiFetch(`/api/v1/assets/${record.asset_id}`)
                        let client_name = ''
                        if (asset.tenant_id) {
                            try {
                                const client = await apiFetch(`/api/v1/clients/${asset.tenant_id}`)
                                client_name = client.name
                            } catch { /* client name is optional */ }
                        }
                        return { ...record, asset_hostname: asset.hostname, client_name }
                    } catch { /* asset details are optional */ }
                }
                return record
            }))
            setHistory(enriched)
        } catch { setHistory([]) }
        finally { setHistoryLoading(false) }
    }

    const handleProceed = useCallback(async (pending: PendingUpload) => {
        setPendingUpload(pending)
        setPickedAssetId('')
        setNoMatch(false)
        if (pending.asset_id) { doUpload(pending, pending.asset_id); return }
        setMatching(true)
        setInventoryLoading(true)
        try {
            const assets = (await apiFetchAll('/api/v1/assets/')) as Asset[]
            setInventory(assets)
            const machineId = pending.parsed.machine_id?.toLowerCase()
            const hostname = pending.parsed.hostname?.toLowerCase()
            const shortHost = hostname?.split('.')[0]
            const match = (machineId && assets.find((asset) => asset.machine_id?.toLowerCase() === machineId))
                || (hostname && assets.find((asset) => {
                    const name = asset.hostname?.toLowerCase()
                    return name === hostname || name === shortHost
                }))
                || undefined
            if (match) {
                let enriched = { ...match }
                try {
                    if (match.system_group_id) {
                        const clientsData = await apiFetch('/api/v1/clients/')
                        const clients = clientsData.items || []
                        for (const client of clients) {
                            const sgs = await apiFetch(`/api/v1/clients/${client.id}/system-groups`)
                            const sg = (sgs || []).find((s: any) => s.id === match.system_group_id)
                            if (sg) {
                                const bus = await apiFetch(`/api/v1/clients/${client.id}/business-units`)
                                const bu = (bus || []).find((b: any) => b.id === sg.business_unit_id)
                                enriched = { ...enriched, system_group_name: sg.name, business_unit_name: bu?.name, client_name: client.name, client_id: client.id }
                                break
                            }
                        }
                    }
                } catch { /* enrichment is best effort */ }
                setMatchedAsset(enriched)
                setNoMatch(false)
            } else { setMatchedAsset(null); setNoMatch(false) }
        } catch { setInventory([]); setMatchedAsset(null); setNoMatch(false) }
        finally { setMatching(false); setInventoryLoading(false) }
        setShowMatchModal(true)
    }, [])

    const doUpload = useCallback(async (pending: PendingUpload, assetId?: string) => {
        const id = `q-${Date.now()}`
        const qItem: QueueItemData = { id, file: pending.file, status: 'uploading', progress: 0, asset_id: assetId, client_id: pending.client_id }
        setQueue((prev) => [qItem, ...prev])
        try {
            const progressInterval = setInterval(() => {
                setQueue((prev) => prev.map((q) => q.id === id && q.progress < 85 ? { ...q, progress: q.progress + 15 } : q))
            }, 200)
            const formData = new FormData()
            formData.append('file', pending.file)
            const params = new URLSearchParams()
            if (pending.client_id) params.set('client_id', pending.client_id)
            if (pending.business_unit_id) params.set('business_unit_id', pending.business_unit_id)
            if (pending.system_group_id) params.set('system_group_id', pending.system_group_id)
            if (assetId) params.set('asset_id', assetId)
            if (pending.input_kind) params.set('input_kind', pending.input_kind)
            const token = getToken()
            const res = await fetch(`${API_BASE}/api/v1/upload/?${params}`, { method: 'POST', headers: token ? { Authorization: `Bearer ${token}` } : {}, body: formData })
            clearInterval(progressInterval)
            if (!res.ok) { const err = await res.json().catch(() => ({})); throw new Error(err.detail || `Upload failed: ${res.status}`) }
            setQueue((prev) => prev.map((q) => q.id === id ? { ...q, status: 'done', progress: 100 } : q))
            await loadHistory()
        } catch (e: any) { setQueue((prev) => prev.map((q) => q.id === id ? { ...q, status: 'error', progress: 0, error: e.message || 'Upload failed' } : q)) }
    }, [])

    const openAssign = async (record: UploadRecord) => {
        setAssignTarget(record)
        setAssignAssetId('')
        if (inventory.length) return
        setInventoryLoading(true)
        try { setInventory((await apiFetchAll('/api/v1/assets/')) as Asset[]) }
        catch { setInventory([]) }
        finally { setInventoryLoading(false) }
    }

    const confirmAssign = async () => {
        if (!assignTarget || !assignAssetId) return
        setAssigning(true)
        try {
            await apiFetch(`/api/v1/upload/${assignTarget.upload_id}/assign?asset_id=${encodeURIComponent(assignAssetId)}`, { method: 'POST' })
            setAssignTarget(null)
            await loadHistory()
        } catch (e: any) {
            alert(e.message || 'Could not match this file to an asset')
        } finally { setAssigning(false) }
    }

    const handleMatchConfirm = (asset: Asset) => {
        setShowMatchModal(false)
        if (pendingUpload) doUpload({ ...pendingUpload, client_id: asset.client_id || asset.tenant_id || '' }, asset.id)
    }

    const handleMatchReject = () => { setMatchedAsset(null); setNoMatch(true); setPickedAssetId('') }


    const handleDelete = async () => {
        if (!deleteTarget) return
        setDeleteLoading(true)
        try {
            const token = getToken()
            await fetch(`${API_BASE}/api/v1/upload/${deleteTarget.upload_id}`, { method: 'DELETE', headers: token ? { Authorization: `Bearer ${token}` } : {} })
            setDeleteTarget(null); setDeleteNameInput(''); setDeleteConfirmInput('')
            await loadHistory()
        } catch (e: any) { alert(e.message) }
        finally { setDeleteLoading(false) }
    }

    // NEW: Open analysis modal
    const handleRunCheck = (uploadId: string, fileName: string) => {
        setAnalysisModal({ open: true, uploadId, fileName })
    }

    // NEW: Called when analysis completes
    const handleAnalysisComplete = (uploadId: string, result: { status: string }) => {
        setHistory((prev) =>
            prev.map((item) =>
                item.upload_id === uploadId
                    ? { ...item, status: result.status === 'completed' ? 'completed' : result.status === 'failed' ? 'failed' : item.status }
                    : item
            )
        )
    }

    const handleView = async (uploadId: string, filename: string) => {
        try {
            const token = getToken()
            // Archive JSON is pretty-printed. Raw captures come back as text.
            const res = await fetch(`${API_BASE}/api/v1/upload/${uploadId}/preview`, {
                headers: token ? { Authorization: `Bearer ${token}` } : {},
            })
            if (!res.ok) {
                const err = await res.json().catch(() => ({}))
                throw new Error(err.detail || `Failed to load file: ${res.status}`)
            }
            const payload = await res.json()
            setViewContent({ name: filename, content: presentUploadPreview(payload) })
        } catch (e: any) { alert(`View failed: ${e.message}`) }
    }

    const handleDownload = async (uploadId: string, filename: string) => {
        try {
            const token = getToken()
            const res = await fetch(`${(import.meta.env.VITE_API_BASE_URL ?? '')}/api/v1/upload/${uploadId}/content`, {
                headers: token ? { Authorization: `Bearer ${token}` } : {},
            })
            if (!res.ok) throw new Error(`Download failed: ${res.status}`)
            const blob = await res.blob()
            const url = URL.createObjectURL(blob)
            const a = document.createElement('a')
            a.href = url
            a.download = filename || 'output-file'
            a.click()
            URL.revokeObjectURL(url)
        } catch (e: any) { alert(`Download failed: ${e.message}`) }
    }

    const getStatusBadge = (s: string) => {
        const map: Record<string, string> = {
            completed: 'bg-[#E3F0E6] text-[#1F6B45]',
            processing: 'bg-[#E4EAF1] text-[#3D5278]',
            pending: 'bg-[#F6F4EF] text-[#44403C]',
            failed: 'bg-[#F3E4E1] text-[#7A534E]',
        }
        return (
            <span className={`inline-block px-2 py-0.5 text-caption rounded-md font-medium ${map[s] || 'bg-[#EFEBE4] text-[#57534E]'}`}>
                {s.charAt(0).toUpperCase() + s.slice(1)}
            </span>
        )
    }

    // NEW: Stats, Pending, Analysed, Failed (dynamic)
    const pendingCount = history.filter((h) => h.status === 'pending' || h.status === 'processing').length
    const analysedCount = history.filter((h) => h.status === 'completed').length
    const failedCount = history.filter((h) => h.status === 'failed').length
    const totalCount = history.length

    return (
        <div className="space-y-6">
            <motion.div initial={{ y: 4 }} animate={{ y: 0 }} transition={{ duration: 0.15 }}
                        className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
                <div>
                    <h1 className="text-h1 text-[#1C1917]">File Upload</h1>
                    <p className="text-body text-[#57534E] mt-1">Upload diagnostic output files for analysis</p>
                </div>
                <div className="flex flex-wrap gap-2">
                    <Button onClick={() => setShowModal(true)} className="flex items-center gap-2" variant="default">
                        <Plus size={16} /> Upload Output File
                    </Button>
                </div>
            </motion.div>

            <div className="sh-card p-5">
                <div className="flex flex-col lg:flex-row lg:items-center gap-4">
                    <div className="lg:w-[210px]"><h2 className="text-sm font-semibold text-[#1C1917]">How diagnostic analysis works</h2><p className="text-xs text-[#57534E] mt-1">Three steps from output file to health result.</p></div>
                    <div className="grid sm:grid-cols-3 gap-3 flex-1">
                        {[['1','Upload','Choose the diagnostic output file. Baseline reads its machine identity.'],['2','Match asset','Confirm the detected asset, or register it if it does not exist.'],['3','Analyse','Processing runs automatically. When status is Completed, use View to open the analysis result.']].map(([n,t,d]) => <div key={n} className="rounded-lg border border-[#E7E3DC] p-3 flex gap-3"><span className="w-7 h-7 shrink-0 rounded-full bg-teal-50 text-teal-700 flex items-center justify-center text-xs font-bold">{n}</span><div><div className="text-sm font-semibold text-[#1C1917]">{t}</div><div className="text-xs text-[#57534E] mt-0.5">{d}</div></div></div>)}
                    </div>
                </div>
            </div>

            {/* Stats */}
            <div className="grid grid-cols-2 xl:grid-cols-4 gap-4">
                <div className="sh-card flex h-full flex-col p-4">
                    <div className="text-[13px] text-[#57534E]">Total uploads</div>
                    <div className="mt-1 text-[22px] font-semibold tabular-nums text-[#1C1917]">{totalCount}</div>
                </div>
                <div className="sh-card flex h-full flex-col p-4">
                    <div className="text-[13px] text-[#57534E]">Pending analysis</div>
                    <div className="mt-1 text-[22px] font-semibold tabular-nums text-[#A6854A]">{pendingCount}</div>
                </div>
                <div className="sh-card flex h-full flex-col p-4">
                    <div className="text-[13px] text-[#57534E]">Analysed</div>
                    <div className="mt-1 text-[22px] font-semibold tabular-nums text-[#4E8A66]">{analysedCount}</div>
                </div>
                <div className="sh-card flex h-full flex-col p-4">
                    <div className="text-[13px] text-[#57534E]">Failed</div>
                    <div className="mt-1 text-[22px] font-semibold tabular-nums text-[#A35D58]">{failedCount}</div>
                </div>
            </div>

            {matching && (
                <div className="flex items-center gap-3 bg-[#EFF6FF] border border-[#BFDBFE] rounded-lg p-4">
                    <Loader2 size={18} className="animate-spin text-[#3B82F6]" />
                    <p className="text-body-sm text-[#1D4ED8]">Searching for matching asset by Machine ID...</p>
                </div>
            )}

            <AnimatePresence>
                {queue.length > 0 && (
                    <motion.div initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: 'auto' }}
                                exit={{ opacity: 0, height: 0 }} className="sh-card overflow-hidden">
                        <div className="flex items-center justify-between px-5 py-3 bg-[#F7F5F2] border-b border-[#EFEBE4]">
                            <span className="text-sm font-medium text-[#1C1917]">Upload Queue ({queue.length})</span>
                            <button onClick={() => setQueue([])} className="text-caption text-[#EF4444] hover:underline">Clear all</button>
                        </div>
                        <AnimatePresence mode="popLayout">
                            {queue.map((item) => (
                                <QueueItem key={item.id} item={item} onRemove={(id) => setQueue((prev) => prev.filter((q) => q.id !== id))} />
                            ))}
                        </AnimatePresence>
                    </motion.div>
                )}
            </AnimatePresence>

            {/* Upload History */}
            <div className="sh-card overflow-hidden">
                <div className="sh-table-toolbar">
                    <h2 className="text-h2 text-[#1C1917]">Upload history</h2>
                    <button onClick={loadHistory} className="p-1.5 rounded-md text-[#57534E] hover:bg-[#EFEBE4]">
                        <RefreshCw size={15} />
                    </button>
                </div>

                {historyLoading ? (
                    <div className="flex items-center justify-center h-32">
                        <Loader2 size={24} className="animate-spin text-accent" />
                    </div>
                ) : history.length === 0 ? (
                    <div className="text-center py-16">
                        <CloudUpload size={48} className="mx-auto text-[#CBD5E1] mb-4" />
                        <h3 className="text-h3 text-[#1C1917] mb-2">No uploads yet</h3>
                        <p className="text-body text-[#57534E] mb-4">Upload your first diagnostic output file to get started</p>
                        <Button onClick={() => setShowModal(true)} className="inline-flex items-center gap-2" variant="default">
                            <Plus size={16} /> Upload Output File
                        </Button>
                    </div>
                ) : (
                    <div className="overflow-x-auto">
                    <table className="sh-table min-w-[760px]">
                        <thead>
                        <tr>
                            {['File Name', 'Size', 'Status', 'Anchored To', 'Client', 'Uploaded', 'Actions'].map((h) => (
                                <th key={h}>{h}</th>
                            ))}
                        </tr>
                        </thead>
                        <tbody>
                        {history.map((record) => (
                            <tr key={record.upload_id}>
                                <td>
                                    <div className="flex items-center gap-2">
                                        <FileText size={14} className="shrink-0 text-[#6B6560]" />
                                        <span className="text-[#1C1917] text-xs truncate max-w-[180px]">
                                            {record.original_name || 'output file'}
                                        </span>
                                    </div>
                                </td>
                                <td className="text-[#57534E]">{formatFileSize(record.file_size)}</td>
                                <td>{getStatusBadge(record.status)}</td>
                                <td className="text-[#57534E]">
                                    {record.asset_hostname ? (
                                        <button onClick={() => navigate(`/assets/${record.asset_id}`)}
                                                className="text-[#9C4221] hover:underline flex items-center gap-1">
                                            <Server size={11} /> {record.asset_hostname}
                                        </button>
                                    ) : (
                                        <button type="button" onClick={() => openAssign(record)} className="text-xs font-medium text-[#9C4221] hover:underline">Match asset</button>
                                    )}
                                </td>
                                <td className="text-[#57534E]">
                                    {record.client_name ? (
                                        <span className="font-medium text-[#1C1917]">{record.client_name}</span>
                                    ) : (
                                        <span className="text-[#6B6560]">-</span>
                                    )}
                                </td>
                                <td className="whitespace-nowrap text-[#6B6560]">{timeAgo(record.created_at)}</td>
                                <td className="whitespace-nowrap">
                                    <div className="flex items-center gap-1">
                                        <button onClick={() => handleView(record.upload_id, record.original_name)}
                                                title="View file" className="p-1.5 rounded-md text-[#57534E] hover:bg-[#EFEBE4] hover:text-[#1C1917]">
                                            <Eye size={14} />
                                        </button>
                                        <button onClick={() => handleDownload(record.upload_id, record.original_name)}
                                                title="Download file" className="p-1.5 rounded-md text-[#57534E] hover:bg-[#EFEBE4] hover:text-[#1C1917]">
                                            <Download size={14} />
                                        </button>
                                        {/* Run Analysis for pending/processing files */}
                                        {(record.status === 'pending' || record.status === 'processing') && (
                                            <button onClick={() => handleRunCheck(record.upload_id, record.original_name)}
                                                    title="Run Analysis" className="flex items-center gap-1 px-2 py-1 rounded-md text-xs font-medium text-white bg-[#9C4221] hover:bg-[#7C341A] transition-colors">
                                                <Activity size={12} /> Run Analysis
                                            </button>
                                        )}
                                        {/* Rerun Analysis for failed files */}
                                        {record.status === 'failed' && (
                                            <button onClick={() => handleRunCheck(record.upload_id, record.original_name)}
                                                    title="Rerun Analysis" className="flex items-center gap-1 px-2 py-1 rounded-md text-xs font-medium text-white bg-[#EF4444] hover:bg-[#DC2626] transition-colors">
                                                <Activity size={12} /> Rerun Analysis
                                            </button>
                                        )}
                                        {/* Report button for analysed files */}
                                        {record.status === 'completed' && (
                                            <button onClick={() => navigate(`/upload/${record.upload_id}/results`)}
                                                    title="View report" className="p-1.5 rounded-md text-[#57534E] hover:bg-[#EFEBE4] hover:text-[#1C1917]">
                                                <FileText size={14} />
                                            </button>
                                        )}
                                        <button onClick={() => setDeleteTarget(record)}
                                                title="Delete" className="p-1.5 rounded-md text-[#57534E] hover:bg-[#FEF2F2] hover:text-[#EF4444]">
                                            <Trash2 size={14} />
                                        </button>
                                    </div>
                                </td>
                            </tr>
                        ))}
                        </tbody>
                    </table>
                    </div>
                )}
            </div>

            {/* File View Modal */}
            <AnimatePresence>
                {viewContent && (
                    <div className="fixed z-[500] flex items-center justify-center p-4" style={{ top: 0, left: 0, right: 0, bottom: 0 }}>
                        <div className="fixed bg-black/50 " style={{ top: 0, left: 0, right: 0, bottom: 0 }} onClick={() => setViewContent(null)} />
                        <motion.div initial={{ scale: 0.95, opacity: 0 }} animate={{ scale: 1, opacity: 1 }}
                                    className="relative bg-white rounded-card shadow-modal w-full max-w-[800px] max-h-[80vh] overflow-hidden z-10">
                            <div className="flex items-center justify-between px-6 py-4 border-b border-[#EFEBE4]">
                                <h2 className="text-h2 text-[#1C1917] truncate">{viewContent.name}</h2>
                                <button onClick={() => setViewContent(null)} className="p-1.5 rounded-md text-[#6B6560] hover:bg-[#EFEBE4]"><X size={18} /></button>
                            </div>
                            <div className="overflow-auto max-h-[calc(80vh-70px)] p-6">
                                <pre data-testid="upload-file-preview" className="max-w-full font-mono text-xs text-[#1C1917] whitespace-pre-wrap break-words leading-relaxed">{viewContent.content}</pre>
                            </div>
                        </motion.div>
                    </div>
                )}
            </AnimatePresence>

            <UploadModal isOpen={showModal} onClose={() => setShowModal(false)} onProceed={handleProceed} />

            {/* Analysis Modal */}
            {analysisModal && (
                <AnalysisModal
                    isOpen={analysisModal.open}
                    uploadId={analysisModal.uploadId}
                    fileName={analysisModal.fileName}
                    onClose={() => setAnalysisModal(null)}
                    onComplete={(result) => handleAnalysisComplete(analysisModal.uploadId, result)}
                />
            )}

            {/* Delete Confirm Modal */}
            <AnimatePresence>
                {deleteTarget && (
                    <div className="fixed z-[520] flex items-center justify-center p-4" style={{ top: 0, left: 0, right: 0, bottom: 0 }}>
                        <div className="fixed bg-black/50 " style={{ top: 0, left: 0, right: 0, bottom: 0 }} onClick={() => { setDeleteTarget(null); setDeleteNameInput(''); setDeleteConfirmInput('') }} />
                        <motion.div initial={{ scale: 0.95, opacity: 0 }} animate={{ scale: 1, opacity: 1 }}
                                    className="relative bg-white rounded-card shadow-modal w-full max-w-[480px] z-10 p-6">
                            <div className="flex items-center gap-3 mb-4">
                                <div className="w-10 h-10 rounded-full bg-[#FEF2F2] flex items-center justify-center flex-shrink-0">
                                    <Trash2 size={18} className="text-[#EF4444]" />
                                </div>
                                <h2 className="text-h2 text-[#1C1917]">Delete Upload</h2>
                            </div>
                            <p className="text-body text-[#57534E] mb-5">This will permanently delete the output file, its stored analysis, and all alerts generated from that file. The asset health summary will be recalculated from the remaining evidence. This action cannot be undone.</p>
                            <div className="space-y-3 p-4 bg-[#FEF2F2] border border-[#FECACA] rounded-lg mb-5">
                                <div>
                                    <label className="text-xs font-medium text-[#B91C1C] mb-1 block">Type the file name <strong>{deleteTarget.original_name}</strong> to confirm</label>
                                    <Input type="text" className="w-full" placeholder={deleteTarget.original_name}
                                           value={deleteNameInput} onChange={(e) => setDeleteNameInput(e.target.value)} />
                                </div>
                                <div>
                                    <label className="text-xs font-medium text-[#B91C1C] mb-1 block">Type <strong>delete</strong> to confirm</label>
                                    <Input type="text" className="w-full" placeholder="delete"
                                           value={deleteConfirmInput} onChange={(e) => setDeleteConfirmInput(e.target.value)} />
                                </div>
                            </div>
                            <div className="flex items-center justify-end gap-3">
                                <Button onClick={() => { setDeleteTarget(null); setDeleteNameInput(''); setDeleteConfirmInput('') }} variant="ghost">Cancel</Button>
                                <button onClick={handleDelete}
                                        disabled={deleteNameInput !== deleteTarget.original_name || deleteConfirmInput !== 'delete' || deleteLoading}
                                        className="flex items-center gap-2 px-4 py-2 rounded-button text-sm font-medium text-white bg-[#EF4444] hover:bg-[#DC2626] disabled:opacity-40 disabled:cursor-not-allowed transition-colors">
                                    {deleteLoading ? <Loader2 size={14} className="animate-spin" /> : <Trash2 size={14} />}
                                    Delete Upload
                                </button>
                            </div>
                        </motion.div>
                    </div>
                )}
            </AnimatePresence>

            {assignTarget && (
                <div className="fixed z-[520] flex items-center justify-center" style={{ top: 0, left: 0, right: 0, bottom: 0 }}>
                    <div className="fixed bg-black/50" style={{ top: 0, left: 0, right: 0, bottom: 0 }} onClick={() => setAssignTarget(null)} />
                    <div className="relative z-10 mx-4 w-full max-w-[480px] rounded-card bg-white p-6">
                        <h2 className="text-h2 text-[#1C1917]">Match asset</h2>
                        <p className="mt-1 text-sm text-[#57534E]">Choose the asset for {assignTarget.original_name}. A completed analysis updates that asset and its client score immediately.</p>
                        <div className="mt-4">
                            <AppSelect className="w-full" triggerClassName="!w-full" aria-label="Asset" value={assignAssetId} onValueChange={setAssignAssetId} placeholder={inventoryLoading ? 'Loading assets...' : 'Select asset'} options={inventory.map((asset) => ({ value: asset.id, label: asset.machine_id ? `${asset.hostname} · ${asset.machine_id}` : asset.hostname }))} />
                        </div>
                        <div className="mt-5 flex justify-end gap-2">
                            <Button variant="ghost" onClick={() => setAssignTarget(null)}>Cancel</Button>
                            <Button variant="default" disabled={!assignAssetId || assigning} onClick={confirmAssign}>{assigning ? 'Matching...' : 'Match and update score'}</Button>
                        </div>
                    </div>
                </div>
            )}

            <AssetMatchModal
                isOpen={showMatchModal}
                parsed={pendingUpload?.parsed || {}}
                matchedAsset={matchedAsset}
                noMatch={noMatch}
                assets={inventory}
                pickedId={pickedAssetId}
                assetsLoading={inventoryLoading}
                onPick={setPickedAssetId}
                onConfirm={handleMatchConfirm}
                onReject={handleMatchReject}
                onCancel={() => { setShowMatchModal(false); setPendingUpload(null) }}
            />
        </div>
    )
}

export default Upload