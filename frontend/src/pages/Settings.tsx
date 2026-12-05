import { apiFetch } from '@/utils/api'
import { useState, useEffect, useCallback } from 'react'
import type { FC } from 'react'
import { motion, AnimatePresence } from 'framer-motion'
import {
    User, Building2, Bell, SlidersHorizontal, Plug, Shield, ListChecks,
    X, Check, XCircle, Save, Camera, Eye, EyeOff, TestTube,
    CheckCircle2, Loader2,
} from 'lucide-react'
import { useAuth } from '@/contexts/AuthContext'
import PageHeader from '@/components/PageHeader'
import AppSelect from '@/components/AppSelect'
import PrivacyConsents from '@/components/PrivacyConsents'
import OrganizationTab from '@/components/settings/OrganizationTab'
import IntegrationsTab from '@/components/settings/IntegrationsTab'
import SecurityTab from '@/components/settings/SecurityTab'
import MyDataExport from '@/components/settings/MyDataExport'
import MfaPanel from '@/components/settings/MfaPanel'
import AssessmentTab from '@/components/settings/AssessmentTab'
import CollectionTab from '@/components/settings/CollectionTab'
import { BrandingSettings, NotificationTemplateSettings, ReportTemplateSettings, RulebookSettings } from '@/components/settings/Customisation'
import { AIX_HEALTH_CATEGORIES, catalogueLow } from '@/config/healthCatalog'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Avatar, AvatarFallback, avatarRadiusClass } from '@/components/ui/avatar'




// ─── Toast ───────────────────────────────────────────────────────

const Toast: FC<{ message: string; type?: 'success' | 'error'; onClose: () => void }> = ({ message, type = 'success', onClose }) => {
    const bg = type === 'success' ? 'bg-[#ECFDF5] border-[#A7F3D0] text-[#047857]' : 'bg-[#FEF2F2] border-[#FECACA] text-[#B91C1C]'
    return (
        <motion.div initial={{ x: 100, opacity: 0 }} animate={{ x: 0, opacity: 1 }} exit={{ x: 100, opacity: 0 }}
                    transition={{ duration: 0.3, ease: 'easeOut' }}
                    className={`fixed top-16 right-4 z-[8000] px-4 py-3 rounded-lg border shadow-lg flex items-center gap-2 ${bg}`}>
            {type === 'success' ? <CheckCircle2 size={16} /> : <XCircle size={16} />}
            <span className="text-sm font-medium">{message}</span>
            <button onClick={onClose} className="ml-2 hover:opacity-70"><X size={14} /></button>
        </motion.div>
    )
}

const SectionHeader: FC<{ title: string }> = ({ title }) => (
    <h3 className="text-sm font-semibold text-[#1C1917] mb-3 pb-2 border-b border-[#EFEBE4]">{title}</h3>
)

const FormInput: FC<{ label: string; value: string; onChange?: (v: string) => void; type?: string; placeholder?: string; readOnly?: boolean }> =
    ({ label, value, onChange, type = 'text', placeholder, readOnly }) => (
        <div className="mb-4">
            <label className="sh-label">{label}</label>
            <input type={type} className={`sh-input w-full ${readOnly ? 'bg-[#F7F5F2] text-[#57534E] cursor-not-allowed' : ''}`}
                   value={value} onChange={onChange ? (e) => onChange(e.target.value) : undefined}
                   placeholder={placeholder} readOnly={readOnly} />
        </div>
    )

const FormSelect: FC<{ label: string; value: string; onChange: (v: string) => void; options: { value: string; label: string }[] }> =
    ({ label, value, onChange, options }) => (
        <div className="mb-4">
            <label className="sh-label">{label}</label>
            <AppSelect className="w-full" aria-label={label} value={value} onValueChange={onChange} options={options} />
        </div>
    )

const ToggleField: FC<{ label: string; description?: string; enabled: boolean; onChange: () => void }> =
    ({ label, description, enabled, onChange }) => (
        <div className="flex items-center justify-between py-3">
            <div>
                <div className="text-sm font-medium text-[#1C1917]">{label}</div>
                {description && <div className="text-xs text-[#57534E]">{description}</div>}
            </div>
            <button onClick={onChange}
                    className={`relative w-11 h-6 rounded-full transition-colors duration-150 flex-shrink-0 ${enabled ? 'bg-accent' : 'bg-[#CBD5E1]'}`}>
                <div className={`absolute top-[2px] w-5 h-5 rounded-full bg-white shadow transition-all duration-150 ${enabled ? 'left-[22px]' : 'left-[2px]'}`} />
            </button>
        </div>
    )

const FieldSkeleton: FC = () => (
    <div className="mb-4 animate-pulse">
        <div className="h-3 w-24 bg-[#E7E3DC] rounded mb-2" />
        <div className="h-9 w-full bg-[#EFEBE4] rounded-lg" />
    </div>
)

