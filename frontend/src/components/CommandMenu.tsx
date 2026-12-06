import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Settings } from 'lucide-react'
import { CommandDialog, CommandEmpty, CommandGroup, CommandInput, CommandItem, CommandList } from '@/components/ui/command'
import { navGroups } from '@/components/Navbar'
import { useAuth } from '@/contexts/AuthContext'

export default function CommandMenu() {
  const navigate = useNavigate()
  const { hasRole } = useAuth()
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

  const groups = navGroups
    .map((group) => ({ ...group, items: group.items.filter((item) => hasRole(item.roles)) }))
    .filter((group) => group.items.length > 0)

  const go = (path: string) => {
    setOpen(false)
    navigate(path)
  }

  return (
    <>
      <button type="button" onClick={() => setOpen(true)} className="hidden md:flex h-8 w-[280px] items-center gap-2 rounded-lg border border-[#E7E3DC] bg-white px-3 text-sm text-[#44403C]">
        <span className="flex-1 text-left">Search or jump to</span>
        <span className="text-xs">Ctrl K</span>
      </button>
      <CommandDialog open={open} onOpenChange={setOpen} title="Search" description="Jump to a page" showCloseButton={false}>
        <CommandInput placeholder="Search pages" />
        <CommandList>
          <CommandEmpty>No matches.</CommandEmpty>
          {groups.map((group) => (
            <CommandGroup key={group.label} heading={group.label}>
              {group.items.map((item) => {
                const Icon = item.icon
                return (
                  <CommandItem key={item.path} value={item.label} onSelect={() => go(item.path)}>
                    <Icon size={16} />
                    {item.label}
                  </CommandItem>
                )
              })}
            </CommandGroup>
          ))}
          <CommandGroup>
            <CommandItem value="Settings" onSelect={() => go('/settings')}>
              <Settings size={16} />
              Settings
            </CommandItem>
          </CommandGroup>
        </CommandList>
      </CommandDialog>
    </>
  )
}
