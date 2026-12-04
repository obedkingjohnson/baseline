import { useState, useCallback } from 'react'
import AppSelect from '@/components/AppSelect'
import type { ReactNode } from 'react'
import { ChevronUp, ChevronDown, ChevronLeft, ChevronRight } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/Card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import LoadingSkeleton from './LoadingSkeleton'
import EmptyState from './EmptyState'

export interface Column<T> {
  key: string
  header: string
  sortable?: boolean
  width?: string
  /** Stay on one line when the table is fitted to the card. */
  nowrap?: boolean
  render?: (row: T) => ReactNode
}

interface DataTableProps<T> {
  columns: Column<T>[]
  data: T[]
  keyExtractor: (row: T) => string
  isLoading?: boolean
  emptyIcon?: string
  emptyTitle?: string
  emptyMessage?: string
  emptyAction?: { label: string; onClick: () => void }
  sortable?: boolean
  /** Fill the container and truncate cells instead of scrolling sideways. */
  fit?: boolean
  pageSize?: number
  pageSizeOptions?: number[]
  className?: string
  rowClassName?: string
  /** Title, filters or actions. Rendered once, in this card, above the table. */
  toolbar?: ReactNode
  onRowClick?: (row: T) => void
}

interface SortState {
  key: string
  direction: 'asc' | 'desc'
}

function DataTable<T>({
  columns,
  data,
  keyExtractor,
  isLoading = false,
  emptyIcon = '/empty-state-assets.svg',
  emptyTitle = 'No data found',
  emptyMessage,
  emptyAction,
  sortable = true,
  fit = false,
  pageSize = 10,
  pageSizeOptions,
  className = '',
  rowClassName = '',
  toolbar,
  onRowClick,
}: DataTableProps<T>) {
  const [sort, setSort] = useState<SortState | null>(null)
  const [page, setPage] = useState(1)
  const [rowsPerPage, setRowsPerPage] = useState(pageSize)

  const handleSort = useCallback((key: string) => {
    if (!sortable) return
    setSort((prev) => {
      if (prev?.key === key) {
        return prev.direction === 'asc' ? { key, direction: 'desc' } : null
      }
      return { key, direction: 'asc' }
    })
    setPage(1)
  }, [sortable])

  const sortedData = sort
    ? [...data].sort((a, b) => {
        const aVal = (a as Record<string, unknown>)[sort.key]
        const bVal = (b as Record<string, unknown>)[sort.key]
        if (typeof aVal === 'number' && typeof bVal === 'number') {
          return sort.direction === 'asc' ? aVal - bVal : bVal - aVal
        }
        const aStr = String(aVal ?? '')
        const bStr = String(bVal ?? '')
        return sort.direction === 'asc' ? aStr.localeCompare(bStr) : bStr.localeCompare(aStr)
      })
    : data

  const totalPages = Math.max(1, Math.ceil(sortedData.length / rowsPerPage))
  const currentPage = Math.min(page, totalPages)
  const paginatedData = sortedData.slice((currentPage - 1) * rowsPerPage, currentPage * rowsPerPage)

  const toolbarNode = toolbar ? <div className="sh-table-toolbar">{toolbar}</div> : null
  const frame = (body: ReactNode) => (
    <Card className={`min-w-0 max-w-full overflow-hidden ${className}`}>
      {toolbarNode}
      {body}
    </Card>
  )

  if (isLoading) {
    return frame(<LoadingSkeleton variant="table" rows={5} />)
  }

  if (data.length === 0) {
    return frame(
      <EmptyState
        icon={emptyIcon}
        title={emptyTitle}
        message={emptyMessage}
        action={emptyAction}
      />,
    )
  }

  return frame(
    <>
      <Table
        containerClassName={fit ? 'w-full max-w-full overflow-x-hidden' : 'w-full max-w-full overflow-x-auto'}
        className={fit ? 'table-fixed w-full' : 'w-full'}
      >
        <TableHeader>
          <TableRow className="border-[#E2E8F0] bg-white hover:bg-white">
            {columns.map((col) => (
              <TableHead
                key={col.key}
                className={`normal-case tracking-normal select-none ${
                  col.sortable && sortable ? 'cursor-pointer hover:text-[#1E293B]' : ''
                }`}
                style={{ width: col.width }}
                onClick={() => col.sortable && sortable ? handleSort(col.key) : undefined}
              >
                <div className="flex items-center gap-1">
                  {col.header}
                  {sortable && col.sortable && (
                    <span className="inline-flex flex-col ml-1">
                      {sort?.key === col.key ? (
                        sort.direction === 'asc' ? (
                          <ChevronUp size={12} className="text-[#1E293B]" />
                        ) : (
                          <ChevronDown size={12} className="text-[#1E293B]" />
                        )
                      ) : (
                        <ChevronUp size={12} className="text-[#CBD5E1]" />
                      )}
                    </span>
                  )}
                </div>
              </TableHead>
            ))}
          </TableRow>
        </TableHeader>
        <TableBody>
          {paginatedData.map((row) => (
            <TableRow
              key={keyExtractor(row)}
              className={`h-11 border-[#E2E8F0] ${onRowClick ? 'cursor-pointer' : ''} ${rowClassName}`}
              onClick={() => onRowClick?.(row)}
            >
              {columns.map((col) => (
                <TableCell
                  key={col.key}
                  className={fit ? (col.nowrap ? 'whitespace-nowrap' : 'whitespace-normal break-words align-middle') : ''}
                  style={col.width ? { width: col.width } : undefined}
                >
                  {col.render ? col.render(row) : String((row as Record<string, unknown>)[col.key] ?? '-')}
                </TableCell>
              ))}
            </TableRow>
          ))}
        </TableBody>
      </Table>

      {/* Pagination */}
      {(data.length > rowsPerPage || (pageSizeOptions?.length ?? 0) > 0) && (
        <div className="sh-table-footer">
          <span className="text-caption text-[#64748B]">
            Showing {((currentPage - 1) * rowsPerPage) + 1} to {Math.min(currentPage * rowsPerPage, sortedData.length)} of {sortedData.length} entries
          </span>
          <div className="flex items-center gap-2">
            {pageSizeOptions && pageSizeOptions.length > 0 && <label className="flex items-center gap-2 text-caption text-[#64748B]">Show
              <AppSelect size="sm" aria-label="Rows per page" value={String(rowsPerPage)}
                onValueChange={(v) => { setRowsPerPage(Number(v)); setPage(1) }}
                options={pageSizeOptions.map(size => ({ value: String(size), label: String(size) }))} />
            </label>}
            <div className="flex items-center gap-1">
            <Button
              variant="ghost"
              size="icon"
              onClick={() => setPage((p) => Math.max(1, p - 1))}
              disabled={currentPage === 1}
              className="text-[#64748B]"
            >
              <ChevronLeft size={16} />
            </Button>
            {Array.from({ length: totalPages }, (_, i) => i + 1).map((p) => (
              <Button
                key={p}
                variant={p === currentPage ? 'default' : 'ghost'}
                onClick={() => setPage(p)}
                className="min-w-[28px] h-7 px-1.5"
              >
                {p}
              </Button>
            ))}
            <Button
              variant="ghost"
              size="icon"
              onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
              disabled={currentPage === totalPages}
              className="text-[#64748B]"
            >
              <ChevronRight size={16} />
            </Button>
            </div>
          </div>
        </div>
      )}
    </>
  )
}

export default DataTable
