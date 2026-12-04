import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { CommandDialog, CommandEmpty, CommandGroup, CommandInput, CommandItem, CommandList } from '@/components/ui/command'

const DESTINATIONS = [
  { label: 'Overview', path: '/' },
  { label: 'Clients', path: '/clients' },
  { label: 'Assets', path: '/assets' },
  { label: 'Captures', path: '/upload' },
  { label: 'Alerts', path: '/alerts' },
  { label: 'Analytics', path: '/analytics' },
  { label: 'Reports', path: '/reports' },
  { label: 'Report builder', path: '/reports/builder' },
  { label: 'Members', path: '/users' },
  { label: 'Settings', path: '/settings' },
  { label: 'Audit', path: '/audit' },
]

export default function CommandMenu() {
  const navigate = useNavigate()
  const [open, setOpen] = useState(false)
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault()
        setOpen((value) => !value)
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])
  return (
    <>
      <button type="button" onClick={() => setOpen(true)} className="hidden md:flex h-8 w-[280px] items-center gap-2 rounded-[8px] border border-border bg-background px-3 text-sm text-[#44403C]">
        <span className="flex-1 text-left">Search or jump to</span>
        <span className="text-xs">Ctrl K</span>
      </button>
      <CommandDialog open={open} onOpenChange={setOpen} title="Search" description="Jump to a page">
        <CommandInput placeholder="Search pages" />
        <CommandList>
          <CommandEmpty>No matches.</CommandEmpty>
          <CommandGroup heading="Go to">
            {DESTINATIONS.map((item) => (
              <CommandItem key={item.path} onSelect={() => { setOpen(false); navigate(item.path) }}>{item.label}</CommandItem>
            ))}
          </CommandGroup>
        </CommandList>
      </CommandDialog>
    </>
  )
}
