// Grouping for the Health Checks grid on the analysis results page.
//
// By severity is the original layout: one grid, worst grade first.
// By category groups checks under the rulebook category (OS Base, CPU, ...),
// in catalog order, with the same severity order inside each group.

export type CheckGrouping = 'severity' | 'category'

export const CHECK_GROUPING_STORAGE_KEY = 'shp.analysis.checkGrouping'

export const GRADE_RANK: Record<string, number> = { Critical: 0, Moderate: 1, Low: 2, Pass: 3, Info: 4 }

export const CATEGORY_ORDER = ['OS Base', 'CPU', 'Memory', 'Network I/O', 'Disk I/O', 'Security', 'VIOS'] as const

const PREFIX_CATEGORY: Record<string, string> = {
    OS: 'OS Base',
    CPU: 'CPU',
    MEM: 'Memory',
    NET: 'Network I/O',
    DSK: 'Disk I/O',
    SEC: 'Security',
    VIO: 'VIOS',
}

export interface GroupableCheck {
    check_id: string
    grade: string
    category?: string
}

export interface CheckGroup<T> {
    key: string
    label: string | null
    checks: T[]
}

/** Rulebook category from the stored check, or from its ID prefix (DSK-09 is Disk I/O). */
export function checkCategory(check: GroupableCheck): string {
    const stored = String(check.category || '').trim()
    if (stored) return stored
    const prefix = String(check.check_id || '').split('-')[0].toUpperCase()
    return PREFIX_CATEGORY[prefix] || 'Other'
}

/** Worst grade first. Checks with the same grade keep their catalog order. */
export function sortBySeverity<T extends GroupableCheck>(checks: readonly T[]): T[] {
    return [...checks].sort((a, b) => (GRADE_RANK[a.grade] ?? 9) - (GRADE_RANK[b.grade] ?? 9))
}

export function groupChecks<T extends GroupableCheck>(checks: readonly T[], mode: CheckGrouping): CheckGroup<T>[] {
    const sorted = sortBySeverity(checks)
    if (mode === 'severity') return sorted.length ? [{ key: 'all', label: null, checks: sorted }] : []
    const buckets = new Map<string, T[]>()
    for (const check of sorted) {
        const category = checkCategory(check)
        buckets.set(category, [...(buckets.get(category) || []), check])
    }
    const order = (name: string) => {
        const index = (CATEGORY_ORDER as readonly string[]).indexOf(name)
        return index === -1 ? CATEGORY_ORDER.length : index
    }
    return [...buckets.entries()]
        .sort(([a], [b]) => order(a) - order(b) || a.localeCompare(b))
        .map(([category, items]) => ({ key: category, label: category, checks: items }))
}

export function readCheckGrouping(): CheckGrouping {
    try {
        return window.localStorage.getItem(CHECK_GROUPING_STORAGE_KEY) === 'category' ? 'category' : 'severity'
    } catch {
        return 'severity'
    }
}

export function saveCheckGrouping(mode: CheckGrouping): void {
    try {
        window.localStorage.setItem(CHECK_GROUPING_STORAGE_KEY, mode)
    } catch {
        // Private mode or storage disabled: the choice lasts for this visit only.
    }
}
