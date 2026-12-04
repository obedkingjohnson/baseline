import { describe, expect, it } from 'vitest'
import { analysisHasRawCapture, categoryInclusion, groupInclusion } from '@/utils/scoreExclusions'

describe('score exclusion checkbox state', () => {
  it('marks a category mixed when only some of its metrics are excluded', () => {
    const keys = ['load_average_1m', 'load_average_5m', 'wait_percent', 'idle_percent']
    expect(categoryInclusion(keys, false, ['cpu_processor:load_average_1m', 'cpu_processor:load_average_5m'], 'cpu_processor')).toBe('some')
    expect(categoryInclusion(keys, false, [], 'cpu_processor')).toBe('on')
    expect(categoryInclusion(keys, true, [], 'cpu_processor')).toBe('off')
    expect(categoryInclusion(keys, false, keys.map((key) => `cpu_processor:${key}`), 'cpu_processor')).toBe('off')
    expect(groupInclusion(['on', 'some', 'on'])).toBe('some')
    expect(groupInclusion(['on', 'on'])).toBe('on')
    expect(groupInclusion(['off', 'off'])).toBe('off')
  })

  it('does not treat a JSON collector archive as a raw capture', () => {
    const jsonArchive = {
      parser_used: 'json_schema_v2',
      parsed_metrics: {
        categories: { cpu_processor: { metrics: { wait_percent: { score: 30 } } } },
      },
      raw_sections: { collection: '##### [C01] date\nstored inside the JSON archive' },
    }
    expect(analysisHasRawCapture(jsonArchive, 'host-20261017T080000Z.tar.gz')).toBe(false)
    expect(analysisHasRawCapture({
      parsed_metrics: { categories: { cpu_processor: { metrics: {} } } },
      raw_sections: { collection: '##### [C01] date\n' },
    }, 'host.tar.gz')).toBe(false)
    expect(analysisHasRawCapture({
      parsed_metrics: { archive_contents: 'json_only' },
    }, 'host.tar.gz')).toBe(false)
    expect(analysisHasRawCapture({
      parsed_metrics: { assessment: { input_kind: 'raw_command_output' } },
    }, 'capture.txt')).toBe(true)
    expect(analysisHasRawCapture({
      parsed_metrics: { assessment: { score_model: 'collected_equal_weight', input_kind: 'collector_archive' } },
      raw_sections: { collection: '##### [C02] uname\nAIX host\n' },
    }, 'host.tar.gz')).toBe(true)
    expect(analysisHasRawCapture(undefined, 'notes.txt')).toBe(false)
    expect(analysisHasRawCapture(undefined, 'pending.tar.gz')).toBe(true)
  })
})