const SaveButton: FC<{ saving: boolean; onClick: () => void; label?: string }> = ({ saving, onClick, label = 'Save Changes' }) => (
    <Button onClick={onClick} disabled={saving} className="flex items-center gap-2" variant="default">
        {saving ? <Loader2 size={14} className="animate-spin" /> : <Save size={14} />}{label}
    </Button>
)

const PasswordStrength: FC<{ password: string }> = ({ password }) => {
    const checks = [password.length >= 8, /[A-Z]/.test(password), /[a-z]/.test(password), /\d/.test(password), /[^A-Za-z0-9]/.test(password)]
    const strength = checks.filter(Boolean).length
    const color = strength <= 2 ? '#EF4444' : strength <= 3 ? '#F59E0B' : '#10B981'
    const label = strength <= 2 ? 'Weak' : strength <= 3 ? 'Medium' : strength <= 4 ? 'Strong' : 'Very Strong'
    return (
        <div className="mt-2 space-y-2">
            <div className="flex items-center gap-2">
                <div className="flex-1 h-1.5 bg-[#EFEBE4] rounded-full overflow-hidden">
                    <div className="h-full rounded-full transition-all duration-300" style={{ width: `${(strength / 5) * 100}%`, backgroundColor: color }} />
                </div>
                <span className="text-xs font-medium" style={{ color }}>{label}</span>
            </div>
            <div className="grid grid-cols-2 gap-1">
                {['8+ characters', 'Uppercase letter', 'Lowercase letter', 'Number', 'Special character'].map((req, i) => (
                    <div key={req} className={`flex items-center gap-1 text-xs ${checks[i] ? 'text-[#047857]' : 'text-[#6B6560]'}`}>
                        {checks[i] ? <Check size={10} /> : <X size={10} />} {req}
                    </div>
                ))}
            </div>
        </div>
    )
}

interface TabDef { id: string; label: string; icon: typeof User; roles?: string[] }
const tabs: TabDef[] = [
    { id: 'profile', label: 'Profile', icon: User },
    { id: 'organization', label: 'General', icon: Building2, roles: ['PLATFORM_ADMIN', 'CLIENT_ADMIN'] },
    { id: 'branding', label: 'Branding', icon: Building2, roles: ['PLATFORM_ADMIN'] },
    { id: 'rulebooks', label: 'Rulebooks', icon: ListChecks, roles: ['PLATFORM_ADMIN', 'CLIENT_ADMIN'] },
    { id: 'report-templates', label: 'Report templates', icon: ListChecks, roles: ['PLATFORM_ADMIN', 'CLIENT_ADMIN'] },
    { id: 'notifications', label: 'Notifications', icon: Bell },
    { id: 'thresholds', label: 'Thresholds', icon: SlidersHorizontal, roles: ['PLATFORM_ADMIN', 'CLIENT_ADMIN', 'OPERATOR'] },
    { id: 'assessment', label: 'Assessment', icon: ListChecks, roles: ['PLATFORM_ADMIN'] },
    { id: 'integrations', label: 'Integrations', icon: Plug, roles: ['PLATFORM_ADMIN'] },
    { id: 'security', label: 'Security', icon: Shield },
    { id: 'privacy', label: 'Privacy', icon: Shield },
    { id: 'collection', label: 'Automatic collection', icon: Bell, roles: ['PLATFORM_ADMIN', 'CLIENT_ADMIN'] },
]

// ═══════════════════════════════════════════════════════════════════
// PROFILE TAB
// ═══════════════════════════════════════════════════════════════════

