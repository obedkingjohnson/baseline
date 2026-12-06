import { useState } from 'react'
import type { FC, ReactNode } from 'react'
import { Navigate } from 'react-router-dom'
import Navbar from './Navbar'
import TopBar from './TopBar'
import Footer from './Footer'
import { useAuth } from '@/contexts/AuthContext'
import OnboardingChecklist from '@/components/OnboardingChecklist'

interface LayoutProps {
  children: ReactNode
}

const Layout: FC<LayoutProps> = ({ children }) => {
  const { isAuthenticated } = useAuth()
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false)

  if (!isAuthenticated) {
    return <Navigate to="/login" replace />
  }

  return (
    <div className="flex h-[100dvh] max-h-[100dvh] overflow-hidden bg-[#F3F4F6]">
      <Navbar
        collapsed={sidebarCollapsed}
        onToggleCollapse={() => setSidebarCollapsed((v) => !v)}
      />

      <div className="min-h-0 min-w-0 flex-1 overflow-y-auto overflow-x-clip">
        <div className="flex min-h-full min-w-0 p-2">
          <div className="flex min-h-[calc(100dvh-16px)] min-w-0 flex-1 flex-col overflow-hidden rounded-[8px] border border-[#E5E7EB] bg-white">
            <TopBar />
            <OnboardingChecklist />
            <main className="min-w-0 flex-1 overflow-x-visible bg-white px-6 py-5 pb-12">
              <div className="min-w-0 w-full">
                {children}
              </div>
            </main>
            <Footer />
          </div>
        </div>
      </div>
    </div>
  )
}

export default Layout
