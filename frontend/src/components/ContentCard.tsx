import type { FC, ReactNode } from 'react'

interface ContentCardProps {
  title?: string
  actions?: ReactNode
  children: ReactNode
  className?: string
  contentClassName?: string
  noPadding?: boolean
}

const ContentCard: FC<ContentCardProps> = ({ title, actions, children, className = '', contentClassName = '', noPadding = false }) => {
  const contentClass = [noPadding ? '' : 'pt-2', contentClassName].filter(Boolean).join(' ')
  return (
    <section className={`flex h-full flex-col ${className}`}>
      {(title || actions) && (
        <header className="flex items-center justify-between gap-4 border-t border-[#E7E5E4] pt-4">
          {title && <h2 className="text-h3 font-semibold text-[#171717]">{title}</h2>}
          {actions && <div className="flex items-center gap-2">{actions}</div>}
        </header>
      )}
      <div className={contentClass}>
        {children}
      </div>
    </section>
  )
}

export default ContentCard
