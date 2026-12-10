import { BrandSymbol, BrandWordmark } from '@/components/Brand'
import type { FC, ReactNode } from 'react'
import { useLayoutEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { useLocation, useNavigate } from 'react-router-dom'
import { motion, AnimatePresence } from 'framer-motion'
import {
  LayoutDashboard,
  Activity,
  Radio,
  LayoutGrid,
  Cable,
  Sparkles,
  Bell,
  Users,
  HardDrive,
  FileCode2,
  Upload,
  ShieldCheck,
  FileText,
  BookOpen,
  CalendarClock,
  PanelLeft,
  Settings,
  ChevronUp,
  LogOut,
  User,
} from 'lucide-react'
import { useAuth, type UserRole } from '@/contexts/AuthContext'
import type { User as AuthUser } from '@/contexts/AuthContext'
import { useBranding } from '@/contexts/BrandingContext'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { Avatar, AvatarFallback, AvatarImage } from '@/components/ui/avatar'

interface NavItem {
  label: string
  icon: typeof LayoutDashboard
  path: string
  roles: UserRole[]
}

interface NavGroup {
  label: string
  items: NavItem[]
}

export const navGroups: NavGroup[] = [
  {
    label: 'Estate',
    items: [
      { label: 'Overview', icon: LayoutDashboard, path: '/', roles: ['PLATFORM_ADMIN', 'CLIENT_ADMIN', 'OPERATOR', 'READ_ONLY', 'AUDITOR'] },
      { label: 'Trends', icon: Activity, path: '/analytics', roles: ['PLATFORM_ADMIN', 'CLIENT_ADMIN', 'OPERATOR', 'READ_ONLY', 'AUDITOR'] },
      { label: 'Live', icon: Radio, path: '/live', roles: ['PLATFORM_ADMIN', 'CLIENT_ADMIN', 'OPERATOR', 'READ_ONLY', 'AUDITOR'] },
      { label: 'Dashboards', icon: LayoutGrid, path: '/dashboards', roles: ['PLATFORM_ADMIN', 'CLIENT_ADMIN', 'OPERATOR', 'READ_ONLY', 'AUDITOR'] },
      { label: 'Integrations', icon: Cable, path: '/integrations', roles: ['PLATFORM_ADMIN', 'CLIENT_ADMIN', 'OPERATOR', 'READ_ONLY'] },
      { label: 'Intelligence', icon: Sparkles, path: '/intelligence', roles: ['PLATFORM_ADMIN', 'CLIENT_ADMIN', 'OPERATOR', 'READ_ONLY', 'AUDITOR'] },
      { label: 'Alerts', icon: Bell, path: '/alerts', roles: ['PLATFORM_ADMIN', 'CLIENT_ADMIN', 'OPERATOR', 'READ_ONLY'] },
      { label: 'Operations', icon: CalendarClock, path: '/operations', roles: ['PLATFORM_ADMIN', 'CLIENT_ADMIN', 'OPERATOR', 'READ_ONLY'] },
    ],
  },
  {
    label: 'Records',
    items: [
      { label: 'Clients', icon: Users, path: '/clients', roles: ['PLATFORM_ADMIN', 'CLIENT_ADMIN', 'OPERATOR', 'READ_ONLY', 'AUDITOR'] },
      { label: 'Assets', icon: HardDrive, path: '/assets', roles: ['PLATFORM_ADMIN', 'CLIENT_ADMIN', 'OPERATOR', 'READ_ONLY', 'AUDITOR'] },
      { label: 'Systems', icon: HardDrive, path: '/systems', roles: ['PLATFORM_ADMIN'] },
      { label: 'Scripts', icon: FileCode2, path: '/scripts', roles: ['PLATFORM_ADMIN', 'CLIENT_ADMIN', 'OPERATOR'] },
      { label: 'Upload', icon: Upload, path: '/upload', roles: ['PLATFORM_ADMIN', 'CLIENT_ADMIN', 'OPERATOR'] },
    ],
  },
  {
    label: 'Organisation',
    items: [
      { label: 'Members', icon: ShieldCheck, path: '/users', roles: ['PLATFORM_ADMIN', 'CLIENT_ADMIN'] },
      { label: 'Audit Logs', icon: FileText, path: '/audit', roles: ['PLATFORM_ADMIN', 'CLIENT_ADMIN', 'AUDITOR'] },
      { label: 'Reporting', icon: FileText, path: '/reports', roles: ['PLATFORM_ADMIN', 'CLIENT_ADMIN', 'OPERATOR', 'READ_ONLY', 'AUDITOR'] },
      { label: 'Guide', icon: BookOpen, path: '/guide', roles: ['PLATFORM_ADMIN', 'CLIENT_ADMIN', 'OPERATOR', 'READ_ONLY', 'AUDITOR'] },
    ],
  },
]

const navItemBase = 'group flex min-w-0 items-center gap-2.5 rounded-[6px] text-[13px] transition-colors duration-150 ease-out cursor-pointer'
const navItemDefault = 'text-[#44403C] hover:bg-[#EFEBE4] hover:text-[#1C1917]'
const navItemActive = 'text-[#171717] bg-white font-medium'

const ROLE_LABEL: Record<string, string> = {
  PLATFORM_ADMIN: 'Platform Admin',
  CLIENT_ADMIN: 'Client Admin',
  OPERATOR: 'Operator',
  READ_ONLY: 'Read only',
  AUDITOR: 'Auditor',
}

function RailTooltip({ open, anchorRef, children }: { open: boolean; anchorRef: { current: HTMLElement | null }; children: ReactNode }) {
  const [box, setBox] = useState<{ top: number; left: number } | null>(null)
  useLayoutEffect(() => {
    const anchor = anchorRef.current
    if (!open || !anchor) return
    const place = () => {
      const rect = anchor.getBoundingClientRect()
      setBox({ top: rect.top + rect.height / 2, left: rect.right + 8 })
    }
    place()
    window.addEventListener('scroll', place, true)
    window.addEventListener('resize', place)
    return () => {
      window.removeEventListener('scroll', place, true)
      window.removeEventListener('resize', place)
    }
  }, [open, anchorRef])
  if (!open || !box) return null
  return createPortal(
    <span
      role="tooltip"
      style={{ top: box.top, left: box.left }}
      className="pointer-events-none fixed z-[9999] -translate-y-1/2 whitespace-nowrap rounded-md border border-[#E7E3DC] bg-white px-2 py-1 text-xs text-[#1C1917]"
    >
      {children}
    </span>,
    document.body,
  )
}

function initials(name?: string, email?: string) {
  const source = (name || email || '').trim()
  const parts = source.split(/\s+/).filter(Boolean)
  if (parts.length >= 2) return `${parts[0][0]}${parts[1][0]}`.toUpperCase()
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase()
  return '?'
}

function ProfileAvatar({ user }: { user: AuthUser | null }) {
  const mark = 'bg-[#E7E3DC] text-[11px] font-medium text-[#1C1917]'
  return (
    <Avatar size="sm" className={mark}>
      {user?.avatar ? <AvatarImage src={user.avatar} alt="" className="object-cover" /> : null}
      <AvatarFallback className={mark}>{initials(user?.name, user?.email)}</AvatarFallback>
    </Avatar>
  )
}

interface NavbarProps {
  collapsed: boolean
  onToggleCollapse: () => void
}

const Navbar: FC<NavbarProps> = ({ collapsed, onToggleCollapse }) => {
  const location = useLocation()
  const navigate = useNavigate()
  const { hasRole, user, logout } = useAuth()
  const brand = useBranding()
  const [accountOpen, setAccountOpen] = useState(false)
  const expandRef = useRef<HTMLButtonElement>(null)
  const [expandTip, setExpandTip] = useState(false)

  const filteredGroups = navGroups.map((group) => ({
    ...group,
    items: group.items.filter((item) => hasRole(item.roles)),
  })).filter((group) => group.items.length > 0)

  const secondary = user?.email || (user?.role ? ROLE_LABEL[user.role] || user.role : '')

  return (
    <aside
      className={`sidebar-frame sticky top-0 z-40 flex shrink-0 flex-col self-start bg-[#F3F4F6] transition-[width] duration-150 ease-out ${
        collapsed ? 'w-sidebar-collapsed' : 'w-sidebar'
      }`}
    >
      <div className={`flex h-[52px] shrink-0 items-center ${collapsed ? 'justify-center' : 'gap-2 px-2'}`}>
        {collapsed ? (
          <>
          <button
            ref={expandRef}
            type="button"
            onClick={onToggleCollapse}
            onMouseEnter={() => setExpandTip(true)}
            onMouseLeave={() => setExpandTip(false)}
            onFocus={() => setExpandTip(true)}
            onBlur={() => setExpandTip(false)}
            aria-label="Expand sidebar"
            className="group/collapse relative flex h-9 w-9 items-center justify-center rounded-[6px] text-[#57534E] outline-none hover:bg-[#EFEBE4] hover:text-[#171717] focus-visible:bg-[#EFEBE4]"
          >
            <span className="absolute inset-0 flex items-center justify-center group-hover/collapse:opacity-0 group-focus-visible/collapse:opacity-0">
              {brand.logo_light_data_uri
                ? <img src={brand.logo_light_data_uri} alt="" className="h-7 max-w-[28px] w-auto object-contain" />
                : <BrandSymbol className="w-7 h-auto" alt="" />}
            </span>
            <PanelLeft size={18} strokeWidth={1.75} className="opacity-0 group-hover/collapse:opacity-100 group-focus-visible/collapse:opacity-100" />
          </button>
          <RailTooltip open={expandTip} anchorRef={expandRef}>Expand sidebar</RailTooltip>
          </>
        ) : (
          <>
            <div className="flex min-w-0 flex-1 items-center gap-2.5 overflow-hidden">
              {brand.logo_light_data_uri ? <img src={brand.logo_light_data_uri} alt="" className="h-7 w-auto" /> : <BrandSymbol className="w-7 h-auto shrink-0" alt="" />}
              <span className="overflow-hidden whitespace-nowrap text-base">
                <BrandWordmark name={brand.product_name} />
              </span>
            </div>
            <button
              type="button"
              onClick={onToggleCollapse}
              aria-label="Collapse sidebar"
              className="group/collapse relative flex h-8 w-8 shrink-0 items-center justify-center rounded-lg text-[#57534E] transition-colors hover:bg-[#F5F5F4] hover:text-[#171717]"
            >
              <PanelLeft size={18} strokeWidth={1.75} />
              <span role="tooltip" className="pointer-events-none absolute right-0 top-full z-[9999] mt-1 whitespace-nowrap rounded-md border border-[#E7E3DC] bg-white px-2 py-1 text-xs text-[#1C1917] opacity-0 group-hover/collapse:opacity-100 group-focus-visible/collapse:opacity-100">
                Collapse sidebar
              </span>
            </button>
          </>
        )}
      </div>

      <nav className="min-h-0 flex-1 overflow-hidden">
        <div className={`sidebar-scroll py-4 ${collapsed ? '' : 'px-2'}`}>
        {filteredGroups.map((group, gi) => (
          <div key={group.label} className={gi > 0 ? 'mt-8' : ''}>
            <AnimatePresence>
              {!collapsed && (
                <motion.div
                  initial={{ opacity: 0, height: 0 }}
                  animate={{ opacity: 1, height: 'auto' }}
                  exit={{ opacity: 0, height: 0 }}
                  className="mb-2 px-2.5"
                >
                  <span className="text-[12px] font-medium text-[#57534E]">
                    {group.label}
                  </span>
                </motion.div>
              )}
            </AnimatePresence>
            <div className="flex flex-col gap-1.5">
            {group.items.map((item) => {
              const isActive = item.path === '/'
                ? location.pathname === '/'
                : location.pathname === item.path || location.pathname.startsWith(`${item.path}/`)
              const Icon = item.icon
              return (
                <button
                  key={item.path}
                  type="button"
                  onClick={() => navigate(item.path)}
                  title={collapsed ? item.label : undefined}
                  className={`${navItemBase} ${collapsed ? 'mx-auto h-9 w-9 justify-center' : 'h-9 w-full px-2.5'} ${isActive ? navItemActive : navItemDefault}`}
                >
                  <Icon size={20} className={`shrink-0 ${isActive ? 'text-[#171717]' : 'text-[#57534E] group-hover:text-[#171717]'}`} />
                  <AnimatePresence>
                    {!collapsed && (
                      <motion.span
                        initial={{ opacity: 0, width: 0 }}
                        animate={{ opacity: 1, width: 'auto' }}
                        exit={{ opacity: 0, width: 0 }}
                        className="overflow-hidden whitespace-nowrap text-left"
                      >
                        {item.label}
                      </motion.span>
                    )}
                  </AnimatePresence>
                </button>
              )
            })}
            </div>
          </div>
        ))}
        </div>
      </nav>
      <div className={collapsed ? 'flex shrink-0 justify-center pb-3' : 'shrink-0 px-2 pb-3'}>
        <DropdownMenu open={accountOpen} onOpenChange={setAccountOpen}>
          <DropdownMenuTrigger asChild>
            <button
              type="button"
              aria-label="Account menu"
              className={collapsed
                ? 'flex items-center justify-center rounded-lg outline-none focus-visible:ring-[3px] focus-visible:ring-[rgba(23,23,23,0.16)]'
                : 'flex w-full items-center gap-2.5 rounded-[6px] px-2.5 py-1.5 text-left outline-none hover:bg-[#EFEBE4] focus-visible:ring-[3px] focus-visible:ring-[rgba(23,23,23,0.16)] data-[state=open]:bg-[#EFEBE4]'}
            >
              <ProfileAvatar user={user} />
              {!collapsed && (
                <>
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-[13px] font-medium text-[#1C1917]">{user?.name || 'Account'}</span>
                    {secondary && <span className="block truncate text-[12px] text-[#6B6560]">{secondary}</span>}
                  </span>
                  <ChevronUp size={16} className="shrink-0 text-[#6B6560]" />
                </>
              )}
            </button>
          </DropdownMenuTrigger>
          <DropdownMenuContent
            side={collapsed ? 'right' : 'top'}
            align={collapsed ? 'end' : 'start'}
            sideOffset={8}
            avoidCollisions={collapsed}
            className={`${collapsed ? 'w-[212px]' : 'w-[var(--radix-dropdown-menu-trigger-width)]'} rounded-lg border border-[#E7E3DC] bg-white p-2 shadow-none`}
          >
            {user?.email && (
              <div className="truncate px-3 py-2 text-[12px] text-[#6B6560]">{user.email}</div>
            )}
            <DropdownMenuItem className="cursor-pointer rounded-md px-3 py-2.5 text-[13px]" onSelect={() => navigate('/settings')}>
              <User size={16} /> Profile
            </DropdownMenuItem>
            <DropdownMenuItem className="cursor-pointer rounded-md px-3 py-2.5 text-[13px]" onSelect={() => navigate('/settings')}>
              <Settings size={16} /> Settings
            </DropdownMenuItem>
            <DropdownMenuSeparator />
            <DropdownMenuItem className="cursor-pointer rounded-md px-3 py-2.5 text-[13px] text-[#991B1B] focus:text-[#991B1B]" onSelect={() => logout()}>
              <LogOut size={16} /> Sign out
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
      </div>
    </aside>
  )
}

export default Navbar
