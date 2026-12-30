import type { Analysis, Architecture, ArchitectureDiff, CutSetReport, MonteCarloReport, MonteCarloRequest, PrometheusObservationMapping, PrometheusObservationReport, SimulationResult, State, TemporalScenario, TemporalSimulationResult } from '../types'

const API_BASE = (import.meta.env.VITE_API_URL ?? 'http://127.0.0.1:8000').replace(/\/$/, '')
const DEFAULT_TIMEOUT_MS = 15_000

async function request<T>(
  path: string,
  init: RequestInit = {},
  timeoutMs = DEFAULT_TIMEOUT_MS,
): Promise<T> {
  const controller = new AbortController()
  const timeoutId = setTimeout(() => controller.abort('timeout'), timeoutMs)
  const externalSignal = init.signal
  const abortFromCaller = () => controller.abort(externalSignal?.reason)
  if (externalSignal?.aborted) abortFromCaller()
  else externalSignal?.addEventListener('abort', abortFromCaller, { once: true })

  const headers = new Headers(init.headers)
  if (init.body && !headers.has('Content-Type')) headers.set('Content-Type', 'application/json')
  // Do not embed bearer credentials in VITE_* variables: Vite publishes them in the browser bundle.
  // Remote browser access should use a same-origin authenticated reverse proxy/session instead.

  try {
    let response: Response
    try {
      response = await fetch(`${API_BASE}${path}`, { ...init, headers, signal: controller.signal })
    } catch (error) {
      if (controller.signal.aborted) {
        if (externalSignal?.aborted) throw new DOMException('Request cancelled.', 'AbortError')
        throw new Error(`Request timed out after ${Math.round(timeoutMs / 1000)} seconds.`)
      }
      throw new Error(error instanceof Error ? `API request failed: ${error.message}` : 'API request failed.')
    }

    if (!response.ok) {
      let detail = `${response.status} ${response.statusText}`
      try {
        const body = await response.json() as { detail?: unknown }
        if (body.detail) detail = typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail)
      } catch { /* use HTTP status */ }
      throw new Error(detail)
    }
    if (response.status === 204) return undefined as T
    const contentType = response.headers.get('content-type') || ''
    if (!contentType.includes('application/json')) {
      throw new Error(`API returned an unexpected content type: ${contentType || 'unknown'}`)
    }
    try {
      return await response.json() as T
    } catch {
      throw new Error('API returned invalid JSON.')
    }
  } finally {
    clearTimeout(timeoutId)
    externalSignal?.removeEventListener('abort', abortFromCaller)
  }
}

export const api = {
  health: (signal?: AbortSignal) => request<{ status: string; service: string; version: string }>('/api/v1/health', { signal }),
  architecture: (signal?: AbortSignal) => request<Architecture>('/api/v1/architecture', { signal }),
  analysis: (signal?: AbortSignal) => request<Analysis>('/api/v1/analysis', { signal }),
  analyzeModel: (architecture: Architecture, signal?: AbortSignal) => request<Analysis>('/api/v1/analysis/model', {
    method: 'POST', body: JSON.stringify(architecture), signal,
  }, 60_000),
  component: (id: string, signal?: AbortSignal) => request<Record<string, unknown>>(`/api/v1/components/${encodeURIComponent(id)}`, { signal }),
  simulate: (payload: unknown, signal?: AbortSignal) => request<SimulationResult>('/api/v1/simulate', {
    method: 'POST', body: JSON.stringify(payload), signal,
  }, 30_000),
  simulateModel: (architecture: Architecture, scenario: unknown, observedStates?: Record<string, State>, signal?: AbortSignal) => request<SimulationResult>('/api/v1/simulate/model', {
    method: 'POST', body: JSON.stringify({ architecture, scenario, ...(observedStates ? { observed_states: observedStates } : {}) }), signal,
  }, 60_000),
  observePrometheus: (architecture: Architecture, exposition: string, observedAtMs?: number, mapping?: Partial<PrometheusObservationMapping>, signal?: AbortSignal) => request<PrometheusObservationReport>('/api/v1/observations/prometheus', {
    method: 'POST', body: JSON.stringify({ architecture, exposition, ...(observedAtMs === undefined ? {} : { observed_at_ms: observedAtMs }), ...(mapping ? { mapping } : {}) }), signal,
  }, 60_000),
  runMonteCarlo: (architecture: Architecture, payload: MonteCarloRequest, signal?: AbortSignal) => request<MonteCarloReport>('/api/v1/simulate/monte-carlo', {
    method: 'POST', body: JSON.stringify({ architecture, request: payload }), signal,
  }, 60_000),
  temporalSimulate: (payload: TemporalScenario, signal?: AbortSignal) => request<TemporalSimulationResult>('/api/v1/simulate/temporal', {
    method: 'POST', body: JSON.stringify(payload), signal,
  }, 60_000),
  diff: (before: Architecture, after: Architecture, signal?: AbortSignal) => request<ArchitectureDiff>('/api/v1/diff', {
    method: 'POST', body: JSON.stringify({ before, after }), signal,
  }, 30_000),
  cutSets: (maxOrder: number, maxScenarios: number, maxCombinations = 20_000, signal?: AbortSignal) => request<CutSetReport>(
    `/api/v1/cut-sets?max_order=${maxOrder}&max_scenarios=${maxScenarios}&max_combinations=${maxCombinations}`,
    { method: 'POST', signal }, 60_000,
  ),
}
