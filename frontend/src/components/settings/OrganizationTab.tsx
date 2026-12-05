import { useCallback, useEffect, useRef, useState } from 'react'
import type { FC } from 'react'
import { Loader2, Save } from 'lucide-react'
import { apiFetch } from '@/utils/api'
import AppSelect from '@/components/AppSelect'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'



interface Org {
    name: string; industry: string; website: string; country: string; description: string
    contact_name: string; contact_email: string; contact_phone: string; support_email: string
    street: string; city: string; state: string; zip: string
}
const empty: Org = { name: '', industry: '', website: '', country: '', description: '', contact_name: '', contact_email: '', contact_phone: '', support_email: '', street: '', city: '', state: '', zip: '' }

const Field: FC<{ id: keyof Org; label: string; org: Org; set: (o: Org) => void; type?: string; wide?: boolean }> = ({ id, label, org, set, type = 'text', wide }) => (
    <div className={wide ? 'md:col-span-2' : ''}>
        <label htmlFor={`org-${id}`} className="sh-label">{label}</label>
        <Input id={`org-${id}`} type={type} className="w-full" value={org[id]} onChange={(e) => set({ ...org, [id]: e.target.value })} />
    </div>
)

/** Organisation details for the signed-in tenant. Every field is editable;
 *  for a client the name, industry, contacts and address are the client record. */
const OrganizationTab: FC<{ onSave: (m: string) => void; onError: (m: string) => void }> = ({ onSave, onError }) => {
    const errRef = useRef(onError)
    errRef.current = onError
    const [org, setOrg] = useState<Org>(empty)
    const [loading, setLoading] = useState(true)
    const [saving, setSaving] = useState(false)

    const load = useCallback(() => {
        setLoading(true)
        apiFetch('/api/v1/settings/organization').then((d) => {
            const a = d?.address || {}
            setOrg({
                name: d?.name || '', industry: d?.industry || '', website: d?.website || '', country: d?.country || a.country || '',
                description: d?.description || '', contact_name: d?.contact_name || '', contact_email: d?.contact_email || '',
                contact_phone: d?.contact_phone || '', support_email: d?.support_email || '',
                street: a.street || '', city: a.city || '', state: a.state || '', zip: a.zip || '',
            })
        }).catch((e) => errRef.current(e?.message || 'Could not load organisation details')).finally(() => setLoading(false))
    }, [])
    useEffect(() => { load() }, [load])

    const save = async () => {
        if (!org.name.trim()) { onError('The organisation name cannot be empty.'); return }
        setSaving(true)
        try {
            await apiFetch('/api/v1/settings/organization', { method: 'PUT', body: JSON.stringify({
                name: org.name.trim(), industry: org.industry, website: org.website, country: org.country,
                description: org.description, contact_name: org.contact_name, contact_phone: org.contact_phone,
                contact_email: org.contact_email || null, support_email: org.support_email || null,
                address: { street: org.street, city: org.city, state: org.state, zip: org.zip, country: org.country },
            }) })
            onSave('Organisation details saved')
            load()
        } catch (e: any) { onError(e?.message || 'Could not save organisation details') } finally { setSaving(false) }
    }

    if (loading) return <p className="text-sm text-[#57534E] flex items-center gap-2"><Loader2 size={14} className="animate-spin" /> Loading</p>
    return (
        <div className="space-y-6">
            <h3 className="text-h3 text-[#1C1917]">Organisation details</h3>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <Field id="name" label="Organisation name" org={org} set={setOrg} />
                <Field id="industry" label="Industry" org={org} set={setOrg} />
                <Field id="website" label="Website" org={org} set={setOrg} />
                <Field id="country" label="Country" org={org} set={setOrg} />
                <div className="md:col-span-2">
                    <label htmlFor="org-description" className="sh-label">Description</label>
                    <textarea id="org-description" rows={4} className="sh-input w-full resize-y" value={org.description} onChange={(e) => setOrg({ ...org, description: e.target.value })} />
                </div>
            </div>
            <h3 className="text-h3 text-[#1C1917]">Contacts</h3>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <Field id="contact_name" label="Primary contact" org={org} set={setOrg} />
                <Field id="contact_email" label="Contact email" type="email" org={org} set={setOrg} />
                <Field id="contact_phone" label="Contact phone" org={org} set={setOrg} />
                <Field id="support_email" label="Support email" type="email" org={org} set={setOrg} />
            </div>
            <h3 className="text-h3 text-[#1C1917]">Address</h3>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <Field id="street" label="Street" org={org} set={setOrg} wide />
                <Field id="city" label="City" org={org} set={setOrg} />
                <Field id="state" label="State or region" org={org} set={setOrg} />
                <Field id="zip" label="Postcode" org={org} set={setOrg} />
            </div>
            <p className="text-xs text-[#57534E]">Data retention is set by the platform administrator under Security.</p>
            <div className="flex justify-end pt-4 border-t border-[#EFEBE4]">
                <Button onClick={save} disabled={saving} className="flex items-center gap-2" variant="default">
                    {saving ? <Loader2 size={14} className="animate-spin" /> : <Save size={14} />} Save organisation details
                </Button>
            </div>
            <WorkspaceLocale onSave={onSave} onError={onError} />
            <ReportBranding onSave={onSave} onError={onError} />
        </div>
    )
}

