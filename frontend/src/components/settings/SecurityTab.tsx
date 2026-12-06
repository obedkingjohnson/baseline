import { useCallback, useEffect, useState } from 'react'
import type { FC } from 'react'
import { Loader2, Save, Plus, Copy, Check, X, Play } from 'lucide-react'
import { apiFetch } from '@/utils/api'
import EmptyState from '@/components/EmptyState'
import { Alert } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'



interface PasswordPolicy { min_length: number; require_upper: boolean; require_lower: boolean; require_digit: boolean; require_symbol: boolean; expiry_days: number }
interface SessionPolicy { timeout_minutes: number }
interface ApiKeyPolicy { enabled: boolean; max_per_user: number; max_lifetime_days: number }
interface Policy { password: PasswordPolicy; session: SessionPolicy; api_keys: ApiKeyPolicy }
interface Retention { audit_days: number; erase_deactivated_after_days: number; health_days: number; reports_days: number; uploads_days?: number }
interface ApiKey { id: string; name: string; prefix: string; status: string; created_at?: string; last_used_at?: string | null; expires_at?: string | null }
interface Login { time: string; event: string; status: string; reason?: string | null; ip_address?: string | null }

const when = (iso?: string | null) => (iso ? new Date(iso).toLocaleString() : 'Never')

const Num: FC<{ id: string; label: string; value: number; onChange: (n: number) => void; disabled?: boolean; hint?: string; min?: number; max?: number }> = ({ id, label, value, onChange, disabled, hint, min = 0, max }) => (
    <div>
        <label htmlFor={id} className="sh-label">{label}</label>
        <Input id={id} type="number" min={min} max={max} className="w-full" value={value} disabled={disabled} onChange={(e) => onChange(Number(e.target.value))} />
        {hint && <p className="text-[11px] text-[#6B6560] mt-1">{hint}</p>}
    </div>
)

const Check_: FC<{ label: string; checked: boolean; onChange: (b: boolean) => void; disabled?: boolean }> = ({ label, checked, onChange, disabled }) => (
    <label className="flex items-center gap-2 text-sm text-[#1C1917]"><input type="checkbox" checked={checked} disabled={disabled} onChange={(e) => onChange(e.target.checked)} /> {label}</label>
)

