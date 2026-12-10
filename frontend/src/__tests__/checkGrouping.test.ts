import { afterEach, describe, expect, it } from 'vitest'
import {
    CHECK_GROUPING_STORAGE_KEY, checkCategory, groupChecks, readCheckGrouping, saveCheckGrouping, sortBySeverity,
} from '@/utils/checkGrouping'

const checks = [
    { check_id: 'OS-03', grade: 'Pass', category: 'OS Base' },
    { check_id: 'DSK-01', grade: 'Critical' },
    { check_id: 'CPU-11', grade: 'Info', category: 'CPU' },
    { check_id: 'OS-08', grade: 'Critical', category: 'OS Base' },
    { check_id: 'MEM-05', grade: 'Low', category: 'Memory' },
    { check_id: 'OS-10', grade: 'Moderate', category: 'OS Base' },
]

describe('checkGrouping', () => {
    afterEach(() => window.localStorage.clear())

    it('falls back to the ID prefix for the category', () => {
        expect(checkCategory({ check_id: 'DSK-09', grade: 'Pass' })).toBe('Disk I/O')
        expect(checkCategory({ check_id: 'VIO-05', grade: 'Pass' })).toBe('VIOS')
        expect(checkCategory({ check_id: 'ZZ-01', grade: 'Pass' })).toBe('Other')
    })

    it('sorts worst first and keeps catalog order inside a grade', () => {
        expect(sortBySeverity(checks).map((c) => c.check_id)).toEqual(['DSK-01', 'OS-08', 'OS-10', 'MEM-05', 'OS-03', 'CPU-11'])
    })

    it('by severity is one unlabeled group', () => {
        const groups = groupChecks(checks, 'severity')
        expect(groups).toHaveLength(1)
        expect(groups[0].label).toBeNull()
        expect(groupChecks([], 'severity')).toEqual([])
    })

    it('by category follows catalog order with severity inside each group', () => {
        const groups = groupChecks(checks, 'category')
        expect(groups.map((g) => g.label)).toEqual(['OS Base', 'CPU', 'Memory', 'Disk I/O'])
        expect(groups[0].checks.map((c) => c.check_id)).toEqual(['OS-08', 'OS-10', 'OS-03'])
    })

    it('remembers the choice', () => {
        expect(readCheckGrouping()).toBe('severity')
        saveCheckGrouping('category')
        expect(window.localStorage.getItem(CHECK_GROUPING_STORAGE_KEY)).toBe('category')
        expect(readCheckGrouping()).toBe('category')
    })
})