const WorkspaceLocale: FC<{ onSave: (m: string) => void; onError: (m: string) => void }> = ({ onSave, onError }) => {
    const [form, setForm] = useState<{ timezone: string; date_format: string; locale: string; address: string } | null>(null)
    const [saving, setSaving] = useState(false)
    useEffect(() => {
        apiFetch('/api/v1/settings/workspace').then((data) => {
            if (!data?.product_name) return
            setForm({
                timezone: data.timezone || 'UTC',
                date_format: data.date_format || 'YYYY-MM-DD',
                locale: data.locale || 'en',
                address: data.address || '',
            })
        }).catch(() => {})
    }, [])
    if (!form) return null
    const save = async () => {
        setSaving(true)
        try {
            const current = await apiFetch('/api/v1/settings/workspace')
            await apiFetch('/api/v1/settings/workspace', { method: 'PUT', body: JSON.stringify({ ...current, ...form }) })
            onSave('Workspace details saved')
        } catch (error: any) {
            onError(error?.message || 'Could not save workspace details')
        } finally {
            setSaving(false)
        }
    }
    return (
        <div className="space-y-4 pt-2 border-t border-[#EFEBE4]">
            <h3 className="text-h3 text-[#1C1917]">Workspace</h3>
            <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                <label className="text-sm">Timezone
                    <Input className="mt-1" aria-label="Timezone" value={form.timezone} onChange={(event) => setForm({ ...form, timezone: event.target.value })} />
                </label>
                <label className="text-sm">Date format
                    <Input className="mt-1" aria-label="Date format" value={form.date_format} onChange={(event) => setForm({ ...form, date_format: event.target.value })} />
                </label>
                <label className="text-sm">Locale
                    <Input className="mt-1" aria-label="Locale" value={form.locale} onChange={(event) => setForm({ ...form, locale: event.target.value })} />
                </label>
            </div>
            <label className="block text-sm">Postal address
                <textarea className="mt-1 w-full min-h-20 rounded-lg border border-[#E7E3DC] bg-white px-3 py-2 text-sm text-[#1C1917]" aria-label="Postal address" value={form.address} onChange={(event) => setForm({ ...form, address: event.target.value })} />
            </label>
            <div className="flex justify-end">
                <Button onClick={save} disabled={saving} variant="outline">{saving ? 'Saving' : 'Save workspace'}</Button>
            </div>
        </div>
    )
}

const DEFAULT_PRIMARY = '#1C1917'
const DEFAULT_ACCENT = '#171717'

