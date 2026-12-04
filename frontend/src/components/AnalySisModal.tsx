import { useState, useEffect, useCallback } from 'react'
import { healthGradeLabel, healthSeverityTextClass } from '@/utils/healthSeverity'
import type { FC } from 'react'
import { useNavigate } from 'react-router-dom'
import { motion, AnimatePresence } from 'framer-motion'
import {
    Loader2, CheckCircle2, XCircle, FileSearch,
    X, ArrowRight, RotateCcw, 
} from 'lucide-react'

const API_BASE = (import.meta.env.VITE_API_BASE_URL ?? '')

function getToken(): string {
    return localStorage.getItem('baseline_token') || ''
}

async function apiFetch(path: string, options: RequestInit = {}) {
    const token = getToken()
    const res = await fetch(`${API_BASE}${path}`, {
        ...options,
        headers: {
            'Content-Type': 'application/json',
            ...(token ? { Authorization: `Bearer ${token}` } : {}),
            ...(options.headers || {}),
        },
    })
    if (!res.ok) {
        const err = await res.json().catch(() => ({}))
        throw new Error(err.detail || `Request failed: ${res.status}`)
    }
    return res.json()
}

// ─── Types ─────────────────────────────────────────────────────────

type ModalState = 'analyzing' | 'completed' | 'failed'

interface AnalysisModalProps {
    isOpen: boolean
    uploadId: string
    fileName: string
    onClose: () => void
    onComplete: (result: { status: string; overall_health_score: number; overall_status: string }) => void
}

// ─── Component ─────────────────────────────────────────────────────

