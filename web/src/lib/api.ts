import type { Analysis, Architecture, ArchitectureDiff, SimulationResult } from '../types'

const API_BASE = import.meta.env.VITE_API_URL ?? 'http://127.0.0.1:8000'

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: { 'Content-Type': 'application/json', ...init?.headers },
  })
  if (!response.ok) {
    let detail = `${response.status} ${response.statusText}`
    try {
      const body = await response.json() as { detail?: unknown }
      if (body.detail) detail = typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail)
    } catch { /* use HTTP status */ }
    throw new Error(detail)
  }
  return response.json() as Promise<T>
}

export const api = {
  health: () => request<{ status: string }>('/api/v1/health'),
  architecture: () => request<Architecture>('/api/v1/architecture'),
  analysis: () => request<Analysis>('/api/v1/analysis'),
  component: (id: string) => request<Record<string, unknown>>(`/api/v1/components/${encodeURIComponent(id)}`),
  simulate: (payload: unknown) => request<SimulationResult>('/api/v1/simulate', {
    method: 'POST', body: JSON.stringify(payload),
  }),
  diff: (before: Architecture, after: Architecture) => request<ArchitectureDiff>('/api/v1/diff', {
    method: 'POST', body: JSON.stringify({ before, after }),
  }),
}