const ProfileTab: FC<{ onSave: (msg: string) => void; onError: (msg: string) => void }> = ({ onSave, onError }) => {
    const { user } = useAuth()
    const [loading, setLoading] = useState(true)
    const [saving, setSaving] = useState(false)
    const [fullName, setFullName] = useState('')
    const [email, setEmail] = useState('')
    const [phone, setPhone] = useState('')
    const [jobTitle, setJobTitle] = useState('')
    const [mfaEnabled, setMfaEnabled] = useState(false)
    const [showPassword, setShowPassword] = useState(false)
    const [currentPassword, setCurrentPassword] = useState('')
    const [newPassword, setNewPassword] = useState('')
    const [confirmPassword, setConfirmPassword] = useState('')

    useEffect(() => {
        apiFetch('/api/v1/settings/profile')
            .then((data) => {
                setFullName(data.full_name || '')
                setEmail(data.email || user?.email || '')
                setPhone(data.phone || '')
                setJobTitle(data.job_title || '')
                setMfaEnabled(data.mfa_enabled ?? false)
            })
            .catch(() => { setFullName(user?.name || ''); setEmail(user?.email || '') })
            .finally(() => setLoading(false))
    }, [])

    const handleSave = async () => {
        setSaving(true)
        try {
            await apiFetch('/api/v1/settings/profile', {
                method: 'PUT',
                body: JSON.stringify({ full_name: fullName, phone, job_title: jobTitle }),
            })
            onSave('Profile saved successfully')
        } catch (e: any) { onError(e.message || 'Failed to save profile') }
        finally { setSaving(false) }
    }

    const handleChangePassword = async () => {
        if (newPassword !== confirmPassword) { onError('Passwords do not match'); return }
        setSaving(true)
        try {
            const res = await apiFetch('/api/v1/auth/change-password', {
                method: 'PUT',
                body: JSON.stringify({ old_password: currentPassword, new_password: newPassword }),
            })
            // Every other session is signed out; keep this one with the new token.
            if (res?.access_token) localStorage.setItem('baseline_token', res.access_token)
            setCurrentPassword(''); setNewPassword(''); setConfirmPassword('')
            onSave('Password changed. You have been signed out on your other devices.')
        } catch (e: any) { onError(e.message || 'Failed to change password') }
        finally { setSaving(false) }
    }

    const roleLabel: Record<string, string> = {
        PLATFORM_ADMIN: 'Platform Admin', CLIENT_ADMIN: 'Client Admin',
        OPERATOR: 'Operator', READ_ONLY: 'Read Only', AUDITOR: 'Auditor',
    }

    return (
        <div className="space-y-6">
            <div className="flex items-center gap-4 mb-6">
                <div className="relative group">
                    <Avatar size="lg" className="bg-[#171717] text-2xl font-semibold text-white">
                        <AvatarFallback className="bg-[#171717] text-2xl font-semibold text-white">
                            {fullName ? fullName.split(' ').map((n) => n[0]).join('').slice(0, 2) : '?'}
                        </AvatarFallback>
                    </Avatar>
                    <div className={`absolute inset-0 ${avatarRadiusClass.lg} bg-black/40 flex items-center justify-center opacity-0 group-hover:opacity-100 transition-opacity cursor-pointer`}>
                        <Camera size={20} className="text-white" />
                    </div>
                </div>
                <div>
                    <h2 className="text-h2 text-[#1C1917]">{fullName || 'Loading...'}</h2>
                    <div className="text-sm text-[#171717]">{email}</div>
                    {user?.role && (
                        <div className="mt-1 inline-flex items-center px-2 py-0.5 rounded-md text-xs font-medium bg-[#FEF2F2] text-[#B91C1C]">
                            {roleLabel[user.role] || user.role}
                        </div>
                    )}
                </div>
            </div>

            <SectionHeader title="Personal Information" />
            {loading ? (
                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">{[...Array(4)].map((_, i) => <FieldSkeleton key={i} />)}</div>
            ) : (
                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                    <FormInput label="Full Name" value={fullName} onChange={setFullName} placeholder="Enter your full name" />
                    <FormInput label="Email Address" value={email} readOnly />
                    <FormInput label="Phone Number" value={phone} onChange={setPhone} placeholder="+1 202 555 0142" />
                    <FormInput label="Job Title" value={jobTitle} onChange={setJobTitle} placeholder="e.g. IT Director" />
                    <FormInput label="Timezone" value="UTC" readOnly />
                    <FormInput label="Language" value="English" readOnly />
                </div>
            )}
            <div className="flex items-center justify-end pt-2 border-t border-[#EFEBE4]">
                <SaveButton saving={saving} onClick={handleSave} />
            </div>

            <SectionHeader title="Change Password" />
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <div className="relative">
                    <label className="sh-label">Current Password</label>
                    <Input type={showPassword ? 'text' : 'password'} className="w-full pr-10"
                           value={currentPassword} onChange={(e) => setCurrentPassword(e.target.value)} placeholder="Enter current password" />
                    <button onClick={() => setShowPassword(!showPassword)} className="absolute right-3 top-8 text-[#6B6560] hover:text-[#57534E]">
                        {showPassword ? <EyeOff size={16} /> : <Eye size={16} />}
                    </button>
                </div>
                <div />
                <div>
                    <label className="sh-label">New Password</label>
                    <Input type="password" className="w-full" value={newPassword}
                           onChange={(e) => setNewPassword(e.target.value)} placeholder="Enter new password" />
                    {newPassword && <PasswordStrength password={newPassword} />}
                </div>
                <div>
                    <label className="sh-label">Confirm Password</label>
                    <Input type="password" className="w-full" value={confirmPassword}
                           onChange={(e) => setConfirmPassword(e.target.value)} placeholder="Confirm new password" />
                    {confirmPassword && newPassword !== confirmPassword && <p className="text-xs text-[#EF4444] mt-1">Passwords do not match</p>}
                </div>
            </div>
            <div className="flex justify-end">
                <Button onClick={handleChangePassword} disabled={saving || !currentPassword || !newPassword || newPassword !== confirmPassword}
                        className="flex items-center gap-2" variant="outline">
                    {saving ? <Loader2 size={14} className="animate-spin" /> : <Shield size={14} />} Change Password
                </Button>
            </div>

            <SectionHeader title="Multi-Factor Authentication" />
            <MfaPanel enabled={mfaEnabled} onChange={setMfaEnabled} onSave={onSave} onError={onError} />
        </div>
    )
}

