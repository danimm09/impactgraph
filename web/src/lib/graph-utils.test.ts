import { describe, expect, it } from 'vitest'
import { componentMatchesFilters, dependencyGroupLabel, dependencyGroupVisible, graphLayoutProfile, groupSemantics } from './graph-utils'
import type { Component, DependencyGroup } from '../types'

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
