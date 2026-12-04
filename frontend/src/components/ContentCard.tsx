import type { FC, ReactNode } from 'react'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/Card'

interface ContentCardProps {
  title?: string
  actions?: ReactNode
  children: ReactNode
  className?: string
  contentClassName?: string
  noPadding?: boolean
}

const ContentCard: FC<ContentCardProps> = ({ title, actions, children, className = '', contentClassName = '', noPadding = false }) => {
  const contentClass = [noPadding ? '' : 'p-6', contentClassName].filter(Boolean).join(' ')
  return (
    <Card className={`sh-card-hover ${className}`}>
      {(title || actions) && (
        <CardHeader className="border-b border-[#F1F5F9] px-6 py-4">
          {title && <CardTitle>{title}</CardTitle>}
          {actions && <div className="flex items-center gap-2">{actions}</div>}
        </CardHeader>
      )}
      <CardContent className={contentClass}>
        {children}
      </CardContent>
    </Card>
  )
}

export default ContentCard