// ═══════════════════════════════════════════════════════════════════
// ORGANIZATION TAB
// ═══════════════════════════════════════════════════════════════════

// ═══════════════════════════════════════════════════════════════════
// NOTIFICATIONS TAB
// ═══════════════════════════════════════════════════════════════════

const NotificationsTab: FC<{ onSave: (msg: string) => void; onError: (msg: string) => void }> = ({ onSave, onError }) => {
    const [loading, setLoading] = useState(true)
    const [saving, setSaving] = useState(false)
    const [inPlatformEnabled, setInPlatformEnabled] = useState(true)
    const [emailEnabled, setEmailEnabled] = useState(true)
    const [webhookEnabled, setWebhookEnabled] = useState(false)
    const [emailFreq, setEmailFreq] = useState('immediate')
    const [alertNotifs, setAlertNotifs] = useState(true)
    const [healthSummaries, setHealthSummaries] = useState(true)
    const [reportAvail, setReportAvail] = useState(true)
    const [maintenanceWindows, setMaintenanceWindows] = useState(false)
    const [webhookUrl, setWebhookUrl] = useState('')

    const loadData = useCallback(() => {
        setLoading(true)
        apiFetch('/api/v1/settings/notifications')
            .then((data) => {
                setInPlatformEnabled(data.in_platform_enabled ?? true)
                setEmailEnabled(data.email_enabled ?? true)
                setWebhookEnabled(data.webhook_enabled ?? false)
                setEmailFreq(data.email_frequency || 'immediate')
                setAlertNotifs(data.alert_notifications ?? true)
                setHealthSummaries(data.health_summaries ?? true)
                setReportAvail(data.report_availability ?? true)
                setMaintenanceWindows(data.maintenance_windows ?? false)
                setWebhookUrl(data.webhook_url || '')
            })
            .catch(() => {})
            .finally(() => setLoading(false))
    }, [])

    useEffect(() => { loadData() }, [loadData])

    const handleSave = async () => {
        setSaving(true)
        try {
            await apiFetch('/api/v1/settings/notifications', {
                method: 'PUT',
                body: JSON.stringify({
                    in_platform_enabled: inPlatformEnabled,
                    email_enabled: emailEnabled,
                    webhook_enabled: webhookEnabled,
                    email_frequency: emailFreq,
                    alert_notifications: alertNotifs,
                    health_summaries: healthSummaries,
                    report_availability: reportAvail,
                    maintenance_windows: maintenanceWindows,
                    webhook_url: webhookUrl || null,
                }),
            })
            onSave('Notification settings saved')
        } catch (e: any) { onError(e.message || 'Failed to save notification settings') }
        finally { setSaving(false) }
    }

    if (loading) return (
        <div className="space-y-4 animate-pulse">
            {[...Array(3)].map((_, i) => (
                <div key={i} className="bg-[#F7F5F2] rounded-lg p-5 border border-[#E7E3DC]">
                    <div className="h-4 w-48 bg-[#E7E3DC] rounded mb-2" /><div className="h-3 w-full bg-[#EFEBE4] rounded" />
                </div>
            ))}
        </div>
    )

    return (
        <div className="space-y-6">
            <div className="bg-[#F7F5F2] rounded-lg p-5 border border-[#E7E3DC]">
                <ToggleField label="In-Platform Notifications" description="Receive notifications within the Baseline dashboard"
                             enabled={inPlatformEnabled} onChange={() => setInPlatformEnabled(!inPlatformEnabled)} />
                <AnimatePresence>
                    {inPlatformEnabled && (
                        <motion.div initial={{ height: 0, opacity: 0 }} animate={{ height: 'auto', opacity: 1 }}
                                    exit={{ height: 0, opacity: 0 }} transition={{ duration: 0.25 }} className="overflow-hidden">
                            <div className="mt-3 pt-3 border-t border-[#E7E3DC] space-y-2">
                                <ToggleField label="Alert Notifications" description="Critical and warning alerts" enabled={alertNotifs} onChange={() => setAlertNotifs(!alertNotifs)} />
                                <ToggleField label="Health Check Summaries" description="Periodic health status updates" enabled={healthSummaries} onChange={() => setHealthSummaries(!healthSummaries)} />
                                <ToggleField label="Report Availability" description="When scheduled reports are ready" enabled={reportAvail} onChange={() => setReportAvail(!reportAvail)} />
                                <ToggleField label="Maintenance Windows" description="Scheduled maintenance events" enabled={maintenanceWindows} onChange={() => setMaintenanceWindows(!maintenanceWindows)} />
                            </div>
                        </motion.div>
                    )}
                </AnimatePresence>
            </div>

            <div className="bg-[#F7F5F2] rounded-lg p-5 border border-[#E7E3DC]">
                <ToggleField label="Email Notifications" description="Receive notifications via email"
                             enabled={emailEnabled} onChange={() => setEmailEnabled(!emailEnabled)} />
                <AnimatePresence>
                    {emailEnabled && (
                        <motion.div initial={{ height: 0, opacity: 0 }} animate={{ height: 'auto', opacity: 1 }}
                                    exit={{ height: 0, opacity: 0 }} transition={{ duration: 0.25 }} className="overflow-hidden">
                            <div className="mt-3 pt-3 border-t border-[#E7E3DC]">
                                <FormSelect label="Email Frequency" value={emailFreq} onChange={setEmailFreq} options={[
                                    { value: 'immediate', label: 'Immediate' }, { value: 'hourly', label: 'Hourly Digest' },
                                    { value: 'daily', label: 'Daily Digest' }, { value: 'weekly', label: 'Weekly Digest' },
                                ]} />
                            </div>
                        </motion.div>
                    )}
                </AnimatePresence>
            </div>

            <div className="bg-[#F7F5F2] rounded-lg p-5 border border-[#E7E3DC]">
                <ToggleField label="Webhook Notifications" description="Send real-time notifications to external systems"
                             enabled={webhookEnabled} onChange={() => setWebhookEnabled(!webhookEnabled)} />
                <AnimatePresence>
                    {webhookEnabled && (
                        <motion.div initial={{ height: 0, opacity: 0 }} animate={{ height: 'auto', opacity: 1 }}
                                    exit={{ height: 0, opacity: 0 }} transition={{ duration: 0.25 }} className="overflow-hidden">
                            <div className="mt-3 pt-3 border-t border-[#E7E3DC] space-y-4">
                                <FormInput label="Webhook URL" value={webhookUrl} onChange={setWebhookUrl} type="url" placeholder="https://hooks.example.com/baseline" />
                                <Button className="text-sm flex items-center gap-2" variant="outline"><TestTube size={14} /> Test Webhook</Button>
                            </div>
                        </motion.div>
                    )}
                </AnimatePresence>
            </div>

            <div className="flex items-center justify-end pt-4 border-t border-[#EFEBE4]">
                <SaveButton saving={saving} onClick={handleSave} label="Save Notification Settings" />
            </div>
        </div>
    )
}