/** Per-client logo and colours for report PDFs. Until a logo is saved, reports keep the current header. */
const ReportBranding: FC<{ onSave: (m: string) => void; onError: (m: string) => void }> = ({ onSave, onError }) => {
    const [clientId, setClientId] = useState('')
    const [clients, setClients] = useState<{ id: string; name: string }[]>([])
    const [needsClient, setNeedsClient] = useState(false)
    const [primary, setPrimary] = useState(DEFAULT_PRIMARY)
    const [accent, setAccent] = useState(DEFAULT_ACCENT)
    const [logo, setLogo] = useState<string | null>(null)
    const [busy, setBusy] = useState(false)

    const load = useCallback((id?: string) => {
        const query = id ? `?client_id=${encodeURIComponent(id)}` : ''
        apiFetch(`/api/v1/settings/branding${query}`).then((d) => {
            setNeedsClient(false)
            setPrimary(String(d?.primary_color || DEFAULT_PRIMARY).toLowerCase())
            setAccent(String(d?.accent_color || DEFAULT_ACCENT).toLowerCase())
            setLogo(d?.logo_data_uri || null)
            if (d?.client_id) setClientId(d.client_id)
        }).catch(async (e) => {
            if (String(e?.message || '').toLowerCase().includes('choose a client')) {
                setNeedsClient(true)
                const data = await apiFetch('/api/v1/clients/').catch(() => [])
                const list = Array.isArray(data) ? data : (data?.items || [])
                setClients(list)
            }
        })
    }, [])

    useEffect(() => { load() }, [load])

    const onFile = (file?: File) => {
        if (!file) return
        if (file.size > 400000) { onError('Logo must be 400 KB or smaller.'); return }
        const reader = new FileReader()
        reader.onload = () => setLogo(String(reader.result || ''))
        reader.readAsDataURL(file)
    }

    const save = async () => {
        setBusy(true)
        try {
            const query = clientId ? `?client_id=${encodeURIComponent(clientId)}` : ''
            await apiFetch(`/api/v1/settings/branding${query}`, {
                method: 'PUT',
                body: JSON.stringify({ primary_color: primary, accent_color: accent, logo_data_uri: logo }),
            })
            onSave('Report branding saved. Reports keep the current header until a logo or colour is changed.')
        } catch (e: any) { onError(e?.message || 'Could not save report branding') } finally { setBusy(false) }
    }

    return (
        <div className="space-y-3 pt-2 border-t border-[#EFEBE4]">
            <h3 className="text-h3 text-[#1C1917]">Report branding</h3>
            <p className="text-xs text-[#57534E]">Optional logo and colours for this client's PDF reports. Leave this unset and the reports stay exactly as they are now.</p>
            {needsClient && (
                <label className="block text-sm">Client
                    <AppSelect className="mt-1 w-full" triggerClassName="w-full" aria-label="Client" value={clientId} placeholder="Select a client" onValueChange={(v) => { setClientId(v); if (v) load(v) }} options={clients.map((c) => ({ value: c.id, label: c.name }))} />
                </label>
            )}
            <div className="flex flex-wrap items-start gap-4">
                <label className="text-xs text-[#57534E]">Primary
                    <input type="color" aria-label="Primary colour" className="block mt-1 h-9 w-16" value={primary} onChange={(e) => setPrimary(e.target.value)} />
                </label>
                <label className="text-xs text-[#57534E]">Accent
                    <input type="color" aria-label="Accent colour" className="block mt-1 h-9 w-16" value={accent} onChange={(e) => setAccent(e.target.value)} />
                </label>
                <label className="text-xs text-[#57534E]">Logo
                    <input type="file" accept="image/png,image/jpeg,image/svg+xml,image/webp" className="block mt-1 text-xs" onChange={(e) => onFile(e.target.files?.[0])} />
                </label>
                {logo && <img src={logo} alt="" className="h-10 bg-[#1C1917] rounded p-1" />}
            </div>
            <div className="flex gap-2">
                <Button onClick={save} disabled={busy || (needsClient && !clientId)} className="text-xs" variant="outline">{busy ? 'Saving...' : 'Save report branding'}</Button>
                {logo && <Button onClick={() => setLogo(null)} className="text-xs" variant="ghost">Remove logo</Button>}
            </div>
        </div>
    )
}

export default OrganizationTab
