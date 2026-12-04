import type { FC, ReactNode } from 'react'
import { Loader2 } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'

/**
 * The app's confirmation modal (the one the Users page uses to deactivate,
 * reactivate or reset an account), shared so other pages confirm the same way.
 */
const ConfirmModal: FC<{
  open: boolean; title: string; message: string; confirmLabel: string
  confirmClass?: string; icon?: ReactNode
  onConfirm: () => void; onCancel: () => void; loading?: boolean
}> = ({ open, title, message, confirmLabel, confirmClass, icon, onConfirm, onCancel, loading }) => {
  return (
    <Dialog open={open} onOpenChange={(next) => { if (!next) onCancel() }}>
      <DialogContent showCloseButton={false} className="max-w-[420px] gap-0 p-6" aria-label={title}>
        <DialogHeader className="flex-row items-center gap-3 space-y-0 text-left">
          {icon}
          <DialogTitle className="text-h2 font-semibold text-[#1E293B]">{title}</DialogTitle>
        </DialogHeader>
        <p className="text-body text-[#64748B] mb-6 mt-4">{message}</p>
        <DialogFooter>
          <Button variant="ghost" onClick={onCancel}>Cancel</Button>
          <Button onClick={onConfirm} disabled={loading} className={confirmClass}>
            {loading && <Loader2 size={14} className="animate-spin" />}
            {confirmLabel}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

export default ConfirmModal
