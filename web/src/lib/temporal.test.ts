import { describe, expect, it } from 'vitest'
import type { Architecture } from '../types'
import { parseTemporalScenarioImport, validateTemporalScenario } from './temporal'

const architecture: Architecture = {
  version: 1,
  system: { id: 'test' },
  components: [
    { id: 'api', kind: 'service', criticality: 'critical', failure_domains: [], initial_state: 'HEALTHY', tags: [] },
    { id: 'db', kind: 'database', criticality: 'high', failure_domains: [], initial_state: 'HEALTHY', tags: [] },
  ],
  dependency_groups: [{ id: 'api-db', consumer: 'api', providers: ['db'], mode: 'all', provenance: 'declared' }],
  failure_domains: [{ id: 'zone-a', kind: 'zone' }],
}

describe('temporal scenario import', () => {
  it('imports multiple complete fault windows and defaults omitted component target types', () => {
    const result = parseTemporalScenarioImport(JSON.stringify({
      version: 1,
      scenario: { id: 'two-faults', name: 'Two faults' },
      duration_ms: 5000,
      sample_interval_ms: 1000,
      events: [
        { at_ms: 100, action: 'inject', target: 'db' },
        { at_ms: 2000, action: 'recover', target: 'db' },
        { at_ms: 500, action: 'inject', target_type: 'dependency_edge', target: 'api-db::db', state: 'DEGRADED' },
        { at_ms: 3000, action: 'recover', target_type: 'dependency_edge', target: 'api-db::db' },
      ],
    }), architecture)
    expect(result.windows).toHaveLength(2)
    expect(result.windows[0]).toMatchObject({ target: 'db', state: 'UNAVAILABLE', recover_at_ms: 2000 })
    expect(result.windows[1]).toMatchObject({ target: 'api-db::db', state: 'DEGRADED', recover_at_ms: 3000 })
  })

  it('accepts a saved-scenario wrapper with a payload field', () => {
    const result = parseTemporalScenarioImport(JSON.stringify({
      version: 1,
      payload: {
        version: 1,
        scenario: { id: 'wrapped' },
        duration_ms: 1000,
        sample_interval_ms: 500,
        events: [
          { at_ms: 100, action: 'inject', target: 'api' },
          { at_ms: 900, action: 'recover', target: 'api' },
        ],
      },
    }), architecture)
    expect(result.payload.scenario.id).toBe('wrapped')
  })

  it('rejects unknown architecture targets and malformed dependency edges', () => {
    const base = {
      version: 1,
      scenario: { id: 'bad' },
      duration_ms: 1000,
      sample_interval_ms: 1000,
    }
    expect(() => validateTemporalScenario({
      ...base,
      events: [
        { at_ms: 1, action: 'inject', target: 'missing' },
        { at_ms: 2, action: 'recover', target: 'missing' },
      ],
    }, architecture)).toThrow('not present in the current architecture')
    expect(() => validateTemporalScenario({
      ...base,
      events: [
        { at_ms: 1, action: 'inject', target_type: 'dependency_edge', target: 'bad-edge' },
        { at_ms: 2, action: 'recover', target_type: 'dependency_edge', target: 'bad-edge' },
      ],
    }, architecture)).toThrow('not present in the current architecture')
  })

  it('rejects unmatched recovery, active faults without recovery, and overlapping windows', () => {
    const base = { version: 1, scenario: { id: 'bad' }, duration_ms: 1000, sample_interval_ms: 500 }
    expect(() => validateTemporalScenario({
      ...base,
      events: [{ at_ms: 50, action: 'recover', target: 'api' }],
    }, architecture)).toThrow('no earlier active injection')
    expect(() => validateTemporalScenario({
      ...base,
      events: [{ at_ms: 50, action: 'inject', target: 'api' }],
    }, architecture)).toThrow('include a recovery event')
    expect(() => validateTemporalScenario({
      ...base,
      events: [
        { at_ms: 50, action: 'inject', target: 'api' },
        { at_ms: 100, action: 'inject', target: 'api' },
        { at_ms: 200, action: 'recover', target: 'api' },
      ],
    }, architecture)).toThrow('before it is recovered')
  })

  it('rejects duplicate event timestamps, invalid time budgets, and unsupported scenario metadata', () => {
    const base = { version: 1, scenario: { id: 'bad' }, duration_ms: 1000, sample_interval_ms: 500 }
    expect(() => validateTemporalScenario({
      ...base,
      events: [
        { at_ms: 100, action: 'inject', target: 'api' },
        { at_ms: 100, action: 'recover', target: 'api' },
      ],
    }, architecture)).toThrow('Only one event per target')
    expect(() => validateTemporalScenario({
      ...base, duration_ms: 10_000, sample_interval_ms: 1, events: [],
    }, architecture)).toThrow('2,000 sample points')
    expect(() => validateTemporalScenario({
      ...base, scenario: { id: 'bad', extra: 'field' }, events: [],
    }, architecture)).toThrow('unsupported fields')
  })

  it('rejects malformed JSON and events with invalid recovery states', () => {
    expect(() => parseTemporalScenarioImport('{', architecture)).toThrow('not valid JSON')
    expect(() => validateTemporalScenario({
      version: 1,
      scenario: { id: 'bad' },
      duration_ms: 1000,
      sample_interval_ms: 500,
      events: [
        { at_ms: 100, action: 'inject', target: 'api' },
        { at_ms: 900, action: 'recover', target: 'api', state: 'UNAVAILABLE' },
      ],
    }, architecture)).toThrow('Recovery events must not specify a state')
  })
})
