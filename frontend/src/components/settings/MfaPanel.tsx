import { useState } from 'react'
import { CheckCircle2, Loader2, ShieldCheck, ShieldOff } from 'lucide-react'
import { apiFetch } from '@/utils/api'
import MfaQrCode from '@/components/MfaQrCode'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'



type Props = {
    enabled: boolean
    onChange: (enabled: boolean) => void
    onSave: (msg: string) => void
    onError: (msg: string) => void
}

const codeOk = (c: string) => /^\d{6}$/.test(c)

/** Real MFA controls on the Profile tab. Turning MFA on scans a QR code
 *  (drawn locally) and confirms the first code. Turning it off needs the
 *  current password and a current code, as the server requires. */
export default function MfaPanel({ enabled, onChange, onSave, onError }: Props) {
    const [mode, setMode] = useState<'idle' | 'setup' | 'disable'>('idle')
    const [busy, setBusy] = useState(false)
    const [setup, setSetup] = useState<{ secret: string; qr_uri: string } | null>(null)
    const [code, setCode] = useState('')
    const [password, setPassword] = useState('')

    const reset = () => { setMode('idle'); setSetup(null); setCode(''); setPassword('') }

    const startSetup = async () => {
        setBusy(true)
        try {
            setSetup(await apiFetch('/api/v1/auth/mfa/setup', { method: 'POST' }))
            setMode('setup')
        } catch (e: any) { onError(e?.message || 'Could not start MFA setup') } finally { setBusy(false) }
    }

    const confirmSetup = async () => {
        setBusy(true)
        try {
            await apiFetch('/api/v1/auth/mfa/verify-setup', { method: 'POST', body: JSON.stringify({ totp_code: code }) })
            onChange(true); reset(); onSave('MFA is now on for your account')
        } catch (e: any) { onError(e?.message || 'That code did not work') } finally { setBusy(false) }
    }

    const disable = async () => {
        setBusy(true)
        try {
            await apiFetch('/api/v1/auth/mfa/disable', { method: 'POST', body: JSON.stringify({ password, totp_code: code }) })
            onChange(false); reset(); onSave('MFA has been turned off')
        } catch (e: any) { onError(e?.message || 'Could not turn MFA off') } finally { setBusy(false) }
    }

    return (
        <div className="space-y-3">
            <div className="flex items-center justify-between py-3">
                <div>
                    <div className="text-sm font-medium text-[#1C1917]">Multi-Factor Authentication</div>
                    <div className="text-xs text-[#57534E]">{enabled ? 'On. A code from your authenticator app is needed at sign in.' : 'Off. Turn it on to protect your account with an authenticator app.'}</div>
                </div>
                {mode === 'idle' && (enabled
                    ? <Button onClick={() => setMode('disable')} className="text-xs flex items-center gap-1.5" variant="outline"><ShieldOff size={14} /> Turn off MFA</Button>
                    : <Button onClick={startSetup} disabled={busy} className="text-xs flex items-center gap-1.5 disabled:opacity-50" variant="default">
                        {busy ? <Loader2 size={14} className="animate-spin" /> : <ShieldCheck size={14} />} Set up MFA</Button>)}
            </div>

            {enabled && mode === 'idle' && (
                <div className="flex items-center gap-2 text-sm text-[#047857] bg-[#ECFDF5] rounded-lg p-3 border border-[#A7F3D0]">
                    <CheckCircle2 size={16} /> MFA is active. Your account is protected.
                </div>
            )}

            {mode === 'setup' && setup && (
                <div className="rounded-lg border border-[#E7E3DC] p-4 space-y-3">
                    <p className="text-sm text-[#1C1917]">Scan this code with your authenticator app, then enter the 6-digit code it shows.</p>
                    <MfaQrCode uri={setup.qr_uri} size={180} />
                    <p className="text-xs text-[#57534E]">Setup key: <code className="font-mono">{setup.secret}</code></p>
                    <label className="sh-label" htmlFor="mfa-setup-code">Code from the app</label>
                    <Input id="mfa-setup-code" inputMode="numeric" maxLength={6} className="w-40" value={code}
                           onChange={(e) => setCode(e.target.value.replace(/\D/g, ''))} />
                    <div className="flex gap-2">
                        <Button onClick={confirmSetup} disabled={busy || !codeOk(code)} className="text-xs disabled:opacity-50" variant="default">Turn on MFA</Button>
                        <Button onClick={reset} className="text-xs" variant="outline">Cancel</Button>
                    </div>
                </div>
            )}

            {mode === 'disable' && (
                <div className="rounded-lg border border-[#E7E3DC] p-4 space-y-3">
                    <p className="text-sm text-[#1C1917]">To turn MFA off, confirm your password and a current code from your authenticator app. You'll be asked to set MFA up again at your next sign-in. A wrong password or code stays on this page.</p>
                    <label className="sh-label" htmlFor="mfa-off-password">Current password</label>
                    <Input id="mfa-off-password" type="password" className="w-full" value={password}
                           onChange={(e) => setPassword(e.target.value)} />
                    <label className="sh-label" htmlFor="mfa-off-code">Current MFA code</label>
                    <Input id="mfa-off-code" inputMode="numeric" maxLength={6} className="w-40" value={code}
                           onChange={(e) => setCode(e.target.value.replace(/\D/g, ''))} />
                    <div className="flex gap-2">
                        <Button onClick={disable} disabled={busy || !password || !codeOk(code)} className="bg-[#DC2626] text-xs disabled:opacity-50" variant="default">Confirm turn off</Button>
                        <Button onClick={reset} className="text-xs" variant="outline">Cancel</Button>
                    </div>
                </div>
            )}
        </div>
    )
}
