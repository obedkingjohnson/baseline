import { useEffect, useState } from 'react'
import type { FC } from 'react'
import { apiFetch } from '@/utils/api'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import AppSelect from '@/components/AppSelect'
import { applyBrand } from '@/contexts/BrandingContext'

const label = 'block text-sm font-medium text-foreground mb-1.5'

async function fileToDataUri(file: File): Promise<string> {
  const data = await file.arrayBuffer()
  const bytes = new Uint8Array(data)
  let binary = ''
  bytes.forEach((byte) => { binary += String.fromCharCode(byte) })
  return `data:${file.type};base64,${btoa(binary)}`
}

export const BrandingSettings: FC<{ onSave: (m: string) => void; onError: (m: string) => void }> = ({ onSave, onError }) => {
  const [form, setForm] = useState<any>(null)
  useEffect(() => {
    apiFetch('/api/v1/settings/workspace').then(setForm).catch((error) => onError(error?.message || 'Could not load branding'))
  }, [onError])
  if (!form) return <p className="text-sm">Loading branding</p>
  const set = (key: string, value: string) => setForm({ ...form, [key]: value })
  const save = async () => {
    try {
      const saved = await apiFetch('/api/v1/settings/workspace', { method: 'PUT', body: JSON.stringify(form) })
      setForm(saved)
      applyBrand(saved)
      onSave('Branding saved')
    } catch (error: any) {
      onError(error?.message || 'Could not save branding')
    }
  }
  const onFile = async (key: string, file?: File) => {
    if (!file) return
    setForm({ ...form, [key]: await fileToDataUri(file) })
  }
  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-8 items-stretch">
      <div className="space-y-4">
        <h2 className="text-h2 text-balance">Custom brand</h2>
        <p className="text-sm text-foreground">The name, logo and colours used on the sign-in page, emails and reports.</p>
        <div>
          <label className={label} htmlFor="org-name">Organisation name</label>
          <Input id="org-name" value={form.name || ''} onChange={(event) => set('name', event.target.value)} />
        </div>
        <div>
          <label className={label} htmlFor="org-address">Address</label>
          <Input id="org-address" value={form.address || ''} onChange={(event) => set('address', event.target.value)} />
        </div>
        <div className="grid grid-cols-3 gap-3">
          <div>
            <label className={label} htmlFor="timezone">Timezone</label>
            <Input id="timezone" value={form.timezone || ''} onChange={(event) => set('timezone', event.target.value)} />
          </div>
          <div>
            <label className={label} htmlFor="date-format">Date format</label>
            <Input id="date-format" value={form.date_format || ''} onChange={(event) => set('date_format', event.target.value)} />
          </div>
          <div>
            <label className={label} htmlFor="locale">Locale</label>
            <Input id="locale" value={form.locale || ''} onChange={(event) => set('locale', event.target.value)} />
          </div>
        </div>
        <div>
          <label className={label} htmlFor="product-name">Product name</label>
          <Input id="product-name" value={form.product_name || ''} onChange={(event) => set('product_name', event.target.value)} />
        </div>
        <div>
          <label className={label} htmlFor="login-title">Login title</label>
          <Input id="login-title" value={form.login_title || ''} onChange={(event) => set('login_title', event.target.value)} />
        </div>
        <div>
          <label className={label} htmlFor="login-text">Login text</label>
          <Input id="login-text" value={form.login_text || ''} onChange={(event) => set('login_text', event.target.value)} />
        </div>
        <div className="grid grid-cols-2 gap-3">
          <div>
            <label className={label} htmlFor="primary-color">Primary</label>
            <Input id="primary-color" value={form.primary_color || ''} onChange={(event) => set('primary_color', event.target.value)} />
          </div>
          <div>
            <label className={label} htmlFor="accent-color">Accent</label>
            <Input id="accent-color" value={form.accent_color || ''} onChange={(event) => set('accent_color', event.target.value)} />
          </div>
        </div>
        <div>
          <label className={label} htmlFor="logo-light">Logo, light background</label>
          <Input id="logo-light" type="file" accept="image/png,image/jpeg,image/svg+xml,image/webp" onChange={(event) => onFile('logo_light_data_uri', event.target.files?.[0])} />
        </div>
        <div>
          <label className={label} htmlFor="logo-dark">Logo, dark background</label>
          <Input id="logo-dark" type="file" accept="image/png,image/jpeg,image/svg+xml,image/webp" onChange={(event) => onFile('logo_dark_data_uri', event.target.files?.[0])} />
        </div>
        <div>
          <label className={label} htmlFor="favicon">Favicon</label>
          <Input id="favicon" type="file" accept="image/png,image/svg+xml,image/webp" onChange={(event) => onFile('favicon_data_uri', event.target.files?.[0])} />
        </div>
        <div>
          <label className={label} htmlFor="sender">Email sender name</label>
          <Input id="sender" value={form.email_sender_name || ''} onChange={(event) => set('email_sender_name', event.target.value)} />
        </div>
        <div>
          <label className={label} htmlFor="footer">Email footer</label>
          <textarea id="footer" className="w-full min-h-20 rounded-[8px] border border-border bg-background px-3 py-2 text-sm" value={form.email_footer || ''} onChange={(event) => set('email_footer', event.target.value)} />
        </div>
        <div className="flex justify-end"><Button onClick={save}>Save branding</Button></div>
      </div>
      <div className="rounded-[8px] border border-border bg-[#F5F5F4] p-6 flex flex-col">
        <p className="text-xs font-medium tracking-wide text-[#44403C] mb-3">PREVIEW</p>
        <div className="bg-background rounded-[8px] border border-border p-5 flex-1 flex flex-col">
          <div className="flex items-center justify-between border-b pb-3" style={{ borderColor: form.accent_color }}>
            {form.logo_light_data_uri ? <img alt="" src={form.logo_light_data_uri} className="h-7" /> : <strong>{form.product_name}</strong>}
            <span className="text-xs" style={{ color: form.accent_color }}>{form.email_sender_name}</span>
          </div>
          <h3 className="text-2xl font-semibold tracking-tight mt-6 text-balance">{form.login_title}</h3>
          <p className="text-sm mt-2 text-foreground">{form.login_text}</p>
          <div className="mt-auto pt-6">
            <span className="inline-flex h-8 items-center rounded-[8px] px-3 text-sm text-white" style={{ background: form.primary_color }}>Sign in</span>
          </div>
        </div>
      </div>
    </div>
  )
}

