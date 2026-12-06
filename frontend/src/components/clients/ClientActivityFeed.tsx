import type { FC } from 'react'
import { Link } from 'react-router-dom'
import { Building2, FolderTree, Layers, Monitor } from 'lucide-react'
import EmptyState from '@/components/EmptyState'
import {
  activityTime,
  actorInitials,
  groupActivityByDay,
  type ActivityEvent,
  type ActivityKind,
} from '@/utils/clientActivity'

const ICONS: Record<ActivityKind, typeof Building2> = {
  client: Building2,
  business_unit: FolderTree,
  system_group: Layers,
  asset: Monitor,
}

const ClientActivityFeed: FC<{ events: ActivityEvent[] }> = ({ events }) => {
  if (events.length === 0) return <EmptyState title="No activity yet" />

  const groups = groupActivityByDay(events)

  return (
    <div>
      {groups.map((group) => (
        <section key={group.label} className="pt-5 first:pt-0">
          <h3 className="pb-1 text-[13px] font-normal text-[#57534E]">{group.label}</h3>
          <ul>
            {group.events.map((event) => {
              const Icon = ICONS[event.kind]
              const name = event.entityHref ? (
                <Link to={event.entityHref} className="font-medium text-[#1C1917] hover:underline">{event.entityName}</Link>
              ) : (
                <span className="font-medium text-[#1C1917]">{event.entityName}</span>
              )
              return (
                <li key={event.id} className="flex items-baseline gap-3 py-2">
                  <Icon size={14} className="shrink-0 translate-y-0.5 text-[#6B6560]" aria-hidden />
                  <span className="w-6 shrink-0 text-[12px] text-[#57534E]">{actorInitials(event.actor)}</span>
                  <p className="min-w-0 flex-1 text-[13px] font-normal leading-5 text-[#1C1917]">
                    {event.verb} {name}
                    {event.detail ? <span className="text-[#44403C]">, {event.detail}</span> : null}
                  </p>
                  <time className="shrink-0 text-[12px] text-[#57534E]" dateTime={event.timestamp}>{activityTime(event.timestamp)}</time>
                </li>
              )
            })}
          </ul>
        </section>
      ))}
    </div>
  )
}

export default ClientActivityFeed
