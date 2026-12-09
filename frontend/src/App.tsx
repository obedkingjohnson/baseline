import {lazy, Suspense, type ComponentType, type LazyExoticComponent} from 'react'
import {Routes, Route, Navigate} from 'react-router-dom'
import {AuthProvider, useAuth} from '@/contexts/AuthContext'
import {BrandingProvider} from '@/contexts/BrandingContext'
import Layout from '@/components/Layout'
import Login from '@/pages/Login'
import SSOCallback from '@/pages/SSOCallback.tsx'
import NotFound from '@/pages/NotFound'
import AcceptInvite from '@/pages/AcceptInvite'
import { BrandLoading } from '@/components/Brand'

// Route-level code splitting (audit L-5): each page is its own chunk and is
// downloaded the first time its route is opened. Login and the SSO callback
// stay in the main bundle so the first screen paints without a second request.
const Dashboard = lazy(() => import('@/pages/Dashboard'))
const Scripts = lazy(() => import('@/pages/Scripts'))
const Systems = lazy(() => import('@/pages/Systems.tsx'))
const Upload = lazy(() => import('@/pages/Upload'))
const AnalysisResults = lazy(() => import('@/pages/AnalysisResult.tsx'))
const Analytics = lazy(() => import('@/pages/Analytics'))
const Clients = lazy(() => import('@/pages/Clients'))
const ClientDetail = lazy(() => import('@/pages/ClientDetail'))
const Assets = lazy(() => import('@/pages/Assets'))
const AssetDetail = lazy(() => import('@/pages/AssetDetail'))
const Alerts = lazy(() => import('@/pages/Alerts'))
const Fleet = lazy(() => import('@/pages/Fleet'))
const Dashboards = lazy(() => import('@/pages/Dashboards'))
const Integrations = lazy(() => import('@/pages/Integrations'))
const Intelligence = lazy(() => import('@/pages/Intelligence'))
const MetricRules = lazy(() => import('@/pages/MetricRules'))
const MetricHistory = lazy(() => import('@/pages/MetricHistory'))
const Operations = lazy(() => import('@/pages/Operations'))
const Reports = lazy(() => import('@/pages/Reports'))
const ReportBuilder = lazy(() => import('@/pages/ReportBuilder'))
const Users = lazy(() => import('@/pages/Users'))
const Audit = lazy(() => import('@/pages/Audit'))
const Settings = lazy(() => import('@/pages/Settings'))
const Guide = lazy(() => import('@/pages/Guide'))

const PageFallback = () => <BrandLoading />

const page = (Page: LazyExoticComponent<ComponentType>) => (
  <Layout>
    <Suspense fallback={<PageFallback />}>
      <Page />
    </Suspense>
  </Layout>
)

const GuestRoute = ({ children }: { children: React.ReactNode }) => {
  const { isAuthenticated } = useAuth()
  if (isAuthenticated) return <Navigate to="/" replace />
  return <>{children}</>
}

function Shell({children}: {children: React.ReactNode}) {
  const {isAuthenticated} = useAuth()
  return <BrandingProvider authenticated={isAuthenticated}>{children}</BrandingProvider>
}

function App() {
  return (
    <AuthProvider>
      <Shell>
      <Routes>
        <Route path="/login" element={<GuestRoute><Login /></GuestRoute>} />
        <Route path="/accept-invite" element={<AcceptInvite />} />
        <Route path="/sso-callback" element={<GuestRoute><SSOCallback /></GuestRoute>} />
        <Route path="/" element={page(Dashboard)} />
        <Route path="/scripts" element={page(Scripts)} />
        <Route path="/systems" element={page(Systems)} />
        <Route path="/upload" element={page(Upload)} />
        <Route path="/upload/:uploadId/results" element={page(AnalysisResults)} />
        <Route path="/analytics" element={page(Analytics)} />
        <Route path="/clients" element={page(Clients)} />
        <Route path="/clients/:id" element={page(ClientDetail)} />
        <Route path="/assets" element={page(Assets)} />
        <Route path="/assets/:id" element={page(AssetDetail)} />
        <Route path="/alerts" element={page(Alerts)} />
        <Route path="/alerts/rules" element={page(MetricRules)} />
        <Route path="/alerts/history" element={page(MetricHistory)} />
        <Route path="/live" element={page(Fleet)} />
        <Route path="/dashboards" element={page(Dashboards)} />
        <Route path="/dashboards/:id" element={page(Dashboards)} />
        <Route path="/integrations" element={page(Integrations)} />
        <Route path="/intelligence" element={page(Intelligence)} />
        <Route path="/operations" element={page(Operations)} />
        <Route path="/reports" element={page(Reports)} />
        <Route path="/reports/builder" element={page(ReportBuilder)} />
        <Route path="/users" element={page(Users)} />
        <Route path="/audit" element={page(Audit)} />
        <Route path="/settings" element={page(Settings)} />
        <Route path="/guide" element={page(Guide)} />
        <Route path="*" element={<NotFound />} />
      </Routes>
      </Shell>
    </AuthProvider>
  )
}

export default App
