import { useState, useRef, useEffect, useCallback } from 'react'
import type { FC } from 'react'
import { useNavigate } from 'react-router-dom'
import { Search, Bell, ChevronDown, Settings, User, LogOut, AlertTriangle, CheckCircle2, Clock3, Loader2, ArrowRight } from 'lucide-react'
import { useAuth } from '@/contexts/AuthContext'
import { apiFetch } from '@/utils/api'
import StatusBadge from '@/components/StatusBadge'
import { Sheet, SheetContent, SheetHeader, SheetTitle } from '@/components/ui/sheet'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'



const TopBar: FC = () => {
  const navigate = useNavigate()
  const { user, logout } = useAuth()
  const [searchQuery, setSearchQuery] = useState('')
  const [showUserMenu, setShowUserMenu] = useState(false)
  const [notificationsOpen, setNotificationsOpen] = useState(false)
  const [notifications, setNotifications] = useState<any[]>([])
  const [notificationsLoading, setNotificationsLoading] = useState(false)
  const menuRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    function handleClickOutside(e: MouseEvent) {
      if (menuRef.current && !menuRef.current.contains(e.target as Node)) setShowUserMenu(false)
    }
    document.addEventListener('mousedown', handleClickOutside)
    return () => document.removeEventListener('mousedown', handleClickOutside)
  }, [])

  const loadNotifications = useCallback(async () => {
    setNotificationsLoading(true)
    try {
      const data = await apiFetch('/api/v1/alerts/?page_size=20')
      const rows = (data?.items || data || []).filter((a: any) => a.status !== 'resolved' && a.status !== 'superseded')
      setNotifications(rows)
    } catch {
      setNotifications([])
    } finally {
      setNotificationsLoading(false)
    }
  }, [])

  useEffect(() => { loadNotifications() }, [loadNotifications])
  useEffect(() => { if (notificationsOpen) loadNotifications() }, [notificationsOpen, loadNotifications])

  const notificationCount = notifications.length
  const rel = (stamp?: string) => {
    if (!stamp) return ''
    const mins = Math.max(0, Math.floor((Date.now() - new Date(stamp).getTime()) / 60000))
    if (mins < 1) return 'just now'
    if (mins < 60) return `${mins}m ago`
    const hrs = Math.floor(mins / 60)
    return hrs < 24 ? `${hrs}h ago` : `${Math.floor(hrs / 24)}d ago`
  }

  return (
      <>
        <header className="sticky top-0 z-40 h-topbar bg-white border-b border-[#E2E8F0] flex items-center px-8">
          <div className="flex-1 min-w-0" />
          <div className="flex items-center gap-4">
            <button type="button" className="h-8 px-3 rounded-[8px] border border-border text-sm text-foreground" onClick={() => {
              const root = document.documentElement
              const next = root.classList.contains('dark') ? 'light' : 'dark'
              root.classList.toggle('dark', next === 'dark')
              localStorage.setItem('baseline-theme', next)
            }}>Theme</button>
            <div className="relative hidden md:block">
              <Search size={16} className="absolute left-3 top-1/2 -translate-y-1/2 text-[#94A3B8]" />
              <Input type="text" placeholder="Search systems, clients..." value={searchQuery}
                     onChange={(e) => setSearchQuery(e.target.value)} className="pl-9 w-[280px]" />
            </div>

            <button onClick={() => setNotificationsOpen(true)}
                    className={`relative size-8 flex items-center justify-center rounded-md border transition-colors ${notificationsOpen ? 'bg-[#F8FAFC] border-[#E2E8F0] text-[#1E293B]' : 'bg-white border-[#E2E8F0] text-[#64748B] hover:bg-[#F8FAFC] hover:text-[#1E293B]'}`}
                    title="Notifications" aria-label="Open notifications">
              <Bell size={16} />
              {notificationCount > 0 && (
                  <span className="absolute -top-1 -right-1 min-w-[18px] h-[18px] px-1 bg-[#EF4444] ring-2 ring-white text-white text-[10px] font-bold rounded-full flex items-center justify-center">
                    {notificationCount > 99 ? '99+' : notificationCount}
                  </span>
              )}
            </button>

            <div className="relative" ref={menuRef}>
              <button onClick={() => setShowUserMenu((v) => !v)} className="flex items-center gap-2 p-1 rounded-lg hover:bg-[#F1F5F9] transition-colors">
                <img src={user?.avatar || '/avatar-default.svg'} alt="" className="w-8 h-8 rounded-full bg-[#F1F5F9]" />
                <ChevronDown size={14} className="text-[#94A3B8]" />
              </button>
              {showUserMenu && (
                  <div className="absolute right-0 top-full mt-2 w-48 bg-white rounded-lg border border-[#E2E8F0] shadow-dropdown py-1 animate-slide-in-right origin-top-right">
                    <div className="px-3 py-2 border-b border-[#F1F5F9]" title={`${user?.name || ''} · ${user?.email || ''}`}>
                      <div className="text-sm font-medium text-[#1E293B] truncate">{user?.name}</div>
                      <div className="text-xs text-[#94A3B8] truncate">{user?.email}</div>
                    </div>
                    <button onClick={() => { navigate('/settings'); setShowUserMenu(false) }} className="flex items-center gap-2 w-full px-3 py-2 text-sm text-[#1E293B] hover:bg-[#F8FAFC] transition-colors"><User size={14}/>Profile</button>
                    <button onClick={() => { navigate('/settings'); setShowUserMenu(false) }} className="flex items-center gap-2 w-full px-3 py-2 text-sm text-[#1E293B] hover:bg-[#F8FAFC] transition-colors"><Settings size={14}/>Settings</button>
                    <div className="border-t border-[#F1F5F9] mt-1 pt-1">
                      <button onClick={() => { logout(); setShowUserMenu(false) }} className="flex items-center gap-2 w-full px-3 py-2 text-sm text-[#EF4444] hover:bg-[#FEF2F2] transition-colors"><LogOut size={14}/>Sign Out</button>
                    </div>
                  </div>
              )}
            </div>
          </div>
        </header>

        <Sheet open={notificationsOpen} onOpenChange={setNotificationsOpen}>
          <SheetContent side="right" className="sm:max-w-[430px] w-full p-0 gap-0 bg-white">
            <SheetHeader className="px-6 py-5 border-b border-[#E2E8F0]">
              <div className="flex items-center gap-3 pr-8">
                <div className="w-10 h-10 rounded-xl bg-teal-50 text-[#0D9488] flex items-center justify-center"><Bell size={19}/></div>
                <div>
                  <SheetTitle className="text-[#1E293B] text-left">Notifications</SheetTitle>
                  <p className="text-xs text-[#64748B] mt-0.5">{notificationCount} active alert{notificationCount !== 1 ? 's' : ''} requiring attention</p>
                </div>
              </div>
            </SheetHeader>
            <div className="flex-1 overflow-y-auto">
              {notificationsLoading ? (
                  <div className="h-48 flex items-center justify-center"><Loader2 size={22} className="animate-spin text-[#0D9488]"/></div>
              ) : notifications.length === 0 ? (
                  <div className="px-6 py-16 text-center"><CheckCircle2 size={40} className="mx-auto text-emerald-500 mb-3"/><div className="font-semibold text-[#1E293B]">You're all caught up</div><p className="text-sm text-[#64748B] mt-1">There are no active alert notifications.</p></div>
              ) : notifications.map((n) => (
                  <button key={n.id} onClick={() => { setNotificationsOpen(false); navigate(`/alerts?event=${n.id}`) }} className="w-full text-left px-6 py-4 border-b border-[#F1F5F9] hover:bg-[#F8FAFC] transition-colors">
                    <div className="flex items-start gap-3">
                      <div className={`w-9 h-9 rounded-lg flex items-center justify-center shrink-0 ${n.severity === 'critical' ? 'bg-red-50 text-red-500' : n.severity === 'warning' ? 'bg-amber-50 text-amber-500' : 'bg-blue-50 text-blue-500'}`}><AlertTriangle size={17}/></div>
                      <div className="min-w-0 flex-1">
                        <div className="flex items-center justify-between gap-2"><p className="text-sm font-semibold text-[#1E293B] truncate">{n.title}</p><StatusBadge severity={n.severity}/></div>
                        <p className="text-xs text-[#64748B] mt-1 line-clamp-2">{n.description || 'Health threshold alert'}</p>
                        <div className="flex items-center gap-1 text-[11px] text-[#94A3B8] mt-2"><Clock3 size={11}/>{rel(n.created_at)}{n.source_filename ? ` · ${n.source_filename}` : ''}</div>
                      </div>
                    </div>
                  </button>
              ))}
            </div>
            <div className="p-4 border-t border-[#E2E8F0] bg-[#F8FAFC]">
              <Button onClick={() => { setNotificationsOpen(false); navigate('/alerts') }} className="w-full flex items-center justify-center gap-2" variant="default">Open Alerts & Notifications <ArrowRight size={14}/></Button>
            </div>
          </SheetContent>
        </Sheet>
      </>
  )
}

export default TopBar
