import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { apiFetch } from '@/utils/api'
import { Sheet, SheetContent, SheetHeader, SheetTitle } from '@/components/ui/sheet'
import { Button } from '@/components/ui/button'
import { useAuth } from '@/contexts/AuthContext'

const STEPS = [
  { id: 'branding', label: 'Set your branding', href: '/settings' },
  { id: 'rulebook', label: 'Review the default rulebook', href: '/settings' },
  { id: 'client', label: 'Add the first client', href: '/clients' },
  { id: 'upload', label: 'Upload a capture', href: '/upload' },
]

export default function OnboardingChecklist() {
  const { user } = useAuth()
  const [open, setOpen] = useState(false)
  const [state, setState] = useState<any>(null)
  useEffect(() => {
    if (user?.role !== 'PLATFORM_ADMIN') return
    apiFetch('/api/v1/settings/onboarding').then((data) => {
      setState(data)
      const done = STEPS.every((step) => data?.steps?.[step.id])
      if (!data?.dismissed && !done) setOpen(true)
    }).catch(() => {})
  }, [user?.role])
  if (!state || user?.role !== 'PLATFORM_ADMIN') return null
  const dismiss = async () => {
    const saved = await apiFetch('/api/v1/settings/onboarding', { method: 'PUT', body: JSON.stringify({ ...state, dismissed: true }) })
    setState(saved)
    setOpen(false)
  }
  const mark = async (id: string) => {
    const steps = { ...state.steps, [id]: true }
    const saved = await apiFetch('/api/v1/settings/onboarding', { method: 'PUT', body: JSON.stringify({ ...state, steps }) })
    setState(saved)
  }
  return (
    <Sheet open={open} onOpenChange={setOpen}>
      <SheetContent>
        <SheetHeader>
          <SheetTitle>Set up Baseline</SheetTitle>
        </SheetHeader>
        <ol className="mt-6 space-y-3">
          {STEPS.map((step) => (
            <li key={step.id} className="flex items-center justify-between gap-3 min-h-10">
              <Link to={step.href} className="text-sm text-foreground" onClick={() => mark(step.id)}>{step.label}</Link>
              <span className="inline-flex h-6 items-center rounded-[4px] px-2 text-xs border border-border">{state.steps?.[step.id] ? 'Done' : 'To do'}</span>
            </li>
          ))}
        </ol>
        <Button className="mt-6" variant="outline" onClick={dismiss}>Dismiss checklist</Button>
      </SheetContent>
    </Sheet>
  )
}