const SecurityTab: FC<{ role: string; onSave: (m: string) => void; onError: (m: string) => void }> = ({ role, onSave, onError }) => {
    const isPlatform = role === 'PLATFORM_ADMIN'
    const canSeeRetention = ['PLATFORM_ADMIN', 'CLIENT_ADMIN', 'AUDITOR'].includes(role)
    const [policy, setPolicy] = useState<Policy | null>(null)
    const [retention, setRetention] = useState<Retention | null>(null)
    const [keys, setKeys] = useState<ApiKey[]>([])
    const [logins, setLogins] = useState<Login[]>([])
    const [loading, setLoading] = useState(true)
    const [saving, setSaving] = useState(false)
    const [newKeyName, setNewKeyName] = useState('')
    const [newKeyDays, setNewKeyDays] = useState(90)
    const [createdKey, setCreatedKey] = useState<string | null>(null)
    const [copied, setCopied] = useState(false)

    const load = useCallback(async () => {
        setLoading(true)
        const [p, r, k, l] = await Promise.all([
            apiFetch('/api/v1/auth/security-policy').catch(() => null),
            canSeeRetention ? apiFetch('/api/v1/auth/retention-policy').catch(() => null) : Promise.resolve(null),
            apiFetch('/api/v1/auth/api-keys').catch(() => []),
            apiFetch('/api/v1/auth/login-history?limit=10').catch(() => ({ items: [] })),
        ])
        setPolicy(p); setRetention(r); setKeys(Array.isArray(k) ? k : []); setLogins(l?.items || []); setLoading(false)
    }, [canSeeRetention])
    useEffect(() => { load() }, [load])

    const savePolicy = async () => {
        if (!policy) return
        setSaving(true)
        try {
            setPolicy(await apiFetch('/api/v1/auth/security-policy', { method: 'PUT', body: JSON.stringify(policy) }))
            onSave('Security policy saved. It applies to new passwords and sessions straight away.')
        } catch (e: any) { onError(e?.message || 'Could not save the security policy') } finally { setSaving(false) }
    }

    const saveRetention = async () => {
        if (!retention) return
        if (retention.audit_days > 0 && retention.audit_days < 365) { onError('Audit entries must be kept for at least 365 days, or 0 to keep them forever.'); return }
        setSaving(true)
        try {
            const { uploads_days: _u, ...body } = retention
            const saved = await apiFetch('/api/v1/auth/retention-policy', { method: 'PUT', body: JSON.stringify(body) })
            setRetention({ ...saved, uploads_days: retention.uploads_days })
            onSave('Retention periods saved. They are applied by the daily clean-up.')
        } catch (e: any) { onError(e?.message || 'Could not save retention periods') } finally { setSaving(false) }
    }

    const runRetention = async () => {
        if (!window.confirm('Apply the retention rules now? Audit entries and deactivated accounts past their period are removed.')) return
        try {
            const r = await apiFetch('/api/v1/users/gdpr/retention/run', { method: 'POST' })
            onSave(`Retention applied: ${r.audit_deleted} audit entries removed, ${r.users_erased} accounts erased`)
        } catch (e: any) { onError(e?.message || 'Could not apply retention') }
    }

    const createKey = async () => {
        if (!newKeyName.trim()) { onError('Name the key first.'); return }
        try {
            const k = await apiFetch('/api/v1/auth/api-keys', { method: 'POST', body: JSON.stringify({ name: newKeyName.trim(), expires_in_days: newKeyDays }) })
            setCreatedKey(k.key); setCopied(false); setNewKeyName(''); load()
        } catch (e: any) { onError(e?.message || 'Could not create the key') }
    }

    const revokeKey = async (k: ApiKey) => {
        if (!window.confirm(`Revoke ${k.name}? Anything using it stops working.`)) return
        try { await apiFetch(`/api/v1/auth/api-keys/${k.id}`, { method: 'DELETE' }); onSave('API key revoked'); load() }
        catch (e: any) { onError(e?.message || 'Could not revoke the key') }
    }

    if (loading) return <p className="text-sm text-[#57534E] flex items-center gap-2"><Loader2 size={14} className="animate-spin" /> Loading</p>
    const pw = policy?.password
    const setPw = (patch: Partial<PasswordPolicy>) => policy && setPolicy({ ...policy, password: { ...policy.password, ...patch } })

    return (
        <div className="space-y-8">
            <section>
                <div className="sh-card overflow-hidden">
                <div className="sh-table-toolbar"><h3 className="text-h3 text-[#1C1917]">Recent sign-ins</h3></div>
                {logins.length === 0 ? <EmptyState title="No sign-in history yet." /> : (
                    <div className="overflow-x-auto"><table className="sh-table">
                        <thead><tr><th>Time</th><th>Event</th><th>IP address</th><th>Result</th></tr></thead>
                        <tbody>{logins.map((l, i) => (
                            <tr key={i}>
                                <td className="whitespace-nowrap">{when(l.time)}</td>
                                <td className="capitalize">{l.event.replace('_', ' ')}</td>
                                <td>{l.ip_address || '-'}</td>
                                <td>{l.status === 'success'
                                    ? <span className="text-xs text-[#047857] flex items-center gap-1"><Check size={12} /> Success</span>
                                    : <span className="flex items-center gap-1 text-[#B91C1C]"><X size={12} /> {l.reason || 'Failed'}</span>}</td>
                            </tr>))}</tbody>
                    </table></div>
                )}
                </div>
            </section>

            {pw && policy && (
                <section className="space-y-3">
                    <h3 className="text-h3 text-[#1C1917]">Password and session policy</h3>
                    {!isPlatform && <p className="text-xs text-[#57534E]">Set by the platform administrator.</p>}
                    <div className="grid md:grid-cols-3 items-start gap-4">
                        <Num id="pw-min" label="Minimum length" value={pw.min_length} min={8} max={128} disabled={!isPlatform} onChange={(n) => setPw({ min_length: n })} />
                        <Num id="pw-expiry" label="Password expiry (days)" value={pw.expiry_days} max={3650} disabled={!isPlatform} hint="0 means passwords never expire" onChange={(n) => setPw({ expiry_days: n })} />
                        <Num id="session-timeout" label="Session timeout (minutes)" value={policy.session.timeout_minutes} min={5} max={43200} disabled={!isPlatform}
                             hint="Signed out after this long without activity" onChange={(n) => setPolicy({ ...policy, session: { timeout_minutes: n } })} />
                    </div>
                    <div className="grid grid-cols-2 md:grid-cols-4 gap-2">
                        <Check_ label="Upper case letter" checked={pw.require_upper} disabled={!isPlatform} onChange={(b) => setPw({ require_upper: b })} />
                        <Check_ label="Lower case letter" checked={pw.require_lower} disabled={!isPlatform} onChange={(b) => setPw({ require_lower: b })} />
                        <Check_ label="Number" checked={pw.require_digit} disabled={!isPlatform} onChange={(b) => setPw({ require_digit: b })} />
                        <Check_ label="Symbol" checked={pw.require_symbol} disabled={!isPlatform} onChange={(b) => setPw({ require_symbol: b })} />
                    </div>
                    <p className="text-xs text-[#57534E]">A new password can never be the same as the current one. Sign-in attempts are rate limited per IP address at the gateway.</p>
                    {isPlatform && (
                        <>
                            <h4 className="text-sm font-semibold text-[#1C1917] pt-2">API keys</h4>
                            <div className="space-y-4">
                                <Check_ label="Allow API keys" checked={policy.api_keys.enabled} onChange={(b) => setPolicy({ ...policy, api_keys: { ...policy.api_keys, enabled: b } })} />
                                <div className="grid md:grid-cols-2 gap-4 items-start">
                                    <Num id="ak-max" label="Keys per user" value={policy.api_keys.max_per_user} min={1} max={100} onChange={(n) => setPolicy({ ...policy, api_keys: { ...policy.api_keys, max_per_user: n } })} />
                                    <Num id="ak-life" label="Longest key lifetime (days)" value={policy.api_keys.max_lifetime_days} max={3650} hint="0 allows keys that never expire" onChange={(n) => setPolicy({ ...policy, api_keys: { ...policy.api_keys, max_lifetime_days: n } })} />
                                </div>
                                <Button onClick={savePolicy} disabled={saving} className="w-fit flex items-center gap-2" variant="default"><Save size={14} /> Save security policy</Button>
                            </div>
                        </>
                    )}
                </section>
            )}

            <section className="space-y-3">
                <div className="sh-card overflow-hidden">
                <div className="sh-table-toolbar">
                    <div>
                        <h3 className="text-h3 text-[#1C1917]">My API keys</h3>
                        <p className="mt-1 text-xs text-[#57534E]">Exchange a key for a short-lived access token with POST /api/v1/auth/api-keys/token and the X-API-Key header. Keys act with your permissions and are stored only as a hash.</p>
                    </div>
                </div>
                {createdKey && (
                    <Alert variant="success" className="m-4 flex-col gap-2 p-3">
                        <p className="text-xs text-[#047857] font-medium">Copy this key now. It is not shown again.</p>
                        <div className="flex gap-2 items-center">
                            <code className="text-xs break-all flex-1" data-testid="new-api-key">{createdKey}</code>
                            <Button onClick={() => { navigator.clipboard?.writeText(createdKey); setCopied(true) }} className="text-xs flex items-center gap-1" variant="outline">{copied ? <Check size={12} /> : <Copy size={12} />} {copied ? 'Copied' : 'Copy'}</Button>
                            <button onClick={() => setCreatedKey(null)} aria-label="Dismiss" className="p-1 text-[#57534E]"><X size={14} /></button>
                        </div>
                    </Alert>
                )}
                {keys.length === 0 ? <EmptyState title="You have no API keys." /> : (
                    <div className="overflow-x-auto"><table className="sh-table min-w-[640px]">
                        <thead><tr><th>Name</th><th>Key</th><th>Created</th><th>Last used</th><th>Expires</th><th>Status</th><th /></tr></thead>
                        <tbody>{keys.map((k) => (
                            <tr key={k.id}>
                                <td>{k.name}</td><td>{k.prefix}...</td>
                                <td className="whitespace-nowrap">{when(k.created_at)}</td><td className="whitespace-nowrap">{when(k.last_used_at)}</td>
                                <td className="whitespace-nowrap">{k.expires_at ? when(k.expires_at) : 'No expiry'}</td>
                                <td className="capitalize">{k.status}</td>
                                <td className="text-right">{k.status === 'active' && <button onClick={() => revokeKey(k)} className="rounded px-2 py-1 text-[#B91C1C] hover:bg-[#FEF2F2]">Revoke</button>}</td>
                            </tr>))}</tbody>
                    </table></div>
                )}
                </div>
                {policy?.api_keys.enabled === false ? <p className="text-xs text-[#B45309]">API keys are turned off by the platform administrator.</p> : (
                    <div className="flex flex-wrap items-start gap-2">
                        <div><label htmlFor="ak-name" className="sh-label">Key name</label><Input id="ak-name" value={newKeyName} onChange={(e) => setNewKeyName(e.target.value)} placeholder="e.g. monitoring script" /></div>
                        <div><label htmlFor="ak-days" className="sh-label">Expires after (days)</label><Input id="ak-days" type="number" min={1} max={3650} className="w-28" value={newKeyDays} onChange={(e) => setNewKeyDays(Number(e.target.value))} /></div>
                        <Button onClick={createKey} className="w-fit self-end text-sm flex items-center gap-2" variant="outline"><Plus size={14} /> Create key</Button>
                    </div>
                )}
            </section>

            {retention && (
                <section className="space-y-3">
                    <h3 className="text-h3 text-[#1C1917]">Data retention</h3>
                    <p className="text-xs text-[#57534E]">Data older than these periods is deleted by the daily clean-up. 0 keeps data forever.</p>
                    <div className="grid md:grid-cols-2 items-start gap-4">
                        <Num id="ret-audit" label="Audit log (days)" value={retention.audit_days} max={36500} disabled={!isPlatform} hint="At least 365, or 0" onChange={(n) => setRetention({ ...retention, audit_days: n })} />
                        <Num id="ret-health" label="Health metrics and scores (days)" value={retention.health_days} max={36500} disabled={!isPlatform} onChange={(n) => setRetention({ ...retention, health_days: n })} />
                        <Num id="ret-reports" label="Generated reports (days)" value={retention.reports_days} max={36500} disabled={!isPlatform} onChange={(n) => setRetention({ ...retention, reports_days: n })} />
                        <Num id="ret-erase" label="Erase deactivated accounts after (days)" value={retention.erase_deactivated_after_days} max={36500} disabled={!isPlatform} onChange={(n) => setRetention({ ...retention, erase_deactivated_after_days: n })} />
                    </div>
                    {retention.uploads_days != null && <p className="text-xs text-[#57534E]">Uploaded files are kept for {retention.uploads_days} days by the storage lifecycle rule, set at deployment (UPLOAD_RETENTION_DAYS).</p>}
                    {isPlatform && (
                        <div className="flex gap-2">
                            <Button onClick={saveRetention} disabled={saving} className="flex items-center gap-2" variant="default"><Save size={14} /> Save retention</Button>
                            <Button onClick={runRetention} className="flex items-center gap-2" variant="outline"><Play size={14} /> Apply now</Button>
                        </div>
                    )}
                </section>
            )}
        </div>
    )
}

export default SecurityTab
