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