const AnalysisModal: FC<AnalysisModalProps> = ({ isOpen, uploadId, fileName, onClose, onComplete }) => {
    const navigate = useNavigate()
    const [state, setState] = useState<ModalState>('analyzing')
    const [error, setError] = useState('')
    const [result, setResult] = useState<any>(null)
    const [dots, setDots] = useState('')

    // Animate dots during analysis
    useEffect(() => {
        if (state !== 'analyzing') return
        const interval = setInterval(() => {
            setDots((prev) => (prev.length >= 3 ? '' : prev + '.'))
        }, 500)
        return () => clearInterval(interval)
    }, [state])

    // Run analysis when modal opens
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
                    onComplete({
                        status: data.status,
                        overall_health_score: data.overall_health_score,
                        overall_status: data.overall_status,
                    })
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

    const handleViewResults = useCallback(() => {
        onClose()
        navigate(`/upload/${uploadId}/results`)
    }, [navigate, uploadId, onClose])

    const handleTryAgain = useCallback(() => {
        setState('analyzing')
        setError('')
        apiFetch(`/api/v1/analysis/upload/${uploadId}/analyze`, { method: 'POST' })
            .then((data) => {
                if (data.status === 'completed') {
                    setResult(data)
                    setState('completed')
                    onComplete({
                        status: data.status,
                        overall_health_score: data.overall_health_score,
                        overall_status: data.overall_status,
                    })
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
    }, [uploadId, onComplete])

    if (!isOpen) return null

    return (
        <AnimatePresence>
            {isOpen && (
                <motion.div
                    className="fixed inset-0 z-[500] flex items-center justify-center p-4"
                    initial={{ opacity: 0 }}
                    animate={{ opacity: 1 }}
                    exit={{ opacity: 0 }}
                >
                    {/* Backdrop */}
                    <motion.div
                        className="absolute inset-0 bg-black/40 "
                        onClick={state !== 'analyzing' ? onClose : undefined}
                        initial={{ opacity: 0 }}
                        animate={{ opacity: 1 }}
                    />

                    {/* Modal */}
                    <motion.div
                        className="relative bg-white rounded-xl shadow-2xl w-full max-w-md overflow-hidden"
                        initial={{ scale: 0.9, opacity: 0, y: 20 }}
                        animate={{ scale: 1, opacity: 1, y: 0 }}
                        exit={{ scale: 0.9, opacity: 0, y: 20 }}
                        transition={{ type: 'spring', damping: 25, stiffness: 300 }}
                    >
                        {/* Close button */}
                        {state !== 'analyzing' && (
                            <button
                                onClick={onClose}
                                className="absolute top-3 right-3 p-1.5 rounded-lg text-[#6B6560] hover:text-[#1C1917] hover:bg-[#EFEBE4] transition-colors z-10"
                            >
                                <X size={18} />
                            </button>
                        )}

                        {/* ─── ANALYZING STATE ─── */}
                        {state === 'analyzing' && (
                            <div className="p-8 text-center">
                                <motion.div
                                    className="w-20 h-20 mx-auto mb-5 rounded-full bg-[#E0F2FE] flex items-center justify-center"
                                    animate={{ rotate: 360 }}
                                    transition={{ duration: 2, repeat: Infinity, ease: 'linear' }}
                                >
                                    <FileSearch size={36} className="text-[#0284C7]" />
                                </motion.div>

                                <h3 className="text-h2 text-[#1C1917] mb-2">
                                    Analysing{dots}
                                </h3>
                                <p className="text-body text-[#57534E] mb-1">
                                    Parsing diagnostic output for
                                </p>
                                <p className="text-body-sm text-[#9C4221] bg-[#FBF6F2] rounded-md px-3 py-1 inline-block max-w-full truncate">
                                    {fileName}
                                </p>

                                <div className="mt-6 flex items-center justify-center gap-2 text-caption text-[#6B6560]">
                                    <Loader2 size={14} className="animate-spin text-[#9C4221]" />
                                    Extracting metrics from output file
                                </div>

                                {/* Progress bar animation */}
                                <div className="mt-4 h-1.5 bg-[#EFEBE4] rounded-full overflow-hidden">
                                    <motion.div
                                        className="h-full bg-gradient-to-r from-[#9C4221] to-[#B85A32] rounded-full"
                                        initial={{ width: '0%' }}
                                        animate={{ width: ['0%', '60%', '80%', '95%'] }}
                                        transition={{ duration: 8, times: [0, 0.3, 0.6, 1], ease: 'easeInOut' }}
                                    />
                                </div>
                            </div>
                        )}

                        {/* ─── COMPLETED STATE ─── */}
                        {state === 'completed' && (
                            <div className="p-8 text-center">
                                <motion.div
                                    className="w-20 h-20 mx-auto mb-5 rounded-full bg-[#DCFCE7] flex items-center justify-center"
                                    initial={{ scale: 0 }}
                                    animate={{ scale: 1 }}
                                    transition={{ type: 'spring', damping: 12, stiffness: 200 }}
                                >
                                    <CheckCircle2 size={40} className="text-[#16A34A]" />
                                </motion.div>

                                <h3 className="text-h2 text-[#1C1917] mb-2">Analysis Complete</h3>
                                <p className="text-body text-[#57534E] mb-4">
                                    Successfully parsed diagnostic output
                                </p>

                                {/* Score display */}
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
                                                <div className="text-caption text-[#57534E] mt-0.5">Status</div>
                                            </div>
                                            <div className="w-px h-10 bg-[#E7E3DC]" />
                                            <div className="text-center">
                                                <div className="text-lg font-semibold text-[#1C1917]">{result.os_type || 'AIX'}</div>
                                                <div className="text-caption text-[#57534E] mt-0.5">OS Type</div>
                                            </div>
                                        </div>
                                    </div>
                                )}

                                <div className="flex flex-col gap-2">
                                    <button
                                        onClick={handleViewResults}
                                        className="w-full py-2.5 px-4 rounded-button bg-[#9C4221] text-white font-medium text-sm flex items-center justify-center gap-2 hover:bg-[#7C341A] transition-colors"
                                    >
                                        <ArrowRight size={16} />
                                        View Results
                                    </button>
                                    <button
                                        onClick={onClose}
                                        className="w-full py-2.5 px-4 rounded-button border border-[#E7E3DC] text-[#57534E] font-medium text-sm hover:bg-[#F7F5F2] transition-colors"
                                    >
                                        Close
                                    </button>
                                </div>
                            </div>
                        )}

                        {/* ─── FAILED STATE ─── */}
                        {state === 'failed' && (
                            <div className="p-8 text-center">
                                <motion.div
                                    className="w-20 h-20 mx-auto mb-5 rounded-full bg-[#FEF2F2] flex items-center justify-center"
                                    initial={{ scale: 0 }}
                                    animate={{ scale: 1 }}
                                    transition={{ type: 'spring', damping: 12, stiffness: 200 }}
                                >
                                    <XCircle size={40} className="text-[#DC2626]" />
                                </motion.div>

                                <h3 className="text-h2 text-[#1C1917] mb-2">Analysis Failed</h3>
                                <p className="text-body text-[#57534E] mb-3">
                                    Could not parse the diagnostic output
                                </p>

                                {error && (
                                    <div className="bg-[#FEF2F2] border border-[#FECACA] rounded-lg p-3 mb-5 text-left">
                                        <p className="text-sm text-[#B91C1C]">{error}</p>
                                    </div>
                                )}

                                <div className="flex flex-col gap-2">
                                    <button
                                        onClick={handleTryAgain}
                                        className="w-full py-2.5 px-4 rounded-button bg-[#9C4221] text-white font-medium text-sm flex items-center justify-center gap-2 hover:bg-[#7C341A] transition-colors"
                                    >
                                        <RotateCcw size={16} />
                                        Try Again
                                    </button>
                                    <button
                                        onClick={onClose}
                                        className="w-full py-2.5 px-4 rounded-button border border-[#E7E3DC] text-[#57534E] font-medium text-sm hover:bg-[#F7F5F2] transition-colors"
                                    >
                                        Cancel
                                    </button>
                                </div>
                            </div>
                        )}
                    </motion.div>
                </motion.div>
            )}
        </AnimatePresence>
    )
}

export default AnalysisModal
