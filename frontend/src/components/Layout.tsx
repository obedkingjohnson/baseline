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
    <div className="flex min-h-[100dvh] overflow-x-clip">
      {/* Sidebar */}
      <Navbar
        collapsed={sidebarCollapsed}
        onToggleCollapse={() => setSidebarCollapsed((v) => !v)}
      />

      {/* Main content area */}
      <div
        className={`min-w-0 flex-1 flex flex-col transition-all duration-300 ease-out ${
          sidebarCollapsed ? 'ml-sidebar-collapsed' : 'ml-sidebar'
        }`}
      >
        <TopBar />
        <OnboardingChecklist />
        <main className="min-w-0 flex-1 bg-background p-8 pb-12 overflow-x-visible">
          <div className="min-w-0 w-full max-w-[1440px] mx-auto">
            {children}
          </div>
        </main>
        <Footer />
      </div>
    </div>
  )
}

export default Layout