// ═══════════════════════════════════════════════════════════════════
// THRESHOLDS TAB, system-type defaults inherited by individual assets
// ═══════════════════════════════════════════════════════════════════

const ThresholdsTab: FC<{ onSave: () => void }> = ({ onSave }) => {
    type MetricThreshold = { metric_name: string; label?: string; warning_threshold: number; critical_threshold: number; low_threshold?: number | null; unit?: string; direction?: 'above'|'below'; enabled: boolean }
    type CategoryThreshold = { category: string; metrics: MetricThreshold[] }
    type SystemTypeOption = { code: string; label: string }

    const [systemTypes, setSystemTypes] = useState<SystemTypeOption[]>([])
    const [systemType, setSystemType] = useState('AIX')
    const [categories, setCategories] = useState<CategoryThreshold[]>([])
    const [openCategory, setOpenCategory] = useState('cpu_processor')
    const [loading, setLoading] = useState(true)
    const [saving, setSaving] = useState(false)
    const [error, setError] = useState('')
    const [overallLowScore, setOverallLowScore] = useState(85)
    const [overallWarningScore, setOverallWarningScore] = useState(70)
    const [overallCriticalScore, setOverallCriticalScore] = useState(40)

    const seed = (): CategoryThreshold[] => systemType === 'AIX' ? AIX_HEALTH_CATEGORIES.map(cat => ({
        category: cat.key,
        metrics: cat.defaultMetrics.map(m => ({ metric_name:m.key, label:m.label, low_threshold: catalogueLow(m.warning, m.critical), warning_threshold:m.warning, critical_threshold:m.critical, unit:m.unit || '', direction:'above' as const, enabled:true })),
    })) : []

    useEffect(() => {
        ;(async () => {
            try {
                const data = await apiFetch('/api/v1/system-types/')
                const list = (data?.items || data || []) as SystemTypeOption[]
                setSystemTypes(list)
                if (list.length && !list.some(t => t.code === 'AIX')) setSystemType(list[0].code)
            } catch { setSystemTypes([{code:'AIX',label:'IBM AIX'}]) }
        })()
    }, [])

    useEffect(() => {
        let cancelled = false
        setLoading(true); setError('')
        ;(async () => {
            try {
                const data = await apiFetch(`/api/v1/settings/thresholds/defaults?system_type=${encodeURIComponent(systemType)}`)
                const existing: CategoryThreshold[] = data?.categories || []
                const base = seed()
                const merged = systemType === 'AIX' ? base.map(cat => {
                    const saved = existing.find(c => c.category === cat.category)
                    if (!saved) return cat
                    const byName = new Map(saved.metrics.map(m => [m.metric_name, m]))
                    return { ...cat, metrics: cat.metrics.map(m => {
                        const savedMetric = byName.get(m.metric_name)
                        if (!savedMetric) return m
                        return { ...m, ...savedMetric, warning_threshold: savedMetric.warning_threshold ?? m.warning_threshold, critical_threshold: savedMetric.critical_threshold ?? m.critical_threshold, low_threshold: savedMetric.low_threshold ?? m.low_threshold }
                    }).concat(saved.metrics.filter(m => !cat.metrics.some(x => x.metric_name === m.metric_name))) }
                }) : existing
                if (!cancelled) {
                    setCategories(merged)
                    setOverallLowScore(Number(data?.overall_low_score ?? 85))
                    setOverallWarningScore(Number(data?.overall_warning_score ?? 70))
                    setOverallCriticalScore(Number(data?.overall_critical_score ?? 40))
                }
            } catch (e:any) {
                if (!cancelled) { setCategories(seed()); setError(e.message || 'Defaults have not been configured yet. Showing recommended starter values.') }
            } finally { if (!cancelled) setLoading(false) }
        })()
        return () => { cancelled = true }
    }, [systemType])

    const updateMetric = (category:string, metricName:string, field:'warning_threshold'|'critical_threshold'|'low_threshold'|'enabled', value:number|boolean) => {
        setCategories(prev => prev.map(c => c.category !== category ? c : ({...c, metrics:c.metrics.map(m => m.metric_name !== metricName ? m : ({...m,[field]:value}))})))
    }

    const handleSave = async () => {
        const invalid = categories.flatMap(c=>c.metrics).find(m=>m.enabled && m.warning_threshold > m.critical_threshold)
        if (invalid) { setError(`${invalid.label || invalid.metric_name}: Moderate threshold cannot exceed Critical.`); return }
        if (!(overallCriticalScore < overallWarningScore && overallWarningScore < overallLowScore)) { setError('Critical must be below Moderate, and Moderate must be below Low.'); return }
        setSaving(true); setError('')
        try {
            await apiFetch(`/api/v1/settings/thresholds/defaults?system_type=${encodeURIComponent(systemType)}`, {
                method:'PUT', body:JSON.stringify({system_type:systemType,overall_low_score:overallLowScore,overall_warning_score:overallWarningScore,overall_critical_score:overallCriticalScore,categories}),
            })
            onSave()
        } catch (e:any) { setError(e.message || 'Failed to save system defaults') }
        finally { setSaving(false) }
    }

    const categoryDefinitions = systemType === 'AIX'
        ? AIX_HEALTH_CATEGORIES
        : categories.map(c => ({ key:c.category, label:c.category.replaceAll('_',' ').replace(/\b\w/g, x=>x.toUpperCase()), shortLabel:c.category, description:`${systemType} metrics supplied by its collector/parser.`, defaultMetrics:[] }))

    return <div className="space-y-6 min-w-0">
        <div className="rounded-[8px] border border-[#E5E7EB] bg-[#F7F7F8] p-4 flex gap-3">
            <SlidersHorizontal size={20} className="text-[#171717] mt-0.5 shrink-0"/>
            <div><div className="font-medium text-[#171717]">System-type default thresholds</div><p className="text-sm text-[#44403C] mt-1">These values are the fallback policy for assets of the selected system type. An individual asset can override any metric from its own Thresholds tab without changing the defaults for the rest of the estate.</p></div>
        </div>
        {error && <div className="bg-amber-50 border border-amber-200 rounded-lg p-3 text-sm text-amber-800">{error}</div>}
        <div className="sh-card p-5 flex flex-col md:flex-row md:items-start gap-4">
            <div className="flex-1 max-w-md">
              <label className="sh-label">System type</label>
              <AppSelect className="w-full" aria-label="System type" value={systemType} onValueChange={setSystemType}
                options={[
                  { value: 'AIX', label: 'IBM AIX' },
                  ...systemTypes.filter(t => t.code !== 'AIX').map(t => ({ value: t.code, label: t.label })),
                ]} />
            </div>
            <div className="text-xs text-slate-500 text-left w-full md:w-auto">
              <div className="font-medium text-slate-700">Fallback order</div>
              <div>Asset override, then {systemType} default, then parser recommendation</div>
            </div>
        </div>
        <div className="sh-card p-5"><div className="flex flex-col lg:flex-row lg:items-center gap-5"><div className="flex-1"><div className="font-semibold text-[#1C1917]">Overall health score gate</div><p className="text-xs text-[#57534E] mt-1">The overall score uses the default rulebook grades. Below Low is Low, below Moderate is Moderate, and below Critical is Critical. Pass is at or above the Low gate.</p></div><div className="grid grid-cols-3 gap-4 min-w-0 w-full lg:w-[420px] lg:max-w-full"><label className="text-xs text-slate-500">Low below<Input type="number" value={overallLowScore} onChange={e=>setOverallLowScore(Number(e.target.value))} className="w-full mt-1 h-9"/></label><label className="text-xs text-slate-500">Moderate below<Input type="number" value={overallWarningScore} onChange={e=>setOverallWarningScore(Number(e.target.value))} className="w-full mt-1 h-9"/></label><label className="text-xs text-slate-500">Critical below<Input type="number" value={overallCriticalScore} onChange={e=>setOverallCriticalScore(Number(e.target.value))} className="w-full mt-1 h-9"/></label></div></div></div>
        {loading ? <div className="flex items-center justify-center py-14"><Loader2 size={24} className="animate-spin text-accent"/></div> : systemType !== 'AIX' && categories.length === 0 ?
        <div className="sh-card py-14 px-6 text-center"><SlidersHorizontal size={38} className="mx-auto text-[#CBD5E1] mb-3"/><h3 className="text-h3 text-[#1C1917]">No {systemType} metric catalogue configured</h3><p className="text-sm text-[#57534E] mt-2 max-w-xl mx-auto">AIX thresholds are intentionally not copied to other systems. When the {systemType} collector/parser defines its metrics, those system-specific metrics will be available here.</p></div> :
        <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
            {categoryDefinitions.map((meta,index) => {
                const cat = categories.find(c=>c.category===meta.key) || {category:meta.key,metrics:[]}
                const open = openCategory===meta.key
                return <div key={meta.key} className="sh-card overflow-hidden">
                    <button onClick={()=>setOpenCategory(open?'':meta.key)} className="w-full p-5 flex gap-3 items-start text-left hover:bg-slate-50">
                        <div className="w-9 h-9 rounded-lg bg-slate-100 text-slate-600 flex items-center justify-center text-xs font-bold">{String(index+1).padStart(2,'0')}</div>
                        <div className="flex-1"><div className="font-semibold text-slate-800">{meta.label}</div><div className="text-xs text-slate-500 mt-1">{meta.description}</div><div className="text-[11px] text-slate-400 mt-2">{cat.metrics.length} default metric{cat.metrics.length!==1?'s':''}</div></div>
                        <span className={`text-slate-400 transition-transform ${open?'rotate-180':''}`}>⌄</span>
                    </button>
                    <AnimatePresence>{open && <motion.div initial={{height:0,opacity:0}} animate={{height:'auto',opacity:1}} exit={{height:0,opacity:0}} className="overflow-hidden"><div className="border-t border-slate-100 p-4 bg-slate-50/60 space-y-3">{cat.metrics.length===0?<div className="text-sm text-slate-400 py-3">No default thresholdable metrics defined yet.</div>:cat.metrics.map(metric=><div key={metric.metric_name} className="rounded-lg border border-slate-200 bg-white p-3"><div className="flex items-center gap-3"><label className="flex items-center gap-2 flex-1"><input type="checkbox" checked={metric.enabled} onChange={e=>updateMetric(cat.category,metric.metric_name,'enabled',e.target.checked)}/><span className="text-sm font-medium text-slate-700">{metric.label || metric.metric_name}</span></label><span className="text-xs text-slate-400">{metric.unit || 'value'}</span></div><div className="grid grid-cols-3 gap-4 min-w-0 mt-3"><label className="text-xs text-slate-500">Low<Input type="number" value={metric.low_threshold ?? ''} disabled={!metric.enabled} onChange={e=>updateMetric(cat.category,metric.metric_name,'low_threshold',Number(e.target.value))} className="w-full mt-1 h-9"/></label><label className="text-xs text-slate-500">Moderate<Input type="number" value={metric.warning_threshold} disabled={!metric.enabled} onChange={e=>updateMetric(cat.category,metric.metric_name,'warning_threshold',Number(e.target.value))} className="w-full mt-1 h-9"/></label><label className="text-xs text-slate-500">Critical<Input type="number" value={metric.critical_threshold} disabled={!metric.enabled} onChange={e=>updateMetric(cat.category,metric.metric_name,'critical_threshold',Number(e.target.value))} className="w-full mt-1 h-9"/></label></div></div>)}</div></motion.div>}</AnimatePresence>
                </div>
            })}
        </div>}
        <div className="flex justify-end pt-4 border-t border-slate-100"><Button onClick={handleSave} disabled={saving||loading} className="flex items-center gap-2" variant="default">{saving?<Loader2 size={14} className="animate-spin"/>:<Save size={14}/>}Save {systemType} Defaults</Button></div>
    </div>
}

