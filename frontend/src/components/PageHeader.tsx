import type { FC, ReactNode } from 'react'

interface PageHeaderProps {
  title: string
  subtitle?: string
  actions?: ReactNode
  className?: string
}

const PageHeader: FC<PageHeaderProps> = ({ title, subtitle, actions, className = '' }) => {
  return (
    <div className={`flex flex-col sm:flex-row sm:items-start sm:justify-between gap-3 mb-6 min-w-0 ${className}`}>
      <div className="min-w-0">
        <h1 className="text-h1 text-[#1C1917]">{title}</h1>
        {subtitle && <p className="text-sm text-[#44403C] mt-2 max-w-xl">{subtitle}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2 max-w-full">{actions}</div>}
    </div>
  )
}

export default PageHeader
