import type { FC } from 'react'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { cn } from '@/lib/utils'

export type AppSelectOption = { value: string; label: string; disabled?: boolean }

/** Radix Select rejects empty-string item values; map them through this sentinel. */
const EMPTY = '__app_select_empty__'

export interface AppSelectProps {
  value: string
  onValueChange: (value: string) => void
  options: AppSelectOption[]
  placeholder?: string
  disabled?: boolean
  className?: string
  triggerClassName?: string
  id?: string
  'aria-label'?: string
  /** default = h-10 (matches .sh-input); sm = h-8 for compact filter bars */
  size?: 'default' | 'sm'
  /** Shown as a disabled row when there are no options, so the list never opens as an invisible sliver. */
  emptyText?: string
  /** Keep the list on the bottom edge of the trigger instead of shrinking it into a clipping parent. */
  avoidCollisions?: boolean
  align?: 'start' | 'center' | 'end'
  contentClassName?: string
  itemClassName?: string
}

/**
 * Shared select used across the app. Matches Script Repository styling:
 * equal left/right padding, label and chevron spaced apart, panel opens below
 * the trigger (flips up only if needed), width at least the trigger width,
 * options never wrap. Trigger grows to fit the longest option label.
 */
export const AppSelect: FC<AppSelectProps> = ({
  value,
  onValueChange,
  options,
  placeholder = 'Select…',
  disabled,
  className,
  triggerClassName,
  id,
  'aria-label': ariaLabel,
  size = 'default',
  emptyText = 'No options available',
  avoidCollisions = true,
  align = 'start',
  contentClassName,
  itemClassName,
}) => {
  const longest = Math.max(
    placeholder.length,
    ...options.map((o) => String(o.label ?? '').length),
  )
  // ch units track the longest label; +2.75rem covers equal padding and chevron.
  const minWidth = `calc(${Math.max(longest, 6)}ch + 2.75rem)`

  const selectedLabel = options.find((o) => o.value === value)?.label
  const toInternal = (v: string) => (v === '' ? EMPTY : v)
  const fromInternal = (v: string) => (v === EMPTY ? '' : v)
  const hasEmptyOption = options.some((o) => o.value === '')
  // A full-width field belongs to its grid cell. A content min-width here
  // overflows the cell and the two controls in a pair run into each other.
  const fill = /(?:^|\s)!?w-full(?:\s|$)/.test(`${className ?? ''} ${triggerClassName ?? ''}`)

  return (
    <Select
      value={toInternal(value)}
      onValueChange={(v) => onValueChange(fromInternal(v))}
      disabled={disabled}
    >
      <SelectTrigger
        id={id}
        aria-label={ariaLabel}
        title={selectedLabel ? String(selectedLabel) : placeholder}
        size={size}
        style={fill ? undefined : { minWidth }}
        className={cn(
          // Match .sh-input: white field, slate border, equal padding, no shadow.
          'sh-input !h-8 !shadow-none bg-white text-[#1C1917] justify-between gap-2 px-3',
          'data-[size=sm]:!h-8 data-[size=sm]:text-xs data-[size=sm]:px-3',
          '[&_svg]:text-[#6B6560] [&_svg]:opacity-100',
          fill
            ? 'w-full min-w-0 max-w-full overflow-hidden *:data-[slot=select-value]:min-w-0 *:data-[slot=select-value]:truncate'
            : 'w-auto max-w-full *:data-[slot=select-value]:line-clamp-none *:data-[slot=select-value]:whitespace-nowrap',
          triggerClassName,
          className,
        )}
      >
        <SelectValue placeholder={placeholder} />
      </SelectTrigger>
      <SelectContent
        position="popper"
        side="bottom"
        align={align}
        sideOffset={4}
        avoidCollisions={avoidCollisions}
        className={cn(
          // Portalled to <body>; popups use the top layer of the z-index scale
          // (see index.css) so no modal, drawer or toast can cover them.
          '!z-[9999]',
          'bg-white text-[#1C1917] border border-[#E7E3DC] shadow-none rounded-input',
          'min-w-[var(--radix-select-trigger-width)] w-[var(--radix-select-trigger-width)]',
          avoidCollisions
            ? 'max-h-[min(20rem,var(--radix-select-content-available-height))]'
            : '!max-h-none !overflow-visible',
          contentClassName,
        )}
      >
        {!hasEmptyOption && (
          <SelectItem value={EMPTY} className="hidden" disabled>
            {placeholder}
          </SelectItem>
        )}
        {options.length === 0 && (
          <SelectItem value="__app_select_none__" disabled className="whitespace-nowrap text-[#6B6560]">
            {emptyText}
          </SelectItem>
        )}
        {options.map((o) => (
          <SelectItem
            key={toInternal(o.value) || o.label}
            value={toInternal(o.value)}
            disabled={o.disabled}
            title={String(o.label)}
            className={cn(
              'whitespace-nowrap cursor-pointer focus:bg-[#F7F5F2] focus:text-[#1C1917]',
              itemClassName,
            )}
          >
            <span className="block max-w-[20rem] truncate" title={String(o.label)}>{o.label}</span>
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  )
}

export default AppSelect