// ═══════════════════════════════════════════════════════════════════
// INTEGRATIONS TAB
// ═══════════════════════════════════════════════════════════════════

// ═══════════════════════════════════════════════════════════════════
// MAIN SETTINGS PAGE
// ═══════════════════════════════════════════════════════════════════

const SettingsPage: FC = () => {
    const { user } = useAuth()
    const [activeTab, setActiveTab] = useState('profile')
    const [toast, setToast] = useState<{ message: string; type: 'success' | 'error' } | null>(null)

    const showToast = (message: string, type: 'success' | 'error' = 'success') => {
        setToast({ message, type })
        setTimeout(() => setToast(null), 4000)
    }

    const userRole = user?.role || 'READ_ONLY'
    const visibleTabs = tabs.filter((t) => !t.roles || t.roles.includes(userRole))

    useEffect(() => {
        if (!visibleTabs.find((t) => t.id === activeTab)) setActiveTab(visibleTabs[0]?.id || 'profile')
    }, [userRole])

    const renderTabContent = () => {
        switch (activeTab) {
            case 'profile': return <ProfileTab onSave={showToast} onError={(m) => showToast(m, 'error')} />
            case 'organization': return <OrganizationTab onSave={showToast} onError={(m) => showToast(m, 'error')} />
            case 'branding': return <BrandingSettings onSave={showToast} onError={(m) => showToast(m, 'error')} />
            case 'rulebooks': return <RulebookSettings onSave={showToast} onError={(m) => showToast(m, 'error')} />
            case 'report-templates': return <ReportTemplateSettings onSave={showToast} onError={(m) => showToast(m, 'error')} />
            case 'notifications': return <div className="space-y-8"><NotificationsTab onSave={showToast} onError={(m) => showToast(m, 'error')} />{userRole === 'PLATFORM_ADMIN' && <NotificationTemplateSettings onSave={showToast} onError={(m) => showToast(m, 'error')} />}</div>
            case 'thresholds': return <ThresholdsTab onSave={() => showToast('Threshold settings saved')} />
            case 'assessment': return <AssessmentTab onSave={showToast} onError={(m) => showToast(m, 'error')} />
            case 'integrations': return <IntegrationsTab onSave={showToast} onError={(m) => showToast(m, 'error')} />
            case 'privacy': return <div className="sh-card p-6"><h3 className="text-h3 text-[#1C1917] mb-1">Privacy choices</h3><p className="text-sm text-[#57534E] mb-4">Choose how we may contact you and use your data. You can change these at any time.</p><PrivacyConsents onError={(m) => showToast(m, 'error')} /><div className="mt-6"><MyDataExport onError={(m) => showToast(m, 'error')} /></div></div>
            case 'security': return <SecurityTab role={userRole} onSave={showToast} onError={(m) => showToast(m, 'error')} />
            case 'collection': return <CollectionTab onSave={showToast} onError={(m) => showToast(m, 'error')} />
            default: return <ProfileTab onSave={showToast} onError={(m) => showToast(m, 'error')} />
        }
    }

    return (
        <div>
            <AnimatePresence>{toast && <Toast message={toast.message} type={toast.type} onClose={() => setToast(null)} />}</AnimatePresence>
            <PageHeader title="Settings" />
            {/*
              Classic sticky nav: the page scrolls normally. On md+, the left nav
              sticks at topbar (4rem) + 30px. overflow-x-clip on Layout/html/body
              (not overflow-x-hidden) is required so sticky is not trapped.
            */}
            <div className="mx-auto flex w-full max-w-[920px] gap-10 flex-col md:flex-row md:items-start">
                <nav
                    data-settings-nav
                    aria-label="Settings sections"
                    className="w-full md:w-[200px] flex-shrink-0 md:sticky md:top-4 md:self-start md:max-h-[calc(100dvh-8rem)] md:overflow-y-auto"
                >
                    {[
                        ['Account', ['profile', 'security', 'privacy']],
                        ['Organisation', ['organization', 'branding', 'notifications', 'collection']],
                        ['Health', ['rulebooks', 'thresholds', 'assessment']],
                        ['Workspace', ['integrations', 'report-templates']],
                    ].map(([group, ids]) => {
                        const items = visibleTabs.filter((tab) => (ids as string[]).includes(tab.id))
                        if (!items.length) return null
                        return (
                            <div key={group as string} className="mb-5">
                                <p className="px-1 pb-1 text-[12px] font-medium text-[#6B7280]">{group as string}</p>
                                {items.map((tab) => {
                                    const isActive = activeTab === tab.id
                                    return (
                                        <button key={tab.id} onClick={() => setActiveTab(tab.id)}
                                                className={`w-full rounded-lg px-2 py-1.5 text-left text-[13px] ${isActive ? 'bg-[#F4F4F5] font-medium text-[#171717]' : 'text-[#44403C] hover:text-[#171717]'}`}>
                                            {tab.label}
                                        </button>
                                    )
                                })}
                            </div>
                        )
                    })}
                </nav>
                <div data-settings-content className="min-w-0 flex-1 max-w-[640px]">
                    <AnimatePresence mode="wait">
                        <motion.div key={activeTab} initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}
                                    transition={{ duration: 0.2 }}>
                            {renderTabContent()}
                        </motion.div>
                    </AnimatePresence>
                </div>
            </div>
        </div>
    )
}

export default SettingsPage