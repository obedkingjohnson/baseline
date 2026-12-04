import type { FC, ReactNode } from 'react'

interface PageHeaderProps {
  title: string
  subtitle?: string
  actions?: ReactNode
  className?: string
}

const PageHeader: FC<PageHeaderProps> = ({ title, subtitle, actions, className = '' }) => {
  return (
    <div className={`flex flex-col sm:flex-row sm:items-end sm:justify-between gap-4 mb-8 min-w-0 ${className}`}>
      <div className="min-w-0 max-w-[40rem]">
        <h1 className="text-h1 text-[#1C1917] text-balance">{title}</h1>
        {subtitle && <p className="text-[14px] leading-6 text-[#44403C] mt-2 max-w-[36rem] text-pretty">{subtitle}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center justify-end gap-2 shrink-0">{actions}</div>}
    </div>
  )
}

export default PageHeader
