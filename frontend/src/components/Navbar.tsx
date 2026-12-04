import { BrandSymbol, BrandWordmark } from '@/components/Brand'
import type { FC } from 'react'
import { useEffect, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { motion, AnimatePresence } from 'framer-motion'
import {
  LayoutDashboard,
  Activity,
  Bell,
  Users,
  HardDrive,
  FileCode2,
  Upload,
  ShieldCheck,
  FileText,
  CalendarClock,
  PanelLeft,
  Settings,
} from 'lucide-react'
import { useAuth, type UserRole } from '@/contexts/AuthContext'
import { useBranding } from '@/contexts/BrandingContext'
import { apiFetch } from '@/utils/api'
import AppSelect from '@/components/AppSelect'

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

const navGroups: NavGroup[] = [
  {
    label: 'Estate',
    items: [
      { label: 'Overview', icon: LayoutDashboard, path: '/', roles: ['PLATFORM_ADMIN', 'CLIENT_ADMIN', 'OPERATOR', 'READ_ONLY', 'AUDITOR'] },
      { label: 'Trends', icon: Activity, path: '/analytics', roles: ['PLATFORM_ADMIN', 'CLIENT_ADMIN', 'OPERATOR', 'READ_ONLY', 'AUDITOR'] },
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
    ],
  },
]

const navItemBase = 'group flex min-w-0 w-full items-center gap-2.5 h-9 px-2.5 rounded-[6px] text-[13px] transition-colors duration-150 ease-out cursor-pointer'
const navItemDefault = 'text-[#44403C] hover:bg-[#EFEBE4] hover:text-[#1C1917]'
const navItemActive = 'text-[#171717] bg-white font-medium'

interface NavbarProps {
  collapsed: boolean
  onToggleCollapse: () => void
}

const Navbar: FC<NavbarProps> = ({ collapsed, onToggleCollapse }) => {
  const location = useLocation()
  const navigate = useNavigate()
  const { hasRole } = useAuth()
  const brand = useBranding()
  const [clients, setClients] = useState<{ id: string; name: string }[]>([])
  useEffect(() => {
    apiFetch('/api/v1/clients/?page_size=50').then((data) => {
      const items = Array.isArray(data) ? data : (data?.items || [])
      setClients(items.map((item: { id: string; name: string }) => ({ id: item.id, name: item.name })))
    }).catch(() => setClients([]))
  }, [])
  const clientValue = location.pathname.startsWith('/clients/') ? location.pathname.split('/')[2] : 'all'

  const handleNavClick = (path: string) => {
    navigate(path)
  }

  const filteredGroups = navGroups.map((group) => ({
    ...group,
    items: group.items.filter((item) => hasRole(item.roles)),
  })).filter((group) => group.items.length > 0)

  return (
    <aside
      className={`sticky top-0 z-40 flex min-h-screen shrink-0 flex-col self-stretch bg-[#F3F4F6] transition-[width] duration-150 ease-out ${
        collapsed ? 'w-sidebar-collapsed' : 'w-sidebar'
      }`}
    >
      <div className="sticky top-0 flex h-screen flex-col">
      {/* Logo area. Collapsed, the centred symbol is the expand control. */}
      <div className={`flex items-center h-[52px] ${collapsed ? 'justify-center px-2' : 'gap-2 px-3'}`}>
        {collapsed ? (
          <button
            type="button"
            onClick={onToggleCollapse}
            aria-label="Expand sidebar"
            className="group/collapse relative flex h-8 w-full items-center justify-center rounded-lg text-[#57534E] hover:bg-[#F5F5F4] transition-colors"
          >
            {brand.logo_light_data_uri
              ? <img src={brand.logo_light_data_uri} alt="" className="h-7 max-w-[40px] w-auto object-contain" />
              : <BrandSymbol className="w-7 h-auto" alt="" />}
            <span role="tooltip" className="pointer-events-none absolute right-0 top-full z-[9999] mt-1 whitespace-nowrap rounded-md border border-[#E7E3DC] bg-white px-2 py-1 text-xs text-[#1C1917] opacity-0 group-hover/collapse:opacity-100 group-focus-visible/collapse:opacity-100">
              Expand sidebar
            </span>
          </button>
        ) : (
          <>
            <div className="flex items-center gap-3 overflow-hidden min-w-0 flex-1">
              {brand.logo_light_data_uri ? <img src={brand.logo_light_data_uri} alt="" className="h-7 w-auto" /> : <BrandSymbol className="w-7 h-auto shrink-0" alt="" />}
              <span className="text-base whitespace-nowrap overflow-hidden">
                <BrandWordmark name={brand.product_name} />
              </span>
            </div>
            <button
              type="button"
              onClick={onToggleCollapse}
              aria-label="Collapse sidebar"
              className="group/collapse relative w-8 h-8 flex-shrink-0 flex items-center justify-center rounded-lg text-[#57534E] hover:text-[#171717] hover:bg-[#F5F5F4] transition-colors"
            >
              <PanelLeft size={18} strokeWidth={1.75} />
              <span role="tooltip" className="pointer-events-none absolute right-0 top-full z-[9999] mt-1 whitespace-nowrap rounded-md border border-[#E7E3DC] bg-white px-2 py-1 text-xs text-[#1C1917] opacity-0 group-hover/collapse:opacity-100 group-focus-visible/collapse:opacity-100">
                Collapse sidebar
              </span>
            </button>
          </>
        )}
      </div>
      {!collapsed && (
        <div className="min-w-0 px-3 pb-2">
          <AppSelect
            className="w-full"
            triggerClassName="w-full"
            aria-label="Client"
            value={clients.some((client) => client.id === clientValue) ? clientValue : 'all'}
            onValueChange={(value) => navigate(value === 'all' ? '/clients' : `/clients/${value}`)}
            options={[{ value: 'all', label: 'All clients' }, ...clients.map((client) => ({ value: client.id, label: client.name }))]}
          />
        </div>
      )}

      {/* Navigation groups. Padding lives on the nav, not as a margin on a full-width row, so the active highlight cannot spill out and open a horizontal scrollbar. */}
      <nav className="flex-1 overflow-x-hidden overflow-y-auto px-2 py-4">
        {filteredGroups.map((group, gi) => (
          <div key={group.label} className={gi > 0 ? 'mt-8' : ''}>
            <AnimatePresence>
              {!collapsed && (
                <motion.div
                  initial={{ opacity: 0, height: 0 }}
                  animate={{ opacity: 1, height: 'auto' }}
                  exit={{ opacity: 0, height: 0 }}
                  className="px-2.5 mb-2"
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
                  onClick={() => handleNavClick(item.path)}
                  title={collapsed ? item.label : undefined}
                  className={`${navItemBase} ${isActive ? navItemActive : navItemDefault}`}
                >
                  <Icon size={20} className={`flex-shrink-0 ${isActive ? 'text-[#171717]' : 'text-[#57534E] group-hover:text-[#171717]'}`} />
                  <AnimatePresence>
                    {!collapsed && (
                      <motion.span
                        initial={{ opacity: 0, width: 0 }}
                        animate={{ opacity: 1, width: 'auto' }}
                        exit={{ opacity: 0, width: 0 }}
                        className="whitespace-nowrap overflow-hidden text-left"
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
      </nav>
      <div className="px-2 pb-3">
        <button
          type="button"
          onClick={() => navigate('/settings')}
          className={`${navItemBase} ${location.pathname.startsWith('/settings') ? navItemActive : navItemDefault}`}
        >
          <Settings size={16} className="flex-shrink-0" />
          {!collapsed && <span>Settings</span>}
        </button>
      </div>
      </div>

    </aside>
  )
}

export default Navbar
