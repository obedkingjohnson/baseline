import type { FC } from 'react'
import { Link } from 'react-router-dom'
import { BrandLogo } from '@/components/Brand'
import { Button } from '@/components/ui/button'

const NotFound: FC = () => (
  <div className="min-h-[100dvh] bg-white flex flex-col px-6 py-8 md:px-20 md:py-16">
    <Link to="/" aria-label="Baseline home"><BrandLogo className="h-9 w-auto" /></Link>
    <div className="flex-1 flex flex-col items-start justify-center max-w-[440px]">
      <p className="text-sm font-semibold text-[#9C4221] mb-2">404</p>
      <h1 className="text-h1 text-[#1C1917] mb-2">Page not found</h1>
      <p className="text-body-lg text-[#57534E] mb-8">The page you are looking for does not exist or has moved.</p>
      <Button asChild><Link to="/">Back to dashboard</Link></Button>
    </div>
  </div>
)

export default NotFound