export const RulebookSettings: FC<{ onSave: (m: string) => void; onError: (m: string) => void }> = ({ onSave, onError }) => {
  const [books, setBooks] = useState<any[]>([])
  const [grades, setGrades] = useState<any[]>([])
  const [name, setName] = useState('New rulebook')
  const load = () => {
    apiFetch('/api/v1/settings/rulebooks').then((data) => setBooks(data.items || [])).catch((error) => onError(error?.message || 'Could not load rulebooks'))
    apiFetch('/api/v1/settings/grades').then((data) => setGrades(data.items || [])).catch(() => {})
  }
  useEffect(() => { load() }, [])
  const saveGrades = async () => {
    try {
      const saved = await apiFetch('/api/v1/settings/grades', { method: 'PUT', body: JSON.stringify({ items: grades }) })
      setGrades(saved.items)
      onSave('Grades saved')
    } catch (error: any) { onError(error?.message || 'Could not save grades') }
  }
  const create = async () => {
    try {
      await apiFetch('/api/v1/settings/rulebooks', { method: 'POST', body: JSON.stringify({ name }) })
      setName('New rulebook')
      load()
      onSave('Rulebook created')
    } catch (error: any) { onError(error?.message || 'Could not create the rulebook') }
  }
  const exportBook = async (id: string) => {
    const data = await apiFetch(`/api/v1/settings/rulebooks/${id}/export?format=json`)
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' })
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = 'rulebook.json'
    link.click()
    URL.revokeObjectURL(url)
  }
  const importBook = async (file?: File) => {
    if (!file) return
    const document = await file.text()
    try {
      await apiFetch('/api/v1/settings/rulebooks/import', { method: 'POST', body: JSON.stringify({ document, name: file.name.replace(/\.(json|ya?ml)$/i, '') }) })
      load()
      onSave('Rulebook imported')
    } catch (error: any) { onError(error?.message || 'Could not import the rulebook') }
  }
  return (
    <div className="space-y-8">
      <section>
        <h2 className="text-h2 mb-1 text-balance">Grades</h2>
        <p className="text-sm mb-4">Critical, Moderate, Low and Pass are scored. Not assessed and Informational never change a score.</p>
        <div className="space-y-2">
          {grades.map((grade, index) => (
            <div key={grade.key} className="grid grid-cols-[16px_1fr_140px] items-center gap-3 h-10">
              <span className="h-3 w-3 rounded-[4px]" style={{ background: grade.color }} />
              <Input aria-label={`${grade.key} label`} value={grade.label} onChange={(event) => {
                const next = [...grades]
                next[index] = { ...grade, label: event.target.value }
                setGrades(next)
              }} />
              <Input aria-label={`${grade.key} colour`} value={grade.color} onChange={(event) => {
                const next = [...grades]
                next[index] = { ...grade, color: event.target.value }
                setGrades(next)
              }} />
            </div>
          ))}
        </div>
        <div className="flex justify-end mt-4"><Button onClick={saveGrades}>Save grades</Button></div>
      </section>
      <section>
        <div className="flex items-end justify-between gap-3 mb-4">
          <div className="flex-1 max-w-sm">
            <label className={label} htmlFor="rulebook-name">New rulebook</label>
            <Input id="rulebook-name" value={name} onChange={(event) => setName(event.target.value)} />
          </div>
          <div className="flex gap-2">
            <label className="inline-flex h-8 items-center rounded-[8px] border border-border px-3 text-sm cursor-pointer">
              Import
              <input className="sr-only" type="file" accept=".json,.yaml,.yml" onChange={(event) => importBook(event.target.files?.[0])} />
            </label>
            <Button onClick={create}>Create rulebook</Button>
          </div>
        </div>
        <table className="w-full text-sm">
          <thead>
            <tr className="h-10 text-left border-b border-border">
              <th className="font-medium">Name</th>
              <th className="font-medium">Scope</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {books.map((book) => (
              <tr key={book.id || book.name} className="h-10 border-b border-border">
                <td>{book.name}</td>
                <td>{book.platform_default ? 'Platform default' : (book.client_id || 'Workspace')}</td>
                <td className="text-right">{book.id && <Button variant="outline" onClick={() => exportBook(book.id)}>Export</Button>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </div>
  )
}

export const ReportTemplateSettings: FC<{ onSave: (m: string) => void; onError: (m: string) => void }> = ({ onSave, onError }) => {
  const [templates, setTemplates] = useState<any[]>([])
  const [draft, setDraft] = useState<any>(null)
  const [preview, setPreview] = useState('')
  const load = () => apiFetch('/api/v1/settings/report-templates').then((data) => {
    setTemplates(data.items || [])
    setDraft((current: any) => current || data.items?.[0] || null)
  }).catch((error) => onError(error?.message || 'Could not load templates'))
  useEffect(() => { load() }, [])
  const refreshPreview = async (template: any) => {
    const result = await apiFetch('/api/v1/settings/report-templates/preview', { method: 'POST', body: JSON.stringify(template) })
    setPreview(result.html || '')
  }
  useEffect(() => { if (draft) refreshPreview(draft).catch(() => {}) }, [draft?.name, draft?.intro, draft?.conclusion, draft?.header, draft?.footer])
  const save = async () => {
    try {
      const path = draft.id ? `/api/v1/settings/report-templates/${draft.id}` : '/api/v1/settings/report-templates'
      const saved = await apiFetch(path, { method: draft.id ? 'PUT' : 'POST', body: JSON.stringify(draft) })
      setDraft(saved)
      load()
      onSave('Report template saved')
    } catch (error: any) { onError(error?.message || 'Could not save the template') }
  }
  if (!draft) return <p className="text-sm">Loading templates</p>
  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-8">
      <div className="space-y-4">
        <div className="flex items-end gap-2">
          <div className="flex-1">
            <label className={label}>Template</label>
            <AppSelect className="w-full" aria-label="Template" value={draft.id || ''} onValueChange={(id) => setDraft(templates.find((item) => item.id === id) || draft)}
              options={templates.filter((item) => item.id).map((item) => ({ value: item.id, label: item.name }))} />
          </div>
          <Button variant="outline" onClick={() => setDraft({ name: 'New template', intro: 'Prepared for {{client_name}} on {{date}}.', conclusion: 'Score {{score}}.', header: '{{product_name}}', footer: '{{product_name}}', sections: draft.sections, is_default: false })}>New template</Button>
        </div>
        <div>
          <label className={label} htmlFor="tpl-name">Name</label>
          <Input id="tpl-name" value={draft.name || ''} onChange={(event) => setDraft({ ...draft, name: event.target.value })} />
        </div>
        {['cover_title', 'header', 'intro', 'conclusion', 'footer'].map((key) => (
          <div key={key}>
            <label className={label} htmlFor={key}>{key.replace('_', ' ')}</label>
            <textarea id={key} className="w-full min-h-16 rounded-[8px] border border-border px-3 py-2 text-sm" value={draft[key] || ''} onChange={(event) => setDraft({ ...draft, [key]: event.target.value })} />
          </div>
        ))}
        <p className="text-sm">Variables: client name, date, score, product name.</p>
        <ul className="space-y-1">
          {(draft.sections || []).map((section: any, index: number) => (
            <li key={section.id} className="flex items-center justify-between h-10 border-b border-border">
              <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={section.enabled !== false} onChange={(event) => {
                const sections = [...draft.sections]
                sections[index] = { ...section, enabled: event.target.checked }
                setDraft({ ...draft, sections })
              }} />{section.title}</label>
            </li>
          ))}
        </ul>
        <div className="flex justify-end"><Button onClick={save}>Save template</Button></div>
      </div>
      <div className="rounded-[8px] border border-border p-4 bg-[#FAFAF9]" dangerouslySetInnerHTML={{ __html: preview }} />
    </div>
  )
}

export const NotificationTemplateSettings: FC<{ onSave: (m: string) => void; onError: (m: string) => void }> = ({ onSave, onError }) => {
  const [form, setForm] = useState<any>(null)
  useEffect(() => {
    apiFetch('/api/v1/settings/notification-templates').then(setForm).catch((error) => onError(error?.message || 'Could not load templates'))
  }, [onError])
  if (!form) return <p className="text-sm">Loading notification templates</p>
  const set = (channel: string, key: string, value: string) => setForm({ ...form, [channel]: { ...form[channel], [key]: value } })
  const save = async () => {
    try {
      setForm(await apiFetch('/api/v1/settings/notification-templates', { method: 'PUT', body: JSON.stringify(form) }))
      onSave('Notification templates saved')
    } catch (error: any) { onError(error?.message || 'Could not save notification templates') }
  }
  return (
    <div className="space-y-4 max-w-2xl">
      <p className="text-sm">Email, SMS and WhatsApp use the same variables: asset, grade, client name, product name, date, score.</p>
      {Object.entries(form).map(([channel, fields]) => (
        <section key={channel} className="space-y-2">
          <h3 className="text-sm font-semibold capitalize">{channel}</h3>
          {Object.entries(fields as Record<string, string>).map(([key, value]) => (
            <div key={key}>
              <label className={label} htmlFor={`${channel}-${key}`}>{key.replaceAll('_', ' ')}</label>
              <textarea id={`${channel}-${key}`} className="w-full min-h-16 rounded-[8px] border border-border px-3 py-2 text-sm" value={value} onChange={(event) => set(channel, key, event.target.value)} />
            </div>
          ))}
        </section>
      ))}
      <div className="flex justify-end"><Button onClick={save}>Save templates</Button></div>
    </div>
  )
}
