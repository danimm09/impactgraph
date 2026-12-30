import { describe, expect, it } from 'vitest'
import { componentMatchesFilters, dependencyGroupLabel, dependencyGroupVisible, graphLayoutProfile, groupSemantics, shortestDeclaredDependencyPath } from './graph-utils'
import type { Architecture, Component, DependencyGroup } from '../types'

const component: Component = {
  id: 'payment-api', name: 'Payment API', kind: 'service', criticality: 'critical',
  failure_domains: ['zone-a'], initial_state: 'HEALTHY', tags: [],
}

const quorum: DependencyGroup = {
  id: 'payment-quorum', consumer: 'checkout', providers: ['payment-a', 'payment-b', 'payment-c'],
  mode: 'quorum', min_available: 2, on_below_threshold: 'fail_closed', provenance: 'declared',
}

describe('graph semantics helpers', () => {
  it('labels quorum relationships with their actual threshold', () => {
    expect(dependencyGroupLabel(quorum)).toBe('QUORUM 2/3')
    expect(groupSemantics(quorum)).toBe('At least 2 of 3 providers must remain available. If the required threshold is not met, the consumer is marked unavailable.')
  })

  it('explains all, any and optional policies without conflating them', () => {
    expect(groupSemantics({ ...quorum, mode: 'all', min_available: null })).toContain('Every provider must remain available.')
    expect(groupSemantics({ ...quorum, mode: 'any', min_available: null })).toContain('At least one provider must remain available.')
    expect(groupSemantics({ ...quorum, mode: 'optional', min_available: null, on_below_threshold: 'fail_open' })).toContain('a non-healthy provider invokes the configured policy')
    expect(groupSemantics({ ...quorum, mode: 'optional', min_available: null, on_below_threshold: 'fail_open' })).toContain('When that policy is invoked, the consumer remains available despite the unmet dependency')
  })

  it('describes fail-open and degrade policies distinctly', () => {
    expect(groupSemantics({ ...quorum, on_below_threshold: 'fail_open' })).toContain('the consumer remains available despite the unmet dependency')
    expect(groupSemantics({ ...quorum, on_below_threshold: 'degrade' })).toContain('the consumer is degraded')
  })

  it('selects bounded graph layouts for large architectures', () => {
    expect(graphLayoutProfile(100)).toBe('cose')
    expect(graphLayoutProfile(500)).toBe('breadthfirst')
    expect(graphLayoutProfile(2000)).toBe('grid')
  })

  it('filters by identifier, display name, component kind and simulated state', () => {
    expect(componentMatchesFilters(component, 'HEALTHY', 'payment', 'all', 'all')).toBe(true)
    expect(componentMatchesFilters(component, 'HEALTHY', 'gateway', 'all', 'all')).toBe(false)
    expect(componentMatchesFilters(component, 'UNAVAILABLE', '', 'all', 'HEALTHY')).toBe(false)
    expect(componentMatchesFilters(component, 'HEALTHY', '', 'database', 'all')).toBe(false)
  })

  it('shows a relationship group only when its consumer and at least one provider are visible', () => {
    expect(dependencyGroupVisible(quorum, new Set(['checkout', 'payment-a']))).toBe(true)
    expect(dependencyGroupVisible(quorum, new Set(['checkout']))).toBe(false)
    expect(dependencyGroupVisible(quorum, new Set(['payment-a']))).toBe(false)
  })
})


describe('shortestDeclaredDependencyPath', () => {
  const architecture: Architecture = {
    version: 1,
    system: { id: 'graph-test' },
    components: [
      { id: 'api', kind: 'service', criticality: 'critical', failure_domains: [], initial_state: 'HEALTHY', tags: [] },
      { id: 'gateway', kind: 'gateway', criticality: 'high', failure_domains: [], initial_state: 'HEALTHY', tags: [] },
      { id: 'database', kind: 'database', criticality: 'high', failure_domains: [], initial_state: 'HEALTHY', tags: [] },
      { id: 'cache', kind: 'cache', criticality: 'medium', failure_domains: [], initial_state: 'HEALTHY', tags: [] },
      { id: 'isolated', kind: 'service', criticality: 'low', failure_domains: [], initial_state: 'HEALTHY', tags: [] },
    ],
    dependency_groups: [
      { id: 'api-gateway', consumer: 'api', providers: ['gateway'], mode: 'all' },
      { id: 'gateway-db', consumer: 'gateway', providers: ['database', 'cache'], mode: 'any' },
    ],
    failure_domains: [],
  }

  it('returns the shortest consumer-to-provider path through group nodes', () => {
    expect(shortestDeclaredDependencyPath(architecture, 'api', 'database')).toEqual({
      componentIds: ['api', 'gateway', 'database'],
      groupIds: ['api-gateway', 'gateway-db'],
      nodeIds: [
        'api',
        'dependency-group:api-gateway',
        'gateway',
        'dependency-group:gateway-db',
        'database',
      ],
      edgeIds: [
        'consumer:api-gateway',
        'provider:api-gateway:gateway',
        'consumer:gateway-db',
        'provider:gateway-db:database',
      ],
    })
  })

  it('returns null for unrelated nodes and unknown components', () => {
    expect(shortestDeclaredDependencyPath(architecture, 'api', 'isolated')).toBeNull()
    expect(shortestDeclaredDependencyPath(architecture, 'missing', 'database')).toBeNull()
  })

  it('returns a one-node path when source and target are identical', () => {
    expect(shortestDeclaredDependencyPath(architecture, 'api', 'api')).toEqual({
      componentIds: ['api'],
      groupIds: [],
      nodeIds: ['api'],
      edgeIds: [],
    })
  })

  it('avoids cycles and selects a deterministic path when multiple paths have equal length', () => {
    const cyclic = {
      ...architecture,
      dependency_groups: [
        ...architecture.dependency_groups,
        { id: 'gateway-api', consumer: 'gateway', providers: ['api'], mode: 'all' as const },
        { id: 'api-db-direct', consumer: 'api', providers: ['database'], mode: 'all' as const },
      ],
    }
    expect(shortestDeclaredDependencyPath(cyclic, 'api', 'database')?.componentIds).toEqual(['api', 'database'])
    expect(shortestDeclaredDependencyPath(cyclic, 'gateway', 'api')?.componentIds).toEqual(['gateway', 'api'])
  })
})
