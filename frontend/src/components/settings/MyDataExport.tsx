import { useState } from 'react'
import type { FC } from 'react'
import { Download, Loader2 } from 'lucide-react'
import { apiFetch } from '@/utils/api'
import { downloadJson } from '@/lib/download'
import { Button } from '@/components/ui/button'


/** GDPR Art. 15/20: download everything held about the signed-in user. */
const MyDataExport: FC<{ onError: (m: string) => void }> = ({ onError }) => {
    const [busy, setBusy] = useState(false)
    const go = async () => {
        setBusy(true)
        try { downloadJson(await apiFetch('/api/v1/users/me/data-export'), 'my Baseline data.json') }
        catch (e: any) { onError(e?.message || 'Could not export your data') } finally { setBusy(false) }
    }
    return (
        <div className="border border-[#E7E3DC] rounded-lg p-4 flex items-center justify-between gap-4">
            <div>
                <div className="text-sm font-medium text-[#1C1917]">Download my data</div>
                <div className="text-xs text-[#57534E]">Your profile, consents, sign-in history and activity as a JSON file.</div>
            </div>
            <Button onClick={go} disabled={busy} className="text-sm flex items-center gap-2" variant="outline">
                {busy ? <Loader2 size={14} className="animate-spin" /> : <Download size={14} />} Download
            </Button>
        </div>
    )
}

export default MyDataExport
