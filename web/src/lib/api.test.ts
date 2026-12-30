import { afterEach, describe, expect, it, vi } from 'vitest'
import { api } from './api'

afterEach(() => {
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

describe('API client', () => {
  it('returns the installed backend version from the health endpoint', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify({
      status: 'ok',
      service: 'impactgraph-resilience',
      version: '0.3.0a3',
    }), {
      status: 200, headers: { 'Content-Type': 'application/json' },
    })))

    await expect(api.health()).resolves.toEqual({
      status: 'ok',
      service: 'impactgraph-resilience',
      version: '0.3.0a3',
    })
  })

  it('encodes component identifiers and parses JSON responses', async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({ component: { id: 'db/primary' } }), {
      status: 200, headers: { 'Content-Type': 'application/json' },
    }))
    vi.stubGlobal('fetch', fetchMock)

    const result = await api.component('db/primary')

    expect(result).toEqual({ component: { id: 'db/primary' } })
    expect(fetchMock.mock.calls[0][0]).toContain('/api/v1/components/db%2Fprimary')
  })

  it('surfaces structured API error details', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify({ detail: 'Scenario exceeds 100 faults.' }), {
      status: 413, headers: { 'Content-Type': 'application/json' },
    })))
    await expect(api.health()).rejects.toThrow('Scenario exceeds 100 faults.')
  })

  it('rejects a successful response with a non-JSON content type', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('ok', {
      status: 200, headers: { 'Content-Type': 'text/plain' },
    })))
    await expect(api.health()).rejects.toThrow('unexpected content type')
  })

  it('aborts a request when its timeout expires', async () => {
    vi.useFakeTimers()
    vi.stubGlobal('fetch', vi.fn((_url: RequestInfo | URL, init?: RequestInit) => new Promise((_resolve, reject) => {
      init?.signal?.addEventListener('abort', () => reject(new DOMException('Aborted', 'AbortError')), { once: true })
    })))

    const request = api.health()
    const assertion = expect(request).rejects.toThrow('timed out after 15 seconds')
    await vi.advanceTimersByTimeAsync(15_000)
    await assertion
  })

  it('sends temporal scenarios to the temporal simulation endpoint', async () => {
    const payload = {
      version: 1 as const,
      scenario: { id: 'api-timeline', name: 'API timeline' },
      duration_ms: 1000,
      sample_interval_ms: 500,
      events: [
        { at_ms: 100, action: 'inject' as const, target_type: 'component' as const, target: 'db' },
        { at_ms: 900, action: 'recover' as const, target_type: 'component' as const, target: 'db' },
      ],
    }
    const result = {
      scenario: payload.scenario,
      summary: { duration_ms: 1000, sample_interval_ms: 500, sample_count: 4, component_count: 1 },
      samples: [],
      duration_by_component_ms: { db: { HEALTHY: 200, DEGRADED: 0, UNAVAILABLE: 800 } },
    }
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify(result), {
      status: 200, headers: { 'Content-Type': 'application/json' },
    }))
    vi.stubGlobal('fetch', fetchMock)

    await expect(api.temporalSimulate(payload)).resolves.toEqual(result)
    expect(fetchMock.mock.calls[0][0]).toContain('/api/v1/simulate/temporal')
    expect(JSON.parse(String(fetchMock.mock.calls[0][1]?.body))).toEqual(payload)
  })

  it('analyzes a supplied architecture draft through the model endpoint', async () => {
    const architecture = {
      version: 1,
      system: { id: 'draft' },
      components: [{ id: 'api', kind: 'service', criticality: 'critical' }],
      dependency_groups: [],
      failure_domains: [],
    }
    const result = { summary: { components: 1 }, findings: [], assumptions: [], cycles: [] }
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify(result), {
      status: 200, headers: { 'Content-Type': 'application/json' },
    }))
    vi.stubGlobal('fetch', fetchMock)

    await expect(api.analyzeModel(architecture as never)).resolves.toEqual(result)
    expect(fetchMock.mock.calls[0][0]).toContain('/api/v1/analysis/model')
    expect(JSON.parse(String(fetchMock.mock.calls[0][1]?.body))).toEqual(architecture)
  })

  it('simulates a supplied architecture draft without changing the server model', async () => {
    const architecture = {
      version: 1,
      system: { id: 'draft' },
      components: [{ id: 'api', kind: 'service', criticality: 'critical' }],
      dependency_groups: [],
      failure_domains: [],
    }
    const scenario = { version: 1, scenario: { id: 'draft-fault' }, faults: [{ target: 'api' }] }
    const result = { states: { api: 'UNAVAILABLE' }, summary: { component_count: 1 } }
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify(result), {
      status: 200, headers: { 'Content-Type': 'application/json' },
    }))
    vi.stubGlobal('fetch', fetchMock)

    await expect(api.simulateModel(architecture as never, scenario)).resolves.toEqual(result)
    expect(fetchMock.mock.calls[0][0]).toContain('/api/v1/simulate/model')
    expect(JSON.parse(String(fetchMock.mock.calls[0][1]?.body))).toEqual({ architecture, scenario })
  })

  it('imports a Prometheus snapshot against a supplied architecture', async () => {
    const architecture = {
      version: 1,
      components: [{ id: 'api', kind: 'service' }],
      dependency_groups: [],
      failure_domains: [],
    }
    const report = {
      version: 1, snapshot_time_ms: 1000, sample_count: 1, components_observed: 1,
      components: { api: { state: 'UNAVAILABLE', metric: 'up', value: 0, timestamp_ms: 1000, age_ms: 0 } },
      stale_components: [], ambiguous_components: [], unsupported_values: {},
      unmapped_components: [], warnings: [],
    }
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify(report), {
      status: 200, headers: { 'Content-Type': 'application/json' },
    }))
    vi.stubGlobal('fetch', fetchMock)
    await expect(api.observePrometheus(architecture as never, 'up{impactgraph_component_id="api"} 0', 1000)).resolves.toEqual(report)
    expect(fetchMock.mock.calls[0][0]).toContain('/api/v1/observations/prometheus')
    expect(JSON.parse(String(fetchMock.mock.calls[0][1]?.body))).toMatchObject({
      architecture, observed_at_ms: 1000, exposition: 'up{impactgraph_component_id="api"} 0',
    })
  })

  it('includes observed states when simulating a draft architecture', async () => {
    const architecture = { version: 1, components: [{ id: 'api' }], dependency_groups: [], failure_domains: [] }
    const scenario = { scenario: { id: 'observed' }, faults: [] }
    const observed = { api: 'UNAVAILABLE' }
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({}), {
      status: 200, headers: { 'Content-Type': 'application/json' },
    }))
    vi.stubGlobal('fetch', fetchMock)
    await api.simulateModel(architecture as never, scenario, observed as never)
    expect(JSON.parse(String(fetchMock.mock.calls[0][1]?.body))).toMatchObject({
      architecture, scenario, observed_states: observed,
    })
  })

  it('runs a Monte Carlo report for an architecture draft', async () => {
    const architecture = { version: 1, components: [{ id: 'api' }], dependency_groups: [], failure_domains: [] }
    const payload = {
      horizon_hours: 1, sample_interval_minutes: 5, trials: 5, seed: 77,
      profiles: [{ component_id: 'api', failure_rate_per_hour: 0, repair_time_hours: 1 }],
    }
    const report = { version: 1, seed: 77, system_availability: 1, system_availability_ci95: { lower: 1, upper: 1 }, summary: {}, components: {}, warnings: [] }
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify(report), {
      status: 200, headers: { 'Content-Type': 'application/json' },
    }))
    vi.stubGlobal('fetch', fetchMock)
    await expect(api.runMonteCarlo(architecture as never, payload)).resolves.toEqual(report)
    expect(fetchMock.mock.calls[0][0]).toContain('/api/v1/simulate/monte-carlo')
    expect(JSON.parse(String(fetchMock.mock.calls[0][1]?.body))).toEqual({ architecture, request: payload })
  })

  it('propagates caller cancellation as AbortError', async () => {
    vi.stubGlobal('fetch', vi.fn((_url: RequestInfo | URL, init?: RequestInit) => new Promise((_resolve, reject) => {
      init?.signal?.addEventListener('abort', () => reject(new DOMException('Aborted', 'AbortError')), { once: true })
    })))
    const controller = new AbortController()
    const request = api.health(controller.signal)
    controller.abort()
    await expect(request).rejects.toMatchObject({ name: 'AbortError' })
  })
})
